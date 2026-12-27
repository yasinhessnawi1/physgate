"""A sentinel that halted for another cause still compares the graph journal, and says it once.

It used to give its kept refusal before it compared anything. A journal rewritten after such a
halt, by a process still running for example, was then on no record, and what reads the record took
"not compared" for "not rewritten". Now every check compares the journal, the refusal stays the one
the session was halted with, and the finding is one line of the hook log. The halt is saved with a
state no journal can match, so a check stopped before it logs the finding leaves it to the next one,
whatever the journal holds by then. A journal that only grew is an append,
and a comparison that cannot be made counts as a change.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hook_helpers import SESSION
from test_the_sentinel_puts_back_what_moved import (
    _check,
    _config,
    _log,
    _started,
    root,  # noqa: F401 - the protected tree each test runs on
)

from physgate.hooks import sentinel
from physgate.hooks.settings import worktree_identity
from physgate.hooks.state import LOG_NAME, append_log

FOUND = "journal changed"
GREW = "journal append"
LINE = b'{"not": "a record"}\n'


class StoppedError(BaseException):
    """The check's process is killed here."""


def _journal(top: Path) -> Path:
    return top / "store" / "journal.jsonl"


def _record(top: Path) -> Path:
    return top / "outside" / "state" / "sessions" / SESSION / "sentinel" / "baseline.json"


def _rewrite(top: Path, at: int = 0) -> None:
    """One byte of the journal changed in its place: its size and its file are what they were."""
    with _journal(top).open("r+b") as out:
        out.seek(at)
        out.write(b"#")


def _grow(top: Path) -> None:
    with _journal(top).open("ab") as out:
        out.write(LINE)


def _decided(top: Path) -> list[str]:
    return [str(line["decision"]) for line in _log(top)]


def _edit(top: Path, change: Callable[[dict[str, Any]], None]) -> None:
    base = json.loads(_record(top).read_text())
    change(base)
    _record(top).write_text(json.dumps(base))


def _node_mismatch(top: Path) -> None:
    (path,) = (top / "store" / "nodes").glob("*.json")
    path.write_text(path.read_text().replace("motor", "rotor"))


def _code_changed(top: Path) -> None:
    """The record holds other bytes for a file the hooks run from than the file has."""

    def other(base: dict[str, Any]) -> None:
        path = next(p for p, (_sig, digest) in sorted(base["halt"].items()) if digest)
        base["halt"][path] = [[0], "0" * 64]

    _edit(top, other)


def _worktree_moved(top: Path) -> None:
    (top / "worktree").rename(top / "moved")
    (top / "worktree").mkdir()


def _way_changed(top: Path) -> None:
    (top / "worktree" / "src" / "physgate").rename(top / "moved")
    (top / "worktree" / "src" / "physgate").symlink_to(top / "moved")


HALTS: dict[str, tuple[Callable[[Path], None], str]] = {
    "a node file": (_node_mismatch, "node mismatch"),
    "the hooks' code": (_code_changed, "halt"),
    "the worktree": (_worktree_moved, "worktree not held"),
    "a link on the way": (_way_changed, "anchor not held"),
}


@pytest.fixture(params=sorted(HALTS))
def halt(request: pytest.FixtureRequest) -> tuple[Callable[[Path], None], str]:
    return HALTS[request.param]


@pytest.fixture
def config(root: Path) -> Any:  # noqa: ANN401, F811
    """The session's configuration, made once: it holds the worktree's identity at the start."""
    identity = worktree_identity(str(root / "worktree"))
    return _config(root).model_copy(update={"worktree_identity": identity})


def _halted(top: Path, config: Any, halt: tuple[Callable[[Path], None], str]) -> str:  # noqa: ANN401
    """The session halted for the cause ``halt`` names, and nothing said of the journal yet."""
    assert _check(top, config, name="SessionStart") == "allow"
    halt[0](top)
    told = _check(top, config)
    assert halt[1] in _decided(top) and FOUND not in _decided(top)
    return told


def test_a_journal_rewritten_after_another_halt_is_on_the_log_once_and_the_refusal_stays(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    halt: tuple[Callable[[Path], None], str],
) -> None:
    told = _halted(root, config, halt)
    _rewrite(root)
    held = _journal(root).read_bytes()
    assert _check(root, config) == told
    assert _decided(root).count(FOUND) == 1, "nothing says the journal was rewritten"
    (line,) = [line for line in _log(root) if line["decision"] == FOUND]
    assert (line["hook"], line["session"]) == ("sentinel", SESSION)
    assert line["paths"] == [str(_journal(root))]
    # The check after the session's stop reads a second line as a check of its own that failed.
    assert _check(root, config, name="SessionEnd") == told
    assert _decided(root).count(FOUND) == 1
    assert _journal(root).read_bytes() == held, "a journal is never put back"


def test_a_journal_rewritten_before_the_check_that_halts_for_another_cause_is_on_the_log(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    halt: tuple[Callable[[Path], None], str],
) -> None:
    """In the very check that halts, which may be the session's last."""
    assert _check(root, config, name="SessionStart") == "allow"
    halt[0](root)
    _rewrite(root)
    assert _check(root, config) != "allow"
    assert _decided(root).count(FOUND) == 1


