"""The web hook, the recording proxy and the research audit keep and read one record.

A researcher's session reaches the proxy with the address the proxy granted it (the session's
name and its own token), and its hook holds it to that proxy. Each web call leaves the hook's
line and each tunnel and request the proxy's lines and pages, in one directory, all naming one
session; the audit reads them beside the session's stream. These rows drive the real hook
handler, the real proxy against a stand-in web server, and the real audit, together.

The stand-in is reached through the proxy's fixture table, so the proxy connects to this
machine's loopback, and records it truthfully. The audit refuses any line connected to a
loopback address, so every fetch here voids for that alone; one row gives the audit an address
judgement that admits the stand-in's address only (a seam no production code reaches), and the
same fetch is then released.
"""

from __future__ import annotations

import contextlib
import json
import ssl
import urllib.parse
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from web_proxy_rig import (
    HOST,
    PAGE_SHA256,
    Names,
    Web,
    ask_for_tunnel,
    basic,
    get,
    read_answer,
    running_proxy,
    web_server,
)

from physgate.hooks import web as web_hook
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.settings import (
    BlockListFile,
    InstallRequest,
    build_config,
    current_installation,
)
from physgate.orchestrator import research_audit
from physgate.orchestrator.invocation import researcher_env
from physgate.orchestrator.research_audit import AuditOutcome, audit_session
from physgate.oslayer.session_temp import session_temps_root
from physgate.web import proxy as recording_proxy
from physgate.web.blocklist import (
    BlockPolicy,
    address_is_refused,
    load_operator_list,
    read_block_list,
)
from physgate.web.proxy import RecordingProxy, SessionGrant

#: The researcher's session id, as the binary is started with it and the proxy opened it.
SESSION = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"
#: The run's own model endpoint.
ENDPOINT = "https://api.anthropic.com"
#: A list the run names beside the operator's, every entry made up.
RUN_LIST = b"""version = 1

[[madeup]]
kind = "host"
host = "whole-site-madeup.example"

[[madeup]]
kind = "host"
host = "bench.lab-madeup.example"
"""
#: The address the proxy reaches the stand-in at: its fixture table's, this machine's loopback.
FIXTURE_ADDRESS = "127.0.0.1"
#: What any other name resolves to here: an address the proxy never connects to.
PRIVATE_ADDRESS = "10.0.0.5"
#: An open host a fetch may name, which resolves to that address.
OPEN_HOST = "docs.motors.example"


def _lists() -> list[Any]:
    return [load_operator_list(), read_block_list(RUN_LIST, "madeup")]


def _audit_policy(*, endpoints: tuple[str, ...] = (ENDPOINT,)) -> BlockPolicy:
    """The run's lists and endpoints, as the hook and the proxy judged by them."""
    return BlockPolicy(_lists(), endpoints)


