"""The interview's folder is its own, and nothing is written outside it.

An interview is held in a folder that is absent or empty, named as an interview's id is, and
lies neither in nor beside a run's folder nor in a tier store or a held-out root: its record
and its frozen brief must never be found by what walks a run root, and a brief must never be
written where a tier keeps its own. Every refusal comes before a call is made or a file
written. And a whole interview leaves the disk outside its folder exactly as it was, but for one
line naming the folder on the list of interviews' folders the sweep after a kill reads.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from collaborator_rig import FIRST_MESSAGE, TYPED, answers, ask, hold, params_file, stream
from collaborator_rig import beside as of_the_rig

from physgate.collaborator.cli import INTAKES_NAME, OWN, operator_refusal, write_new
from physgate.collaborator.start import BRIEF_NAME


def _tree(top: Path) -> dict[str, bytes | None]:
    return {
        str(path.relative_to(top)): (path.read_bytes() if path.is_file() else None)
        for path in sorted(top.rglob("*"))
    }


def test_a_whole_interview_writes_only_beneath_its_own_folder_and_owner_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    beside = tmp_path / "interviews" / "another"
    beside.mkdir(parents=True)
    (beside / "note.txt").write_text("someone else's")
    (tmp_path / "home.txt").write_text("outside")
    before = _tree(tmp_path)

    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers())

    after = _tree(tmp_path)
    inside = str(held.folder.relative_to(tmp_path))
    assert {k: v for k, v in after.items() if not k.startswith(inside)} == before
    assert {p.name for p in held.folder.iterdir()} == set(OWN)
    assert stat.S_IMODE(held.folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((held.folder / "conversation.jsonl").stat().st_mode) == 0o600
    # Nothing is left half-written, and nothing in the folder is a link.
    assert not [name for name in held.files() if name.endswith(".part")]
    assert not [p for p in held.folder.rglob("*") if p.is_symlink()]
    listed = of_the_rig(tmp_path) / "state" / INTAKES_NAME
    assert listed.read_text() == json.dumps(str(held.folder)) + "\n"
    assert stat.S_IMODE(listed.stat().st_mode) == 0o600


def _refused(held: object) -> str:
    assert held.code == 2 and held.binary.spawns == []  # type: ignore[attr-defined]
    return str(held.error["error"])  # type: ignore[attr-defined]


def test_a_folder_that_already_holds_something_is_refused_and_left_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "interviews" / "taken"
    out.mkdir(parents=True)
    (out / "conversation.jsonl").write_text("an earlier interview\n")

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), out=out)

    assert "already holds something" in _refused(held)
    assert os.listdir(out) == ["conversation.jsonl"]
    assert (out / "conversation.jsonl").read_text() == "an earlier interview\n"


def test_a_link_at_the_folder_s_name_is_refused_and_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    out = tmp_path / "interviews" / "linked"
    out.parent.mkdir()
    out.symlink_to(elsewhere, target_is_directory=True)

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), out=out)

    assert "a link" in _refused(held)
    assert os.listdir(elsewhere) == []


@pytest.mark.parametrize("name", ["with space", "a.b", "é", "x" * 65, "semi;colon"])
def test_a_folder_not_named_as_an_interview_s_id_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), out=tmp_path / name)

    assert "named as its id" in _refused(held)
    assert not (tmp_path / name).exists()


@pytest.mark.parametrize("record", ["run.json", "raw.json", "params_source.json"])
@pytest.mark.parametrize("where", ["inside", "beside"])
def test_a_folder_in_or_beside_a_run_s_folder_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    record: str,
    where: str,
) -> None:
    run = tmp_path / "runs" / "r1-0001-1"
    run.mkdir(parents=True)
    (run / record).write_text("{}")
    out = run / "intake" if where == "inside" else run.parent / "intake"

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), out=out)

    assert "run" in _refused(held)
    assert not out.exists()


@pytest.mark.parametrize(
    "parts",
    [
        ("held_out", "intake"),
        ("store", "control", "withheld", "intake"),
        ("store", "firmware", "work", "intake"),
        ("store", "a" * 64, "intake"),
        ("corpora", "intake"),
    ],
)
def test_a_folder_named_as_a_tier_store_s_or_a_held_out_set_s_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    parts: tuple[str, ...],
) -> None:
    out = tmp_path.joinpath(*parts)

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), out=out)

    assert "refused as a brief's place is" in _refused(held)
    assert not out.exists()


def test_a_folder_under_a_root_the_named_parameters_hold_out_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "kept-apart"
    params = params_file(tmp_path, held_out=[str(root)], held_out_sha256=["0" * 64])

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE],
        stream(ask()),
        out=root / "intake",
        params=params,
    )

    assert "held out or withheld" in _refused(held)
    # A root withheld whole is refused as one held out is; and a root neither names is taken.
    whole = params_file(tmp_path, withheld_whole=[str(root)])
    held = hold(
        tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), out=root / "i2", params=whole
    )
    assert "held out or withheld" in _refused(held)
    taken = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), out=root / "intake")
    assert taken.code == 0


@pytest.mark.parametrize(
    ("params", "said"),
    [
        ("not json", "parameters file cannot be read"),
        ("[1, 2]", "parameters file holds no object"),
        (None, "parameters file cannot be read"),
        ('{"held_out_canaries": ["0123456789abcdef0123456789abcdef"]}', "not a complete"),
        ("misspelt", "not a complete"),
        ("not a canary", "not a complete"),
        ("named none", "--params"),
    ],
)
def test_a_parameters_file_that_is_not_a_run_s_refuses_the_interview_before_any_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    params: str | None,
    said: str,
) -> None:
    named: Path | None = of_the_rig(tmp_path) / "params.json"
    if params == "misspelt":
        # The key a reader of canaries looks for, spelt otherwise: a run's validation refuses it.
        named = params_file(tmp_path, held_out_canary=["0123456789abcdef0123456789abcdef"])
    elif params == "not a canary":
        named = params_file(tmp_path, held_out_canaries=["not-a-canary"])
    elif params == "named none":
        named = None
    elif params is not None:
        assert named is not None
        named.write_text(params)

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), params=named)

    assert said in _refused(held)
    assert not held.folder.exists()


@pytest.mark.parametrize(
    "name",
    [
        "",
        "Ada]",
        "Ada; stated by Grace",
        "Ada, turn 9",
        "Ada\nGrace",
        "Ada\u202e",
        " Ada",
        "Ada ",
        "A" * 65,
        "Ada [x",
    ],
)
def test_a_name_that_could_end_a_source_or_hide_in_one_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    assert operator_refusal(name) is not None

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), operator=name)

    assert "name" in _refused(held) or "character" in _refused(held)
    assert not held.folder.exists()


@pytest.mark.parametrize("name", ["Ada", "Ada Lovelace", "Åse Ødegård", "J. O'Neil-2"])
def test_a_person_s_ordinary_name_is_taken(name: str) -> None:
    assert operator_refusal(name) is None


def test_the_frozen_brief_is_one_new_file_with_one_name_and_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers())

    frozen = (held.folder / BRIEF_NAME).stat()
    # One name only: a second name for a file is what the withheld-file check halts a session
    # for, so the harness never makes one.
    assert frozen.st_nlink == 1
    assert stat.S_IMODE(frozen.st_mode) == 0o400


def test_a_new_file_is_never_written_over_what_stands_at_its_name_nor_through_a_link(
    tmp_path: Path,
) -> None:
    standing = tmp_path / "brief.md"
    standing.write_bytes(b"what stood here")
    with pytest.raises(FileExistsError):
        write_new(standing, b"the confirmed bytes")
    assert standing.read_bytes() == b"what stood here"

    target = tmp_path / "elsewhere.md"
    target.write_bytes(b"not the brief")
    linked = tmp_path / "linked.md"
    linked.symlink_to(target)
    with pytest.raises(OSError):
        write_new(linked, b"the confirmed bytes")
    assert target.read_bytes() == b"not the brief"

    made = tmp_path / "new.md"
    write_new(made, b"the confirmed bytes")
    assert made.read_bytes() == b"the confirmed bytes" and made.stat().st_nlink == 1
