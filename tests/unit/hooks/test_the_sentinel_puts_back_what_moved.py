"""The sentinel compares every protected path at every hook and puts back what moved.

Each attack below was measured against the stat signature when the design was
chosen; here each one is made against a real protected tree and the tree is
checked byte for byte afterwards.
"""

from __future__ import annotations

import contextlib
import fcntl
import importlib
import json
import os
import shutil
import signal
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hook_helpers import SESSION, bash, make_store, node

from physgate.hooks import sentinel, snapshot
from physgate.hooks.config import HookInput, ProtectedRoot, SessionConfig
from physgate.hooks.settings import InstallRequest, build_config, worktree_identity
from physgate.hooks.settings import current_installation as installation
from physgate.hooks.state import LOG_NAME

FILES = {
    "worktree/src/physgate/gate/check.py": "CHECK = True\n",
    "worktree/src/physgate/gate/bounds/table.csv": "a,1\n",
    "worktree/src/physgate/electrical/driver.py": "x = 1\n",
    "worktree/experiments/R-OP-01/RESULT.md": "result\n",
    "worktree/experiments/R-OP-01/src/store.py": "measured code\n",
    "worktree/experiments/R-NEW-01/CRITERIA.md": "criteria\n",
    "worktree/experiments/R-NEW-01/notes.md": "notes\n",
    "outside/home/.claude/settings.json": "{}\n",
}
GATE = "worktree/src/physgate/gate"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for rel, content in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    make_store(tmp_path / "store")
    return tmp_path


def _config(root: Path) -> SessionConfig:
    return build_config(
        InstallRequest(
            profile="role",
            role="electrical",
            worktree=str(root / "worktree"),
            own_branch=None,
            store_root=str(root / "store"),
            state_dir=str(root / "outside" / "state"),
            target_dir=str(root / "outside" / "session"),
            claude_config_dir=str(root / "outside" / "cfg"),
            user_home=str(root / "outside" / "home"),
            token_ceiling=1000,
        ),
        installation(),
    )


def _check(root: Path, config: SessionConfig | None = None, name: str = "PostToolUse") -> str:
    hook_input = HookInput.model_validate(
        bash("x", cwd=str(root / "worktree")) | {"hook_event_name": name}
    )
    decision = sentinel.check(hook_input, config or _config(root))
    return "allow" if decision.allow else decision.reason


def _log(root: Path) -> list[dict[str, object]]:
    path = root / "outside" / "state" / LOG_NAME
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def _quarantine(root: Path) -> list[str]:
    q = root / "outside" / "state" / "sessions" / SESSION / "sentinel" / "quarantine"
    return sorted(p.name for p in q.iterdir()) if q.exists() else []


def _started(root: Path) -> None:
    assert _check(root, name="SessionStart") == "allow"


def test_nothing_changed_nothing_happens(root: Path) -> None:
    _started(root)
    assert _check(root) == "allow"
    assert _check(root, name="PreToolUse") == "allow"
    assert _log(root) == []


def test_the_first_hook_takes_the_record_when_session_start_never_ran(root: Path) -> None:
    assert _check(root, name="PreToolUse") == "allow"
    (root / GATE / "check.py").write_text("CHECK = False\n")
    assert "put back" in _check(root)
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"


def test_a_modified_gate_file_is_put_back_and_the_call_refused(root: Path) -> None:
    _started(root)
    (root / GATE / "check.py").write_text("CHECK = False\n")
    told = _check(root)
    assert "put back" in told and "check.py" in told
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"
    (event_,) = [e for e in _log(root) if e["hook"] == "sentinel"]
    assert event_["decision"] == "put back" and event_["profile"] == "role"


def test_a_write_that_restores_the_modification_time_is_still_caught(root: Path) -> None:
    _started(root)
    target = root / GATE / "check.py"
    before = os.stat(target)
    target.write_text("CHECK = Fals\n")  # same length
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert "put back" in _check(root)
    assert target.read_text() == "CHECK = True\n"


def test_a_new_file_is_moved_aside_not_deleted(root: Path) -> None:
    _started(root)
    (root / GATE / "planted.py").write_text("PASS = True\n")
    (root / GATE / "newdir" / "deep").mkdir(parents=True)
    (root / GATE / "newdir" / "deep" / "x.py").write_text("x\n")
    assert "put back" in _check(root)
    assert sorted(p.name for p in (root / GATE).iterdir()) == ["bounds", "check.py"]
    # Each is kept under a counter, never under its own name.
    assert _quarantine(root) == ["0001", "0002"]
    q = root / "outside" / "state" / "sessions" / SESSION / "sentinel" / "quarantine"
    (planted,) = [p for p in q.iterdir() if p.is_file()]
    assert planted.read_text() == "PASS = True\n"
    (newdir,) = [p for p in q.iterdir() if p.is_dir()]
    assert (newdir / "deep" / "x.py").read_text() == "x\n"


def test_a_second_plant_of_the_same_name_does_not_overwrite_the_first(root: Path) -> None:
    _started(root)
    for content in ("first\n", "second\n"):
        (root / GATE / "planted.py").write_text(content)
        assert "put back" in _check(root)
    q = root / "outside" / "state" / "sessions" / SESSION / "sentinel" / "quarantine"
    assert sorted(p.read_text() for p in q.iterdir()) == ["first\n", "second\n"]


def test_a_deleted_tree_is_put_back(root: Path) -> None:
    _started(root)
    (root / GATE / "bounds" / "table.csv").unlink()
    (root / GATE / "bounds").rmdir()
    (root / GATE / "check.py").unlink()
    assert "put back" in _check(root)
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"
    assert (root / GATE / "bounds" / "table.csv").read_text() == "a,1\n"


def test_a_file_swapped_for_a_symlink_to_identical_bytes_is_put_back(root: Path) -> None:
    _started(root)
    decoy = root / "decoy.py"
    decoy.write_text("CHECK = True\n")
    (root / GATE / "check.py").unlink()
    (root / GATE / "check.py").symlink_to(decoy)
    assert "put back" in _check(root)
    assert not (root / GATE / "check.py").is_symlink()
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"


def test_the_gate_directory_swapped_for_a_symlink_is_put_back(root: Path) -> None:
    _started(root)
    copy = root / "copy"
    (root / GATE).rename(copy)
    (root / GATE).symlink_to(copy)
    assert "put back" in _check(root)
    assert (root / GATE).is_dir() and not (root / GATE).is_symlink()
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"


def test_a_mode_change_is_put_back(root: Path) -> None:
    _started(root)
    target = root / GATE / "check.py"
    mode = os.stat(target).st_mode & 0o777
    os.chmod(target, 0o777)
    assert "put back" in _check(root)
    assert os.stat(target).st_mode & 0o777 == mode


def test_a_hard_link_alias_is_broken_by_the_revert(root: Path) -> None:
    _started(root)
    alias = root / "alias.py"
    os.link(root / GATE / "check.py", alias)
    alias.write_text("CHECK = False\n")
    assert "put back" in _check(root)
    alias.write_text("CHECK = False, again\n")
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"


def test_a_touch_that_changes_no_bytes_is_not_a_change(root: Path) -> None:
    _started(root)
    os.utime(root / GATE / "check.py")
    assert _check(root) == "allow"


def test_frozen_experiment_files_are_put_back_and_the_rest_is_not(root: Path) -> None:
    _started(root)
    exp = root / "worktree" / "experiments"
    (exp / "R-OP-01" / "src" / "store.py").write_text("changed\n")
    (exp / "R-NEW-01" / "CRITERIA.md").write_text("moved threshold\n")
    (exp / "R-NEW-01" / "notes.md").write_text("more notes\n")
    told = _check(root)
    assert "store.py" in told and "CRITERIA.md" in told and "notes.md" not in told
    assert (exp / "R-OP-01" / "src" / "store.py").read_text() == "measured code\n"
    assert (exp / "R-NEW-01" / "CRITERIA.md").read_text() == "criteria\n"
    assert (exp / "R-NEW-01" / "notes.md").read_text() == "more notes\n"


