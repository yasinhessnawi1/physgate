"""Tests of fills.py: every fill made by script, in UTC, and never written over.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_fills5.py``.
Every fill here is written into the test's own temporary directory.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import clock  # noqa: E402
import fills  # noqa: E402
import gate_pass  # noqa: E402
import pins  # noqa: E402

UTC_TEXT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def scripts(tmp: Path) -> tuple[Path, Path]:
    """Two stand-in scripts, so that a correction has other digests."""
    gate, tally = tmp / "gate_pass.py", tmp / "tally5.py"
    gate.write_text("# gate\n")
    tally.write_text("# tally\n")
    return gate, tally


def test_scripts_filled_is_what_gate_pass_admits_and_is_never_written_over(
    tmp_path: Path,
) -> None:
    """R1: "Scripts filled" dated in UTC, in the form ``gate_pass.admit`` reads."""
    into = tmp_path / "fills" / "scripts.json"
    gate, tally = scripts(tmp_path)
    argv = ["scripts", "--into", str(into), "--gate-pass", str(gate), "--tally", str(tally)]
    assert fills.main(argv) == 0
    written = json.loads(into.read_text())
    entry = written["Scripts filled"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", entry["date"]) and entry["date"] == fills.today()
    digests = {"gate_pass.py": pins.sha256_file(gate), "tally5.py": pins.sha256_file(tally)}
    assert gate_pass.admit(written, digests, lambda _: True)["under"] == "Scripts filled"
    before = into.read_bytes()
    assert fills.main(argv) == 2
    assert into.read_bytes() == before


def test_a_correction_is_appended_dated_with_its_test_and_admitted(tmp_path: Path) -> None:
    """A "Scripts corrected" entry keeps "Scripts filled" byte for byte and cites its test."""
    into = tmp_path / "scripts.json"
    gate, tally = scripts(tmp_path)
    fills.scripts_filled(into, gate, tally)
    first = json.loads(into.read_text())["Scripts filled"]
    with pytest.raises(pins.RefusedError, match="on file already"):
        fills.scripts_corrected(into, gate, tally, "experiments/R-PG-05/test_tally5.py")
    tally.write_text("# tally, corrected\n")
    with pytest.raises(pins.RefusedError, match="fixture test"):
        fills.scripts_corrected(into, gate, tally, "tests/test_other.py")
    test = "experiments/R-PG-05/test_tally5.py"
    fills.scripts_corrected(into, gate, tally, test)
    written = json.loads(into.read_text())
    assert written["Scripts filled"] == first
    assert [e["test"] for e in written["Scripts corrected"]] == [test]
    digests = {"gate_pass.py": pins.sha256_file(gate), "tally5.py": pins.sha256_file(tally)}
    assert gate_pass.admit(written, digests, lambda _: True)["under"] == "Scripts corrected"
    with pytest.raises(pins.RefusedError, match="nothing to correct"):
        fills.scripts_corrected(tmp_path / "none.json", gate, tally, test)


def test_fixed_json_holds_each_message_to_inputs_sha256(tmp_path: Path) -> None:
    """``fixed.json`` from the inputs' own files; another file, or a second write, is refused."""
    given = {name: HERE / "authoring" / name for name in fills.FIXED_NAMES}
    into = tmp_path / "fills" / "fixed.json"
    written = fills.fixed(into, given)
    assert written["launch.txt"] == pins.LAUNCH_SHA256
    assert written["resume.txt"] == pins.RESUME_SHA256
    assert json.loads(into.read_text()) == written
    with pytest.raises(pins.RefusedError, match="never written over"):
        fills.fixed(into, given)
    other = tmp_path / "continue.txt"
    other.write_text("Go on, differently.\n")
    with pytest.raises(pins.RefusedError, match="continue.txt"):
        fills.fixed(tmp_path / "again.json", {**given, "continue.txt": other})


def record(tmp: Path, system: str, holds: bool) -> Path:
    """A stand-in "Sheets filled" record in ``sheet_check.py``'s fields."""
    path = tmp / f"record-{system}.json"
    path.write_text(json.dumps({"system": system, "holds": holds, "counts": {}}))
    return path


