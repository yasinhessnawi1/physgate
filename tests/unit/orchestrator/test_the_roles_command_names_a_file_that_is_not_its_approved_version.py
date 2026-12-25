"""``physgate roles check`` names a role's file that is not the version a person approved.

It answers which roles exist, what each may do, and whether everything a session of it reads is
as it was promoted: the always-loaded files and the reviewer's rubric, held to the digests in
``knowledge/promotions.jsonl``. It answers with its exit status too, and changes nothing. Every
case here is one change to a copy of the shipped library, and the unchanged copy passes, so a
refusal is of its one change.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from physgate import roles
from physgate.cli import main
from physgate.knowledge.library import LibraryError, promoted_digests
from physgate.orchestrator import role_sheet
from physgate.roles.register import register_sha256

REPO = Path(__file__).resolve().parents[3]
RECORD = Path("knowledge/promotions.jsonl")
STANDARDS = Path("knowledge/control/standards.md")
RUBRIC = Path("knowledge/reviewers/control/rubric.md")


@pytest.fixture
def library(tmp_path: Path) -> Path:
    shutil.copytree(REPO / "knowledge", tmp_path / "knowledge")
    return tmp_path


def _check(library: Path) -> int:
    return main(["roles", "check", "--library", str(library)])


def _block(out: str, name: str) -> str:
    """What the command printed of ``name``: its heading and the lines beneath it."""
    (block,) = [b for b in out.split("\n\n") if b.startswith(f"{name} (")]
    return block


def _heading(out: str, name: str) -> str:
    return _block(out, name).splitlines()[0]


def _add_a_byte(path: Path) -> None:
    path.write_bytes(path.read_bytes() + b"\n")


def test_a_changed_file_is_named_with_its_role(
    library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_a_byte(library / STANDARDS)
    assert _check(library) == 1
    out = capsys.readouterr().out
    assert _heading(out, "control").endswith(": not ready")
    (line,) = [x for x in _block(out, "control").splitlines() if STANDARDS.as_posix() in x]
    assert line.split()[-3:-1] == ["changed", str((library / STANDARDS).stat().st_size)]
    # And no other role is said to be unready for it.
    assert out.count(": not ready") == 1


def test_the_shipped_library_is_ready_and_every_role_is_shown(
    library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _check(library) == 0
    out = capsys.readouterr().out
    for row in roles.SHIPPED:
        assert _heading(out, row.name).endswith(": ready")
    assert _heading(out, "design").endswith(": ready")
    assert out.count(": ready") == len(roles.SHIPPED) + 1
    assert out.splitlines()[-1].endswith(register_sha256())


def test_the_default_library_is_this_checkout_s_own(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["roles", "check"]) == 0
    assert _heading(capsys.readouterr().out, "control").endswith(": ready")


def _link(path: Path) -> None:
    moved = path.with_name("elsewhere.md")
    path.rename(moved)
    path.symlink_to(moved)


def _forget(library: Path) -> None:
    """Take every approval of the control standards out of the record."""
    record = library / RECORD
    kept = [
        line
        for line in record.read_text().splitlines(keepends=True)
        if json.loads(line)["destination"] != STANDARDS.as_posix()
    ]
    record.write_text("".join(kept))


def _undated(library: Path) -> None:
    """Add a later approval that recorded no digest: it says nothing of the bytes."""
    line = {"kind": "standards", "domain": "control", "destination": STANDARDS.as_posix()}
    with (library / RECORD).open("a") as handle:
        handle.write(json.dumps(line) + "\n")


FILES: dict[str, tuple[Callable[[Path], object], str]] = {
    "gone": (lambda lib: (lib / STANDARDS).unlink(), "missing"),
    "a link to the approved bytes": (lambda lib: _link(lib / STANDARDS), "link"),
    "empty": (lambda lib: (lib / STANDARDS).write_bytes(b" \n"), "empty"),
    "no approval": (_forget, "no approval on record"),
    "a last approval without a digest": (_undated, "no approval on record"),
    "no record at all": (lambda lib: (lib / RECORD).unlink(), "no approval on record"),
}


@pytest.mark.parametrize("case", FILES)
def test_every_other_state_of_a_file_is_named_and_not_ready(
    case: str, library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    change, state = FILES[case]
    change(library)
    assert _check(library) == 1
    out = capsys.readouterr().out
    assert _heading(out, "control").endswith(": not ready")
    (line,) = [x for x in _block(out, "control").splitlines() if STANDARDS.as_posix() in x]
    assert state in line


def test_a_file_every_role_reads_makes_every_role_unready(
    library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_a_byte(library / "knowledge/cross/standards.md")
    assert _check(library) == 1
    assert capsys.readouterr().out.count(": not ready") == len(roles.SHIPPED) + 1


def test_the_planner_s_reading_is_checked_too(
    library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_a_byte(library / "knowledge/design/standards.md")
    assert _check(library) == 1
    out = capsys.readouterr().out
    assert _heading(out, "design").endswith(": not ready")
    assert out.count(": not ready") == 1


def _make_a_folder(path: Path) -> None:
    path.unlink()
    path.mkdir()


RUBRICS: dict[str, tuple[Callable[[Path], object], str]] = {
    "changed": (_add_a_byte, "not the version its last promotion recorded"),
    "gone": (lambda path: path.unlink(), "the role has no rubric"),
    "not text": (lambda path: path.write_bytes(b"\xff\xfe"), "not UTF-8 text"),
    "a folder": (_make_a_folder, "cannot be read"),
}


@pytest.mark.parametrize("case", RUBRICS)
def test_a_rubric_that_is_not_the_approved_one_is_refused_and_none_of_its_text_is_shown(
    case: str, library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = (library / RUBRIC).read_text()
    change, reason = RUBRICS[case]
    change(library / RUBRIC)
    assert _check(library) == 1
    out = capsys.readouterr().out
    assert _heading(out, "control").endswith(": not ready")
    (line,) = [x for x in _block(out, "control").splitlines() if x.startswith("  rubric:")]
    assert reason in line
    # Whoever runs the command may be a working session, which no rubric is shown to.
    long = {x.strip() for x in text.splitlines() if len(x.strip()) > 30}
    assert long
    assert not [x for x in long if x in out]


def test_a_damaged_approval_record_is_refused_and_not_read_past(
    library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with (library / RECORD).open("a") as handle:
        handle.write('{"destination": \n')
    assert _check(library) == 1
    shown = capsys.readouterr()
    assert "approval record" in shown.err
    assert ": ready" not in shown.out


@pytest.mark.parametrize("line", ["[]", "{}", '{"destination": 3}', "nonsense"])
def test_a_line_that_is_no_approval_is_refused(line: str, tmp_path: Path) -> None:
    record = tmp_path / "promotions.jsonl"
    good = '{"destination": "knowledge/a/skill.md", "sha256": "ab"}'
    record.write_text(f"{good}\n\n")
    assert promoted_digests(record) == {"knowledge/a/skill.md": "ab"}
    record.write_text(f"{good}\n{line}\n")
    with pytest.raises(LibraryError) as refused:
        promoted_digests(record)
    assert refused.value.context["line"] == "2"


def test_the_last_approval_of_a_file_counts(tmp_path: Path) -> None:
    record = tmp_path / "promotions.jsonl"
    record.write_text(
        "".join(
            json.dumps({"destination": "knowledge/a/skill.md", "kind": kind, "sha256": digest})
            + "\n"
            # An added antipattern is written into the same file, so the file counts, not the kind.
            for kind, digest in (("skill", "one"), ("antipattern", "two"))
        )
    )
    assert promoted_digests(record) == {"knowledge/a/skill.md": "two"}


def test_each_role_s_duty_and_sign_off_are_shown(
    library: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _check(library) == 0
    out = capsys.readouterr().out
    assert _heading(out, "sizing") == "sizing (duty: cross_nodes, ARCH-051): ready"
    assert _heading(out, "control") == "control (domain: control, ARCH-050): ready"
    assert "The one writer of the quantities that tie domains together." in _block(out, "sizing")
    assert "cross nodes only" in _block(out, "sizing")
    assert "no graph node" in _block(out, "integration")
    assert "no check holds it to that domain" in _block(out, "control")
    owes = {row.name: "owes no sign-off" not in _block(out, row.name) for row in roles.SHIPPED}
    assert owes == {
        "control": True,
        "firmware": False,
        "sizing": False,
        "integration": False,
        "mechanical": True,
        "electrical": False,
    }


def test_a_role_for_planning_only_is_said_to_be_one(
    library: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting = roles.CONTROL.model_copy(update={"planning_only": True})
    monkeypatch.setattr(roles, "SHIPPED", (waiting,))
    sheet, _ = role_sheet.sheets(library)
    assert "planning only" in sheet.heading


def test_the_command_changes_nothing(library: Path) -> None:
    def held() -> dict[str, bytes]:
        return {str(p): p.read_bytes() for p in sorted(library.rglob("*")) if p.is_file()}

    before = held()
    assert _check(library) == 0
    assert held() == before


def test_without_a_checkout_it_says_why_and_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(role_sheet, "harness_root", lambda: None)
    assert main(["roles", "check"]) == 1
    assert "source checkout" in capsys.readouterr().err
