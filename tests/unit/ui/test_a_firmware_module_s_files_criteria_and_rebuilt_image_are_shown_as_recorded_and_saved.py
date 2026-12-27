"""A firmware module's files, its simulation criteria and its rebuilt image, shown and saved.

The module is planted in the merged work of a run the real loop made, under the directory that
run's first plan line names, and that plan line is made the firmware role's. The routes are
asked over a live server on loopback, as a page asks them.

Held:

- the design-files screen lists the committed files a firmware module merged (its
  ``platformio.ini``, README, JSON records, sources, headers, scenarios and tools) by name, size
  and sha256, and nothing else of it; says that no harness check is made on them; and the build
  files carry exactly those, one by one and in the zip;
- the simulation record's criteria are sent as the record words them, met or not, never judged;
- the rebuilt image is served only through its record, only for this module and its merge
  commit, and only when both files are the bytes it names; an ELF that is not the simulated one
  is said to be rebuilt and to differ, and nothing is ever offered as the simulated image; with
  no record, no image was built;
- a module of another role is never read as firmware, and a link is never followed.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ui_design_files_rig import Planted, planned
from ui_firmware_rig import (
    ELF,
    ELF_SHA256,
    HEX,
    LISTED,
    LONG_RESULT,
    SIMULATION,
    SIMULATION_FILE,
    UNLISTED,
    image_folder,
    image_record,
    plant_firmware,
    write_image,
)
from ui_rig import Live, context_over, evaluation_rig, fake_ui, serving

import physgate.ui.downloads as downloads
from physgate.build.firmware import record as written
from physgate.roles import ROLES
from physgate.roles.role import Role
from physgate.ui import design_files
from physgate.ui.table import ROUTES

RUN = "run-made"
API = f"/api/runs/0/{RUN}"
SAME = {"Sec-Fetch-Site": "same-origin"}


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One run made by the real loop with stand-in sessions and no model; never changed."""
    base = tmp_path_factory.mktemp("made")
    rig = evaluation_rig()
    return Path(rig.fake_run(base / "runs", RUN, rig.target_repo(base)))


@pytest.fixture
def run_dir(made: Path, tmp_path: Path) -> Path:
    """A copy of the run under ``tmp_path/root``, without its worktrees."""
    run = tmp_path / "root" / RUN
    shutil.copytree(made, run, symlinks=True, ignore=shutil.ignore_patterns("worktrees"))
    return run


@pytest.fixture
def firmware(run_dir: Path) -> Planted:
    return plant_firmware(run_dir)


@pytest.fixture
def live(tmp_path: Path, run_dir: Path, firmware: Planted) -> Iterator[Live]:
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        yield server


def _json(live: Live, target: str) -> Any:  # noqa: ANN401 - a route's JSON answer
    status, _, body = live.request("GET", target)
    assert status == 200, (target, status, body[:300])
    return json.loads(body)


def _module(live: Live, planted: Planted) -> Any:  # noqa: ANN401 - a route's JSON answer
    return _json(live, f"{API}/design-files/{planted.subtask}")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_files(live: Live) -> dict[str, tuple[str, str]]:
    return {
        one["file"]: (one["sha256"], one["kind"])
        for one in _json(live, f"{API}/build-files")["files"]
    }


def _zip(live: Live) -> dict[str, bytes]:
    status, _, body = live.request("GET", f"{API}/build-files/all", headers=SAME)
    assert status == 200, body[:300]
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        return {
            info.filename.removeprefix(f"{RUN}/"): archive.read(info) for info in archive.infolist()
        }


# -- the module's files --------------------------------------------------------------------------


