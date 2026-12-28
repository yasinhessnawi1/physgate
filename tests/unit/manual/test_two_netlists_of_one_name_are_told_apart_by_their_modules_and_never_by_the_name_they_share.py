"""Two modules may export a netlist of one name: the manual says whose each is, or refuses.

The command that lays the folder out writes each of them as its module's name, ``--`` and its own
name. The manual reads that back from the file's name and the plan's module directories, and only
where another netlist of the folder, with another module's name, has the same own name: a lone
name that happens to hold ``--`` is a netlist's own, and nothing is said of it. A close-out that
gives the name they share does not say which it means, and is refused.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from manual_helpers import (
    DRIVER,
    FIXTURE,
    assemble,
    copy_fixture,
    edit_json,
    manual_of,
    section,
    without_closeouts,
)

from physgate.build.manual.closeout import parse_closeout
from physgate.build.manual.errors import ManualError

BOARD = (FIXTURE / "wiring/board.net").read_bytes()
#: The module directories the fixture's run planned are ``modules/s1`` and ``modules/s2``.
FIRST, SECOND = "s1--board", "s2--board"
STEP = {"id": "fit-driver", "text": "Screw the board down.", "after": []}
SAID = "By its name this is the netlist"


def _two(root: Path, *names: str) -> Path:
    """The fixture folder with these netlists in place of its one, each telling itself apart."""
    folder = copy_fixture(root / "inputs")
    (folder / "wiring/board.net").unlink()
    for index, name in enumerate(names):
        data = BOARD.replace(b"/VIN", b"/VIN" + b"AB"[index : index + 1])
        (folder / f"wiring/{name}.net").write_bytes(data)
    return folder


def _names(folder: Path, *netlists: str) -> None:
    edit_json(folder / DRIVER, lambda told: told.update(netlists=list(netlists)))


def _of(manual: str, name: str) -> str:
    """The part of the wiring section under this netlist's heading."""
    wiring = section(manual, "## Wiring")
    [found] = [one for one in wiring.split("### Netlist ")[1:] if one.startswith(name)]
    return found


