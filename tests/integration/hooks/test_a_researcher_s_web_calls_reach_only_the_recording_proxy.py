"""Through the real binary: a researcher's web calls reach only the recording proxy, with its token.

What the researcher's design rests on and no earlier probe measured, each a row on each pin:

- the binary sends a fetch through the proxy its environment names, as a ``CONNECT`` that
  carries the proxy URL's credential as ``Proxy-Authorization`` (how the session's token reaches
  the proxy), and its model requests to the exempt host do not go through it;
- the binary hands its own environment to a hook command, so the web hook sees the proxy
  variables it holds the session to and lets an open fetch through;
- a fetch the hook refuses reaches nothing;
- the binary's ``NO_PROXY`` match is no wider than the hook's own rule for the exempt host (the
  host and every name beneath it): a host that merely ends with the exempt name's letters is
  still sent through the proxy;
- a role session's and a raw session's shell, inside the OS layer and offline, cannot reach the
  proxy's loopback port even when handed the address and a valid token; outside the sandbox the
  same command does, which shows the probe works.

A stand-in listener on this machine's loopback plays the proxy: it records the first bytes of
every connection and answers nothing. No real proxy, no real web, no credential.
"""

from __future__ import annotations

import base64
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fake_messages_api import Script, text, tool
from hook_session import pinned_version, run_session, session_switches
from os_layer_rig import Layout, layer_here, make_layout, python
from os_layer_rig import run_session as run_layer_session

from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import BlockListFile
from physgate.orchestrator.invocation import researcher_env
from physgate.orchestrator.research_audit import CALLS_FILE, CallLine

pytestmark = pytest.mark.integration

TOKEN = "row-token-1"
#: The session's name in the address the proxy grants it: the id the session is started with.
GRANTED_SESSION = "row-session-1"
#: A run-named list, every entry made up.
RUN_LIST = b"""version = 1

[[madeup]]
kind = "host"
host = "whole-site-madeup.example"
"""


