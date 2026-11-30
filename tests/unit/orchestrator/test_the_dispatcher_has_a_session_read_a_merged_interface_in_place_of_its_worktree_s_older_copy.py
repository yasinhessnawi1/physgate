"""The dispatcher writes a merged interface for a session and has it read in the old copy's place.

A request that carries merged interfaces is one whose worktree holds each as it was before a
merge revised it. Each contract is held to the digest and length the request carries and to the
contracts the specification commit issued, written new in the session's own directory, and read
back whole. The session's required reading then names that file in place of the worktree's copy
of the same contract, so the session is never made to read the value that was replaced; its
prompt says where the merged files are. A request that carries none is installed and told exactly
as before: every contract read from its worktree, nothing written. So is one whose worktree
already holds the merged bytes as its own copy: that worktree was cut after the merge, whatever
the run's record could tell of it.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from orch_helpers import SCRIPTED_BOUNDS, make_config

from physgate.knowledge import loader
from physgate.orchestrator import dispatch, ports
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.dispatch import ClaudeDispatcher, role_prompt
from physgate.orchestrator.exceptions import InvocationError
from physgate.orchestrator.ports import SessionRequest
from physgate.orchestrator.protocols import IssuedState
from physgate.oslayer.session_temp import session_temps_root

ROLE = "control"
SPEC = ".physgate/specs/s1.md"
PLANT, LOOP = "sizing.plant", "control.loop"
CONTRACTS = (f".physgate/interfaces/{LOOP}.json", f".physgate/interfaces/{PLANT}.json")
MERGED = json.dumps({"id": PLANT, "quantities": {"duty_cycle": {"value": 0.9975, "unit": "1"}}})


def _contract(text: str = MERGED) -> IssuedState:
    data = text.encode()
    return IssuedState(text=text, sha256=hashlib.sha256(data).hexdigest(), length=len(data))


def _handed(*interfaces: str, contract: IssuedState | None = None) -> tuple[Any, ...]:
    made = getattr(ports, "MergedInterface", None)
    assert made is not None, "no request can carry a merged interface"
    return tuple(made(interface=i, contract=contract or _contract()) for i in interfaces)


def _request(*interfaces: str, **fields: Any) -> SessionRequest:  # noqa: ANN401
    handed = {"merged_interfaces": _handed(*interfaces)} if interfaces else {}
    return SessionRequest(
        **{
            "subtask_id": "s1",
            "attempt": 2,
            "assigned_role": ROLE,
            "spec_path": SPEC,
            "module_dir": "modules/control",
            "model": "claude-opus-5-5",
            "repair_instruction": "Attempt 1 of 3 was rejected by the reviewer.",
            "bounds": SCRIPTED_BOUNDS,
            "spec_commit": "e" * 40,
            "interfaces": (LOOP, PLANT),
            **handed,
            **fields,
        }
    )


def _issue(request: Any, sdir: Path, contracts: tuple[str, ...] = CONTRACTS) -> dict[str, Path]:  # noqa: ANN401
    """Written for a session whose worktree, beside ``sdir``, holds what a test put there."""
    write = getattr(ClaudeDispatcher, "_issue_merged_interfaces", None)
    assert write is not None, "the dispatcher writes no merged interface"
    return dict(write(request, sdir, contracts, sdir.parent / "worktree"))


def _cut(worktree: Path, text: str) -> None:
    """The worktree's own copy of the plant's contract, as it was cut."""
    path = worktree / ".physgate" / "interfaces" / f"{PLANT}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _where(sdir: Path) -> Path:
    where = getattr(dispatch, "merged_interfaces_dir", None)
    assert where is not None, "the dispatcher names no place for a merged interface"
    return Path(where(sdir))


# --- the file -------------------------------------------------------------------------------------


def test_a_merged_interface_is_written_in_the_session_s_own_directory_as_the_request_holds_it(
    tmp_path: Path,
) -> None:
    written = _issue(_request(PLANT), tmp_path)
    path = _where(tmp_path) / f"{PLANT}.json"
    assert written == {f".physgate/interfaces/{PLANT}.json": path}
    assert path.read_bytes() == MERGED.encode()
    assert _where(tmp_path).is_relative_to(tmp_path / "issued")
    assert [p.name for p in _where(tmp_path).iterdir()] == [f"{PLANT}.json"]


def test_a_request_that_carries_no_merged_interface_writes_nothing(tmp_path: Path) -> None:
    assert _issue(_request(), tmp_path) == {}
    assert not (tmp_path / "issued").exists()


def test_a_merged_interface_the_worktree_already_holds_is_not_written(tmp_path: Path) -> None:
    sdir = tmp_path / "sdir"
    _cut(tmp_path / "worktree", MERGED)
    assert _issue(_request(PLANT), sdir) == {}
    assert not (sdir / "issued").exists()


def test_a_merged_interface_is_written_where_the_worktree_holds_any_other_bytes(
    tmp_path: Path,
) -> None:
    sdir = tmp_path / "sdir"
    _cut(tmp_path / "worktree", MERGED.replace("0.9975", "0.9"))
    assert list(_issue(_request(PLANT), sdir)) == [f".physgate/interfaces/{PLANT}.json"]
    assert (_where(sdir) / f"{PLANT}.json").read_bytes() == MERGED.encode()


@pytest.mark.parametrize("planted", ["a link to the bytes", "a longer file", "a directory"])
def test_a_copy_that_is_no_regular_file_of_those_bytes_is_never_taken_for_them(
    tmp_path: Path, planted: str
) -> None:
    # The worktree is the session's to write: whatever an earlier session left where its copy
    # was, the dispatcher follows no link and reads no more than the contract is long.
    sdir = tmp_path / "sdir"
    copy = tmp_path / "worktree" / ".physgate" / "interfaces" / f"{PLANT}.json"
    copy.parent.mkdir(parents=True)
    if planted == "a link to the bytes":
        elsewhere = tmp_path / "elsewhere.json"
        elsewhere.write_text(MERGED)
        copy.symlink_to(elsewhere)
    elif planted == "a longer file":
        copy.write_text(MERGED + "\n")
    else:
        copy.mkdir()
    assert list(_issue(_request(PLANT), sdir)) == [f".physgate/interfaces/{PLANT}.json"]
    assert (_where(sdir) / f"{PLANT}.json").read_bytes() == MERGED.encode()


def test_a_merged_interface_the_worktree_holds_is_still_held_to_its_digest_first(
    tmp_path: Path,
) -> None:
    sdir = tmp_path / "sdir"
    other = MERGED.replace("0.9975", "0.9")
    _cut(tmp_path / "worktree", other)
    forged = _contract().model_copy(update={"text": other})
    handed = (SimpleNamespace(interface=PLANT, contract=forged),)
    with pytest.raises(InvocationError, match="not the one the run recorded"):
        _issue(SimpleNamespace(subtask_id="s1", merged_interfaces=handed), sdir)


@pytest.mark.parametrize("change", ["a byte short", "another value"])
def test_a_contract_that_is_not_the_bytes_the_request_records_is_refused_and_nothing_is_written(
    tmp_path: Path, change: str
) -> None:
    other = MERGED[:-1] if change == "a byte short" else MERGED.replace("0.9975", "0.9")
    forged = _contract().model_copy(update={"text": other})
    _handed(PLANT)  # a request can carry one at all
    handed = (SimpleNamespace(interface=PLANT, contract=forged),)
    request = SimpleNamespace(subtask_id="s1", merged_interfaces=handed)
    with pytest.raises(InvocationError, match="not the one the run recorded"):
        _issue(request, tmp_path)
    assert not (tmp_path / "issued").exists()


def test_an_interface_the_run_issued_no_contract_for_is_refused_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    with pytest.raises(InvocationError, match="no contract the run issued"):
        _issue(_request("sizing.other"), tmp_path)
    with pytest.raises(InvocationError, match="no contract the run issued"):
        _issue(_request(PLANT, PLANT), tmp_path)
    assert not (tmp_path / "issued").exists()


def test_a_merged_interface_is_written_new_and_never_over_another_session_s(
    tmp_path: Path,
) -> None:
    _issue(_request(PLANT), tmp_path)
    with pytest.raises(FileExistsError):
        _issue(_request(PLANT), tmp_path)


def test_a_file_that_reads_back_as_another_than_was_written_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    where = _where(tmp_path)
    real = Path.read_bytes

    def another(self: Path) -> bytes:
        data = real(self)
        return data + b"x" if self.parent == where else data

    monkeypatch.setattr(Path, "read_bytes", another)
    with pytest.raises(InvocationError, match="not the one handed to it"):
        _issue(_request(PLANT), tmp_path)


# --- what the session is made to read -------------------------------------------------------------


def _install_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: SessionRequest
) -> list[str]:
    seen: list[list[str]] = []

    def fake_run(argv: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:  # noqa: ANN401
        seen.append(argv)
        out = {"settings": "s", "config": "c", "spawn_args": [], "spawn_env": {}}
        return subprocess.CompletedProcess(argv, 0, json.dumps(out), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(dispatch, "session_protected_roots", lambda *_a: ((), ()))
    monkeypatch.setattr(dispatch, "harness_protection", lambda: [])
    monkeypatch.setattr(dispatch, "interface_contracts", lambda _repo, _commit: CONTRACTS)
    dispatcher = ClaudeDispatcher(
        config=make_config(),
        run=SimpleNamespace(  # type: ignore[arg-type]
            subtask_branch=lambda subtask, _reopen=0: f"b/{subtask}",
            run_dir=tmp_path / "run",
            repo=tmp_path / "repo",
        ),
        store_root=tmp_path / "store",
        install_bin=tmp_path / "install" / "bin" / "physgate",
        binary="claude",
        base_url=None,
        credential=Credential(mode="api_key", secret="not-a-key"),
        review_root=tmp_path / "reviews",
    )
    temp = Path(f"{session_temps_root()}/0123456789")
    dispatcher._install(request, tmp_path / "worktree", tmp_path / "sdir", temp, own_temp=temp)  # noqa: SLF001
    return seen[0]


def _reading(argv: list[str]) -> list[str]:
    return [argv[i + 1] for i, arg in enumerate(argv) if arg == "--reading"]


def _from_the_worktree(tmp_path: Path) -> list[str]:
    """What a session's required reading has always been: every file from its own worktree."""
    required = loader.required_reading(
        ROLE, Path(SPEC), interfaces=tuple(Path(c) for c in CONTRACTS)
    )
    return [str(tmp_path / "worktree" / path) for path in required]


