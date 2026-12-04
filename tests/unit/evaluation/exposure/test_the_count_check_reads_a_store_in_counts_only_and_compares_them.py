"""The count check reads a tier-set store in counts only, writes nothing, and compares the counts.

One reading of one store, with the register's own code, for each role: its versions; the run
roots registered, not there and not read whole; the directories settled by hand; the run
directories; the run-less decomposition directories, and of them those that would mark a
version or refuse every reader; the versions with an exposure line in the register; and the
versions exposed on a fresh scan. It prints fixed words and numbers only, on its refusals too,
because its output is sent on from a terminal that holds the held-out tier, and a name, a path,
an id or a brief there would carry it out. It can be given the counts expected, and exits non-zero
on any difference and on any read that refused: a count that could not be read never passes.

Every store here is built by the rows in their own temporary directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from exposure_fixtures import (
    StandInStore,
    api,
    harness_run,
    incident_in,
    stand_in_store,
    with_run_root,
)

from physgate.evaluation.tiers import count_check, exposure
from physgate.evaluation.tiers.heldout import tier_digest

ROLES = ("control", "firmware", "whole_run")
SID = "zq1session"
CLEAN = json.dumps({"type": "user", "message": {"content": "nothing held out here"}}) + "\n"
REFUSED = "refused (error _SettleableError, reason register_unreadable)"
#: A harness session's markers: the register's writers refuse inside one, and a row's own
#: writes are a person's.
SESSION_MARKERS = (
    "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS",
    "CLAUDE_CODE_TMPDIR",
    "CLAUDE_CODE_SHELL_PREFIX",
)


@pytest.fixture(autouse=True)
def _outside_a_session(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SESSION_MARKERS:
        monkeypatch.delenv(name, raising=False)


def _zeros() -> dict[tuple[str, str], str]:
    return {(role, key): "0" for role in ROLES for key, _ in count_check.LINES}


def _read(out: str) -> dict[tuple[str, str], str]:
    """Each count the output says, by role and by its key."""
    found: dict[tuple[str, str], str] = {}
    role = ""
    for line in out.splitlines():
        if line.startswith("== "):
            role = line[3:]
        elif said := re.search(r"\[([a-z_]+)\]: (.*)$", line):
            found[(role, said[1])] = said[2]
    return found


def _check(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = count_check.main(argv)
    out, err = capsys.readouterr()
    assert err == "", err
    # The register's own switch is back as it was, for whatever reads next in this process.
    assert exposure.KEEP_SCANS is True
    return code, out


def _names_nothing(out: str, made: StandInStore) -> None:
    """No path, no run of hex, and nothing the rows named: each of their names begins ``zq``."""
    assert "/" not in out, out
    assert not re.search(r"[0-9a-f]{8}", out), out
    assert "zq" not in out, out
    for word in (made.version, *made.canaries):
        assert word not in out, (word, out)


def _snapshot(where: Path) -> dict[str, tuple[int, str]]:
    """Every entry beneath ``where``: its kind and size, and its bytes' digest."""
    found: dict[str, tuple[int, str]] = {}
    for dirpath, dirnames, filenames in os.walk(where):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            if path.is_symlink() or path.is_dir():
                found[str(path)] = (-1, "")
            else:
                data = path.read_bytes()
                found[str(path)] = (len(data), hashlib.sha256(data).hexdigest())
    return found


def _decomposition(
    runs: Path,
    name: str,
    made: StandInStore,
    *,
    record: bool = False,
    stream: str | None = CLEAN,
    held_out: list[str] | None = None,
    exposed_file: bool = False,
) -> Path:
    """A run-less decomposition directory, its review root inside it, as a kill leaves one."""
    directory = runs / name
    (directory / "decomposition").mkdir(parents=True)
    (directory / "params_source.json").write_text(json.dumps({"params": "/nowhere/p.json"}))
    (directory / "review_root.json").write_text(
        json.dumps({"review_root": str(directory / "review")})
    )
    session = directory / "review" / SID / "session"
    if record:
        if stream is not None:
            session.mkdir(parents=True)
            (session / "stdout.jsonl").write_text(stream)
        body = {
            "session_id": SID,
            "pid": 999_999,
            "started": "Mon Jan  1 00:00:00 2024",
            "spawns": 1,
            "session_dir": str(session),
            "held_out_canaries": list(made.canaries),
        }
        (directory / "decomposition" / "review_session.json").write_text(json.dumps(body))
    if held_out is not None:
        (directory / "decomposition" / "held_out_tiers.json").write_text(
            json.dumps({"held_out_sha256": held_out})
        )
    if exposed_file:
        (directory / "decomposition" / "review_exposed.json").write_text(
            json.dumps({"session_id": "zq3session"})
        )
    return directory


