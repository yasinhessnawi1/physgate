"""A researcher's session is started with every fetch sent through the run's recording proxy.

Its environment names the proxy, with the session's own token, in every spelling of both proxy
variables, exempts the one host of the run's model endpoint and nothing else, and trusts the
proxy's certificate authority; the token is carried there and never on a command line. Its
argument list offers exactly Read, Write and the two web tools, no tool server, never a resume,
and always writes the debug log. The values the hook holds the session to are the ones this
environment sets, and the names the hook, the installer and the spawner each keep are the same.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from physgate.hooks import config as hook_config
from physgate.hooks import lean, paths, settings, web
from physgate.hooks.settings import InstallRequest, build_config, current_installation
from physgate.orchestrator import invocation
from physgate.orchestrator.exceptions import InvocationError
from physgate.oslayer.session_temp import session_temps_root
from physgate.web import blocklist

PROXY = "127.0.0.1:18080"
#: The session's id, as the binary is started with it and the proxy opened it.
SESSION = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"
#: What the proxy's grant hands the session: its name and its own token, on loopback.
GRANTED = f"http://{SESSION}:tok_1-a@{PROXY}"


def _env(**more: str) -> dict[str, str]:
    given = {
        "proxy_url": GRANTED,
        "session_id": SESSION,
        "exempt_host": "api.anthropic.com",
        **more,
    }
    return invocation.researcher_env(ca_file=Path("/run/proxy/ca.pem"), **given)


def test_every_proxy_variable_names_the_proxy_with_the_session_s_token() -> None:
    env = _env()
    through = GRANTED
    assert {name: env[name] for name in invocation.PROXY_VARIABLES} == dict.fromkeys(
        ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"), through
    )
    assert env["NO_PROXY"] == env["no_proxy"] == "api.anthropic.com"
    assert env["NODE_EXTRA_CA_CERTS"] == "/run/proxy/ca.pem"
    assert set(env) == {
        *invocation.PROXY_VARIABLES,
        *invocation.PROXY_EXEMPT_VARIABLES,
        "NODE_EXTRA_CA_CERTS",
    }


@pytest.mark.parametrize(
    "proxy",
    [
        "127.0.0.2:18080",
        "localhost:18080",
        "0.0.0.0:18080",
        "127.0.0.1",
        "127.0.0.1:",
        "127.0.0.1:0",
        "127.0.0.1:080",
        "127.0.0.1:65536",
        "127.0.0.1:１８０",
        "127.0.0.1:18080/x",
    ],
)
def test_a_proxy_off_this_machine_s_loopback_by_number_is_refused(proxy: str) -> None:
    with pytest.raises(InvocationError):
        _env(proxy_url=f"http://{SESSION}:tok_1-a@{proxy}")


@pytest.mark.parametrize("token", ["", "a b", "a:b", "a@b", "a/b", "tök", "a%40b"])
def test_a_token_that_could_not_stand_in_a_url_unchanged_is_refused(token: str) -> None:
    with pytest.raises(InvocationError) as refused:
        _env(proxy_url=f"http://{SESSION}:{token}@{PROXY}")
    if token:
        assert token not in str(refused.value)


@pytest.mark.parametrize(
    "granted",
    [
        # The user the proxy refuses: a fixed name, not the session's.
        f"http://researcher:tok_1-a@{PROXY}",
        # The token alone, as a user with no password.
        f"http://tok_1-a@{PROXY}",
        f"https://{SESSION}:tok_1-a@{PROXY}",
        f"http://{SESSION}:tok_1-a@{PROXY}/",
        f"http://{SESSION}@{PROXY}",
        f"http://{SESSION}:@{PROXY}",
    ],
)
def test_an_address_that_does_not_name_the_started_session_and_its_token_is_refused(
    granted: str,
) -> None:
    with pytest.raises(InvocationError) as refused:
        _env(proxy_url=granted)
    assert "tok_1-a" not in str(refused.value)


@pytest.mark.parametrize(
    "host",
    ["", "*", ".anthropic.com", "-x.example", "a.example,b.example", "a.example:443", "ä.example"],
)
def test_an_exempt_host_that_is_a_pattern_a_list_or_carries_a_port_is_refused(host: str) -> None:
    with pytest.raises(InvocationError):
        _env(exempt_host=host)


def test_its_argument_list_offers_the_four_tools_no_server_and_no_resume() -> None:
    argv = invocation.researcher_argv(
        "/bin/claude",
        prompt="research",
        spawn_args=("--setting-sources", "", "--settings", "/s.json"),
        model="claude-x",
        session_id="0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
        max_turns=20,
        effort="high",
        thinking_display="summarized",
        debug_file=Path("/run/debug.log"),
    )
    assert argv[:3] == ["/bin/claude", "-p", "research"]
    assert argv[argv.index("--tools") + 1] == "Read,Write,WebSearch,WebFetch"
    at = argv.index("--strict-mcp-config")
    assert tuple(argv[at : at + 3]) == invocation.NO_TOOL_SERVER_ARGS
    assert argv[argv.index("--permission-mode") + 1] == "bypassPermissions"
    assert argv[argv.index("--debug-file") + 1] == "/run/debug.log"
    assert "--resume" not in argv
    assert not any("tok" in word for word in argv)


def test_the_tools_it_is_offered_are_its_closed_list() -> None:
    offered = set(invocation.RESEARCHER_TOOLS.split(","))
    assert offered == set(settings.PROFILE_TOOLS["researcher"])


def test_the_names_the_hook_the_installer_and_the_spawner_keep_are_one() -> None:
    assert web.PROXY_VARIABLES == invocation.PROXY_VARIABLES
    assert web.EXEMPT_VARIABLES == invocation.PROXY_EXEMPT_VARIABLES
    assert web.API_HOST == settings.API_HOST
    assert settings.OPERATOR_TABLE == blocklist.OPERATOR_TABLE
    package = Path(current_installation().package_dir)
    assert package.joinpath(*settings.OPERATOR_LIST) == blocklist.OPERATOR_LIST_FILE
    assert hook_config.READ_ROOT_PROFILES == lean.READ_ROOT_PROFILES == paths._ALLOWANCE_READERS


def test_the_environment_it_is_started_with_is_the_one_its_hook_holds_it_to(
    tmp_path: Path,
) -> None:
    ca = tmp_path / "ca.pem"
    ca.write_text("x\n")
    (tmp_path / "given").mkdir()
    (tmp_path / "out").mkdir()
    (tmp_path / "records" / "web").mkdir(parents=True)
    config = build_config(
        InstallRequest(
            profile="researcher",
            role=None,
            worktree=str(tmp_path / "out"),
            own_branch=None,
            store_root=None,
            state_dir=str(tmp_path / "s" / "state"),
            target_dir=str(tmp_path / "s" / "settings"),
            claude_config_dir=str(tmp_path / "s" / "config"),
            user_home=str(tmp_path / "s" / "home"),
            token_ceiling=1000,
            read_roots=(str(tmp_path / "given"),),
            sessions_root=str(tmp_path / "sessions"),
            temp_dir=f"{session_temps_root()}/0123456789",
            web_proxy=PROXY,
            web_ca_file=str(ca),
            web_endpoint="https://gateway.corp.example/anthropic/v1",
            web_record=str(tmp_path / "records" / "web"),
        ),
        current_installation(),
    )
    assert config.web is not None
    env = invocation.researcher_env(
        proxy_url=f"http://{SESSION}:t1@{config.web.proxy}",
        session_id=SESSION,
        ca_file=ca,
        exempt_host=config.web.no_proxy,
    )
    assert web.environment_refusal(config.web, env) is None
    assert env["NO_PROXY"] == "gateway.corp.example"
    # Each value changed alone is refused by the hook.
    for name in env:
        assert web.environment_refusal(config.web, {**env, name: "changed"}) is not None, name
