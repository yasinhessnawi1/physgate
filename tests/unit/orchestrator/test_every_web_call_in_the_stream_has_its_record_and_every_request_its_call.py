"""Every web call the stream shows is in the record, and every request the proxy made has a call.

The stream is what the session did; the record is what the hook and the proxy saw. They must
agree one to one: a call in the stream with no line (or with another input), a line with no call
in the stream, a sent fetch that showed a page but reached the proxy with no request, or a request
whose host no sent fetch of the session named (a check made behind the session's back, a request
smuggled past the hook) each refuse the findings. What one fetch legitimately becomes is allowed:
``http`` arrives at the proxy as ``https``, a same-host redirect is a second request, and a second
window of the page is a second download.
"""

from __future__ import annotations

import json
from pathlib import Path

from research_audit_rig import (
    BLOCKED_HOST,
    OPEN_HOST,
    SESSION,
    Session,
    causes,
    clean,
    error_result,
    fetch_result,
    jsonl,
    tool_use,
)

from physgate.orchestrator.research_audit import CALLS_FILE, FETCH_TOOL, audit_session


def _audit(built: Session, root: Path, stream: bytes | None = None) -> set[str]:
    written, records = built.write(root)
    outcome = audit_session(
        session=SESSION,
        stream=written if stream is None else stream,
        records=records,
        policy=built.lists,
        held_out=frozenset(),
    )
    return causes(outcome)


def test_a_call_the_stream_shows_and_the_record_lacks_is_unrecorded(tmp_path: Path) -> None:
    built = clean()
    call_id = built.next_id()
    built.stream += tool_use(call_id, FETCH_TOOL, {"url": f"https://{OPEN_HOST}/x", "prompt": "?"})
    built.stream.append(error_result(call_id, "failed"))
    assert "unrecorded" in _audit(built, tmp_path)


def test_a_line_whose_call_the_stream_does_not_show_is_unrecorded(tmp_path: Path) -> None:
    built = clean()
    built.call_line(FETCH_TOOL, "toolu_never_made", f"https://{OPEN_HOST}/y")
    assert "unrecorded" in _audit(built, tmp_path)


def test_a_line_that_records_another_input_than_the_call_had_is_unrecorded(
    tmp_path: Path,
) -> None:
    built = clean()
    built.calls[1]["input"] = f"https://{OPEN_HOST}/another"
    built.calls[1]["normalised"] = f"https://{OPEN_HOST}/another"
    assert "unrecorded" in _audit(built, tmp_path)


def test_a_line_that_records_the_call_as_the_other_tool_is_unrecorded(tmp_path: Path) -> None:
    built = clean()
    built.calls[0]["tool"] = FETCH_TOOL
    built.calls[0]["blocked_domains"] = []
    assert "unrecorded" in _audit(built, tmp_path)


def test_the_stream_event_s_empty_copy_of_a_call_is_not_a_second_call(tmp_path: Path) -> None:
    # Every call in the rig's stream comes with its stream event copy, input empty.
    assert _audit(clean(), tmp_path) == set()


def test_one_call_id_with_two_inputs_in_the_stream_cannot_be_read(tmp_path: Path) -> None:
    built = clean()
    built.stream += tool_use("toolu_002", FETCH_TOOL, {"url": f"https://{OPEN_HOST}/z"})
    assert "stream_unreadable" in _audit(built, tmp_path)


def test_a_stream_line_that_is_not_an_object_cannot_be_read(tmp_path: Path) -> None:
    built = clean()
    stream, _ = built.write(tmp_path)
    assert "stream_unreadable" in _audit(built, tmp_path, stream + b"{not json\n")


def test_a_stream_line_with_a_key_twice_cannot_be_read(tmp_path: Path) -> None:
    built = clean()
    stream, _ = built.write(tmp_path)
    twice = b'{"type":"assistant","type":"user"}\n'
    assert "stream_unreadable" in _audit(built, tmp_path, stream + twice)


def test_a_sent_fetch_that_showed_a_page_with_no_request_is_unrecorded(tmp_path: Path) -> None:
    built = clean()
    built.requests.clear()
    built.pages.clear()
    assert "unrecorded" in _audit(built, tmp_path)


def test_a_sent_fetch_that_ended_in_an_error_needs_no_request(tmp_path: Path) -> None:
    built = clean()
    call_id = built.next_id()
    url = f"https://{OPEN_HOST}/gone"
    built.stream += tool_use(call_id, FETCH_TOOL, {"url": url, "prompt": "?"})
    built.call_line(FETCH_TOOL, call_id, url)
    built.stream.append(error_result(call_id, "Request failed with status code 404"))
    assert _audit(built, tmp_path) == set()


def test_a_request_no_sent_fetch_named_is_unexplained(tmp_path: Path) -> None:
    built = clean()
    built.request_line("connect", "elsewhere.example:443")
    assert "unexplained_request" in _audit(built, tmp_path)


def test_a_check_on_the_model_s_host_behind_the_session_is_unexplained(tmp_path: Path) -> None:
    built = clean()
    built.request_line(
        "connect", "api.anthropic.com:443", outcome="refused", rule="endpoint_host", address=None
    )
    assert "unexplained_request" in _audit(built, tmp_path)