def _shown(made: StandInStore) -> str:
    """A stream line that shows one of the version's held-out canaries."""
    canary = made.canaries[-1]
    return json.dumps({"type": "user", "message": {"content": f"x <!-- {canary} -->"}}) + "\n"


def test_a_new_store_reads_one_control_version_and_every_other_count_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = stand_in_store(tmp_path / "zqs")
    code, out = _check(["--store", str(made.store)], capsys)
    assert code == 0, out
    assert _read(out) == {**_zeros(), ("control", "versions"): "1"}, out
    assert "expected counts: none given" in out, out
    assert "reads refused: 0" in out, out
    _names_nothing(out, made)

    code, out = _check(["--store", str(made.store), "--expect", "control.versions=1"], capsys)
    assert code == 0, out
    assert "expected counts: every count as expected" in out, out

    code, out = _check(["--store", str(made.store), "--expect", "control.versions=2"], capsys)
    assert code == 1, out
    assert "expected counts: 1 differ" in out, out
    assert "differs: control.versions: read 1, expected 2" in out, out
    _names_nothing(out, made)


def test_a_count_not_named_is_expected_zero_so_registered_run_roots_must_be_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = stand_in_store(tmp_path / "zqs")
    with_run_root(made, tmp_path / "zqruns-a")
    with_run_root(made, tmp_path / "zqruns-b")
    store = str(made.store)
    code, out = _check(["--store", store, "--expect", "control.versions=1"], capsys)
    assert code == 1, out
    assert "differs: control.run_roots_registered: read 2, expected 0" in out, out
    code, out = _check(
        [
            "--store",
            store,
            "--expect",
            "control.versions=1",
            "--expect",
            "control.run_roots_registered=2",
        ],
        capsys,
    )
    assert code == 0, out
    assert "expected counts: every count as expected" in out, out
    _names_nothing(out, made)


def test_every_planted_count_is_read_as_the_register_reads_it_and_nothing_is_named_or_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = stand_in_store(tmp_path / "zqs")
    runs = with_run_root(made, tmp_path / "zqruns")
    gone = with_run_root(made, tmp_path / "zqgone")
    gone.rmdir()
    (tmp_path / "zqelsewhere").mkdir()
    (runs / "zqlink").symlink_to(tmp_path / "zqelsewhere", target_is_directory=True)
    recorded = [tier_digest(Path(root)) for root in made.held_out[2:]]
    # A finished review whose stream reads clean: a read that keeps its scans would keep one.
    _decomposition(runs, "zqa", made, record=True, held_out=recorded)
    # Made before the held-out record, with evidence: it marks every version.
    _decomposition(runs, "zqc", made, exposed_file=True)
    # A finished review whose stream shows a canary.
    _decomposition(runs, "zqg", made, record=True, stream=_shown(made), held_out=recorded)
    run = harness_run(runs / "zqr", made.tasks["visible"][0], made)
    incident_in(run)
    api("physgate.evaluation.tiers.exposure.mark_exposed")(
        made.store, "control", made.version, by="a person", reason="looked at it"
    )
    # Read once as every reader reads it, so its lock files are there as on a store ever read.
    exposure.register_lines(made.store, "control")
    exposure.run_roots(made.store, "control")
    withheld = made.store / "control" / "withheld"
    register = (withheld / "register.jsonl").read_bytes()
    before = _snapshot(tmp_path)

    code, out = _check(["--store", str(made.store)], capsys)

    assert code == 0, out
    assert _snapshot(tmp_path) == before, "the count check wrote beneath the store or the roots"
    assert (withheld / "register.jsonl").read_bytes() == register
    assert not (withheld / exposure.KEPT_SCANS).exists()
    _names_nothing(out, made)
    planted = {
        "versions": "1",
        "run_roots_registered": "2",
        "run_roots_not_there": "1",
        "run_roots_not_read_whole": "1",
        "settled_by_hand": "0",
        "run_directories": "1",
        "run_less_decomposition_directories": "3",
        "would_mark_a_version": "2",
        "would_refuse_every_reader": "0",
        "versions_with_an_exposure_line": "1",
        "versions_exposed_on_a_fresh_scan": "1",
    }
    assert _read(out) == {**_zeros(), **{("control", k): v for k, v in planted.items()}}, out

    # The same counts as the register's own survey of the same roots reads them.
    surveyed = exposure.survey(made.store, "control", exposure.run_roots(made.store, "control"))
    assert len(surveyed.missing) == 1
    assert len(set(surveyed.unread)) == 1
    assert len(exposure.exposed_versions(made.store, "control")) == 1
    # And the row was not vacuous: a read that keeps its scans did keep one here.
    assert (withheld / exposure.KEPT_SCANS).is_dir()


