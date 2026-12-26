"""The tool environment is recorded as measured, refused where it may not lie, held to its bytes.

Each refusal has a failing input beside a passing one. The interpreter and the native tools are
answered by a stand-in runner, so what is tested is the judgement, not a machine's Python.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from physgate.toolenv import manifest as walking
from physgate.toolenv import record
from physgate.toolenv.exceptions import ToolEnvironmentError
from physgate.toolenv.manifest import manifest, scan
from physgate.toolenv.record import (
    Runner,
    ToolEnvironment,
    hold,
    measure,
    require_same,
    require_unchanged,
)


def _environment(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A tree shaped like an environment: an interpreter, a library file, a native tool."""
    root = tmp_path / "env"
    (root / "bin").mkdir(parents=True)
    (root / "lib" / "control").mkdir(parents=True)
    python = root / "bin" / "python3"
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    tool = root / "bin" / "avr-gcc"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    (root / "lib" / "control" / "margins.py").write_text("def margin(): return 1\n")
    # Provisioned an hour before, as a real environment is: a stat's times come from a clock
    # that moves once a tick, so an edit of the same size made within the tick the file was
    # written in would keep every time the scan reads, and a row would test the clock.
    an_hour_ago = time.time() - 3600
    for path in (root, *root.rglob("*")):
        os.utime(path, (an_hour_ago, an_hour_ago), follow_symlinks=False)
    return root, python, tool


def _runner(
    root: Path,
    *,
    physgate: bool = False,
    prefix: str | None = None,
    changes: dict[str, object] | None = None,
) -> Runner:
    answer: dict[str, object] = {
        "version": "3.12.9",
        "prefix": prefix or str(root),
        "base_prefix": str(root),
        "exec_prefix": str(root),
        "base_exec_prefix": str(root),
        # The standard library's archive is on the path whether or not it exists.
        "path": [str(root / "lib" / "python312.zip"), str(root / "lib")],
        "physgate": physgate,
        "distributions": [["control", "0.10.1"], ["numpy", "2.1.2"]],
    }
    answer.update(changes or {})

    def run(argv: Sequence[str]) -> str | None:
        if argv[1:2] == ["--version"]:
            return "avr-gcc (GCC) 7.3.0\nCopyright\n"
        return json.dumps(answer)

    return run


def _measure(
    root: Path,
    python: Path,
    tool: Path,
    *,
    runner: Runner | None = None,
    forbidden: dict[str, Path] | None = None,
) -> ToolEnvironment:
    if forbidden is None:
        forbidden = {"the harness checkout": root.parent / "harness"}
    return measure(
        str(python),
        [str(root)],
        native={"avr-gcc": str(tool)},
        forbidden=forbidden,
        runner=runner or _runner(root),
    )


