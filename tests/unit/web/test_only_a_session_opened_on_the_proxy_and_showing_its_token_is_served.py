"""Only a session opened on the proxy, showing the token made for it, is served.

The proxy listens on this machine's loopback, where any process of the machine could knock. A
session's shell must get nothing from it: no tunnel, no hint of what is blocked, no request
made on its behalf. So a caller is asked for its session's token before the proxy reads what
it wants, and every caller turned away leaves a record that holds neither a token nor a target.
"""

from __future__ import annotations

import base64
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest
from web_proxy_rig import (
    HOST,
    PAGE,
    Web,
    ask_for_tunnel,
    basic,
    everything_kept,
    fetch,
    get,
    lines,
    running_proxy,
    tunnel,
    web_server,
)

from physgate.web.proxy import LISTEN_ADDRESS, ProxyError, RecordingProxy, SessionGrant

AUTHORITY = f"{HOST}:443"


@pytest.fixture(scope="module")
def web(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Web]:
    with web_server(tmp_path_factory.mktemp("web")) as running:
        yield running


@pytest.fixture
def proxy(tmp_path: Path, web: Web) -> Iterator[RecordingProxy]:
    web.forget()
    with running_proxy(tmp_path, web) as running:
        yield running


def _turned_away(proxy: RecordingProxy, web: Web, credentials: str | None) -> None:
    """The caller got a 407 and nothing else; the record names no target; nothing was fetched."""
    answer, sock = ask_for_tunnel(proxy, AUTHORITY, credentials)
    sock.close()
    assert answer.status == 407
    assert answer.headers["proxy-authenticate"].startswith("Basic")
    assert answer.body == b"recording proxy: refused (caller)\n"
    (line,) = lines(proxy)
    assert (line["kind"], line["outcome"], line["reason"]) == ("caller", "refused", "caller")
    assert (line["session"], line["asked"], line["url"], line["method"]) == ("", "", "", "")
    assert web.seen == []


def test_a_caller_that_shows_nothing_is_turned_away(proxy: RecordingProxy, web: Web) -> None:
    proxy.open_session("researcher-1")
    _turned_away(proxy, web, None)


def test_a_caller_is_turned_away_while_no_session_is_open(proxy: RecordingProxy, web: Web) -> None:
    _turned_away(proxy, web, basic("researcher-1", "any-token-at-all"))


def test_a_wrong_token_is_turned_away(proxy: RecordingProxy, web: Web) -> None:
    grant = proxy.open_session("researcher-1")
    # one character changed, never into itself: a token's last character is often an "A"
    other = "B" if grant.token[-1] != "B" else "C"
    _turned_away(proxy, web, basic("researcher-1", grant.token[:-1] + other))


def test_a_token_cut_short_or_lengthened_is_turned_away(proxy: RecordingProxy, web: Web) -> None:
    grant = proxy.open_session("researcher-1")
    answer, sock = ask_for_tunnel(proxy, AUTHORITY, basic("researcher-1", grant.token[:-1]))
    sock.close()
    assert answer.status == 407
    answer, sock = ask_for_tunnel(proxy, AUTHORITY, basic("researcher-1", grant.token + "A"))
    sock.close()
    assert answer.status == 407
    answer, sock = ask_for_tunnel(proxy, AUTHORITY, basic("researcher-1", ""))
    sock.close()
    assert answer.status == 407
    assert web.seen == []


def test_one_session_s_token_does_not_serve_under_another_s_name(
    proxy: RecordingProxy, web: Web
) -> None:
    first = proxy.open_session("researcher-1")
    proxy.open_session("researcher-2")
    _turned_away(proxy, web, basic("researcher-2", first.token))


def test_a_token_under_a_name_no_session_has_is_turned_away(
    proxy: RecordingProxy, web: Web
) -> None:
    grant = proxy.open_session("researcher-1")
    _turned_away(proxy, web, basic("someone-else", grant.token))


