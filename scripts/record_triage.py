"""First triage of a CI failure (R-EVID-01, R-EVID-03): list failure events, record one decision.

Run only by the `record-triage` workflow (never locally against GitHub):

* `list`   - shows, per published test job of one run attempt, whether tests failed, passed, did
             not run, or cannot be verified, with pytest and leak-gate results reported
             separately. Failed tests are shown by their JUnit `classname::name`.
* `record` - checks that the event `run_id + run_attempt + job + junit_id` exists exactly once,
             rejects duplicates and unsafe values, and appends one line to the evidence file
             (`triage-records.jsonl`); the workflow commits it to the `evidence` branch.

Sources: the `junit-metadata-<job>` artifact (uploaded only after a passed leak gate) whose
`run-metadata.json` must name the same run and attempt. For history without that artifact the job
log is a fallback (`FAILED <nodeid>` lines of a single pytest summary); it is used only when the
result is unambiguous and every id is safe, and it never provides t0. Anything else is "cannot
verify" and no id is printed. A missing FAILED line never means passed.

Usage (in CI): python -m scripts.record_triage list --run-id 123 [--run-attempt 1]
               python -m scripts.record_triage record --run-id 123 --run-attempt 1 --job nightly-ui
                   --junit-id 'tests.ui.test_x::test_y[chromium]' --category application
                   --flaky-state not_flaky --false-signal not_false [--decided-at ...]
                   [--backfill] --evidence evidence/triage-records.jsonl
"""

import argparse
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Protocol

import httpx

from support.triage import (
    CATEGORIES,
    FALSE_SIGNALS,
    FLAKY_STATES,
    JOB_SUITES,
    TriageError,
    iso,
    junit_id,
    parse_iso,
    safe_junit_id,
    validate_record,
)

FAILED_TESTS: Final = "failed tests"
NO_TEST_FAILURES: Final = "no test failures"
TESTS_NOT_RUN: Final = "tests did not run"
CANNOT_VERIFY: Final = "cannot verify"
TESTS_STEP: Final = "Run tests"
LEAK_GATE_STEP: Final = "Leak gate"
ARTIFACT_PREFIX: Final = "junit-metadata-"
_LOG_FAILURE: Final = re.compile(r"(?:^|\s)(?:FAILED|ERROR) (tests/\S+?::\S+)(?:\s|$)")
_SUMMARY_HEADER: Final = "short test summary info"
_RETRY_NOTICE: Final = "R-RETRY-03"


class Api(Protocol):
    def json(self, path: str) -> Any: ...

    def raw(self, path: str) -> bytes: ...


class ApiError(Exception):
    """GitHub answered with an error or the content is gone (expired, deleted)."""


class HttpApi:
    """Read-only GitHub REST client for the current repository (GET only)."""

    def __init__(self, environ: Mapping[str, str]) -> None:
        token = environ.get("GITHUB_TOKEN", "")
        repository = environ.get("GITHUB_REPOSITORY", "")
        if not token or not repository:
            raise ApiError("GITHUB_TOKEN and GITHUB_REPOSITORY are required (run in CI)")
        self._prefix = f"/repos/{repository}"
        self._client = httpx.Client(
            base_url=environ.get("GITHUB_API_URL", "https://api.github.com"),
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            # Artifact and log downloads redirect to storage; httpx drops Authorization there.
            follow_redirects=True,
            timeout=30,
        )

    def _get(self, path: str) -> httpx.Response:
        response = self._client.get(self._prefix + path)
        if response.status_code != 200:
            raise ApiError(f"GitHub answered HTTP {response.status_code}")
        return response

    def json(self, path: str) -> Any:
        return self._get(path).json()

    def raw(self, path: str) -> bytes:
        return self._get(path).content


@dataclass
class JobEvents:
    job: str
    status: str
    tests_step: str | None = None
    leak_gate_step: str | None = None
    failed: list[str] = field(default_factory=list)
    t0: str | None = None
    source: str | None = None
    note: str = ""


@dataclass
class RunEvents:
    run_id: str
    run_attempt: int
    jobs: list[JobEvents]


def _step(job: Mapping[str, Any], name: str) -> str | None:
    for step in job.get("steps") or []:
        if isinstance(step, dict) and step.get("name") == name:
            return str(step.get("conclusion") or step.get("status") or "unknown")
    return None


def _member(archive: zipfile.ZipFile, name: str) -> bytes | None:
    for candidate in (f"test-results/{name}", name):
        if candidate in archive.namelist():
            return archive.read(candidate)
    return None