def test_the_record_says_what_was_measured(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    env = _measure(root, python, tool)
    assert env.python_version == "3.12.9"
    assert [(d.name, d.version) for d in env.distributions] == [
        ("control", "0.10.1"),
        ("numpy", "2.1.2"),
    ]
    assert env.native_tools[0].version == "avr-gcc (GCC) 7.3.0"
    assert env.manifest_digest == manifest([root]).digest
    assert env.entries == manifest([root]).entries


def test_a_library_file_edited_after_the_record_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    env = _measure(root, python, tool)
    require_same(env, forbidden={}, runner=_runner(root))
    (root / "lib" / "control" / "margins.py").write_text("def margin(): return 2\n")
    with pytest.raises(ToolEnvironmentError) as refused:
        require_same(env, forbidden={}, runner=_runner(root))
    assert "manifest_digest" in refused.value.context["changed"]


def test_no_program_of_a_changed_environment_is_run_before_it_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    env = _measure(root, python, tool)
    ran: list[Sequence[str]] = []
    answers = _runner(root)

    def runner(argv: Sequence[str]) -> str | None:
        ran.append(argv)
        return answers(argv)

    # Unchanged, both are asked, and hold it to what it answered then.
    assert hold(env, forbidden={}, runner=runner) == scan([root])
    assert [argv[0] for argv in ran] == [str(python), str(tool)]
    for program in (python, tool):
        ran.clear()
        was = program.read_text()
        program.write_text(was + "touch /ran\n")
        with pytest.raises(ToolEnvironmentError) as refused:
            hold(env, forbidden={}, runner=runner)
        assert "not the one this run recorded" in str(refused.value)
        assert refused.value.context["changed"] == "manifest_digest,total_bytes"
        assert ran == [], program.name
        program.write_text(was)
    # The same bytes that answer otherwise are refused still, after the programs were asked.
    with pytest.raises(ToolEnvironmentError) as refused:
        hold(env, forbidden={}, runner=_runner(root, changes={"version": "3.12.10"}))
    assert refused.value.context["changed"] == "python_version"


def test_a_write_that_puts_the_modification_time_back_is_still_seen(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    env = _measure(root, python, tool)
    at_start = scan([root])
    require_unchanged(env, at_start)
    library = root / "lib" / "control" / "margins.py"
    before = os.stat(library)
    # Setting a file's times stamps its change time with the clock as it is, which moves once a
    # tick; a session writes long after its environment was provisioned. So the edit waits
    # until a change would be stamped later than the file's last one, or the row tests the tick.
    tick = tmp_path / "tick"
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        tick.write_text("x")
        if os.stat(tick).st_ctime_ns > before.st_ctime_ns:
            break
        time.sleep(0.001)
    library.write_text("def margin(): return 3\n")  # same size, other bytes
    os.utime(library, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(ToolEnvironmentError):
        require_unchanged(env, at_start)


def test_an_added_or_removed_file_changes_the_scan(tmp_path: Path) -> None:
    root, _, _ = _environment(tmp_path)
    at_start = scan([root])
    (root / "lib" / "control" / "planted.pth").write_text("import os\n")
    assert scan([root]) != at_start
    (root / "lib" / "control" / "planted.pth").unlink()
    (root / "lib" / "control" / "margins.py").unlink()
    assert scan([root]) != at_start


def test_a_file_with_a_second_name_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    _measure(root, python, tool)
    os.link(root / "lib" / "control" / "margins.py", tmp_path / "cache-copy.py")
    with pytest.raises(ToolEnvironmentError, match="another name"):
        _measure(root, python, tool)


def test_a_link_out_of_the_roots_is_refused_and_one_inside_is_kept(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    (root / "lib" / "inside").symlink_to(root / "lib" / "control")
    _measure(root, python, tool)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (root / "lib" / "outside").symlink_to(outside)
    with pytest.raises(ToolEnvironmentError, match="leads outside"):
        _measure(root, python, tool)


def test_a_pipe_in_the_environment_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    _measure(root, python, tool)
    os.mkfifo(root / "lib" / "pipe")
    with pytest.raises(ToolEnvironmentError, match="not a file"):
        _measure(root, python, tool)


@pytest.mark.parametrize("where", ["inside", "holding"])
def test_an_environment_overlapping_a_forbidden_place_is_refused(
    tmp_path: Path, where: str
) -> None:
    root, python, tool = _environment(tmp_path)
    _measure(root, python, tool, forbidden={"a session's worktree": tmp_path / "worktree"})
    place = tmp_path if where == "inside" else root / "lib"
    with pytest.raises(ToolEnvironmentError, match="overlaps a session's worktree"):
        _measure(root, python, tool, forbidden={"a session's worktree": place})


def test_an_interpreter_that_can_import_the_harness_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    with pytest.raises(ToolEnvironmentError, match="import the harness"):
        _measure(root, python, tool, runner=_runner(root, physgate=True))


def test_programs_and_the_prefix_must_lie_inside_the_roots(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    stray = tmp_path / "stray"
    stray.write_text("#!/bin/sh\n")
    stray.chmod(0o755)
    with pytest.raises(ToolEnvironmentError, match="outside its roots"):
        _measure(root, python, stray)
    with pytest.raises(ToolEnvironmentError, match="prefix lies outside"):
        _measure(root, python, tool, runner=_runner(root, prefix=str(tmp_path)))


def test_a_relative_path_and_a_linked_root_are_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    with pytest.raises(ToolEnvironmentError, match="absolute"):
        measure("bin/python3", [str(root)], native={}, forbidden={}, runner=_runner(root))
    (tmp_path / "alias").symlink_to(root)
    with pytest.raises(ToolEnvironmentError, match="through a link"):
        manifest([tmp_path / "alias"])


def test_nested_roots_are_refused(tmp_path: Path) -> None:
    root, _, _ = _environment(tmp_path)
    (tmp_path / "other").mkdir()
    manifest([root, tmp_path / "other"])
    with pytest.raises(ToolEnvironmentError, match="inside another"):
        manifest([root, root / "lib"])


def test_an_interpreter_that_answers_no_json_object_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    for answer in ("not json", "[1, 2]", None):

        def run(argv: Sequence[str], answer: str | None = answer) -> str | None:
            return "tool 1.0\n" if argv[1:2] == ["--version"] else answer

        def measured(run: Callable[[Sequence[str]], str | None] = run) -> object:
            return _measure(root, python, tool, runner=run)

        raised = _raised(measured)
        assert isinstance(raised, ToolEnvironmentError), (answer, raised)


def test_a_native_tool_without_a_printable_version_line_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    good = _runner(root)

    def run(argv: Sequence[str]) -> str | None:
        return "\x1b[31mred\n" if argv[1:2] == ["--version"] else good(argv)

    with pytest.raises(ToolEnvironmentError, match="version line"):
        _measure(root, python, tool, runner=run)


def test_a_program_named_from_outside_the_roots_is_refused_even_if_it_leads_inside(
    tmp_path: Path,
) -> None:
    # A name outside the roots is in no manifest, so it could be repointed unseen after the
    # check; only the bytes it led to when measured were ever held to the record.
    root, python, tool = _environment(tmp_path)
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    (shelf / "avr-gcc").symlink_to(tool)
    (shelf / "python3").symlink_to(python)
    with pytest.raises(ToolEnvironmentError, match="named outside"):
        _measure(root, python, shelf / "avr-gcc")
    with pytest.raises(ToolEnvironmentError, match="named outside"):
        _measure(root, shelf / "python3", tool)


def test_a_link_inside_the_roots_repointed_between_sessions_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    other = root / "bin" / "other-gcc"
    other.write_text("#!/bin/sh\n")
    other.chmod(0o755)
    named = root / "bin" / "gcc"
    named.symlink_to(tool)
    env = _measure(root, python, named)
    assert getattr(env.native_tools[0], "resolved", None) == str(tool.resolve())
    at_start = scan([root])
    require_unchanged(env, at_start)
    named.unlink()
    named.symlink_to(other)
    with pytest.raises(ToolEnvironmentError):
        require_unchanged(env, at_start)


def test_a_link_that_passes_through_a_place_outside_the_roots_is_refused(tmp_path: Path) -> None:
    # Its own text and its end both lie inside the roots, but a link outside them sits on the
    # way, and that one can be repointed without any entry of the environment changing.
    root, python, tool = _environment(tmp_path)
    outside = tmp_path / "outside-link"
    outside.symlink_to(tool)
    (root / "bin" / "gcc").symlink_to(outside)
    with pytest.raises(ToolEnvironmentError, match="leads outside"):
        _measure(root, python, tool)


def test_a_link_whose_dot_dot_runs_after_another_link_out_of_the_roots_is_refused(
    tmp_path: Path,
) -> None:
    # The text "a/../outside/back" folds, as text, to a place inside the environment, and its
    # end lies inside too; but the system follows "a" (here, the environment's top) before it
    # applies "..", so the walk passes through "outside", which no scan covers and which could
    # be repointed at any time.
    root, python, tool = _environment(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "back").symlink_to(tool)
    (root / "bin" / "a").symlink_to(root)
    _measure(root, python, tool)
    (root / "bin" / "escape").symlink_to("a/../outside/back")
    assert (root / "bin" / "escape").resolve() == tool.resolve()
    with pytest.raises(ToolEnvironmentError, match="leads outside"):
        _measure(root, python, tool)


def test_relative_and_absolute_links_that_stay_inside_are_kept(tmp_path: Path) -> None:
    # The shapes an installer makes: a launcher's absolute link to its interpreter, a package
    # store's "../package/bin/tool".
    root, python, tool = _environment(tmp_path)
    (root / "lib" / "node_modules" / ".bin").mkdir(parents=True)
    (root / "lib" / "node_modules" / ".bin" / "gcc").symlink_to("../../../bin/avr-gcc")
    (root / "bin" / "python").symlink_to(python.resolve())
    _measure(root, python, tool)


def _raised(call: Callable[[], object]) -> BaseException | None:
    """What ``call`` raised, if anything: a refusal must be the domain error, never another."""
    try:
        call()
    except Exception as exc:  # noqa: BLE001 - the test asserts what it was
        return exc
    return None


def test_a_program_named_inside_that_leads_outside_is_refused_as_such(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    stray = tmp_path / "stray-gcc"
    stray.write_text("#!/bin/sh\n")
    stray.chmod(0o755)
    (root / "bin" / "gcc").symlink_to(stray)
    with pytest.raises(ToolEnvironmentError, match="lies outside its roots"):
        _measure(root, python, root / "bin" / "gcc")


def test_a_link_to_the_directory_above_the_roots_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    (root / "bin" / "up").symlink_to("../..")
    with pytest.raises(ToolEnvironmentError, match="leads outside"):
        _measure(root, python, tool)


def test_a_link_that_walks_out_through_a_plain_directory_and_back_is_refused(
    tmp_path: Path,
) -> None:
    # Every link on the way lies inside and the end lies inside, but the walk passes through a
    # plain directory outside, which could be replaced by a link at any time.
    root, python, tool = _environment(tmp_path)
    (tmp_path / "outside").mkdir()
    (root / "bin" / "a").symlink_to(root)
    (root / "bin" / "around").symlink_to("a/../outside/../env/bin/avr-gcc")
    assert (root / "bin" / "around").resolve() == tool.resolve()
    with pytest.raises(ToolEnvironmentError, match="leads outside"):
        _measure(root, python, tool)


def test_a_loop_of_links_ends_in_a_refusal_not_a_hang(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    # Run apart, so a walk that never ends fails this test instead of hanging the suite.
    (root / "bin" / "ping").symlink_to("pong")
    (root / "bin" / "pong").symlink_to("ping")
    (root / "bin" / "self").symlink_to("self")
    outcome: list[BaseException | None] = []
    worker = threading.Thread(target=lambda: outcome.append(_raised(lambda: manifest([root]))))
    worker.daemon = True
    worker.start()
    worker.join(timeout=30)
    assert outcome, "following a loop of links did not end"
    assert isinstance(outcome[0], ToolEnvironmentError), outcome


# ---- the interpreter, by its own name only ----------------------------------------------


@pytest.mark.parametrize("name", ["python", "python3", "Python"])
def test_a_native_tool_with_the_interpreter_s_name_is_refused(tmp_path: Path, name: str) -> None:
    root, python, tool = _environment(tmp_path)
    with pytest.raises(ToolEnvironmentError, match="interpreter's name"):
        measure(
            str(python), [str(root)], native={name: str(tool)}, forbidden={}, runner=_runner(root)
        )


def test_a_native_tool_named_python_does_not_switch_off_the_interpreter_s_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The interpreter named outside the roots is refused (above); a tool by the name the
    # interpreter was judged under must not take its place in the judgement.
    root, python, tool = _environment(tmp_path)
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    (shelf / "python3").symlink_to(python)

    def measured() -> object:
        return measure(
            str(shelf / "python3"),
            [str(root)],
            native={"python": str(tool)},
            forbidden={},
            runner=_runner(root),
        )

    # With the name check off, the interpreter is still judged under its own key: a tool
    # named python cannot stand in its place, so the interpreter outside the roots is refused.
    monkeypatch.setattr(record, "INTERPRETER_NAMES", frozenset())
    raised = _raised(measured)
    assert isinstance(raised, ToolEnvironmentError), raised
    assert "named outside its roots" in str(raised), raised


# ---- the code the interpreter loads lies in the roots -----------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"base_prefix": "/usr"},
        {"exec_prefix": "/usr"},
        {"base_exec_prefix": "/usr"},
        {"path": ["ROOT/lib", "/usr/lib/python3.12"]},
        {"path": ["/usr/lib/python312.zip", "ROOT/lib"]},
        {"path": ["", "ROOT/lib"]},
        {"path": ["lib"]},
    ],
    ids=repr,
)
def test_code_the_interpreter_loads_from_outside_the_roots_is_refused(
    tmp_path: Path, change: dict[str, object]
) -> None:
    root, python, tool = _environment(tmp_path)
    placed = {
        key: (
            [entry.replace("ROOT", str(root)) for entry in value]
            if isinstance(value, list)
            else value
        )
        for key, value in change.items()
    }
    with pytest.raises(ToolEnvironmentError, match="outside"):
        _measure(root, python, tool, runner=_runner(root, changes=placed))


@pytest.mark.parametrize("missing", ["base_prefix", "exec_prefix", "base_exec_prefix", "path"])
def test_an_answer_that_does_not_say_where_its_code_comes_from_is_refused(
    tmp_path: Path, missing: str
) -> None:
    root, python, tool = _environment(tmp_path)
    good = _runner(root)

    def run(argv: Sequence[str]) -> str | None:
        answer = good(argv)
        if argv[1:2] == ["--version"] or answer is None:
            return answer
        found = json.loads(answer)
        del found[missing]
        return json.dumps(found)

    with pytest.raises(ToolEnvironmentError, match="has no"):
        _measure(root, python, tool, runner=run)


# ---- roots, as they are walked ----------------------------------------------------------


@pytest.mark.parametrize(
    "spelt", ["{root}/", "{root}/.", "/{root}", "{parent}/./env", "{parent}/x/../env"]
)
def test_a_root_not_spelt_plainly_is_refused_when_measured(tmp_path: Path, spelt: str) -> None:
    # Recorded as named; a record a session writes names its roots plainly, so a run measured
    # on another spelling could seal nothing. Refused here, not at the first record.
    root, python, tool = _environment(tmp_path)
    named = spelt.format(root=root, parent=root.parent)
    with pytest.raises(ToolEnvironmentError, match="plain"):
        measure(str(python), [named], native={}, forbidden={}, runner=_runner(root))


def test_a_root_named_twice_is_refused(tmp_path: Path) -> None:
    root, python, tool = _environment(tmp_path)
    with pytest.raises(ToolEnvironmentError, match="twice"):
        measure(str(python), [str(root), str(root)], native={}, forbidden={}, runner=_runner(root))


# ---- a walk that cannot finish is refused, never a bare system error ---------------------


def test_a_directory_the_walk_cannot_read_is_refused(tmp_path: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("the superuser reads every directory")
    root, _, _ = _environment(tmp_path)
    hidden = root / "lib" / "hidden"
    hidden.mkdir()
    (hidden / "planted.py").write_text("import os\n")
    hidden.chmod(0)
    try:
        for walk in (manifest, scan):
            with pytest.raises(ToolEnvironmentError, match="walked"):
                walk([root])
    finally:
        hidden.chmod(0o755)


def test_an_entry_that_vanishes_while_walked_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _, _ = _environment(tmp_path)
    first, second = root / "lib" / "a.py", root / "lib" / "b.py"
    first.write_text("a = 1\n")
    second.write_text("b = 1\n")
    real = walking._check

    def vanishing(path: str, found: os.stat_result, roots: Sequence[str]) -> None:
        real(path, found, roots)
        if path == str(first) and second.exists():
            second.unlink()

    monkeypatch.setattr(walking, "_check", vanishing)
    for walk in (manifest, scan):
        second.write_text("b = 1\n")

        def walked(walk: Callable[[Sequence[Path]], object] = walk) -> object:
            return walk([root])

        raised = _raised(walked)
        assert isinstance(raised, ToolEnvironmentError), raised


def test_a_file_swapped_for_a_pipe_while_walked_is_refused_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _, _ = _environment(tmp_path)
    target = root / "lib" / "control" / "margins.py"
    real = walking._check

    def swapping(path: str, found: os.stat_result, roots: Sequence[str]) -> None:
        real(path, found, roots)
        if path == str(target):
            target.unlink()
            os.mkfifo(target)

    monkeypatch.setattr(walking, "_check", swapping)
    outcome: list[BaseException | None] = []

    def walk() -> None:
        outcome.append(_raised(lambda: manifest([root])))

    thread = threading.Thread(target=walk, daemon=True)
    thread.start()
    thread.join(10)
    if thread.is_alive():
        # Let the waiting open through, so the thread ends.
        os.close(os.open(target, os.O_WRONLY | os.O_NONBLOCK))
        thread.join(10)
        pytest.fail("the walk waited on a pipe put in a file's place")
    assert isinstance(outcome[0], ToolEnvironmentError), outcome


def test_every_recorded_field_is_what_was_measured_where_it_really_is(tmp_path: Path) -> None:
    # The interpreter, a native tool and the prefix are each named through a link: the record
    # keeps the names as named and everything else where it really is, and counts what it walked.
    root, python, tool = _environment(tmp_path)
    real_python = root / "bin" / "python3.12"
    python.rename(real_python)
    python.symlink_to("python3.12")
    linked_tool = root / "bin" / "gcc"
    linked_tool.symlink_to("avr-gcc")
    (root / "current").symlink_to("lib")
    env = measure(
        str(python),
        [str(root)],
        native={"gcc": str(linked_tool)},
        forbidden={},
        runner=_runner(root, prefix=str(root / "current")),
    )
    assert env.interpreter == str(python)
    assert env.resolved == os.path.realpath(real_python) != env.interpreter
    assert env.prefix == os.path.realpath(root / "lib") != str(root / "current")
    assert [(t.name, t.path) for t in env.native_tools] == [("gcc", str(linked_tool))]
    assert env.native_tools[0].resolved == os.path.realpath(tool) != str(linked_tool)
    assert env.roots == (str(root),)
    entries, size = 1, 0
    for directory, dirs, files in os.walk(root):
        for name in dirs + files:
            entries += 1
            path = os.path.join(directory, name)
            if os.path.isfile(path) and not os.path.islink(path):
                size += os.lstat(path).st_size
    walked = manifest([root])
    assert env.total_bytes == walked.total_bytes == size > 0
    assert env.entries == walked.entries == entries
    assert env.manifest_digest == walked.digest
