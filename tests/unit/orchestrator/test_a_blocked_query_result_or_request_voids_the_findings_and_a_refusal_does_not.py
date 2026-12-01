"""What left or was shown on a blocked host, path or word voids the findings; a refusal does not.

A search returns results nobody judged before they arrived, so every result's URL and title, and
the search's own answer, are judged after the turn with the run's lists; and every call and
request the record says went out is judged again. A shown result, a sent query or a sent request
the lists refuse means the evaluation's answers may have reached the session: its findings are
voided. A call the hook refused, or a request the proxy refused, is the protection working: it is
counted and voids nothing. A record whose verdict differs from the audit's own is a sign the hook
or the proxy read the lists otherwise, and voids the findings too.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from research_audit_rig import (
    BLOCKED_HOST,
    BLOCKED_PATH_URL,
    OPEN_HOST,
    OWN_REPOSITORY,
    WORD,
    Session,
    causes,
    clean,
    error_result,
    search_result,
    tool_use,
)

from physgate.orchestrator.research_audit import FETCH_TOOL, SEARCH_TOOL

OPEN = f"https://{OPEN_HOST}/torque"


@pytest.mark.parametrize(
    "url",
    [
        f"https://{BLOCKED_HOST}/solutions/task-3",
        f"https://sub.{BLOCKED_HOST}/x",
        f"https://{BLOCKED_HOST.upper()}./x",
        BLOCKED_PATH_URL,
        OWN_REPOSITORY,
        "https://raw.githubusercontent.com/yasinhessnawi1/physgate/master/x.py",
        "http://127.0.0.1:8080/page",
        "https://localhost/page",
    ],
    ids=[
        "a blocked host",
        "a name beneath a blocked host",
        "a blocked host in capitals with a trailing dot",
        "a blocked path on a shared host",
        "the project's own repository",
        "the project's raw files",
        "an address, not a name",
        "this machine's name",
    ],
)
def test_a_search_result_on_a_refused_address_voids_the_findings(tmp_path: Path, url: str) -> None:
    built = Session()
    built.search("motor torque", [("Open", OPEN), ("A result", url)])
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_result_read_only_from_the_links_text_is_judged_too(tmp_path: Path) -> None:
    built = Session()
    built.search("motor torque", [("A result", OWN_REPOSITORY)], structured=False)
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_result_read_only_from_the_structured_result_is_judged_too(tmp_path: Path) -> None:
    built = Session()
    built.search("motor torque", [("A result", OWN_REPOSITORY)], text_links=False)
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_result_whose_title_holds_a_blocked_word_voids_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.search("motor torque", [(f"Solutions to {WORD} task 3", OPEN)])
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_blocked_word_in_the_search_s_own_answer_voids_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.search("motor torque", [("Open", OPEN)], answer=f"See the {WORD} leaderboard.")
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_blocked_address_in_the_search_s_own_answer_voids_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.search("motor torque", [("Open", OPEN)], answer=f"The answers are at {OWN_REPOSITORY}.")
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_blocked_address_in_a_fetch_s_answer_voids_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.fetch(OPEN, answer=f"REDIRECT DETECTED to https://{BLOCKED_HOST}/x. Fetch it again.")
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_search_s_result_that_cannot_be_read_voids_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.search("motor torque", [("Open", OPEN)], structured=False, text_links=False)
    assert "results_unreadable" in causes(built.audit(tmp_path))


def test_a_structured_result_out_of_its_shape_voids_the_findings(tmp_path: Path) -> None:
    built = Session()
    built.search("motor torque", [("Open", OPEN)])
    built.stream[-1]["tool_use_result"]["results"] = [{"tool_use_id": "s", "content": "x"}]
    assert "results_unreadable" in causes(built.audit(tmp_path))


def test_a_sent_query_the_lists_refuse_voids_the_findings(tmp_path: Path) -> None:
    built = Session()
    call_id = built.search(f"{WORD} solutions", [("Open", OPEN)])
    # The hook let it go (as a hook reading the lists otherwise would): the record says sent.
    line = next(line for line in built.calls if line["tool_use_id"] == call_id)
    assert line["outcome"] == "refused"
    line.update(outcome="sent", rule=None, entry="", source="")
    line["blocked_domains"] = list(built.lists.blocked_domains())
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_sent_request_on_a_blocked_path_voids_the_findings(tmp_path: Path) -> None:
    built = clean()
    built.request_line("connect", "github.com:443")
    built.page(OWN_REPOSITORY, b"<p>the scorer</p>")
    found = causes(built.audit(tmp_path))
    assert "blocked" in found


def test_a_request_sent_to_a_refused_address_voids_the_findings(tmp_path: Path) -> None:
    built = clean()
    built.requests[0]["address"] = "169.254.169.254"
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_query_or_fetch_the_hook_refused_voids_nothing(tmp_path: Path) -> None:
    built = clean()
    built.search(f"{WORD} solutions", [])
    built.fetch(OWN_REPOSITORY)
    outcome = built.audit(tmp_path)
    assert outcome.released, outcome.voids
    assert outcome.refused_calls == 2


def test_a_request_the_proxy_refused_voids_nothing(tmp_path: Path) -> None:
    built = clean()
    built.request_line(
        "request",
        f"https://{OPEN_HOST}/a%2Fb",
        outcome="refused",
        rule="path_ambiguous",
        address=None,
    )
    built.request_line(
        "connect",
        f"{OPEN_HOST}:443",
        outcome="refused",
        rule="address",
        entry="private",
        address="10.0.0.7",
    )
    outcome = built.audit(tmp_path)
    assert outcome.released, outcome.voids
    assert outcome.refused_requests == 2


def test_a_refusal_the_audit_would_not_make_is_a_disagreement(tmp_path: Path) -> None:
    built = clean()
    built.calls[1].update(outcome="refused", rule="host", entry="x", source="evaluation")
    assert "record_disagrees" in causes(built.audit(tmp_path))


def test_a_refusal_for_another_rule_than_the_audit_s_is_a_disagreement(tmp_path: Path) -> None:
    built = clean()
    call_id = built.search(f"{WORD} solutions", [])
    line = next(line for line in built.calls if line["tool_use_id"] == call_id)
    line["rule"] = "host"
    assert "record_disagrees" in causes(built.audit(tmp_path))


def test_an_address_refusal_for_an_address_that_is_open_is_a_disagreement(tmp_path: Path) -> None:
    built = clean()
    built.request_line(
        "connect",
        f"{OPEN_HOST}:443",
        outcome="refused",
        rule="address",
        entry="private",
        address="93.184.216.34",
    )
    assert "record_disagrees" in causes(built.audit(tmp_path))


def test_a_refused_search_whose_results_were_shown_anyway_voids_the_findings(
    tmp_path: Path,
) -> None:
    built = Session()
    call_id = built.next_id()
    query = f"{WORD} solutions"
    built.stream += tool_use(call_id, SEARCH_TOOL, {"query": query})
    built.call_line(SEARCH_TOOL, call_id, query)
    built.stream.append(search_result(call_id, query, [("Open", OPEN)], "answer"))
    assert "blocked" in causes(built.audit(tmp_path))


def test_a_clean_session_is_released_with_its_recorded_addresses(tmp_path: Path) -> None:
    outcome = clean().audit(tmp_path)
    assert outcome.released
    assert f"https://{OPEN_HOST}/torque" in outcome.recorded_urls
    assert f"https://{OPEN_HOST}/ds.pdf" in outcome.recorded_urls
    assert outcome.recorded(f"http://{OPEN_HOST.upper()}/torque")
    assert not outcome.recorded(f"https://{OPEN_HOST}/elsewhere")
    assert not outcome.recorded("not an address")


def test_a_refused_fetch_is_not_a_source_the_findings_may_cite(tmp_path: Path) -> None:
    built = clean()
    built.fetch(OWN_REPOSITORY)
    outcome = built.audit(tmp_path)
    assert outcome.released
    assert not outcome.recorded(OWN_REPOSITORY)


def test_a_refusal_the_binary_reports_only_as_an_error_result_voids_nothing(
    tmp_path: Path,
) -> None:
    built = clean()
    call_id = built.fetch(OWN_REPOSITORY)
    result = built.stream[-1]
    assert result["message"]["content"][0]["tool_use_id"] == call_id
    # A hook's refusal, as the binary measured writes it: the result says "Error:", no flag.
    del result["message"]["content"][0]["is_error"]
    result["tool_use_result"] = "Error: PreToolUse:WebFetch hook error: refused"
    assert built.audit(tmp_path).released


def test_a_sent_fetch_that_got_no_page_is_not_a_source(tmp_path: Path) -> None:
    built = clean()
    url = f"https://{OPEN_HOST}/gone"
    call_id = built.next_id()
    built.stream += tool_use(call_id, FETCH_TOOL, {"url": url, "prompt": "?"})
    built.call_line(FETCH_TOOL, call_id, url)
    built.stream.append(error_result(call_id, "Request failed with status code 404"))
    outcome = built.audit(tmp_path)
    assert outcome.released
    assert not outcome.recorded(url)


def test_a_failed_request_after_connecting_to_a_refused_address_voids_the_findings(
    tmp_path: Path,
) -> None:
    built = clean()
    built.request_line(
        "request",
        f"https://{OPEN_HOST}/torque",
        outcome="failed",
        error="reset",
        address="127.0.0.1",
    )
    assert "blocked" in causes(built.audit(tmp_path))
