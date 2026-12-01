"""A name is resolved once per tunnel, and only an address that was judged is connected to.

A name on no list may still point at this machine, the network around it or a cloud's metadata
service, and it may point somewhere else the second time it is asked. So the proxy asks once,
when the tunnel is asked for, judges every address it was given, connects to a judged address
written as an address, checks which address the connection really reached and the host's
certificate, and only then tells the session the tunnel is open. Every request in the tunnel
goes to that same address; the name is never asked again inside it. A row here never reaches
the outside: the name is given its addresses by the row, and the connection is made by the row.
"""

from __future__ import annotations

import socket
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from web_proxy_rig import (
    ENDPOINTS,
    HOST,
    PAGE,
    PUBLIC,
    SESSION,
    Names,
    Web,
    ask_for_tunnel,
    basic,
    fetch,
    get,
    lines,
    running_proxy,
    session_lines,
    tunnel,
    web_server,
)

from physgate.web import proxy as proxy_module
from physgate.web.blocklist import BlockListError, read_block_list
from physgate.web.proxy import Fixture, ProxyError, RecordingProxy

NAME = "pages.example"
Dialled = list[tuple[str, int]]


@pytest.fixture(scope="module")
def web(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Web]:
    with web_server(tmp_path_factory.mktemp("web")) as running:
        yield running


@pytest.fixture
def dialled(monkeypatch: pytest.MonkeyPatch) -> Dialled:
    """Every connection the proxy tries is kept here, and none is made."""
    calls: Dialled = []

    def refuse(address: str, port: int, timeout: float) -> socket.socket:
        calls.append((address, port))
        raise ConnectionRefusedError("the row lets no connection out")

    monkeypatch.setattr(proxy_module, "_dial", refuse)
    return calls


def _ask(root: Path, names: Names, **given: Any) -> dict[str, Any]:
    """Ask a new proxy for a tunnel to :data:`NAME`; the tunnel's journal line, with the answer.

    The session's own line for it is under ``"own"``.
    """
    with running_proxy(root, resolver=names, **given) as proxy:
        grant = proxy.open_session(SESSION)
        answer, sock = ask_for_tunnel(proxy, f"{NAME}:443", basic(grant.session, grant.token))
        sock.close()
        line = lines(proxy)[-1]
        (own,) = session_lines(proxy)
    line["answered"] = answer.status
    line["answer_body"] = answer.body
    line["own"] = own
    return line


ADDRESSES_REFUSED: tuple[tuple[Sequence[str], str], ...] = (
    # what the name resolved to, the class the record names
    (["127.0.0.1"], "loopback"),
    (["127.8.9.10"], "loopback"),
    (["::1"], "loopback"),
    (["::ffff:127.0.0.1"], "loopback"),
    (["64:ff9b::7f00:1"], "loopback"),
    (["2002:7f00:1::"], "loopback"),
    (["10.1.2.3"], "private"),
    (["172.16.5.5"], "private"),
    (["192.168.0.10"], "private"),
    (["fd00::5"], "private"),
    (["::ffff:10.0.0.1"], "private"),
    (["100.64.1.1"], "shared"),
    (["169.254.10.10"], "link_local"),
    (["fe80::1"], "link_local"),
    (["fe80::1%en0"], "link_local"),
    (["169.254.169.254"], "metadata"),
    (["169.254.170.2"], "metadata"),
    (["100.100.100.200"], "metadata"),
    (["168.63.129.16"], "metadata"),
    (["fd00:ec2::254"], "metadata"),
    (["::ffff:169.254.169.254"], "metadata"),
    (["0.0.0.0"], "unspecified"),
    (["::"], "unspecified"),
    (["224.0.0.1"], "multicast"),
    (["192.0.2.5"], "reserved"),
    (["240.0.0.1"], "reserved"),
    (["not an address"], "unreadable"),
    (["2130706433"], "unreadable"),
    ([""], "unreadable"),
    # one refused address among public ones refuses the name, wherever it stands
    ([PUBLIC, "10.0.0.5"], "private"),
    (["10.0.0.5", PUBLIC], "private"),
    ([PUBLIC, "2606:4700::1111", "127.0.0.1"], "loopback"),
    ([PUBLIC, "169.254.169.254", PUBLIC], "metadata"),
    ([PUBLIC, "not an address"], "unreadable"),
)