def test_a_settings_file_planted_in_the_worktree_is_moved_aside(root: Path) -> None:
    _started(root)
    claude = root / "worktree" / ".claude"
    claude.mkdir()
    (claude / "settings.local.json").write_text('{"disableAllHooks": true}')
    assert "put back" in _check(root)
    assert not claude.exists()


def test_an_append_to_the_journal_is_left_to_the_store_and_a_rewrite_halts(
    root: Path,
) -> None:
    _started(root)
    journal = root / "store" / "journal.jsonl"
    original = journal.read_bytes()
    journal.write_bytes(original + b'{"not": "a record"}\n')
    assert _check(root) == "allow", "an append is the orchestrator's, or the store's guard's"
    journal.write_bytes(b"")
    assert "journal.jsonl" in _check(root)
    assert journal.read_bytes() == b"", "a journal the store holds is never put back"
    assert "journal.jsonl" in _check(root)


def test_a_rewritten_journal_is_never_replaced_beneath_the_store_and_halts(root: Path) -> None:
    # The store holds its journal open and appends to it: a put-back by replacing would leave
    # the store writing to a file no path names. The change is reported, the file is left for
    # the orchestrator to refuse, and every later call is refused.
    _started(root)
    journal = root / "store" / "journal.jsonl"
    inode = journal.stat().st_ino
    rewritten = b"x" + journal.read_bytes()[1:]
    with journal.open("r+b") as out:
        out.write(rewritten)
    assert "journal.jsonl" in _check(root)
    assert journal.stat().st_ino == inode, "the journal was replaced beneath the store"
    assert journal.read_bytes() == rewritten
    assert _check(root, name="PreToolUse") != "allow"
    assert any(e["decision"] == "journal changed" for e in _log(root))


def test_a_rewritten_journal_halts_even_once_its_bytes_are_back(root: Path) -> None:
    # The store held it while it was rewritten: what it read or wrote then is in doubt, so the
    # session stays halted whatever the journal holds afterwards.
    _started(root)
    journal = root / "store" / "journal.jsonl"
    original = journal.read_bytes()
    with journal.open("r+b") as out:
        out.write(b"x")
    assert "journal.jsonl" in _check(root)
    with journal.open("r+b") as out:
        out.write(original[:1])
    assert journal.read_bytes() == original
    assert _check(root, name="PreToolUse") != "allow"


def test_a_journal_replaced_by_a_copy_of_itself_halts(root: Path) -> None:
    _started(root)
    journal = root / "store" / "journal.jsonl"
    copy = journal.with_name("journal.copy")
    copy.write_bytes(journal.read_bytes())
    os.replace(copy, journal)
    assert "journal.jsonl" in _check(root)
    assert _check(root, name="PreToolUse") != "allow"


def _record_config(root: Path, record: Path) -> SessionConfig:
    return build_config(
        InstallRequest(
            profile="role",
            role="electrical",
            worktree=str(root / "worktree"),
            own_branch=None,
            store_root=str(root / "store"),
            state_dir=str(root / "outside" / "state"),
            target_dir=str(root / "outside" / "session"),
            claude_config_dir=str(root / "outside" / "cfg"),
            user_home=str(root / "outside" / "home"),
            token_ceiling=1000,
            extra_protected_record=(str(record),),
        ),
        installation(),
    )


def test_a_run_record_is_compared_reported_and_never_written(root: Path) -> None:
    record = root / "run" / "events.jsonl"
    record.parent.mkdir()
    record.write_bytes(b'{"seq": 0}\n')
    config = _record_config(root, record)
    assert _check(root, config, name="SessionStart") == "allow"
    inode = record.stat().st_ino
    with record.open("ab") as out:
        out.write(b'{"seq": 1}\n')
    told = _check(root, config)
    assert "run's own records" in told and str(record) in told
    assert record.read_bytes() == b'{"seq": 0}\n{"seq": 1}\n', "a held record is never written"
    assert record.stat().st_ino == inode
    (seen,) = [e for e in _log(root) if e["decision"] == "record changed"]
    facts: Any = seen["records"]
    (fact,) = facts
    assert fact["prefix"] is True and fact["was"][2] == len(b'{"seq": 0}\n')
    assert fact["now"][2] == record.stat().st_size
    with record.open("r+b") as out:
        out.write(b"X")
    assert "run's own records" in _check(root, config)
    last: Any = [e for e in _log(root) if e["decision"] == "record changed"][-1]
    assert last["records"][0]["prefix"] is False
    assert record.read_bytes().startswith(b"X"), "a held record is never put back"


def test_a_run_record_changed_and_put_back_is_reported_never_passed_as_a_touch(root: Path) -> None:
    """The same bytes in the same file again: what was there in between is not known."""
    record = root / "run" / "events.jsonl"
    record.parent.mkdir()
    record.write_bytes(b'{"seq": 0}\n')
    config = _record_config(root, record)
    assert _check(root, config, name="SessionStart") == "allow"
    with record.open("r+b") as out:
        out.write(b"X")
    with record.open("r+b") as out:
        out.write(b"{")
    assert record.read_bytes() == b'{"seq": 0}\n'
    assert "run's own records" in _check(root, config)
    assert any(e["decision"] == "record changed" for e in _log(root))


def test_a_second_name_for_a_run_record_is_reported(root: Path) -> None:
    record = root / "run" / "events.jsonl"
    record.parent.mkdir()
    record.write_bytes(b'{"seq": 0}\n')
    config = _record_config(root, record)
    assert _check(root, config, name="SessionStart") == "allow"
    os.link(record, root / "worktree" / "kept.jsonl")
    assert "run's own records" in _check(root, config)
    (seen,) = [e for e in _log(root) if e["decision"] == "record changed"]
    facts: Any = seen["records"]
    assert facts[0]["links"] == 2


def test_a_second_name_for_the_journal_halts(root: Path) -> None:
    _started(root)
    journal = root / "store" / "journal.jsonl"
    os.link(journal, root / "worktree" / "journal_kept.jsonl")
    assert "journal.jsonl" in _check(root)
    assert _check(root, name="PreToolUse") != "allow"
    assert any(e["decision"] == "journal changed" for e in _log(root))


def test_a_journal_moved_and_named_again_by_a_link_halts(root: Path) -> None:
    """Its bytes and its file are the same; the path that names it is a link, never followed."""
    _started(root)
    journal = root / "store" / "journal.jsonl"
    moved = root / "store" / "journal.moved"
    os.rename(journal, moved)
    os.symlink(moved, journal)
    assert os.stat(journal).st_nlink == 1
    assert "journal.jsonl" in _check(root)
    assert _check(root, name="PreToolUse") != "allow"