@dataclass
class Research:
    """One researcher's session as the run sets it up: proxy, grant, hook, environment."""

    root: Path
    proxy: RecordingProxy
    web: Web
    grant: SessionGrant
    config: SessionConfig
    env: dict[str, str]
    stream: list[dict[str, Any]]
    calls: int = 0

    def call(self, tool: str, session: str = SESSION, **given: Any) -> tuple[str, Any]:  # noqa: ANN401
        """The hook's decision on one web call; the call is added to the session's stream."""
        self.calls += 1
        call_id = f"toolu_{self.calls:03d}"
        self.stream.append(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "tool_use", "id": call_id, "name": tool, "input": given}],
                },
                "session_id": session,
            }
        )
        said = {
            "session_id": session,
            "cwd": str(self.root / "out"),
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_input": given,
            "tool_use_id": call_id,
        }
        return call_id, web_hook.pre_tool_use(HookInput.model_validate(said), self.config)

    def answered(self, call_id: str, url: str, answer: str) -> None:
        """The fetch's result as the binary writes it: the second model's words on the page."""
        self.stream.append(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [{"tool_use_id": call_id, "type": "tool_result", "content": answer}],
                },
                "session_id": SESSION,
                "tool_use_result": {"code": 200, "result": answer, "url": url, "bytes": 1},
            }
        )

    def refused(self, call_id: str, reason: str) -> None:
        """A refused call's result, as the binary writes a hook's refusal."""
        self.stream.append(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "tool_use_id": call_id,
                            "type": "tool_result",
                            "content": reason,
                            "is_error": True,
                        }
                    ],
                },
                "session_id": SESSION,
                "tool_use_result": f"Error: {reason}",
            }
        )

    def credentials(self) -> str:
        """The credential the binary shows the proxy: the one its environment's address holds."""
        address = urllib.parse.urlsplit(self.env["HTTPS_PROXY"])
        assert address.username is not None and address.password is not None
        return basic(address.username, address.password)

    def tunnel(self, credentials: str | None = None, host: str = HOST) -> ssl.SSLSocket:
        """A tunnel to ``host`` through the proxy, as the binary opens one."""
        answer, sock = ask_for_tunnel(self.proxy, f"{host}:443", credentials or self.credentials())
        assert answer.status == 200, f"no tunnel: {answer.status}"
        context = ssl.create_default_context(cafile=str(self.proxy.ca_certificate))
        return context.wrap_socket(sock, server_hostname=host)

    def audit(self, policy: BlockPolicy | None = None) -> AuditOutcome:
        stream = b"".join(json.dumps(line).encode() + b"\n" for line in self.stream)
        return audit_session(
            session=SESSION,
            stream=stream,
            records=self.grant.records,
            policy=policy or _audit_policy(),
            held_out=frozenset({"5e1f0c3a9b7d24680f1e2d3c4b5a6978"}),
        )

    def record_lines(self, name: str) -> list[dict[str, Any]]:
        raw = (self.grant.records / name).read_bytes()
        return [json.loads(text) for text in raw.decode().splitlines()]


def _install(root: Path, proxy: RecordingProxy, grant: SessionGrant) -> SessionConfig:
    given = root / "given"
    given.mkdir(parents=True)
    (given / "spec.md").write_text("# what the module needs\n")
    (root / "out").mkdir()
    private = root / "private"
    private.mkdir()
    (private / "list.toml").write_bytes(RUN_LIST)
    return build_config(
        InstallRequest(
            profile="researcher",
            role=None,
            worktree=str(root / "out"),
            own_branch=None,
            store_root=None,
            state_dir=str(root / "session" / "state"),
            target_dir=str(root / "session" / "settings"),
            claude_config_dir=str(root / "session" / "config"),
            user_home=str(root / "session" / "home"),
            token_ceiling=40960,
            read_roots=(str(given),),
            sessions_root=str(root / "sessions"),
            temp_dir=f"{session_temps_root()}/0123456789",
            web_proxy=f"127.0.0.1:{proxy.port}",
            web_ca_file=str(proxy.ca_certificate),
            web_endpoint=ENDPOINT,
            web_block_lists=(BlockListFile(table="madeup", path=str(private / "list.toml")),),
            web_record=str(grant.records),
        ),
        current_installation(),
    )


@pytest.fixture
def research(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Research]:
    with (
        web_server(tmp_path) as web,
        running_proxy(
            tmp_path,
            web,
            lists=_lists(),
            endpoints=(ENDPOINT,),
            # Every name not in the fixture table resolves to a private address.
            resolver=Names([[PRIVATE_ADDRESS]]),
        ) as proxy,
    ):
        grant = proxy.open_session(SESSION)
        config = _install(tmp_path, proxy, grant)
        assert config.web is not None
        env = researcher_env(
            proxy_url=grant.proxy_url,
            session_id=SESSION,
            ca_file=proxy.ca_certificate,
            exempt_host=config.web.no_proxy,
        )
        for name in (*web_hook.PROXY_VARIABLES, *web_hook.EXEMPT_VARIABLES, "ALL_PROXY"):
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        yield Research(tmp_path, proxy, web, grant, config, env, [])


def _fetch_page(research: Research, path: str = "/page") -> str:
    """One fetch of the stand-in's page: judged by the hook, made through the proxy."""
    url = f"https://{HOST}{path}"
    call_id, said = research.call("WebFetch", url=url, prompt="summarise")
    assert said.allow, said.reason
    with research.tunnel() as secure:
        answer = get(secure, path)
    assert answer.status == 200
    research.answered(call_id, url, "The page lists a datasheet line with its numbers.")
    return url


