"""The command line installs a researcher only for a run that keeps every other session offline.

Every other session's shell could reach the recording proxy's loopback port, and the web
itself, unless the OS layer is present and the run's network is ``none``: so a researcher's
settings are written only for a run whose recorded configuration says both, and research: on.
A run that records no research reads as off. Its web options reach the installer as given, a
run-named list by its table and its file.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from physgate.hooks import cli
from physgate.hooks.settings import BlockListFile
from physgate.orchestrator import run_config


def _parse(*words: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    cli.add_parser(parser.add_subparsers(dest="command"))
    return parser.parse_args(["hooks", "install", *words])


def _researcher(tmp_path: Path, *more: str) -> argparse.Namespace:
    return _parse(
        "--profile=researcher",
        f"--worktree={tmp_path / 'out'}",
        f"--state-dir={tmp_path / 'state'}",
        f"--target={tmp_path / 'settings'}",
        f"--claude-config-dir={tmp_path / 'config'}",
        f"--user-home={tmp_path / 'home'}",
        "--ceiling=8000",
        f"--read-root={tmp_path / 'given'}",
        f"--sessions-root={tmp_path / 'sessions'}",
        "--web-proxy=127.0.0.1:18080",
        f"--web-ca={tmp_path / 'ca.pem'}",
        "--web-endpoint=https://api.anthropic.com",
        f"--web-block-list=madeup={tmp_path / 'private' / 'list.toml'}",
        f"--web-record={tmp_path / 'records' / 'web'}",
        *more,
    )


def _recorded(monkeypatch: pytest.MonkeyPatch, **fields: Any) -> None:  # noqa: ANN401
    monkeypatch.setattr(run_config, "load_run_config", lambda path: SimpleNamespace(**fields))


OFFLINE = {"network": "none", "network_enforced": True, "hooks": "on"}


def test_the_profile_is_one_the_command_line_takes(tmp_path: Path) -> None:
    assert _researcher(tmp_path).profile == "researcher"


def test_without_the_run_s_recorded_configuration_no_researcher_is_installed(
    tmp_path: Path,
) -> None:
    refused = cli._researcher_refusal(_researcher(tmp_path))
    assert refused is not None and "--run-config" in refused


@pytest.mark.parametrize(
    "recorded",
    [
        {"network": "open", "network_enforced": None},
        {"network": "open", "network_enforced": False},
        {"network": "none", "network_enforced": False},
        {"network": "none", "network_enforced": None},
    ],
)
def test_a_run_whose_other_sessions_could_be_online_installs_no_researcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: dict[str, Any]
) -> None:
    _recorded(monkeypatch, research="on", hooks="on", **recorded)
    args = _researcher(tmp_path, f"--run-config={tmp_path / 'run.json'}")
    refused = cli._researcher_refusal(args)
    assert refused is not None and "offline" in refused


def test_a_run_that_records_no_research_installs_no_researcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _recorded(monkeypatch, **OFFLINE)
    args = _researcher(tmp_path, f"--run-config={tmp_path / 'run.json'}")
    refused = cli._researcher_refusal(args)
    assert refused is not None and "research: off" in refused


def test_a_run_that_records_research_off_installs_no_researcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _recorded(monkeypatch, research="off", **OFFLINE)
    args = _researcher(tmp_path, f"--run-config={tmp_path / 'run.json'}")
    refused = cli._researcher_refusal(args)
    assert refused is not None and "research: off" in refused


def test_a_run_offline_under_the_layer_with_research_on_installs_a_researcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _recorded(monkeypatch, research="on", **OFFLINE)
    args = _researcher(tmp_path, f"--run-config={tmp_path / 'run.json'}")
    assert cli._researcher_refusal(args) is None


def test_a_run_configuration_that_cannot_be_read_installs_no_researcher(tmp_path: Path) -> None:
    (tmp_path / "run.json").write_text("not json\n")
    args = _researcher(tmp_path, f"--run-config={tmp_path / 'run.json'}")
    refused = cli._researcher_refusal(args)
    assert refused is not None and "cannot be read" in refused


@pytest.mark.parametrize("profile", ["role", "reviewer", "orchestrator", "baseline"])
def test_no_other_profile_is_asked_this(tmp_path: Path, profile: str) -> None:
    args = _researcher(tmp_path)
    args.profile = profile
    assert cli._researcher_refusal(args) is None


def test_the_web_options_reach_the_installer_as_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _recorded(monkeypatch, research="on", **OFFLINE)
    seen: list[Any] = []

    def install(request: Any, registry: Any) -> Any:  # noqa: ANN401
        seen.append(request)
        raise SystemExit(0)

    monkeypatch.setattr(cli, "install", install)
    args = _researcher(tmp_path, f"--run-config={tmp_path / 'run.json'}")
    with pytest.raises(SystemExit):
        cli._install(args)
    (request,) = seen
    assert request.profile == "researcher"
    assert request.web_proxy == "127.0.0.1:18080"
    assert request.web_ca_file == str((tmp_path / "ca.pem").resolve())
    assert request.web_endpoint == "https://api.anthropic.com"
    listed = str((tmp_path / "private" / "list.toml").resolve())
    assert request.web_block_lists == (BlockListFile(table="madeup", path=listed),)
    assert request.web_record == str((tmp_path / "records" / "web").resolve())


@pytest.mark.parametrize("named", ["list.toml", "=list.toml", "madeup=", "Bad=/x.toml"])
def test_a_list_not_named_by_its_table_and_its_file_is_refused(named: str) -> None:
    with pytest.raises(ValueError):
        cli._block_list(named)
