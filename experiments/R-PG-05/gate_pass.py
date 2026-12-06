"""R-PG-05, CRITERIA.md §3.1, §3.3 and §5 R1 and R6: the gate pass, its repeat, and the anchor.

Usage (from a checkout whose §3.1 hashes are ``G``'s, with ``python -I``)::

    gate_pass.py run    --sets <dir> --set-filled <json> --into <new dir>
    gate_pass.py again  --sets <dir> --set-filled <json> --first <run dir> --into <new dir>
    gate_pass.py anchor --corpora <dir holding v1 and fresh-v1> --into <new dir>
    gate_pass.py anchor-again --corpora <dir> --first <anchor dir> --into <new dir>

Modelled on R-PG-02's ``regate.py``. Before anything is gated, each subcommand:

- **holds the checkout to §3.1** (:func:`hold_g`): the gate tree, the inject tree, the bounds
  tables', law table's and promotion record's blobs and sha256, the unit-spelling module's and
  the converter's blobs, each at ``HEAD`` with the working tree clean under them; the catalogue
  digests, ``len(QUANTITIES)``, the suffix and qualifier counts, and nine laws, all ``warn``, read
  from the ``physgate`` this checkout's ``src`` holds. Any other value refuses (§11);
- **admits the scripts** (R1, :func:`admit`): the sha256 of this file and of ``tally5.py`` must be
  the pair recorded at "Scripts filled", or a pair recorded in a dated "Scripts corrected" fill
  that cites a fixture test (a tracked ``experiments/R-PG-05/test_*.py``). The fills are read from
  ``experiments/R-PG-05/fills/scripts.json`` as committed at ``HEAD``, never from the working
  tree. What it ran under is recorded.

- ``run`` (and ``again``): only once "Anchor filled" is in the committed fills (§3.3: the anchor
  is read after "Scripts filled" and before the gate pass of the new set). Then each system
  whose "Set filled" digest is given, held to it: its base alone, and every
  injected item and clean twin as one change set over the base (``_gate``), the ids from seed
  **101**. The records go to ``<into>/records.jsonl`` (one line each, sorted keys) and the facts
  to ``<into>/pass.json``. Prints counts and digests only.
- ``again`` (R6): the same pass into a fresh directory; its records must equal the first's byte
  for byte. Prints the counts compared and differing.
- ``anchor`` (§3.3): R-PG-01's corpus (``v1``) and R-PG-02's fresh corpus (``fresh-v1``), each
  complete at ten per class, gated the same way and scored by ``tally5.py``'s definitions. Prints
  counts only, nothing per item, and the two scripts' sha256. The builder never opens these
  corpora; the anchor is run once, after "Scripts filled".
- ``anchor-again`` (R6 for the anchor): the anchor's corpora gated once more into a fresh
  directory, record for record against the first anchor's, byte for byte.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))  # ``python -I`` drops PYTHONPATH
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import tally5  # noqa: E402 - the other admitted script: the systems and the digest are its
from tally5 import SYSTEMS as SYSTEMS  # noqa: E402
from tally5 import sha256_bytes as sha256_bytes  # noqa: E402

SEED = 101
ANCHOR_CORPORA = ("v1", "fresh-v1")
ANCHOR_PER_CLASS = 10
FILLS = "experiments/R-PG-05/fills/scripts.json"
SCRIPTS = ("gate_pass.py", "tally5.py")
#: §3.3's fill, which ``fills.py anchor`` adds to the same committed fills.
ANCHOR_FILLED = "Anchor filled"
TEST_PATH = re.compile(r"experiments/R-PG-05/test_[A-Za-z0-9_]+\.py")
DATE = re.compile(r"\d{4}-\d\d-\d\d")

#: §3.1, as the freeze filled it at ``G``.
G = "4b535c788a3e9688a80d244b5aaa8b6057d2cb01"
TREES = {
    "src/physgate/gate": "5e4060c27089cb1f62f26e4ef61f5cbc105a3e64",
    "src/physgate/evaluation/inject": "2083b4fcbce04e5d91e1160105130096e0a516e5",
}
BLOBS = {
    "knowledge/electrical/bounds.toml": "62cc7cc9256a3c520e765d4e4aabf558077419d7",
    "knowledge/firmware/bounds.toml": "1a0c0a97b67b1a90d5903b014aac973b5957890b",
    "knowledge/cross/bounds.toml": "d7a913cd4ba025d0132b73493a2c118fb2124309",
    "knowledge/laws/laws.toml": "c4a8b8150b3b04ee6e6752eb0f8e94bc25fdf77a",
    "knowledge/promotions.jsonl": "8314d0502f789438452113f218dee25597f9339c",
    "src/physgate/unit_spelling.py": "99b8af1c42a1c45f9c0f809256e7e215247091d9",
    "scripts/parts_sheet_sources.py": "03904bd5f367e85b4ccc08f8f52c1ea77b21079c",
}
SHA256 = {
    "knowledge/electrical/bounds.toml": (
        "d6711ef11c18903c1f63b8e6a7457eb85d6fa84e47a4553f2ac43028121a8e1d"
    ),
    "knowledge/firmware/bounds.toml": (
        "0eca61d7f2c9c0e43cea7f6dcc614eedb8ca235b7f17f76b6d6164c76112880a"
    ),
    "knowledge/cross/bounds.toml": (
        "e3b40fdd4432d3a6bbc26b3106c79ed0e35aa33799acf18a29832a767ec02013"
    ),
    "knowledge/laws/laws.toml": "9445db1a4924d4e0a5015ea1fe0d5596310b631f17923afd9e7af53a18a80fae",
    "knowledge/promotions.jsonl": (
        "d321a2e038357ac53cbe7f7e4f7513e9c6687e1ca2dca2ac5fb4bff21ad667a2"
    ),
}
CATALOGUE = {
    "catalogue_digest_with_laws": (
        "5597b8e8e465189ce0650115b0b6b5213a741ca12315e9fa271aa3b2ae361d1a"
    ),
    "catalogue_digest_alone": "a970f976dc5acd3cf42619fa3a6d0efc32eb4c5921fb5cdcdff6f8ed303293ec",
    "quantities": 63,
    "suffixes": 34,
    "qualifiers": 13,
    "laws": 9,
    "law_states": {"warn": 9},
}


class RefusedError(Exception):
    """A hash, a script or an input is not the one the criteria fix."""


def git(repo: Path, *args: str) -> str:
    """One git command's stripped output.

    Raises:
        RefusedError: git fails.
    """
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RefusedError(f"git {args[0]} failed")
    return done.stdout.strip()


# ---------------------------------------------------------------- §3.1


def catalogue_facts(repo: Path = REPO) -> dict[str, Any]:
    """The catalogue's digests and counts and the laws' states, from this checkout's ``physgate``.

    Raises:
        RefusedError: ``physgate`` was not imported from this checkout.
    """
    import physgate
    from physgate.gate import catalogue
    from physgate.gate.laws import load_laws

    if not Path(physgate.__file__).resolve().is_relative_to(repo / "src"):
        raise RefusedError("physgate was not imported from this checkout")
    laws = load_laws(repo / "knowledge/laws/laws.toml", repo / "knowledge/promotions.jsonl")
    states: dict[str, int] = {}
    for status in laws.statuses().values():
        key = str(getattr(status, "value", status))
        states[key] = states.get(key, 0) + 1
    return {
        "catalogue_digest_with_laws": catalogue.catalogue_digest(laws),
        "catalogue_digest_alone": catalogue.catalogue_alone_digest(),
        "quantities": len(catalogue.QUANTITIES),
        "suffixes": len(catalogue.SUFFIXES),
        "qualifiers": len(catalogue.QUALIFIERS),
        "laws": len(laws.laws),
        "law_states": dict(sorted(states.items())),
    }


def hold_g(repo: Path = REPO) -> dict[str, Any]:
    """§3.1: the checkout's gate, inject tree, tables, converter and catalogue are ``G``'s.

    Raises:
        RefusedError: any of them differs, or the working tree is not clean under them.
    """
    paths = [*TREES, *BLOBS]
    if git(repo, "status", "--porcelain", "--untracked-files=all", "--", *paths):
        raise RefusedError("the checkout is not clean under §3.1's paths")
    found: dict[str, Any] = {"head": git(repo, "rev-parse", "HEAD")}
    for path, blob in {**TREES, **BLOBS}.items():
        have = git(repo, "rev-parse", f"HEAD:{path}")
        if have != blob:
            raise RefusedError(f"{path} at HEAD is {have[:8]}…, not §3.1's {blob[:8]}…")
    for path, want in SHA256.items():
        if sha256_bytes((repo / path).read_bytes()) != want:
            raise RefusedError(f"{path}'s sha256 is not §3.1's")
    facts = catalogue_facts(repo)
    for key, value in CATALOGUE.items():
        if facts[key] != value:
            raise RefusedError(f"the catalogue's {key} is {facts[key]}, not §3.1's {value}")
    found["section_3_1"] = "held"
    return found


# ---------------------------------------------------------------- R1: the scripts


def script_digests(here: Path = HERE) -> dict[str, str]:
    """The sha256 of this file and of ``tally5.py`` as they stand."""
    return {name: sha256_bytes((here / name).read_bytes()) for name in SCRIPTS}


def read_fills(repo: Path = REPO) -> dict[str, Any]:
    """The scripts' fills as committed at ``HEAD``.

    Raises:
        RefusedError: no fill is committed.
    """
    done = subprocess.run(
        ["git", "show", f"HEAD:{FILLS}"], cwd=repo, capture_output=True, check=False
    )
    if done.returncode != 0:
        raise RefusedError('"Scripts filled" is not on record at HEAD: nothing is gated before it')
    found: dict[str, Any] = json.loads(done.stdout)
    return found


def tracked(repo: Path = REPO) -> Callable[[str], bool]:
    """Whether a path is tracked at ``HEAD``."""

    def check(path: str) -> bool:
        done = subprocess.run(
            ["git", "cat-file", "-e", f"HEAD:{path}"], cwd=repo, capture_output=True, check=False
        )
        return done.returncode == 0

    return check


def _pair(entry: Mapping[str, Any], what: str) -> dict[str, str]:
    pair = {name: entry.get(name) for name in SCRIPTS}
    if not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in pair.values()):
        raise RefusedError(f"{what} does not record both scripts' sha256")
    if not isinstance(entry.get("date"), str) or not DATE.fullmatch(entry["date"]):
        raise RefusedError(f"{what} is not dated")
    return {k: str(v) for k, v in pair.items()}


def admit(
    fills: Mapping[str, Any], digests: Mapping[str, str], is_tracked: Callable[[str], bool]
) -> dict[str, Any]:
    """R1: the scripts' digests are "Scripts filled"'s, or a dated "Scripts corrected" fill's.

    A correction is dated on or after "Scripts filled" and cites a tracked fixture test.

    Raises:
        RefusedError: neither holds, or a fill is not of its form.
    """
    filled = fills.get("Scripts filled")
    if not isinstance(filled, Mapping):
        raise RefusedError('"Scripts filled" is not on record: nothing is gated before it')
    have = {name: digests[name] for name in SCRIPTS}
    if _pair(filled, '"Scripts filled"') == have:
        return {"under": "Scripts filled", "date": filled["date"], **have}
    for k, entry in enumerate(fills.get("Scripts corrected") or []):
        what = f'"Scripts corrected" entry {k + 1}'
        if not isinstance(entry, Mapping) or _pair(entry, what) != have:
            continue
        if entry["date"] < filled["date"]:
            raise RefusedError(f'{what} is dated before "Scripts filled"')
        test = entry.get("test")
        if not isinstance(test, str) or not TEST_PATH.fullmatch(test) or not is_tracked(test):
            raise RefusedError(f"{what} cites no tracked fixture test showing the defect")
        return {"under": "Scripts corrected", "date": entry["date"], "test": test, **have}
    raise RefusedError(
        'this gate_pass.py and tally5.py are neither "Scripts filled"\'s nor a dated '
        '"Scripts corrected" fill\'s'
    )


def committed(repo: Path = REPO) -> None:
    """The two scripts stand as committed at ``HEAD``.

    Raises:
        RefusedError: either differs from ``HEAD``.
    """
    rels = [f"experiments/R-PG-05/{name}" for name in SCRIPTS]
    if git(repo, "status", "--porcelain", "--", *rels):
        raise RefusedError("gate_pass.py or tally5.py is not as committed at HEAD")


def preflight(
    repo: Path = REPO,
    fills: Mapping[str, Any] | None = None,
    is_tracked: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """§3.1's hold and R1's admission, before anything is gated; "Anchor filled", if on record."""
    held = hold_g(repo)
    if fills is None:
        committed(repo)
        fills = read_fills(repo)
    scripts = admit(fills, script_digests(), is_tracked or tracked(repo))
    return {**held, "scripts": scripts, "anchor_filled": fills.get(ANCHOR_FILLED)}


def anchor_on_record(facts: Mapping[str, Any]) -> dict[str, Any]:
    """§3.3: "Anchor filled" is on record before the gate pass of the new sets.

    It is ``fills.py anchor``'s entry in the committed fills: dated, naming the two scripts'
    sha256 recorded at "Scripts filled" and the anchor output's sha256.

    Raises:
        RefusedError: it is not on record, or not of that form.
    """
    entry = facts.get("anchor_filled")
    if not isinstance(entry, Mapping):
        raise RefusedError(
            '"Anchor filled" is not on record: the new sets are gated only after it (§3.3)'
        )
    _pair(entry, '"Anchor filled"')
    if not isinstance(entry.get("anchor_sha256"), str) or not re.fullmatch(
        r"[0-9a-f]{64}", entry["anchor_sha256"]
    ):
        raise RefusedError('"Anchor filled" does not name the anchor output\'s sha256')
    return dict(entry)


# ---------------------------------------------------------------- the pass


def _dump(result: Any) -> dict[str, Any]:  # noqa: ANN401 - a GateResult
    dumped: dict[str, Any] = result.model_dump(mode="json")
    return dumped


def gate_corpus(corpus: Any, label: str, into: Path) -> list[dict[str, Any]]:  # noqa: ANN401
    """One corpus's base, and each item and twin over it: one record line each, in a fixed order."""
    from physgate.evaluation.inject.materialise import materialise
    from physgate.evaluation.inject.runner import _gate, check_base, control_id, review_id
    from physgate.gate.runner import PhysicsGate

    gate = PhysicsGate()
    lines = [
        {
            "system": label,
            "side": "base",
            "artefact": None,
            "subtask_id": "base",
            "result": _dump(check_base(corpus.base, into / label / "base", gate)),
        }
    ]
    for a in corpus.artefacts:
        for side, sid, patch in (
            ("injected", review_id(SEED, a.id), a.injected),
            ("twin", control_id(SEED, a.id), a.clean),
        ):
            made = materialise(corpus.base, patch, into / label / sid)
            lines.append(
                {
                    "system": label,
                    "side": side,
                    "artefact": a.id,
                    "subtask_id": sid,
                    "result": _dump(_gate(gate, made, sid)),
                }
            )
    return lines