def test_a_journal_that_only_grew_after_a_halt_is_an_append(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    halt: tuple[Callable[[Path], None], str],
) -> None:
    told = _halted(root, config, halt)
    first = _journal(root).stat().st_size
    _grow(root)
    assert _check(root, config) == told
    assert _check(root, config) == told
    assert FOUND not in _decided(root)
    grown = [line["bytes"] for line in _log(root) if line["decision"] == GREW]
    assert grown == [[first, first + len(LINE)]], "each append is told once"


def test_what_was_appended_after_a_halt_and_then_changed_is_a_rewrite(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    halt: tuple[Callable[[Path], None], str],
) -> None:
    told = _halted(root, config, halt)
    first = _journal(root).stat().st_size
    _grow(root)
    assert _check(root, config) == told
    _rewrite(root, at=first)
    assert _check(root, config) == told
    assert _decided(root).count(FOUND) == 1


@pytest.mark.parametrize("how", ["a link", "a folder", "gone", "a record without it", "an error"])
def test_a_journal_that_cannot_be_compared_after_a_halt_counts_as_rewritten(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
    how: str,
) -> None:
    told = _halted(root, config, HALTS["a node file"])
    journal = _journal(root)
    if how == "a record without it":
        _edit(root, lambda base: base.pop("journal"))
    elif how == "an error":

        def fails(_path: str) -> None:
            raise MemoryError

        monkeypatch.setattr(sentinel, "_read_journal", fails)
    else:
        journal.rename(root / "kept.jsonl")
        if how == "a link":
            journal.symlink_to(root / "kept.jsonl")
        elif how == "a folder":
            journal.mkdir()
    assert _check(root, config) == told
    assert _decided(root).count(FOUND) == 1