@pytest.mark.parametrize(("addresses", "kind"), ADDRESSES_REFUSED)
def test_a_name_that_resolves_to_a_refused_address_is_never_connected_to(
    tmp_path: Path, dialled: Dialled, addresses: Sequence[str], kind: str
) -> None:
    names = Names([addresses])
    line = _ask(tmp_path, names)
    assert line["answered"] == 403
    assert line["answer_body"] == b"recording proxy: refused (address)\n"
    assert (line["kind"], line["outcome"], line["reason"]) == ("tunnel", "refused", "address")
    assert line["detail"] == f"the name resolved to a {kind} address"
    assert line["addresses"] == list(addresses)
    assert (line["asked"], line["url"]) == (f"{NAME}:443", NAME)
    refused = next(a for a in addresses if a not in (PUBLIC, "2606:4700::1111"))
    assert (line["rule"], line["entry"], line["refused_address"]) == ("address", kind, refused)
    own = line["own"]
    assert (own["kind"], own["outcome"], own["rule"], own["entry"]) == (
        "connect",
        "refused",
        "address",
        kind,
    )
    assert (own["target"], own["address"], own["error"]) == (f"{NAME}:443", refused, None)
    assert names.asked == [(NAME, 443)]
    assert dialled == []


@pytest.mark.parametrize(
    "answer",
    [[], [PUBLIC] * 17, OSError("no such name"), ValueError("a resolver that broke")],
    ids=["no address", "more addresses than are read", "no such name", "a resolver that broke"],
)
def test_a_name_that_does_not_resolve_cleanly_is_never_connected_to(
    tmp_path: Path, dialled: Dialled, answer: Sequence[str] | Exception
) -> None:
    names = Names([answer])
    line = _ask(tmp_path, names)
    assert line["answered"] == 403
    assert (line["outcome"], line["reason"]) == ("refused", "resolution")
    own = line["own"]
    assert (own["outcome"], own["rule"], own["address"]) == ("failed", None, None)
    assert own["error"].startswith("resolution: ")
    assert names.asked == [(NAME, 443)]
    assert dialled == []


def test_the_connection_goes_to_the_judged_address_and_never_to_the_name(
    tmp_path: Path, dialled: Dialled
) -> None:
    names = Names([[PUBLIC, "2606:4700::1111"]])
    line = _ask(tmp_path, names)
    assert names.asked == [(NAME, 443)]
    assert dialled == [(PUBLIC, 443), ("2606:4700::1111", 443)]
    assert (line["answered"], line["outcome"], line["reason"]) == (502, "failed", "upstream")
    assert line["addresses"] == [PUBLIC, "2606:4700::1111"]
    assert (line["own"]["outcome"], line["own"]["address"]) == ("failed", None)


def test_a_name_that_changes_its_answer_is_judged_again_on_the_next_tunnel(
    tmp_path: Path, dialled: Dialled
) -> None:
    names = Names([[PUBLIC], ["127.0.0.1"]])
    credentials: list[str] = []
    with running_proxy(tmp_path, resolver=names) as proxy:
        grant = proxy.open_session(SESSION)
        credentials.append(basic(grant.session, grant.token))
        first, sock = ask_for_tunnel(proxy, f"{NAME}:443", credentials[0])
        sock.close()
        assert names.asked == [(NAME, 443)]
        assert dialled == [(PUBLIC, 443)]
        second, sock = ask_for_tunnel(proxy, f"{NAME}:443", credentials[0])
        sock.close()
        kept = lines(proxy)
    assert (first.status, second.status) == (502, 403)
    assert names.asked == [(NAME, 443), (NAME, 443)]
    assert dialled == [(PUBLIC, 443)]
    assert (kept[-1]["reason"], kept[-1]["addresses"]) == ("address", ["127.0.0.1"])


