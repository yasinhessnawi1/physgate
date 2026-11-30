"""A later session reads an interface as merged, where its worktree was cut before the merge.

A subtask's worktree is cut from the run branch once. A merge that revises an interface's
contract file moves the run branch, never a worktree already cut, so a later session in that
worktree would read the value from before the merge. A request for such a session carries the
interface as merged: the dispatcher writes it in the session's own directory, the hook layer
requires that file in place of the worktree's copy of the contract, and the session's prompt
says where it is.

Run on the real hook installation, and with the real binary against the scripted endpoint: the
session that reads the merged file works and is told where it is; the one that reads its
worktree's older copy instead cannot make a tool call. A session whose worktree was cut after the
merge, and so holds the merged bytes itself, is handed nothing and told nothing of it, whatever
its request carries.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from scripted_endpoint import Script, serving, text, tool
from test_a_role_session_reads_every_interface_contract_of_its_run import (
    INTERFACES,
    ROLE,
    _contract,
    _decompose,
    _dev_physgate_binary,
    _dispatcher,
    _git,
    _interface,
    _request,
    install_bin,  # noqa: F401 - the fixture, by name
    needs_binary,
)

from physgate.hooks.config import SessionConfig
from physgate.hooks.reading import outstanding
from physgate.knowledge import loader
from physgate.orchestrator import dispatch as dispatch_module
from physgate.orchestrator.decompose import contracts_of
from physgate.orchestrator.git import commit_all
from physgate.orchestrator.merge import RunGit
from physgate.orchestrator.ports import MergedInterface, SessionRequest
from physgate.orchestrator.protocols import IssuedState
from physgate.orchestrator.run_config import RunConfig
from physgate.oslayer.session_temp import session_temps_root
from physgate.state.schema import Node

pytestmark = pytest.mark.integration

FIXED, REVISED = INTERFACES
ORDER = "Attempt 1 of 3 was rejected by the reviewer."


def _after_a_merge(root: Path) -> tuple[RunGit, RunConfig, str, SessionRequest, Path, str]:
    """A worktree cut on the plan's values, then a merge that revises one interface.

    The request is the subtask's second attempt, carrying that interface as the run branch
    holds it now.
    """
    run, cfg, subtask_id = _decompose(root, tuple(_interface(i) for i in INTERFACES))
    issued = _git(run.repo, "rev-parse", run.run_branch).strip()
    worktree = run.open_subtask(subtask_id)
    revised = _interface(REVISED).model_dump(mode="json")
    revised["quantities"]["supply_voltage"]["value"] = 11.5
    ((path, merged),) = contracts_of([Node.model_validate(revised)]).items()
    (run.integration / path).write_text(merged)
    commit_all(run.integration, "a merge that revises an interface\n")
    data = merged.encode()
    handed = MergedInterface(
        interface=REVISED,
        contract=IssuedState(
            text=merged, sha256=hashlib.sha256(data).hexdigest(), length=len(data)
        ),
    )
    request = _request(cfg, subtask_id, issued).model_copy(
        update={"attempt": 2, "repair_instruction": ORDER, "merged_interfaces": (handed,)}
    )
    return run, cfg, subtask_id, request, worktree, merged


def test_the_worktree_keeps_the_value_from_before_the_merge_and_the_run_branch_holds_the_merged(
    tmp_path: Path,
) -> None:
    run, _, _, _, worktree, merged = _after_a_merge(tmp_path)
    assert _git(run.repo, "show", f"{run.run_branch}:{_contract(REVISED)}") == merged
    assert '"value": 11.5' in merged
    assert '"value": 12.0' in (worktree / _contract(REVISED)).read_text()


def test_the_installed_session_must_read_the_merged_file_and_not_its_worktree_s_copy(
    tmp_path: Path,
) -> None:
    run, cfg, _, request, worktree, merged = _after_a_merge(tmp_path)
    sdir = run.run_dir / "sessions" / "probe"
    installed = _dispatcher(cfg, run, _dev_physgate_binary())._install(  # noqa: SLF001 - the thing under test
        request, worktree, sdir, None, own_temp=Path(f"{session_temps_root()}/0123")
    )
    written = SessionConfig.model_validate_json(Path(installed.config).read_text())
    handed = sdir / "issued" / "interfaces" / f"{REVISED}.json"
    assert handed.read_text() == merged
    assert str(handed) in written.required_reading
    assert str(worktree / _contract(REVISED)) not in written.required_reading
    # The interface no merge revised is still read from the worktree.
    assert str(worktree / _contract(FIXED)) in written.required_reading
    assert str(handed) not in written.always_loaded
    hook_input = dispatch_module._Input(session_id="probe-session")  # noqa: SLF001
    assert str(handed) in set(outstanding(written, hook_input))


def _steps(worktree: Path, subtask_id: str, revised: str) -> list[dict[str, Any]]:
    """A session that reads all it must, ``revised`` for the revised interface, then works."""
    return [
        *(tool("Read", file_path=str(worktree / p)) for p in loader.always_loaded(ROLE)),
        tool("Read", file_path=str(worktree / f".physgate/specs/{subtask_id}.md")),
        tool("Read", file_path=str(worktree / _contract(FIXED))),
        tool("Read", file_path=revised),
        tool("Bash", command="echo later > modules/power/later.py"),
        text("done"),
    ]


@needs_binary
def test_a_session_that_reads_the_merged_file_works_and_was_told_where_it_is(
    tmp_path: Path,
    install_bin: Path,  # noqa: F811 - the fixture
) -> None:
    run, cfg, subtask_id, request, worktree, merged = _after_a_merge(tmp_path)
    steps = _steps(worktree, subtask_id, "<the merged file, named once the session exists>")
    at = len(steps) - 3

    def the_merged_file(_thread: str, _cwd: str, done: int) -> dict[str, Any] | None:
        if done != at:
            return None
        (handed,) = (run.run_dir / "sessions").glob(f"*/issued/interfaces/{REVISED}.json")
        return tool("Read", file_path=str(handed))

    with serving(Script(main=steps)) as (api, url):
        api.on_request = the_merged_file
        report = _dispatcher(cfg, run, install_bin, url).run(request)
    (handed,) = (run.run_dir / "sessions").glob(f"*/issued/interfaces/{REVISED}.json")
    assert handed.read_text() == merged
    prompt = api.requests[0].last_user
    assert f"{handed.parent}/" in prompt and f'interface "{REVISED}"' in prompt
    assert "in place of the worktree's copy" in prompt and ORDER in prompt
    assert "Required reading is not complete" not in api.requests[len(steps) - 1].last_user
    assert (worktree / "modules" / "power" / "later.py").exists()
    assert report.reading_verified
    # Nothing of it reaches the attempt: the worktree's copy is as it was cut.
    assert '"value": 12.0' in (worktree / _contract(REVISED)).read_text()
    changed = _git(run.repo, "show", "--name-only", "--format=", str(report.attempt_commit))
    assert changed.split() == ["modules/power/later.py"]


@needs_binary
def test_a_session_that_reads_its_worktree_s_older_copy_instead_cannot_make_a_tool_call(
    tmp_path: Path,
    install_bin: Path,  # noqa: F811 - the fixture
) -> None:
    run, cfg, subtask_id, request, worktree, _ = _after_a_merge(tmp_path)
    steps = _steps(worktree, subtask_id, str(worktree / _contract(REVISED)))
    with serving(Script(main=steps)) as (api, url):
        report = _dispatcher(cfg, run, install_bin, url).run(request)
    refused = api.requests[len(steps) - 1].last_user
    assert "Required reading is not complete" in refused
    assert f"issued/interfaces/{REVISED}.json" in refused
    assert not (worktree / "modules" / "power" / "later.py").exists()
    assert not report.reading_verified


@needs_binary
def test_a_session_whose_worktree_was_cut_after_the_merge_reads_its_own_copy_and_is_told_nothing(
    tmp_path: Path,
    install_bin: Path,  # noqa: F811 - the fixture
) -> None:
    run, cfg, subtask_id, request, _, merged = _after_a_merge(tmp_path)
    # The same request for a worktree cut now, from the run branch as merged (a reopen's own
    # worktree is such a one): what the loop hands a session whose first spawn line no session
    # followed, when the record cannot say whether the worktree was cut before the merge.
    again = request.model_copy(update={"reopened": 1})
    worktree = run.open_subtask(subtask_id, 1)
    assert (worktree / _contract(REVISED)).read_text() == merged
    steps = _steps(worktree, subtask_id, str(worktree / _contract(REVISED)))
    with serving(Script(main=steps)) as (api, url):
        report = _dispatcher(cfg, run, install_bin, url).run(again)
    assert not list((run.run_dir / "sessions").glob("*/issued/interfaces/*"))
    prompt = api.requests[0].last_user
    assert "revised at a merge" not in prompt and "issued/interfaces" not in prompt
    assert ORDER in prompt
    assert "Required reading is not complete" not in api.requests[len(steps) - 1].last_user
    assert (worktree / "modules" / "power" / "later.py").exists()
    assert report.reading_verified