def test_an_append_whose_bytes_cannot_be_kept_is_no_rewrite(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The comparison was made; only the sentinel's own copy was not."""
    told = _halted(root, config, HALTS["a node file"])
    _grow(root)

    def full(_root: str, _blobs: Any) -> None:  # noqa: ANN401
        raise OSError(28, "no space")

    with monkeypatch.context() as patched:
        patched.setattr(sentinel, "_journal_state", full)
        assert _check(root, config) == told
    assert FOUND not in _decided(root)
    _rewrite(root)
    assert _check(root, config) == told
    assert _decided(root).count(FOUND) == 1


def test_a_comparison_that_fails_as_the_session_ends_on_its_way_counts_as_rewritten(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _check(root, config, name="SessionStart") == "allow"
    _way_changed(root)

    def fails(_path: str) -> None:
        raise MemoryError

    monkeypatch.setattr(sentinel, "_read_journal", fails)
    with pytest.raises(MemoryError):
        _check(root, config)
    assert _decided(root).count(FOUND) == 1


@pytest.mark.parametrize("cause", ["none", *sorted(HALTS)])
def test_a_check_stopped_as_it_saves_its_halt_has_the_finding_on_the_log(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
    cause: str,
) -> None:
    """The journal is as it was again before anything looks a second time."""
    assert _check(root, config, name="SessionStart") == "allow"
    if cause != "none":
        HALTS[cause][0](root)
    kept = _journal(root).read_bytes()
    _rewrite(root)
    save = sentinel._State.save  # noqa: SLF001 - the write the check is stopped after

    def stopped(state: Any, base: dict[str, Any]) -> None:  # noqa: ANN401
        save(state, base)
        raise StoppedError

    with monkeypatch.context() as patched:
        patched.setattr(sentinel._State, "save", stopped)  # noqa: SLF001
        with pytest.raises(StoppedError):
            _check(root, config)
    assert json.loads(_record(root).read_text())["halted"]
    with _journal(root).open("r+b") as out:
        out.write(kept[:1])
    assert _check(root, config) != "allow"
    assert _decided(root).count(FOUND) == 1


@pytest.mark.parametrize("cause", ["none", *sorted(HALTS)])
def test_a_check_stopped_as_it_logs_the_finding_has_its_halt_saved(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
    cause: str,
) -> None:
    """The session is refused to its end, though the journal is as it was again."""
    assert _check(root, config, name="SessionStart") == "allow"
    if cause != "none":
        HALTS[cause][0](root)
    kept = _journal(root).read_bytes()
    _rewrite(root)
    write = append_log

    def stopped(config: Any, record: dict[str, Any]) -> None:  # noqa: ANN401
        write(config, record)
        if record["decision"] == FOUND:
            # A process that is killed saves nothing on its way out.
            patched.setattr(sentinel._State, "save", lambda _state, _base: None)  # noqa: SLF001
            raise StoppedError

    with monkeypatch.context() as patched:
        patched.setattr(sentinel, "append_log", stopped)
        with pytest.raises(StoppedError):
            _check(root, config)
    with _journal(root).open("r+b") as out:
        out.write(kept[:1])
    assert _check(root, config) != "allow", "the session goes on after a rewritten journal"
    assert _decided(root).count(FOUND) == 1


def test_a_halt_for_the_worktree_is_saved_before_the_finding_is_logged(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Everything is as it was again before the next check, and the session stays refused."""
    assert _check(root, config, name="SessionStart") == "allow"
    _worktree_moved(root)
    _rewrite(root)

    def stopped(_config: Any, _record: dict[str, Any]) -> None:  # noqa: ANN401
        patched.setattr(sentinel._State, "save", lambda _state, _base: None)  # noqa: SLF001
        raise StoppedError

    with monkeypatch.context() as patched:
        patched.setattr(sentinel, "append_log", stopped)
        with pytest.raises(StoppedError):
            _check(root, config)
    (root / "worktree").rmdir()
    (root / "moved").rename(root / "worktree")
    assert _check(root, config) == sentinel.WORKTREE_NOT_HELD
    assert _decided(root).count(FOUND) == 1


def test_a_failed_comparison_whose_finding_was_not_logged_is_told_by_the_next_check(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told = _halted(root, config, HALTS["a node file"])

    def fails(_path: str) -> None:
        raise MemoryError

    def stopped(_config: Any, _record: dict[str, Any]) -> None:  # noqa: ANN401
        raise StoppedError

    with monkeypatch.context() as patched:
        patched.setattr(sentinel, "_read_journal", fails)
        patched.setattr(sentinel, "append_log", stopped)
        with pytest.raises(StoppedError):
            _check(root, config)
    assert _check(root, config) == told
    assert _decided(root).count(FOUND) == 1


@pytest.mark.parametrize("cause", ["none", *sorted(HALTS)])
def test_a_finding_is_on_the_log_where_the_record_cannot_be_saved(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
    cause: str,
) -> None:
    """The next check compares with the old record: it finds nothing once the bytes are back."""
    if cause == "none":
        assert _check(root, config, name="SessionStart") == "allow"
    else:
        _halted(root, config, HALTS[cause])
    before = _journal(root).read_bytes()
    _rewrite(root)

    def full(self: object, base: dict[str, Any]) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(sentinel._State, "save", full)
        with pytest.raises(OSError, match="No space left"):
            _check(root, config)
    with _journal(root).open("r+b") as out:
        out.write(before)
    assert _decided(root).count(FOUND) == 1, "the finding went with the record"


def test_a_halt_is_kept_where_the_finding_cannot_be_logged(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _check(root, config, name="SessionStart") == "allow"
    kept = _journal(root).read_bytes()
    _rewrite(root)

    def full(_config: Any, _record: dict[str, Any]) -> None:  # noqa: ANN401
        raise OSError(28, "no space")

    with monkeypatch.context() as patched:
        patched.setattr(sentinel, "append_log", full)
        with pytest.raises(OSError, match="no space"):
            _check(root, config)
    with _journal(root).open("r+b") as out:
        out.write(kept[:1])
    assert "rewritten or replaced" in _check(root, config)
    assert _decided(root).count(FOUND) == 1


@pytest.mark.parametrize(
    "other",
    [
        {"hook": "sentinel", "session": "another", "decision": FOUND},
        {"hook": "another", "session": SESSION, "decision": FOUND},
        {"hook": "sentinel", "session": SESSION, "decision": GREW},
        ["no record"],
    ],
)
def test_only_the_session_s_own_finding_is_one_already_told(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    other: Any,  # noqa: ANN401
) -> None:
    _halted(root, config, HALTS["a node file"])
    log = root / "outside" / "state" / LOG_NAME
    with log.open("a") as out:
        out.write(json.dumps(other) + '\n{"cut": ')
        out.write("\n")
    _rewrite(root)
    _check(root, config)
    told = [json.loads(line) for line in log.read_text().splitlines() if line != '{"cut": ']
    mine = {"hook": "sentinel", "session": SESSION, "decision": FOUND}
    assert sum(isinstance(t, dict) and mine.items() <= t.items() for t in told) == 1


def test_a_halt_with_the_journal_as_it_was_adds_nothing(
    root: Path,  # noqa: F811
    config: Any,  # noqa: ANN401
    halt: tuple[Callable[[Path], None], str],
) -> None:
    told = _halted(root, config, halt)
    before = _decided(root)
    kept = os.stat(_record(root)).st_mtime_ns
    assert _check(root, config) == told
    assert _decided(root) == before
    assert os.stat(_record(root)).st_mtime_ns == kept, "the record was written for nothing"


def test_a_journal_that_was_not_there_at_the_start_is_no_rewrite(root: Path) -> None:  # noqa: F811
    _journal(root).rename(root / "kept.jsonl")
    for node in (root / "store" / "nodes").glob("*.json"):
        node.unlink()
    _started(root)
    (root / "worktree" / "src" / "physgate").rename(root / "moved")
    (root / "worktree" / "src" / "physgate").symlink_to(root / "moved")
    assert _check(root) != "allow"
    (root / "kept.jsonl").rename(_journal(root))
    _check(root)
    assert FOUND not in _decided(root)
    _rewrite(root)
    _check(root)
    assert _decided(root).count(FOUND) == 1
