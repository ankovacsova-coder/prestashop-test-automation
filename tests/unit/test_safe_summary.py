"""The safe summary is captured when the call phase ends, not after fixture teardown (R-ART-02)."""

from types import SimpleNamespace
from typing import Any

import pytest

from fixtures.artifact_fixtures import safe_summary
from support.reporting_hooks import SNAPSHOT_KEY, capture_snapshot


class FakePage:
    def __init__(self, url: str) -> None:
        self.url = url

    def is_closed(self) -> bool:
        return False


def _item(page: FakePage, name: str = "test_checkout[chromium]", *markers: str) -> Any:
    context = SimpleNamespace(pages=[page])
    return SimpleNamespace(
        name=name,
        stash=pytest.Stash(),
        funcargs={"context": context},
        get_closest_marker=lambda marker: (
            SimpleNamespace(name=marker) if marker in markers else None
        ),
    )


def _report(when: str, failed: bool) -> Any:
    return SimpleNamespace(when=when, failed=failed)


def test_summary_keeps_the_url_from_the_failing_call_phase() -> None:
    page = FakePage("https://shop.test/en/order?token=SECRETQUERY")
    item = _item(page)
    capture_snapshot(item, _report("call", failed=True))
    page.url = "https://shop.test/en/cart"  # fixture teardown navigates away

    text = safe_summary(item, item.funcargs["context"])

    assert "url: https://shop.test/en/order\n" in text
    assert "status: failed" in text
    assert "step: test_checkout[chromium]" in text
    assert "SECRETQUERY" not in text
    assert "/cart" not in text


def test_passed_call_is_recorded_as_passed() -> None:
    item = _item(FakePage("https://shop.test/en/"))
    capture_snapshot(item, _report("call", failed=False))
    assert item.stash[SNAPSHOT_KEY]["status"] == "passed"


def test_teardown_report_does_not_overwrite_the_snapshot() -> None:
    page = FakePage("https://shop.test/en/order")
    item = _item(page)
    capture_snapshot(item, _report("call", failed=True))
    page.url = "https://shop.test/en/cart"
    capture_snapshot(item, _report("teardown", failed=False))
    assert item.stash[SNAPSHOT_KEY]["url"] == "https://shop.test/en/order"


def test_failed_setup_is_captured_and_passed_setup_is_not() -> None:
    item = _item(FakePage("https://shop.test/en/"))
    capture_snapshot(item, _report("setup", failed=False))
    assert SNAPSHOT_KEY not in item.stash
    capture_snapshot(item, _report("setup", failed=True))
    assert item.stash[SNAPSHOT_KEY]["status"] == "failed"


def test_missing_context_gives_a_dash() -> None:
    item: Any = SimpleNamespace(name="t", stash=pytest.Stash(), funcargs={})
    capture_snapshot(item, _report("call", failed=True))
    assert item.stash[SNAPSHOT_KEY]["url"] == "-"


def test_order_confirmation_summary_never_contains_a_url() -> None:
    # F2/R-STATE-05: the post-confirmation URL holds the order id and key; no url line at all.
    page = FakePage("https://shop.test/en/order-confirmation?id_order=1&key=abc")
    item = _item(page, "test_dedicated_customer_confirms_order", "order_confirmation", "p1")
    capture_snapshot(item, _report("call", failed=True))
    text = safe_summary(item, item.funcargs["context"])
    assert "url" not in text
    assert "shop.test" not in text
    assert "order-confirmation" not in text
    assert "status: failed" in text
    assert text.splitlines()[-1].startswith("run_id: ")


def test_plugin_step_summary_is_skipped_for_the_order_job() -> None:
    # The run-metadata table holds the run URL; the order job writes only its safe text.
    from config.settings import PROJECT_ROOT

    source = (PROJECT_ROOT / "support" / "reporting_hooks.py").read_text(encoding="utf-8")
    block = source.split('summary_path = environ.get("GITHUB_STEP_SUMMARY")', 1)[1]
    condition = block.split(":\n", 1)[0]
    assert 'environ.get("GITHUB_JOB") != ORDER_CONFIRMATION_JOB' in condition
    assert "REGISTRATION_SUITE" in condition
