"""The proxy's keys never leave its records directory, and what it issues names one host.

To record a fetch the proxy ends its TLS, so it holds a certificate authority that the
session's program is told to trust. Whoever holds that authority's key can pose as any site
to that program. The key is therefore made on disk by the certificate program, in a directory
the proxy itself creates for its owner alone, and nothing of it is in a record, a property or
an error. A proxy that cannot be built safely is not built at all.
"""

from __future__ import annotations

import shutil
import socket
import ssl
import stat
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from web_proxy_rig import (
    ENDPOINTS,
    HOST,
    SECOND_HOST,
    Web,
    ask_for_tunnel,
    basic,
    everything_kept,
    fetch,
    lines,
    running_proxy,
    tunnel,
    web_server,
)

from physgate.web.proxy import ProxyError, RecordingProxy

PRIVATE_KEY_MARK = b"PRIVATE KEY"


@pytest.fixture(scope="module")
def web(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Web]:
    with web_server(tmp_path_factory.mktemp("web")) as running:
        yield running


@pytest.fixture
def proxy(tmp_path: Path, web: Web) -> Iterator[RecordingProxy]:
    web.forget()
    with running_proxy(tmp_path, web) as running:
        yield running


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _key_files(proxy: RecordingProxy) -> list[Path]:
    return sorted(
        path
        for path in proxy.records.rglob("*")
        if path.is_file() and PRIVATE_KEY_MARK in path.read_bytes()
    )


def test_the_keys_are_files_of_their_owner_alone_in_a_directory_of_its_owner_alone(
    proxy: RecordingProxy,
) -> None:
    grant = proxy.open_session("researcher-1")
    fetch(proxy, grant, "/page")
    keys = _key_files(proxy)
    assert [path.name for path in keys] == ["authority.key", "leaf.key"]
    assert [_mode(path) for path in keys] == [0o600, 0o600]
    assert {path.parent for path in keys} == {proxy.records / "authority"}
    assert _mode(proxy.records) == 0o700
    assert _mode(proxy.records / "authority") == 0o700
    assert _mode(proxy.records / "sessions") == 0o700
    assert _mode(grant.records) == 0o700
    assert _mode(grant.records / "web_pages") == 0o700
    assert _mode(grant.records / "web_requests.jsonl") == 0o600


