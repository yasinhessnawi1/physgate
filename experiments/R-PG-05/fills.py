r"""R-PG-05: every fill file, made by script from the digests and files named on the command line.

Usage (from the checkout, with ``python -I``; ``$FILLS`` is ``commands.md``'s fills folder)::

    fills.py scripts   --into <scripts.json> --gate-pass <gate_pass.py> --tally <tally5.py>
    fills.py corrected --into <scripts.json> --gate-pass <file> --tally <file> --test <test path>
    fills.py anchor    --into <scripts.json> --anchor <gate_pass.py anchor's anchor.json>
    fills.py fixed     --into $FILLS/fixed.json --launch <file> --resume <file> --continue <file>
    fills.py proof     --into $FILLS/fills.json [--utc <the "Proof filled" commit's time>]
    fills.py sheet <sys> --fills $FILLS --record <sheet_check.py --record file>
                       [--decision filled|"not filled"] [--utc <the commit's time>]
    fills.py pair <sys> --into $FILLS/pairs.json --state running|passed|capped [--utc <time>]
    fills.py round-closed --into $FILLS/round_closed.jsonl --line <round_closed.py's line>
                          --repo <the repository the line was committed in> --commit <id>

**No fill is ever written over.** A file made whole (``fixed.json``, a sheet's record) is refused
if it exists. A file that gains entries keeps every entry it holds byte for byte and is replaced
whole, atomically: ``scripts.json`` gains a dated "Scripts corrected" entry after its "Scripts
filled"; ``fills.json`` its "Proof filled" time once and each new sheet's decision once;
``pairs.json`` a pair's state only forward (waiting, running, then passed or capped), each change
also appended to ``pairs.jsonl`` beside it. Every time is written in UTC, ``Z``-suffixed; every
date as the UTC date.

- ``scripts`` / ``corrected``: R1's fills, in the form ``gate_pass.py`` admits (it is read back
  through ``gate_pass.admit`` before it is written). A correction cites a fixture test by its
  path (``experiments/R-PG-05/test_*.py``).
- ``anchor``: "Anchor filled" (§3.3), once, in the same file: the two scripts' sha256 recorded at
  "Scripts filled" and the anchor output's sha256. ``gate_pass.py run`` refuses without it.
- ``fixed``: the runner's fixed messages by name, each held to ``authoring/INPUTS.sha256``.
- ``proof`` and ``sheet``: what ``clock.py`` reads (``fills.json``), and each system's "Sheets
  filled" record (``$FILLS/sheets/<sys>.json``, ``sheet_check.py``'s own record, byte for byte),
  which the tally reads for the sheet's size. ``filled`` (the owner's yes) is refused for a sheet
  whose record does not hold; ``rb``'s sheet takes no decision.
- ``pair``: the runner's record of each pair's state, which ``clock.py`` reads.
- ``round-closed``: a committed ``round_closed.py`` line, with ``committed_utc``, the committer
  time git gives the commit that added it, and ``commit``, its id; appended to
  ``round_closed.jsonl``, which ``clock.py`` reads (rule 7). No time here is given by hand.

Prints the fill written, as JSON. Exit 0 when written, 2 when refused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_pass  # noqa: E402
import pins  # noqa: E402
import round_closed as round_closed_mod  # noqa: E402
from pins import RefusedError  # noqa: E402

#: The fixed messages' file names, as ``session.py`` and the audit read them.
FIXED_NAMES = ("launch.txt", "resume.txt", "continue.txt")
INPUTS = pins.HERE / "authoring" / "INPUTS.sha256"
SHEETS = "sheets"
#: The runner's states, and the ones each may move to.
FORWARD = {"waiting": ("running",), "running": ("passed", "capped"), "passed": (), "capped": ()}
DECISIONS = ("filled", "not filled")


# ---------------------------------------------------------------- writing


def dump(data: Any) -> str:  # noqa: ANN401 - JSON
    """A fill's text: sorted keys, one space of indent, a final newline."""
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


def write_new(path: Path, data: Any) -> None:  # noqa: ANN401 - JSON
    """Write a fill that must not exist yet.

    Raises:
        RefusedError: it exists.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(dump(data))
    except FileExistsError as exc:
        raise RefusedError(f"{path.name} exists, and a fill is never written over") from exc


def replace(path: Path, data: Any) -> None:  # noqa: ANN401 - JSON
    """Replace a fill whole and atomically (its entries already checked kept)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(dump(data))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def read(path: Path, absent: dict[str, Any]) -> dict[str, Any]:
    """A fill's JSON object, or ``absent`` if there is none yet."""
    if not path.exists():
        return absent
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise RefusedError(f"{path.name} is not a JSON object")
    return data