def records_bytes(lines: list[dict[str, Any]]) -> bytes:
    """Record lines as bytes: one JSON object a line, keys sorted."""
    return b"".join(json.dumps(x, sort_keys=True).encode() + b"\n" for x in lines)


def run(
    sets: Path, set_filled: Mapping[str, str], into: Path, facts: dict[str, Any]
) -> dict[str, Any]:
    """The pass over every filled set, after :func:`preflight` and "Anchor filled".

    Raises:
        RefusedError: "Anchor filled" is not on record, ``into`` exists, a set is not at its
            "Set filled" digest, or a system is not one of the five.
    """
    from physgate.evaluation.inject.corpus import load_corpus

    anchor_on_record(facts)
    if into.exists():
        raise RefusedError("the output directory exists: nothing is written over")
    unknown = set(set_filled) - set(SYSTEMS)
    if unknown:
        raise RefusedError("a filled set is not one of the five systems")
    into.mkdir(parents=True)
    lines: list[dict[str, Any]] = []
    systems: dict[str, Any] = {}
    for system in SYSTEMS:
        if system not in set_filled:
            continue
        corpus = load_corpus(sets / f"gen-v1-{system}")
        if corpus.manifest_sha256 != set_filled[system]:
            raise RefusedError(f"gen-v1-{system}'s manifest is not \"Set filled\"'s")
        mine = gate_corpus(corpus, system, into / "work")
        lines += mine
        systems[system] = {"manifest_sha256": corpus.manifest_sha256, "records": len(mine)}
    data = records_bytes(lines)
    (into / "records.jsonl").write_bytes(data)
    said = {**facts, "seed": SEED, "systems": systems, "records_sha256": sha256_bytes(data)}
    (into / "pass.json").write_text(json.dumps(said, indent=1, sort_keys=True) + "\n")
    return {
        "systems": systems,
        "records_sha256": said["records_sha256"],
        "scripts": facts["scripts"],
    }