def test_a_firmware_module_lists_its_committed_files_by_name_size_and_sha256_and_nothing_else(
    firmware: Planted, live: Live
) -> None:
    shown = _module(live, firmware)
    rows = {row["file"]: row for row in shown["files"]}
    assert set(rows) == set(LISTED)
    for place, data in LISTED.items():
        row = rows[place]
        assert row["sha256"] == _sha256(data), place
        assert row["size"] == {"value": len(data), "unit": "byte"}, place
        # No record names a firmware file's bytes, and nothing here says it matches one.
        assert (row["state"], row["recorded"], row["claims"]) == ("not_recorded", None, []), place
    assert shown["parts"] == [] and shown["circuits"] == []
    told = shown["firmware"]
    # With no image built, what the command would not give a build is said beside what it would.
    assert told["scope"] == design_files.FIRMWARE_LISTED + design_files.BUILDS
    assert "but one named .gitignore or .gitkeep" in told["scope"]
    # What platformio.ini names is listed, a name that leaves the module is not.
    assert {"scripts/version.py", "extra.py", "link/balboa.ld", "myboards/balboa.json"} <= set(rows)
    assert not [one for one in rows if "outside" in one]
    assert told["note"] == design_files.FIRMWARE_NOT_CHECKED
    assert "no harness check is made" in told["note"]
    assert sorted(told["files"]) == sorted(LISTED)
    listing = {row["subtask"]: row for row in _json(live, f"{API}/design-files")["modules"]}
    assert listing[firmware.subtask]["state"] == "read"
    assert listing[firmware.subtask]["firmware"] == {"files": len(LISTED), "image": "none"}


def test_the_build_files_carry_the_module_s_files_one_by_one_and_in_the_zip(
    firmware: Planted, live: Live
) -> None:
    folder = f"worktrees/_integration/{firmware.module_dir}"
    offered = _build_files(live)
    for place, data in LISTED.items():
        assert offered[f"{folder}/{place}"] == (_sha256(data), "module"), place
        status, headers, body = live.request(
            "GET", f"{API}/build-files/{_sha256(data)}", headers=SAME
        )
        assert (status, body) == (200, data), place
        assert headers["content-disposition"].startswith("attachment;")
    for place in UNLISTED:
        assert f"{folder}/{place}" not in offered, place
    members = _zip(live)
    assert {f"{folder}/{place}" for place in LISTED} <= set(members)
    assert not [m for m in members if any(m.endswith(place) for place in UNLISTED)]
    assert members[f"{folder}/src/drivers/motor.cpp"] == LISTED["src/drivers/motor.cpp"]


def test_the_simulation_record_s_criteria_are_sent_as_it_words_them_never_judged(
    firmware: Planted, live: Live
) -> None:
    (simulation,) = _module(live, firmware)["firmware"]["simulations"]
    assert (simulation["file"], simulation["state"]) == (SIMULATION_FILE, "read")
    assert simulation["simulator"] == SIMULATION["avrsim"]
    assert simulation["elf_sha256"] == ELF_SHA256
    assert simulation["criteria_mean"] == design_files.CRITERIA_AS_RECORDED
    assert simulation["criteria_total"] == len(SIMULATION["criteria"])
    by_name = {one["name"]: one for one in simulation["criteria"]}
    # In the record's own order, each met or not as it is written, nothing counted or judged.
    assert list(by_name) == list(SIMULATION["criteria"])
    assert (by_name["3_update_rate"]["met"], by_name["3_update_rate"]["worded"]) == (True, "true")
    assert (by_name["7_pwm_frequency"]["met"], by_name["7_pwm_frequency"]["worded"]) == (
        False,
        "false",
    )
    unworded = by_name["13_tilt_stop_latency"]
    assert (unworded["met"], unworded["worded"]) == (None, '"not evaluable"')
    assert (
        by_name["7_pwm_frequency"]["result"] == SIMULATION["criteria"]["7_pwm_frequency"]["result"]
    )
    long = by_name["3_update_rate"]
    assert long["result"] == LONG_RESULT[: design_files.MAX_RESULT_TEXT]
    assert long["result_cut"] is True and by_name["7_pwm_frequency"]["result_cut"] is False
    for verdict in ("passed", "failed", "verdict", "met_count"):
        assert verdict not in simulation


def test_a_module_of_another_role_is_not_read_as_firmware(run_dir: Path, tmp_path: Path) -> None:
    planted = plant_firmware(run_dir, role="electrical")
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as live:
        assert live.request("GET", f"{API}/design-files/{planted.subtask}")[0] == 404
        assert _json(live, f"{API}/design-files")["modules"] == []
        assert live.request("GET", f"{API}/build-files/all", headers=SAME)[0] == 404


def test_the_firmware_roles_are_the_registered_domain_roles_of_the_firmware_domain() -> None:
    assert {
        name for name, role in ROLES.items() if isinstance(role, Role) and role.domain == "firmware"
    } == written.FIRMWARE_ROLES
    assert written.is_firmware("firmware")
    for other in ("electrical", "control", "mechanical", "sizing", "integration", "nobody"):
        assert not written.is_firmware(other), other