def test_proof_and_the_sheets_are_what_the_clock_reads(tmp_path: Path) -> None:
    """``fills.json`` once per fact, in UTC; each record copied byte for byte into ``sheets/``."""
    folder = tmp_path / "fills"
    fills.proof(folder / "fills.json", "2026-12-08T12:00:00+01:00")
    with pytest.raises(pins.RefusedError, match="on file already"):
        fills.proof(folder / "fills.json", None)
    fills.sheet("pt", folder, record(tmp_path, "pt", True), "filled", None)
    fills.sheet("he", folder, record(tmp_path, "he", False), "not filled", "2026-12-08T13:00:00Z")
    fills.sheet("rb", folder, record(tmp_path, "rb", True), None, None)
    written = json.loads((folder / "fills.json").read_text())
    assert written["proof_filled_utc"] == "2026-12-08T11:00:00Z"
    assert UTC_TEXT.fullmatch(written["sheets"]["pt"]["utc"])
    assert written["sheets"]["he"] == {"decision": "not filled", "utc": "2026-12-08T13:00:00Z"}
    assert "rb" not in written["sheets"]
    proof, sheets = clock.read_fills(written)
    assert proof is not None and sheets["pt"][0] == "filled"
    given = record(tmp_path, "pt", True).read_bytes()
    assert (folder / fills.SHEETS / "pt.json").read_bytes() == given


@pytest.mark.parametrize(
    ("system", "holds", "decision", "match"),
    [
        ("wi", False, "filled", "does not hold"),
        ("rb", True, "filled", "no decision"),
        ("ls", True, None, "'filled' or 'not filled'"),
        ("xx", True, "filled", "one of"),
    ],
)
def test_a_sheet_fill_that_breaks_a_rule_is_refused(
    tmp_path: Path, system: str, holds: bool, decision: str | None, match: str
) -> None:
    """``filled`` needs a sheet that holds; ``rb`` takes no decision; a new sheet needs one."""
    with pytest.raises(pins.RefusedError, match=match):
        fills.sheet(system, tmp_path / "f", record(tmp_path, system, holds), decision, None)
    assert not (tmp_path / "f" / fills.SHEETS / f"{system}.json").exists()


def test_a_sheet_is_filled_once_and_its_record_is_its_own(tmp_path: Path) -> None:
    """A second decision, a record of another system, or a second record are refused."""
    folder = tmp_path / "fills"
    fills.sheet("pt", folder, record(tmp_path, "pt", True), "filled", None)
    with pytest.raises(pins.RefusedError, match="on file already"):
        fills.sheet("pt", folder, record(tmp_path, "pt", True), "not filled", None)
    with pytest.raises(pins.RefusedError, match="not he's"):
        fills.sheet("he", folder, record(tmp_path, "pt", True), "filled", None)
    fills.sheet("rb", folder, record(tmp_path, "rb", True), None, None)
    with pytest.raises(pins.RefusedError, match="never written over"):
        fills.sheet("rb", folder, record(tmp_path, "rb", True), None, None)


def test_a_pair_moves_only_forward_and_its_history_is_kept(tmp_path: Path) -> None:
    """``pairs.json`` as ``clock.py`` reads it; every change appended to ``pairs.jsonl``."""
    into = tmp_path / "fills" / "pairs.json"
    with pytest.raises(pins.RefusedError, match="cannot move"):
        fills.pair(into, "rb", "passed", None)
    fills.pair(into, "rb", "running", "2026-12-08T10:00:00Z")
    fills.pair(into, "rb", "passed", None)
    for state in ("running", "capped", "passed"):
        with pytest.raises(pins.RefusedError, match="cannot move"):
            fills.pair(into, "rb", state, None)
    states, times = clock.read_pairs(json.loads(into.read_text()))
    assert states["rb"] == "passed" and states["pt"] == "waiting"
    assert UTC_TEXT.fullmatch(times["rb"])
    history = [json.loads(x) for x in into.with_suffix(".jsonl").read_text().splitlines()]
    assert [(h["system"], h["state"]) for h in history] == [("rb", "running"), ("rb", "passed")]
    assert history[0]["utc"] == "2026-12-08T10:00:00Z"


