"""Each check of the research audit is held by a row that asks for that check's own finding.

Several checks of the audit can void the same session for overlapping reasons: a line that
records another input also leaves a page without its call, a title holding a blocked word is
also in the result's text. A row that only asks whether the session was voided cannot tell
whether the check it is named for still works. These rows ask for the finding itself.
"""

from __future__ import annotations

from pathlib import Path

from research_audit_rig import (
    BLOCKED_HOST,
    OPEN_HOST,
    WORD,
    Session,
    clean,
    fetch_result,
    tool_use,
)

from physgate.orchestrator.research_audit import FETCH_TOOL, AuditOutcome


def _details(outcome: AuditOutcome) -> list[str]:
    return [f"{void.cause}: {void.detail}" for void in outcome.voids]


def test_a_line_that_records_another_query_than_the_call_had_is_found_as_such(
    tmp_path: Path,
) -> None:
    built = clean()
    built.calls[0]["input"] = "brushed dc motor stall current"
    outcome = built.audit(tmp_path)
    assert any("records another call" in found for found in _details(outcome)), outcome.voids


def test_a_location_on_an_answer_that_is_no_redirect_explains_no_other_host(
    tmp_path: Path,
) -> None:
    built = clean()
    # The fetched page answered 200 and named another host in a Location header: no client
    # follows that, so a tunnel and a request to the other host are explained by nothing.
    built.page(
        f"https://{OPEN_HOST}/torque",
        b"<html><body>a page</body></html>",
        location="https://parts.elsewhere.example/catalogue",
    )
    built.request_line("connect", "parts.elsewhere.example:443")
    built.page("https://parts.elsewhere.example/catalogue", b"<html><body>other</body></html>")
    outcome = built.audit(tmp_path)
    unexplained = [found for found in _details(outcome) if found.startswith("unexplained_request")]
    assert len(unexplained) == 2, outcome.voids


def test_a_call_the_hook_refused_whose_result_was_shown_is_found_as_such(tmp_path: Path) -> None:
    built = Session()
    url = f"https://{BLOCKED_HOST}/answers"
    call_id = built.next_id()
    built.stream += tool_use(call_id, FETCH_TOOL, {"url": url, "prompt": "?"})
    line = built.call_line(FETCH_TOOL, call_id, url)
    assert line["outcome"] == "refused"
    built.stream.append(fetch_result(call_id, url, "The answers are here."))
    outcome = built.audit(tmp_path)
    assert any("was refused, yet its result was shown" in found for found in _details(outcome)), (
        outcome.voids
    )


def test_a_shown_title_holding_a_blocked_word_is_found_as_such(tmp_path: Path) -> None:
    built = Session()
    built.search(
        "brushed dc motor stall torque",
        [(f"Results of {WORD}", f"https://{OPEN_HOST}/torque")],
    )
    outcome = built.audit(tmp_path)
    assert any("showed a title the lists refuse" in found for found in _details(outcome)), (
        outcome.voids
    )