def test_a_session_s_record_kept_elsewhere_holds_no_key_and_points_to_none(
    proxy: RecordingProxy, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "the-session-s-records"
    grant = proxy.open_session("researcher-1", elsewhere)
    fetch(proxy, grant, "/page")
    assert grant.records == elsewhere
    assert sorted(path.name for path in elsewhere.rglob("*")) == sorted(
        [
            "web_pages",
            "web_requests.jsonl",
            *(path.name for path in (elsewhere / "web_pages").iterdir()),
        ]
    )
    kept = b"".join(path.read_bytes() for path in elsewhere.rglob("*") if path.is_file())
    assert PRIVATE_KEY_MARK not in kept
    assert b"authority" not in (elsewhere / "web_requests.jsonl").read_bytes()
    assert [path.name for path in _key_files(proxy)] == ["authority.key", "leaf.key"]


@pytest.mark.parametrize("where", ["authority", "authority/leaves", "authority/inner"])
def test_a_session_s_record_is_never_kept_beside_the_keys(
    proxy: RecordingProxy, where: str
) -> None:
    before = sorted(path.name for path in (proxy.records / "authority").rglob("*"))
    with pytest.raises(ProxyError):
        proxy.open_session("researcher-1", proxy.records / where)
    assert sorted(path.name for path in (proxy.records / "authority").rglob("*")) == before


def test_no_key_is_in_a_record_a_kept_body_or_anything_the_proxy_says_of_itself(
    proxy: RecordingProxy,
) -> None:
    grant = proxy.open_session("researcher-1")
    fetch(proxy, grant, "/page")
    keys = _key_files(proxy)
    secret_lines = {
        line
        for path in keys
        for line in path.read_bytes().splitlines()
        if line and not line.startswith(b"-----")
    }
    assert secret_lines
    outside_the_key_files = b"".join(
        path.read_bytes()
        for path in sorted(proxy.records.rglob("*"))
        if path.is_file() and path not in keys
    )
    said = (str(proxy.configuration()) + repr(proxy) + repr(grant)).encode()
    for line in secret_lines:
        assert line not in outside_the_key_files
        assert line not in said
    assert PRIVATE_KEY_MARK not in outside_the_key_files


def test_the_one_file_meant_for_a_session_is_the_certificate_and_holds_no_key(
    proxy: RecordingProxy,
) -> None:
    certificate = proxy.ca_certificate.read_bytes()
    assert certificate.startswith(b"-----BEGIN CERTIFICATE-----")
    assert certificate.count(b"-----BEGIN") == 1
    assert PRIVATE_KEY_MARK not in certificate
    assert proxy.ca_certificate.parent == proxy.records / "authority"


def test_a_tunnel_s_certificate_names_the_tunnel_s_host_and_no_other(
    proxy: RecordingProxy,
) -> None:
    grant = proxy.open_session("researcher-1")
    with tunnel(proxy, grant) as secure:
        presented = secure.getpeercert()
    assert presented is not None
    assert presented["subjectAltName"] == (("DNS", HOST),)
    with pytest.raises(ssl.SSLCertVerificationError):
        tunnel(proxy, grant, trusting="other.test")


def test_each_host_is_presented_a_certificate_of_its_own(tmp_path: Path, web: Web) -> None:
    with running_proxy(tmp_path, web, fixtures=web.fixtures(HOST, SECOND_HOST)) as proxy:
        grant = proxy.open_session("researcher-1")
        named: list[object] = []
        for host in (HOST, SECOND_HOST, HOST):
            try:
                with tunnel(proxy, grant, host) as secure:
                    presented = secure.getpeercert()
            except ssl.SSLError as refused:
                named.append(f"not trusted for {host}: {refused.__class__.__name__}")
                continue
            assert presented is not None
            named.append(presented["subjectAltName"])
        leaves = list((proxy.records / "authority" / "leaves").glob("*.pem"))
    assert named == [(("DNS", HOST),), (("DNS", SECOND_HOST),), (("DNS", HOST),)]
    assert len(leaves) == 2


def test_a_caller_that_does_not_trust_the_authority_gets_no_tunnel_content(
    proxy: RecordingProxy, web: Web
) -> None:
    grant = proxy.open_session("researcher-1")
    answer, sock = ask_for_tunnel(proxy, f"{HOST}:443", basic(grant.session, grant.token))
    assert answer.status == 200
    with pytest.raises(ssl.SSLCertVerificationError):
        ssl.create_default_context().wrap_socket(sock, server_hostname=HOST)
    sock.close()
    proxy.stop()
    kept = lines(proxy)
    assert [(line["kind"], line["outcome"]) for line in kept][:1] == [("tunnel", "opened")]
    assert web.seen == []


def test_each_proxy_makes_an_authority_of_its_own(tmp_path: Path, web: Web) -> None:
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    with (
        running_proxy(tmp_path / "one", web) as first,
        running_proxy(tmp_path / "two", web) as second,
    ):
        assert first.ca_certificate.read_bytes() != second.ca_certificate.read_bytes()
        assert (first.records / "authority" / "authority.key").read_bytes() != (
            second.records / "authority" / "authority.key"
        ).read_bytes()
        grant = first.open_session("researcher-1")
        answer, sock = ask_for_tunnel(first, f"{HOST}:443", basic(grant.session, grant.token))
        assert answer.status == 200
        distrusting = ssl.create_default_context(cafile=str(second.ca_certificate))
        with pytest.raises(ssl.SSLCertVerificationError):
            distrusting.wrap_socket(sock, server_hostname=HOST)
        sock.close()


def test_a_records_directory_that_already_exists_is_refused(tmp_path: Path) -> None:
    (tmp_path / "records").mkdir()
    with pytest.raises(ProxyError):
        RecordingProxy(records=tmp_path / "records", lists=[], endpoints=ENDPOINTS)
    assert list((tmp_path / "records").iterdir()) == []


def test_a_second_proxy_does_not_take_over_the_first_one_s_keys(tmp_path: Path) -> None:
    with running_proxy(tmp_path) as first:
        key = (first.records / "authority" / "authority.key").read_bytes()
    with pytest.raises(ProxyError):
        RecordingProxy(records=first.records, lists=[], endpoints=ENDPOINTS)
    assert (first.records / "authority" / "authority.key").read_bytes() == key


def test_a_proxy_told_no_endpoint_of_the_run_is_not_built(tmp_path: Path) -> None:
    with pytest.raises(ProxyError):
        RecordingProxy(records=tmp_path / "records", lists=[], endpoints=[])
    assert not (tmp_path / "records").exists()


def test_a_proxy_with_no_certificate_program_is_not_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ProxyError):
        RecordingProxy(
            records=tmp_path / "records",
            lists=[],
            endpoints=ENDPOINTS,
            openssl=str(tmp_path / "no-such-program"),
        )
    assert _no_key_under(tmp_path)
    monkeypatch.setattr(shutil, "which", lambda *_, **__: None)
    with pytest.raises(ProxyError):
        RecordingProxy(records=tmp_path / "other", lists=[], endpoints=ENDPOINTS)
    assert not (tmp_path / "other").exists()