def test_the_command_line_refuses_with_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refusal prints its reason and writes nothing."""
    argv: list[str] = ["pair", "pt", "--into", str(tmp_path / "p.json"), "--state", "passed"]
    assert fills.main(argv) == 2
    said: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert "cannot move" in said["refused"]
    assert not (tmp_path / "p.json").exists()


def test_anchor_filled_names_the_filled_scripts_once(tmp_path: Path) -> None:
    """§3.3: "Anchor filled" after "Scripts filled", naming its two sha256; written once."""
    into = tmp_path / "scripts.json"
    gate, tally = scripts(tmp_path)
    out = tmp_path / "anchor.json"
    pair = fills.script_pair(gate, tally)
    out.write_text(json.dumps({"scripts": {"under": "Scripts filled", **pair}, "corpora": {}}))
    with pytest.raises(pins.RefusedError, match="Scripts filled"):
        fills.anchor_filled(into, out)
    fills.scripts_filled(into, gate, tally)
    first = into.read_text()
    entry = fills.anchor_filled(into, out)
    written = json.loads(into.read_text())
    assert written[gate_pass.ANCHOR_FILLED] == entry
    assert written["Scripts filled"] == json.loads(first)["Scripts filled"]
    assert {k: entry[k] for k in gate_pass.SCRIPTS} == pair
    assert entry["anchor_sha256"] == pins.sha256_file(out)
    assert gate_pass.anchor_on_record({"anchor_filled": entry}) == entry
    with pytest.raises(pins.RefusedError, match="on file already"):
        fills.anchor_filled(into, out)
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"scripts": {"gate_pass.py": "0" * 64, "tally5.py": "1" * 64}}))
    fresh = tmp_path / "fresh.json"
    fills.scripts_filled(fresh, gate, tally)
    with pytest.raises(gate_pass.RefusedError):
        fills.anchor_filled(fresh, other)


def git(repo: Path, *args: str, when: str | None = None) -> str:
    """One git command in the test's own repository, its committer time fixed when given."""
    import os
    import subprocess

    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    if when is not None:
        env |= {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=True
    )
    return done.stdout.strip()


def test_a_round_close_line_s_commit_time_is_read_from_git_never_given(tmp_path: Path) -> None:
    """Rule 7: W2's hours count from the commit; ``committed_utc`` is the commit's own time."""
    import round_closed

    repo = tmp_path / "record"
    repo.mkdir()
    git(repo, "init", "-q")
    line = {
        "utc": "2026-12-12T09:00:00Z",
        "found": True,
        "file": "visible",
        "mtime_utc": "2026-12-12T08:15:30Z",
        "w2_closed": False,
    }
    (repo / "lines.jsonl").write_text(json.dumps(line, sort_keys=True) + "\n")
    git(repo, "add", "lines.jsonl")
    git(repo, "commit", "-q", "-m", "a round-close line", when="2026-12-12T10:05:00+01:00")
    sha = git(repo, "rev-parse", "HEAD")
    given = tmp_path / "line.json"
    given.write_text(json.dumps(line))
    into = tmp_path / "fills" / "round_closed.jsonl"
    argv = ["round-closed", "--into", str(into), "--line", str(given), "--repo", str(repo)]
    assert fills.main([*argv, "--commit", "HEAD"]) == 0
    written = [json.loads(x) for x in into.read_text().splitlines()]
    assert written == [{**line, "committed_utc": "2026-12-12T09:05:00Z", "commit": sha}]
    first = round_closed.first_found(written)
    assert first is not None and first["committed_utc"] == "2026-12-12T09:05:00Z"
    assert fills.main([*argv, "--commit", "HEAD"]) == 2  # on file already
    (repo / "other.txt").write_text("x\n")
    git(repo, "add", "other.txt")
    git(repo, "commit", "-q", "-m", "something else", when="2026-12-12T11:00:00+01:00")
    with pytest.raises(pins.RefusedError, match="did not add"):
        fills.round_closed(into, given, repo, "HEAD")
    given.write_text(json.dumps({**line, "committed_utc": "2026-12-12T09:00:00Z"}))
    with pytest.raises(pins.RefusedError, match="printed line"):
        fills.round_closed(into, given, repo, sha)
    assert len(into.read_text().splitlines()) == 1
