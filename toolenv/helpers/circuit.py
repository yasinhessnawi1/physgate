"""KiCad's rules check and exports of a schematic, as the tool's own report, counted and bounded.

A module's script names its schematic (``.kicad_sch``, written by hand or generated) and gets:

- :func:`rules_check`: KiCad's electrical rules check run over the schematic, its JSON report
  written to ``<module>/exports/<name>.erc.json``, and an answer that carries the program's exit
  code as the number it was, the findings counted by severity and by type, and each finding's
  type, severity and texts, cut to a bound; the report itself is the evidence;
- :func:`exports`: the netlist (``<name>.net``, KiCad's S-expression) and the parts list
  (``<name>.csv``, a fixed list of fields), each by name, size and sha256; and a PDF of the
  schematic for the session's own reading, written into the session's temporary directory and
  never into the module: a reviewer is not shown a PDF's text, so a role commits none.

A file of an earlier call is taken away before the program runs, so what an answer names was
written by this call; where the program wrote nothing the helper refuses.

The program is given a copy of the schematic alone, in a folder made new for the call and
removed after it: a project file beside the schematic, which would set the rules' severities,
is never read, so every report is made with the release's own rules, and the commit check that
regenerates the exports from the committed schematic (``python circuit.py regenerate --``) gets
the same bytes. A schematic that draws on a sub-sheet is refused: one sheet per schematic. The
schematic is read as one s-expression to find its sheet symbols (:func:`sheet_symbols`), the
same way in a session and at commit; a file that cannot be read that way is refused too. The
program's printed output is never read or held.

The report's one date and the netlist's one date are set to a fixed time and the netlist's
source to the schematic's path in the module, so one platform repeats a text export's bytes.
Nothing here says whether a schematic is good: no field judges, no limit is taken, and a finding
is reported as KiCad words it. Whether a finding matters is the reviewer's to say.

``kicad-cli`` is found on the search path a session is given. This file runs on the tool
environment's interpreter, needs the standard library only, and imports nothing of the harness.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from result_file import SCHEMA, HelperRefusedError, checked, quantity  # noqa: E402

#: A name the exports are written under: as a part's name.
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
#: The module's folder the exports are written into.
EXPORTS = "exports"
#: The program, found on the session's search path.
PROGRAM = "kicad-cli"
#: The time the reports' dates are set to.
FIXED_DATE = "2000-01-01T00:00:00"
#: The prefix of the folder made new for each call's PDF, in the temporary directory.
PDF_FOLDER_PREFIX = "circuit-"
#: How long one run of the program may take.
TIMEOUT_S = 600
#: The most of a report that is read, and of a text kept from it.
MAX_REPORT_BYTES = 2_000_000
MAX_TEXT = 200
#: The most findings an answer lists one by one; the counts are over all of them.
MAX_FINDINGS = 1000
#: The parts list's fields, as KiCad names them, and the header each is given.
PARTS_FIELDS = ("Reference", "Value", "Footprint", "${QUANTITY}", "${DNP}")
PARTS_LABELS = ("Reference", "Value", "Footprint", "Quantity", "DNP")
#: What the parts of one line share: a part that is not fitted has a line apart from fitted ones.
PARTS_GROUPED_BY = ("Value", "Footprint", "${DNP}")

#: The one date of a report, and the netlist's date and source, each as the group replaced.
_DATE_JSON = re.compile(rb'^\s*"date"\s*:\s*("[^"\n]*")', re.MULTILINE)
_DATE_NET = re.compile(rb'\(date ("[^"\n]*")\)')
_SOURCE_NET = re.compile(rb'\(source ("[^"\n]*")\)')
#: One token of a schematic's s-expression: a run of space, a parenthesis, a string in double
#: quotes (a backslash escapes the byte after it), or a word of printable ASCII that ends at a
#: space, a parenthesis or a quote. Any other byte outside a string matches the last
#: alternative alone, and the file is not read: a control byte, a byte past ASCII, an unclosed
#: string, and ``#``, which a reader might take for a comment, among them.
_TOKEN = re.compile(rb'(\s+)|(\()|(\))|("(?:[^"\\]|\\.)*")|([!$-\'*-~]+)|(.)', re.DOTALL)
#: The word that heads a sheet symbol: the schematic draws on a sub-sheet, another file.
_SHEET = b"sheet"
#: The exit code ``regenerate`` ends with when the schematic draws on a sub-sheet.
SUB_SHEET_EXIT = 3


class SubSheetRefusedError(HelperRefusedError):
    """The schematic draws on a sub-sheet; the helper works on one sheet per schematic."""


#: The groups of :data:`_TOKEN`, by what each matched.
_SPACE, _OPEN, _CLOSE, _STRING, _WORD, _OTHER = range(1, 7)
#: Why a file is not read as a schematic.
UNREADABLE = (
    "the schematic is not one s-expression as KiCad writes one (lists in parentheses that all "
    "close, strings in double quotes, words of printable ASCII, and nothing after the outermost "
    "list); it is not checked or exported"
)


def sheet_symbols(body: bytes) -> int:
    """How many lists of the schematic's one s-expression are headed by the word ``sheet``.

    Read as tokens (:data:`_TOKEN`), so a sheet symbol is found however it is spaced:
    ``(sheet (at``, ``(sheet(at`` and ``(sheet"`` alike, the word in any case or in quotes;
    the same words inside a string, or as the start of a longer word (``sheet_instances``),
    head nothing. The session's calls and the commit check's ``regenerate`` read a schematic
    this one way, so an honest one is exported and regenerated alike.

    Raises:
        HelperRefusedError: the file is not one s-expression read that way (:data:`UNREADABLE`).
    """
    depth = heads = lists = previous = 0
    for token in _TOKEN.finditer(body):
        kind = token.lastindex
        if kind == _SPACE:
            continue
        # Outside every list only the one outermost list may open, and nothing after it.
        if kind == _OTHER or (not depth and (kind != _OPEN or lists)):
            raise HelperRefusedError(UNREADABLE)
        if previous == _OPEN and kind in (_STRING, _WORD):
            word = token.group()[1:-1] if kind == _STRING else token.group()
            if word.lower() == _SHEET:
                heads += 1
        if not depth:
            lists += 1
        depth += 1 if kind == _OPEN else -1 if kind == _CLOSE else 0
        previous = kind
    if depth or not lists:
        raise HelperRefusedError(UNREADABLE)
    return heads


def _name(name: str) -> str:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise HelperRefusedError(
            "an export's name is lower-case letters, digits, - and _, at most 64 characters"
        )
    return name


def _places(schematic: str | os.PathLike[str], module: str | os.PathLike[str]) -> tuple[str, str]:
    # Absolute: the program runs in the copy's folder, where a relative path leads elsewhere.
    path, folder = os.path.abspath(schematic), os.path.abspath(module)
    if not path.endswith(".kicad_sch") or not os.path.isfile(path):
        raise HelperRefusedError("a schematic is an existing file named <something>.kicad_sch")
    if not os.path.isdir(folder):
        raise HelperRefusedError("the module is an existing folder")
    with open(path, "rb") as handle:
        if sheet_symbols(handle.read()):
            raise SubSheetRefusedError(
                "the schematic draws on a sub-sheet; one sheet per schematic is checked and "
                "exported: draw the circuit in one sheet"
            )
    os.makedirs(os.path.join(folder, EXPORTS), exist_ok=True)
    return path, folder


def _alone(path: str) -> str:
    """A copy of the schematic alone, in a folder made new for this call: the copy's path."""
    folder = tempfile.mkdtemp(prefix="circuit-copy-")
    copy = os.path.join(folder, os.path.basename(path))
    shutil.copyfile(path, copy)
    return copy


def _cleared(*files: str) -> None:
    """Take away what an earlier call left where this one writes; a link goes, not its target.

    The program writes nothing for a schematic it cannot load, and an earlier call's file would
    then be read as this one's.
    """
    for file in files:
        try:
            os.unlink(file)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise HelperRefusedError(
                f"{os.path.basename(file)} in the way of a new export cannot be removed: "
                f"{exc.strerror}"
            ) from None


def _program() -> str:
    found = shutil.which(PROGRAM)
    if found is None:
        raise HelperRefusedError(f"{PROGRAM} is not on the search path")
    return found


def _run(argv: list[str], cwd: str) -> int:
    # What the program prints is never read, so none of it is held: its files are the answer.
    done = subprocess.run(  # noqa: S603 - the pinned program, with arguments built here
        argv,
        cwd=cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=TIMEOUT_S,
        check=False,
    )
    return done.returncode


def version() -> str:
    """The program's own version, as it prints it."""
    done = subprocess.run(  # noqa: S603 - the pinned program, asked its version
        [_program(), "--version"], capture_output=True, text=True, timeout=60, check=False
    )
    return done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""


def file_entry(path: str, name: str) -> dict[str, Any]:
    """A written file as a result names it: its name in the module, its size and its sha256."""
    with open(path, "rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return {"file": name, "size": quantity(os.path.getsize(path), "byte"), "sha256": digest}


def _fixed(path: str, pattern: re.Pattern[bytes], replacement: bytes) -> None:
    """Put ``replacement`` in place of the first match of ``pattern``'s last group in ``path``."""
    with open(path, "rb") as handle:
        body = handle.read()
    found = pattern.search(body)
    if found is not None:
        start, end = found.span(found.lastindex or 0)
        body = body[:start] + replacement + body[end:]
    with open(path, "wb") as handle:
        handle.write(body)


def _cut(text: Any) -> str:  # noqa: ANN401 - a field of the tool's report
    return "".join(ch if ch.isprintable() else " " for ch in str(text))[:MAX_TEXT]


def _sheet_findings(sheet: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """A sheet's findings, read by their shape: each list of objects with a severity and a type.

    Not by the key the tool files them under, which is a judgement's word this helper does not
    write (``result_file.JUDGEMENT_WORDS``).
    """
    return [
        item
        for value in sheet.values()
        if isinstance(value, list)
        for item in value
        if isinstance(item, Mapping) and "severity" in item and "type" in item
    ]


def findings_of(report: Mapping[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The counts by severity and by type, and the findings listed, of a parsed report."""
    by_severity: dict[str, int] = {}
    by_type: dict[str, int] = {}
    listed: list[dict[str, Any]] = []
    total = 0
    for sheet in report.get("sheets", []) or []:
        if not isinstance(sheet, Mapping):
            continue
        for found in _sheet_findings(sheet):
            total += 1
            severity, kind = _cut(found.get("severity", "")), _cut(found.get("type", ""))
            by_severity[severity] = by_severity.get(severity, 0) + 1
            by_type[kind] = by_type.get(kind, 0) + 1
            if len(listed) < MAX_FINDINGS:
                items = found.get("items", []) or []
                listed.append(
                    {
                        "sheet": _cut(sheet.get("path", "")),
                        "type": kind,
                        "severity": severity,
                        "description": _cut(found.get("description", "")),
                        "items": [
                            _cut(item.get("description", ""))
                            for item in items[:16]
                            if isinstance(item, Mapping)
                        ],
                    }
                )
    counts = {
        "total": quantity(total, "1"),
        "listed": quantity(len(listed), "1"),
        "by_severity": {key: quantity(n, "1") for key, n in sorted(by_severity.items())},
        "by_type": {key: quantity(n, "1") for key, n in sorted(by_type.items())},
    }
    return counts, listed


def rules_check(
    schematic: str | os.PathLike[str], module: str | os.PathLike[str], name: str
) -> dict[str, Any]:
    """Run the rules check on ``schematic``, its report to ``<module>/exports/<name>.erc.json``.

    Raises:
        HelperRefusedError: the name, the schematic or the module is not one, the program is
            not on the search path, or it wrote no report a JSON reader can read.
    """
    path, folder = _places(schematic, module)
    report = os.path.join(folder, EXPORTS, f"{_name(name)}.erc.json")
    argv = [_program(), "sch", "erc", "--format", "json", "--severity-all"]
    _cleared(report)
    copy = _alone(path)
    try:
        code = _run([*argv, "--exit-code-violations", "-o", report, copy], os.path.dirname(copy))
    finally:
        shutil.rmtree(os.path.dirname(copy), ignore_errors=True)
    if not os.path.isfile(report) or os.path.getsize(report) > MAX_REPORT_BYTES:
        raise HelperRefusedError(
            f"the rules check wrote no report, or one past the bound; its exit code was {code}"
        )
    _fixed(report, _DATE_JSON, json.dumps(FIXED_DATE).encode())
    try:
        with open(report, encoding="utf-8") as handle:
            parsed = json.load(handle)
    except (ValueError, RecursionError):
        raise HelperRefusedError("the rules check's report is not JSON text") from None
    if not isinstance(parsed, Mapping):
        raise HelperRefusedError("the rules check's report is not a JSON object")
    counts, listed = findings_of(parsed)
    return checked(
        {
            "schema": SCHEMA,
            "kind": "rules_check",
            "schematic": os.path.relpath(path, folder),
            "report": file_entry(report, os.path.relpath(report, folder)),
            "exit_code": code,
            "counts": counts,
            "findings": listed,
            "tool": {PROGRAM: version(), "report_version": _cut(parsed.get("kicad_version", ""))},
        }
    )


def exports(
    schematic: str | os.PathLike[str], module: str | os.PathLike[str], name: str
) -> dict[str, Any]:
    """Write ``<module>/exports/<name>.net`` and ``.csv`` from ``schematic``, and a PDF of it.

    The PDF goes into a folder made new for the call in the session's temporary directory
    (``<temp>/circuit-<random>/<name>.pdf``), named in the answer by its full path, size and
    sha256.

    Raises:
        HelperRefusedError: the name, the schematic or the module is not one, the program is
            not on the search path, or an export was not written.
    """
    path, folder = _places(schematic, module)
    codes, written, pdf = _written(path, folder, name, PDF_FOLDER_PREFIX)
    return checked(
        {
            "schema": SCHEMA,
            "kind": "ecad_exports",
            "schematic": os.path.relpath(path, folder),
            "exports": [file_entry(file, os.path.relpath(file, folder)) for file in written],
            "pdf": None if pdf is None else file_entry(pdf, pdf),
            "exit_codes": codes,
            "tool": {PROGRAM: version()},
        }
    )


def _written(
    path: str, folder: str, name: str, pdf_prefix: str | None
) -> tuple[dict[str, int], list[str], str | None]:
    """The netlist and the parts list of the schematic at ``path``, written, dates and source set.

    With ``pdf_prefix`` a PDF too, in a folder made new under that prefix; the program's exit
    codes, the two files written, and the PDF's path or ``None``.
    """
    stem = os.path.join(folder, EXPORTS, _name(name))
    cli = _program()
    written = [f"{stem}.net", f"{stem}.csv"]
    _cleared(*written)
    copy = _alone(path)
    try:
        codes, pdf = _exported(cli, copy, stem, name, pdf_prefix)
    finally:
        shutil.rmtree(os.path.dirname(copy), ignore_errors=True)
    if not all(os.path.isfile(file) for file in [*written, *([pdf] if pdf else [])]):
        raise HelperRefusedError(f"an export was not written; the program's exit codes: {codes}")
    _fixed(f"{stem}.net", _DATE_NET, json.dumps(FIXED_DATE).encode())
    source = os.path.relpath(path, folder).replace(os.sep, "/")
    _fixed(f"{stem}.net", _SOURCE_NET, json.dumps(source, ensure_ascii=False).encode())
    return codes, written, pdf


def _exported(
    cli: str, path: str, stem: str, name: str, pdf_prefix: str | None
) -> tuple[dict[str, int], str | None]:
    """Run the netlist, the parts list and, with ``pdf_prefix``, the PDF on the copy at ``path``."""
    folder = os.path.dirname(path)
    pdf = None
    if pdf_prefix is not None:
        # A folder made new for this call, never a fixed place a link could already stand at.
        pdf = os.path.join(tempfile.mkdtemp(prefix=pdf_prefix), f"{name}.pdf")
    codes = {
        "netlist": _run(
            [cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", f"{stem}.net", path],
            folder,
        ),
        "parts_list": _run(
            [
                cli,
                "sch",
                "export",
                "bom",
                "--fields",
                ",".join(PARTS_FIELDS),
                "--labels",
                ",".join(PARTS_LABELS),
                "--group-by",
                ",".join(PARTS_GROUPED_BY),
                "--sort-field",
                "Reference",
                "-o",
                f"{stem}.csv",
                path,
            ],
            folder,
        ),  # fmt: skip
    }
    if pdf is not None:
        codes["pdf"] = _run([cli, "sch", "export", "pdf", "-o", pdf, path], folder)
    return codes, pdf


def regenerate(
    schematic: str | os.PathLike[str], module: str | os.PathLike[str], name: str
) -> None:
    """Write the three text exports of ``schematic`` as a session's calls write them.

    No PDF is made and no answer is built: the commit check compares the files.
    """
    rules_check(schematic, module, name)
    path, folder = _places(schematic, module)
    _written(path, folder, name, None)


def main(argv: list[str]) -> int:
    """``regenerate -- <schematic> <module> <name>``: the commit check's call; its exit code.

    The commit check puts the end of the options before the paths, and the call is read only
    in that shape.
    """
    shape = ("regenerate", "--", "schematic", "module", "name")
    if len(argv) != len(shape) or argv[:2] != list(shape[:2]):
        print("usage: circuit.py regenerate -- <schematic> <module> <name>", file=sys.stderr)
        return 2
    try:
        regenerate(argv[2], argv[3], argv[4])
    except SubSheetRefusedError as exc:
        print(exc, file=sys.stderr)
        return SUB_SHEET_EXIT
    except HelperRefusedError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
