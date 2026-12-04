"""Every answer is on disk whole, with its record, before any of it reaches the session.

What the session read from the web is evidence: the page a finding cites must be the page that
was kept, and a scan for planted marks reads the kept pages. So the proxy keeps the body under
its digest in the session's pages, writes its journal line and the session's own line first,
and relays only then, the same bytes. An answer
it cannot keep whole (larger than the bound, compressed, cut short, framed two ways, or the
disk refuses) is not relayed at all, and after a record could not be written nothing more is.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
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
    session_lines,
    ticking_clock,
    tunnel,
    web_server,
)

from physgate.web.proxy import ProxyError, RecordingProxy, SessionGrant, read_records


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


def _kept_bodies(proxy: RecordingProxy) -> list[str]:
    return sorted(path.name for path in pages(proxy).iterdir())


def test_a_fetched_page_is_kept_under_its_digest_and_its_record_says_everything(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    answer = fetch(proxy, grant, "/page?b=2&a=1")
    assert (answer.status, answer.body) == (200, PAGE)
    opened, line = lines(proxy)
    assert opened == {
        **dict.fromkeys(("reason", "rule", "entry", "source", "detail"), ""),
        **dict.fromkeys(
            ("location", "location_rule", "sha256", "refused_address", "connected"), ""
        ),
        "form": 1,
        "seq": 1,
        "time": 1.5,
        "session": SESSION,
        "kind": "tunnel",
        "outcome": "opened",
        "method": "CONNECT",
        "asked": f"{HOST}:443",
        "url": HOST,
        # nothing is asked of the outside when a tunnel opens
        "fixture": False,
        "addresses": [],
        "status": None,
        "headers": [],
        "size": None,
    }
    headers = line.pop("headers")
    assert line == {
        **dict.fromkeys(("reason", "rule", "entry", "source", "detail"), ""),
        **dict.fromkeys(("location", "location_rule", "refused_address"), ""),
        "form": 1,
        "seq": 2,
        "time": 2.5,
        "session": SESSION,
        "kind": "request",
        "outcome": "relayed",
        "method": "GET",
        "asked": f"https://{HOST}/page?b=2&a=1",
        "url": f"https://{HOST}/page?a=1&b=2",
        "fixture": True,
        "addresses": ["127.0.0.1"],
        "connected": "127.0.0.1",
        "status": 200,
        "size": len(PAGE),
        "sha256": PAGE_SHA256,
    }
    assert ["Content-Type", "text/html; charset=utf-8"] in headers
    assert ["Set-Cookie", "visitor=1"] in headers
    assert ["X-Served-By", "the stand-in"] in headers
    kept = pages(proxy) / PAGE_SHA256
    assert kept.read_bytes() == PAGE
    assert hashlib.sha256(kept.read_bytes()).hexdigest() == kept.name
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    # the host was asked what the session asked, not the form the lists compare
    assert [asked["target"] for asked in web.seen] == ["/page?b=2&a=1"]


def test_the_session_is_shown_the_kept_bytes_and_only_a_few_of_the_answer_s_headers(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    answer = fetch(proxy, grant, "/page")
    assert answer.body == PAGE
    assert answer.headers == {
        "content-type": "text/html; charset=utf-8",
        "content-length": str(len(PAGE)),
    }


def test_the_body_and_its_record_are_on_disk_when_the_first_byte_is_relayed(
    proxy: RecordingProxy, grant: SessionGrant, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_at_relay: list[tuple[Any, ...]] = []
    relay = RecordingProxy._relay

    def watched(self: RecordingProxy, *arguments: Any) -> bool:
        last, own = lines(self)[-1], session_lines(self)[-1]
        seen_at_relay.append(
            (
                last["outcome"],
                last["sha256"],
                own["outcome"],
                own["body_sha256"],
                (pages(self) / own["body_sha256"]).read_bytes() == PAGE,
            )
        )
        return relay(self, *arguments)

    monkeypatch.setattr(RecordingProxy, "_relay", watched)
    assert fetch(proxy, grant, "/page").body == PAGE
    assert seen_at_relay == [("relayed", PAGE_SHA256, "sent", PAGE_SHA256, True)]


def test_a_redirect_is_relayed_and_recorded_and_never_followed_by_the_proxy(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    with tunnel(proxy, grant) as secure:
        first = get(secure, "/redirect-same")
        assert [asked["target"] for asked in web.seen] == ["/redirect-same"]
        second = get(secure, first.headers["location"])
    assert (first.status, first.headers["location"]) == (302, "/page?from=redirect-same")
    assert (second.status, second.body) == (200, PAGE)
    _, hop, landed = lines(proxy)
    assert (hop["status"], hop["location"], hop["location_rule"]) == (
        302,
        "/page?from=redirect-same",
        "",
    )
    assert hop["url"] == f"https://{HOST}/redirect-same"
    assert (landed["status"], landed["url"]) == (200, f"https://{HOST}/page?from=redirect-same")
    assert [asked["target"] for asked in web.seen] == [
        "/redirect-same",
        "/page?from=redirect-same",
    ]


def test_a_redirect_toward_a_blocked_host_is_marked_in_its_record(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    answer = fetch(proxy, grant, "/redirect-away")
    assert (answer.status, answer.headers["location"]) == (
        302,
        "https://www.blocked.example/answers",
    )
    line = lines(proxy)[-1]
    assert (line["location"], line["location_rule"]) == (
        "https://www.blocked.example/answers",
        "host",
    )
    assert len(web.seen) == 1


@pytest.mark.parametrize("target", ["/chunked", "/until-close"])
def test_an_answer_framed_another_way_is_kept_as_the_page_itself(
    proxy: RecordingProxy, grant: SessionGrant, target: str
) -> None:
    answer = fetch(proxy, grant, target)
    assert (answer.status, answer.body) == (200, PAGE)
    assert answer.headers["content-length"] == str(len(PAGE))
    assert "transfer-encoding" not in answer.headers
    line = lines(proxy)[-1]
    assert (line["size"], line["sha256"]) == (len(PAGE), PAGE_SHA256)
    assert _kept_bodies(proxy) == [PAGE_SHA256]


@pytest.mark.parametrize("target", ["/page", "/chunked", "/until-close"])
def test_an_answer_larger_than_the_bound_is_not_relayed_at_all(
    tmp_path: Path, web: Web, target: str
) -> None:
    web.forget()
    with running_proxy(tmp_path, web, max_body_bytes=len(PAGE) - 1) as proxy:
        grant = proxy.open_session(SESSION)
        answer = fetch(proxy, grant, target)
        line = lines(proxy)[-1]
        assert _kept_bodies(proxy) == []
    assert answer.status == 502
    assert answer.body == b"recording proxy: refused (too_large)\n"
    assert (line["outcome"], line["reason"], line["status"]) == ("failed", "too_large", 200)
    assert line["size"] >= len(PAGE)
    assert line["sha256"] == ""
    assert len(web.seen) == 1


def test_an_answer_exactly_as_large_as_the_bound_is_kept_and_relayed(
    tmp_path: Path, web: Web
) -> None:
    with running_proxy(tmp_path, web, max_body_bytes=len(PAGE)) as proxy:
        grant = proxy.open_session(SESSION)
        for target in ("/page", "/chunked", "/until-close"):
            assert fetch(proxy, grant, target).body == PAGE


def test_the_bound_on_a_body_is_at_least_one_byte(tmp_path: Path) -> None:
    with pytest.raises(ProxyError), running_proxy(tmp_path, max_body_bytes=0):
        pass


def test_a_compressed_answer_is_not_relayed_and_none_is_asked_for(
    proxy: RecordingProxy, grant: SessionGrant, web: Web
) -> None:
    with tunnel(proxy, grant) as secure:
        answer = get(secure, "/compressed", more=["Accept-Encoding: gzip"])
    assert answer.status == 502
    assert answer.body == b"recording proxy: refused (encoding)\n"
    line = lines(proxy)[-1]
    assert (line["outcome"], line["reason"], line["status"]) == ("failed", "encoding", 200)
    assert ["Content-Encoding", "gzip"] in line["headers"]
    assert _kept_bodies(proxy) == []
    (asked,) = web.seen
    assert asked["headers"]["accept-encoding"] == "identity"


@pytest.mark.parametrize(
    ("target", "detail"),
    [
        ("/cut-short", "the answer was cut short"),
        ("/two-lengths", "the answer's length has no single reading"),
        ("/length-and-chunks", "the answer's framing has no single reading"),
        ("/interim", "the host answered with an interim status"),
        ("/odd-status", "the status is not one HTTP knows"),
        ("/two-locations", "the answer points to more than one place"),
    ],
)
def test_an_answer_with_no_single_reading_is_not_relayed(
    proxy: RecordingProxy, grant: SessionGrant, target: str, detail: str
) -> None:
    answer = fetch(proxy, grant, target)
    assert answer.status == 502
    assert answer.body == b"recording proxy: refused (upstream)\n"
    line = lines(proxy)[-1]
    assert (line["outcome"], line["reason"], line["detail"]) == ("failed", "upstream", detail)
    assert _kept_bodies(proxy) == []


def test_once_a_record_cannot_be_written_nothing_is_relayed_any_more(
    tmp_path: Path, web: Web
) -> None:
    web.forget()
    ticks = ticking_clock()
    failing = False

    def clock() -> float:
        if failing:
            raise OSError("the disk refuses")
        return ticks()

    with running_proxy(tmp_path, web, clock=clock) as proxy:
        grant = proxy.open_session(SESSION)
        with tunnel(proxy, grant) as secure:
            assert get(secure, "/page").body == PAGE
            failing = True
            unrecorded = get(secure, "/page")
        assert unrecorded.status == 502
        assert PAGE[:64] not in unrecorded.body
        failing = False
        web.forget()
        later, sock = ask_for_tunnel(proxy, f"{HOST}:443", basic(grant.session, grant.token))
        sock.close()
        assert later.status == 502
        assert later.body == b"recording proxy: refused (record)\n"
        assert web.seen == []
        assert [line["outcome"] for line in lines(proxy)] == ["opened", "relayed"]


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser writes where a mode says no")
def test_a_body_that_cannot_be_kept_is_not_relayed(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    bodies = pages(proxy)
    with tunnel(proxy, grant) as secure:
        bodies.chmod(0o500)
        try:
            answer = get(secure, "/page")
        finally:
            bodies.chmod(0o700)
    assert answer.status == 502
    assert PAGE[:64] not in answer.body
    assert _kept_bodies(proxy) == []
    assert "relayed" not in [line["outcome"] for line in lines(proxy)]
    assert fetch_refused(proxy, grant) == 502


def fetch_refused(proxy: RecordingProxy, grant: SessionGrant) -> int:
    answer, sock = ask_for_tunnel(proxy, f"{HOST}:443", basic(grant.session, grant.token))
    sock.close()
    return answer.status


def test_the_same_page_fetched_twice_is_one_kept_body_and_two_records(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    with tunnel(proxy, grant) as secure:
        assert get(secure, "/page").body == PAGE
        assert get(secure, "/page?again=1").body == PAGE
    assert _kept_bodies(proxy) == [PAGE_SHA256]
    kept = lines(proxy)
    assert [line["sha256"] for line in kept[1:]] == [PAGE_SHA256, PAGE_SHA256]
    assert [line["url"] for line in kept[1:]] == [
        f"https://{HOST}/page",
        f"https://{HOST}/page?again=1",
    ]


def test_every_line_is_numbered_and_timed_in_order_refusals_among_them(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    ask_for_tunnel(proxy, f"{HOST}:443", None)[1].close()
    ask_for_tunnel(proxy, "blocked.example:443", basic(grant.session, grant.token))[1].close()
    with tunnel(proxy, grant) as secure:
        get(secure, "/page")
        get(secure, "/secret-owner/answers")
    kept = lines(proxy)
    assert [line["seq"] for line in kept] == [1, 2, 3, 4, 5]
    assert [line["time"] for line in kept] == [1.5, 2.5, 3.5, 4.5, 5.5]
    assert [(line["kind"], line["outcome"]) for line in kept] == [
        ("caller", "refused"),
        ("tunnel", "refused"),
        ("tunnel", "opened"),
        ("request", "relayed"),
        ("request", "refused"),
    ]


def test_the_record_file_is_plain_lines_only_its_owner_reads(
    proxy: RecordingProxy, grant: SessionGrant
) -> None:
    fetch(proxy, grant, "/page")
    assert stat.S_IMODE(proxy.record_file.stat().st_mode) == 0o600
    raw = proxy.record_file.read_bytes()
    assert raw.isascii()
    assert raw.endswith(b"\n")
    assert [json.loads(text)["seq"] for text in raw.decode("ascii").splitlines()] == [1, 2]


@pytest.mark.parametrize(
    "text", ['{"form": 2, "seq": 1}\n', '["a list"]\n', "not json\n", '{"seq": 1}\n']
)
def test_a_record_line_of_an_unknown_form_is_refused_by_the_reader(
    tmp_path: Path, text: str
) -> None:
    path = tmp_path / "requests.jsonl"
    path.write_text(text, encoding="ascii")
    with pytest.raises(ProxyError):
        list(read_records(path))