def test_a_closed_session_s_token_is_worth_nothing(proxy: RecordingProxy, web: Web) -> None:
    grant = proxy.open_session("researcher-1")
    proxy.close_session("researcher-1")
    _turned_away(proxy, web, basic("researcher-1", grant.token))


def test_a_token_shown_in_another_scheme_is_turned_away(proxy: RecordingProxy, web: Web) -> None:
    grant = proxy.open_session("researcher-1")
    _turned_away(proxy, web, f"Bearer {grant.token}")


def test_credentials_that_do_not_decode_are_turned_away(proxy: RecordingProxy, web: Web) -> None:
    proxy.open_session("researcher-1")
    _turned_away(proxy, web, "Basic !!!not-base64!!!")


def test_credentials_outside_ascii_are_turned_away(proxy: RecordingProxy, web: Web) -> None:
    proxy.open_session("researcher-1")
    _turned_away(proxy, web, "Basic " + base64.b64encode("researcher-1:tökén".encode()).decode())


def test_two_credential_lines_are_turned_away_even_when_one_is_right(
    proxy: RecordingProxy, web: Web
) -> None:
    grant = proxy.open_session("researcher-1")
    right = basic(grant.session, grant.token)
    answer, sock = ask_for_tunnel(
        proxy, AUTHORITY, right, more=[f"Proxy-Authorization: {basic('researcher-1', 'x')}"]
    )
    sock.close()
    assert answer.status == 407
    assert web.seen == []


@pytest.mark.parametrize(
    "first_line",
    [
        f"GET http://{HOST}/page HTTP/1.1",
        f"GET https://{HOST}/page HTTP/1.1",
        "GET /page HTTP/1.1",
        f"POST http://{HOST}/page HTTP/1.1",
        "OPTIONS * HTTP/1.1",
        "not a request at all",
    ],
)
def test_a_caller_without_a_token_is_turned_away_whatever_it_asks(
    proxy: RecordingProxy, web: Web, first_line: str
) -> None:
    proxy.open_session("researcher-1")
    answer, sock = ask_for_tunnel(proxy, AUTHORITY, None, first_line=first_line)
    sock.close()
    assert answer.status == 407
    (line,) = lines(proxy)
    assert (line["kind"], line["reason"], line["asked"], line["method"]) == (
        "caller",
        "caller",
        "",
        "",
    )
    assert web.seen == []


def test_a_caller_told_no_does_not_learn_whether_its_target_is_blocked(
    proxy: RecordingProxy,
) -> None:
    proxy.open_session("researcher-1")
    blocked, sock = ask_for_tunnel(proxy, "blocked.example:443", None)
    sock.close()
    allowed, sock = ask_for_tunnel(proxy, AUTHORITY, None)
    sock.close()
    assert (
        (blocked.status, blocked.body)
        == (allowed.status, allowed.body)
        == (
            407,
            b"recording proxy: refused (caller)\n",
        )
    )


@pytest.mark.parametrize(
    "first_line",
    [
        f"GET http://{HOST}/page HTTP/1.1",
        f"GET https://{HOST}/page HTTP/1.1",
        f"POST https://{HOST}/page HTTP/1.1",
        f"HEAD http://{HOST}/page HTTP/1.1",
    ],
)
def test_a_session_that_asks_for_anything_but_a_tunnel_is_refused_and_recorded(
    proxy: RecordingProxy, web: Web, first_line: str
) -> None:
    grant = proxy.open_session("researcher-1")
    answer, sock = ask_for_tunnel(
        proxy, AUTHORITY, basic(grant.session, grant.token), first_line=first_line
    )
    sock.close()
    assert answer.status == 405
    (line,) = lines(proxy)
    assert (line["session"], line["kind"], line["outcome"], line["reason"], line["method"]) == (
        "researcher-1",
        "tunnel",
        "refused",
        "method",
        first_line.split(" ")[0],
    )
    assert web.seen == []