def utc_of(text: str | None) -> str:
    """A time given with its zone, or now, as UTC text."""
    return pins.utc_text(pins.now_utc() if text is None else pins.parse_utc(text))


def today() -> str:
    """The UTC date."""
    return pins.now_utc().astimezone(dt.UTC).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- R1's fills


def script_pair(gate: Path, tally: Path) -> dict[str, str]:
    """The two admitted scripts' sha256, by the names ``gate_pass.py`` records them under."""
    return {"gate_pass.py": pins.sha256_file(gate), "tally5.py": pins.sha256_file(tally)}


def scripts_filled(into: Path, gate: Path, tally: Path) -> dict[str, Any]:
    """Write "Scripts filled": the two scripts' sha256, dated.

    Raises:
        RefusedError: the file exists.
    """
    entry = {"date": today(), **script_pair(gate, tally)}
    fills = {"Scripts filled": entry}
    gate_pass.admit(fills, entry, lambda _: True)
    write_new(into, fills)
    return fills


def scripts_corrected(into: Path, gate: Path, tally: Path, test: str) -> dict[str, Any]:
    """A dated "Scripts corrected" entry, citing the fixture test that shows the defect.

    Raises:
        RefusedError: no "Scripts filled" is on file, the pair is on file already, or the test is
            not an ``experiments/R-PG-05/test_*.py`` path.
    """
    fills = read(into, {})
    if not isinstance(fills.get("Scripts filled"), Mapping):
        raise RefusedError('"Scripts filled" is not on file: there is nothing to correct')
    if not gate_pass.TEST_PATH.fullmatch(test):
        raise RefusedError("a correction cites a fixture test, experiments/R-PG-05/test_*.py")
    pair = script_pair(gate, tally)
    entries = list(fills.get("Scripts corrected") or [])
    known = [fills["Scripts filled"], *entries]
    if any(all(e.get(k) == v for k, v in pair.items()) for e in known):
        raise RefusedError("these digests are on file already")
    entry = {"date": today(), **pair, "test": test}
    out = {**fills, "Scripts corrected": [*entries, entry]}
    gate_pass.admit(out, pair, lambda _: True)
    replace(into, out)
    return entry


def anchor_filled(into: Path, anchor_json: Path) -> dict[str, Any]:
    """Write "Anchor filled" (§3.3) into the scripts' fills, once.

    It names the two scripts' sha256 recorded at "Scripts filled" (§1), the sha256 of
    ``gate_pass.py anchor``'s ``anchor.json`` and of its records, and which admitted pair the
    anchor ran under. ``gate_pass.py run`` gates nothing before it is committed.

    Raises:
        RefusedError: "Scripts filled" is not on file, "Anchor filled" is, or the anchor output
            does not record admitted scripts.
    """
    fills = read(into, {})
    filled = fills.get("Scripts filled")
    if not isinstance(filled, Mapping):
        raise RefusedError('"Scripts filled" is not on file: the anchor is read after it')
    if gate_pass.ANCHOR_FILLED in fills:
        raise RefusedError('"Anchor filled" is on file already')
    data = anchor_json.read_bytes()
    anchor = json.loads(data)
    ran = anchor.get("scripts") if isinstance(anchor, dict) else None
    if not isinstance(ran, Mapping):
        raise RefusedError("the anchor output records no scripts")
    pair = {name: str(ran.get(name)) for name in gate_pass.SCRIPTS}
    gate_pass.admit(fills, pair, lambda _: True)
    entry = {
        "date": today(),
        **{name: filled[name] for name in gate_pass.SCRIPTS},
        "anchor_sha256": pins.sha256_bytes(data),
        "records_sha256": anchor.get("records_sha256"),
        "ran_under": ran.get("under"),
    }
    replace(into, {**fills, gate_pass.ANCHOR_FILLED: entry})
    return entry


# ---------------------------------------------------------------- the runner's fills


def inputs_digests() -> dict[str, str]:
    """``authoring/INPUTS.sha256``, by file name."""
    out = {}
    for line in INPUTS.read_text().splitlines():
        digest, _, name = line.partition("  ")
        if name:
            out[name] = digest
    return out


