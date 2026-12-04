"""The one session that reads the web is given the web, what it is handed to read, and no more.

A researcher's session is offered Read, Write and the two web tools, and nothing that runs a
command or edits a file: its closed list says so, and its settings deny the shell, the editors
and the search for more tools by name beside it. It is offered no tool server. It reads only
beneath the directories it is handed, never the held-out tier or a corpus that carries its
answers, and it writes only in its own output directory. Its settings switch off the binary's
own check of each fetched domain (a request outside the recording proxy) and refuse a fetch of
every host the operator's list refuses whole and of every endpoint the run talks to; a list the
run names beside the operator's is held by the hook alone, and none of its entries is written
into anything the session is started with. Its web hook is wired for it and for no other
session. Each thing it must be installed with is required, and each web option is refused to
every other session.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hook_helpers import event
from researcher_rows import (
    PROXY,
    RUN_ENTRIES,
    RUN_TABLE,
    researcher_fields,
    researcher_request,
    write_run_list,
)

from physgate.hooks import paths
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.reasons import ANSWER_KEY_REASON, HELD_OUT_REASON, SESSIONS_REASON
from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import (
    API_HOST,
    OPERATOR_TABLE,
    PROFILE_DENIED,
    PROFILE_SERVERS,
    PROFILE_TOOLS,
    BlockListFile,
    InstallRequest,
    build_config,
    current_installation,
    install,
    render_settings,
    wired_hooks,
)
from physgate.oslayer.session_temp import session_temps_root
from physgate.web.blocklist import BlockPolicy, load_operator_list


def _config(tmp_path: Path, **more: Any) -> SessionConfig:  # noqa: ANN401 - request fields
    return build_config(researcher_request(tmp_path, **more), current_installation())


def _hooks_of(settings: dict[str, Any], event: str) -> set[str]:
    command = settings["hooks"][event][0]["hooks"][0]["command"]
    words = command.split()
    return set(words[words.index("--hooks") + 1].split(","))


# -- what it is offered -------------------------------------------------------------------------


def test_its_closed_list_is_read_write_and_the_two_web_tools(tmp_path: Path) -> None:
    config = _config(tmp_path)
    assert config.tools_allowed == ("Read", "WebFetch", "WebSearch", "Write")
    assert PROFILE_TOOLS["researcher"] == ("Read", "WebFetch", "WebSearch", "Write")
    for refused in ("Bash", "Edit", "NotebookEdit", "Agent", "Task", "ToolSearch"):
        assert refused not in config.tools_allowed


def test_it_is_offered_no_tool_server_and_naming_one_is_refused(tmp_path: Path) -> None:
    assert PROFILE_SERVERS["researcher"] == ()
    with pytest.raises(ValueError, match="may not be offered the tool server"):
        _config(tmp_path, tool_servers=("kicad",))


def test_its_settings_deny_the_shell_the_editors_and_the_search_for_tools_by_name(
    tmp_path: Path,
) -> None:
    assert PROFILE_DENIED["researcher"] == ("ToolSearch", "Bash", "Edit", "NotebookEdit")
    config = _config(tmp_path)
    settings = render_settings(config, "/outside/config.json", "0" * 64, REGISTRY)
    permissions = settings["permissions"]
    assert isinstance(permissions, dict)
    deny = permissions["deny"]
    assert deny[:4] == ["ToolSearch", "Bash", "Edit", "NotebookEdit"]
    assert "WebFetch" not in deny and "WebSearch" not in deny
    assert "allow" not in permissions


def test_its_settings_switch_off_the_binary_s_own_check_of_a_fetched_domain(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    settings = render_settings(config, "/outside/config.json", "0" * 64, REGISTRY)
    assert settings["skipWebFetchPreflight"] is True


def test_its_settings_refuse_a_fetch_of_each_whole_host_the_operator_refuses_and_each_endpoint(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path, web_endpoint="https://gateway.corp.example/v1")
    settings = render_settings(config, "/outside/config.json", "0" * 64, REGISTRY)
    permissions = settings["permissions"]
    assert isinstance(permissions, dict)
    by_domain = [rule for rule in permissions["deny"] if rule.startswith("WebFetch(")]
    operator_hosts = BlockPolicy([load_operator_list()]).blocked_domains()
    expected = sorted({*operator_hosts, "gateway.corp.example", API_HOST})
    assert operator_hosts, "the operator's list refuses no host whole: the row would prove nothing"
    assert by_domain == [f"WebFetch(domain:{host})" for host in expected]


def test_no_entry_of_a_list_the_run_names_is_written_into_anything_the_session_is_started_with(
    tmp_path: Path,
) -> None:
    done = install(researcher_request(tmp_path), REGISTRY)
    written = {
        "settings": done.settings_path.read_bytes(),
        "config": done.config_path.read_bytes(),
        "arguments": json.dumps(done.spawn_args).encode(),
        "environment": json.dumps(dict(done.spawn_env)).encode(),
    }
    for where, data in written.items():
        for entry in RUN_ENTRIES:
            assert entry.encode() not in data, f"{entry} is written into the {where}"
    # The configuration names the list by its file and digest, which the hook alone reads.
    config = json.loads(written["config"])
    tables = [held["table"] for held in config["web"]["block_lists"]]
    assert tables == [OPERATOR_TABLE, RUN_TABLE]
    # And no file the session is given or writes holds a copy of it.
    for place in (tmp_path / "given", tmp_path / "out", tmp_path / "session"):
        for path in place.rglob("*"):
            if path.is_file():
                for entry in RUN_ENTRIES:
                    assert entry.encode() not in path.read_bytes(), f"{entry} is in {path}"


def test_its_web_hook_is_wired_for_it_and_for_no_other_session(tmp_path: Path) -> None:
    done = install(researcher_request(tmp_path), REGISTRY)
    settings = json.loads(done.settings_path.read_text())
    assert "web" in _hooks_of(settings, "PreToolUse")
    assert set(wired_hooks(researcher_request(tmp_path), REGISTRY)) == set(REGISTRY)


# -- what it reads and writes -------------------------------------------------------------------


def test_it_reads_beneath_what_it_is_given_and_nowhere_else(tmp_path: Path) -> None:
    config = _config(tmp_path)
    given = str(tmp_path / "given" / "spec.md")
    assert paths.protection(given, str(tmp_path), config, writing=False) is None
    (tmp_path / "elsewhere.md").write_text("x\n")
    outside = str(tmp_path / "elsewhere.md")
    said = paths.protection(outside, str(tmp_path), config, writing=False)
    assert said == paths.OUTSIDE_RESEARCH_REASON
    # Not even its own output directory: what it writes there is read by the run, not by it.
    assert paths.protection(str(tmp_path / "out" / "notes.md"), "/", config, writing=False)


def test_it_writes_its_own_output_directory_and_nothing_it_is_given(tmp_path: Path) -> None:
    config = _config(tmp_path)

    def write(path: Path) -> bool:
        call = event(tool_name="Write", tool_input={"file_path": str(path), "content": "x\n"})
        return paths.pre_tool_use(HookInput.model_validate(call), config).allow

    assert write(tmp_path / "out" / "findings.md")
    assert not write(tmp_path / "given" / "spec.md")
    assert not write(tmp_path / "elsewhere.md")


def test_the_held_out_tier_is_refused_to_its_reads_even_inside_what_it_is_given(
    tmp_path: Path,
) -> None:
    # The worst placement: the tier handed to it among its read roots.
    held = tmp_path / "given" / "held"
    held.mkdir(parents=True)
    (held / "task.json").write_text("{}\n")
    config = _config(tmp_path, held_out=(str(held),))
    for writing in (False, True):
        said = paths.protection(str(held / "task.json"), "/", config, writing=writing)
        assert said == HELD_OUT_REASON


def test_a_corpus_that_carries_its_answers_is_refused_to_its_reads_inside_what_it_is_given(
    tmp_path: Path,
) -> None:
    keys = tmp_path / "given" / "corpus"
    keys.mkdir(parents=True)
    (keys / "a01.json").write_text("{}\n")
    config = _config(tmp_path, answer_keys=(str(keys),))
    said = paths.protection(str(keys / "a01.json"), "/", config, writing=False)
    assert said == ANSWER_KEY_REASON


def test_the_run_s_session_directories_are_refused_but_what_it_is_handed_there(
    tmp_path: Path,
) -> None:
    sessions = tmp_path / "sessions"
    handed = sessions / "research-1" / "given"
    handed.mkdir(parents=True)
    (handed / "spec.md").write_text("x\n")
    (sessions / "other").mkdir()
    (sessions / "other" / "stream.jsonl").write_text("{}\n")
    config = _config(tmp_path, read_roots=(str(handed),))
    assert paths.protection(str(handed / "spec.md"), "/", config, writing=False) is None
    said = paths.protection(str(sessions / "other" / "stream.jsonl"), "/", config, writing=False)
    assert said == SESSIONS_REASON


def test_it_gets_a_temporary_directory_of_its_own_and_no_background_command(
    tmp_path: Path,
) -> None:
    done = install(researcher_request(tmp_path), REGISTRY)
    assert done.spawn_env["CLAUDE_CODE_TMPDIR"] == f"{session_temps_root()}/0123456789"
    assert done.spawn_env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"
    settings = json.loads(done.settings_path.read_text())
    assert "sandbox" not in settings


def test_its_configuration_records_its_web_rules_and_no_other_session_s_does(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    assert config.web is not None
    assert config.web.proxy == PROXY
    assert config.web.no_proxy == "api.anthropic.com"
    assert config.web.endpoints == (API_HOST,)
    assert [held.table for held in config.web.block_lists] == [OPERATOR_TABLE, RUN_TABLE]
    role = install(
        InstallRequest(
            **{
                **researcher_fields(tmp_path / "r"),
                "profile": "role",
                "role": "control",
                "read_roots": (),
                "web_proxy": None,
                "web_ca_file": None,
                "web_endpoint": None,
                "web_block_lists": (),
                "web_record": None,
            }
        ),
        REGISTRY,
    )
    assert b'"web"' not in role.config_path.read_bytes()


# -- what it is refused at its install ----------------------------------------------------------


@pytest.mark.parametrize("missing", ["web_proxy", "web_ca_file", "web_endpoint", "web_record"])
def test_a_researcher_without_its_proxy_its_authority_or_its_endpoint_is_not_installed(
    tmp_path: Path, missing: str
) -> None:
    with pytest.raises(ValueError, match="installed only with the recording proxy"):
        install(researcher_request(tmp_path, **{missing: None}), REGISTRY)
    assert not (tmp_path / "session" / "settings").exists()


@pytest.mark.parametrize(
    "proxy",
    [
        "127.0.0.2:18080",
        "localhost:18080",
        "0.0.0.0:18080",
        "10.0.0.1:18080",
        "127.0.0.1",
        "127.0.0.1:0",
        "127.0.0.1:65536",
        "127.0.0.1:080",
        "http://127.0.0.1:18080",
        "user:pw@127.0.0.1:18080",
    ],
)
def test_a_proxy_that_is_not_this_machine_s_loopback_by_number_is_refused(
    tmp_path: Path, proxy: str
) -> None:
    with pytest.raises(ValueError, match="is not 127.0.0.1:<port>"):
        _config(tmp_path, web_proxy=proxy)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://user:pw@api.anthropic.com",
        "ftp://api.anthropic.com",
        "https://*.anthropic.com",
        "https://.anthropic.com",
        "https://api.anthropic.com:notaport",
        "https://a.example,b.example",
    ],
)
def test_an_endpoint_that_is_no_plain_host_is_refused(tmp_path: Path, endpoint: str) -> None:
    with pytest.raises(ValueError, match="endpoint"):
        _config(tmp_path, web_endpoint=endpoint)


def test_without_the_run_s_session_directories_it_is_not_installed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="a researcher's session is installed only with the run"):
        install(researcher_request(tmp_path, sessions_root=None), REGISTRY)


def test_without_a_temporary_directory_of_its_own_it_is_not_installed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="temporary directory"):
        install(researcher_request(tmp_path, temp_dir=None), REGISTRY)


def test_it_is_installed_with_no_sandbox_for_a_command(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="runs no command"):
        install(
            researcher_request(
                tmp_path, temp_dir=None, os_layer_temp_dir=f"{session_temps_root()}/0123456789"
            ),
            REGISTRY,
        )


def test_without_what_it_is_given_to_read_it_is_not_installed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="reads only beneath its read roots"):
        _config(tmp_path, read_roots=())


def test_the_design_discipline_is_never_dropped_for_it(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        researcher_request(tmp_path, hooks="off")


@pytest.mark.parametrize("where", ["given", "out", "session/settings"])
def test_a_list_that_lies_where_the_session_reads_or_writes_is_refused(
    tmp_path: Path, where: str
) -> None:
    inside = tmp_path / where / "list.toml"
    inside.parent.mkdir(parents=True, exist_ok=True)
    inside.write_bytes(write_run_list(tmp_path).read_bytes())
    with pytest.raises(ValueError, match="lies where the session reads or writes"):
        _config(tmp_path, web_block_lists=(BlockListFile(table=RUN_TABLE, path=str(inside)),))


def test_a_list_that_cannot_be_read_as_a_block_list_is_refused_and_names_nothing_of_it(
    tmp_path: Path,
) -> None:
    broken = tmp_path / "private" / "broken.toml"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(b"version = 1\n[[madeup]]\nkind = 'nonsense'\n")
    with pytest.raises(ValueError, match="cannot be read as a block list") as raised:
        _config(tmp_path, web_block_lists=(BlockListFile(table=RUN_TABLE, path=str(broken)),))
    assert "nonsense" not in str(raised.value)
    missing = BlockListFile(table=RUN_TABLE, path=str(tmp_path / "private" / "absent.toml"))
    with pytest.raises(ValueError, match="cannot be read as a block list"):
        _config(tmp_path, web_block_lists=(missing,))


def test_a_list_named_under_the_operator_s_table_or_twice_is_refused(tmp_path: Path) -> None:
    path = str(write_run_list(tmp_path))
    with pytest.raises(ValueError, match="named twice"):
        _config(tmp_path, web_block_lists=(BlockListFile(table=OPERATOR_TABLE, path=path),))
    twice = (BlockListFile(table=RUN_TABLE, path=path), BlockListFile(table=RUN_TABLE, path=path))
    with pytest.raises(ValueError, match="named twice"):
        _config(tmp_path, web_block_lists=twice)


@pytest.mark.parametrize("profile", ["role", "reviewer", "orchestrator", "baseline"])
@pytest.mark.parametrize("option", ["web_proxy", "web_ca_file", "web_endpoint", "web_block_lists"])
def test_every_other_session_is_refused_each_web_option(
    tmp_path: Path, profile: str, option: str
) -> None:
    fields = researcher_fields(tmp_path)
    request = {
        **{name: fields[name] for name in fields if not name.startswith("web_")},
        "profile": profile,
        "role": "control" if profile == "role" else None,
        "read_roots": fields["read_roots"] if profile == "reviewer" else (),
        option: fields[option],
    }
    with pytest.raises(ValueError, match="reads no web"):
        build_config(InstallRequest(**request), current_installation())