def test_a_read_that_refuses_is_said_in_fixed_words_and_exits_non_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = stand_in_store(tmp_path / "zqs")
    runs = with_run_root(made, tmp_path / "zqruns")
    # Its review stream is gone and it recorded no held-out tiers: every reader is refused.
    _decomposition(runs, "zq7dir", made, record=True, stream=None)
    code, out = _check(["--store", str(made.store)], capsys)
    assert code == 1, out
    said = _read(out)
    assert said[("control", "would_refuse_every_reader")] == "1", out
    assert said[("control", "versions_exposed_on_a_fresh_scan")] == REFUSED, out
    assert "reads refused: 1" in out, out
    _names_nothing(out, made)


def test_a_directory_a_person_settled_is_counted_and_no_longer_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = stand_in_store(tmp_path / "zqs")
    runs = with_run_root(made, tmp_path / "zqruns")
    directory = _decomposition(runs, "zq9dir", made, record=True, stream=None)
    api("physgate.evaluation.tiers.exposure.settle_directory")(
        made.store, "control", directory, by="a person", reason="looked at it"
    )
    expected = {
        "versions": "1",
        "run_roots_registered": "1",
        "settled_by_hand": "1",
        "run_less_decomposition_directories": "1",
    }
    flags = [a for k, v in expected.items() for a in ("--expect", f"control.{k}={v}")]
    code, out = _check(["--store", str(made.store), *flags], capsys)
    assert code == 0, out
    assert "expected counts: every count as expected" in out, out
    _names_nothing(out, made)


def test_a_store_that_is_not_a_directory_is_refused_without_naming_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nowhere = tmp_path / "zqnowhere"
    code, out = _check(["--store", str(nowhere), "--expect", "control.versions=1"], capsys)
    assert code == 1, out
    assert out == "the store is not a directory: nothing was read\n", out
    assert not nowhere.exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["--store", "/zqsecret/store", "--expect", "control.zqcount=1"],
        ["--store", "/zqsecret/store", "--expect", "zqrole.versions=1"],
        ["--store", "/zqsecret/store", "--expect", "control.versions=zq"],
        [
            "--store",
            "/zqsecret/store",
            "--expect",
            "control.versions=1",
            "--expect",
            "control.versions=2",
        ],
        ["--store", "/zqsecret/store", "--zqflag"],
        ["/zqsecret/store"],
    ],
    ids=["unknown count", "unknown role", "not a number", "said twice", "unknown flag", "no store"],
)
def test_a_command_line_that_is_refused_repeats_nothing_of_it(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check(argv, capsys)
    assert code == 2, out
    assert "zq" not in out and "/" not in out, out
    assert out.startswith("the command line is refused:"), out


def test_the_check_runs_as_a_module_in_an_isolated_interpreter(tmp_path: Path) -> None:
    made = stand_in_store(tmp_path / "zqs")
    done = subprocess.run(  # noqa: S603 - this interpreter, this module
        [
            sys.executable,
            "-I",
            "-B",
            "-m",
            "physgate.evaluation.tiers.count_check",
            "--store",
            str(made.store),
            "--expect",
            "control.versions=1",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stderr == ""
    assert "expected counts: every count as expected" in done.stdout, done.stdout
    _names_nothing(done.stdout, made)