def test_the_merged_file_is_required_reading_in_place_of_the_worktree_s_copy_of_that_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv = _install_argv(tmp_path, monkeypatch, _request(PLANT))
    worktree = tmp_path / "worktree"
    stale = str(worktree / ".physgate" / "interfaces" / f"{PLANT}.json")
    merged = str(tmp_path / "sdir" / "issued" / "interfaces" / f"{PLANT}.json")
    before = _from_the_worktree(tmp_path)
    assert stale in before
    # The same reading, in the same order, with that one file read from the session's directory.
    assert _reading(argv) == [merged if path == stale else path for path in before]
    assert stale not in _reading(argv)
    # The contract that did not move is still the worktree's.
    assert str(worktree / ".physgate" / "interfaces" / f"{LOOP}.json") in _reading(argv)
    assert Path(merged).read_bytes() == MERGED.encode()


def test_a_session_whose_worktree_holds_the_merged_bytes_is_installed_to_read_its_own_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cut(tmp_path / "worktree", MERGED)
    argv = _install_argv(tmp_path, monkeypatch, _request(PLANT))
    assert _reading(argv) == _from_the_worktree(tmp_path)
    assert not (tmp_path / "sdir" / "issued").exists()


def test_a_request_with_no_merged_interface_is_installed_to_read_every_file_from_its_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Green before the change and after it."""
    argv = _install_argv(tmp_path, monkeypatch, _request())
    assert _reading(argv) == _from_the_worktree(tmp_path)
    assert not (tmp_path / "sdir" / "issued").exists()


# --- what the session is told ---------------------------------------------------------------------


def test_the_prompt_says_where_the_merged_interface_is_and_that_it_stands_for_the_older_copy(
    tmp_path: Path,
) -> None:
    where = tmp_path / "sdir" / "issued" / "interfaces"
    request = _request(PLANT)
    told = role_prompt(request, None, where)
    plain = role_prompt(_request())
    (added,) = [p for p in told.split("\n\n") if p not in plain.split("\n\n")]
    assert f'interface "{PLANT}"' in added and f"{where}/" in added
    assert "in place of the worktree's copy" in added and ".physgate/interfaces/" in added
    assert LOOP not in added
    # The order still ends the prompt, as it always did.
    assert told.rstrip("\n").endswith(str(request.repair_instruction))


def test_a_prompt_names_each_of_several_merged_interfaces(tmp_path: Path) -> None:
    told = role_prompt(_request(LOOP, PLANT), None, tmp_path)
    assert f'interfaces "{LOOP}" and "{PLANT}" were revised' in told
    assert "in place of the worktree's copies" in told


def test_a_request_with_no_merged_interface_is_told_what_it_always_was(tmp_path: Path) -> None:
    request = _request()
    assert "revised at a merge" not in role_prompt(request)
    takes = role_prompt.__code__.co_argcount
    if takes > 2:  # whatever place is named, a request that carries none is told nothing of it
        assert role_prompt(request, None, tmp_path) == role_prompt(request)
