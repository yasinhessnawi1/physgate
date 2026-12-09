"""Arm E of R-OR-04, R-OR-03's carried over: a torn line on disk at the kill, in the child only.

The three append-only files (the event log, the task ledger, the graph journal) are
each written through a handle their class opens with ``Path.open("ab")`` and writes
one whole line to per append, then flushes and syncs. In the ``physgate run`` child
of an arm E cycle, and nowhere else, ``Path.open`` is wrapped so that the handle of
those three files counts its writes. At the ``n``-th write to the chosen file the
wrapper writes the line's first ``c`` bytes and no newline, flushes and syncs them,
writes a marker file outside the run directory, and blocks until the harness sends
the process SIGKILL. ``src/`` is not changed: the wrapper is to the writer's handle
what arm A's stand-in is to the session dispatcher.

The event log's and the task ledger's writers also name every append in the run's write
account before they make it (``intend``), and record it once written (``wrote``); the graph
store holds its journal to its own record of the writes it intended. The wrapper sits under
those records, on the handle's ``write``: it changes only the bytes that reach the file, so
what the records say of the torn append is the orchestrator's own. Every other attribute of
the handle (``fileno`` among them, which the held-file record reads) is the real file's.

``c`` is drawn in the child, from the cycle's seeded generator, once the line being
written is known: ``rng = random.Random(90_000 + k)`` draws the file, then ``n``, and
then ``c = rng.randint(1, L)``, ``L`` the line's length without its newline
(``CRITERIA.md`` §5, "Kill anchor, arm E"). The driver draws the file and ``n`` from
the same generator, so both sides agree.

In the reference run the wrapper only counts: every write to the three files is
logged with its length, so ``W_f`` (the lines the orchestrator's process appended
to file ``f``) is read from the reference's own log.

In the resume child of a cycle, the readers' torn-tail drops are recorded (C2): each
class's first open records how many bytes it dropped as a torn tail.
"""

from __future__ import annotations

import json
import os
import pathlib
import random
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

#: The three files, as named relative to the run directory, in the order ``f`` indexes.
FILES = ("events.jsonl", "ledger.jsonl", "store/journal.jsonl")
#: The cycle's specification, written by the driver beside the run directory.
SPEC = "torn_spec.json"
#: Every write the wrapper saw, one JSON line each, beside the run directory.
WRITES = "torn_writes.jsonl"
#: What each reader dropped as a torn tail at the resume, one JSON line each.
DROPS = "reader_drops.jsonl"


def draw(seed: int, counts: dict[str, int]) -> tuple[int, int, random.Random]:
    """The file index and the write number for seed ``k``, and the generator to draw ``c`` from.

    ``counts`` is ``W_f`` per file name, from the reference run.
    """
    rng = random.Random(90_000 + seed)
    f = rng.randrange(3)
    n = rng.randint(1, counts[FILES[f]])
    return f, n, rng


def _append_line(path: Path, record: dict[str, Any]) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, json.dumps(record).encode() + b"\n")
    finally:
        os.close(fd)


class _State:
    def __init__(self, run_dir: Path, spec: dict[str, Any]) -> None:
        self.run_dir = run_dir.resolve()
        self.spec = spec
        self.lock = threading.Lock()
        self.written: dict[str, int] = dict.fromkeys(FILES, 0)
        self.log = run_dir.parent / WRITES
        self.target: str | None = None
        self.n = 0
        self.rng: random.Random | None = None
        if spec["mode"] == "tear":
            f, n, rng = draw(int(spec["seed"]), spec["counts"])
            self.target, self.n, self.rng = FILES[f], n, rng

    def name_of(self, path: pathlib.Path) -> str | None:
        try:
            resolved = path.resolve()
        except OSError:
            return None
        for name in FILES:
            if resolved == self.run_dir / name:
                return name
        return None


class CountingHandle:
    """A writer handle that counts its writes and, at the chosen one, tears the line."""

    def __init__(self, inner: Any, name: str, state: _State) -> None:  # noqa: ANN401 - a file
        self._inner = inner
        self._name = name
        self._state = state

    def write(self, data: bytes) -> int:
        state = self._state
        with state.lock:
            state.written[self._name] += 1
            count = state.written[self._name]
        length = len(data) - 1 if data.endswith(b"\n") else len(data)
        tear = state.target == self._name and count == state.n and state.rng is not None
        _append_line(state.log, {"file": self._name, "write": count, "length": length})
        if not tear:
            return int(self._inner.write(data))
        assert state.rng is not None
        c = state.rng.randint(1, length)
        self._inner.write(data[:c])
        self._inner.flush()
        os.fsync(self._inner.fileno())
        marker = Path(state.spec["marker"])
        record = {
            "file": self._name,
            "n": count,
            "c": c,
            "L": length,
            "pid": os.getpid(),
            "size_after_torn_write": os.fstat(self._inner.fileno()).st_size,
        }
        tmp = marker.with_suffix(".tmp")
        tmp.write_bytes(json.dumps(record).encode())
        os.replace(tmp, marker)
        # Blocked until the harness's SIGKILL: nothing more is written by this process.
        threading.Event().wait()
        return 0  # pragma: no cover - never reached

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401 - the wrapped file's own
        return getattr(self._inner, name)

    def __enter__(self) -> CountingHandle:
        return self

    def __exit__(self, *exc: object) -> None:
        self._inner.close()


def install(root: Path) -> None:
    """Wrap ``Path.open`` in this process for the run under ``root``, as its spec says."""
    spec = json.loads((root / SPEC).read_text())
    state = _State(root / "run", spec)
    real_open: Callable[..., Any] = pathlib.Path.open

    def opened(self: pathlib.Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        handle = real_open(self, mode, *args, **kwargs)
        if "a" in mode and "b" in mode:
            name = state.name_of(self)
            if name is not None:
                return CountingHandle(handle, name, state)
        return handle

    pathlib.Path.open = opened  # type: ignore[method-assign]


def record_drops(root: Path) -> None:
    """Record, at each reader's open in this process, the torn tail it dropped (C2)."""
    from physgate.orchestrator.events import EventLog
    from physgate.state.store import Store
    from physgate.state.task_ledger import TaskLedger

    log = root / DROPS
    run_dir = (root / "run").resolve()

    def wrap(cls: type, name: str, path_of: Callable[[Any], Path]) -> None:
        original: Callable[..., None] = getattr(cls, "__init__")  # noqa: B009

        def init(self: Any, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
            original(self, *args, **kwargs)
            try:
                where = path_of(self).resolve()
            except OSError:
                return
            if where == run_dir / name:
                dropped = int(getattr(self, "torn_tail_bytes", 0) or 0)
                _append_line(log, {"file": name, "torn_tail_bytes": dropped})

        setattr(cls, "__init__", init)  # noqa: B010

    wrap(EventLog, FILES[0], lambda h: Path(h.path))
    wrap(TaskLedger, FILES[1], lambda h: Path(h.path))
    wrap(Store, FILES[2], lambda h: Path(h.journal_path))


def writes(root: Path) -> list[dict[str, Any]]:
    """Every write the wrapper logged under ``root``, in order."""
    path = root / WRITES
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def drops(root: Path) -> list[dict[str, Any]]:
    """Every reader drop recorded under ``root``, in order."""
    path = root / DROPS
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