def _admit_the_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    """The audit's address judgement, given: the stand-in's loopback address alone admitted."""
    monkeypatch.setattr(
        research_audit,
        "address_is_refused",
        lambda address: address != FIXTURE_ADDRESS and address_is_refused(address),
    )


# -- the address and the credential --------------------------------------------------------------


def test_the_address_the_proxy_grants_is_the_one_the_session_is_started_with_and_held_to(
    research: Research,
) -> None:
    assert research.config.web is not None
    assert web_hook.environment_refusal(research.config.web, research.env) is None
    for name in web_hook.PROXY_VARIABLES:
        assert research.env[name] == research.grant.proxy_url
    assert web_hook.proxy_address(research.grant.proxy_url) == research.config.web.proxy


def test_the_proxy_admits_the_credential_the_environment_carries_and_not_a_fixed_name(
    research: Research,
) -> None:
    with research.tunnel():
        pass
    answer, sock = ask_for_tunnel(
        research.proxy, f"{HOST}:443", basic("researcher", research.grant.token)
    )
    with sock:
        assert answer.status != 200


# -- one record, read whole ----------------------------------------------------------------------


def test_one_fetch_leaves_the_hook_s_line_and_the_proxy_s_lines_naming_one_session_and_one_page(
    research: Research,
) -> None:
    url = _fetch_page(research)
    (call,) = research.record_lines(research_audit.CALLS_FILE)
    assert (call["session"], call["input"], call["outcome"]) == (SESSION, url, "sent")
    tunnel, request = research.record_lines(research_audit.REQUESTS_FILE)
    assert (tunnel["kind"], tunnel["outcome"], tunnel["target"]) == (
        "connect",
        "sent",
        f"{HOST}:443",
    )
    assert (request["kind"], request["outcome"], request["target"]) == ("request", "sent", url)
    assert {tunnel["session"], request["session"]} == {SESSION}
    assert request["body_sha256"] == PAGE_SHA256
    assert (research.grant.records / research_audit.PAGES_DIR / PAGE_SHA256).is_file()


def test_the_fixture_s_fetch_is_voided_for_its_loopback_address_and_for_nothing_else(
    research: Research,
) -> None:
    _fetch_page(research)
    outcome = research.audit()
    assert not outcome.released
    assert [void.cause for void in outcome.voids] == ["blocked", "blocked"]
    assert all("never connected to" in void.detail for void in outcome.voids)
    assert [void.detail.split(" ")[0:2] for void in outcome.voids] == [
        ["connect", "0"],
        ["request", "1"],
    ]
    assert outcome.stops == ()