def test_a_tunnel_is_not_opened_before_its_name_is_resolved_judged_and_connected_to(
    tmp_path: Path, dialled: Dialled
) -> None:
    names = Names([[PUBLIC]])
    with running_proxy(tmp_path, resolver=names) as proxy:
        grant = proxy.open_session(SESSION)
        answer, sock = ask_for_tunnel(proxy, f"{NAME}:443", basic(grant.session, grant.token))
        sock.close()
        kept = lines(proxy)
    assert answer.status == 502
    assert names.asked == [(NAME, 443)]
    assert dialled == [(PUBLIC, 443)]
    assert [(line["kind"], line["outcome"]) for line in kept] == [("tunnel", "failed")]


def test_a_connection_that_reached_another_address_than_judged_is_dropped(
    tmp_path: Path, web: Web, monkeypatch: pytest.MonkeyPatch
) -> None:
    web.forget()
    calls: Dialled = []

    def astray(address: str, port: int, timeout: float) -> socket.socket:
        calls.append((address, port))
        return socket.create_connection(("127.0.0.1", web.port), timeout=timeout)

    monkeypatch.setattr(proxy_module, "_dial", astray)
    line = _ask(tmp_path, Names([[PUBLIC]]))
    assert calls == [(PUBLIC, 443)]
    assert (line["answered"], line["outcome"], line["reason"]) == (502, "failed", "peer")
    assert line["connected"] == "127.0.0.1"
    assert (line["own"]["outcome"], line["own"]["address"]) == ("failed", None)
    assert web.seen == []


class _Claiming(socket.socket):
    """A connection to the stand-in that says it reached the address it was asked for."""

    claimed: tuple[str, int] = ("", 0)

    def getpeername(self) -> tuple[str, int]:
        return self.claimed


def _through_to(web: Web, calls: Dialled) -> Callable[[str, int, float], socket.socket]:
    def dial(address: str, port: int, timeout: float) -> socket.socket:
        calls.append((address, port))
        real = socket.create_connection(("127.0.0.1", web.port), timeout=timeout)
        claiming = _Claiming(fileno=real.detach())
        claiming.claimed = (address, port)
        return claiming

    return dial


def test_a_host_whose_certificate_no_public_authority_signed_is_not_trusted(
    tmp_path: Path, web: Web, monkeypatch: pytest.MonkeyPatch
) -> None:
    web.forget()
    calls: Dialled = []
    monkeypatch.setattr(proxy_module, "_dial", _through_to(web, calls))
    with running_proxy(tmp_path, resolver=Names([[PUBLIC]])) as proxy:
        grant = proxy.open_session(SESSION)
        answer, sock = ask_for_tunnel(proxy, f"{HOST}:443", basic(grant.session, grant.token))
        sock.close()
        line = lines(proxy)[-1]
    assert calls == [(PUBLIC, 443)]
    assert (answer.status, line["kind"], line["outcome"]) == (502, "tunnel", "failed")
    assert (line["reason"], line["detail"]) == (
        "upstream",
        "the host's certificate or handshake failed",
    )
    assert web.seen == []


def test_a_certificate_for_another_name_is_not_trusted_even_from_a_trusted_authority(
    tmp_path: Path, web: Web, monkeypatch: pytest.MonkeyPatch
) -> None:
    web.forget()
    calls: Dialled = []
    monkeypatch.setattr(proxy_module, "_dial", _through_to(web, calls))
    with running_proxy(tmp_path, resolver=Names([[PUBLIC]])) as proxy:
        # the rows' own authority, trusted here as a public one would be
        proxy._upstream.load_verify_locations(str(web.ca_file))
        grant = proxy.open_session(SESSION)
        wrong_name, sock = ask_for_tunnel(proxy, f"{NAME}:443", basic(grant.session, grant.token))
        sock.close()
        assert web.seen == []
        with tunnel(proxy, grant, HOST) as secure:
            right_name = get(secure, "/page")
        kept = lines(proxy)
    assert calls == [(PUBLIC, 443), (PUBLIC, 443)]
    assert (wrong_name.status, kept[0]["reason"]) == (502, "upstream")
    assert (right_name.status, right_name.body) == (200, PAGE)
    assert (kept[-1]["outcome"], kept[-1]["connected"], kept[-1]["addresses"]) == (
        "relayed",
        PUBLIC,
        [PUBLIC],
    )
    assert kept[-1]["fixture"] is False
    assert [asked["headers"]["host"] for asked in web.seen] == [HOST]