def test_the_session_it_was_opened_for_is_served(proxy: RecordingProxy, web: Web) -> None:
    grant = proxy.open_session("researcher-1")
    answer = fetch(proxy, grant, "/page")
    assert (answer.status, answer.body) == (200, PAGE)
    opened, relayed = lines(proxy)
    assert (opened["session"], opened["kind"], opened["outcome"]) == (
        "researcher-1",
        "tunnel",
        "opened",
    )
    assert (relayed["session"], relayed["kind"], relayed["outcome"]) == (
        "researcher-1",
        "request",
        "relayed",
    )


def test_a_session_closed_while_its_tunnel_is_open_gets_nothing_more(
    proxy: RecordingProxy, web: Web
) -> None:
    grant = proxy.open_session("researcher-1")
    with tunnel(proxy, grant) as secure:
        assert get(secure, "/page").status == 200
        web.forget()
        proxy.close_session("researcher-1")
        answer = get(secure, "/page")
    assert answer.status == 407
    assert answer.body == b"recording proxy: refused (caller)\n"
    last = lines(proxy)[-1]
    assert (last["kind"], last["outcome"], last["reason"]) == ("request", "refused", "caller")
    assert web.seen == []


def test_stopping_the_proxy_closes_every_session(tmp_path: Path, web: Web) -> None:
    web.forget()
    with running_proxy(tmp_path, web) as proxy:
        grant = proxy.open_session("researcher-1")
        with tunnel(proxy, grant) as secure:
            proxy.stop()
            answer = get(secure, "/page")
    assert answer.status != 200
    assert PAGE not in answer.body
    assert web.seen == []


def test_the_token_is_in_no_record_and_is_not_passed_on(proxy: RecordingProxy, web: Web) -> None:
    grant = proxy.open_session("researcher-1")
    assert fetch(proxy, grant, "/page").status == 200
    answer, sock = ask_for_tunnel(proxy, AUTHORITY, basic("researcher-1", grant.token + "x"))
    sock.close()
    assert answer.status == 407
    kept = everything_kept(proxy)
    assert grant.token.encode() not in kept
    assert base64.b64encode(f"researcher-1:{grant.token}".encode()) not in kept
    assert grant.token not in repr(grant)
    assert grant.token not in str(proxy.configuration())
    (asked,) = web.seen
    assert "proxy-authorization" not in asked["headers"]
    assert grant.token not in str(asked)


def test_each_session_is_given_a_token_of_its_own(proxy: RecordingProxy) -> None:
    grants = [proxy.open_session(f"researcher-{n}") for n in range(8)]
    tokens = {grant.token for grant in grants}
    assert len(tokens) == 8
    assert all(len(token) >= 43 for token in tokens)
    with pytest.raises(ProxyError):
        proxy.open_session("researcher-0")


def test_a_grant_names_the_loopback_address_and_the_session(proxy: RecordingProxy) -> None:
    grant = proxy.open_session("researcher-1")
    assert isinstance(grant, SessionGrant)
    assert grant.proxy_url == f"http://researcher-1:{grant.token}@127.0.0.1:{proxy.port}"


@pytest.mark.parametrize("name", ["", "a b", "a:b", "a@b", "a/b", "é", "x" * 65, "a\nb"])
def test_a_session_s_name_is_plain_or_the_session_is_not_opened(
    proxy: RecordingProxy, name: str
) -> None:
    with pytest.raises(ProxyError):
        proxy.open_session(name)


def test_the_proxy_listens_on_loopback_only_on_a_port_the_system_picked(
    proxy: RecordingProxy,
) -> None:
    address, port = proxy.listening_at
    assert address == LISTEN_ADDRESS == "127.0.0.1"
    assert port == proxy.port
    assert port >= 1024
    assert proxy.configuration()["listen"] == "127.0.0.1"


def test_a_stopped_proxy_no_longer_listens(tmp_path: Path) -> None:
    with running_proxy(tmp_path) as proxy:
        port = proxy.port
    with pytest.raises(OSError), socket.create_connection(("127.0.0.1", port), timeout=5):
        pass
    with pytest.raises(ProxyError):
        proxy.open_session("researcher-1")
