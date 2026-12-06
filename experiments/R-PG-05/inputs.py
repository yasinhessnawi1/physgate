"""R-PG-05, CRITERIA.md §2.3 and Appendices A and B: every fixed input of the authoring.

Usage (from the repository root, with ``python -I``)::

    inputs.py build    writes ``authoring/`` beside this script (refuses a file with other bytes)
    inputs.py verify   rebuilds every input in memory and holds the committed files to it

What it makes, each from a frozen file, every source held to the digest the criteria give:

- ``authoring/common/``: R-PG-02's ``architecture.md``, ``format.md``, ``vocabulary.md`` and
  ``risk_row_1.md``, byte for byte (§2.3);
- ``authoring/rules.md``: R-PG-03's, byte for byte (``e89bdfbf…``);
- ``authoring/launch.txt`` and ``authoring/resume.txt``: R-PG-03's, byte for byte (``8b3c9d63…``,
  ``cef9effd…``);
- ``authoring/continue.txt``: Appendix B's continuation, its words read from CRITERIA.md;
- ``authoring/facts_template.txt``: Appendix B's facts template, R-PG-03's words: its head, one
  placeholder line, its tail;
- ``authoring/briefs/<sys>/brief_A.md`` for ``rb``, ``pt``, ``he``, ``wi`` and ``ls``: R-PG-03's
  ``brief_A.md`` (``b10f82e6…``) with Appendix A's substitutions and nothing else. Each old text
  is matched with any run of whitespace read as one, exactly once; every byte outside the matched
  spans is R-PG-03's. ``<SYSTEM>`` is the system's paragraph of §2.2 in quotation marks, read from
  CRITERIA.md;
- ``authoring/briefs/brief_B.md``: R-PG-03's (``db3ecade…``), unchanged, for every system;
- ``authoring/briefs/word_diff.md``: each system's brief against R-PG-03's, word by word;
- ``authoring/INPUTS.sha256``: every file above with its sha256.

Prints digests and counts only.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
OUT = HERE / "authoring"
CRITERIA = HERE / "CRITERIA.md"
RPG02_COMMON = REPO / "experiments" / "R-PG-02" / "fresh-authoring" / "briefs" / "common"
RPG03_AUTHORING = REPO / "experiments" / "R-PG-03" / "authoring"

SYSTEMS = ("rb", "pt", "he", "wi", "ls")
#: R-PG-02's common files (§2.3), by their published digests (its ``BRIEFS.sha256``).
COMMONS = {
    "architecture.md": "e01e87163eedb3ab490ab3934f640306ef9a489eff374b89c0dab10d0de9f4b9",
    "format.md": "edff781039ac7052ed3fa01c1ede661d2ce7c8d64f7ace118f408ae03eb2ea5c",
    "risk_row_1.md": "88ebf436877d2a81f6b10349815f01ba795b0c437614800c19390dbc16d5da09",
    "vocabulary.md": "498ad166a98f3d44c1d72e456d259074c072aa0dbf8f1c69783af6b9bd048a0d",
}
#: R-PG-03's files used byte for byte, by the digests the criteria give in full.
RPG03_FILES = {
    "rules.md": "e89bdfbfeb1c9b0cd70bfea44de4c68c05d3ba5310937139f49524aec114af11",
    "launch.txt": "8b3c9d633bb6f8c938fccce88927b530707777aaf639caefb22998b9105ece66",
    "resume.txt": "cef9effd9c2c88b80ceb0b8dc172321f522d5f2a8ea2d9063b8f569523c714fc",
}
BRIEF_A_SHA256 = "b10f82e64f093a007b14e0623f0cd768e335c03eaf15cf6762a84633e7900651"
BRIEF_B_SHA256 = "db3ecade7b54a17eeb578d6ebe30787bcc567eb5bde05023f8b45c3d2c0d2ff4"

#: Appendix A's rows, their texts as the criteria write them: (where, R-PG-03's, this
#: experiment's by system). A system not named keeps R-PG-03's text. ``<SYSTEM>`` is filled from
#: §2.2. An old or new text of the edge bullet holds " ... ", which keeps what lies between.
OTHERS = ("pt", "he", "wi", "ls")
APPENDIX_A: tuple[tuple[str, str, dict[str, str]], ...] = (
    (
        "brief_A, reading list item 5",
        "`parts_sheet.md`: the robot's parts with their datasheet numbers, each with its URL and "
        "date.",
        dict.fromkeys(
            OTHERS,
            "`parts_sheet.md`: the design's parts with their datasheet numbers, each with its URL "
            "and date, and the design's givens.",
        ),
    ),
    (
        'brief_A, "What to write" item 1, first sentence',
        "**1. `base.json`: a stand-in design of the self-balancing robot on the parts sheet** "
        "(the Pololu Balboa 32U4 kit as the sheet lists it).",
        dict.fromkeys(
            OTHERS,
            "**1. `base.json`: a stand-in design of the system below, on the parts sheet** (its "
            "parts and its givens as the sheet lists them): <SYSTEM>",
        ),
    ),
    (
        "brief_A, the node bullet",
        "About 15 to 30 nodes, in all four domains: the mechanical structure that carries the "
        "parts (with the masses, positions and forces on it), the electrical parts and the supply "
        "they draw from, the control loop, and the firmware that runs it.",
        {
            "wi": "About 15 to 30 nodes, in its two domains: the mechanical structure that "
            "carries the parts (with the masses, positions and forces on it), and the electrical "
            "parts and the supply they draw from.",
            "he": "About 15 to 30 nodes, in all four domains: the structure that carries the "
            "parts and the heat path through it (the heat lost through the walls at the set "
            "temperature, the enclosure's heat capacity, the warm-up time, and the element's "
            "surface temperature), the electrical parts and the supply they draw from, the "
            "control loop, and the firmware that runs it.",
        },
    ),
    (
        "brief_A, the edge bullet",
        "a motor constrains the supply it draws from and the structure that carries it; a sensor "
        "constrains the loop that reads it; the loop constrains the firmware that runs it; and so "
        "on. ... at least ten distinct pairs of nodes in different domains joined by an edge.",
        {
            "wi": "a motor constrains the supply it draws from and the structure that carries it; "
            "a driver constrains the motor it switches and the battery it draws from; the drum "
            "constrains the frame that carries it; and so on. ... at least six distinct pairs of "
            "nodes in different domains joined by an edge."
        },
    ),
    (
        "brief_A, the revisions bullet",
        "spread across all four domains and all kinds of node",
        {"wi": "spread across both domains and all kinds of node"},
    ),
    (
        'brief_A, "How to work" (all five)',
        "Write `base.json` first and read it back once, whole. Then the revisions, one file each. "
        "When all twenty exist, write `done.md` with one line per revision: its id and its "
        "summary. Then stop.",
        dict.fromkeys(
            SYSTEMS,
            "Write `base.json` first and read it back once, whole. Then stop, and write no "
            "revision yet: the base is checked first, and a later message tells you what to do "
            "next. When that message asks for the revisions, write them one file each. When all "
            "twenty exist, write `done.md` with one line per revision: its id and its summary. "
            "Then stop.",
        ),
    ),
)
ELLIPSIS = " ... "
#: Appendix B's facts template's placeholder line, as the criteria write it.
PLACEHOLDER = "`<one line per fact: the check, the node, the quantity, the message>`"


class RefusedError(Exception):
    """A source is not at its digest, or a text is not where the criteria put it."""


def sha256_bytes(data: bytes) -> str:
    """The sha256 of ``data``, in hex."""
    return hashlib.sha256(data).hexdigest()


def held(path: Path, digest: str) -> bytes:
    """A file's bytes, held to its digest.

    Raises:
        RefusedError: the file's sha256 is not ``digest``.
    """
    data = path.read_bytes()
    if sha256_bytes(data) != digest:
        raise RefusedError(f"{path.name} is not at {digest[:8]}…")
    return data


def normalised(text: str) -> str:
    """``text`` with every run of whitespace read as one space."""
    return " ".join(text.split())


# ---------------------------------------------------------------- the criteria's words


def criteria_text(criteria: Path = CRITERIA) -> str:
    """CRITERIA.md as text."""
    return criteria.read_text()


def section(text: str, start: str, end: str) -> str:
    """The text from the line ``start`` up to the line ``end``.

    Raises:
        RefusedError: either heading is not in the text once.
    """
    for head in (start, end):
        if text.count("\n" + head + "\n") != 1:
            raise RefusedError(f"the heading {head!r} is not in the criteria once")
    a = text.index("\n" + start + "\n")
    b = text.index("\n" + end + "\n", a)
    return text[a:b]


def appendix_a(text: str) -> str:
    """Appendix A, whitespace normalised."""
    return normalised(
        section(
            text,
            "## Appendix A. The briefs' substitutions (the only changes to R-PG-03's briefs)",
            "## Appendix B. The fixed messages",
        )
    )


def system_paragraph(text: str, system: str) -> str:
    """The system's words of §2.2, in their quotation marks, as one line.

    Raises:
        RefusedError: the system's quoted paragraph is not in §2.2 once.
    """
    words = normalised(
        section(
            text,
            "### 2.2 The five systems, fixed now",
            "### 2.3 Who authors, what they see, and how they run",
        )
    )
    found = re.findall(rf"\*\*[^*]*\(`{system}`\)[^*]*\*\* (\"[^\"]+\")", words)
    if len(found) != 1:
        raise RefusedError(f"§2.2 does not give {system}'s paragraph in quotation marks once")
    paragraph: str = found[0]
    return paragraph


def blockquote_after(text: str, lead: str) -> list[str]:
    """The lines of the first block quote after the line that starts with ``lead``.

    Raises:
        RefusedError: no such line, or no block quote after it.
    """
    lines = text.split("\n")
    starts = [i for i, line in enumerate(lines) if line.lstrip().startswith(lead)]
    if len(starts) != 1:
        raise RefusedError(f"the criteria do not hold one line starting {lead!r}")
    out: list[str] = []
    for line in lines[starts[0] + 1 :]:
        s = line.strip()
        if s.startswith(">"):
            out.append(s[1:].strip())
        elif out:
            break
    if not out:
        raise RefusedError(f"no block quote follows {lead!r}")
    return out


def continuation(text: str) -> bytes:
    """Appendix B's continuation, one line, from the criteria's words."""
    words = blockquote_after(text, "- **The continuation**")
    return (normalised(" ".join(words)) + "\n").encode()


def rpg03_template() -> tuple[str, str]:
    """R-PG-03's template head and tail, read from its frozen script's source (never imported)."""
    import ast

    tree = ast.parse((REPO / "experiments" / "R-PG-03" / "rules_check.py").read_text())
    found: dict[str, str] = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in ("TEMPLATE_HEAD", "TEMPLATE_TAIL")
        ):
            found[node.targets[0].id] = ast.literal_eval(node.value)
    return found["TEMPLATE_HEAD"], found["TEMPLATE_TAIL"]


def facts_template(text: str) -> bytes:
    """Appendix B's facts template: R-PG-03's head, the placeholder line, R-PG-03's tail.

    Raises:
        RefusedError: the criteria's words are not R-PG-03's, or the placeholder is not there.
    """
    words = blockquote_after(text, "- **The facts template**")
    head, tail = rpg03_template()
    if words[0] != head or words[1] != PLACEHOLDER:
        raise RefusedError("the criteria's template does not open with R-PG-03's head and the line")
    if normalised(" ".join(words[2:])) != normalised(tail):
        raise RefusedError("the criteria's template does not close with R-PG-03's tail")
    return f"{head}\n{PLACEHOLDER}\n{tail}\n".encode()


# ---------------------------------------------------------------- the briefs


def substitutions(text: str, system: str) -> list[tuple[str, str]]:
    """The (old, new) pairs Appendix A gives one system; each part of an elided text is its own.

    ``<SYSTEM>`` is filled from §2.2.

    Raises:
        RefusedError: a text of the table is not in the criteria's Appendix A.
    """
    appendix = appendix_a(text)
    pairs: list[tuple[str, str]] = []
    for where, old, by_system in APPENDIX_A:
        for t in (old, *by_system.values()):
            if t not in appendix:
                raise RefusedError(f"{where}: a text is not in the criteria's Appendix A")
        new = by_system.get(system)
        if new is None:
            continue
        if "<SYSTEM>" in new:
            new = new.replace("<SYSTEM>", system_paragraph(text, system))
        olds, news = old.split(ELLIPSIS), new.split(ELLIPSIS)
        if len(olds) != len(news):
            raise RefusedError(f"{where}: the old and new texts elide differently")
        pairs += [(o.strip(), n.strip()) for o, n in zip(olds, news, strict=True) if o != n]
    return pairs


def substitute(source: str, pairs: list[tuple[str, str]]) -> tuple[str, list[tuple[int, int, str]]]:
    """``source`` with each old text replaced by its new; and each span replaced, with its new.

    Each old text is matched with any run of whitespace in it read as any run of whitespace, and
    must match exactly once. Nothing outside the matched spans changes.

    Raises:
        RefusedError: an old text does not match exactly once, or two spans overlap.
    """
    spans: list[tuple[int, int, str]] = []
    for old, new in pairs:
        pattern = r"\s+".join(re.escape(w) for w in old.split())
        found = list(re.finditer(pattern, source))
        if len(found) != 1:
            raise RefusedError(
                f"an old text matches {len(found)} times in R-PG-03's brief, not once"
            )
        spans.append((found[0].start(), found[0].end(), new))
    spans.sort()
    for (_, end, _), (start, _, _) in zip(spans, spans[1:], strict=False):
        if start < end:
            raise RefusedError("two old texts overlap")
    out, at = [], 0
    for start, end, new in spans:
        out += [source[at:start], new]
        at = end
    out.append(source[at:])
    return "".join(out), spans


def brief_a(text: str, system: str) -> bytes:
    """One system's ``brief_A.md``."""
    source = held(RPG03_AUTHORING / "brief_A.md", BRIEF_A_SHA256).decode()
    made, _ = substitute(source, substitutions(text, system))
    return made.encode()


