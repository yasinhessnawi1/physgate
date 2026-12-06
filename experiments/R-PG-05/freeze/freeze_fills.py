r"""R-PG-05: the freeze fills of CRITERIA.md, each read by script at ``G``.

Usage (from a checkout whose gate, tables, converter and R-PG-02/R-PG-03 files are ``G``'s)::

    python -I -B freeze_fills.py facts  --g <G>
    python -I -B freeze_fills.py fill   --g <G> --draft <the final draft> --out <CRITERIA.md>
                                        --date <D.M.YYYY>
    python -I -B freeze_fills.py verify --g <G>

- ``facts``: every fact the freeze fills, read at ``G`` and printed as JSON:
  - §3.1: the gate tree; the three bounds tables' blobs and sha256; the law table's and the
    promotion record's blobs and sha256, the law count and each law's state; the unit-spelling
    blob; the catalogue digest the gate stamps (with the law table) and the catalogue's alone;
    ``len(QUANTITIES)``, ``len(SUFFIXES)``, ``len(QUALIFIERS)``; the inject tree; the converter
    blob;
  - §3.2: ``git diff --stat`` from R-PG-02's run commit to ``G`` over the gate, the unit-spelling
    module and the bounds tables;
  - §2.4: R-PG-03's ``sheet_check.py`` ``table`` step (its ``table_facts``) makes the edited
    table, held to ``0573ef04…`` with one word-level change; the fixed call
    (R-PG-03's ``converter_argv``) runs on it with R-PG-02's ``sources.json`` and its output is
    held to ``2efbb6a8…`` and 40,095 bytes;
  - every shortened digest of the text, in full, each computed from its file at ``G``.
- ``fill``: the draft with every freeze fill made from ``facts``, its drafting note and its
  draft-only section removed. Each replacement must match exactly once. Then the span check:
  each of the four sections of ``sheet_inputs.md`` (sha256 ``9e10b1bc…``) occurs exactly once in
  the output, byte for byte. Nothing is written unless every check holds.
- ``verify``: the committed CRITERIA.md against a fresh ``facts`` at ``G``: every filled text
  occurs in it exactly once, the span check holds, no marker or shortened digest is left, and
  the Status date is the UTC date of the commit that added the file.

Counts and digests only: no row, cell or item of any sheet or corpus is printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
EXPERIMENT = HERE.parent
REPO = EXPERIMENT.parent.parent
CRITERIA = EXPERIMENT / "CRITERIA.md"
EXTRACT = EXPERIMENT / "sheet_inputs.md"
EXTRACT_SHA256 = "9e10b1bcbc8e244aaf7e30119a271da8f5841eecf7d373f2dad95184a5893ada"

#: R-PG-02's run commit, against which §3.2's diff is taken.
RPG02_RUN = "0936f1f"
DIFF_PATHS = ("src/physgate/gate", "src/physgate/unit_spelling.py", "knowledge/*/bounds.toml")

GATE_TREE = "src/physgate/gate"
INJECT_TREE = "src/physgate/evaluation/inject"
BOUNDS = (
    "knowledge/electrical/bounds.toml",
    "knowledge/firmware/bounds.toml",
    "knowledge/cross/bounds.toml",
)
LAWS = "knowledge/laws/laws.toml"
PROMOTIONS = "knowledge/promotions.jsonl"
SPELLING = "src/physgate/unit_spelling.py"
CONVERTER = "scripts/parts_sheet_sources.py"

#: Files whose sha256 the text gives shortened; each is computed at ``G`` and must begin with it.
DIGEST_FILES = {
    "29f9568c": "experiments/R-PG-02/fresh-authoring/briefs/parts_sheet.md",
    "bc1e5ec1": "experiments/R-PG-02/fresh-authoring/records/preB-1/sources.json",
    "b10f82e6": "experiments/R-PG-03/authoring/brief_A.md",
    "db3ecade": "experiments/R-PG-03/authoring/brief_B.md",
    "8b3c9d63": "experiments/R-PG-03/authoring/launch.txt",
    "cef9effd": "experiments/R-PG-03/authoring/resume.txt",
    "e89bdfbf": "experiments/R-PG-03/authoring/rules.md",
}
#: §2.4's two digests the converter's run gives, stated in the text in full or shortened.
EDITED_TABLE_SHA256 = "0573ef044ebdcee9ff184eec2789e1a10b31fef6f32947735f9005ea8b0daedc"
SOURCES_PREFIX, SOURCES_BYTES = "2efbb6a8", 40095
#: Every path the facts read from the working tree must be ``G``'s.
CHECKOUT_PATHS = ("src", "knowledge", "scripts", "experiments/R-PG-02", "experiments/R-PG-03")

#: The extract's four sections (CRITERIA.md's Status): §2.1 and §2.2 with their headings; rule 1
#: and §2.4's minimums and givens without the extract's own heading line.
SECTION_HEADS = (
    ("### 2.1 Shape (fixed)", True),
    ("### 2.2 The five systems, fixed now", True),
    ("### §2.6 rule 1", False),
    ("### §2.4 minimums and givens", False),
)


class RefusedError(Exception):
    """A fact is not what the text or the freeze needs."""


def git(*args: str, raw: bool = False) -> Any:
    """One git command in this checkout: its stripped text, or its bytes with ``raw``."""
    done = subprocess.run(["git", *args], cwd=REPO, capture_output=True, check=False)
    if done.returncode != 0:
        raise RefusedError(f"git {args[0]} failed: {done.stderr.decode().strip()[-300:]}")
    return done.stdout if raw else done.stdout.decode().strip()


def sha256(data: bytes) -> str:
    """The sha256 of ``data``, in hex."""
    return hashlib.sha256(data).hexdigest()


def blob_facts(g: str, path: str) -> dict[str, str]:
    """A file's git blob and sha256 at ``g``."""
    return {
        "blob": git("rev-parse", f"{g}:{path}"),
        "sha256": sha256(git("cat-file", "blob", f"{g}:{path}", raw=True)),
    }