def test_every_request_in_a_tunnel_goes_to_the_address_judged_for_it_and_none_resolves(
    tmp_path: Path, web: Web, monkeypatch: pytest.MonkeyPatch
) -> None:
    web.forget()
    calls: Dialled = []
    monkeypatch.setattr(proxy_module, "_dial", _through_to(web, calls))
    names = Names([[PUBLIC], ["127.0.0.1"]])
    with running_proxy(tmp_path, resolver=names) as proxy:
        proxy._upstream.load_verify_locations(str(web.ca_file))
        grant = proxy.open_session(SESSION)
        with tunnel(proxy, grant, HOST) as secure:
            answers = [get(secure, "/page"), get(secure, "/page?again=1"), get(secure, "/page")]
        own = session_lines(proxy)
    assert [answer.status for answer in answers] == [200, 200, 200]
    assert names.asked == [(HOST, 443)]
    # one connection when the tunnel opened, serving the first request; one per later request
    assert calls == [(PUBLIC, 443)] * 3
    assert [(line["kind"], line["outcome"], line["address"]) for line in own] == [
        ("connect", "sent", PUBLIC),
        ("request", "sent", PUBLIC),
        ("request", "sent", PUBLIC),
        ("request", "sent", PUBLIC),
    ]


ENDPOINT_ADDRESSES: tuple[tuple[str, str], ...] = (
    # an endpoint of the run written as an address, an address a name resolved to
    ("https://8.8.8.8/v1", "8.8.8.8"),
    ("8.8.8.8", "8.8.8.8"),
    ("https://8.8.8.8:8443", "8.8.8.8"),
    ("https://[2606:4700::1111]/v1", "2606:4700::1111"),
    ("https://[2606:4700::1111]/v1", "2606:4700:0:0:0:0:0:1111"),
)


@pytest.mark.parametrize(("endpoint", "address"), ENDPOINT_ADDRESSES)
def test_a_name_that_resolves_to_an_endpoint_of_the_run_is_never_connected_to(
    tmp_path: Path, dialled: Dialled, endpoint: str, address: str
) -> None:
    line = _ask(tmp_path, Names([[address]]), endpoints=(*ENDPOINTS, endpoint))
    assert (line["answered"], line["outcome"], line["reason"]) == (403, "refused", "address")
    assert line["detail"] == "the name resolved to an endpoint of the run"
    assert (line["rule"], line["entry"]) == ("address", "endpoint")
    assert line["refused_address"] == address
    # the audit cannot tell an endpoint's public address from any other, so the session's line
    # says the tunnel failed and why, and names no address it could judge again
    own = line["own"]
    assert (own["outcome"], own["rule"], own["address"]) == ("failed", None, None)
    assert own["error"] == "address: the name resolved to an endpoint of the run"
    assert dialled == []


def test_the_same_address_is_tried_when_it_is_no_endpoint_of_the_run(
    tmp_path: Path, dialled: Dialled
) -> None:
    line = _ask(tmp_path, Names([["8.8.8.8"]]))
    assert dialled == [("8.8.8.8", 443)]
    assert line["reason"] == "upstream"


@pytest.mark.parametrize(
    "endpoint",
    ["https://2130706433/v1", "https://0x7f.1/", "https://user@api.example/", "ftp://x.example/"],
)
def test_an_endpoint_the_proxy_cannot_read_is_refused_when_the_proxy_is_built(
    tmp_path: Path, endpoint: str
) -> None:
    with pytest.raises((ProxyError, BlockListError)):
        RecordingProxy(records=tmp_path / "records", lists=[], endpoints=[endpoint])
    assert not (tmp_path / "records").exists()