def test_a_link_among_the_sources_is_never_followed_nor_saved(
    run_dir: Path, firmware: Planted, live: Live
) -> None:
    os.symlink(run_dir / "run.json", firmware.folder / "src" / "linked.cpp")
    rows = {row["file"]: row for row in _module(live, firmware)["files"]}
    assert rows["src/linked.cpp"]["state"] == "refused"
    assert rows["src/linked.cpp"]["sha256"] is None
    target = _sha256((run_dir / "run.json").read_bytes())
    assert live.request("GET", f"{API}/build-files/{target}", headers=SAME)[0] == 404
    assert not [m for m in _zip(live) if m.endswith("linked.cpp")]


def test_a_sources_folder_that_is_a_link_refuses_the_module_and_offers_nothing_of_it(
    run_dir: Path, tmp_path: Path, firmware: Planted, live: Live
) -> None:
    # Within the server's roots, the link itself is the refusal; out of them, the allowlist's.
    away = run_dir / "away"
    shutil.move(firmware.folder / "src", away)
    os.symlink(away, firmware.folder / "src", target_is_directory=True)
    listing = {row["subtask"]: row for row in _json(live, f"{API}/design-files")["modules"]}
    assert listing[firmware.subtask]["state"] == "refused"
    assert "link" in listing[firmware.subtask]["reason"]
    assert not [one for one in _build_files(live) if firmware.module_dir in one]
    (firmware.folder / "src").unlink()
    outside = tmp_path / "outside"
    shutil.move(away, outside)
    os.symlink(outside, firmware.folder / "src", target_is_directory=True)
    status, _, body = live.request("GET", f"{API}/design-files/{firmware.subtask}")
    assert status == 403 and b"outside every root" in body


# -- the rebuilt image ---------------------------------------------------------------------------


def test_with_no_record_the_screen_says_no_image_was_built_and_offers_none(
    firmware: Planted, live: Live
) -> None:
    # The bytes lie there, but no record says what they are.
    folder = image_folder(firmware)
    folder.mkdir(parents=True)
    (folder / "firmware.elf").write_bytes(ELF)
    image = _module(live, firmware)["firmware"]["image"]
    assert (image["state"], image["said"]) == ("none", design_files.IMAGE_NONE)
    assert image["said"] == "no image was built"
    assert (image["elf"], image["hex"]) == (None, None)
    assert not [kind for _, kind in _build_files(live).values() if kind == "firmware_image"]


def test_an_image_that_is_the_simulated_one_is_served_through_its_record(
    firmware: Planted, live: Live
) -> None:
    write_image(firmware)
    image = _module(live, firmware)["firmware"]["image"]
    folder = f"firmware/{firmware.module_dir}"
    assert (image["state"], image["simulated"]) == ("served", "same")
    assert image["said"] == design_files.IMAGE_SAME
    assert image["simulated_elf_sha256"] == ELF_SHA256
    assert image["elf"] == {
        "file": f"{folder}/firmware.elf",
        "sha256": ELF_SHA256,
        "size": {"value": len(ELF), "unit": "byte"},
    }
    assert image["hex"]["sha256"] == _sha256(HEX)
    assert image["toolchain"]["avr_gcc"] == "avr-gcc (GCC) 7.3.0"
    assert image["environment"] == "balboa"
    offered = _build_files(live)
    assert offered[f"{folder}/firmware.elf"] == (ELF_SHA256, "firmware_image")
    assert offered[f"{folder}/firmware.hex"] == (_sha256(HEX), "firmware_image")
    status, headers, body = live.request("GET", f"{API}/build-files/{ELF_SHA256}", headers=SAME)
    assert (status, body) == (200, ELF)
    assert headers["content-disposition"] == 'attachment; filename="firmware.elf"'
    members = _zip(live)
    assert (members[f"{folder}/firmware.elf"], members[f"{folder}/firmware.hex"]) == (ELF, HEX)
    # The record itself is no build file: it is how the image is held, not what is built.
    assert f"{folder}/firmware.image.json" not in offered