def test_a_request_after_a_refused_fetch_is_unexplained(tmp_path: Path) -> None:
    built = clean()
    built.fetch("https://github.com/yasinhessnawi1/physgate")
    built.request_line("connect", "github.com:443")
    assert "unexplained_request" in _audit(built, tmp_path)


def test_a_fetch_given_as_http_arrives_as_https_and_is_matched(tmp_path: Path) -> None:
    built = Session()
    built.fetch(f"http://{OPEN_HOST}/plain")
    assert _audit(built, tmp_path) == set()


def test_a_same_host_redirect_and_a_second_window_are_explained(tmp_path: Path) -> None:
    built = clean()
    built.page(f"https://{OPEN_HOST}/torque?page=2", b"<p>more</p>")
    built.page(
        f"https://{OPEN_HOST}/torque", b"<html><body><p>Stall torque 0.5 N m.</p></body></html>"
    )
    assert _audit(built, tmp_path) == set()


def test_a_fetch_whose_page_came_from_another_path_is_unrecorded(tmp_path: Path) -> None:
    built = Session()
    call_id = built.next_id()
    url = f"https://{OPEN_HOST}/asked"
    built.stream += tool_use(call_id, FETCH_TOOL, {"url": url, "prompt": "?"})
    built.call_line(FETCH_TOOL, call_id, url)
    built.request_line("connect", f"{OPEN_HOST}:443")
    built.page(f"https://{OPEN_HOST}/other", b"<p>x</p>")
    built.stream.append(fetch_result(call_id, url, "an answer"))
    assert "unrecorded" in _audit(built, tmp_path)


def test_a_call_line_recorded_twice_for_one_call_is_unrecorded(tmp_path: Path) -> None:
    built = clean()
    stream, records = built.write(tmp_path)
    lines = [json.loads(line) for line in (records / CALLS_FILE).read_bytes().splitlines()]
    again = dict(lines[1], seq=2)
    (records / CALLS_FILE).write_bytes(jsonl([*lines, again]))
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert "unrecorded" in causes(outcome)


APEX = "motors.example"


def _redirected(target_host: str, *, record_redirect: bool = True) -> Session:
    """A fetch of the apex whose answer is a redirect to ``target_host``, as the proxy saw it."""
    built = Session()
    url = f"https://{APEX}/ds"
    call_id = built.next_id()
    built.stream += tool_use(call_id, FETCH_TOOL, {"url": url, "prompt": "?"})
    built.call_line(FETCH_TOOL, call_id, url)
    built.request_line("connect", f"{APEX}:443")
    if record_redirect:
        built.page(url, b"", status=301, location=f"https://{target_host}/ds")
    else:
        built.page(url, b"<p>the page</p>")
    built.stream.append(fetch_result(call_id, url, "an answer"))
    return built


def test_a_redirect_from_the_apex_to_www_the_proxy_recorded_is_explained(tmp_path: Path) -> None:
    built = _redirected(f"www.{APEX}")
    built.request_line("connect", f"www.{APEX}:443")
    built.page(f"https://www.{APEX}/ds", b"<p>Stall torque 1.1 N m.</p>")
    outcome = built.audit(tmp_path)
    assert outcome.released, outcome.voids


def test_a_redirect_to_a_blocked_host_is_refused_and_counted(tmp_path: Path) -> None:
    built = _redirected(BLOCKED_HOST)
    verdict = built.lists.judge_authority(f"{BLOCKED_HOST}:443")
    assert verdict.rule is not None
    built.request_line(
        "connect",
        f"{BLOCKED_HOST}:443",
        outcome="refused",
        rule=verdict.rule.value,
        entry=verdict.entry,
        source=verdict.source,
        address=None,
    )
    outcome = built.audit(tmp_path)
    assert outcome.released, outcome.voids
    assert outcome.refused_requests == 1


def test_lines_for_a_host_no_recorded_redirect_names_are_unexplained(tmp_path: Path) -> None:
    built = _redirected(f"www.{APEX}", record_redirect=False)
    built.request_line("connect", f"www.{APEX}:443")
    built.page(f"https://www.{APEX}/ds", b"<p>x</p>")
    assert "unexplained_request" in _audit(built, tmp_path)


def test_a_redirect_target_fetched_without_its_own_tunnel_is_unexplained(tmp_path: Path) -> None:
    built = _redirected(f"www.{APEX}")
    built.page(f"https://www.{APEX}/ds", b"<p>x</p>")
    assert "unexplained_request" in _audit(built, tmp_path)


def test_lines_for_a_redirect_target_before_the_redirect_are_unexplained(tmp_path: Path) -> None:
    built = Session()
    url = f"https://{APEX}/ds"
    call_id = built.next_id()
    built.stream += tool_use(call_id, FETCH_TOOL, {"url": url, "prompt": "?"})
    built.call_line(FETCH_TOOL, call_id, url)
    built.request_line("connect", f"www.{APEX}:443")
    built.page(f"https://www.{APEX}/ds", b"<p>x</p>")
    built.request_line("connect", f"{APEX}:443")
    built.page(url, b"", status=301, location=f"https://www.{APEX}/ds")
    built.stream.append(fetch_result(call_id, url, "an answer"))
    assert "unexplained_request" in _audit(built, tmp_path)
