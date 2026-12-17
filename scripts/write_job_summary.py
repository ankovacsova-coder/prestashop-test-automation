"""Job summary: failed test names, retry notice, artifacts link, triage reminder (5.6, R-EVID-01).

Complements the run-metadata table that the pytest plugin already writes. Only test names from
JUnit XML are listed (never messages or output), redacted and escaped for Markdown, and only when
`LEAK_GATE_OUTCOME` is `success`; otherwise just their count is shown. The same text is echoed to
the job log as a backup. The summary of
a public repository is public (R-ART-09). For `scheduled_registration` and for the
`order_confirmation` job the summary contains only the run_id and a safe statement about the
account or order state (R-STATE-05).

Usage: python -m scripts.write_job_summary [--results-dir test-results] [--suite KEY]
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from config.settings import (
    ORDER_CONFIRMATION_JOB,
    REGISTRATION_SUITE,
    RUN_METADATA_FILE,
    TEST_RESULTS_DIR,
)
from support.redaction import redact_text
from support.run_metadata import ci_run_url, event_identity

MAX_LISTED: Final = 50


def _escape(text: str) -> str:
    for char in ("\\", "`", "|", "<", ">", "*", "_", "[", "]"):
        text = text.replace(char, f"\\{char}")
    return text.replace("\r", " ").replace("\n", " ")


def failed_test_names(junit: Path) -> list[str] | None:
    try:
        root = ET.parse(junit).getroot()
    except OSError, ET.ParseError:
        return None
    names = []
    for case in root.iter("testcase"):
        if any(child.tag in ("failure", "error") for child in case):
            names.append(f"{case.get('classname', '')}::{case.get('name', '')}")
    return names


def _load_metadata(results_dir: Path) -> dict[str, Any]:
    try:
        loaded = json.loads((results_dir / RUN_METADATA_FILE).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _registration_summary(metadata: Mapping[str, Any], failed: bool, run_id: str) -> str:
    """R-STATE-05: only the run_id and a safe statement; no test names, messages, or links."""
    statement = (
        "Uncertain account state: an account may have been created. "
        "The test owner verifies the state manually."
        if failed or metadata.get("outcome") != "passed"
        else "Registration and sign-in to the new account passed."
    )
    shown_id = run_id if run_id.isdigit() else "unknown"
    return "\n".join(
        ["### Scheduled registration (R-STATE-05)", "", f"run_id: `{shown_id}`", "", statement, ""]
    )


def _order_confirmation_summary(metadata: Mapping[str, Any], failed: bool, run_id: str) -> str:
    """R-STATE-05: only the run_id and a safe statement; no names, messages, URLs, or links."""
    statement = (
        "uncertain order state: an order may have been created; "
        "the project author verifies manually"
        if failed or metadata.get("outcome") != "passed"
        else "Order confirmation passed."
    )
    shown_id = run_id if run_id.isdigit() else "unknown"
    return "\n".join(
        ["### Order confirmation (R-STATE-05)", "", f"run_id: `{shown_id}`", "", statement, ""]
    )


def render(results_dir: Path, environ: Mapping[str, str], suite: str | None = None) -> str:
    metadata = _load_metadata(results_dir)
    names = failed_test_names(results_dir / "junit.xml")
    run_url = ci_run_url(environ)
    run_id = environ.get("GITHUB_RUN_ID", "")
    if environ.get("GITHUB_JOB") == ORDER_CONFIRMATION_JOB:
        return _order_confirmation_summary(metadata, bool(names), run_id)
    if suite == REGISTRATION_SUITE:
        return _registration_summary(metadata, bool(names), run_id)
    lines: list[str] = []
    gate = environ.get("LEAK_GATE_OUTCOME", "")
    withheld = gate != "success"
    gate_state = "leak gate failed" if gate == "failure" else "leak gate did not succeed"
    artifacts_line = (
        f"Artifacts withheld: {gate_state}"
        if withheld
        else f"Artifacts of this run: {run_url}#artifacts"
    )
    retry = metadata.get("retry")
    if isinstance(retry, dict) and retry.get("retried"):
        lines += [
            "### :warning: Infrastructure retry (R-RETRY-03)",
            "",
            f"First attempt: {_escape(str(retry.get('first_attempt_outcome')))}; "
            f"failure types: {_escape(', '.join(retry.get('failure_types', [])) or '-')}. "
            "The whole run was repeated once. The first-attempt JUnit file is in the "
            "`retry-first-attempt` artifact folder. This event counts towards the flaky rules.",
            "",
        ]
    failed = bool(names) or metadata.get("outcome") not in (None, "passed", "no_tests_collected")
    if failed:
        lines += ["### Failed tests", ""]
        if names and withheld:
            # R-ART-06: ids are shown only after the leak gate has passed on the same outputs.
            lines.append(f"{len(names)} failed test(s); test ids withheld: {gate_state}.")
        elif names:
            shown = [f"- `{_escape(redact_text(name))}`" for name in names[:MAX_LISTED]]
            lines += shown
            if len(names) > MAX_LISTED:
                lines.append(f"- ... and {len(names) - MAX_LISTED} more (see the JUnit artifact)")
        else:
            lines.append("No failed test is listed (the run ended before or outside a test).")
        lines += [""]
        lines.append(f"Cause: `awaiting_analysis` until triaged ({suite or 'suite unset'}).")
        if run_url or withheld:
            lines.append(artifacts_line)
        if run_id.isdigit():
            identity = event_identity(environ)
            attempt = identity["run_attempt"] or "unknown"
            job = _escape(identity["job"] or "unknown")
            lines.append(
                f"Record the first triage (R-EVID-01) with the `record-triage` workflow: "
                f"run_id `{run_id}`, run_attempt `{attempt}`, job `{job}`."
            )
        lines.append("")
    elif run_url or withheld:
        lines += [artifacts_line, ""]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", default=TEST_RESULTS_DIR)
    parser.add_argument("--suite", default=os.environ.get("TEST_SUITE"))
    args = parser.parse_args(argv)
    text = render(Path(args.results_dir), os.environ, args.suite)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write(text)
    # Log backup of the same guarded text, in case the step summary is unavailable.
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
