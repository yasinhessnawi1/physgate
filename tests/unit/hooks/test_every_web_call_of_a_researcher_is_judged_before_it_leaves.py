"""Every web call of a researcher's session is judged by its hook before anything leaves.

A fetch is judged on its address against the operator's list, the lists the run names and the
run's own endpoints, in every spelling the normaliser knows; a search on its words, and when it
may leave the provider is told every host the lists refuse whole (never the run's endpoints).
A search held to its own domains is refused when one of them is no plain host a fetch may
reach, lies beneath a host a list names or an endpoint, or has one beneath it; otherwise it is
passed as asked. Before any of that the hook holds the session to what it was installed with:
the binary's proxy variables name the session's proxy, its one exempt host and its certificate
authority, and each list is the file it was. Every failure is a refusal, and no refusal names
the entry or the list that matched; the hooks' own log, which no session reads, keeps the rule
and the list's table.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path
from typing import Any

import pytest
from hook_helpers import event, write_config
from researcher_rows import (
    ALL_PROXY_NAMES,
    PROXY,
    RUN_ENTRIES,
    RUN_LIST,
    RUN_WHOLE_HOSTS,
    proxy_environment,
    researcher_request,
)

from physgate.hooks import web
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.registry import REGISTRY
from physgate.hooks.runtime import ALLOW
from physgate.hooks.settings import build_config, current_installation, install
from physgate.web.blocklist import BlockPolicy, load_operator_list

GATEWAY = "gateway.corp.example"


@pytest.fixture
def config(tmp_path: Path) -> SessionConfig:
    return build_config(
        researcher_request(tmp_path, web_endpoint=f"https://{GATEWAY}/v1"), current_installation()
    )


@pytest.fixture
def through_the_proxy(config: SessionConfig, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    for name in ALL_PROXY_NAMES:
        monkeypatch.delenv(name, raising=False)
    assert config.web is not None
    env = proxy_environment(config.web.ca_file, config.web.no_proxy)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return env


_CALLS = iter(range(1, 1_000_000))


def _call(config: SessionConfig, tool: str, **tool_input: Any) -> Any:  # noqa: ANN401
    said = event(tool_name=tool, tool_input=tool_input, tool_use_id=f"toolu_{next(_CALLS):04d}")
    return web.pre_tool_use(HookInput.model_validate(said), config)


def _log(config: SessionConfig) -> list[dict[str, Any]]:
    path = Path(config.state_dir) / "hooks.log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def _names_nothing(reason: str) -> None:
    lowered = reason.casefold()
    for word in (*RUN_ENTRIES, "madeup", "operator", GATEWAY, "api.anthropic.com", "tinyurl"):
        assert word.casefold() not in lowered, f"the refusal names {word}: {reason}"


# -- what is not its business, and a session it cannot judge -------------------------------------


@pytest.mark.parametrize("tool", ["Read", "Write", "Bash", "WebFetchX", ""])
def test_another_tool_is_not_judged_here(config: SessionConfig, tool: str) -> None:
    assert _call(config, tool, url="https://whole-site-madeup.example/") == ALLOW


@pytest.mark.parametrize("tool", ["WebFetch", "WebSearch"])
def test_a_session_without_web_rules_has_every_web_call_refused(tmp_path: Path, tool: str) -> None:
    _, _, role = write_config(tmp_path)
    assert role.web is None
    said = _call(role, tool, url="https://docs.python.org/", query="servo torque")
    assert not said.allow
    assert "no web rules" in said.reason


# -- the session is held to what it was installed with -------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"HTTPS_PROXY": None},
        {"HTTP_PROXY": None},
        {"https_proxy": None},
        {"http_proxy": None},
        {"HTTPS_PROXY": "http://researcher:token-1@127.0.0.1:18081"},
        {"http_proxy": "http://researcher:token-1@127.0.0.1:18080/path"},
        {"HTTP_PROXY": "https://researcher:token-1@127.0.0.1:18080"},
        {"NO_PROXY": None},
        {"no_proxy": f"{GATEWAY},docs.python.org"},
        {"NO_PROXY": "*"},
        {"NODE_EXTRA_CA_CERTS": None},
        {"NODE_EXTRA_CA_CERTS": "/elsewhere/ca.pem"},
        {"ALL_PROXY": "http://127.0.0.1:9"},
        {"all_proxy": ""},
    ],
)
@pytest.mark.parametrize("tool", ["WebFetch", "WebSearch"])
def test_a_web_call_is_refused_unless_the_environment_sends_it_through_the_session_s_proxy(
    config: SessionConfig,
    through_the_proxy: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    change: dict[str, str | None],
    tool: str,
) -> None:
    assert _call(config, tool, url="https://docs.python.org/3/", query="servo torque").allow
    for name, value in change.items():
        if value is None:
            monkeypatch.delenv(name)
        else:
            monkeypatch.setenv(name, value)
    said = _call(config, tool, url="https://docs.python.org/3/", query="servo torque")
    assert not said.allow
    assert said.reason == web.NOT_THROUGH_THE_PROXY.format(tool=tool)
    assert _log(config)[-1]["decision"] == "web_not_through_the_proxy"


def test_the_proxy_s_credential_is_never_what_the_environment_is_held_to(
    config: SessionConfig, through_the_proxy: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The token is the session's own and is in no configuration: any token passes, the address
    # alone is compared.
    for name in web.PROXY_VARIABLES:
        monkeypatch.setenv(name, f"http://researcher:another-token@{PROXY}")
    assert _call(config, "WebFetch", url="https://docs.python.org/3/").allow
    written = config.model_dump_json()
    assert "token-1" not in written and "another-token" not in written


@pytest.mark.parametrize("how", ["changed", "removed"])
@pytest.mark.parametrize("tool", ["WebFetch", "WebSearch"])
def test_a_list_that_is_not_the_file_it_was_at_the_install_refuses_every_web_call(
    config: SessionConfig, through_the_proxy: dict[str, str], tmp_path: Path, how: str, tool: str
) -> None:
    listed = tmp_path / "private" / "run_list.toml"
    if how == "changed":
        # Loosened: the whole-host entry taken out, which the hook must not silently accept.
        listed.write_bytes(RUN_LIST.replace(b'kind = "host"', b'kind = "wraps"'))
    else:
        listed.unlink()
    said = _call(config, tool, url="https://docs.python.org/3/", query="servo torque")
    assert not said.allow
    assert said.reason == web.NOT_CHECKED.format(tool=tool)
    assert _log(config)[-1]["decision"] == "web_lists_unread"


# -- a fetch ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://docs.python.org/3/library/socket.html",
        "https://www.ti.com/lit/ds/symlink/drv8833.pdf",
        "https://code.example/AnotherSuite/blob/main/README.md",
        "http://whole-site-madeup.example.org/",
    ],
)
def test_an_open_address_is_fetched(
    config: SessionConfig, through_the_proxy: dict[str, str], url: str
) -> None:
    assert _call(config, "WebFetch", url=url) == ALLOW


@pytest.mark.parametrize(
    "url",
    [
        # A list the run names: a host refused whole, beneath it, and a repository's prefix.
        "https://whole-site-madeup.example/",
        "https://deep.whole-site-madeup.example/any/page",
        "https://code.example/MadeUpSuite",
        "https://code.example/madeupsuite/blob/main/data.json",
        # The operator's list.
        "https://tinyurl.com/abc",
        # The run's own endpoints and the provider's API host, with every name beneath them.
        f"https://{GATEWAY}/v1/messages",
        f"https://x.{GATEWAY}/",
        "https://api.anthropic.com/v1/messages",
        "https://www.api.anthropic.com/",
    ],
)
def test_a_listed_address_is_refused_with_a_reason_that_names_nothing_of_the_lists(
    config: SessionConfig, through_the_proxy: dict[str, str], url: str
) -> None:
    said = _call(config, "WebFetch", url=url)
    assert not said.allow
    assert said.reason == web.NOT_OPEN.format(tool="WebFetch")
    _names_nothing(said.reason)
    logged = _log(config)[-1]
    assert logged["decision"] == "web_refused"
    assert logged["rule"] in {"host", "prefix", "endpoint_host"}
    for entry in RUN_ENTRIES:
        assert entry not in json.dumps(logged), "the log keeps the rule and the list, not the entry"


@pytest.mark.parametrize(
    "url",
    [
        "HTTPS://WHOLE-SITE-MADEUP.EXAMPLE/",
        "https://whole-site-madeup.example./",
        "https://whole-site-madeup.example:8443/",
        "https://code.example//MadeUpSuite/x",
        "https://code.example/./MadeUpSuite/x",
        "https://code.example/x/../MadeUpSuite",
        "https://code.example/%4DadeUpSuite",
        "https://user@whole-site-madeup.example/",
        "https://whole-site-madeup.example\\@docs.python.org/",
        "https://whole-site-madeup.examp​le/",
        "http://127.0.0.1:8080/",
        "http://[::1]/",
        "http://2130706433/",
        "http://localhost/",
        "file:///etc/passwd",
        "https://web.archive.org/web/2020/https://whole-site-madeup.example/",
    ],
)
def test_every_other_spelling_of_a_listed_or_unreadable_address_is_refused(
    config: SessionConfig, through_the_proxy: dict[str, str], url: str
) -> None:
    said = _call(config, "WebFetch", url=url)
    assert not said.allow, url
    assert said.reason in {
        web.NOT_OPEN.format(tool="WebFetch"),
        web.NOT_READABLE.format(tool="WebFetch"),
    }
    _names_nothing(said.reason)


@pytest.mark.parametrize("tool_input", [{}, {"url": ""}, {"url": 3}, {"url": ["https://a.b/"]}])
def test_a_fetch_without_an_address_is_refused(
    config: SessionConfig, through_the_proxy: dict[str, str], tool_input: dict[str, Any]
) -> None:
    said = _call(config, "WebFetch", **tool_input)
    assert not said.allow
    assert said.reason == web.MALFORMED.format(tool="WebFetch", what="an address")


# -- a search -----------------------------------------------------------------------------------


def _lists_hosts() -> list[str]:
    return sorted({*BlockPolicy([load_operator_list()]).blocked_domains(), *RUN_WHOLE_HOSTS})


def test_a_search_leaves_with_every_host_the_lists_refuse_whole_and_no_endpoint(
    config: SessionConfig, through_the_proxy: dict[str, str]
) -> None:
    said = _call(config, "WebSearch", query="DRV8833 stall current")
    assert said.allow
    assert said.updated_input == {
        "query": "DRV8833 stall current",
        "blocked_domains": _lists_hosts(),
    }
    blocked = said.updated_input["blocked_domains"]
    assert RUN_ENTRIES[0] in blocked
    for endpoint in (GATEWAY, "api.anthropic.com"):
        assert endpoint not in blocked, "a search provider is told where the run's traffic goes"


def test_a_search_keeps_the_hosts_the_session_itself_left_out_and_every_other_field(
    config: SessionConfig, through_the_proxy: dict[str, str]
) -> None:
    said = _call(
        config, "WebSearch", query="servo torque", blocked_domains=["forum.example"], extra=1
    )
    assert said.allow
    assert said.updated_input == {
        "query": "servo torque",
        "extra": 1,
        "blocked_domains": sorted({"forum.example", *_lists_hosts()}),
    }


@pytest.mark.parametrize(
    "query",
    ["MadeUpSuite results", "madeupsuite", "the paper 0000.33333", "code.example/MadeUpSuite"],
)
def test_a_search_that_names_what_a_list_refuses_is_refused(
    config: SessionConfig, through_the_proxy: dict[str, str], query: str
) -> None:
    said = _call(config, "WebSearch", query=query)
    assert not said.allow
    assert said.reason == web.SEARCH_NOT_OPEN
    _names_nothing(said.reason)


@pytest.mark.parametrize(
    "domains",
    [
        ["docs.python.org"],
        ["DOCS.Python.org."],
        ["docs.python.org", "www.ti.com"],
        # Names that only end with a listed host's letters, or hold them, reach none of them.
        ["notcode.example"],
        ["lab-madeup.example.org"],
        ["xlab-madeup.example"],
    ],
)
def test_a_search_held_to_open_domains_is_passed_as_it_was_asked(
    config: SessionConfig, through_the_proxy: dict[str, str], domains: list[str]
) -> None:
    said = _call(config, "WebSearch", query="servo torque", allowed_domains=domains)
    assert said == ALLOW


def test_a_refused_held_domain_is_logged_with_its_rule_and_list_and_named_in_no_refusal(
    config: SessionConfig, through_the_proxy: dict[str, str]
) -> None:
    said = _call(config, "WebSearch", query="servo torque", allowed_domains=["lab-madeup.example"])
    assert not said.allow
    _names_nothing(said.reason)
    logged = _log(config)[-1]
    assert (logged["rule"], logged["source"]) == ("listed_host_beneath_the_domain", "madeup")
    said = _call(config, "WebSearch", query="servo torque", allowed_domains=["corp.example"])
    assert (_log(config)[-1]["rule"], _log(config)[-1]["source"]) == (
        "listed_host_beneath_the_domain",
        "run",
    )


@pytest.mark.parametrize(
    "domains",
    [
        ["docs.python.org", "whole-site-madeup.example"],
        ["sub.whole-site-madeup.example"],
        [GATEWAY],
        ["api.anthropic.com"],
        ["127.0.0.1"],
        # A parent of a host a list refuses whole: the provider would return pages from it.
        ["lab-madeup.example"],
        ["LAB-MADEUP.Example."],
        # A domain a list refuses a path of, and a name beneath it.
        ["code.example"],
        ["Code.Example."],
        ["www.code.example"],
        # A parent of the run's endpoint, and of the provider's API host.
        ["corp.example"],
        ["anthropic.com"],
        # A parent of a host the operator's list names, and a domain it refuses paths of.
        ["github.com"],
        ["docs.github.com"],
        # What is no plain domain.
        ["https://docs.python.org"],
        ["docs.python.org:443"],
        ["docs.python.org/3/"],
        ["localhost"],
    ],
)
def test_a_search_held_to_a_refused_domain_is_refused(
    config: SessionConfig, through_the_proxy: dict[str, str], domains: list[str]
) -> None:
    said = _call(config, "WebSearch", query="servo torque", allowed_domains=domains)
    assert not said.allow
    assert said.reason == web.SEARCH_NOT_OPEN


@pytest.mark.parametrize(
    "tool_input",
    [
        {},
        {"query": ""},
        {"query": 3},
        {"query": "servo", "allowed_domains": ["docs.python.org"], "blocked_domains": ["a.b"]},
        {"query": "servo", "allowed_domains": "docs.python.org"},
        {"query": "servo", "allowed_domains": ["docs.python.org", ""]},
        {"query": "servo", "blocked_domains": "a.example"},
        {"query": "servo", "blocked_domains": [3]},
    ],
)
def test_a_search_that_cannot_be_read_is_refused(
    config: SessionConfig, through_the_proxy: dict[str, str], tool_input: dict[str, Any]
) -> None:
    said = _call(config, "WebSearch", **tool_input)
    assert not said.allow
    assert said.reason.startswith("A WebSearch call without")


# -- through the generated hook command --------------------------------------------------------


def test_the_generated_command_lets_a_search_through_with_the_lists_hosts_and_refuses_a_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = install(researcher_request(tmp_path), REGISTRY)
    settings = json.loads(done.settings_path.read_text())
    argv = shlex.split(settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
    assert argv[4:7] == ["-I", "-m", "physgate.hooks"], argv
    config = json.loads(done.config_path.read_text())
    env = {
        "PATH": "/usr/bin:/bin",
        **proxy_environment(config["web"]["ca_file"], config["web"]["no_proxy"]),
    }

    def run(tool: str, tool_input: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        said = event(
            cwd=str(tmp_path / "out"),
            tool_name=tool,
            tool_input=tool_input,
            tool_use_id=f"toolu_{tool}",
        )
        return subprocess.run(
            [argv[3], "-I", "-m", "physgate.hooks", *argv[7:]],
            input=json.dumps(said),
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    searched = run("WebSearch", {"query": "servo torque"})
    assert searched.returncode == 0, searched.stderr
    out = json.loads(searched.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "allow"
    assert out["updatedInput"] == {"query": "servo torque", "blocked_domains": _lists_hosts()}
    fetched = run("WebFetch", {"url": "https://whole-site-madeup.example/", "prompt": "x"})
    assert fetched.returncode == 2
    refused = json.loads(fetched.stdout)["hookSpecificOutput"]
    assert refused["permissionDecision"] == "deny"
    _names_nothing(refused["permissionDecisionReason"])
    # Started without the proxy, the same command refuses the search too.
    env = {"PATH": "/usr/bin:/bin"}
    unproxied = run("WebSearch", {"query": "servo torque"})
    assert unproxied.returncode == 2
    assert (
        "recording proxy"
        in json.loads(unproxied.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    )