TOKEN = re.compile(r"\w+|[^\w\s]")


def word_changes(before: str, after: str) -> list[dict[str, Any]]:
    """Every change between two texts read as words and punctuation."""
    a, b = TOKEN.findall(before), TOKEN.findall(after)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append({"kind": tag, "removed": " ".join(a[i1:i2]), "added": " ".join(b[j1:j2])})
    return out


def word_diff(text: str, briefs: dict[str, bytes]) -> bytes:
    """The published word diff: each system's ``brief_A.md`` against R-PG-03's.

    Each replaced span is given word for word, R-PG-03's words then this experiment's, with the
    count of word-level changes beside. Outside the spans the two briefs are byte-identical.
    """
    source = held(RPG03_AUTHORING / "brief_A.md", BRIEF_A_SHA256).decode()
    lines = [
        "# R-PG-05: each system's brief_A.md against R-PG-03's, word by word",
        "",
        f"R-PG-03's `brief_A.md`: sha256 `{BRIEF_A_SHA256}`. Made by `inputs.py` from the",
        "substitutions of CRITERIA.md Appendix A and nothing else. Each replaced span is given",
        "below in R-PG-03's words, then in this experiment's; whitespace is read as one space.",
        "Every byte outside the spans is R-PG-03's. `brief_B.md` is R-PG-03's, unchanged (sha256",
        f"`{BRIEF_B_SHA256}`).",
        "",
    ]
    for system in SYSTEMS:
        made = briefs[system]
        pairs = substitutions(text, system)
        _, spans = substitute(source, pairs)
        changes = word_changes(source, made.decode())
        lines += [
            f"## `{system}`",
            "",
            f"sha256 `{sha256_bytes(made)}`; {len(spans)} spans replaced; {len(changes)} "
            "word-level changes (words and punctuation, by difflib).",
            "",
        ]
        for k, (start, end, new) in enumerate(spans, 1):
            lines.append(f"{k}. R-PG-03's: {normalised(source[start:end])}")
            lines.append(f"   This experiment's: {new}")
        lines.append("")
    return ("\n".join(lines).rstrip("\n") + "\n").encode()