def test_given_an_address_judgement_that_admits_the_fixture_the_same_fetch_is_released(
    research: Research, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = _fetch_page(research)
    _admit_the_fixture(monkeypatch)
    outcome = research.audit()
    assert outcome.voids == () and outcome.stops == ()
    assert outcome.released
    assert (outcome.calls, outcome.requests, outcome.pages) == (1, 2, 1)
    assert outcome.recorded(url)


def test_a_redirect_on_the_same_host_and_the_proxy_s_own_failed_lines_void_nothing(
    research: Research, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"https://{HOST}/redirect-same"
    call_id, said = research.call("WebFetch", url=url, prompt="summarise")
    assert said.allow
    with research.tunnel() as secure:
        assert get(secure, "/redirect-same").status == 302
        assert get(secure, "/page?from=redirect-same").status == 200
    # A request the proxy refuses itself (a method other than GET) and a tunnel no request went
    # through: both are written as failed, with the proxy's reason.
    with research.tunnel() as secure:
        secure.sendall(f"POST /page HTTP/1.1\r\nHost: {HOST}\r\nContent-Length: 0\r\n\r\n".encode())
        with contextlib.suppress(OSError, AssertionError):
            read_answer(secure)
    with research.tunnel():
        pass
    research.answered(call_id, url, "The page lists a datasheet line with its numbers.")
    lines = research.record_lines(research_audit.REQUESTS_FILE)
    failed = [line for line in lines if line["outcome"] == "failed"]
    assert failed and all(line["rule"] is None and line["error"] for line in failed)
    redirect = next(line for line in lines if line["status"] == 302)
    assert redirect["location"] == "/page?from=redirect-same"
    _admit_the_fixture(monkeypatch)
    outcome = research.audit()
    assert outcome.voids == (), outcome.voids
    assert outcome.released


def test_a_fetch_the_hook_refused_leaves_its_line_reaches_no_proxy_and_voids_nothing(
    research: Research,
) -> None:
    call_id, said = research.call("WebFetch", url="https://bench.lab-madeup.example/", prompt="x")
    assert not said.allow
    research.refused(call_id, said.reason)
    assert not (research.grant.records / research_audit.REQUESTS_FILE).read_bytes()
    outcome = research.audit()
    assert outcome.released
    assert (outcome.calls, outcome.refused_calls, outcome.requests) == (1, 1, 0)


def test_a_hook_refusal_of_a_run_endpoint_agrees_only_with_an_audit_that_holds_the_endpoints(
    research: Research,
) -> None:
    call_id, said = research.call("WebFetch", url=f"{ENDPOINT}/v1/messages", prompt="x")
    assert not said.allow
    research.refused(call_id, said.reason)
    assert research.audit().released
    without = research.audit(_audit_policy(endpoints=()))
    assert [void.cause for void in without.voids] == ["record_disagrees"]


def test_a_search_held_to_a_domain_beside_a_listed_host_is_refused_and_its_session_voided(
    research: Research,
) -> None:
    call_id, said = research.call(
        "WebSearch", query="servo torque", allowed_domains=["lab-madeup.example"]
    )
    assert not said.allow
    research.refused(call_id, said.reason)
    outcome = research.audit()
    assert [void.cause for void in outcome.voids] == ["record_disagrees"]


def test_a_hook_line_that_names_another_session_refuses_the_whole_record(
    research: Research,
) -> None:
    call_id, said = research.call(
        "WebFetch", session="another-session", url="https://whole-site-madeup.example/", prompt="x"
    )
    assert not said.allow
    research.refused(call_id, said.reason)
    outcome = research.audit()
    assert [void.cause for void in outcome.voids] == ["record_unreadable"]
    assert "another session" in outcome.voids[0].detail


def test_the_session_s_token_is_in_none_of_its_records(
    research: Research, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fetch_page(research)
    research.call("WebFetch", url="https://whole-site-madeup.example/", prompt="x")
    _admit_the_fixture(monkeypatch)
    research.audit()
    token = research.grant.token.encode()
    kept = [
        path
        for where in (research.grant.records, Path(research.config.state_dir))
        for path in where.rglob("*")
        if path.is_file() and token in path.read_bytes()
    ]
    assert kept == []


# -- the names, the bounds and a refusal the two judge alike -------------------------------------


def test_the_proxy_writes_the_files_and_the_form_the_audit_reads_with_one_bound() -> None:
    assert recording_proxy.REQUESTS_FILE == research_audit.REQUESTS_FILE
    assert recording_proxy.PAGES_DIR == research_audit.PAGES_DIR
    assert recording_proxy.SESSION_RECORD_VERSION == research_audit.RECORD_VERSION
    assert recording_proxy.ADDRESS_RULE == research_audit.ADDRESS_RULE
    # The proxy relays no page larger than the audit scans.
    assert recording_proxy.MAX_BODY_BYTES <= research_audit.MAX_PAGE_TEXT


def test_a_name_that_resolves_to_a_private_address_is_refused_by_the_proxy_as_the_audit_judges_it(
    research: Research,
) -> None:
    url = f"https://{OPEN_HOST}/datasheet"
    call_id, said = research.call("WebFetch", url=url, prompt="x")
    assert said.allow
    with research.tunnel(host=OPEN_HOST) as secure, contextlib.suppress(OSError, AssertionError):
        get(secure, "/datasheet", host=OPEN_HOST)
    research.refused(call_id, "Unable to fetch the page")
    lines = research.record_lines(research_audit.REQUESTS_FILE)
    refused = [line for line in lines if line["outcome"] == "refused"]
    assert [(line["rule"], line["entry"], line["address"]) for line in refused] == [
        ("address", "private", PRIVATE_ADDRESS)
    ]
    outcome = research.audit()
    assert outcome.voids == (), outcome.voids
    assert (outcome.refused_requests, outcome.pages) == (1, 0)