@pytest.mark.parametrize("own", ["board", "Board"])
def test_each_of_two_is_shown_with_its_module_and_its_own_nets(
    own: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    second = f"s2--{own}"
    folder = without_closeouts(_two(tmp_path, FIRST, second))
    manual = manual_of(folder, tmp_path / "out", capsys)
    for name, module, held, net in (
        (FIRST, "modules/s1", "board", "/VINA"),
        (second, "modules/s2", own, "/VINB"),
    ):
        shown = _of(manual, name)
        assert f"From wiring/{name}.net" in shown
        assert f"{SAID} {held} of the module {module}: another module exports one" in shown
        assert net in shown
        other = "/VINB" if net == "/VINA" else "/VINA"
        assert other not in shown


def test_a_close_out_is_matched_to_the_one_file_it_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _two(tmp_path, FIRST, SECOND)
    _names(folder, FIRST, SECOND)
    manual = manual_of(folder, tmp_path / "out", capsys)
    shown = _of(manual, f"{SECOND}, of electrical")
    assert "of the module modules/s2" in shown
    assert "/VINB" in shown and "/VINA" not in shown


@pytest.mark.parametrize("closeouts", ["all", "one"])
def test_a_close_out_that_gives_the_name_they_share_is_refused_with_the_names_to_give(
    closeouts: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _two(tmp_path, FIRST, SECOND)
    if closeouts == "one":
        for path in (folder / "closeouts").iterdir():
            if path.name != Path(DRIVER).name:
                path.unlink()
        edit_json(folder / DRIVER, lambda told: told.update(steps=[STEP]))
    status, refusal = assemble(folder, tmp_path / "out", capsys)
    assert status != 0 and refusal is not None
    assert (
        "the close-out of electrical.motor_driver names the netlist board, which more than one "
        "module exports: name s1--board or s2--board"
    ) in json.dumps(refusal)
    assert not (tmp_path / "out").exists()


LONG = "b" * 61


@pytest.mark.parametrize(
    ("names", "shared", "says"),
    [
        (
            ("s1--board", "s2--Board"),
            "board",
            "module exports: name s1--board; no close-out can name s2--Board (",
        ),
        ((f"s1--{LONG}", f"s2--{LONG}"), LONG, f"no close-out can name s1--{LONG} or s2--{LONG} ("),
        ((f"s1--{LONG[1:]}", f"s2--{LONG[1:]}"), LONG[1:], f"exports: name s1--{LONG[1:]} or s2--"),
    ],
)
def test_a_close_out_is_never_told_to_give_a_name_no_close_out_can(
    names: tuple[str, str],
    shared: str,
    says: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = _two(tmp_path, *names)
    _names(folder, shared)
    status, refusal = assemble(folder, tmp_path / "out", capsys)
    assert status != 0
    said = json.dumps(refusal)
    assert says in said
    for name in names:
        # The one told apart as nameable is one the close-out's own reader takes, and no other.
        told = {**json.loads((folder / DRIVER).read_bytes()), "netlists": [name]}
        try:
            parse_closeout(json.dumps(told).encode(), DRIVER)
        except ManualError:
            assert name not in said.split("no close-out can name")[0]
        else:
            assert name in said.split("no close-out can name")[0]


def test_what_the_refusal_says_to_do_instead_gives_a_manual(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _two(tmp_path, "s1--board", "s2--Board")
    for path in (folder / "closeouts").iterdir():
        if path.name != Path(DRIVER).name:
            path.unlink()
    edit_json(folder / DRIVER, lambda told: told.update(steps=[STEP], drawings=[], netlists=[]))
    manual = manual_of(folder, tmp_path / "out", capsys)
    assert "of the module modules/s2" in _of(manual, "s2--Board")


def test_a_close_out_may_name_a_netlist_whose_own_name_it_is_beside_two_that_share_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _two(tmp_path, "s1--Board", "s2--Board")
    (folder / "wiring/board.net").write_bytes(BOARD)
    _names(folder, "board")
    for path in (folder / "closeouts").iterdir():
        if path.name != Path(DRIVER).name:
            path.unlink()
    edit_json(folder / DRIVER, lambda told: told.update(steps=[STEP], drawings=[]))
    shown = _of(manual_of(folder, tmp_path / "out", capsys), "board, of electrical")
    assert "From wiring/board.net" in shown and SAID not in shown


@pytest.mark.parametrize(
    "names",
    [
        ("s1--board",),
        ("s1--board", "s2--other"),
        ("s1--board", "board"),
        ("left--board", "right--board"),
        ("s1--", "s2--"),
        ("s1-board", "s2-board"),
    ],
)
def test_a_name_no_other_module_s_netlist_shares_is_the_netlist_s_own(
    names: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = without_closeouts(_two(tmp_path, *names))
    assert SAID not in manual_of(folder, tmp_path / "out", capsys)


def test_two_module_directories_of_one_last_name_are_both_said(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = without_closeouts(_two(tmp_path, FIRST, SECOND))
    log = folder / "events.jsonl"
    text = log.read_text(encoding="utf-8")
    line = next(one for one in text.splitlines() if '"modules/s1"' in one)
    told = json.loads(line)
    more = [json.loads(one) for one in text.splitlines()]
    at = more.index(told)
    extra = {**told, "subtask_id": "s9", "module_dir": "modules/deep/s1"}
    more.insert(at + 1, extra)
    for seq, one in enumerate(more):
        one["seq"] = seq
    log.write_text("".join(json.dumps(one) + "\n" for one in more), encoding="utf-8")
    shown = _of(manual_of(folder, tmp_path / "out", capsys), FIRST)
    assert (
        "of the module modules/s1 or modules/deep/s1 (two of the plan's folders end in that name; "
        "the output of the command that laid this folder out says which): another module"
    ) in shown