# ---------------------------------------------------------------- every input


def made(criteria: Path = CRITERIA) -> dict[str, bytes]:
    """Every input, by its path under ``authoring/``."""
    text = criteria_text(criteria)
    files: dict[str, bytes] = {}
    for name, digest in COMMONS.items():
        files[f"common/{name}"] = held(RPG02_COMMON / name, digest)
    for name, digest in RPG03_FILES.items():
        files[name] = held(RPG03_AUTHORING / name, digest)
    files["continue.txt"] = continuation(text)
    files["facts_template.txt"] = facts_template(text)
    briefs = {s: brief_a(text, s) for s in SYSTEMS}
    for s, data in briefs.items():
        files[f"briefs/{s}/brief_A.md"] = data
    files["briefs/brief_B.md"] = held(RPG03_AUTHORING / "brief_B.md", BRIEF_B_SHA256)
    files["briefs/word_diff.md"] = word_diff(text, briefs)
    listing = "".join(f"{sha256_bytes(d)}  {p}\n" for p, d in sorted(files.items()))
    files["INPUTS.sha256"] = listing.encode()
    return files


def build(out: Path = OUT) -> dict[str, Any]:
    """Write every input under ``out``; a file already there must hold the same bytes.

    Raises:
        RefusedError: a file there holds other bytes.
    """
    files = made()
    for rel, data in files.items():
        path = out / rel
        if path.exists():
            if path.read_bytes() != data:
                raise RefusedError(f"{rel} exists with other bytes: nothing is written over")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return {"files": len(files), "inputs_sha256": sha256_bytes(files["INPUTS.sha256"])}


def verify(out: Path = OUT) -> dict[str, Any]:
    """Every committed input against a fresh build, and no other file under ``out``."""
    files = made()
    differ = sorted(
        r for r, d in files.items() if not (out / r).is_file() or (out / r).read_bytes() != d
    )
    present = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    extra = sorted(set(present) - set(files))
    return {
        "files": len(files),
        "differ": differ,
        "extra": extra,
        "inputs_sha256": sha256_bytes(files["INPUTS.sha256"]),
        "holds": not differ and not extra,
    }


def main(argv: list[str] | None = None) -> int:
    """``build`` or ``verify``; digests and counts only."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("cmd", choices=("build", "verify"))
    args = parser.parse_args(argv)
    try:
        found = build() if args.cmd == "build" else verify()
    except RefusedError as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps(found, sort_keys=True))
    return 0 if found.get("holds", True) else 1


if __name__ == "__main__":
    sys.exit(main())
