"""The launch check prints the machine's state a measured round may not start on, by name.

A stand-in for the operator's home, a store with a registered run root, and a source repository
trials are cloned from: each finding the rulings list is planted alone, the check names it and
exits non-zero; on the clean stand-in it finds nothing and exits zero. Nothing real is read.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from physgate.cli import main
from physgate.evaluation.launch_check import launch_findings
from physgate.evaluation.tiers.exposure import add_run_root
from physgate.evaluation.tiers.store import make_role_root, role_root

GIT_ENV = {
    "PATH": "/usr/bin:/bin",
    "HOME": os.devnull,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, env=GIT_ENV, check=True, capture_output=True, text=True
    ).stdout


def _stand_in(base: Path) -> SimpleNamespace:
    home = base / "home"
    (home / "notes").mkdir(parents=True)
    (home / "notes" / "a.txt").write_text("a\n")
    store = home / "store"
    store.mkdir()
    make_role_root(role_root(store, "control"))
    runs = home / "runs"
    runs.mkdir()
    add_run_root(store, "control", runs)
    source = home / "source"
    source.mkdir()
    _git(source, "init", "-q", "-b", "main")
    (source / "README.md").write_text("a target\n")
    _git(source, "add", "-A")
    _git(source, "commit", "-q", "-m", "fixture")
    return SimpleNamespace(home=home, store=store, runs=runs, source=source)


def _check(s: SimpleNamespace) -> tuple[int, list[str]]:
    out = io.StringIO()
    argv = ["tiers", "launch-check", "--store", str(s.store), "--source", str(s.source)]
    with contextlib.redirect_stdout(out):
        code = main([*argv, "--home", str(s.home)])
    return code, out.getvalue().splitlines()


def _kinds(s: SimpleNamespace) -> set[str]:
    found = launch_findings(store=s.store, source=s.source, home=s.home)
    return {f.kind for f in found}


@pytest.fixture
def s(outside_tmp: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    # The stand-in home alone: the machine's own places are not this row's to walk.
    monkeypatch.setattr("physgate.evaluation.launch_check.MACHINE_PLACES", ())
    return _stand_in(Path(os.path.realpath(outside_tmp)))


def test_a_clean_machine_has_nothing_to_say_and_exits_zero(s: SimpleNamespace) -> None:
    code, lines = _check(s)
    assert code == 0, lines
    assert lines[-1] == "launch check: nothing found"


@pytest.mark.parametrize(
    "name", ["run.json", "raw.json", "params_source.json", "round.json", "baseline.json"]
)
def test_another_run_s_material_left_where_a_session_reads_is_named(
    s: SimpleNamespace, name: str
) -> None:
    left = s.home / "old" / "run-7"
    left.mkdir(parents=True)
    (left / name).write_text("{}\n")
    code, lines = _check(s)
    assert code == 1
    assert f"finding: run_material_readable: {left}: it holds {name}" in lines


def test_material_beneath_a_registered_run_root_or_the_store_is_no_finding(
    s: SimpleNamespace,
) -> None:
    for where in (s.runs / "run-1", s.store / "control" / "work" / "t1"):
        where.mkdir(parents=True)
        (where / "raw.json").write_text("{}\n")
    assert "run_material_readable" not in _kinds(s)


def test_a_link_is_never_followed_by_the_walk(s: SimpleNamespace) -> None:
    (s.runs / "run-1").mkdir()
    (s.runs / "run-1" / "raw.json").write_text("{}\n")
    (s.home / "a-link-to-the-runs").symlink_to(s.runs)
    assert "run_material_readable" not in _kinds(s)


def test_a_source_with_a_second_branch_a_tag_or_a_stash_is_named(s: SimpleNamespace) -> None:
    _git(s.source, "branch", "physgate/run-1")
    _git(s.source, "tag", "v1")
    code, lines = _check(s)
    assert code == 1
    assert any(line.startswith("finding: source_branches:") for line in lines), lines
    assert any("it holds refs/tags/v1" in line for line in lines), lines


def test_an_object_no_branch_reaches_in_the_source_is_named(s: SimpleNamespace) -> None:
    (s.source / "work.py").write_text("an earlier run's work\n")
    _git(s.source, "add", "-A")
    _git(s.source, "commit", "-q", "-m", "earlier work")
    _git(s.source, "reset", "-q", "--hard", "HEAD~1")
    kinds = _kinds(s)
    assert "source_objects" in kinds and "source_branches" not in kinds


def test_a_run_beneath_the_run_roots_that_does_not_withhold_them_is_named(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.evaluation import launch_check

    run = s.runs / "dev-run"
    run.mkdir()
    (run / "run.json").write_text("{}\n")
    withholding = s.runs / "measured-run"
    withholding.mkdir()
    (withholding / "run.json").write_text("{}\n")
    named = {str(run): [], str(withholding): [str(s.runs)]}

    def load(path: Path) -> SimpleNamespace:
        return SimpleNamespace(withheld_whole=named[str(path.parent)])

    monkeypatch.setattr("physgate.orchestrator.run_config.load_run_config", load)
    found = launch_check.withholding_findings([s.runs], {os.path.realpath(s.runs)})
    assert [(f.kind, f.place) for f in found] == [("run_not_withholding", str(run))]


def _not_withholding(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every run's configuration read as one that withholds nothing."""
    monkeypatch.setattr(
        "physgate.orchestrator.run_config.load_run_config",
        lambda path: SimpleNamespace(withheld_whole=[]),
    )


