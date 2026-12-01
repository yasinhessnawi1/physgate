"""A blocked host or URL is refused before anything is asked of the outside, and the refusal kept.

The proxy is the last place a fetch is judged, and the only one that sees what is really sent.
A tunnel is judged by its host, every request inside it by its whole URL, both on the one
reading the block lists use everywhere. What the proxy does not know how to carry (a method
other than ``GET``, a body, a host that is not the tunnel's, a target that is not a path) it
does not carry. In each row the name is never resolved and the stand-in web server hears nothing.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from web_proxy_rig import (
    HOST,
    PUBLIC,
    Names,
    Web,
    ask_for_tunnel,
    basic,
    get,
    lines,
    running_proxy,
    send,
    tunnel,
    web_server,
)

from physgate.web.proxy import RecordingProxy, SessionGrant


@pytest.fixture(scope="module")
def web(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Web]:
    with web_server(tmp_path_factory.mktemp("web")) as running:
        yield running


@pytest.fixture
def names() -> Names:
    return Names([[PUBLIC]])


@pytest.fixture
def proxy(tmp_path: Path, web: Web, names: Names) -> Iterator[RecordingProxy]:
    web.forget()
    with running_proxy(tmp_path, web, resolver=names) as running:
        yield running


@pytest.fixture
def grant(proxy: RecordingProxy) -> SessionGrant:
    return proxy.open_session("researcher-1")


TUNNELS_REFUSED: tuple[tuple[str, str, str], ...] = (
    # the authority asked for, the reason, the rule
    ("blocked.example:443", "blocked", "host"),
    ("BLOCKED.Example:443", "blocked", "host"),
    ("blocked.example.:443", "blocked", "host"),
    ("www.blocked.example:443", "blocked", "host"),
    ("a.b.c.blocked.example:443", "blocked", "host"),
    ("blocked%2Eexample:443", "blocked", "host"),
    # the run's own endpoints: the model's host and the base URL's, and every name beneath
    ("api.anthropic.com:443", "blocked", "endpoint_host"),
    ("API.Anthropic.COM:443", "blocked", "endpoint_host"),
    ("api.anthropic.com.:443", "blocked", "endpoint_host"),
    ("beneath.api.anthropic.com:443", "blocked", "endpoint_host"),
    ("gateway.corp.example:443", "blocked", "endpoint_host"),
    ("x.gateway.corp.example:443", "blocked", "endpoint_host"),
    # an address in any spelling, and the names of this machine
    ("127.0.0.1:443", "blocked", "ip_literal"),
    ("2130706433:443", "blocked", "ip_literal"),
    ("0x7f.1:443", "blocked", "ip_literal"),
    ("017700000001:443", "blocked", "ip_literal"),
    ("[::1]:443", "blocked", "ip_literal"),
    ("[::ffff:127.0.0.1]:443", "blocked", "ip_literal"),
    ("169.254.169.254:443", "blocked", "ip_literal"),
    (f"{PUBLIC}:443", "blocked", "ip_literal"),
    ("localhost:443", "blocked", "local_name"),
    ("intranet:443", "blocked", "local_name"),
    ("printer.local:443", "blocked", "local_name"),
    ("metadata.google.internal:443", "blocked", "local_name"),
    # spellings with no single reading
    (f"user@{HOST}:443", "blocked", "userinfo"),
    (f"user:secret@{HOST}:443", "blocked", "userinfo"),
    (f"{HOST}:99999", "blocked", "port"),
    (f"{HOST}:44a", "blocked", "port"),
    (f"{HOST}\\@blocked.example:443", "blocked", "userinfo"),
    (f"{HOST}\\blocked.example:443", "blocked", "host_shape"),
    (f"{HOST}/blocked.example:443", "blocked", "host_shape"),
    # a port other than the one a tunnel is opened to, on a host that is otherwise served
    (f"{HOST}:80", "port", ""),
    (f"{HOST}:8443", "port", ""),
    (f"{HOST}:22", "port", ""),
    (f"{HOST}:", "port", ""),
    (HOST, "port", ""),
    ("pages.example:8080", "port", ""),
)


@pytest.mark.parametrize(("authority", "reason", "rule"), TUNNELS_REFUSED)
def test_a_tunnel_that_may_not_be_opened_is_refused_unresolved_and_recorded(
    proxy: RecordingProxy,
    grant: SessionGrant,
    web: Web,
    names: Names,
    authority: str,
    reason: str,
    rule: str,
) -> None:
    answer, sock = ask_for_tunnel(proxy, authority, basic(grant.session, grant.token))
    sock.close()
    assert answer.status == 403
    assert answer.body == f"recording proxy: refused ({reason})\n".encode()
    (line,) = lines(proxy)
    assert (line["session"], line["kind"], line["outcome"]) == ("researcher-1", "tunnel", "refused")
    assert (line["reason"], line["rule"], line["method"]) == (reason, rule, "CONNECT")
    assert line["asked"] == authority
    assert names.asked == []
    assert web.seen == []


def test_a_refusal_names_the_entry_and_the_list_in_the_record_and_not_to_the_session(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    answer, sock = ask_for_tunnel(
        proxy, "www.blocked.example:443", basic(grant.session, grant.token)
    )
    sock.close()
    assert b"blocked.example" not in answer.body
    assert b"rows" not in answer.body
    (line,) = lines(proxy)
    assert (line["rule"], line["entry"], line["source"]) == ("host", "blocked.example", "rows")


REQUESTS_BLOCKED: tuple[tuple[str, str], ...] = (
    # the target asked for inside a tunnel to the served host, the rule
    ("/secret-owner", "prefix"),
    ("/secret-owner/answers.md", "prefix"),
    ("/Secret-Owner/answers.md", "prefix"),
    ("/secret-owner-and-more/x", "prefix"),
    ("/public/../secret-owner/x", "prefix"),
    ("/./secret-owner/x", "prefix"),
    ("//secret-owner/x", "prefix"),
    ("/%73ecret-owner/x", "prefix"),
    ("/secret%2Downer/x", "prefix"),
    ("/secret-owner?page=2", "prefix"),
    ("/public%2F..%2Fsecret-owner", "path_ambiguous"),
    ("/public%5C..%5Csecret-owner", "path_ambiguous"),
    ("/public/%2e%2e%2fsecret-owner", "path_ambiguous"),
    ("/%252e%252e/secret-owner", "path_ambiguous"),
    ("/page%00", "path_ambiguous"),
    ("/page%", "path_encoding"),
    ("/page%zz", "path_encoding"),
    ("/page\\..\\secret-owner", "backslash"),
)


@pytest.mark.parametrize(("target", "rule"), REQUESTS_BLOCKED)
def test_a_request_for_a_blocked_url_is_refused_inside_an_open_tunnel(
    proxy: RecordingProxy, grant: SessionGrant, web: Web, target: str, rule: str
) -> None:
    with tunnel(proxy, grant) as secure:
        answer = get(secure, target)
    assert answer.status == 403
    assert answer.body == b"recording proxy: refused (blocked)\n"
    last = lines(proxy)[-1]
    assert (last["kind"], last["outcome"], last["reason"], last["rule"]) == (
        "request",
        "refused",
        "blocked",
        rule,
    )
    assert (last["method"], last["asked"]) == ("GET", f"https://{HOST}{target}")
    assert web.seen == []


def test_an_allowed_path_beside_a_blocked_one_is_carried(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    with tunnel(proxy, grant) as secure:
        assert get(secure, "/secret/owner").status == 404
    assert [asked["target"] for asked in web.seen] == ["/secret/owner"]


def test_a_refused_request_ends_its_tunnel(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    with tunnel(proxy, grant) as secure:
        assert get(secure, "/secret-owner/x").status == 403
        secure.settimeout(10)
        # the proxy has closed the tunnel: the next request meets its end, or on some systems
        # a reset for the bytes it was sent after closing; either way no answer comes back
        try:
            secure.sendall(f"GET /page HTTP/1.1\r\nHost: {HOST}\r\n\r\n".encode())
            assert secure.recv(65536) == b""
        except (BrokenPipeError, ConnectionResetError):
            pass
    assert web.seen == []


def _raw(*request_lines: str, body: bytes = b"") -> bytes:
    return "\r\n".join(request_lines).encode("latin-1") + b"\r\n\r\n" + body


SHAPES_REFUSED: tuple[tuple[str, bytes, int, str], ...] = (
    # what is wrong, the bytes sent inside the tunnel, the status, the reason
    ("a POST", _raw("POST /page HTTP/1.1", f"Host: {HOST}", "Content-Length: 0"), 405, "method"),
    ("a HEAD", _raw("HEAD /page HTTP/1.1", f"Host: {HOST}"), 405, "method"),
    ("a PUT", _raw("PUT /page HTTP/1.1", f"Host: {HOST}", "Content-Length: 0"), 405, "method"),
    ("a DELETE", _raw("DELETE /page HTTP/1.1", f"Host: {HOST}"), 405, "method"),
    ("an OPTIONS", _raw("OPTIONS * HTTP/1.1", f"Host: {HOST}"), 405, "method"),
    (
        "a tunnel inside the tunnel",
        _raw("CONNECT blocked.example:443 HTTP/1.1", "Host: blocked.example:443"),
        405,
        "method",
    ),
    (
        "a body announced by its length",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", "Content-Length: 5", body=b"hello"),
        403,
        "body",
    ),
    (
        "a length given twice",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", "Content-Length: 0", "Content-Length: 0"),
        403,
        "body",
    ),
    (
        "a body announced in chunks",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", "Transfer-Encoding: chunked"),
        403,
        "body",
    ),
    (
        "a change of protocol",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", "Upgrade: websocket", "Connection: Upgrade"),
        403,
        "body",
    ),
    (
        "a wait for leave to send a body",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", "Expect: 100-continue"),
        403,
        "body",
    ),
    ("no host named", _raw("GET /page HTTP/1.1", "User-Agent: the rows"), 403, "host_mismatch"),
    (
        "another host named",
        _raw("GET /page HTTP/1.1", "Host: blocked.example"),
        403,
        "host_mismatch",
    ),
    (
        "another allowed host named",
        _raw("GET /page HTTP/1.1", "Host: pages.example"),
        403,
        "host_mismatch",
    ),
    (
        "the host named twice",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", f"Host: {HOST}"),
        403,
        "host_mismatch",
    ),
    (
        "the host with another port",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}:8443"),
        403,
        "host_mismatch",
    ),
    (
        "the host with a user before it",
        _raw("GET /page HTTP/1.1", f"Host: user@{HOST}"),
        403,
        "host_mismatch",
    ),
    (
        "a whole URL as the target",
        _raw("GET https://blocked.example/answers HTTP/1.1", f"Host: {HOST}"),
        400,
        "shape",
    ),
    (
        "a whole URL of the tunnel's own host as the target",
        _raw(f"GET https://{HOST}/page HTTP/1.1", f"Host: {HOST}"),
        400,
        "shape",
    ),
    ("a target with a fragment", _raw("GET /page#part HTTP/1.1", f"Host: {HOST}"), 400, "shape"),
    ("a target with a space", _raw("GET /pa ge HTTP/1.1", f"Host: {HOST}"), 400, "shape"),
    ("an older protocol", _raw("GET /page HTTP/1.0", f"Host: {HOST}"), 400, "shape"),
    ("a method in small letters", _raw("get /page HTTP/1.1", f"Host: {HOST}"), 400, "shape"),
    (
        "a header line folded onto the next",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", "X-Note: one", " two"),
        400,
        "shape",
    ),
    (
        "a header line with no colon",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", "no colon here"),
        400,
        "shape",
    ),
    (
        "a line ended by a bare line feed",
        b"GET /page HTTP/1.1\nHost: " + HOST.encode() + b"\r\n\r\n",
        400,
        "shape",
    ),
    (
        "a second request sent with the first",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}") + _raw("GET /page HTTP/1.1", f"Host: {HOST}"),
        400,
        "shape",
    ),
    (
        "more header lines than are read",
        _raw("GET /page HTTP/1.1", f"Host: {HOST}", *[f"X-Line-{n}: {n}" for n in range(80)]),
        400,
        "shape",
    ),
)


@pytest.mark.parametrize(
    ("request_bytes", "status", "reason"),
    [row[1:] for row in SHAPES_REFUSED],
    ids=[row[0] for row in SHAPES_REFUSED],
)
def test_what_the_proxy_does_not_know_how_to_carry_is_not_carried(
    proxy: RecordingProxy,
    grant: SessionGrant,
    web: Web,
    request_bytes: bytes,
    status: int,
    reason: str,
) -> None:
    with tunnel(proxy, grant) as secure:
        answer = send(secure, request_bytes)
    assert answer.status == status
    assert answer.body == f"recording proxy: refused ({reason})\n".encode()
    last = lines(proxy)[-1]
    assert (last["session"], last["kind"], last["outcome"], last["reason"]) == (
        "researcher-1",
        "request",
        "refused",
        reason,
    )
    assert web.seen == []


def test_a_cookie_or_a_credential_of_the_session_is_not_passed_on(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    with tunnel(proxy, grant) as secure:
        answer = get(
            secure,
            "/page",
            more=[
                "Cookie: session=abc",
                "Authorization: Bearer of-the-session",
                "X-Carried: design values",
                "Referer: https://elsewhere.example/",
                "Accept: text/html",
                "Accept-Encoding: gzip, br",
            ],
        )
    assert answer.status == 200
    (asked,) = web.seen
    assert asked["headers"] == {
        "host": HOST,
        "user-agent": "the rows",
        "accept": "text/html",
        "accept-encoding": "identity",
        "connection": "close",
    }


def test_the_run_s_endpoints_are_refused_even_with_no_list_at_all(tmp_path: Path, web: Web) -> None:
    web.forget()
    with running_proxy(tmp_path, web, lists=[]) as proxy:
        grant = proxy.open_session("researcher-1")
        for authority in ("api.anthropic.com:443", "gateway.corp.example:443"):
            answer, sock = ask_for_tunnel(proxy, authority, basic(grant.session, grant.token))
            sock.close()
            assert answer.status == 403
        assert [line["rule"] for line in lines(proxy)] == ["endpoint_host", "endpoint_host"]
        assert proxy.configuration()["refused_hosts_of_the_run"] == [
            "api.anthropic.com",
            "gateway.corp.example",
        ]


def test_a_head_longer_than_is_read_is_not_carried(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    long_head = _raw(
        "GET /page HTTP/1.1", f"Host: {HOST}", *[f"X-{n}: {'v' * 4000}" for n in range(12)]
    )
    with tunnel(proxy, grant) as secure, contextlib.suppress(OSError):
        # the proxy may close while the rest of the head is still on its way
        assert send(secure, long_head).status == 400
    last = lines(proxy)[-1]
    assert (last["kind"], last["outcome"], last["reason"]) == ("request", "refused", "shape")
    assert web.seen == []