def test_a_rebuilt_image_that_differs_is_said_to_and_is_never_offered_as_the_simulated_one(
    firmware: Planted, live: Live
) -> None:
    other = ELF + b"\x00 built at another path"
    write_image(firmware, elf=other)
    image = _module(live, firmware)["firmware"]["image"]
    assert (image["state"], image["simulated"]) == ("served", "differs")
    assert image["said"] == "rebuilt, differs from the simulated image"
    assert image["simulated_elf_sha256"] == ELF_SHA256 != image["elf"]["sha256"]
    offered = _build_files(live)
    assert offered[f"firmware/{firmware.module_dir}/firmware.elf"] == (
        _sha256(other),
        "firmware_image",
    )
    # Nothing is offered as the image the run simulated: no file of the set has its sha256.
    assert ELF_SHA256 not in {sha for sha, _ in offered.values()}
    assert live.request("GET", f"{API}/build-files/{ELF_SHA256}", headers=SAME)[0] == 404
    assert {kind for _, kind in offered.values()} <= {"module", "firmware_image"}


def test_with_no_simulation_record_there_is_nothing_to_compare_the_image_with(
    firmware: Planted, live: Live
) -> None:
    (firmware.folder / SIMULATION_FILE).unlink()
    write_image(firmware, record=image_record(firmware, simulated=None))
    image = _module(live, firmware)["firmware"]["image"]
    assert (image["state"], image["simulated"]) == ("served", "none")
    assert image["said"] == design_files.IMAGE_NO_SIMULATION


def _refused(live: Live, planted: Planted, state: str, words: str) -> None:
    image = _module(live, planted)["firmware"]["image"]
    assert image["state"] == state, image
    assert words in image["reason"], image
    assert (image["elf"], image["hex"]) == (None, None)
    assert image["said"].startswith("the image is not served")
    assert not [kind for _, kind in _build_files(live).values() if kind == "firmware_image"]


def test_an_image_of_another_merge_commit_is_not_served(firmware: Planted, live: Live) -> None:
    record = image_record(firmware)
    record["commit"] = "c" * 40
    write_image(firmware, record=record)
    _refused(live, firmware, "refused", "not this module's merge commit")


def test_an_image_of_another_module_is_not_served(firmware: Planted, live: Live) -> None:
    other = planned(firmware.folder.parents[3])[1][1]
    record = image_record(firmware)
    record["module"] = other
    write_image(firmware, record=record)
    _refused(live, firmware, "refused", "another module")


@pytest.mark.parametrize("which", ["firmware.elf", "firmware.hex"])
def test_an_image_whose_bytes_changed_after_its_record_is_not_served(
    firmware: Planted, live: Live, which: str
) -> None:
    folder = write_image(firmware)
    (folder / which).write_bytes((folder / which).read_bytes() + b"\n")
    _refused(live, firmware, "changed", "not the ones its record names")


def test_a_record_that_says_otherwise_of_the_simulated_image_is_refused(
    firmware: Planted, live: Live
) -> None:
    write_image(firmware)
    # The simulation record now names another program: the image's record no longer holds.
    told = dict(SIMULATION, elf_sha256="d" * 64)
    (firmware.folder / SIMULATION_FILE).write_text(json.dumps(told), encoding="utf-8")
    _refused(live, firmware, "refused", "says otherwise of the simulated image")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("matches_simulated", False),
        ("extra", "a field no record names"),
        ("schema", 2),
        ("kind", "schematic_picture"),
    ],
)
def test_a_record_not_of_the_closed_shape_is_refused(
    firmware: Planted, live: Live, field: str, value: object
) -> None:
    record = image_record(firmware)
    record[field] = value
    write_image(firmware, record=record)
    _refused(live, firmware, "refused", "not one this view reads")


def test_an_image_reached_through_a_link_is_not_served(
    run_dir: Path, tmp_path: Path, firmware: Planted, live: Live
) -> None:
    folder = write_image(firmware)
    inside = run_dir / "away.elf"
    inside.write_bytes(ELF)
    (folder / "firmware.elf").unlink()
    os.symlink(inside, folder / "firmware.elf")
    _refused(live, firmware, "refused", "link")
    # A link out of the server's roots is the allowlist's refusal of the whole answer.
    outside = tmp_path / "outside.elf"
    outside.write_bytes(ELF)
    (folder / "firmware.elf").unlink()
    os.symlink(outside, folder / "firmware.elf")
    status, _, body = live.request("GET", f"{API}/design-files/{firmware.subtask}")
    assert status == 403 and b"outside every root" in body
    assert live.request("GET", f"{API}/build-files/{ELF_SHA256}", headers=SAME)[0] == 404