def failed_junit_ids(junit_xml: bytes) -> list[str]:
    root = ET.fromstring(junit_xml)
    return [
        f"{case.get('classname', '')}::{case.get('name', '')}"
        for case in root.iter("testcase")
        if any(child.tag in ("failure", "error") for child in case)
    ]


def _from_artifact(events: JobEvents, archive_bytes: bytes, run_id: str, attempt: int) -> None:
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        junit = _member(archive, "junit.xml")
        metadata_raw = _member(archive, "run-metadata.json")
    if junit is None or metadata_raw is None:
        events.status, events.note = CANNOT_VERIFY, "artifact is incomplete"
        return
    metadata = json.loads(metadata_raw)
    if metadata.get("run_id") != run_id or metadata.get("run_attempt") != attempt:
        events.status = CANNOT_VERIFY
        events.note = "artifact belongs to another attempt or names no attempt"
        return
    ids = failed_junit_ids(junit)
    events.source, events.t0 = "artifact", metadata.get("finished_at")
    if not all(safe_junit_id(i) for i in ids) or len(set(ids)) != len(ids):
        events.status, events.note = (
            CANNOT_VERIFY,
            f"{len(ids)} failed id(s) are not safe or unique",
        )
    elif ids:
        events.status, events.failed = FAILED_TESTS, ids
    elif metadata.get("outcome") in ("passed", "no_tests_collected"):
        events.status = NO_TEST_FAILURES
    else:
        events.status, events.note = CANNOT_VERIFY, "pytest failed outside a test"


def failed_ids_from_log(log: str) -> list[str] | None:
    """Ids from the single pytest short summary; None when that is ambiguous or unsafe."""
    if _RETRY_NOTICE in log or log.count(_SUMMARY_HEADER) != 1:
        return None
    summary = log.split(_SUMMARY_HEADER, 1)[1]
    ids = [junit_id(match.group(1)) for match in _LOG_FAILURE.finditer(summary)]
    if not ids or len(set(ids)) != len(ids) or not all(safe_junit_id(i) for i in ids):
        return None
    return ids


def _from_log(events: JobEvents, api: Api, job_id: Any) -> None:
    if events.tests_step == "success":
        events.status, events.source = NO_TEST_FAILURES, "log"
        return
    try:
        log = api.raw(f"/actions/jobs/{int(job_id)}/logs").decode("utf-8", errors="replace")
    except ApiError, TypeError, ValueError:
        events.status, events.note = CANNOT_VERIFY, "no artifact and no log available"
        return
    ids = failed_ids_from_log(log) if events.tests_step == "failure" else None
    if ids is None:
        events.status, events.note = CANNOT_VERIFY, "log is ambiguous or incomplete"
    else:
        events.status, events.failed, events.source = FAILED_TESTS, ids, "log"
        events.note = "log-only history: no t0, records are backfills"


def list_events(api: Api, run_id: str, run_attempt: int | None = None) -> RunEvents:
    if not run_id.isdigit():
        raise TriageError("run_id must be a number")
    run = api.json(f"/actions/runs/{run_id}")
    latest = int(run.get("run_attempt") or 0)
    attempt = run_attempt or latest
    if not 0 < attempt <= latest:
        raise TriageError("run_attempt does not exist for this run")
    jobs = api.json(f"/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100").get("jobs", [])
    artifacts = {
        str(a.get("name")): a
        for a in api.json(f"/actions/runs/{run_id}/artifacts?per_page=100").get("artifacts", [])
        if isinstance(a, dict) and not a.get("expired")
    }
    result: list[JobEvents] = []
    for job in jobs:
        name = str(job.get("name"))
        if name not in JOB_SUITES:
            continue
        events = JobEvents(
            job=name,
            status=CANNOT_VERIFY,
            tests_step=_step(job, TESTS_STEP),
            leak_gate_step=_step(job, LEAK_GATE_STEP),
        )
        artifact = artifacts.get(ARTIFACT_PREFIX + name)
        if events.tests_step in (None, "skipped", "cancelled"):
            events.status = TESTS_NOT_RUN
        elif artifact is not None:
            try:
                archive = api.raw(f"/actions/artifacts/{int(artifact['id'])}/zip")
                _from_artifact(events, archive, run_id, attempt)
            except ApiError, KeyError, ValueError, zipfile.BadZipFile, ET.ParseError:
                events.status, events.note = CANNOT_VERIFY, "artifact is not readable"
        else:
            _from_log(events, api, job.get("id"))
        result.append(events)
    return RunEvents(run_id=run_id, run_attempt=attempt, jobs=result)


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("`", "'")