def _no_key_under(root: Path) -> bool:
    return not any(
        path.is_file() and PRIVATE_KEY_MARK in path.read_bytes() for path in root.rglob("*")
    )


def test_a_certificate_program_that_fails_leaves_no_proxy(tmp_path: Path) -> None:
    failing = tmp_path / "failing-program"
    failing.write_text("#!/bin/sh\nexit 3\n")
    failing.chmod(0o700)
    with pytest.raises(ProxyError) as caught:
        RecordingProxy(
            records=tmp_path / "records", lists=[], endpoints=ENDPOINTS, openssl=str(failing)
        )
    assert str(tmp_path) not in str(caught.value)


def test_a_certificate_program_that_writes_no_key_leaves_no_proxy(tmp_path: Path) -> None:
    silent = tmp_path / "silent-program"
    silent.write_text("#!/bin/sh\nexit 0\n")
    silent.chmod(0o700)
    with pytest.raises(ProxyError):
        RecordingProxy(
            records=tmp_path / "records", lists=[], endpoints=ENDPOINTS, openssl=str(silent)
        )


def test_the_program_that_makes_the_keys_is_given_no_key_and_no_environment(
    tmp_path: Path,
) -> None:
    log = tmp_path / "calls.log"
    spy = tmp_path / "spying-program"
    spy.write_text(f'#!/bin/sh\necho "ARGS $*" >> "{log}"\nenv >> "{log}"\nexec openssl "$@"\n')
    spy.chmod(0o700)
    proxy = RecordingProxy(
        records=tmp_path / "records", lists=[], endpoints=ENDPOINTS, openssl=str(spy)
    )
    said = log.read_bytes()
    assert said.count(b"ARGS ") == 4
    assert PRIVATE_KEY_MARK not in said
    variables = {
        line.split(b"=")[0]
        for line in said.splitlines()
        if b"=" in line and not line.startswith(b"ARGS ")
    }
    assert variables <= {b"PATH", b"LC_ALL", b"PWD", b"SHLVL", b"_", b"OLDPWD"}
    assert _key_files(proxy) != []
    proxy.stop()


def _printed(certificate: Path) -> str:
    shown = subprocess.run(
        ["openssl", "x509", "-in", str(certificate), "-noout", "-text"],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return shown.stdout


def test_the_authority_may_sign_for_hosts_and_for_no_further_authority(
    proxy: RecordingProxy,
) -> None:
    grant = proxy.open_session("researcher-1")
    with tunnel(proxy, grant) as secure:
        presented = secure.getpeercert()
    assert presented is not None
    assert "physgate recording proxy (one run)" in str(presented["issuer"])
    authority = _printed(proxy.ca_certificate)
    assert "CA:TRUE, pathlen:0" in authority
    assert "Certificate Sign" in authority
    assert "Digital Signature" not in authority
    (issued,) = (proxy.records / "authority" / "leaves").glob("*.pem")
    leaf = _printed(issued)
    assert "CA:FALSE" in leaf
    assert "TLS Web Server Authentication" in leaf
    assert "Certificate Sign" not in leaf
    assert f"DNS:{HOST}" in leaf


def test_nothing_the_proxy_keeps_holds_what_a_refused_caller_sent(proxy: RecordingProxy) -> None:
    sock = socket.create_connection(("127.0.0.1", proxy.port), timeout=10)
    sock.sendall(
        b"CONNECT held-out-mark.example:443 HTTP/1.1\r\nX-Mark: planted-by-a-shell\r\n\r\n"
    )
    assert sock.recv(4096).startswith(b"HTTP/1.1 407 ")
    sock.close()
    kept = everything_kept(proxy)
    assert b"held-out-mark" not in kept
    assert b"planted-by-a-shell" not in kept