def test_the_record_the_command_writes_is_the_one_the_screen_reads() -> None:
    """The rig writes the record field by field; the command's own makes the same object."""
    simulated = written.simulated_of({SIMULATION_FILE: LISTED[SIMULATION_FILE], "x.json": b"{}"})
    assert (simulated.records, simulated.elf_sha256) == ((SIMULATION_FILE,), ELF_SHA256)
    made = written.record_of(
        module="modules/s1",
        commit="a" * 40,
        environment="balboa",
        toolchain=written.Toolchain(
            pio="platformio 6.2.0",
            avr_gcc="avr-gcc (GCC) 7.3.0",
            platformio=("platformio/atmelavr@5.3.0", "pololu/Balboa32U4@1.1.2"),
        ),
        elf=ELF,
        hex_image=HEX,
        simulated=simulated,
        sources={
            place: data
            for place, data in {**LISTED, **UNLISTED}.items()
            if not place.startswith(".")
        },
    )
    planted = Planted("s1", "modules/s1", Path("/nowhere/worktrees/_integration/modules/s1"))
    by_rig = image_record(planted, commit="a" * 40)
    assert written.parse(written.render(made)) == written.ImageRecord.model_validate_json(
        json.dumps(by_rig)
    )
    assert made.matches_simulated is True
    assert written.IMAGES == "firmware"
    assert downloads.content_type("firmware/modules/s1/firmware.elf") == downloads.OCTETS