def render_events(events: RunEvents) -> str:
    lines = [
        f"### Failure events of run `{events.run_id}`, attempt `{events.run_attempt}`",
        "",
        "| Job | Result | pytest step | Leak gate | Source | Note |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for job in events.jobs:
        lines.append(
            f"| {job.job} | {job.status} | {job.tests_step or '-'} | "
            f"{job.leak_gate_step or '-'} | {job.source or '-'} | {_cell(job.note) or '-'} |"
        )
    for job in events.jobs:
        if job.failed:
            lines += ["", f"**{job.job}** (t0 `{job.t0 or 'unknown'}`):", ""]
            lines += [f"- `{_cell(test)}`" for test in job.failed]
    if not events.jobs:
        lines += ["", "No published test job ran in this attempt."]
    return "\n".join(lines) + "\n"


def load_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            try:
                records.append(validate_record(json.loads(line)))
            except (ValueError, TypeError) as error:
                raise TriageError(f"evidence line {number} is invalid: {error}") from None
    return records


def build_record(
    events: RunEvents,
    *,
    job: str,
    test: str,
    category: str,
    flaky_state: str,
    false_signal: str,
    decided_at: str | None,
    backfill: bool,
    now: datetime,
) -> dict[str, Any]:
    matches = [j for j in events.jobs if j.job == job]
    if len(matches) != 1 or matches[0].status != FAILED_TESTS:
        raise TriageError("the job has no verifiable failed tests in this attempt")
    found = matches[0]
    if found.failed.count(test) != 1:
        raise TriageError("the junit_id is not a failed test of this job attempt")
    record = {
        "run_id": events.run_id,
        "run_attempt": events.run_attempt,
        "job": job,
        "suite": JOB_SUITES[job],
        "junit_id": test,
        "category": category,
        "flaky_state": flaky_state,
        "false_signal": false_signal,
        "decided_at": decided_at or None,
        "recorded_at": iso(now),
        "t0": iso(parse_iso(found.t0)) if found.t0 else None,
        "backfill": backfill,
    }
    return validate_record(record)


def append_record(path: Path, record: Mapping[str, Any]) -> None:
    key = tuple(record[f] for f in ("run_id", "run_attempt", "job", "junit_id"))
    for existing in load_records(path):
        if tuple(existing[f] for f in ("run_id", "run_attempt", "job", "junit_id")) == key:
            raise TriageError("this event already has a triage record")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(dict(record), sort_keys=True) + "\n")


def _write_summary(text: str, environ: Mapping[str, str]) -> None:
    target = environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write(text)
    sys.stdout.write(text)


def _attempt(value: str | None) -> int | None:
    if not value:
        return None
    if not value.isdigit() or int(value) < 1:
        raise TriageError("run_attempt must be a positive number")
    return int(value)


def main(
    argv: Sequence[str] | None = None,
    api: Api | None = None,
    now: datetime | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("list", "record"):
        command = commands.add_parser(name)
        command.add_argument("--run-id", required=True)
        command.add_argument("--run-attempt", required=name == "record")
    record = commands.choices["record"]
    record.add_argument("--job", required=True, choices=sorted(JOB_SUITES))
    record.add_argument("--junit-id", required=True)
    record.add_argument("--category", required=True, choices=CATEGORIES)
    record.add_argument("--flaky-state", required=True, choices=FLAKY_STATES)
    record.add_argument("--false-signal", required=True, choices=FALSE_SIGNALS)
    record.add_argument("--decided-at", default="")
    record.add_argument("--backfill", action="store_true")
    record.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        client = api or HttpApi(os.environ)
        events = list_events(client, args.run_id.strip(), _attempt(args.run_attempt))
        if args.command == "list":
            _write_summary(render_events(events), os.environ)
            return 0
        entry = build_record(
            events,
            job=args.job,
            test=args.junit_id.strip(),
            category=args.category,
            flaky_state=args.flaky_state,
            false_signal=args.false_signal,
            decided_at=args.decided_at.strip() or None,
            backfill=args.backfill,
            now=now or datetime.now(UTC),
        )
        append_record(args.evidence, entry)
    except (TriageError, ApiError) as error:
        print(f"record-triage: {error}", file=sys.stderr)
        return 1
    _write_summary(
        f"Recorded triage for run `{entry['run_id']}`, attempt `{entry['run_attempt']}`, "
        f"job `{entry['job']}`: category `{entry['category']}`.\n",
        os.environ,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