def fixed(into: Path, files: Mapping[str, Path]) -> dict[str, str]:
    """``fixed.json``: each fixed message's sha256, held to ``INPUTS.sha256``.

    Raises:
        RefusedError: a file is not the fixed input, or ``fixed.json`` exists.
    """
    held = inputs_digests()
    out = {}
    for name in FIXED_NAMES:
        digest = pins.sha256_file(files[name])
        if held.get(name) != digest:
            raise RefusedError(f"{name} is not the fixed input INPUTS.sha256 holds")
        out[name] = digest
    write_new(into, out)
    return out


def proof(into: Path, utc: str | None) -> dict[str, Any]:
    """Write "Proof filled"'s time in ``fills.json``, once.

    Raises:
        RefusedError: it is on file already.
    """
    fills = read(into, {"proof_filled_utc": None, "sheets": {}})
    if fills.get("proof_filled_utc") is not None:
        raise RefusedError('"Proof filled" is on file already')
    out = {**fills, "proof_filled_utc": utc_of(utc)}
    replace(into, out)
    return out


def sheet(
    system: str, fills_dir: Path, record: Path, decision: str | None, utc: str | None
) -> dict[str, Any]:
    """A system's "Sheets filled" record, byte for byte, and a new sheet's decision, once.

    Raises:
        RefusedError: the system is not one of the five, the record is not that system's, a new
            sheet has no decision or ``rb``'s has one, ``filled`` is given for a sheet that does
            not hold, or the record or the decision is on file already.
    """
    if system not in pins.ORDER:
        raise RefusedError("the system is one of rb, pt, he, wi, ls")
    data = record.read_bytes()
    found = json.loads(data)
    if not isinstance(found, dict) or found.get("system") != system:
        raise RefusedError(f"the record is not {system}'s")
    if system == "rb" and decision is not None:
        raise RefusedError("rb's sheet is fixed at the freeze: it takes no decision")
    if system != "rb" and decision not in DECISIONS:
        raise RefusedError("a new sheet's decision is 'filled' or 'not filled'")
    if decision == "filled" and found.get("holds") is not True:
        raise RefusedError("a sheet whose record does not hold is never 'filled'")
    path = fills_dir / "fills.json"
    fills = read(path, {"proof_filled_utc": None, "sheets": {}})
    if decision is not None and system in (fills.get("sheets") or {}):
        raise RefusedError(f"{system}'s decision is on file already")
    target = fills_dir / SHEETS / f"{system}.json"
    if target.exists():
        raise RefusedError(f"{target.name} exists, and a fill is never written over")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as handle:
        handle.write(data)
    out: dict[str, Any] = {"system": system, "record_sha256": pins.sha256_bytes(data)}
    if decision is not None:
        out["decision"] = {"decision": decision, "utc": utc_of(utc)}
        sheets = {**(fills.get("sheets") or {}), system: out["decision"]}
        replace(path, {**fills, "sheets": sheets})
    return out