@pytest.mark.parametrize("place", ["src/state/regs.cpp", "src/sessions/log.h", "tools/key"])
def test_a_source_the_downloads_refuse_is_not_listed_either(
    firmware: Planted, live: Live, place: str
) -> None:
    """A file under a session's or the hook layer's folder is neither listed nor served."""
    data = b"// under a folder the downloads never serve: " + place.encode() + b"\n"
    path = firmware.folder.joinpath(*place.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    shown = _module(live, firmware)
    assert place not in {row["file"] for row in shown["files"]}
    assert place not in shown["firmware"]["files"]
    assert downloads.refusal(f"worktrees/_integration/{firmware.module_dir}/{place}") is not None
    assert live.request("GET", f"{API}/build-files/{_sha256(data)}", headers=SAME)[0] == 404
    # The module's other files are still listed beside it.
    assert "src/main.cpp" in {row["file"] for row in shown["files"]}


@pytest.mark.parametrize("name", ["", "   ", "\u0001\u0002"])
def test_a_criterion_with_no_name_that_prints_is_sent_as_one_with_no_name(
    firmware: Planted, live: Live, name: str
) -> None:
    told = dict(SIMULATION, criteria={name: {"met": True, "result": "as recorded"}})
    (firmware.folder / SIMULATION_FILE).write_text(json.dumps(told), encoding="utf-8")
    (simulation,) = _module(live, firmware)["firmware"]["simulations"]
    ((criterion),) = simulation["criteria"]
    assert criterion["name"] == design_files.NO_NAME == "(no name)"
    assert criterion["met"] is True


def test_with_the_image_s_record_each_file_is_held_to_the_merge_commit_it_names(
    firmware: Planted, live: Live
) -> None:
    write_image(firmware)
    added = firmware.folder / "src" / "added_later.cpp"
    added.write_bytes(b"void later() {}\n")
    edited = firmware.folder / "src" / "config.h"
    edited.write_bytes(b"#define UPDATE_RATE 200\n")
    rows = {row["file"]: row for row in _module(live, firmware)["files"]}
    assert rows["src/added_later.cpp"]["state"] == "not_in_merge_commit"
    assert "not in the merge commit" in rows["src/added_later.cpp"]["reason"]
    assert rows["src/config.h"]["state"] == "changed"
    assert rows["src/config.h"]["recorded"]["sha256"] == _sha256(LISTED["src/config.h"])
    assert rows["src/main.cpp"]["state"] == "matches"
    assert (
        rows["src/main.cpp"]["recorded"]["by"]
        == f"firmware/{firmware.module_dir}/firmware.image.json"
    )
    # The image itself is still served: its own bytes are the ones its record names.
    assert _module(live, firmware)["firmware"]["image"]["state"] == "served"


def _left_out(place: str) -> dict[str, Any]:
    return {"file": place, "size": {"value": 5, "unit": "byte"}, "sha256": _sha256(b".pio\n")}


def test_the_files_an_image_was_built_without_are_named_on_the_screen(
    firmware: Planted, live: Live
) -> None:
    told = image_record(firmware)
    told["left_out"] = [_left_out(".gitignore"), _left_out("include/.gitkeep")]
    write_image(firmware, record=told)
    shown = _module(live, firmware)
    assert shown["firmware"]["image"]["state"] == "served"
    assert shown["firmware"]["scope"] == (
        design_files.FIRMWARE_LISTED
        + "the image's command built every file the merge committed but .gitignore, "
        "include/.gitkeep, which a build is not given, and the image's record names each"
    )
    # They are no source of the image and no file of the list.
    assert not [row for row in shown["files"] if row["file"].endswith(("ignore", "keep"))]


def test_an_image_whose_record_names_no_file_left_out_is_shown_as_before_the_field(
    firmware: Planted, live: Live
) -> None:
    folder = write_image(firmware)
    data = (folder / "firmware.image.json").read_bytes()
    assert b"left_out" not in data
    assert written.render(written.parse(data)) == data
    shown = _module(live, firmware)["firmware"]
    served = Path(__file__).resolve().parents[3] / "ui" / "src" / "api" / "served"
    kept = json.loads((served / "design-files-firmware.json").read_text(encoding="utf-8"))
    assert shown["scope"] == kept["firmware"]["scope"] == design_files.FIRMWARE_SCOPE
    assert set(shown["image"]) == set(kept["firmware"]["image"])


def test_a_record_of_another_commit_says_nothing_of_what_was_left_out(
    firmware: Planted, live: Live
) -> None:
    told = image_record(firmware, commit="b" * 40)
    told["left_out"] = [_left_out(".gitignore")]
    write_image(firmware, record=told)
    shown = _module(live, firmware)["firmware"]
    assert shown["image"]["state"] == "refused"
    assert shown["scope"] == design_files.FIRMWARE_LISTED + design_files.BUILDS


def test_the_image_is_held_to_the_last_merge_of_any_firmware_subtask_of_its_folder(
    firmware: Planted, live: Live
) -> None:
    """The rule the command builds by: a later firmware merge of the same folder is the commit."""
    run_dir = firmware.folder.parents[3]
    later = "b" * 40
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as log:
        last = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()][
            -1
        ]
        base = {k: last[k] for k in ("run_id", "gate_mode") if k in last}
        seq = int(last.get("seq", 0))
        appended: list[tuple[str, dict[str, object]]] = [
            (
                "subtask_planned",
                {
                    "assigned_role": "firmware",
                    "module_dir": firmware.module_dir,
                    "spec_path": ".physgate/specs/again.md",
                },
            ),
            ("merged", {"attempt": 1, "attempt_commit": "c" * 40, "merge_commit": later}),
        ]
        for at, (kind, extra) in enumerate(appended, start=1):
            line = {
                **base,
                "seq": seq + at,
                "ts": last["ts"],
                "kind": kind,
                "subtask_id": "firmware-again",
                **extra,
            }
            log.write(json.dumps(line) + "\n")
    write_image(firmware)
    image = _module(live, firmware)["firmware"]["image"]
    assert image["state"] == "refused" and "not this module's merge commit" in image["reason"]
    write_image(firmware, record=image_record(firmware, commit=later))
    assert _module(live, firmware)["firmware"]["image"]["state"] == "served"


def test_a_file_the_merge_commit_holds_and_the_merged_work_lacks_is_said_to_be_missing(
    firmware: Planted, live: Live
) -> None:
    write_image(firmware)
    (firmware.folder / "src" / "config.h").unlink()
    rows = {row["file"]: row for row in _module(live, firmware)["files"]}
    missing = rows["src/config.h"]
    assert (missing["state"], missing["sha256"], missing["size"]) == ("missing", None, None)
    assert missing["recorded"]["sha256"] == _sha256(LISTED["src/config.h"])
    assert "merged work does not" in missing["reason"]
    # A committed file outside the listed ones that does lie there is not added.
    assert "notes.txt" not in rows
    # Nothing is offered for it: no bytes of it are there to serve.
    offered = {one["file"] for one in _json(live, f"{API}/build-files")["files"]}
    assert not [one for one in offered if one.endswith("src/config.h")]