def again(
    sets: Path, set_filled: Mapping[str, str], first: Path, into: Path, facts: dict[str, Any]
) -> dict[str, Any]:
    """R6: a second pass into a fresh directory, line for line against the first."""
    run(sets, set_filled, into, facts)
    return {
        **compare(first / "records.jsonl", into / "records.jsonl"),
        "scripts": facts["scripts"],
    }


def anchor(corpora: Path, into: Path, facts: dict[str, Any], draws: int = 10_000) -> dict[str, Any]:
    """§3.3: the robot's published sets gated at ``G`` and scored here; counts only."""
    from physgate.evaluation.inject.corpus import load_corpus, require_complete

    if into.exists():
        raise RefusedError("the output directory exists: nothing is written over")
    into.mkdir(parents=True)
    out: dict[str, Any] = {
        "scripts": facts["scripts"],
        "section_3_1": facts["section_3_1"],
        "corpora": {},
    }
    every: list[dict[str, Any]] = []
    for name in ANCHOR_CORPORA:
        corpus = load_corpus(corpora / name)
        require_complete(corpus, ANCHOR_PER_CLASS)
        lines = gate_corpus(corpus, name, into / "work")
        every += lines
        counts = tally5.anchor_counts(corpus, lines, into / "score" / name, draws)
        out["corpora"][name] = {"manifest_sha256": corpus.manifest_sha256, **counts}
    data = records_bytes(every)
    (into / "records.jsonl").write_bytes(data)
    out["records_sha256"] = sha256_bytes(data)
    (into / "anchor.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return out


def compare(first: Path, second: Path) -> dict[str, Any]:
    """Two record files, line for line, byte for byte."""
    a = first.read_bytes().splitlines()
    b = second.read_bytes().splitlines()
    differ = sum(x != y for x, y in zip(a, b, strict=False)) + abs(len(a) - len(b))
    return {
        "compared": min(len(a), len(b)),
        "differ": differ,
        "holds": differ == 0 and len(a) == len(b) and bool(a),
    }


def anchor_again(corpora: Path, first: Path, into: Path, facts: dict[str, Any]) -> dict[str, Any]:
    """R6 for the anchor: its corpora gated again, against the first anchor's records."""
    from physgate.evaluation.inject.corpus import load_corpus, require_complete

    if into.exists():
        raise RefusedError("the output directory exists: nothing is written over")
    into.mkdir(parents=True)
    every: list[dict[str, Any]] = []
    for name in ANCHOR_CORPORA:
        corpus = load_corpus(corpora / name)
        require_complete(corpus, ANCHOR_PER_CLASS)
        every += gate_corpus(corpus, name, into / "work")
    (into / "records.jsonl").write_bytes(records_bytes(every))
    return {
        **compare(first / "records.jsonl", into / "records.jsonl"),
        "scripts": facts["scripts"],
    }


def main(argv: list[str] | None = None) -> int:
    """One subcommand; counts and digests only; exit 0 only if it holds."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    a = sub.add_parser("again")
    for p in (r, a):
        p.add_argument("--sets", type=Path, required=True)
        p.add_argument("--set-filled", type=Path, required=True)
        p.add_argument("--into", type=Path, required=True)
    a.add_argument("--first", type=Path, required=True)
    k = sub.add_parser("anchor")
    k.add_argument("--corpora", type=Path, default=REPO / "corpora" / "injected-errors")
    k.add_argument("--into", type=Path, required=True)
    k2 = sub.add_parser("anchor-again")
    k2.add_argument("--corpora", type=Path, default=REPO / "corpora" / "injected-errors")
    k2.add_argument("--first", type=Path, required=True)
    k2.add_argument("--into", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        facts = preflight()
        if args.cmd == "anchor":
            found = anchor(args.corpora, args.into, facts)
        elif args.cmd == "anchor-again":
            found = anchor_again(args.corpora, args.first, args.into, facts)
        else:
            filled = json.loads(args.set_filled.read_text())
            if args.cmd == "run":
                found = run(args.sets, filled, args.into, facts)
            else:
                found = again(args.sets, filled, args.first, args.into, facts)
    except RefusedError as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps(found, sort_keys=True))
    return 0 if found.get("holds", True) else 1


if __name__ == "__main__":
    sys.exit(main())
