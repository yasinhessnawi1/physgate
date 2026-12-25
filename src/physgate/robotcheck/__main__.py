"""``python -m physgate.robotcheck``: tells what a finished simulation report shows.

It reads one report and writes ``overview.json`` and ``overview.html``. It starts no simulation
and gives no verdict. Exit 0: both are written. Exit 2: refused, with one line on stderr, and
no file is written.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import NoReturn

from physgate.robotcheck.overview import overview
from physgate.robotcheck.page import page
from physgate.robotcheck.report import ReportError, read_report


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ReportError(message)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="python -m physgate.robotcheck",
        description="Tells what a finished robot simulation report shows. It gives no verdict.",
        allow_abbrev=False,
    )
    parser.add_argument("--report", type=Path, required=True, help="the finished report (JSON)")
    parser.add_argument("--out", type=Path, required=True, help="the folder to write into")
    parser.add_argument(
        "--suppose",
        action="append",
        default=[],
        metavar="FACT=OPTION",
        help="count only the ways where this open fact is so; may be given for several facts",
    )
    parser.add_argument("--because", metavar="TEXT", help="the reason for what is supposed")
    return parser


def _supposed(given: list[str]) -> dict[str, str]:
    supposed: dict[str, str] = {}
    for text in given:
        fact, equals, option = text.partition("=")
        if not equals:
            raise ReportError(f"--suppose takes FACT=OPTION, not {text}")
        if fact in supposed:
            raise ReportError(f"--suppose: {fact} is there twice")
        supposed[fact] = option
    return supposed


def _write(folder: Path, files: dict[str, bytes]) -> None:
    """Writes all the files or none, and never over one that is there."""
    written: list[Path] = []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for name in files:
            if (folder / name).exists():
                raise ReportError(f"{name} is there already and is not written over")
        for name, data in files.items():
            with (folder / name).open("xb") as out:
                written.append(folder / name)
                out.write(data)
    except OSError as error:
        for path in written:
            path.unlink(missing_ok=True)
        raise ReportError(f"the overview cannot be written: {error.strerror}") from error


def main(argv: list[str]) -> int:
    """Runs the command, and returns its exit code."""
    try:
        args = _parser().parse_args(argv)
        found = overview(read_report(args.report), _supposed(args.suppose), args.because)
        try:
            files = {
                "overview.json": (found.model_dump_json(indent=1, by_alias=True) + "\n").encode(),
                "overview.html": page(found).encode(),
            }
        except ValueError as error:
            raise ReportError("the report or the command holds what is no text") from error
        _write(args.out, files)
    except ReportError as error:
        told = " ".join(str(error).split()).encode("utf-8", "backslashreplace").decode()
        print(f"refused: {told}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
