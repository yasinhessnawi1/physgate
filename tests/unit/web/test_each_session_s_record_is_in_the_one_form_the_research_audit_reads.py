"""Each session's record is in the one form the research audit reads, and only its own lines.

After a research session the audit reads the session's record beside its stream and refuses a
record that is not exactly its form: a key missing or added, a line numbered out of turn,
another session's line, a refusal without its rule, a sent line without the address it reached,
a page that does not hash to its name. So every line the proxy writes for a session is checked
here against that form, field by field, and against the rules that tie the fields together.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from web_proxy_rig import (
    HOST,
    PAGE,
    PAGE_SHA256,
    SESSION,
    Web,
    ask_for_tunnel,
    basic,
    fetch,
    get,
    lines,
    pages,
    running_proxy,
    send,
    session_directory,
    session_lines,
    tunnel,
    web_server,
)

from physgate.web import proxy as proxy_module
from physgate.web.proxy import PAGES_DIR, REQUESTS_FILE, ProxyError, RecordingProxy, SessionGrant

#: Every key of a session's line, and no other.
KEYS = frozenset(
    {
        "v",
        "seq",
        "session",
        "at",
        "kind",
        "method",
        "target",
        "outcome",
        "rule",
        "entry",
        "source",
        "address",
        "status",
        "location",
        "content_encoding",
        "body_sha256",
        "body_bytes",
        "error",
    }
)
RESPONSE = ("status", "location", "content_encoding", "body_sha256", "body_bytes")


def assert_in_the_form(line: dict[str, Any], session: str) -> None:
    """One line checked against the form, as the audit refuses a line that is not in it."""
    assert set(line) == KEYS
    assert line["v"] == 1
    assert line["session"] == session
    assert isinstance(line["at"], float)
    assert math.isfinite(line["at"])
    assert line["at"] >= 0
    assert line["kind"] in ("connect", "request")
    assert line["outcome"] in ("sent", "refused", "failed")
    assert isinstance(line["method"], str)
    assert 1 <= len(line["method"]) <= 32
    assert isinstance(line["target"], str)
    assert line["target"]
    assert line["rule"] is None or isinstance(line["rule"], str)
    assert isinstance(line["entry"], str)
    assert isinstance(line["source"], str)
    assert len(line["source"]) <= 64
    # the rules that tie the fields together
    assert (line["kind"] == "connect") == (line["method"] == "CONNECT")
    assert (line["outcome"] == "refused") == (line["rule"] is not None)
    assert (line["outcome"] == "failed") == (line["error"] is not None)
    if line["kind"] == "request" and line["outcome"] == "sent":
        assert isinstance(line["status"], int)
        assert 100 <= line["status"] <= 599
        assert isinstance(line["body_bytes"], int)
        assert len(line["body_sha256"]) == 64
        assert set(line["body_sha256"]) <= set("0123456789abcdef")
    else:
        assert all(line[name] is None for name in RESPONSE)
    if line["outcome"] == "sent":
        assert isinstance(line["address"], str)
    if line["outcome"] == "failed":
        assert line["address"] is None
        assert len(line["error"]) <= 1024
    if line["outcome"] == "refused":
        assert (line["address"] is not None) == (line["rule"] == "address")


def assert_a_whole_record(
    directory: Path, session: str, count: int | None = None
) -> list[dict[str, Any]]:
    """The session's file read as the audit reads it; its lines, each in the form.

    With ``count``, the record must hold exactly that many lines.
    """
    raw = (directory / REQUESTS_FILE).read_bytes()
    assert raw.isascii()
    assert raw == b"" or raw.endswith(b"\n")
    texts = raw.decode("ascii").split("\n")[:-1]
    assert all(texts)
    found = [json.loads(text) for text in texts]
    if count is not None:
        assert len(found) == count
    assert [line["seq"] for line in found] == list(range(len(found)))
    for line in found:
        assert_in_the_form(line, session)
        if line["body_sha256"] is not None:
            page = directory / PAGES_DIR / line["body_sha256"]
            assert page.is_file()
            assert not page.is_symlink()
            assert hashlib.sha256(page.read_bytes()).hexdigest() == line["body_sha256"]
            assert page.stat().st_size == line["body_bytes"]
    return found


@pytest.fixture(scope="module")
def web(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Web]:
    with web_server(tmp_path_factory.mktemp("web")) as running:
        yield running


@pytest.fixture
def proxy(tmp_path: Path, web: Web) -> Iterator[RecordingProxy]:
    web.forget()
    with running_proxy(tmp_path, web) as running:
        yield running


@pytest.fixture
def grant(proxy: RecordingProxy) -> SessionGrant:
    return proxy.open_session(SESSION)


def _refused_tunnel(proxy: RecordingProxy, grant: SessionGrant, authority: str) -> int:
    answer, sock = ask_for_tunnel(proxy, authority, basic(grant.session, grant.token))
    sock.close()
    return answer.status


def test_every_line_of_a_mixed_session_is_in_the_form(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    fetch(proxy, grant, "/page?b=2&a=1")
    _refused_tunnel(proxy, grant, "blocked.example:443")
    _refused_tunnel(proxy, grant, f"{HOST}:8443")
    _refused_tunnel(proxy, grant, "api.anthropic.com:443")
    with tunnel(proxy, grant) as secure:
        get(secure, "/redirect-same")
        get(secure, "/page?from=redirect-same")
        get(secure, "/secret-owner/answers")
    with tunnel(proxy, grant) as secure:
        send(secure, f"POST /page HTTP/1.1\r\nHost: {HOST}\r\n\r\n".encode())
    with tunnel(proxy, grant) as secure:
        get(secure, "/compressed")
    found = assert_a_whole_record(grant.records, SESSION)
    assert [(line["kind"], line["outcome"]) for line in found] == [
        ("connect", "sent"),
        ("request", "sent"),
        ("connect", "refused"),
        ("connect", "failed"),
        ("connect", "refused"),
        ("connect", "sent"),
        ("request", "sent"),
        ("request", "sent"),
        ("request", "refused"),
        # a tunnel whose only request was refused reached no host
        ("connect", "failed"),
        ("request", "failed"),
        ("connect", "sent"),
        ("request", "failed"),
    ]


def test_a_sent_tunnel_and_request_name_what_was_reached_and_kept(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    fetch(proxy, grant, "/page?b=2&a=1")
    opened, fetched = assert_a_whole_record(grant.records, SESSION, 2)
    assert opened == {
        "v": 1,
        "seq": 0,
        "session": SESSION,
        # written with the tunnel's first request, once that request reached the host
        "at": 2.5,
        "kind": "connect",
        "method": "CONNECT",
        "target": f"{HOST}:443",
        "outcome": "sent",
        "rule": None,
        "entry": "",
        "source": "",
        "address": "127.0.0.1",
        **dict.fromkeys(RESPONSE),
        "error": None,
    }
    assert fetched == {
        "v": 1,
        "seq": 1,
        "session": SESSION,
        "at": 2.5,
        "kind": "request",
        "method": "GET",
        # the URL as the session asked it; the audit puts it in its normal form itself
        "target": f"https://{HOST}/page?b=2&a=1",
        "outcome": "sent",
        "rule": None,
        "entry": "",
        "source": "",
        "address": "127.0.0.1",
        "status": 200,
        "location": None,
        "content_encoding": None,
        "body_sha256": PAGE_SHA256,
        "body_bytes": len(PAGE),
        "error": None,
    }
    assert (pages(proxy) / PAGE_SHA256).read_bytes() == PAGE


def test_a_redirect_s_line_carries_where_it_points_as_received(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    fetch(proxy, grant, "/redirect-away")
    _, hop = assert_a_whole_record(grant.records, SESSION, 2)
    assert (hop["status"], hop["location"]) == (302, "https://www.blocked.example/answers")
    assert (hop["body_sha256"], hop["body_bytes"]) == (hashlib.sha256(b"").hexdigest(), 0)
    assert (pages(proxy) / hop["body_sha256"]).read_bytes() == b""


def test_a_refusal_by_the_lists_names_its_rule_its_entry_and_its_list(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    _refused_tunnel(proxy, grant, "www.Blocked.Example:443")
    with tunnel(proxy, grant) as secure:
        get(secure, "/secret-owner/answers")
    tunnel_refused, _, request_refused = assert_a_whole_record(grant.records, SESSION, 3)
    assert {key: tunnel_refused[key] for key in ("kind", "target", "rule", "entry", "source")} == {
        "kind": "connect",
        "target": "www.Blocked.Example:443",
        "rule": "host",
        "entry": "blocked.example",
        "source": "rows",
    }
    assert {key: request_refused[key] for key in ("kind", "target", "rule", "source")} == {
        "kind": "request",
        "target": f"https://{HOST}/secret-owner/answers",
        "rule": "prefix",
        "source": "rows",
    }
    assert tunnel_refused["address"] is None
    assert request_refused["address"] is None


def test_a_tunnel_to_the_run_s_own_api_host_is_a_refused_line_of_its_own(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    assert _refused_tunnel(proxy, grant, "api.anthropic.com:443") == 403
    (line,) = assert_a_whole_record(grant.records, SESSION, 1)
    assert (line["kind"], line["target"], line["outcome"], line["rule"]) == (
        "connect",
        "api.anthropic.com:443",
        "refused",
        "endpoint_host",
    )


@pytest.mark.parametrize(
    ("ask", "kind", "method", "reason"),
    [
        (f"CONNECT {HOST}:8443 HTTP/1.1", "connect", "CONNECT", "port"),
        (f"GET http://{HOST}/page HTTP/1.1", "request", "GET", "method"),
        (f"POST https://{HOST}/page HTTP/1.1", "request", "POST", "method"),
    ],
)
def test_a_refusal_the_lists_do_not_make_is_a_failure_with_its_reason_and_no_address(
    proxy: RecordingProxy, grant: SessionGrant, ask: str, kind: str, method: str, reason: str
) -> None:
    answer, sock = ask_for_tunnel(
        proxy, f"{HOST}:443", basic(grant.session, grant.token), first_line=ask
    )
    sock.close()
    assert answer.status in (403, 405)
    (line,) = assert_a_whole_record(grant.records, SESSION, 1)
    assert (line["kind"], line["method"], line["outcome"], line["address"]) == (
        kind,
        method,
        "failed",
        None,
    )
    assert line["error"].startswith(f"{reason}: ")


def test_a_request_the_proxy_refuses_inside_a_tunnel_is_a_failure_with_its_reason(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    with tunnel(proxy, grant) as secure:
        answer = send(secure, b"GET /page HTTP/1.1\r\nHost: other.test\r\n\r\n")
    assert answer.status == 403
    _, line = assert_a_whole_record(grant.records, SESSION, 2)
    assert (line["kind"], line["outcome"], line["target"]) == (
        "request",
        "failed",
        f"https://{HOST}/page",
    )
    assert line["error"].startswith("host_mismatch: ")
    assert web.seen == []


def test_each_session_has_a_file_of_its_own_numbered_from_nought(
    proxy: RecordingProxy, tmp_path: Path
) -> None:
    first = proxy.open_session("researcher-1")
    second = proxy.open_session("researcher-2", tmp_path / "second-records")
    fetch(proxy, first, "/page")
    fetch(proxy, second, "/chunked")
    _refused_tunnel(proxy, first, "blocked.example:443")
    one = assert_a_whole_record(first.records, "researcher-1")
    two = assert_a_whole_record(second.records, "researcher-2")
    assert [line["seq"] for line in one] == [0, 1, 2]
    assert [line["seq"] for line in two] == [0, 1]
    assert sorted(path.name for path in (first.records / PAGES_DIR).iterdir()) == [PAGE_SHA256]
    assert sorted(path.name for path in (second.records / PAGES_DIR).iterdir()) == [PAGE_SHA256]
    assert {line["session"] for line in lines(proxy)} == {"researcher-1", "researcher-2"}


def test_a_caller_turned_away_writes_nothing_in_any_session_s_record(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    ask_for_tunnel(proxy, f"{HOST}:443", None)[1].close()
    ask_for_tunnel(proxy, f"{HOST}:443", basic(SESSION, "not-the-token"))[1].close()
    ask_for_tunnel(proxy, f"{HOST}:443", basic("someone-else", grant.token))[1].close()
    assert (grant.records / REQUESTS_FILE).read_bytes() == b""
    assert [line["kind"] for line in lines(proxy)] == ["caller", "caller", "caller"]


def test_a_request_with_no_readable_first_line_stays_in_the_journal_alone(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    answer, sock = ask_for_tunnel(
        proxy, f"{HOST}:443", basic(grant.session, grant.token), first_line="CONNECT"
    )
    sock.close()
    assert answer.status == 400
    assert session_lines(proxy) == []
    (line,) = lines(proxy)
    assert (line["session"], line["kind"], line["reason"]) == (SESSION, "tunnel", "shape")


def test_once_a_session_s_line_cannot_be_written_nothing_is_relayed_any_more(
    proxy: RecordingProxy, grant: SessionGrant, monkeypatch: pytest.MonkeyPatch, web: Web
) -> None:
    descriptor = proxy._session_records[SESSION].descriptor
    write_all = proxy_module._write_all
    refusing: list[bool] = []

    def failing(where: int, data: bytes) -> None:
        if where == descriptor and refusing:
            raise OSError("the disk refuses")
        write_all(where, data)

    monkeypatch.setattr(proxy_module, "_write_all", failing)
    with tunnel(proxy, grant) as secure:
        refusing.append(True)
        answer = get(secure, "/page")
    assert answer.status == 502
    assert PAGE[:64] not in answer.body
    assert _refused_tunnel(proxy, grant, f"{HOST}:443") == 502
    # the tunnel's own line goes with its first request's, so neither could be written
    assert session_lines(proxy) == []
    assert len(web.seen) == 1


def test_a_directory_that_already_holds_the_session_s_other_records_is_used(
    proxy: RecordingProxy, tmp_path: Path
) -> None:
    directory = tmp_path / "session-records"
    directory.mkdir(mode=0o700)
    (directory / "web_calls.jsonl").write_bytes(b"")
    grant = proxy.open_session(SESSION, directory)
    fetch(proxy, grant, "/page")
    assert sorted(path.name for path in directory.iterdir()) == sorted(
        [PAGES_DIR, "web_calls.jsonl", REQUESTS_FILE]
    )
    assert (directory / "web_calls.jsonl").read_bytes() == b""
    assert len(assert_a_whole_record(directory, SESSION)) == 2


@pytest.mark.parametrize("held", [REQUESTS_FILE, PAGES_DIR])
def test_a_directory_that_holds_a_record_of_the_proxy_s_already_is_refused(
    proxy: RecordingProxy, tmp_path: Path, held: str
) -> None:
    directory = tmp_path / "session-records"
    directory.mkdir()
    if held == PAGES_DIR:
        (directory / held).mkdir()
    else:
        (directory / held).write_bytes(b"what was there\n")
    with pytest.raises(ProxyError):
        proxy.open_session(SESSION, directory)
    if held == REQUESTS_FILE:
        assert (directory / held).read_bytes() == b"what was there\n"
    assert proxy.configuration()["fixtures"] == [HOST]
    # nothing was opened under the name: a caller showing it is turned away
    ask_for_tunnel(proxy, f"{HOST}:443", basic(SESSION, "x"))[1].close()
    assert [line["kind"] for line in lines(proxy)] == ["caller"]


def test_a_link_for_a_record_directory_is_refused(proxy: RecordingProxy, tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    with pytest.raises(ProxyError):
        proxy.open_session(SESSION, tmp_path / "link")
    assert list((tmp_path / "real").iterdir()) == []


def test_a_session_s_name_is_opened_once_in_a_proxy_s_life(
    proxy: RecordingProxy, tmp_path: Path
) -> None:
    proxy.open_session(SESSION)
    proxy.close_session(SESSION)
    with pytest.raises(ProxyError):
        proxy.open_session(SESSION, tmp_path / "elsewhere")
    assert not (tmp_path / "elsewhere").exists()


def test_a_stopped_proxy_opens_no_session(tmp_path: Path, web: Web) -> None:
    with running_proxy(tmp_path, web) as proxy:
        pass
    with pytest.raises(ProxyError):
        proxy.open_session(SESSION)


def test_the_session_s_record_is_of_its_owner_alone(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    fetch(proxy, grant, "/page")
    assert grant.records == session_directory(proxy)
    for path in (grant.records, grant.records / PAGES_DIR):
        assert os.stat(path).st_mode & 0o777 == 0o700
    for path in (grant.records / REQUESTS_FILE, grant.records / PAGES_DIR / PAGE_SHA256):
        assert os.stat(path).st_mode & 0o777 == 0o600
