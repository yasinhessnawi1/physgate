"""A fixed partition of a suite's test files into shards, and the proof that it is complete.

Two suites outgrew one runner: ``scoring``, the tests under ``tests/scoring``, which run in an
environment of their own, and ``tests``, everything else pytest collects by default. CI
therefore runs each in shards, one job each. A shard is a set of whole test files: the sorted
list of every file pytest would collect in the suite, dealt out by position, file ``i`` going to
shard ``i % count``. The deal is deterministic, depends on nothing but the file names, and cannot
leave a file out or put it in two shards, because every file is dealt exactly once.

    suite_shard.py FILES SUITE INDEX COUNT   print the files of shard INDEX (0-based) of COUNT
    suite_shard.py VERIFY SUITE COUNT        fail unless the shards are disjoint and their union
                                            is every test file of the suite
"""

from __future__ import annotations

import fnmatch
import os
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: Each suite's folder.
SUITES = {"scoring": "tests/scoring", "tests": "tests"}


def _not_collected() -> list[str]:
    """The folder names pytest does not go into, as the project file sets them."""
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text())
    names: list[str] = settings["tool"]["pytest"]["ini_options"]["norecursedirs"]
    return names


def test_files(suite: str) -> list[str]:
    """Every file pytest collects in the suite, by the default collection patterns."""
    left_out = _not_collected()
    found = set()
    for folder, below, names in os.walk(ROOT / SUITES[suite]):
        below[:] = [b for b in below if not any(fnmatch.fnmatch(b, p) for p in left_out)]
        found |= {
            (Path(folder) / name).relative_to(ROOT).as_posix()
            for name in names
            if fnmatch.fnmatch(name, "test_*.py") or fnmatch.fnmatch(name, "*_test.py")
        }
    return sorted(found)


def shard(files: list[str], index: int, count: int) -> list[str]:
    """The files dealt to shard ``index`` of ``count``."""
    return [name for position, name in enumerate(files) if position % count == index]


def verify(suite: str, count: int) -> None:
    """Fail unless the shards are disjoint and together hold every test file."""
    files = test_files(suite)
    if not files:
        raise SystemExit(f"no test file of the suite {suite} was found")
    dealt = [name for index in range(count) for name in shard(files, index, count)]
    if len(dealt) != len(set(dealt)):
        raise SystemExit("a test file is in two shards")
    if set(dealt) != set(files):
        raise SystemExit("a test file is in no shard")
    sizes = ", ".join(str(len(shard(files, index, count))) for index in range(count))
    print(f"{suite}: {len(files)} test files, {count} shards of {sizes}: a complete partition")


def main(argv: list[str]) -> None:
    """Run the command named on the command line."""
    if len(argv) == 5 and argv[1] == "FILES" and argv[2] in SUITES:
        index, count = int(argv[3]), int(argv[4])
        if not 0 <= index < count:
            raise SystemExit("INDEX must be at least 0 and below COUNT")
        selected = shard(test_files(argv[2]), index, count)
        if not selected:
            raise SystemExit("this shard holds no file")
        print("\n".join(selected))
    elif len(argv) == 4 and argv[1] == "VERIFY" and argv[2] in SUITES:
        verify(argv[2], int(argv[3]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
