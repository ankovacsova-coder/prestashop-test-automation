"""Failure artifacts of non-sensitive scenarios (R-ART-03, R-ART-05, R-ART-09).

Used only by the `non_sensitive_failure_artifacts` fixture. Nothing is kept for a passed test;
for a failed test only the permitted types are written, and only for public pages.
"""

import json
import shutil
from pathlib import Path
from typing import Any, Final

from playwright.sync_api import BrowserContext, Page, Request
from playwright.sync_api import Error as PlaywrightError

from config.reporting_policy import ArtifactType
from support.artifact_policy import is_public_url, purge_forbidden_artifacts
from support.network_log import NetworkEntry, console_entry, network_entry
from support.redaction import redact_text

MAX_LOG_ENTRIES: Final = 500


class FailureArtifactRecorder:
    def __init__(
        self,
        allowed: frozenset[ArtifactType],
        out_dir: Path,
        video_dir: Path | None = None,
    ) -> None:
        self._allowed = allowed
        self._out_dir = out_dir
        self._video_dir = video_dir
        self._network: list[NetworkEntry] = []
        self._console: list[dict[str, str]] = []
        self.private_page_seen = False

    @property
    def records_video(self) -> bool:
        return ArtifactType.VIDEO in self._allowed and self._video_dir is not None

    def attach(self, context: BrowserContext) -> None:
        """Register listeners before any navigation; they read no headers, cookies, or bodies."""
        context.on("request", self._on_request)
        context.on("requestfinished", self._on_request_finished)
        context.on("requestfailed", self._on_request_failed)
        context.on("console", self._on_console)

    def _on_request(self, request: Request) -> None:
        try:
            main_navigation = request.is_navigation_request() and request.frame.parent_frame is None
        except PlaywrightError:
            return
        if main_navigation and not is_public_url(request.url):
            self.private_page_seen = True

    def _on_request_finished(self, request: Request) -> None:
        if len(self._network) >= MAX_LOG_ENTRIES:
            return
        response = request.response()
        timing = request.timing
        self._network.append(
            network_entry(
                request,
                status=None if response is None else response.status,
                timing_ms=timing.get("responseEnd"),
            )
        )

    def _on_request_failed(self, request: Request) -> None:
        if len(self._network) < MAX_LOG_ENTRIES:
            self._network.append(network_entry(request, failure=request.failure))

    def _on_console(self, message: Any) -> None:
        if len(self._console) < MAX_LOG_ENTRIES:
            self._console.append(
                console_entry(message.type, message.text, message.location.get("url", ""))
            )

    def _capture_pages(self, pages: list[Page]) -> list[Path]:
        kept: list[Path] = []
        for index, page in enumerate(pages, start=1):
            if page.is_closed() or not is_public_url(page.url):
                continue
            try:
                if ArtifactType.SCREENSHOT in self._allowed:
                    path = self._out_dir / f"screenshot-{index}.png"
                    page.screenshot(path=path)
                    kept.append(path)
                if ArtifactType.DOM_SNAPSHOT in self._allowed:
                    path = self._out_dir / f"dom-{index}.html"
                    path.write_text(redact_text(page.content()), encoding="utf-8")
                    kept.append(path)
            except PlaywrightError:
                continue
        return kept

    def _write_logs(self) -> list[Path]:
        kept: list[Path] = []
        if ArtifactType.CONSOLE_LOG in self._allowed:
            path = self._out_dir / "console-log.json"
            path.write_text(json.dumps(self._console, indent=2), encoding="utf-8")
            kept.append(path)
        if ArtifactType.SANITIZED_NETWORK_LOG in self._allowed:
            path = self._out_dir / "network-log.json"
            entries = [entry.as_dict() for entry in self._network]
            path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
            kept.append(path)
        return kept

    def finish(self, context: BrowserContext, failed: bool) -> list[Path]:
        """Close the context and keep artifacts only when `failed`; returns the kept files."""
        pages = list(context.pages)
        videos = [page.video for page in pages if page.video is not None]
        kept: list[Path] = []
        if failed:
            self._out_dir.mkdir(parents=True, exist_ok=True)
            if not self.private_page_seen:
                kept += self._capture_pages(pages)
            kept += self._write_logs()
        context.close()
        if failed and self.records_video and not self.private_page_seen:
            for index, video in enumerate(videos, start=1):
                path = self._out_dir / f"video-{index}.webm"
                shutil.copyfile(video.path(), path)
                kept.append(path)
        if self._video_dir is not None:
            shutil.rmtree(self._video_dir, ignore_errors=True)
        if failed:
            purge_forbidden_artifacts(self._out_dir)
        return [path for path in kept if path.exists()]
