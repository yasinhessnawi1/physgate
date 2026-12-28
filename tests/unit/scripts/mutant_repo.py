"""A tiny repository of its own for the mutant drivers: one module, its rows, no harness code.

The drivers run each entry in a copy of a repository's HEAD. Here that repository holds a
package named as the harness's is, one function, and row files that each show one way a run can
end. Nothing of the harness is run or changed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
CORE = "src/physgate/core.py"
SUM = "    return a + b\n"

FILES = {
    "src/physgate/__init__.py": "",
    CORE: f'"""One function."""\n\n\ndef add(a, b):\n{SUM}\n\nCASES = [1]\n',
    "scripts/none.py": "",
    "pyproject.toml": '[project]\nname = "tiny"\nversion = "0"\n',
    "tests/helper.py": "",
    # Green, and red on an assertion once the sum is wrong.
    "tests/unit/test_sum.py": (
        "from physgate.core import add\n\n\ndef test_sum():\n    assert add(1, 2) == 3\n"
    ),
    # Red whatever the module holds.
    "tests/unit/test_red.py": (
        "from physgate.core import add\n\n\ndef test_red():\n    assert add(1, 2) == 4\n"
    ),
    # Red whatever the module holds, beside a row that is green.
    "tests/unit/test_half.py": (
        "from physgate.core import add\n\n\ndef test_red():\n    assert add(1, 2) == 4\n\n\n"
        "def test_sum():\n    assert add(1, 2) == 3\n"
    ),
    # Holds a stand-in that raises AssertionError and is never called.
    "tests/unit/test_word.py": (
        "from physgate.core import add\n\n\ndef test_word():\n    def never():\n"
        '        raise AssertionError("never called")\n\n    assert never\n'
        "    assert add(1, 2) == 3\n"
    ),
    # Skipped on every machine.
    "tests/unit/test_skipped.py": (
        "import pytest\nfrom physgate.core import add\n\n\ndef test_skipped():\n"
        '    pytest.skip("not here")\n    assert add(1, 2) == 3\n'
    ),
    # One row for each case the module names.
    "tests/unit/test_cases.py": (
        "import pytest\nfrom physgate.core import CASES\n\n\n"
        '@pytest.mark.parametrize("case", CASES)\ndef test_case(case):\n    assert case < 5\n'
    ),
    # The same, beside a case that is red whatever the module holds.
    "tests/unit/test_cases_one_red.py": (
        "import pytest\nfrom physgate.core import CASES\n\n\n"
        '@pytest.mark.parametrize("case", [*CASES, 9])\ndef test_case(case):\n    assert case < 5\n'
    ),
    # The same over every case but the first: none, as the module stands.
    "tests/unit/test_cases_none.py": (
        "import pytest\nfrom physgate.core import CASES\n\n\n"
        '@pytest.mark.parametrize("case", CASES[1:])\ndef test_case(case):\n    assert case < 5\n'
    ),
    # Green as it stands; red whatever the module holds beside the file, or with the argument.
    "tests/unit/more.txt": "1\n",
    "tests/unit/test_beside.py": (
        "from pathlib import Path\n\nfrom physgate.core import add\n\n\n"
        "def test_beside(request):\n"
        '    more = Path(__file__).with_name("more.txt").exists()\n'
        "    more = more or bool(request.config.option.maxfail)\n"
        "    assert add(1, 2) == (4 if more else 3)\n"
    ),
    # Holds the exit code of a program that uses the module, in a tuple.
    "tests/unit/test_program.py": (
        "import subprocess\nimport sys\n\n\ndef test_program():\n    done = subprocess.run(\n"
        '        [sys.executable, "-c", "from physgate.core import add; print(add(1, 2))"],\n'
        "        capture_output=True,\n        text=True,\n    )\n"
        '    assert (done.returncode, done.stdout) == (0, "3\\n")\n'
    ),
}


def git(repo: Path, *args: str) -> None:
    """Run git in ``repo`` with an identity of its own and no configuration of the machine."""
    identity = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    env = {"PATH": os.environ["PATH"], "HOME": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(
        ["git", *identity, "-C", str(repo), *args], check=True, capture_output=True, env=env
    )


def tiny(root: Path) -> Path:
    """The tiny repository, committed, at ``root/repo``."""
    repo = root / "repo"
    for name, text in FILES.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "init", "-q", "-b", "master")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "tiny")
    return repo


def mutant(name: str, rows: str, new: str = "    return a - b\n", old: str = SUM) -> dict[str, Any]:
    """An entry that changes the sum, held to the row file ``rows``."""
    return {"name": name, "file": CORE, "old": old, "new": new, "tests": [f"tests/unit/{rows}"]}


def baseline(name: str, rows: str) -> dict[str, Any]:
    """An entry that changes nothing."""
    return {"name": name, "tests": [f"tests/unit/{rows}"]}


def drive(
    repo: Path, script: str, entries: list[dict[str, Any]], *args: str
) -> subprocess.CompletedProcess[str]:
    """Run a driver of ``scripts/mutation`` in ``repo`` on a list of ``entries``."""
    listed = repo.parent / "list.json"
    listed.write_text(json.dumps(entries))
    env = {**os.environ, "MUT_VENV": sys.prefix, "TMPDIR": str(repo.parent)}
    return subprocess.run(
        [sys.executable, "-u", str(SCRIPTS / "mutation" / script), str(listed), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