def pair(into: Path, system: str, state: str, utc: str | None) -> dict[str, Any]:
    """A pair's state, moved only forward; the change also appended to ``pairs.jsonl``.

    Raises:
        RefusedError: the system or the state is not one the runner records, or the move is not
            forward from the state on file.
    """
    if system not in pins.ORDER:
        raise RefusedError("the system is one of rb, pt, he, wi, ls")
    pairs = read(into, {})
    was = str((pairs.get(system) or {}).get("state", "waiting"))
    if state not in FORWARD.get(was, ()):
        raise RefusedError(f"{system} is {was}: it cannot move to {state}")
    entry = {"state": state, "utc": utc_of(utc)}
    replace(into, {**pairs, system: entry})
    with into.with_suffix(".jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"system": system, **entry}, sort_keys=True) + "\n")
    return {system: entry}


def _git(repo: Path, *args: str) -> str:
    """One git command's stripped output in ``repo``.

    Raises:
        RefusedError: git fails.
    """
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise RefusedError(f"git {args[0]} failed in the round-close record's repository")
    return done.stdout.strip()


def round_closed(into: Path, line_file: Path, repo: Path, commit: str) -> dict[str, Any]:
    """A committed round-close line, with its commit's id and time, appended to ``into``.

    Rule 7: ``W2``'s hours count from the commit of the first line that reports found. So that
    time is never written by hand: it is the commit's committer time, read from git, and the
    commit must be one that added this very line (``round_closed.py``'s printed line, compared
    as JSON). ``clock.py`` reads only lines of this form (``round_closed.parse_line``).

    Raises:
        RefusedError: the line is not ``round_closed.py``'s printed form, the commit added no such
            line or is dated before the reading, or the line and commit are on file already.
    """
    line = json.loads(line_file.read_bytes())
    if not isinstance(line, dict) or set(line) != set(round_closed_mod.PRINTED):
        raise RefusedError("the line is not round_closed.py's printed line")
    sha = _git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}")
    diff = _git(repo, "show", "--format=", "--unified=0", "--no-color", "--no-ext-diff", sha)
    added = []
    for raw in diff.splitlines():
        if raw.startswith("+") and not raw.startswith("+++"):
            try:
                added.append(json.loads(raw[1:]))
            except ValueError:
                continue
    if line not in added:
        raise RefusedError("the commit did not add this round-close line")
    when = pins.parse_utc(_git(repo, "show", "-s", "--format=%cI", sha))
    if when < pins.parse_utc(str(line["utc"])):
        raise RefusedError("the commit is dated before the reading it records")
    entry = {**line, "committed_utc": pins.utc_text(when), "commit": sha}
    round_closed_mod.parse_line(entry)
    on_file = []
    if into.exists():
        on_file = [json.loads(x) for x in into.read_text(encoding="utf-8").splitlines() if x]
    if any(e.get("commit") == sha and {k: e.get(k) for k in line} == line for e in on_file):
        raise RefusedError("this line and commit are on file already")
    into.parent.mkdir(parents=True, exist_ok=True)
    with into.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return entry


# ---------------------------------------------------------------- the command line


def main(argv: list[str] | None = None) -> int:
    """One fill; exit 0 when written, 2 when refused."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scripts")
    c = sub.add_parser("corrected")
    for p in (s, c):
        p.add_argument("--into", type=Path, required=True)
        p.add_argument("--gate-pass", type=Path, required=True)
        p.add_argument("--tally", type=Path, required=True)
    c.add_argument("--test", required=True)
    a = sub.add_parser("anchor")
    a.add_argument("--into", type=Path, required=True)
    a.add_argument("--anchor", type=Path, required=True)
    f = sub.add_parser("fixed")
    f.add_argument("--into", type=Path, required=True)
    f.add_argument("--launch", type=Path, required=True)
    f.add_argument("--resume", type=Path, required=True)
    f.add_argument("--continue", dest="continue_", type=Path, required=True)
    p = sub.add_parser("proof")
    p.add_argument("--into", type=Path, required=True)
    p.add_argument("--utc")
    h = sub.add_parser("sheet")
    h.add_argument("system")
    h.add_argument("--fills", type=Path, required=True)
    h.add_argument("--record", type=Path, required=True)
    h.add_argument("--decision", choices=DECISIONS)
    h.add_argument("--utc")
    r = sub.add_parser("pair")
    r.add_argument("system")
    r.add_argument("--into", type=Path, required=True)
    r.add_argument("--state", choices=("running", "passed", "capped"), required=True)
    r.add_argument("--utc")
    k = sub.add_parser("round-closed")
    k.add_argument("--into", type=Path, required=True)
    k.add_argument("--line", type=Path, required=True)
    k.add_argument("--repo", type=Path, required=True)
    k.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    try:
        written: Any
        if args.cmd == "scripts":
            written = scripts_filled(args.into, args.gate_pass, args.tally)
        elif args.cmd == "corrected":
            written = scripts_corrected(args.into, args.gate_pass, args.tally, args.test)
        elif args.cmd == "anchor":
            written = anchor_filled(args.into, args.anchor)
        elif args.cmd == "fixed":
            files = {"launch.txt": args.launch, "resume.txt": args.resume}
            written = fixed(args.into, {**files, "continue.txt": args.continue_})
        elif args.cmd == "proof":
            written = proof(args.into, args.utc)
        elif args.cmd == "sheet":
            written = sheet(args.system, args.fills, args.record, args.decision, args.utc)
        elif args.cmd == "round-closed":
            written = round_closed(args.into, args.line, args.repo, args.commit)
        else:
            written = pair(args.into, args.system, args.state, args.utc)
    except (RefusedError, gate_pass.RefusedError, OSError, ValueError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps(written, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