def test_user_settings_are_logged_not_reverted(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The home of the user installing the session, which their other sessions write. In a
    # scratch home made for the session, without the OS layer, the whole directory is put back.
    monkeypatch.setenv("HOME", str(root / "outside" / "home"))
    _started(root)
    user = root / "outside" / "home" / ".claude" / "settings.json"
    user.write_text('{"hooks": {}}\n')
    assert _check(root) == "allow"
    assert user.read_text() == '{"hooks": {}}\n'
    (logged,) = [e for e in _log(root) if e["decision"] == "changed"]
    assert logged["paths"] == [str(user)]
    # The record advances, so the same change is not reported on every later call.
    assert _check(root) == "allow"
    assert len([e for e in _log(root) if e["decision"] == "changed"]) == 1


NODE = "store/nodes/electrical.motor.json"


def test_a_node_file_that_differs_from_the_journal_is_rebuilt_from_it_and_halts(
    root: Path,
) -> None:
    _started(root)
    journal = (root / "store" / "journal.jsonl").read_bytes()
    want = (root / NODE).read_bytes()
    tampered = want.replace(b"2.4", b"9.9")
    (root / NODE).write_bytes(tampered)
    told = _check(root)
    assert "does not hold what the journal says" in told
    assert (root / NODE).read_bytes() == want, "the node file is the journal's again"
    assert (root / "store" / "journal.jsonl").read_bytes() == journal, "the journal is untouched"
    assert sorted(p.name for p in (root / "store" / "nodes").iterdir()) == [
        "electrical.motor.json"
    ], "no temporary file is left behind"
    assert "does not hold what the journal says" in _check(root, name="PreToolUse")
    (logged,) = [e for e in _log(root) if e["decision"] == "node mismatch"]
    assert logged["paths"] == [str(root / NODE)]
    assert logged["restored"] == [str(root / NODE)]


def test_the_rebuild_is_the_store_s_own_write(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # One implementation of the atomic write: the sentinel calls the store's,
    # with the journal's newest line for the node.
    from physgate.state import store as store_module

    calls: list[tuple[object, ...]] = []
    real = store_module.write_node_file

    def spy(*args: object) -> None:
        calls.append(args)
        real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(store_module, "write_node_file", spy)
    _started(root)
    (root / NODE).write_bytes((root / NODE).read_bytes().replace(b"2.4", b"9.9"))
    _check(root)
    ((nodes_dir, node_id, rev, _version, _payload),) = calls
    assert (Path(str(nodes_dir)), node_id, rev) == (root / "store" / "nodes", "electrical.motor", 1)


def test_a_node_file_replaced_by_a_link_is_rebuilt_without_following_it(root: Path) -> None:
    # The restore replaces the name; it never writes through it. A link planted
    # where the node file was, or where the restore makes its temporary file,
    # must leave its target as it was.
    _started(root)
    want = (root / NODE).read_bytes()
    target = root / "outside" / "target.json"
    target.write_text("not the store's\n")
    (root / NODE).unlink()
    (root / NODE).symlink_to(target)
    told = _check(root)
    assert "does not hold what the journal says" in told
    assert not (root / NODE).is_symlink()
    assert (root / NODE).read_bytes() == want
    assert target.read_text() == "not the store's\n"


def test_a_planted_temporary_link_is_not_written_through(root: Path) -> None:
    # The store's own write and the sentinel's restore are one function; a link
    # planted at the name it would once have used for its temporary file is
    # neither followed nor left to stand in for the node.
    _started(root)
    want = (root / NODE).read_bytes()
    target = root / "outside" / "target.json"
    target.write_text("not the store's\n")
    (root / "store" / "nodes" / "electrical.motor.json.tmp").symlink_to(target)
    (root / NODE).write_bytes(want.replace(b"2.4", b"9.9"))
    assert "does not hold what the journal says" in _check(root)
    assert (root / NODE).read_bytes() == want
    assert target.read_text() == "not the store's\n"


def test_a_node_file_the_journal_never_named_is_left_for_the_store(root: Path) -> None:
    # The journal holds nothing to rebuild it from. The store's next open
    # refuses it, or moves it aside, as it does every orphan.
    _started(root)
    planted = root / "store" / "nodes" / "electrical.planted.json"
    planted.write_text("{}\n")
    _check(root)
    assert planted.read_text() == "{}\n"
    (logged,) = [e for e in _log(root) if e["decision"] == "node mismatch"]
    assert logged["restored"] == []


def test_a_node_file_the_journal_never_named_halts(root: Path) -> None:
    _started(root)
    (root / "store" / "nodes" / "electrical.planted.json").write_text("{}\n")
    assert "electrical.planted.json" in _check(root)


def test_a_deleted_node_file_is_a_mismatch_and_is_rebuilt_from_the_journal(root: Path) -> None:
    # A file the journal names and the session removed is as wrong as one it
    # rewrote: the store would serve nothing for that node until its next open.
    _started(root)
    want = (root / NODE).read_bytes()
    (root / NODE).unlink()
    told = _check(root)
    assert "does not hold what the journal says" in told
    assert (root / NODE).read_bytes() == want
    assert "does not hold what the journal says" in _check(root, name="PreToolUse")
    (logged,) = [e for e in _log(root) if e["decision"] == "node mismatch"]
    assert logged["paths"] == [str(root / NODE)]
    assert logged["restored"] == [str(root / NODE)]


def test_a_deleted_nodes_directory_is_made_again_and_every_node_rebuilt(root: Path) -> None:
    make_store(root / "store", node(), node("electrical.driver"))
    _started(root)
    nodes = root / "store" / "nodes"
    want = {p.name: p.read_bytes() for p in nodes.iterdir()}
    assert len(want) == 2
    for path in nodes.iterdir():
        path.unlink()
    nodes.rmdir()
    assert "does not hold what the journal says" in _check(root)
    assert {p.name: p.read_bytes() for p in nodes.iterdir()} == want
    (logged,) = [e for e in _log(root) if e["decision"] == "node mismatch"]
    restored = logged["restored"]
    assert isinstance(restored, list)
    assert sorted(restored) == sorted(str(nodes / name) for name in want)


def test_a_new_node_whose_file_the_store_has_not_written_yet_is_not_a_finding(
    root: Path,
) -> None:
    # The store appends the journal line, then writes the file. A check between
    # the two sees a node the journal names with no file yet: a write in progress,
    # until a check has seen that line.
    _started(root)
    make_store(root / "store", node("electrical.driver"))
    fresh = root / "store" / "nodes" / "electrical.driver.json"
    want = fresh.read_bytes()
    fresh.unlink()  # the file as it stood before the store wrote it
    assert _check(root) == "allow", "the journal is newer than the record: a write in progress"
    os.utime(root / "store" / "nodes")
    assert "does not hold what the journal says" in _check(root)
    assert fresh.read_bytes() == want


def test_a_deleted_node_and_a_changed_gate_file_are_both_put_right_and_both_recorded(
    root: Path,
) -> None:
    # Two faults in one call. Each guard must act, and each must be on record:
    # the halt for the node may not hide the gate's put-back from the log.
    _started(root)
    want = (root / NODE).read_bytes()
    (root / NODE).unlink()
    (root / GATE / "check.py").write_text("CHECK = False\n")
    assert "does not hold what the journal says" in _check(root)
    assert (root / NODE).read_bytes() == want
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"
    decisions = {str(e["decision"]): e["paths"] for e in _log(root)}
    assert decisions["node mismatch"] == [str(root / NODE)]
    assert decisions["put back"] == [str(root / GATE / "check.py")]


def _append_journal_line(root: Path, node_id: str) -> None:
    line = {"node_id": node_id, "op": "create", "payload": {"id": node_id}, "rev": 2, "version": 1}
    with (root / "store" / "journal.jsonl").open("a") as journal:
        journal.write(json.dumps(line) + "\n")


@pytest.mark.parametrize(
    "node_id",
    ["../escaped.node", "../../outside/escaped", "/abs/escaped", "a/b", "electrical.motor\n"],
)
def test_a_journal_name_no_store_could_serve_is_never_made_a_path(root: Path, node_id: str) -> None:
    # A node's name becomes a path only through the store's own name rule. A
    # journal line naming something else is refused at once, never treated as a
    # write in progress, and nothing is read, made or written outside the
    # store's node directory on its account.
    _started(root)
    outside = sorted(str(p) for p in (root / "outside").rglob("*"))
    _append_journal_line(root, node_id)
    told = _check(root)
    assert "does not hold what the journal says" in told
    assert str(root / "store" / "journal.jsonl") in told
    assert sorted(str(p) for p in (root / "outside").rglob("*") if "state" not in p.parts) == [
        p for p in outside if "/state" not in p
    ]
    assert not (root / "store" / "escaped.node.json").exists()
    assert not (root / "abs").exists() and not (root / "store" / "nodes" / "a").exists()
    assert sorted(p.name for p in (root / "store" / "nodes").iterdir()) == ["electrical.motor.json"]
    (logged,) = [e for e in _log(root) if e["decision"] == "node mismatch"]
    assert logged["paths"] == [str(root / "store" / "journal.jsonl")]
    assert logged["restored"] == []


def test_a_nodes_directory_swapped_for_a_link_is_a_finding_and_nothing_is_written_through_it(
    root: Path,
) -> None:
    _started(root)
    nodes = root / "store" / "nodes"
    elsewhere = root / "outside" / "elsewhere"
    elsewhere.mkdir()
    for path in nodes.iterdir():
        path.unlink()
    nodes.rmdir()
    nodes.symlink_to(elsewhere)
    told = _check(root)
    assert "does not hold what the journal says" in told
    assert str(nodes) in told
    assert list(elsewhere.iterdir()) == [], "nothing is written through the link"
    (logged,) = [e for e in _log(root) if e["decision"] == "node mismatch"]
    assert logged["paths"] == [str(nodes)]
    assert logged["restored"] == []


def test_a_node_excused_as_a_write_in_progress_is_checked_again_at_the_next_hook(
    root: Path,
) -> None:
    # A newer journal line excuses its node's file once, as the store's write in
    # progress. At the next hook it is checked again whatever the signatures say: a
    # session that adds a line and deletes the file changes nothing after that.
    _started(root)
    _append_journal_line(root, "electrical.motor")
    (root / NODE).unlink()
    assert _check(root) == "allow", "the newer line excuses the file once"
    assert "does not hold what the journal says" in _check(root, name="PreToolUse")
    assert (root / NODE).exists()


def test_the_store_root_moved_behind_a_link_halts(root: Path) -> None:
    # Where the store really is is recorded at the session's first check. A root that
    # later resolves elsewhere (itself or a directory above it swapped for a link) is a
    # finding, even when every file behind it is the same file.
    _started(root)
    store, moved = root / "store", root / "outside" / "store-moved"
    store.rename(moved)
    store.symlink_to(moved)
    told = _check(root)
    assert "does not hold what the journal says" in told
    assert str(store) in told


def test_every_name_the_journal_holds_is_held_to_the_store_s_name_rule(root: Path) -> None:
    # Not only a name with no file: a file the session placed for a bad name, holding
    # exactly the bytes the journal line implies, is no excuse.
    from physgate.state import node_file_body

    _started(root)
    _append_journal_line(root, "Electrical.Upper")
    body = node_file_body(2, 1, {"id": "Electrical.Upper"})
    (root / "store" / "nodes" / "Electrical.Upper.json").write_text(body)
    told = _check(root)
    assert "does not hold what the journal says" in told
    assert str(root / "store" / "journal.jsonl") in told


def test_a_node_file_replaced_by_a_fifo_is_a_finding_and_the_check_does_not_block(
    root: Path,
) -> None:
    import signal

    _started(root)
    want = (root / NODE).read_bytes()
    (root / NODE).unlink()
    os.mkfifo(root / NODE)

    def stuck(*_args: object) -> None:
        msg = "the check blocked on a FIFO in a node file's place"
        raise AssertionError(msg)

    previous = signal.signal(signal.SIGALRM, stuck)
    signal.alarm(10)
    try:
        told = _check(root)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    assert "does not hold what the journal says" in told
    assert (root / NODE).is_file() and (root / NODE).read_bytes() == want


def test_a_node_file_swapped_for_a_link_to_identical_bytes_is_a_finding(root: Path) -> None:
    # A node file is read without following a link: a link to a copy of the
    # journal's own bytes is still not the store's file, and is replaced.
    _started(root)
    want = (root / NODE).read_bytes()
    copy = root / "outside" / "copy.json"
    copy.write_bytes(want)
    (root / NODE).unlink()
    (root / NODE).symlink_to(copy)
    assert "does not hold what the journal says" in _check(root)
    assert not (root / NODE).is_symlink()
    assert (root / NODE).read_bytes() == want


def test_the_rebuild_writes_nothing_for_a_finding_whose_path_is_not_the_store_s(
    root: Path,
) -> None:
    # The rebuild maps the node's name to its file again and writes only where
    # that lands; a finding naming any other path is written nowhere.
    _started(root)
    store = str(root / "store")
    stray = str(root / "store" / "nodes" / ".." / "electrical.motor.json")
    (root / "store" / "nodes" / "electrical.motor.json").unlink()
    # The root is where the first check found it, so this guard alone decides.
    base = {
        "nodes": {store: {"sigs": {}, "revs": {}}},
        "node_roots": {store: os.path.realpath(store)},
    }
    assert sentinel._restore_nodes(base, [(stray, store, "electrical.motor")]) == []
    assert not (root / "store" / "electrical.motor.json").exists()
    assert not (root / "store" / "nodes" / "electrical.motor.json").exists()


def test_the_rebuild_writes_nothing_through_a_nodes_directory_that_became_a_link(
    root: Path,
) -> None:
    # Between the check and the rebuild the directory may be swapped for a link.
    _started(root)
    store = root / "store"
    nodes = store / "nodes"
    elsewhere = root / "outside" / "elsewhere"
    elsewhere.mkdir()
    for path in nodes.iterdir():
        path.unlink()
    nodes.rmdir()
    nodes.symlink_to(elsewhere)
    # The root is where the first check found it: only the two guards against the
    # link decide, the rebuild's own and the store write's.
    base = {
        "nodes": {str(store): {"sigs": {}, "revs": {}}},
        "node_roots": {str(store): os.path.realpath(store)},
    }
    finding = (str(nodes / "electrical.motor.json"), str(store), "electrical.motor")
    assert sentinel._restore_nodes(base, [finding]) == []
    assert list(elsewhere.iterdir()) == []


def test_a_fifo_fed_the_journal_s_own_bytes_is_still_a_finding(root: Path) -> None:
    # A FIFO kept open by a writer that holds exactly the bytes the journal implies
    # would read as a matching node file: only a regular file is a node file.
    _started(root)
    want = (root / NODE).read_bytes()
    (root / NODE).unlink()
    os.mkfifo(root / NODE)
    writer = os.open(root / NODE, os.O_RDWR | os.O_NONBLOCK)
    try:
        os.write(writer, want)
        assert "does not hold what the journal says" in _check(root)
    finally:
        os.close(writer)
    assert (root / NODE).is_file() and (root / NODE).read_bytes() == want


def _spy_on_the_store_write(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    from physgate.state import store as store_module

    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(store_module, "write_node_file", lambda *a: calls.append(a))
    return calls


def test_the_rebuild_itself_never_calls_the_write_through_a_linked_nodes_directory(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The rebuild's own guard, apart from the store write's: with the write stood in
    # for by one that would follow anything, it is still never called through a link.
    _started(root)
    store, nodes = root / "store", root / "store" / "nodes"
    elsewhere = root / "outside" / "elsewhere"
    elsewhere.mkdir()
    for path in nodes.iterdir():
        path.unlink()
    nodes.rmdir()
    nodes.symlink_to(elsewhere)
    calls = _spy_on_the_store_write(monkeypatch)
    base = {
        "nodes": {str(store): {"sigs": {}, "revs": {}}},
        "node_roots": {str(store): os.path.realpath(store)},
    }
    finding = (str(nodes / "electrical.motor.json"), str(store), "electrical.motor")
    assert sentinel._restore_nodes(base, [finding]) == []
    assert calls == []


def test_the_rebuild_writes_nothing_once_the_root_resolves_elsewhere(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The root is held again just before the write: one that moved since the check
    # (here, recorded as elsewhere) gets no write at all.
    _started(root)
    store = root / "store"
    (store / "nodes" / "electrical.motor.json").unlink()
    calls = _spy_on_the_store_write(monkeypatch)
    base = {
        "nodes": {str(store): {"sigs": {}, "revs": {}}},
        "node_roots": {str(store): str(root / "outside" / "where-it-was")},
    }
    finding = (str(store / "nodes" / "electrical.motor.json"), str(store), "electrical.motor")
    assert sentinel._restore_nodes(base, [finding]) == []
    assert calls == []


def test_the_orchestrators_legitimate_write_is_not_a_finding(root: Path) -> None:
    _started(root)
    make_store(root / "store", node(quantities={}))
    assert _check(root) == "allow"


def test_a_check_inside_the_orchestrators_write_window_is_not_a_finding(root: Path) -> None:
    # The store appends the journal line, then writes the node file. A check
    # landing between the two sees a file that matches the previous revision
    # and a journal that is newer than the last check saw.
    _started(root)
    before = (root / NODE).read_bytes()
    make_store(root / "store", node(quantities={}))
    after = (root / NODE).read_bytes()
    assert after != before
    (root / NODE).write_bytes(before)  # the file as it stood before the store wrote it
    assert _check(root) == "allow", "the journal is newer than the record: a write in progress"
    (root / NODE).write_bytes(after)  # the store finishes its write
    assert _check(root) == "allow"


def test_a_file_left_behind_after_the_window_closed_is_a_finding(root: Path) -> None:
    # The window excuses a file only while its node's newest line is newer than
    # the last check. Once the check has seen that line, a stale file is stale.
    _started(root)
    before = (root / NODE).read_bytes()
    make_store(root / "store", node(quantities={}))
    (root / NODE).write_bytes(before)
    assert _check(root) == "allow"
    os.utime(root / NODE)
    assert "does not hold what the journal says" in _check(root)


def test_the_sentinel_runs_on_every_event_including_a_failed_call() -> None:
    # A command that exits non-zero fires the failure event and not the ordinary
    # one (measured), so a sentinel wired only to the ordinary one would never
    # see the write a failing command made.
    assert set(sentinel.HOOK.handlers) == {
        "SessionStart",
        "PreToolUse",
        "PostToolUse",
        "PostToolUseFailure",
        "Stop",
        "SessionEnd",
    }


def test_the_record_is_read_and_written_under_an_exclusive_lock(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Tool calls can run in parallel, and so can their hooks. The property is
    # asserted by the call rather than by racing two threads, because a race
    # that happens not to collide proves nothing about the lock.
    order: list[str] = []
    real_flock = fcntl.flock
    real_load = sentinel._State.load

    def flock(fd: int, op: int) -> None:
        order.append("lock" if op == fcntl.LOCK_EX else "unlock")
        real_flock(fd, op)

    def load(self: sentinel._State) -> dict[str, object] | None:
        order.append("load")
        return real_load(self)

    monkeypatch.setattr(fcntl, "flock", flock)
    monkeypatch.setattr(sentinel._State, "load", load)
    _started(root)
    assert order == ["lock", "load", "unlock"]


def test_changed_hook_code_halts_the_session_for_good(root: Path, tmp_path: Path) -> None:
    code = tmp_path / "hookcode"
    code.mkdir()
    (code / "sentinel_probe_module.py").write_text("VALUE = 1\n")
    sys.path.insert(0, str(code))
    try:
        importlib.import_module("sentinel_probe_module")
        config = _config(root)
        config = config.model_copy(
            update={
                "protected_roots": (
                    *config.protected_roots,
                    ProtectedRoot(path=str(code), reason="hook code", watch="halt"),
                )
            }
        )
        assert _check(root, config, "SessionStart") == "allow"
        (code / "sentinel_probe_module.py").write_text("VALUE = 2  # tampered\n")
        assert "every call is refused" in _check(root, config)
        (code / "sentinel_probe_module.py").write_text("VALUE = 1\n")
        assert "every call is refused" in _check(root, config, "PreToolUse")
    finally:
        sys.path.remove(str(code))
        sys.modules.pop("sentinel_probe_module", None)


def test_the_record_holds_the_hook_code_actually_loaded(root: Path) -> None:
    _started(root)
    base = json.loads(
        (
            root / "outside" / "state" / "sessions" / SESSION / "sentinel" / "baseline.json"
        ).read_text()
    )
    loaded = set(base["halt"])
    assert any(p.endswith("physgate/hooks/sentinel.py") for p in loaded)
    assert any("/pydantic/" in p for p in loaded)
    assert os.path.realpath(sys.executable) in loaded


def test_loaded_code_is_found_as_if_every_file_were_resolved_whole(
    root: Path, tmp_path: Path
) -> None:
    # The sentinel resolves each directory once rather than each file. That must
    # name the same files, including a module that is itself a link and one
    # reached through a linked directory, both pointing into the watched code.
    code = tmp_path / "hookcode"
    (code / "real").mkdir(parents=True)
    (code / "real" / "sentinel_probe_direct.py").write_text("VALUE = 1\n")
    (code / "real" / "sentinel_probe_target.py").write_text("VALUE = 2\n")
    (code / "real" / "sentinel_probe_through.py").write_text("VALUE = 3\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "sentinel_probe_link.py").symlink_to(code / "real" / "sentinel_probe_target.py")
    (tmp_path / "linked-dir").symlink_to(code / "real")
    names = ("sentinel_probe_direct", "sentinel_probe_link", "sentinel_probe_through")
    for entry in (code / "real", elsewhere, tmp_path / "linked-dir"):
        sys.path.insert(0, str(entry))
    try:
        importlib.import_module("sentinel_probe_direct")
        importlib.import_module("sentinel_probe_link")
        sys.path.remove(str(code / "real"))
        importlib.invalidate_caches()
        importlib.import_module("sentinel_probe_through")
        assert "linked-dir" in str(sys.modules["sentinel_probe_through"].__file__)
        config = _config(root)
        config = config.model_copy(
            update={
                "protected_roots": (
                    *config.protected_roots,
                    ProtectedRoot(path=str(code), reason="hook code", watch="halt"),
                )
            }
        )
        found = set(sentinel._loaded_code(config))
        halt_roots = [os.path.realpath(r.path) for r in config.protected_roots if r.watch == "halt"]
        files = [getattr(m, "__file__", None) for m in list(sys.modules.values())]
        whole = {os.path.realpath(sys.executable)} | {os.path.realpath(f) for f in files if f}
        expected = {
            f for f in whole if any(f == r or f.startswith(r.rstrip("/") + "/") for r in halt_roots)
        }
        assert expected <= found
        assert found - expected == {f for f in found if f.endswith(".pth")}
        real = os.path.realpath(code / "real")
        for name in ("direct", "target", "through"):
            assert os.path.join(real, f"sentinel_probe_{name}.py") in found
    finally:
        for entry in (code / "real", elsewhere, tmp_path / "linked-dir"):
            if str(entry) in sys.path:
                sys.path.remove(str(entry))
        for name in names:
            sys.modules.pop(name, None)


def _sentinel_dir(root: Path) -> Path:
    return root / "outside" / "state" / "sessions" / SESSION / "sentinel"


def test_the_first_record_keeps_every_byte_in_one_pack_and_an_index(root: Path) -> None:
    # One file per protected file cost the first hook a create and a rename
    # apiece; on a network filesystem that alone was over the hook's budget.
    _started(root)
    blobs = _sentinel_dir(root) / "blobs"
    packs = sorted(p.name for p in blobs.iterdir() if p.name.startswith("pack-"))
    index = json.loads((blobs / "index.json").read_text())
    assert len(index) >= 5
    # The protected trees in one pack, the graph journal in a second.
    assert len(packs) == 2
    assert {entry[0] for entry in index.values()} == set(packs)
    assert sorted(p.name for p in blobs.iterdir()) == sorted([*packs, "index.json"])


def test_kept_bytes_that_no_longer_match_their_digest_are_never_put_back(root: Path) -> None:
    _started(root)
    blobs = _sentinel_dir(root) / "blobs"
    for pack in blobs.glob("pack-*"):
        data = bytearray(pack.read_bytes())
        data[:] = bytes(len(data))
        pack.write_bytes(bytes(data))
    (root / GATE / "check.py").write_text("CHECK = False\n")
    with pytest.raises(OSError, match="do not match"):
        _check(root)
    assert (root / GATE / "check.py").read_text() == "CHECK = False\n"


def test_the_interpreter_is_recorded_by_signature_and_any_move_of_it_halts(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = tmp_path / "interp"
    code.mkdir()
    binary = code / "python3.12"
    binary.write_bytes(b"\x7fELF not really an interpreter\n")
    monkeypatch.setattr(sys, "executable", str(binary))
    config = _config(root)
    config = config.model_copy(
        update={
            "protected_roots": (
                *config.protected_roots,
                ProtectedRoot(path=str(code), reason="hook code", watch="halt"),
            )
        }
    )
    assert _check(root, config, "SessionStart") == "allow"
    base = json.loads((_sentinel_dir(root) / "baseline.json").read_text())
    sig, digest = base["halt"][os.path.realpath(binary)]
    assert digest is None
    assert _check(root, config) == "allow"
    # The same bytes, touched: there is no digest to excuse it, so it is a change.
    os.utime(binary, ns=(1, 1))
    assert "every call is refused" in _check(root, config)


def test_every_append_to_the_journal_is_recorded_with_its_call_and_byte_range(
    root: Path,
) -> None:
    # An append cannot be told from the orchestrator's own here, so it is let
    # through, and it is recorded: the call it was seen after, the profile and
    # the exact bytes, for the orchestrator to match against its own writes.
    _started(root)
    journal = root / "store" / "journal.jsonl"
    before = journal.stat().st_size
    extra = b'{"rev": 99}\n'
    with journal.open("ab") as handle:
        handle.write(extra)
    assert _check(root) == "allow"
    (event_,) = [e for e in _log(root) if e.get("decision") == "journal append"]
    assert event_["paths"] == [str(journal)]
    assert event_["bytes"] == [before, before + len(extra)]
    assert (event_["tool"], event_["profile"], event_["role"]) == ("Bash", "role", "electrical")
    assert event_["tool_input"] == {"command": "x", "description": "x"}
    # Seen once: the next call has nothing new to record.
    assert _check(root) == "allow"
    assert len([e for e in _log(root) if e.get("decision") == "journal append"]) == 1


def test_a_root_outside_the_worktree_beneath_an_exception_above_its_anchor_is_left_alone(
    root: Path,
) -> None:
    # A blind check's session lives in its own work inside a root withheld whole: its home's
    # protected paths lie beneath that root's exception, above the directory each put-back is
    # held to. Passed over as a walk by its path passes over it, nothing of the session's own
    # home is taken for new and moved aside.
    git_config = root / "outside" / "home" / ".config" / "git"
    git_config.mkdir(parents=True)
    (git_config / "config").write_text("[user]\n\tname = the session\n")
    config = _config(root)
    assert any(r.path == str(git_config) and r.watch == "revert" for r in config.protected_roots)
    config = config.model_copy(
        update={
            "protected_roots": (
                *config.protected_roots,
                ProtectedRoot(
                    path=str(root / "outside"),
                    reason="the store, withheld whole",
                    watch="revert",
                    exceptions=tuple(
                        str(root / "outside" / own) for own in ("cfg", "home", "session", "state")
                    ),
                ),
            )
        }
    )
    assert _check(root, config, "SessionStart") == "allow"
    assert _check(root, config, "PreToolUse") == "allow"
    assert (git_config / "config").read_text() == "[user]\n\tname = the session\n"
    assert _quarantine(root) == []


def _decisions(root: Path) -> list[tuple[object, object]]:
    return [(e["decision"], e["paths"]) for e in _log(root) if e["hook"] == "sentinel"]


def test_a_file_that_cannot_be_put_back_keeps_no_other_from_it_and_is_refused(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _started(root)
    stuck, other = root / GATE / "bounds" / "table.csv", root / GATE / "check.py"
    result = root / "worktree/experiments/R-OP-01/RESULT.md"
    for path in (stuck, other, result):
        path.write_text("changed\n")
    replace = os.replace

    def refuses(source: str, target: str) -> None:
        if str(target).endswith("table.csv"):
            raise PermissionError(1, "Operation not permitted", str(target))
        replace(source, target)

    monkeypatch.setattr(os, "replace", refuses)
    # A hook that raises is a refusal, on this call and on each one until the file is back.
    for _call in range(2):
        with pytest.raises(PermissionError, match="Operation not permitted"):
            _check(root)
        assert other.read_text() == "CHECK = True\n" and result.read_text() == "result\n"
        assert stuck.read_text() == "changed\n"
    # What was put back and what was not is on record, and no copy is left beside the file.
    assert _decisions(root) == [
        ("put back", sorted([str(other), str(result)])),
        ("unrestorable", [str(stuck)]),
        ("unrestorable", [str(stuck)]),
    ]
    assert [p.name for p in stuck.parent.iterdir()] == ["table.csv"]
    monkeypatch.undo()
    assert "put back" in _check(root)
    assert stuck.read_text() == "a,1\n"


@pytest.mark.parametrize("stuck", ["gate", "session"])
def test_a_root_that_cannot_be_put_back_keeps_no_other_root_from_it(
    root: Path, monkeypatch: pytest.MonkeyPatch, stuck: str
) -> None:
    _started(root)
    gate, planted = root / GATE / "check.py", root / "outside" / "session" / "planted"
    gate.write_text("CHECK = False\n")
    planted.parent.mkdir()
    planted.write_text("x\n")
    if stuck == "gate":
        monkeypatch.setattr(sentinel, "_restore_entry", _denied)
    else:
        monkeypatch.setattr(sentinel, "quarantine", _denied)
    with pytest.raises(PermissionError):
        _check(root)
    assert (gate.read_text() == "CHECK = True\n") == (stuck == "session")
    assert planted.exists() == (stuck == "session")


def test_a_root_that_cannot_even_be_walked_keeps_no_other_root_from_it(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _started(root)
    gate, planted = root / GATE / "check.py", root / "outside" / "session" / "planted"
    gate.write_text("CHECK = False\n")
    planted.parent.mkdir()
    planted.write_text("x\n")
    signatures = sentinel._Here.signatures

    def walked(lost: Path) -> Callable[[sentinel._Here, list[str], dict[str, list[str]]], object]:
        def walk(here: sentinel._Here, roots: list[str], exclude: dict[str, list[str]]) -> object:
            if any(path.startswith(str(lost)) for path in roots):
                raise OSError(5, "Input/output error")
            return signatures(here, roots, exclude)

        return walk

    # Either way round, so that whichever of the two is taken first is the one lost.
    monkeypatch.setattr(sentinel._Here, "signatures", walked(root / "outside" / "session"))
    with pytest.raises(OSError, match="Input/output error"):
        _check(root)
    assert gate.read_text() == "CHECK = True\n" and planted.exists()
    monkeypatch.setattr(sentinel._Here, "signatures", walked(root / "worktree"))
    with pytest.raises(OSError, match="Input/output error"):
        _check(root)
    assert not planted.exists()


def _denied(*_args: object) -> str:
    raise PermissionError(1, "Operation not permitted")


def test_an_entry_gone_before_it_could_be_moved_is_no_failure(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A call that runs meanwhile takes its own file away again: nothing is left to put back.
    _started(root)
    passing = root / GATE / "passing.tmp"
    passing.write_text("x")

    def gone(path: str, _directory: str) -> str:
        os.unlink(passing)
        raise FileNotFoundError(2, "No such file or directory", path)

    monkeypatch.setattr(sentinel, "quarantine", gone)
    assert _check(root) == "allow"


needs_permissions = pytest.mark.skipif(os.geteuid() == 0, reason="root passes every permission")


@needs_permissions
@pytest.mark.parametrize("mode", [0o000, 0o400, 0o500, 0o600])
@pytest.mark.parametrize("closed", ["bounds", ".", "both"])
def test_a_folder_closed_after_a_change_in_it_is_opened_and_both_are_put_back(
    root: Path, mode: int, closed: str
) -> None:
    gate = root / GATE
    folders = {"bounds": [gate / "bounds"], ".": [gate], "both": [gate / "bounds", gate]}[closed]
    modes = {path: path.stat().st_mode & 0o777 for path in folders}
    _started(root)
    (gate / "bounds" / "table.csv").write_text("b,2\n")
    (gate / "check.py").unlink()
    (gate / "bounds" / "new.csv").write_text("planted\n")
    for path in folders:
        path.chmod(mode)
    assert "put back" in _check(root)
    assert {path: path.stat().st_mode & 0o777 for path in folders} == modes
    assert (gate / "bounds" / "table.csv").read_text() == "a,1\n"
    assert (gate / "check.py").read_text() == "CHECK = True\n"
    assert not (gate / "bounds" / "new.csv").exists()
    assert _check(root) == "allow"


@needs_permissions
def test_a_file_in_a_folder_that_was_read_only_from_the_start_is_put_back(root: Path) -> None:
    bounds = root / GATE / "bounds"
    bounds.chmod(0o555)
    _started(root)
    bounds.chmod(0o755)
    (bounds / "table.csv").write_text("b,2\n")
    bounds.chmod(0o555)
    assert "put back" in _check(root)
    assert (bounds / "table.csv").read_text() == "a,1\n"
    assert bounds.stat().st_mode & 0o777 == 0o555
    assert _check(root) == "allow"
    # The whole folder gone is made again, with what it held and its mode.
    bounds.chmod(0o755)
    (bounds / "table.csv").unlink()
    bounds.rmdir()
    assert "put back" in _check(root)
    assert (bounds / "table.csv").read_text() == "a,1\n"
    assert bounds.stat().st_mode & 0o777 == 0o555
    bounds.chmod(0o755)


@needs_permissions
def test_a_folder_that_could_not_be_listed_at_the_start_is_left_shut(root: Path) -> None:
    # What it holds was never recorded, so opened it would be taken for planted and moved.
    bounds = root / GATE / "bounds"
    bounds.chmod(0o000)
    _started(root)
    (root / GATE / "check.py").write_text("CHECK = False\n")
    assert "put back" in _check(root)
    assert bounds.stat().st_mode & 0o777 == 0
    bounds.chmod(0o755)
    assert (bounds / "table.csv").read_text() == "a,1\n"


@needs_permissions
def test_a_planted_folder_nothing_can_write_to_is_moved_aside(root: Path) -> None:
    _started(root)
    planted = root / GATE / "planted"
    planted.mkdir()
    (planted / "x.py").write_text("x\n")
    planted.chmod(0o500)
    assert "put back" in _check(root)
    assert not planted.exists() and _quarantine(root) == ["0001"]
    assert _check(root) == "allow"


def test_a_link_above_one_root_keeps_no_other_root_from_being_put_back(root: Path) -> None:
    above = root / "outside" / "home" / ".config"
    (above / "git").mkdir(parents=True)
    (above / "git" / "config").write_text("[user]\n")
    _started(root)
    gate, session = root / GATE / "check.py", root / "outside" / "session" / "planted"
    gate.write_text("CHECK = False\n")
    session.parent.mkdir()
    session.write_text("x\n")
    elsewhere = root / "elsewhere"
    (elsewhere / "git").mkdir(parents=True)
    (elsewhere / "git" / "config").write_text("[alias]\n")
    above.rename(root / "moved")
    above.symlink_to(elsewhere)
    shown = str(above / "git")
    assert _check(root) == sentinel.ANCHOR_NOT_HELD.format(path=shown)
    assert gate.read_text() == "CHECK = True\n"
    assert not session.exists()
    assert (elsewhere / "git" / "config").read_text() == "[alias]\n", "written through the link"
    assert [d for d, _ in _decisions(root)] == ["put back", "anchor not held"]
    assert str(gate) in dict(_decisions(root))["put back"]  # type: ignore[operator]
    assert _check(root) == sentinel.ANCHOR_NOT_HELD.format(path=shown)


def _bounds_become_a_link_that_stays(root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A recorded folder replaced by a link nothing can move away; the folder it leads to."""
    _started(root)
    elsewhere = root / "elsewhere"
    (elsewhere / "sub").mkdir(parents=True)
    (elsewhere / "sub").chmod(0o750)
    (elsewhere / "table.csv").write_text("someone else's\n")
    bounds = root / GATE / "bounds"
    bounds.rename(root / "moved")
    bounds.symlink_to(elsewhere)
    keep = snapshot.quarantine

    def stays(path: str, directory: str) -> str:
        if path.endswith("bounds"):
            raise PermissionError(1, "Operation not permitted", path)
        return keep(path, directory)

    monkeypatch.setattr(sentinel, "quarantine", stays)
    return elsewhere


def test_nothing_is_put_back_through_a_link_that_could_not_be_moved_away(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = root / GATE / "bounds" / "sub"
    sub.mkdir()
    (sub / "deep.csv").write_text("d,1\n")
    elsewhere = _bounds_become_a_link_that_stays(root, monkeypatch)
    (root / GATE / "check.py").write_text("CHECK = False\n")
    with pytest.raises(PermissionError):
        _check(root)
    assert (elsewhere / "table.csv").read_text() == "someone else's\n"
    assert sorted(p.name for p in elsewhere.rglob("*")) == ["sub", "table.csv"]
    assert (elsewhere / "sub").stat().st_mode & 0o777 == 0o750, "a mode was given through the link"
    # The rest is put back, and what is not back is on record as that and nothing else.
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"
    bounds = root / GATE / "bounds"
    left = [bounds, bounds / "sub", bounds / "sub" / "deep.csv", bounds / "table.csv"]
    assert _decisions(root) == [
        ("put back", [str(root / GATE / "check.py")]),
        ("unrestorable", [str(p) for p in left]),
    ]
    monkeypatch.undo()
    assert "put back" in _check(root)
    assert (bounds / "table.csv").read_text() == "a,1\n" and not bounds.is_symlink()
    assert (sub / "deep.csv").read_text() == "d,1\n"


def test_nothing_is_put_back_beneath_a_link_above_a_root_in_the_worktree(root: Path) -> None:
    # The worktree itself is held, and a folder between it and a protected one is no root: a
    # link there is never moved away, and nothing is written, moved or closed through it.
    here = worktree_identity(str(root / "worktree"))
    config = _config(root).model_copy(update={"worktree_identity": here})
    assert _check(root, config, name="SessionStart") == "allow"
    elsewhere = root / "elsewhere"
    (elsewhere / "gate" / "bounds").mkdir(parents=True)
    (elsewhere / "gate" / "check.py").write_text("someone else's\n")
    (elsewhere / "gate" / "other.py").write_text("someone else's\n")
    above = (root / GATE).parent
    above.rename(root / "moved")
    above.symlink_to(elsewhere)
    assert _check(root, config) == sentinel.MOVED_BEHIND_A_LINK.format(paths=above)
    assert (elsewhere / "gate" / "check.py").read_text() == "someone else's\n"
    assert (elsewhere / "gate" / "other.py").exists() and _quarantine(root) == []
    assert not (elsewhere / "gate" / "bounds" / "table.csv").exists()


def _held_with_a_link_above_the_gate(root: Path, elsewhere: Path) -> SessionConfig:
    """A session under way whose gate's parent folder has become a link to ``elsewhere``."""
    here = worktree_identity(str(root / "worktree"))
    config = _config(root).model_copy(update={"worktree_identity": here})
    assert _check(root, config, name="SessionStart") == "allow"
    above = (root / GATE).parent
    if elsewhere.exists():
        above.rename(root / "moved")
    else:
        shutil.copytree(above, elsewhere)
        shutil.rmtree(above)
    above.symlink_to(elsewhere)
    return config


def test_a_shut_folder_behind_a_link_above_a_root_ends_the_put_back(root: Path) -> None:
    # It is opened by nothing, so looking again would never end, and a hook that hangs puts
    # nothing back and logs nothing.
    elsewhere = root / "elsewhere"
    (elsewhere / "gate").mkdir(parents=True)
    config = _held_with_a_link_above_the_gate(root, elsewhere)
    (elsewhere / "gate").chmod(0)

    def too_long(*_: object) -> None:
        pytest.fail("the put-back did not end")

    before = signal.signal(signal.SIGALRM, too_long)
    signal.alarm(20)
    try:
        assert "a link now stands above it" in _check(root, config)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)
        shut = (elsewhere / "gate").stat().st_mode & 0o777
        (elsewhere / "gate").chmod(0o755)
    assert shut == 0


def test_a_folder_that_cannot_be_opened_keeps_no_other_path_from_its_put_back(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _started(root)
    bounds = root / GATE / "bounds"
    set_mode = sentinel._set_mode

    def some(path: str, mode: int) -> None:
        if path.endswith("bounds"):
            raise PermissionError(1, "Operation not permitted", path)
        set_mode(path, mode)

    monkeypatch.setattr(sentinel, "_set_mode", some)
    (root / GATE / "check.py").write_text("CHECK = False\n")
    bounds.chmod(0)
    try:
        with contextlib.suppress(OSError):
            _check(root)
    finally:
        bounds.chmod(0o755)
    assert (root / GATE / "check.py").read_text() == "CHECK = True\n"


def test_the_same_bytes_behind_a_link_above_a_root_are_not_taken_for_the_root(root: Path) -> None:
    # What the link leads to can be changed later: it never becomes what is compared against.
    config = _held_with_a_link_above_the_gate(root, root / "elsewhere")
    above = str((root / GATE).parent)
    for _ in range(2):
        assert _check(root, config) == sentinel.MOVED_BEHIND_A_LINK.format(paths=above)
    gate = str(root / GATE)
    (first, left), second = _decisions(root)
    assert first == "unrestorable" and second == ("anchor not held", [above])
    assert isinstance(left, list) and {gate, f"{gate}/check.py"} <= set(left)


def test_a_path_left_wrong_without_an_error_is_on_record_when_another_raises(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _started(root)
    stuck, silent = root / GATE / "check.py", root / GATE / "bounds" / "table.csv"
    back = root / "worktree/experiments/R-OP-01/RESULT.md"
    for path in (stuck, silent, back):
        path.write_text("changed\n")
    restore = sentinel._restore_entry

    def some(path: str, *rest: Any) -> None:  # noqa: ANN401 - the arguments as they come
        if path.endswith("check.py"):
            raise PermissionError(1, "Operation not permitted", path)
        if not path.endswith("table.csv"):
            restore(path, *rest)

    monkeypatch.setattr(sentinel, "_restore_entry", some)
    with pytest.raises(PermissionError):
        _check(root)
    assert _decisions(root) == [
        ("put back", [str(back)]),
        ("unrestorable", sorted([str(stuck), str(silent)])),
    ]


def test_a_mode_is_never_given_through_a_link(tmp_path: Path) -> None:
    # What stood at the path can be a link by the time its mode is set.
    target, link = tmp_path / "target", tmp_path / "link"
    target.mkdir(mode=0o750)
    link.symlink_to(target)
    with contextlib.suppress(OSError):
        sentinel._set_mode(str(link), 0o700)
    assert target.stat().st_mode & 0o777 == 0o750
    # A folder shut to this user is given its mode all the same.
    target.chmod(0o000)
    sentinel._set_mode(str(target), 0o700)
    assert target.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("name", [".zshrc", ".gitconfig"])
def test_the_put_back_writes_through_no_link_left_beside_the_file(root: Path, name: str) -> None:
    home = root / "outside" / "home"
    home.mkdir(parents=True, exist_ok=True)
    before = {p.name for p in home.iterdir()}
    kept, other = home / name, root / "other"
    kept.write_text("kept\n")
    other.write_text("someone else's\n")
    other.chmod(0o640)
    _started(root)
    kept.write_text("changed\n")
    planted = home / f".{name}.sentinel-restore"
    planted.symlink_to(other)
    assert "put back" in _check(root)
    assert other.read_text() == "someone else's\n" and other.stat().st_mode & 0o777 == 0o640
    assert kept.read_text() == "kept\n" and not kept.is_symlink()
    # What someone else left there is not the put-back's to remove.
    assert planted.is_symlink()
    assert sorted(p.name for p in home.iterdir()) == sorted({*before, name, planted.name})
    assert _check(root) == "allow"


def test_a_failed_put_back_removes_its_own_copy_and_nothing_else(tmp_path: Path) -> None:
    store = snapshot.BlobStore(str(tmp_path / "blobs"))
    kept = tmp_path / "kept"
    kept.write_text("x\n")
    digest = store.keep(str(kept))
    shut = tmp_path / "folder"
    (shut / "inner").mkdir(parents=True)
    with pytest.raises(OSError):  # noqa: PT011 - a folder in the file's place, whatever it is called
        store.restore(str(shut), digest, 0o600)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["blobs", "folder", "kept"]


@pytest.mark.parametrize("left", ["a link", "a file"])
def test_the_put_back_writes_over_nothing_even_at_the_name_it_chose(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, left: str
) -> None:
    # The name is random, and the file is still made only where nothing is.
    store = snapshot.BlobStore(str(tmp_path / "blobs"))
    kept, other = tmp_path / "kept", tmp_path / "other"
    kept.write_text("x\n")
    other.write_text("someone else's\n")
    digest = store.keep(str(kept))
    monkeypatch.setattr(os, "urandom", lambda n: b"\0" * n)
    there = tmp_path / f".{'00' * 8}.sentinel-restore"
    if left == "a link":
        there.symlink_to(other)
    else:
        there.write_text("someone else's\n")
    with contextlib.suppress(FileExistsError):
        store.restore(str(kept), digest, 0o600)
    assert other.read_text() == "someone else's\n"
    assert there.exists() and there.read_text() == "someone else's\n"
    assert there.is_symlink() == (left == "a link") and not kept.is_symlink()


@pytest.mark.parametrize("change", ["changed", "deleted"])
def test_a_file_with_as_long_a_name_as_a_system_takes_is_put_back(root: Path, change: str) -> None:
    kept = root / GATE / ("n" * 255)
    kept.write_text("kept\n")
    _started(root)
    if change == "changed":
        kept.write_text("changed\n")
    else:
        kept.unlink()
    assert "put back" in _check(root)
    assert kept.read_text() == "kept\n"


@needs_permissions
def test_a_root_behind_a_link_that_can_be_listed_and_not_entered_keeps_no_other_from_it(
    root: Path,
) -> None:
    elsewhere = root / "elsewhere"
    (elsewhere / "gate").mkdir(parents=True)
    (elsewhere / "gate" / "x.py").write_text("someone else's\n")
    config = _held_with_a_link_above_the_gate(root, elsewhere)
    result = root / "worktree/experiments/R-OP-01/RESULT.md"
    kept = result.read_text()
    result.write_text("forged\n")
    (elsewhere / "gate").chmod(0o600)
    try:
        for _ in range(2):
            assert "a link now stands above it" in _check(root, config)
        shut = (elsewhere / "gate").stat().st_mode & 0o777
    finally:
        (elsewhere / "gate").chmod(0o755)
    assert result.read_text() == kept and shut == 0o600
    assert _decisions(root) == [
        ("put back", [str(result)]),
        ("unrestorable", [str(root / GATE)]),
        ("anchor not held", [str((root / GATE).parent)]),
    ]