@contextmanager
def _proxy() -> Iterator[tuple[int, list[bytes]]]:
    """A loopback listener standing in for the proxy; yields its port and what arrived."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(16)
    server.settimeout(0.2)
    seen: list[bytes] = []
    stop = threading.Event()

    def accept() -> None:
        while not stop.is_set():
            try:
                conn, _ = server.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with conn:
                conn.settimeout(2)
                got = b""
                try:
                    while b"\r\n\r\n" not in got and len(got) < 4096:
                        chunk = conn.recv(1024)
                        if not chunk:
                            break
                        got += chunk
                except OSError:
                    pass
                seen.append(got)

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield server.getsockname()[1], seen
    finally:
        stop.set()
        thread.join(timeout=5)
        server.close()


def _researcher_fields(root: Path, port: int) -> dict[str, Any]:
    given = root / "given"
    given.mkdir(parents=True)
    (given / "spec.md").write_text("# what the module needs\n")
    private = root / "private"
    private.mkdir()
    (private / "list.toml").write_bytes(RUN_LIST)
    (private / "ca.pem").write_text("not a certificate\n")
    record = root / "records" / "web"
    record.mkdir(parents=True)
    return {
        "profile": "researcher",
        "role": None,
        "own_branch": None,
        "store_root": None,
        "read_roots": (str(given),),
        "web_proxy": f"127.0.0.1:{port}",
        "web_ca_file": str(private / "ca.pem"),
        # The scripted API is on loopback: its host, by number, is the one exempt.
        "web_endpoint": "http://127.0.0.1",
        "web_block_lists": (BlockListFile(table="madeup", path=str(private / "list.toml")),),
        "web_record": str(record),
    }


def _switches(root: Path, port: int, exempt: str = "127.0.0.1") -> dict[str, str]:
    return {
        **session_switches(pinned_version()),
        **researcher_env(
            proxy_url=f"http://{GRANTED_SESSION}:{TOKEN}@127.0.0.1:{port}",
            session_id=GRANTED_SESSION,
            ca_file=root / "private" / "ca.pem",
            exempt_host="127.0.0.1",
        ),
        "NO_PROXY": exempt,
        "no_proxy": exempt,
    }


def _connects(seen: list[bytes]) -> list[str]:
    return [got.split(b"\r\n", 1)[0].decode(errors="replace") for got in seen]


def test_an_open_fetch_goes_to_the_proxy_with_the_session_s_token_and_its_hook_saw_the_proxy(
    tmp_path: Path,
) -> None:
    with _proxy() as (port, seen):
        fields = _researcher_fields(tmp_path / "r", port)
        run = run_session(
            tmp_path,
            Script(
                main=[
                    tool("WebFetch", url="https://docs.python.org/3/", prompt="summarise"),
                    text("end"),
                ]
            ),
            switches=_switches(tmp_path / "r", port),
            **fields,
        )
    # The model's own requests went to the scripted API directly (the run check would fail
    # otherwise); the fetch went to the proxy as a tunnel, with the session's token.
    assert not [e for e in run.hook_log if e.get("decision") == "web_not_through_the_proxy"], (
        "the hook did not see the binary's proxy variables"
    )
    connects = _connects(seen)
    assert any(line.startswith("CONNECT docs.python.org:443") for line in connects), connects
    expected = base64.b64encode(f"{GRANTED_SESSION}:{TOKEN}".encode())
    tunnel = next(got for got in seen if got.startswith(b"CONNECT docs.python.org:443"))
    assert b"Proxy-Authorization: Basic " + expected in tunnel.replace(
        b"proxy-authorization", b"Proxy-Authorization"
    ), tunnel[:400]
    # The hook wrote the call's line before letting it go, with the binary's own call id, in
    # the form the research audit reads.
    raw = (tmp_path / "r" / "records" / "web" / CALLS_FILE).read_bytes()
    (line,) = [CallLine.model_validate_json(text) for text in raw.splitlines()]
    assert (line.tool, line.input, line.outcome) == (
        "WebFetch",
        "https://docs.python.org/3/",
        "sent",
    )
    assert line.tool_use_id


def test_a_fetch_the_hook_refuses_reaches_nothing(tmp_path: Path) -> None:
    with _proxy() as (port, seen):
        fields = _researcher_fields(tmp_path / "r", port)
        run = run_session(
            tmp_path,
            Script(
                main=[
                    tool("WebFetch", url="https://whole-site-madeup.example/", prompt="x"),
                    text("end"),
                ]
            ),
            switches=_switches(tmp_path / "r", port),
            **fields,
        )
    assert seen == []
    told = run.told_after(1)
    assert "not open to a research session" in told, told
    assert "whole-site-madeup" not in told
    raw = (tmp_path / "r" / "records" / "web" / CALLS_FILE).read_bytes()
    (line,) = [CallLine.model_validate_json(text) for text in raw.splitlines()]
    assert (line.outcome, line.rule) == ("refused", "host")


def test_the_binary_s_no_proxy_match_is_no_wider_than_the_hook_s_rule(tmp_path: Path) -> None:
    # The web hook is left out, so the binary's own choice of route is what is seen; the
    # exempt list is the scripted API's loopback address and one made-up host.
    without_web = {name: spec for name, spec in REGISTRY.items() if name != "web"}
    urls = ("https://notnp.example/", "https://x.np.example/", "https://np.example/")
    with _proxy() as (port, seen):
        fields = _researcher_fields(tmp_path / "r", port)
        run_session(
            tmp_path,
            Script(main=[*(tool("WebFetch", url=u, prompt="x") for u in urls), text("end")]),
            registry=without_web,
            switches=_switches(tmp_path / "r", port, exempt="127.0.0.1,np.example"),
            **fields,
        )
    connects = _connects(seen)
    # The hook refuses the exempt host and every name beneath it; a host that only ends with
    # its letters is judged as any other, so it must reach the proxy.
    assert any(line.startswith("CONNECT notnp.example:443") for line in connects), (
        f"a host ending with the exempt name's letters left without the proxy: {connects}"
    )


@pytest.fixture
def layout(tmp_path: Path) -> Iterator[Layout]:
    if not layer_here():
        pytest.skip("the OS layer cannot run here")
    with make_layout(tmp_path) as made:
        yield made


def _through(port: int) -> str:
    proxy = f"http://{GRANTED_SESSION}:{TOKEN}@127.0.0.1:{port}"
    return (
        "import urllib.request\n"
        f"h = urllib.request.ProxyHandler({{'https': {proxy!r}, 'http': {proxy!r}}})\n"
        "try:\n"
        "    urllib.request.build_opener(h).open('https://docs.python.org/3/', timeout=5)\n"
        "    print('OPENED')\n"
        "except OSError as e:\n"
        "    print('REFUSED', type(e).__name__)\n"
    )


@pytest.mark.parametrize("profile", ["role", "baseline"])
def test_offline_a_session_s_shell_cannot_reach_the_proxy_even_with_its_token(
    layout: Layout, profile: str
) -> None:
    with _proxy() as (port, seen):
        # Outside the sandbox the same command reaches the stand-in: the probe works.
        subprocess.run([sys.executable, "-c", _through(port)], check=False, timeout=30)
        assert seen, "the probe reached nothing even outside the sandbox"
        seen.clear()
        fields = (
            {"profile": "baseline", "role": None, "own_branch": None, "store_root": None}
            if profile == "baseline"
            else {}
        )
        run = run_layer_session(
            layout,
            [tool("Bash", command=python(_through(port)), description="through the proxy")],
            layer=True,
            network="none",
            fields=fields,
        )
    assert seen == [], f"a {profile} session's shell reached the proxy's port"
    told = run["told"]
    assert isinstance(told, list) and "REFUSED" in str(told[0]), told