def hold_checkout(g: str) -> None:
    """Refuse unless the working tree's files that the facts import or run are ``G``'s."""
    if git("diff", "--name-only", g, "--", *CHECKOUT_PATHS):
        raise RefusedError("the checkout's gate, tables, converter or frozen files are not G's")
    if git("status", "--porcelain", "--untracked-files=all", "--", *CHECKOUT_PATHS):
        raise RefusedError("the checkout has uncommitted or untracked files under the read paths")


def catalogue_facts() -> dict[str, Any]:
    """The catalogue's digests and counts, and the law table's states, from this checkout."""
    sys.path.insert(0, str(REPO / "src"))
    import physgate
    from physgate.gate import catalogue
    from physgate.gate.laws import load_laws

    if not Path(physgate.__file__).resolve().is_relative_to(REPO / "src"):
        raise RefusedError("physgate was not imported from this checkout")
    laws = load_laws(REPO / LAWS, REPO / PROMOTIONS)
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


def rb_sheet_facts(keep: Path) -> dict[str, Any]:
    """§2.4: R-PG-03's ``table`` step, then the fixed call on its edited table, each held."""
    sys.path.insert(0, str(REPO / "experiments" / "R-PG-03"))
    import sheet_check  # type: ignore[import-not-found]  # R-PG-03's, unedited

    edited, facts = sheet_check.table_facts(REPO)
    if facts["edited_sha256"] != EDITED_TABLE_SHA256:
        raise RefusedError("R-PG-03's table step did not make 0573ef04…")
    with tempfile.TemporaryDirectory() as work:
        table = Path(work) / "parts_sheet.md"
        table.write_bytes(edited)
        out = Path(work) / "sources.json"
        env = {**os.environ, "PYTHONPATH": str(REPO / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        argv = sheet_check.converter_argv(REPO, table, out, keep)
        done = subprocess.run(argv, capture_output=True, text=True, check=False, env=env)
        if done.returncode != 0 or not out.is_file():
            raise RefusedError(f"the fixed call refused (exit {done.returncode})")
        sheet = out.read_bytes()
    found: dict[str, Any] = {
        "table_step": {
            "table_sha256": facts["table_sha256"],
            "edited_sha256": facts["edited_sha256"],
            "edited_bytes": facts["edited_bytes"],
            "word_level_changes": facts["word_level_changes"],
        },
        "keep_values_from_sha256": sha256(keep.read_bytes()),
        "sources_sha256": sha256(sheet),
        "sources_bytes": len(sheet),
    }
    if not found["sources_sha256"].startswith(SOURCES_PREFIX) or len(sheet) != SOURCES_BYTES:
        raise RefusedError("the fixed call did not write 2efbb6a8…, 40,095 bytes")
    return found


def diff_stat(g: str) -> dict[str, str]:
    """§3.2: ``git diff --stat`` from R-PG-02's run commit to ``g`` over the gate's paths."""
    base = git("rev-parse", f"{RPG02_RUN}^{{commit}}")
    stat = (
        git(
            "-c",
            "core.quotepath=off",
            "diff",
            "--no-renames",
            "--stat=100",
            "--stat-name-width=60",
            "--stat-graph-width=30",
            base,
            g,
            "--",
            *DIFF_PATHS,
            raw=True,
        )
        .decode()
        .rstrip("\n")
    )
    return {"from": base, "to": g, "stat": stat, "summary": stat.splitlines()[-1].strip()}


def facts(g: str) -> dict[str, Any]:
    """Every fact the freeze fills, read at ``G``."""
    g = git("rev-parse", f"{g}^{{commit}}")
    hold_checkout(g)
    digests = {}
    for prefix, path in DIGEST_FILES.items():
        full = sha256(git("cat-file", "blob", f"{g}:{path}", raw=True))
        if not full.startswith(prefix):
            raise RefusedError(f"{path} at G is not {prefix}…")
        digests[prefix] = full
    rb = rb_sheet_facts(REPO / DIGEST_FILES["bc1e5ec1"])
    if rb["keep_values_from_sha256"] != digests["bc1e5ec1"]:
        raise RefusedError("R-PG-02's sources.json changed under the call")
    if rb["table_step"]["table_sha256"] != digests["29f9568c"]:
        raise RefusedError("R-PG-03's table step read another table")
    digests[EDITED_TABLE_SHA256[:8]] = EDITED_TABLE_SHA256
    digests[SOURCES_PREFIX] = rb["sources_sha256"]
    return {
        "G": g,
        "gate_tree": git("rev-parse", f"{g}:{GATE_TREE}"),
        "inject_tree": git("rev-parse", f"{g}:{INJECT_TREE}"),
        "bounds": {p: blob_facts(g, p) for p in BOUNDS},
        "laws_table": blob_facts(g, LAWS),
        "promotions": blob_facts(g, PROMOTIONS),
        "spelling_blob": git("rev-parse", f"{g}:{SPELLING}"),
        "converter_blob": git("rev-parse", f"{g}:{CONVERTER}"),
        **catalogue_facts(),
        "diff": diff_stat(g),
        "rb_sheet": rb,
        "digests": digests,
    }


# ------------------------------------------------------------------ the filled texts


def _states(found: dict[str, Any]) -> str:
    parts = [f"{n} `{state}`" for state, n in found["law_states"].items()]
    return ", ".join(parts)


def fill_texts(found: dict[str, Any], date: str) -> list[tuple[str, str]]:
    """Each (draft text, filled text) pair; every draft text must occur exactly once."""
    g, d, rb = found["G"], found["digests"], found["rb_sheet"]
    b = found["bounds"]
    rows = [
        ("`G`, the commit", f"`{g}`"),
        ("`src/physgate/gate/` tree", f"`{found['gate_tree']}`"),
        *((f"`{p}` blob; sha256", f"`{b[p]['blob']}`; `{b[p]['sha256']}`") for p in BOUNDS),
        (
            f"`{LAWS}` blob; sha256",
            f"`{found['laws_table']['blob']}`; `{found['laws_table']['sha256']}`",
        ),
        (
            f"`{PROMOTIONS}` blob; sha256",
            f"`{found['promotions']['blob']}`; `{found['promotions']['sha256']}`",
        ),
        ("Laws, and their states", f"{found['laws']}: {_states(found)}"),
        (f"`{SPELLING}` blob", f"`{found['spelling_blob']}`"),
        (
            "Catalogue digest, as the gate stamps it "
            "(`catalogue_digest` with the law table at `G`)",
            f"`{found['catalogue_digest_with_laws']}`",
        ),
        (
            "Catalogue digest alone (`catalogue_alone_digest`), beside",
            f"`{found['catalogue_digest_alone']}`",
        ),
        (
            "`len(QUANTITIES)`; suffixes; qualifiers",
            f"{found['quantities']}; {found['suffixes']}; {found['qualifiers']}",
        ),
        (f"`{INJECT_TREE}/` tree", f"`{found['inject_tree']}`"),
        (f"`{CONVERTER}` blob", f"`{found['converter_blob']}`"),
    ]
    table = "\n".join(f"| {k} | {v} |" for k, v in rows)
    diff = found["diff"]
    changes = rb["table_step"]["word_level_changes"]
    return [
        (
            "**Status:** frozen as soon as this text was final, on [FILL AT FREEZE: the freeze "
            "commit's UTC\ndate]. No date was set in advance.",
            f"**Status:** frozen as soon as this text was final, on {date}, the freeze commit's "
            "UTC\ndate. No date was set in advance.",
        ),
        (
            "  [FILL AT FREEZE: a script's check that each of the four sections occurs exactly "
            "once in this\n  file, byte for byte.]",
            "  Checked by script at the freeze (`freeze/freeze_fills.py`, against "
            "`sheet_inputs.md`): each of the\n  four sections occurs exactly once in this file, "
            "byte for byte ({SPANS} times).",
        ),
        (
            "R-PG-03's `rules.md` (eight rules), byte for byte;",
            f"R-PG-03's `rules.md` (eight rules; sha256\n  `{d['e89bdfbf']}`), byte for byte;",
        ),
        (
            "diff of exactly one change). The call is then run on it, and a different output "
            "refuses. Every\n  digest above is pinned [FILL AT FREEZE].",
            "diff of exactly one change). The call is then run on it, and a different output "
            "refuses. Every\n  digest above is pinned, in full. At the freeze, by script at "
            f"`G` (`freeze/freeze_fills.py`): the\n  `table` step made the edited table at "
            f"`{rb['table_step']['edited_sha256']}`\n  ({rb['table_step']['edited_bytes']:,} "
            f"bytes; word-level changes {json.dumps(changes)}); the fixed call on it, with\n"
            f"  R-PG-02's `sources.json` at `{rb['keep_values_from_sha256']}`, wrote\n"
            f"  `{rb['sources_sha256']}`, {rb['sources_bytes']:,} bytes.",
        ),
        (
            "Every item below is [FILL AT FREEZE], read by script at `G`. The anchor and the "
            "pass refuse any\nother value.",
            "Every item below was read by script at `G` in the freeze commit "
            "(`freeze/freeze_fills.py`;\nthe values follow the list). The anchor and the pass "
            "refuse any other value.",
        ),
        (
            "- the converter `scripts/parts_sheet_sources.py`: git blob.\n",
            "- the converter `scripts/parts_sheet_sources.py`: git blob.\n\n"
            f"**At `G`:**\n\n| Item | Value |\n|---|---|\n{table}\n",
        ),
        (
            "Refilled by\n`git diff --stat` at `G` [FILL AT FREEZE].",
            f"Refilled by\n`git diff --stat` at `G`, by script at the freeze: {diff['summary']} "
            "(the listing follows\nthe list below).",
        ),
        (
            "- **Changes that cannot:** the law table (ARCH-084) and the timing check. Both are "
            "warn-only at\n  `G`, and `warn` is never a catch or a twin failure.\n",
            "- **Changes that cannot:** the law table (ARCH-084) and the timing check. Both are "
            "warn-only at\n  `G`, and `warn` is never a catch or a twin failure.\n\n"
            f"`git diff --no-renames --stat {diff['from']} {diff['to']} -- "
            + " ".join(f"'{p}'" if "*" in p else p for p in DIFF_PATHS)
            + f"`:\n\n```\n{diff['stat']}\n```\n",
        ),
    ]


def _sections(extract: bytes) -> list[bytes]:
    """The extract's four sections, each as the bytes that must occur in CRITERIA.md."""
    text = extract.decode("utf-8")
    lines = text.split("\n")
    starts = []
    for head, _keep in SECTION_HEADS:
        where = [i for i, line in enumerate(lines) if line == head]
        if len(where) != 1:
            raise RefusedError(f"the extract's heading {head!r} is not on exactly one line")
        starts.append(where[0])
    if starts != sorted(starts):
        raise RefusedError("the extract's sections are not in their order")
    out = []
    for k, ((_head, keep), start) in enumerate(zip(SECTION_HEADS, starts, strict=True)):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        body = lines[start:end] if keep else lines[start + 1 : end]
        out.append("\n".join(body).strip("\n").encode("utf-8"))
    return out


def span_counts(criteria: bytes) -> list[int]:
    """How often each of the extract's four sections occurs in ``criteria``, byte for byte."""
    extract = EXTRACT.read_bytes()
    if sha256(extract) != EXTRACT_SHA256:
        raise RefusedError("sheet_inputs.md is not 9e10b1bc…")
    return [criteria.count(section) for section in _sections(extract)]


SHORT = re.compile(r"\b([0-9a-f]{8})…")


def residue(text: str) -> list[str]:
    """What must not be left in the frozen text."""
    left = []
    if "FILL AT FREEZE" in text or "[FILL" in text:
        left.append("a fill marker")
    if SHORT.search(text):
        left.append("a shortened digest")
    if "Draft only" in text or "DRAFT r5" in text:
        left.append("the draft's note or its draft-only section")
    return left


def fill(found: dict[str, Any], draft: str, date: str) -> str:
    """The frozen text: the draft with every fill made and the draft's own parts removed."""
    if not re.fullmatch(r"[1-9]\d?\.(?:[1-9]|1[0-2])\.20\d\d", date):
        raise RefusedError("the date is not D.M.YYYY")
    text = draft
    # The drafting note under the title, and the draft-only section at the end.
    note = re.compile(r"\A(# [^\n]*\n\n)(?:> [^\n]*\n|>\n)+\n")
    if len(note.findall(text)) != 1:
        raise RefusedError("the drafting note is not where it should be")
    text = note.sub(r"\1", text, count=1)
    tail = "\n---\n\n## Draft only (removed at the freeze)"
    if text.count(tail) != 1:
        raise RefusedError("the draft-only section is not where it should be")
    text = text[: text.index(tail)].rstrip("\n") + "\n"
    for old, new in fill_texts(found, date):
        if text.count(old) != 1:
            raise RefusedError(f"a fill's draft text occurs {text.count(old)} times: {old[:60]!r}")
        text = text.replace(old, new)

    def full(m: re.Match[str]) -> str:
        prefix = m.group(1)
        if prefix not in found["digests"]:
            raise RefusedError(f"no file at G gives the shortened digest {prefix}…")
        return str(found["digests"][prefix])

    text = SHORT.sub(full, text)
    counts = span_counts(text.encode("utf-8"))
    text = text.replace("{SPANS}", ", ".join(str(c) for c in counts[:-1]) + f" and {counts[-1]}")
    counts = span_counts(text.encode("utf-8"))
    if counts != [1, 1, 1, 1]:
        raise RefusedError(f"the span check does not hold: {counts}")
    left = residue(text)
    if left:
        raise RefusedError(f"left in the text: {', '.join(left)}")
    return text


def added_date() -> str:
    """The UTC date, D.M.YYYY, of the commit that added CRITERIA.md."""
    out = git(
        "log",
        "--diff-filter=A",
        "--format=%cd",
        "--date=format-local:%d.%m.%Y",
        "--",
        str(CRITERIA.relative_to(REPO)),
        raw=True,
    )
    dates = out.decode().split()
    if len(dates) != 1:
        raise RefusedError("CRITERIA.md was not added by exactly one commit")
    day, month, year = dates[0].split(".")
    return f"{int(day)}.{int(month)}.{year}"


def verify(found: dict[str, Any]) -> dict[str, Any]:
    """The committed text against a fresh reading at ``G``."""
    text = CRITERIA.read_text(encoding="utf-8")
    date = added_date()
    counts = span_counts(text.encode("utf-8"))
    spans = ", ".join(str(c) for c in counts[:-1]) + f" and {counts[-1]}"
    missing = []
    for _old, new in fill_texts(found, date):
        if text.count(new.replace("{SPANS}", spans)) != 1:
            missing.append(new[:60])
    for full in found["digests"].values():
        if full not in text:
            missing.append(full)
    return {
        "date": date,
        "span_counts": counts,
        "fills_not_found_once": missing,
        "left": residue(text),
        "holds": counts == [1, 1, 1, 1] and not missing and not residue(text),
    }


def main(argv: list[str] | None = None) -> int:
    """One subcommand; exit 0 only if it holds."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("facts", "fill", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--g", required=True)
        if name == "fill":
            p.add_argument("--draft", type=Path, required=True)
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--date", required=True)
    args = parser.parse_args(argv)
    os.environ["TZ"] = "UTC"
    try:
        found = facts(args.g)
        if args.cmd == "facts":
            print(json.dumps(found, indent=1, sort_keys=True))
            return 0
        if args.cmd == "fill":
            text = fill(found, args.draft.read_text(encoding="utf-8"), args.date)
            args.out.write_text(text, encoding="utf-8")
            print(json.dumps({"written": args.out.name, "sha256": sha256(text.encode())}))
            return 0
        result = verify(found)
    except RefusedError as exc:
        print(json.dumps({"refused": str(exc)}))
        return 1
    print(json.dumps(result, indent=1, sort_keys=True))
    return 0 if result["holds"] else 1


if __name__ == "__main__":
    sys.exit(main())