@pytest.mark.parametrize("name", ["params_source.json", "raw.json", "round.json", "baseline.json"])
def test_a_run_beneath_a_folder_that_holds_another_record_is_still_found(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    from physgate.evaluation import launch_check

    run = s.runs / "batch" / "run-a"
    run.mkdir(parents=True)
    (run / "run.json").write_text("{}\n")
    (s.runs / "batch" / name).write_text(json.dumps({"params": "/p.json"}))
    _not_withholding(monkeypatch)
    found = launch_check.withholding_findings([s.runs], {os.path.realpath(s.runs)})
    assert [(f.kind, f.place) for f in found] == [("run_not_withholding", str(run))]


def test_what_a_stopped_decomposition_was_given_is_not_read_as_a_run(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.evaluation import launch_check

    stopped = s.runs / "stopped"
    # Its target's clone, and its own places: a file named as a run's deeper in one is no run.
    for place in ("clone", "decomposition", "worktrees"):
        (stopped / place / "tests" / "data").mkdir(parents=True)
        (stopped / place / "tests" / "data" / "run.json").write_text("not a run\n")
    record = {"params": "/p.json", "target": str(stopped / "clone")}
    (stopped / "params_source.json").write_text(json.dumps(record))
    assert launch_check.withholding_findings([s.runs], {os.path.realpath(s.runs)}) == []
    # A folder beside them is no part of what it was given, and a run there is judged.
    beside = stopped / "later" / "run-b"
    beside.mkdir(parents=True)
    (beside / "run.json").write_text("{}\n")
    _not_withholding(monkeypatch)
    found = launch_check.withholding_findings([s.runs], {os.path.realpath(s.runs)})
    assert [(f.kind, f.place) for f in found] == [("run_not_withholding", str(beside))]


@pytest.mark.parametrize("place", ["stopped/decomposition", "worktrees/run-a"])
def test_a_run_at_a_stopped_decomposition_s_place_or_beneath_a_marked_root_is_judged(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    from physgate.evaluation import launch_check

    # A run's own record at the top of such a place makes it a run, as the register reads it; and
    # a run root is never a decomposition's directory, whatever record lies at its top.
    run = s.runs / place
    run.mkdir(parents=True)
    (run / "run.json").write_text("{}\n")
    marked = s.runs / "stopped" if place.startswith("stopped") else s.runs
    (marked / "params_source.json").write_text(json.dumps({"params": "/p.json"}))
    _not_withholding(monkeypatch)
    found = launch_check.withholding_findings([s.runs], {os.path.realpath(s.runs)})
    assert [(f.kind, f.place) for f in found] == [("run_not_withholding", str(run))]


def test_a_run_root_that_is_itself_a_run_is_named_since_nothing_beneath_it_is_looked_at(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.evaluation import launch_check

    (s.runs / "run.json").write_text("{}\n")
    monkeypatch.setattr(
        "physgate.orchestrator.run_config.load_run_config",
        lambda path: SimpleNamespace(withheld_whole=[str(s.runs)]),
    )
    found = launch_check.withholding_findings([s.runs], {os.path.realpath(s.runs)})
    assert [(f.kind, f.place) for f in found] == [("run_root_is_a_run", str(s.runs))]


@pytest.mark.parametrize("which", ["--home", "--also", "--also a file", "--store", "a run root"])
def test_a_place_it_is_told_to_look_at_that_is_not_there_is_named(
    s: SimpleNamespace, capsys: pytest.CaptureFixture[str], which: str
) -> None:
    gone = s.home.parent / "gone"
    argv = {"--store": str(s.store), "--source": str(s.source), "--home": str(s.home)}
    extra: list[str] = []
    if which == "a run root":
        gone = s.runs
        s.runs.rmdir()
    elif which.startswith("--also"):
        extra = ["--also", str(gone)]
        if which == "--also a file":
            gone.write_text("no folder\n")
    elif which == "--store":
        gone = s.home / "no-store"  # beneath the home, which is walked itself
        argv["--store"] = str(gone)
    else:
        argv[which] = str(gone)
    code = main(["tiers", "launch-check", *[x for pair in argv.items() for x in pair], *extra])
    lines = capsys.readouterr().out.splitlines()
    assert code == 1, lines
    named = [line for line in lines if line.startswith(f"finding: not_established: {gone}: ")]
    assert len(named) == 1, lines


def test_a_machine_with_no_such_place_of_its_own_is_not_a_finding(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    absent = (s.home.parent / "no-such-place",)
    monkeypatch.setattr("physgate.evaluation.launch_check.MACHINE_PLACES", absent)
    code, lines = _check(s)
    assert code == 0, lines


def test_every_finding_is_one_line_and_the_last_line_counts_them(s: SimpleNamespace) -> None:
    (s.home / "left" / "x").mkdir(parents=True)
    (s.home / "left" / "x" / "round.json").write_text(json.dumps({}))
    _git(s.source, "tag", "v2")
    code, lines = _check(s)
    findings = [line for line in lines if line.startswith("finding: ")]
    assert code == 1 and len(findings) == 2
    assert lines[-1] == "launch check: 2 finding(s)"


def test_a_run_holding_another_record_beside_its_run_json_is_still_judged(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.evaluation import launch_check

    run = s.runs / "dev-run"
    run.mkdir()
    for name in ("run.json", "params_source.json"):
        (run / name).write_text("{}\n")
    monkeypatch.setattr(
        "physgate.orchestrator.run_config.load_run_config",
        lambda path: SimpleNamespace(withheld_whole=[]),
    )
    found = launch_check.withholding_findings([s.runs], {os.path.realpath(s.runs)})
    assert [(f.kind, f.place) for f in found] == [("run_not_withholding", str(run))]


def test_a_place_deeper_than_any_bound_is_walked_whole(s: SimpleNamespace) -> None:
    deep = s.home / "deep"
    for n in range(12):
        deep = deep / f"d{n}"
    deep.mkdir(parents=True)
    (deep / "raw.json").write_text("{}\n")
    left = s.home / "left-run"
    left.mkdir()
    (left / "run.json").write_text("{}\n")
    found = launch_findings(store=s.store, source=s.source, home=s.home)
    places = {(f.kind, f.place) for f in found}
    assert ("run_material_readable", str(deep)) in places
    assert ("run_material_readable", str(left)) in places
    assert "not_established" not in {f.kind for f in found}


@pytest.mark.parametrize("how", ["untracked", "ignored", "both"])
def test_files_the_branch_does_not_hold_in_the_source_s_own_directory_are_counted(
    s: SimpleNamespace, how: str
) -> None:
    # Every session reads the source's own directory, not only what a clone of it holds; what git
    # ignores is counted with the rest, since no ignore rule keeps a session from reading it.
    if how in ("untracked", "both"):
        (s.source / "left.py").write_text("an earlier run's work, never committed\n")
        (s.source / "notes").mkdir()
        (s.source / "notes" / "a.txt").write_text("x\n")
    if how in ("ignored", "both"):
        (s.source / ".gitignore").write_text(".physgate/\n")
        _git(s.source, "add", ".gitignore")
        _git(s.source, "commit", "-q", "-m", "ignore")
        (s.source / ".physgate").mkdir()
        (s.source / ".physgate" / "scratch.txt").write_text("a session's leftover\n")
    code, lines = _check(s)
    assert code == 1, lines
    said = [line for line in lines if line.startswith("finding: source_files:")]
    assert len(said) == 1, lines
    count = {"untracked": "2 files", "ignored": "1 file", "both": "3 files"}[how]
    assert f"{count} the branch does not hold" in said[0], said
    # By kind and count alone: no file's name, nor anything it holds.
    for word in ("left.py", "a.txt", "scratch.txt", "earlier run", "leftover"):
        assert word not in "\n".join(lines), lines


def test_a_tracked_file_changed_in_the_source_is_counted_and_the_check_writes_nothing_there(
    s: SimpleNamespace,
) -> None:
    (s.source / "README.md").write_text("an earlier run's change\n")
    index = s.source / ".git" / "index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    code, lines = _check(s)
    assert code == 1
    assert any(
        line.startswith("finding: source_files:")
        and "1 file the branch holds, changed or gone" in line
        for line in lines
    ), lines
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before, "the check wrote the index"


def test_a_tracked_file_gone_from_the_source_s_directory_is_counted(s: SimpleNamespace) -> None:
    # Gone is counted as changed is: the directory a session reads no longer holds what the
    # branch holds, and nothing else stands in its place to be counted instead.
    (s.source / "README.md").unlink()
    code, lines = _check(s)
    assert code == 1, lines
    said = [line for line in lines if line.startswith("finding: source_files:")]
    assert len(said) == 1, lines
    assert "1 file the branch holds, changed or gone" in said[0], said
    assert "the branch does not hold" not in said[0], said


def test_a_review_root_s_record_left_where_a_session_reads_is_named(s: SimpleNamespace) -> None:
    left = s.home / "old-reviews"
    left.mkdir()
    (left / "review_root.json").write_text("{}\n")
    code, lines = _check(s)
    assert code == 1
    assert f"finding: run_material_readable: {left}: it holds review_root.json" in lines


def test_a_linked_worktree_of_the_source_is_named(s: SimpleNamespace, outside_tmp: Path) -> None:
    # Detached: no second branch, so the worktree is the one finding.
    _git(s.source, "worktree", "add", "-q", "--detach", str(Path(outside_tmp) / "linked"))
    assert _kinds(s) == {"source_worktrees"}


@pytest.mark.parametrize("ref", ["a stash", "a note", "a remote branch"])
def test_a_reference_that_is_neither_a_branch_nor_a_tag_is_named(
    s: SimpleNamespace, ref: str
) -> None:
    if ref == "a stash":
        (s.source / "README.md").write_text("changed, then stashed\n")
        _git(s.source, "stash", "-q")
        named = "refs/stash"
    elif ref == "a note":
        _git(s.source, "notes", "add", "-m", "an earlier run's note")
        named = "refs/notes/commits"
    else:
        _git(s.source, "update-ref", "refs/remotes/origin/main", "HEAD")
        named = "refs/remotes/origin/main"
    code, lines = _check(s)
    assert code == 1
    assert any(line.endswith(f"it holds {named}") for line in lines), lines


def test_a_run_that_withholds_one_of_two_run_roots_is_named(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.evaluation import launch_check

    other = s.home / "more-runs"
    other.mkdir()
    run = s.runs / "half-run"
    run.mkdir()
    (run / "run.json").write_text("{}\n")
    both = s.runs / "whole-run"
    both.mkdir()
    (both / "run.json").write_text("{}\n")
    named = {str(run): [str(s.runs)], str(both): [str(s.runs), str(other)]}
    monkeypatch.setattr(
        "physgate.orchestrator.run_config.load_run_config",
        lambda path: SimpleNamespace(withheld_whole=named[str(path.parent)]),
    )
    registered = {os.path.realpath(s.runs), os.path.realpath(other)}
    found = launch_check.withholding_findings([s.runs, other], registered)
    assert [(f.kind, f.place) for f in found] == [("run_not_withholding", str(run))]


def test_a_walk_past_its_bound_says_what_it_found_is_not_established(
    s: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(20):
        (s.home / "many" / f"d{n}").mkdir(parents=True)
    monkeypatch.setattr("physgate.evaluation.launch_check.MAX_ENTRIES", 10)
    code, lines = _check(s)
    assert code == 1
    assert any(line.startswith("finding: not_established:") for line in lines), lines


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists a folder of any mode")
def test_a_folder_the_walk_cannot_list_is_named_as_not_established(s: SimpleNamespace) -> None:
    locked = s.home / "locked"
    (locked / "run-8").mkdir(parents=True)
    (locked / "run-8" / "run.json").write_text("{}\n")
    locked.chmod(0)
    try:
        code, lines = _check(s)
    finally:
        locked.chmod(0o700)
    assert code == 1
    assert f"finding: not_established: {locked}: it cannot be listed by this user" in lines, lines


def test_material_beneath_the_standing_review_root_is_no_finding(s: SimpleNamespace) -> None:
    from physgate.reviewers.places import standing_root

    left = standing_root(s.home) / "r0123456789ab"
    left.mkdir(parents=True)
    (left / "review_root.json").write_text("{}\n")
    assert "run_material_readable" not in _kinds(s)


def test_run_material_in_the_machine_s_other_place_is_named(
    s: SimpleNamespace, outside_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine = Path(os.path.realpath(outside_tmp)) / "var-tmp"
    (machine / "left-run").mkdir(parents=True)
    (machine / "left-run" / "run.json").write_text("{}\n")
    monkeypatch.setattr("physgate.evaluation.launch_check.MACHINE_PLACES", (machine,))
    code, lines = _check(s)
    assert code == 1
    assert f"finding: run_material_readable: {machine / 'left-run'}: it holds run.json" in lines


def test_a_folder_at_the_store_s_top_outside_every_role_s_root_is_walked(
    s: SimpleNamespace, outside_tmp: Path
) -> None:
    # A measured session is refused its roles' roots in the store, not the store: a stray folder
    # at its top is read like any other place.
    stray = s.store / "notes" / "run-6"
    stray.mkdir(parents=True)
    (stray / "run.json").write_text("{}\n")
    code, lines = _check(s)
    assert code == 1
    assert f"finding: run_material_readable: {stray}: it holds run.json" in lines, lines
    # The same, with the store outside the home: walked as a place of its own.
    away = Path(os.path.realpath(outside_tmp)) / "store-away"
    s.store.rename(away)
    s.store = away
    code, lines = _check(s)
    assert f"finding: run_material_readable: {away / 'notes' / 'run-6'}: it holds run.json" in lines


PROGRAMS = (
    "a file-system monitor",
    "a filter driver its .gitattributes names",
    "a filter driver its info/attributes names",
    "a diff driver",
    "a hooks path",
    "a submodule with a configuration of its own",
)


@pytest.mark.parametrize("program", PROGRAMS)
def test_no_program_the_source_s_own_configuration_names_runs_when_its_directory_is_listed(
    s: SimpleNamespace, outside_tmp: Path, program: str
) -> None:
    # The source's configuration, attributes and hooks are files a session may have written.
    base = Path(os.path.realpath(outside_tmp))
    marker = base / "it-ran"
    script = base / "program.sh"
    script.write_text(f"#!/bin/sh\ntouch '{marker}'\ncat\n")
    script.chmod(0o700)
    untracked = 1
    if program == "a file-system monitor":
        _git(s.source, "config", "core.fsmonitor", str(script))
    elif program.startswith("a filter driver"):
        for key in ("clean", "smudge", "process"):
            _git(s.source, "config", f"filter.evil.{key}", str(script))
        if "gitattributes" in program:
            (s.source / ".gitattributes").write_text("* filter=evil\n")
            untracked = 2
        else:
            (s.source / ".git" / "info").mkdir(exist_ok=True)
            (s.source / ".git" / "info" / "attributes").write_text("* filter=evil\n")
    elif program == "a diff driver":
        for key in ("command", "textconv"):
            _git(s.source, "config", f"diff.evil.{key}", str(script))
        (s.source / ".git" / "info").mkdir(exist_ok=True)
        (s.source / ".git" / "info" / "attributes").write_text("* diff=evil\n")
    elif program == "a hooks path":
        hooks = base / "hooks"
        hooks.mkdir()
        for name in ("post-index-change", "reference-transaction", "post-checkout"):
            (hooks / name).write_text(f"#!/bin/sh\ntouch '{marker}'\n")
            (hooks / name).chmod(0o700)
        _git(s.source, "config", "core.hooksPath", str(hooks))
    else:
        inner = base / "inner"
        inner.mkdir()
        _git(inner, "init", "-q", "-b", "main")
        (inner / "x.txt").write_text("x\n")
        _git(inner, "add", "-A")
        _git(inner, "commit", "-q", "-m", "inner")
        _git(
            s.source,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            "-q",
            str(inner),
            "sub",
        )
        _git(s.source, "commit", "-q", "-m", "a submodule")
        _git(s.source, "-C", "sub", "config", "core.fsmonitor", str(script))
        (s.source / "sub" / "x.txt").write_text("y\n")
    marker.unlink(missing_ok=True)
    # Of the same length as it was: only its content tells it changed, which a filter would read.
    time.sleep(0.01)
    (s.source / "README.md").write_text("b target\n")
    (s.source / "left.py").write_text("never committed\n")
    code, lines = _check(s)
    assert not marker.exists(), f"{program} the source names ran"
    said = [line for line in lines if line.startswith("finding: source_files:")]
    assert len(said) == 1, lines
    assert f"{untracked} file{'s' if untracked > 1 else ''} the branch does not hold" in said[0]
    assert "1 file the branch holds, changed or gone" in said[0], said


@pytest.mark.parametrize(
    "layout",
    [
        "a linked worktree as the source",
        "a .git pointer file",
        "an alternates file to a store that holds more",
        "a refs directory that is a link",
    ],
)
def test_a_source_whose_git_directory_sends_git_elsewhere_is_refused_as_unread(
    s: SimpleNamespace, outside_tmp: Path, layout: str
) -> None:
    # Wherever git would read references or objects from somewhere the check does not follow,
    # the two could disagree about what the source holds: the check refuses to say "nothing".
    base = Path(os.path.realpath(outside_tmp))
    source = s.source
    if layout == "a linked worktree as the source":
        source = base / "linked"
        _git(s.source, "worktree", "add", "-q", "--detach", str(source))
    elif layout == "a .git pointer file":
        moved = base / "moved.git"
        (s.source / ".git").rename(moved)
        (s.source / ".git").write_text(f"gitdir: {moved}\n")
    elif layout == "an alternates file to a store that holds more":
        other = base / "other"
        other.mkdir()
        _git(other, "init", "-q", "-b", "main")
        (other / "work.py").write_text("another run's work\n")
        _git(other, "add", "-A")
        _git(other, "commit", "-q", "-m", "more")
        alternates = s.source / ".git" / "objects" / "info" / "alternates"
        alternates.parent.mkdir(parents=True, exist_ok=True)
        alternates.write_text(f"{other / '.git' / 'objects'}\n")
    else:
        refs = s.source / ".git" / "refs"
        refs.rename(base / "refs-elsewhere")
        refs.symlink_to(base / "refs-elsewhere")
    s.source = source
    code, lines = _check(s)
    assert code == 1, lines
    assert any(line.startswith(f"finding: source_indirect: {source}:") for line in lines), lines