def test_an_endpoint_on_loopback_is_accepted_and_stays_unreachable(
    tmp_path: Path, dialled: Dialled
) -> None:
    endpoints = ("http://127.0.0.1:8123", "http://localhost:8123")
    line = _ask(tmp_path, Names([["127.0.0.1"]]), endpoints=endpoints)
    assert (line["answered"], line["reason"]) == (403, "address")
    assert dialled == []


# -- the fixture table: the one way a name is not resolved, and how narrow it is ---------


@pytest.mark.parametrize(
    "name",
    [
        "pages.example",
        "localhost",
        "test",
        "Fixture.Test",
        "fixture.test.",
        "fixture.tests",
        "x.test.example",
    ],
)
def test_a_fixture_under_any_name_but_a_plain_test_name_is_refused(
    tmp_path: Path, web: Web, name: str
) -> None:
    with pytest.raises(ProxyError):
        RecordingProxy(
            records=tmp_path / "records",
            lists=[],
            endpoints=ENDPOINTS,
            fixtures={name: Fixture(port=web.port, ca_file=web.ca_file)},
        )


@pytest.mark.parametrize("port", [0, -1, 65536])
def test_a_fixture_on_no_port_is_refused(tmp_path: Path, web: Web, port: int) -> None:
    with pytest.raises(ProxyError):
        RecordingProxy(
            records=tmp_path / "records",
            lists=[],
            endpoints=ENDPOINTS,
            fixtures={HOST: Fixture(port=port, ca_file=web.ca_file)},
        )


def test_a_fixture_s_name_is_served_from_loopback_without_being_resolved(
    tmp_path: Path, web: Web
) -> None:
    web.forget()
    names = Names([[PUBLIC]])
    with running_proxy(tmp_path, web, resolver=names) as proxy:
        grant = proxy.open_session(SESSION)
        answer = fetch(proxy, grant, "/page")
        line = lines(proxy)[-1]
    assert (answer.status, answer.body) == (200, PAGE)
    assert names.asked == []
    assert (line["fixture"], line["addresses"], line["connected"]) == (
        True,
        ["127.0.0.1"],
        "127.0.0.1",
    )


def test_a_name_beside_a_fixture_s_is_resolved_and_judged_like_any_other(
    tmp_path: Path, web: Web, dialled: Dialled
) -> None:
    names = Names([["127.0.0.1"]])
    with running_proxy(tmp_path, web, resolver=names) as proxy:
        grant = proxy.open_session(SESSION)
        for name in ("other.test", f"www.{HOST}"):
            answer, sock = ask_for_tunnel(proxy, f"{name}:443", basic(grant.session, grant.token))
            sock.close()
            assert answer.status == 403
        kept = lines(proxy)
    assert names.asked == [("other.test", 443), (f"www.{HOST}", 443)]
    assert [line["reason"] for line in kept] == ["address", "address"]
    assert dialled == []


def test_a_fixture_s_name_on_a_block_list_is_still_refused(tmp_path: Path, web: Web) -> None:
    web.forget()
    blocking = read_block_list(
        b'version = 1\n[[rows]]\nkind = "host"\nhost = "fixture.test"\n', "rows"
    )
    with running_proxy(tmp_path, web, lists=[blocking]) as proxy:
        grant = proxy.open_session(SESSION)
        answer, sock = ask_for_tunnel(proxy, f"{HOST}:443", basic(grant.session, grant.token))
        sock.close()
        (line,) = lines(proxy)
    assert (answer.status, line["reason"], line["rule"]) == (403, "blocked", "host")
    assert web.seen == []


def test_a_product_proxy_has_no_fixture(tmp_path: Path) -> None:
    proxy = RecordingProxy(records=tmp_path / "records", lists=[], endpoints=ENDPOINTS)
    assert proxy.configuration()["fixtures"] == []
