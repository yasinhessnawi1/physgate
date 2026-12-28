"""A run's design files are read from its modules' own folders, and shown as recorded.

The files here are real ones: what a scripted run of the real loop left when its mechanical and
its electrical module merged, planted in the merged work of a run the real loop made, under the
module directories that run's own plan lines name. The routes are asked over a live server on
loopback, so every row reads the answer a page would get, headers included.

Four things are held. What is shown is what the module recorded: every quantity with its unit,
the report's own words, the netlist's own nets, the parts list's own lines. A file whose bytes
are not the ones a record names is said to be changed, and a file no record names is said to
have no record. Nothing is read outside a module's folder: not through a link, not by a name a
record gives with a separator, not from a folder that only looks like ``exports``. And a picture
of a schematic is served only through its record, in the run's folder of pictures: the record
read closed, the picture's bytes and the module's schematic the ones it names, and the bytes a
plain drawing or exactly what KiCad's plotter writes. The picture here is one KiCad 10.0.8 made;
each forbidden thing is put into that same file, and with the check taken out the same hostile
file is served.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ui_design_files_rig import (
    BRACKET,
    CIRCUIT,
    FIXTURE,
    KICAD_S_OWN_BYTES,
    KICAD_S_OWN_STYLES,
    PART,
    PLAIN_IMAGE,
    REAL_PICTURE,
    WIRING,
    Planted,
    edit_json,
    merge_commit,
    picture_folder,
    planned,
    plant_modules,
    record_exports,
    with_inserted,
    write_picture,
)
from ui_rig import RECORDER, Live, context_over, evaluation_rig, fake_ui, serving, write_run

from physgate.build.schematics import record as written
from physgate.orchestrator.events import (
    SubtaskPlanned,
    SubtaskRestarted,
    SupersededPass,
    read_events,
)
from physgate.orchestrator.merge import RunGit
from physgate.ui import design_files
from physgate.ui.routes import PARAMETERS
from physgate.ui.server import SECURITY_HEADERS
from physgate.ui.table import ROUTES

REPO = Path(__file__).resolve().parents[3]
RUN = "run-made"
BASE = f"/api/runs/0/{RUN}/design-files"
#: A string a hostile or outside file carries, which no answer may send back.
MARKER = b"HOSTILE-MARKER-41c9"
RECORD = json.loads((FIXTURE / BRACKET / f"{PART}.result.json").read_text())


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
def modules(run_dir: Path) -> dict[str, Planted]:
    """The slice's two modules in the run's merged work."""
    return plant_modules(run_dir)


@pytest.fixture
def live(tmp_path: Path, run_dir: Path, modules: dict[str, Planted]) -> Iterator[Live]:
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        yield server


def _get(live: Live, target: str) -> tuple[int, dict[str, str], bytes]:
    return live.request("GET", target)


def _json(live: Live, target: str) -> Any:  # noqa: ANN401 - a route's JSON answer
    status, _, body = _get(live, target)
    assert status == 200, (target, status, body[:300])
    return json.loads(body)


def _module(live: Live, planted: Planted) -> Any:  # noqa: ANN401 - a route's JSON answer
    return _json(live, f"{BASE}/{planted.subtask}")


def _rows(shown: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["file"]: row for row in shown["files"]}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# -- what is shown is what the module recorded ---------------------------------------------------


def test_the_listing_names_each_module_that_holds_design_files_and_a_run_with_none_lists_none(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    write_run(run_dir.parent / "run-bare", "run-bare")
    listed = _json(live, BASE)
    assert listed["folder"] == "worktrees/_integration"
    assert [row["subtask"] for row in listed["modules"]] == [
        modules[BRACKET].subtask,
        modules[WIRING].subtask,
    ]
    bracket, wiring = listed["modules"]
    assert (bracket["state"], bracket["parts"], bracket["circuits"]) == ("read", [PART], [])
    assert (wiring["state"], wiring["parts"], wiring["circuits"]) == ("read", [], [CIRCUIT])
    assert (bracket["changed"], wiring["changed"]) == (0, 0)
    assert bracket["module_dir"] == modules[BRACKET].module_dir
    assert bracket["folder"] == f"worktrees/_integration/{modules[BRACKET].module_dir}"
    assert bracket["name"] == modules[BRACKET].module_dir.rpartition("/")[2]
    # The role and the merge are the run's own log lines.
    roles = {
        e.subtask_id: e.assigned_role
        for e in read_events(run_dir / "events.jsonl")
        if isinstance(e, SubtaskPlanned)
    }
    assert bracket["role"] == roles[bracket["subtask"]]
    assert bracket["merge"]["attempt"] >= 1
    assert re.fullmatch(r"[0-9a-f]{40}", bracket["merge"]["commit"])
    assert _json(live, "/api/runs/0/run-bare/design-files") == {
        "folder": "worktrees/_integration",
        "modules": [],
    }


def test_a_planned_module_that_holds_no_design_file_is_not_listed_and_answers_not_found(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    shutil.rmtree(modules[WIRING].folder)
    modules[WIRING].folder.mkdir()
    (modules[WIRING].folder / "notes.md").write_text("nothing made yet\n")
    assert [row["subtask"] for row in _json(live, BASE)["modules"]] == [modules[BRACKET].subtask]
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}")[0] == 404
    assert _get(live, f"{BASE}/no-such-module")[0] == 404
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0] == 404


def _restarted(run_dir: Path, old: str, new: str, superseded: tuple[SupersededPass, ...]) -> None:
    """Write the line of a person's restart of ``old`` at the end of the run's log."""
    log = run_dir / "events.jsonl"
    last = read_events(log)[-1]
    note = "with a wider bracket"
    line = SubtaskRestarted(
        seq=last.seq + 1,
        ts=last.ts,
        run_id=last.run_id,
        gate_mode=last.gate_mode,
        subtask_id=old,
        successor=new,
        spec_path=f"specs/{new}.md",
        spec_sha256="a" * 64,
        number=1,
        by="kari",
        os_user="kari",
        note=note,
        note_sha256=hashlib.sha256(note.encode()).hexdigest(),
        parent="b" * 40,
        commit="c" * 40,
        superseded=superseded,
        holds_closed=(),
        integration_reset=False,
        proposal_sha256="d" * 64,
    )
    with log.open("a", encoding="utf-8") as out:
        out.write(line.model_dump_json() + "\n")


def _unmerged(run_dir: Path, *subtasks: str) -> None:
    """Take the merge lines of ``subtasks`` out of the log, as of modules that never merged."""
    log = run_dir / "events.jsonl"
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    first = events[0]["seq"]
    left = [e for e in events if e["kind"] != "merged" or e["subtask_id"] not in subtasks]
    kept = [json.dumps({**e, "seq": first + n}) + "\n" for n, e in enumerate(left)]
    log.write_text("".join(kept), encoding="utf-8")


def test_a_module_started_again_is_listed_once_as_the_subtask_that_took_its_place(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    old, other = modules[BRACKET].subtask, modules[WIRING].subtask
    _unmerged(run_dir, old, other)
    taken = SupersededPass(
        subtask_id=other, successor="other-2", spec_path="specs/other-2.md", spec_sha256="e" * 64
    )
    _restarted(run_dir, old, "again-2", (taken,))
    rows = _json(live, BASE)["modules"]
    # Each at its predecessor's place in the plan, over the same folder.
    assert [(row["subtask"], row["module_dir"]) for row in rows] == [
        ("again-2", modules[BRACKET].module_dir),
        ("other-2", modules[WIRING].module_dir),
    ]
    assert _get(live, f"{BASE}/{old}")[0] == 404
    assert _json(live, f"{BASE}/again-2")["parts"]
    # Started again a second time, it is still one module at the same place.
    _restarted(run_dir, "again-2", "again-3", ())
    assert [row["subtask"] for row in _json(live, BASE)["modules"]] == ["again-3", "other-2"]


def test_a_replaced_subtask_that_merged_is_still_listed_with_its_merge(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    old = modules[BRACKET].subtask
    _restarted(run_dir, old, "again-2", ())
    rows = {row["subtask"]: row["merge"] for row in _json(live, BASE)["modules"]}
    assert rows[old] is not None
    assert rows["again-2"] is None


def test_a_part_is_its_result_record_every_quantity_with_its_unit_as_recorded(
    modules: dict[str, Planted], live: Live
) -> None:
    shown = _module(live, modules[BRACKET])
    (part,) = shown["parts"]
    assert shown["circuits"] == []
    assert (part["part"], part["state"]) == (PART, "read")
    assert part["record_file"] == f"{PART}.result.json"
    assert part["record_sha256"] == _sha256(modules[BRACKET].folder / f"{PART}.result.json")
    assert part["geometry_hash"] == RECORD["geometry_hash"]
    values = {q["name"]: q for q in part["values"]}
    assert set(values) == {
        "mass",
        "volume",
        "centre_of_mass",
        "inertia",
        "bounding_box.low_corner",
        "bounding_box.high_corner",
    }
    for name, recorded in (
        ("mass", RECORD["values"]["mass"]),
        ("volume", RECORD["values"]["volume"]),
        ("centre_of_mass", RECORD["values"]["centre_of_mass"]),
        ("inertia", RECORD["values"]["inertia"]),
        ("bounding_box.low_corner", RECORD["values"]["bounding_box"]["low_corner"]),
        ("bounding_box.high_corner", RECORD["values"]["bounding_box"]["high_corner"]),
    ):
        assert values[name]["value"] == recorded["value"], name
        assert values[name]["unit"] == recorded["unit"], name
    assert values["mass"]["unit"] == "kg"
    assert values["inertia"]["notes"] == {
        "about": RECORD["values"]["inertia"]["about"],
        "axes": RECORD["values"]["inertia"]["axes"],
    }
    (density,) = part["inputs"]
    assert (density["name"], density["value"], density["unit"]) == ("density", 2700.0, "kg/m**3")
    assert density["notes"] == {"source": RECORD["inputs"]["density"]["source"]}
    assert part["libraries"] == [
        {"name": name, "version": version} for name, version in sorted(RECORD["libraries"].items())
    ]
    assert part["exports"] == [f"exports/{PART}.step", f"exports/{PART}.stl"]


def test_a_part_s_step_and_stl_are_named_by_size_and_sha256_and_match_what_the_record_names(
    modules: dict[str, Planted], live: Live
) -> None:
    rows = _rows(_module(live, modules[BRACKET]))
    assert list(rows) == [f"exports/{PART}.step", f"exports/{PART}.stl"]
    for entry in RECORD["exports"]:
        row = rows[entry["file"]]
        on_disk = modules[BRACKET].folder / entry["file"]
        assert row["state"] == "matches"
        assert row["sha256"] == _sha256(on_disk) == entry["sha256"]
        assert row["size"] == {"value": on_disk.stat().st_size, "unit": "byte"} == entry["size"]
        assert row["recorded"] == {
            "sha256": entry["sha256"],
            "size": entry["size"],
            "by": f"{PART}.result.json",
        }


def test_a_doctored_export_is_said_to_be_changed_since_recorded_with_both_digests(
    modules: dict[str, Planted], live: Live
) -> None:
    step = modules[BRACKET].folder / "exports" / f"{PART}.step"
    step.write_bytes(step.read_bytes().replace(b"Open CASCADE Model", b"Another model here"))
    assert step.stat().st_size == RECORD["exports"][0]["size"]["value"]
    shown = _module(live, modules[BRACKET])
    row = _rows(shown)[f"exports/{PART}.step"]
    assert row["state"] == "changed"
    assert row["sha256"] == _sha256(step) != row["recorded"]["sha256"]
    assert row["recorded"]["sha256"] == RECORD["exports"][0]["sha256"]
    assert _rows(shown)[f"exports/{PART}.stl"]["state"] == "matches"
    (listed, _) = _json(live, BASE)["modules"]
    assert listed["changed"] == 1


def test_a_record_doctored_to_name_other_bytes_does_not_make_the_file_read_as_recorded(
    modules: dict[str, Planted], live: Live
) -> None:
    def other(record: dict[str, Any]) -> None:
        record["exports"][1]["size"]["value"] += 1

    edit_json(modules[BRACKET].folder / f"{PART}.result.json", other)
    rows = _rows(_module(live, modules[BRACKET]))
    assert rows[f"exports/{PART}.stl"]["state"] == "changed"
    assert rows[f"exports/{PART}.step"]["state"] == "matches"


def test_an_export_the_record_names_that_is_not_there_is_said_to_be_missing(
    modules: dict[str, Planted], live: Live
) -> None:
    (modules[BRACKET].folder / "exports" / f"{PART}.stl").unlink()
    row = _rows(_module(live, modules[BRACKET]))[f"exports/{PART}.stl"]
    assert (row["state"], row["size"], row["sha256"]) == ("missing", None, None)
    assert row["recorded"]["sha256"] == RECORD["exports"][1]["sha256"]


def test_an_export_no_record_names_is_said_to_have_no_record(
    modules: dict[str, Planted], live: Live
) -> None:
    extra = modules[BRACKET].folder / "exports" / "note.txt"
    extra.write_text("written by hand\n")
    row = _rows(_module(live, modules[BRACKET]))["exports/note.txt"]
    assert (row["state"], row["recorded"]) == ("not_recorded", None)
    assert row["sha256"] == _sha256(extra)


@pytest.mark.parametrize(
    ("spoil", "said"),
    [
        (lambda r: r["values"].__setitem__("mass", 0.0039), "mass is a bare value"),
        (lambda r: r["values"]["mass"].pop("unit"), "mass has no unit"),
        (lambda r: r["values"]["mass"].__setitem__("unit", " "), "mass has no unit"),
        (lambda r: r["values"]["mass"].__setitem__("value", "heavy"), "mass is not a finite"),
        (lambda r: r["values"]["mass"].__setitem__("value", True), "mass is not a finite"),
        (lambda r: r.__setitem__("part", "another_part"), "not the one its file is named for"),
        (lambda r: r.__setitem__("schema", 2), "a layout this view does not read"),
        (lambda r: r.__setitem__("geometry_hash", ""), "no geometry hash"),
    ],
)
def test_a_record_with_a_bare_number_or_of_another_part_is_refused_with_its_reason(
    modules: dict[str, Planted], live: Live, spoil: Any, said: str
) -> None:
    edit_json(modules[BRACKET].folder / f"{PART}.result.json", spoil)
    shown = _module(live, modules[BRACKET])
    (part,) = shown["parts"]
    assert part["state"] == "refused"
    assert said in part["reason"]
    assert "values" not in part and "geometry_hash" not in part
    # The files are still listed, each against what the record names.
    assert f"exports/{PART}.step" in _rows(shown)


def test_a_record_that_is_not_json_is_its_own_refused_part_and_the_files_have_no_record(
    modules: dict[str, Planted], live: Live
) -> None:
    (modules[BRACKET].folder / f"{PART}.result.json").write_text("{not json\n")
    shown = _module(live, modules[BRACKET])
    (part,) = shown["parts"]
    assert (part["state"], part["reason"]) == ("refused", "the record is not JSON")
    assert {row["state"] for row in shown["files"]} == {"not_recorded"}


# -- an electrical module -----------------------------------------------------------------------


def _no_picture(planted: Planted) -> dict[str, Any]:
    folder = f"schematics/{planted.module_dir}"
    return {
        "file": f"{folder}/{CIRCUIT}.svg",
        "record": f"{folder}/{CIRCUIT}.picture.json",
        "state": "none",
        "reason": None,
        "kicad_version": None,
        "commit": None,
        "sha256": None,
    }


def test_a_schematic_with_no_picture_made_is_named_by_size_and_sha256_and_never_drawn(
    modules: dict[str, Planted], live: Live
) -> None:
    shown = _module(live, modules[WIRING])
    (circuit,) = shown["circuits"]
    assert shown["parts"] == []
    assert (circuit["name"], circuit["schematic"]) == (CIRCUIT, f"{CIRCUIT}.kicad_sch")
    assert circuit["image"] == _no_picture(modules[WIRING])
    row = _rows(shown)[f"{CIRCUIT}.kicad_sch"]
    source = modules[WIRING].folder / f"{CIRCUIT}.kicad_sch"
    assert row["state"] == "not_recorded"
    assert row["sha256"] == _sha256(source)
    assert row["size"] == {"value": source.stat().st_size, "unit": "byte"}
    status, headers, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert status == 404
    assert headers["content-type"].startswith("application/json")
    # The source file itself is never sent by any route.
    assert b"kicad_sch (" not in body and b"(kicad_sch" not in body


def test_the_rules_check_is_the_report_s_own_counts_and_its_date_is_said_to_be_the_fixed_one(
    modules: dict[str, Planted], live: Live
) -> None:
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    report = json.loads((FIXTURE / WIRING / "exports" / f"{CIRCUIT}.erc.json").read_text())
    checked = circuit["rules_check"]
    assert checked["state"] == "read"
    assert checked["file"] == f"exports/{CIRCUIT}.erc.json"
    assert (checked["errors"], checked["warnings"], checked["total"]) == (0, 0, 0)
    assert (checked["findings"], checked["exclusions"], checked["by_severity"]) == ([], [], [])
    assert checked["sheets"] == 1
    assert checked["tool_version"] == report["kicad_version"]
    assert checked["source"] == f"{CIRCUIT}.kicad_sch"
    assert (checked["date"], checked["date_is_fixed"]) == ("2000-01-01T00:00:00", True)
    # The checks the report says it left out, under their own name: they are not exclusions.
    assert checked["ignored_checks"] == report["ignored_checks"]
    assert len(checked["ignored_checks"]) == 4


def test_a_report_s_errors_warnings_and_each_exclusion_with_its_reason_are_listed_as_worded(
    modules: dict[str, Planted], live: Live
) -> None:
    def findings(report: dict[str, Any]) -> None:
        report["date"] = "2026-11-30T19:54:00"
        report["sheets"][0]["violations"] = [
            {
                "type": "pin_not_connected",
                "severity": "error",
                "description": "Pin not connected",
                "items": [{"description": "Symbol J1 Pin 1"}],
            },
            {
                "type": "lib_symbol_mismatch",
                "severity": "warning",
                "description": "Symbol does not match the library",
                "items": [],
            },
            {
                "type": "pin_not_driven",
                "severity": "error",
                "excluded": True,
                "comment": "the supply comes in on J2, which the sheet cannot mark as a source",
                "description": "Input pin not driven",
                "items": [{"description": "Symbol C1 Pin 1"}],
            },
            {
                "type": "label_dangling",
                "severity": "exclusion",
                "description": "Label not connected",
                "items": [],
            },
        ]

    edit_json(modules[WIRING].folder / "exports" / f"{CIRCUIT}.erc.json", findings)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    checked = circuit["rules_check"]
    assert (checked["errors"], checked["warnings"], checked["total"]) == (1, 1, 4)
    assert checked["by_severity"] == [
        {"severity": "error", "count": 1},
        {"severity": "exclusion", "count": 2},
        {"severity": "warning", "count": 1},
    ]
    assert [(f["severity"], f["type"], f["items"]) for f in checked["findings"]] == [
        ("error", "pin_not_connected", ["Symbol J1 Pin 1"]),
        ("warning", "lib_symbol_mismatch", []),
    ]
    assert [(e["type"], e["reason"]) for e in checked["exclusions"]] == [
        ("pin_not_driven", "the supply comes in on J2, which the sheet cannot mark as a source"),
        ("label_dangling", None),
    ]
    # A date that is not the helper's stamp is shown as a date, never called fixed.
    assert (checked["date"], checked["date_is_fixed"]) == ("2026-11-30T19:54:00", False)


def test_the_netlist_is_a_connection_table_of_the_file_s_own_nets(
    modules: dict[str, Planted], live: Live
) -> None:
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    netlist = circuit["netlist"]
    assert netlist["state"] == "read"
    assert netlist["file"] == f"exports/{CIRCUIT}.net"
    assert (netlist["components"], netlist["nets_total"]) == (3, 3)
    assert (netlist["date"], netlist["date_is_fixed"]) == ("2000-01-01T00:00:00", True)
    assert netlist["source"] == f"{CIRCUIT}.kicad_sch"
    assert netlist["tool"] == "Eeschema 10.0.8"
    joined = {
        net["name"]: [(c["reference"], c["pin"]) for c in net["connections"]]
        for net in netlist["nets"]
    }
    assert joined == {
        "/5V": [("C1", "1"), ("J1", "3"), ("J2", "3")],
        "/GND": [("C1", "2"), ("J1", "2"), ("J2", "2")],
        "/SENSOR_OUT": [("J1", "1"), ("J2", "1")],
    }
    (first, *_) = netlist["nets"][0]["connections"]
    assert first == {"reference": "C1", "pin": "1", "function": "", "type": "passive"}


def test_a_netlist_cut_at_its_cap_says_how_many_pins_each_net_and_the_whole_file_join(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(design_files, "MAX_CONNECTIONS", 4)
    monkeypatch.setattr(design_files, "MAX_NETS", 2)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    netlist = circuit["netlist"]
    told = [(n["name"], len(n["connections"]), n["connections_total"]) for n in netlist["nets"]]
    assert told == [("/5V", 3, 3), ("/GND", 1, 3)]
    # The two pins of the net past the cap are counted too.
    assert (netlist["connections_total"], netlist["nets_total"]) == (8, 3)


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (b"(export (nets (net (name x)))", "not one s-expression"),
        (b"(export) (more)", "not one s-expression"),
        (b"(export \x00)", "not one s-expression"),
        (b"(design (nets))", "its outermost list is not an export"),
        (b"(" * 80 + b"export" + b")" * 80, "nests too deep"),
    ],
)
def test_a_netlist_that_is_not_one_is_refused_alone_with_its_reason(
    modules: dict[str, Planted], live: Live, body: bytes, said: str
) -> None:
    (modules[WIRING].folder / "exports" / f"{CIRCUIT}.net").write_bytes(body)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["netlist"]["state"] == "refused"
    assert said in circuit["netlist"]["reason"]
    assert "nets" not in circuit["netlist"]
    # The other exports are still read.
    assert circuit["parts_list"]["state"] == circuit["rules_check"]["state"] == "read"


def test_a_netlist_is_read_as_text_whatever_it_holds_and_nothing_in_it_runs(
    modules: dict[str, Planted], live: Live
) -> None:
    hostile = (
        b'(export (design (source "a\\"b") (date "then") (tool "__import__(\'os\')"))'
        b'(nets (net (code "1") (name "<script>x</script>") (node (ref "R1") (pin "1")))))'
    )
    (modules[WIRING].folder / "exports" / f"{CIRCUIT}.net").write_bytes(hostile)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    netlist = circuit["netlist"]
    assert netlist["state"] == "read"
    assert netlist["source"] == 'a"b'
    assert netlist["tool"] == "__import__('os')"
    assert (netlist["date"], netlist["date_is_fixed"]) == ("then", False)
    assert netlist["nets"] == [
        {
            "name": "<script>x</script>",
            "code": "1",
            "connections": [{"reference": "R1", "pin": "1", "function": "", "type": ""}],
            "connections_total": 1,
        }
    ]


def test_the_parts_list_is_the_table_as_recorded_and_says_no_part_number_is_recorded(
    modules: dict[str, Planted], live: Live
) -> None:
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    parts = circuit["parts_list"]
    assert parts["state"] == "read"
    assert parts["columns"] == ["Reference", "Value", "Footprint", "Quantity", "DNP"]
    assert [row[:2] + [row[3]] for row in parts["rows"]] == [
        ["C1", "10u", "1"],
        ["J1", "S3B-PH-K-S", "1"],
        ["J2", "A0_GND_5V", "1"],
    ]
    assert parts["rows_total"] == 3
    assert parts["part_number_column"] is None
    # No verdict of the bill-of-materials check is shown, and the answer says why. The run
    # asks nothing about parts, so the check has no line to list beside the list either.
    assert parts["bill_of_materials"] == {
        "state": "not_joined",
        "reason": design_files.BOM_NOT_JOINED,
        "label": design_files.EXAMPLE_PRICES,
        "label_means": design_files.EXAMPLE_PRICES_MEAN,
        "key": design_files.BOM_KEY,
        "lines_total": 0,
        "rows": [],
        "unmatched": [],
        "unmatched_total": 0,
    }


def test_a_parts_list_that_records_a_part_number_names_its_column(
    modules: dict[str, Planted], live: Live
) -> None:
    (modules[WIRING].folder / "exports" / f"{CIRCUIT}.csv").write_text(
        '"Reference","Value","MPN","Quantity"\n"C1","10u","GRM21BR61A106KE19L","1"\n"J1","x"\n'
    )
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    parts = circuit["parts_list"]
    assert parts["part_number_column"] == "MPN"
    assert parts["rows"] == [["C1", "10u", "GRM21BR61A106KE19L", "1"], ["J1", "x", "", ""]]


def test_a_schematic_s_exports_have_no_record_of_their_bytes_unless_the_module_kept_one(
    modules: dict[str, Planted], live: Live
) -> None:
    """The slice's module kept no record of its exports; one that did is held to it."""
    names = (f"exports/{CIRCUIT}.net", f"exports/{CIRCUIT}.csv")
    rows = _rows(_module(live, modules[WIRING]))
    assert {rows[name]["state"] for name in (*names, f"exports/{CIRCUIT}.erc.json")} == {
        "not_recorded"
    }
    record_exports(modules[WIRING].folder, names)
    rows = _rows(_module(live, modules[WIRING]))
    assert {rows[name]["state"] for name in names} == {"matches"}
    assert rows[names[0]]["recorded"]["by"] == f"{CIRCUIT}_exports.result.json"
    assert rows[f"exports/{CIRCUIT}.erc.json"]["state"] == "not_recorded"
    with (modules[WIRING].folder / names[1]).open("a") as handle:
        handle.write('"R9","1k","","1",""\n')
    shown = _module(live, modules[WIRING])
    assert _rows(shown)[names[1]]["state"] == "changed"
    # The changed list is still shown, as it lies now: the page says it changed beside it.
    assert shown["circuits"][0]["parts_list"]["rows"][-1][0] == "R9"
    # A record of the circuit helper's kind is no part.
    assert shown["parts"] == []


# -- nothing is read outside a module's folder --------------------------------------------------


def _outside(run_dir: Path) -> Path:
    """A file outside every root, holding the marker."""
    outside = run_dir.parent.parent / "outside"
    outside.mkdir(exist_ok=True)
    target = outside / "target"
    target.write_bytes(MARKER + b"\n")
    return target


@pytest.mark.parametrize(
    "named",
    [
        "../../../../outside/target",
        "exports/../../../../../outside/target",
        "exports/sub/deeper.step",
        "/etc/hosts",
        "exports/.hidden",
        "exports\\sensor_bracket.step",
        "",
    ],
)
def test_a_file_a_record_names_outside_the_module_is_never_opened(
    run_dir: Path, modules: dict[str, Planted], live: Live, named: str
) -> None:
    target = _outside(run_dir)

    def away(record: dict[str, Any]) -> None:
        record["exports"][0]["file"] = named

    edit_json(modules[BRACKET].folder / f"{PART}.result.json", away)
    with RECORDER.recording():
        status, _, body = _get(live, f"{BASE}/{modules[BRACKET].subtask}")
    assert status == 200
    assert MARKER not in body
    row = _rows(json.loads(body))[named]
    assert (row["state"], row["size"], row["sha256"]) == ("refused", None, None)
    assert "more than a plain name" in row["reason"]
    inside = str(modules[BRACKET].folder.resolve())
    strayed = [
        p
        for p in RECORDER.opened
        if p.endswith(("target", "hosts", "deeper.step", ".hidden")) and inside not in p
    ]
    assert strayed == []
    assert str(target.resolve()) not in {str(Path(p).resolve()) for p in RECORDER.opened}


def test_a_folder_that_only_looks_like_exports_by_letter_case_is_never_read(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    """``Exports`` is not ``exports``, on a volume that folds case too."""
    for planted in modules.values():
        (planted.folder / "exports").rename(planted.folder / "Exports")
    (modules[WIRING].folder / "Exports" / f"{CIRCUIT}.svg").write_bytes(PLAIN_IMAGE)
    with RECORDER.recording():
        bracket = _module(live, modules[BRACKET])
        wiring = _module(live, modules[WIRING])
        image = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert {row["state"] for row in bracket["files"]} == {"missing"}
    assert [row["file"] for row in wiring["files"]] == [f"{CIRCUIT}.kicad_sch"]
    (circuit,) = wiring["circuits"]
    for export in ("image", "rules_check", "netlist", "parts_list"):
        assert circuit[export]["state"] == "none", export
    assert image[0] == 404
    opened = [p for p in RECORDER.opened if "/Exports/" in p or "/exports/" in p]
    assert opened == []


def test_a_module_directory_that_climbs_out_of_the_run_is_never_a_module(
    run_dir: Path, modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = _outside(run_dir)
    (target.parent / f"{PART}.result.json").write_bytes(
        (FIXTURE / BRACKET / f"{PART}.result.json").read_bytes()
    )
    events = read_events(run_dir / "events.jsonl")
    for climbing in ("../../../outside", "modules/../../../../outside", "modules/.git", "."):
        forged = [
            e.model_copy(update={"module_dir": climbing})
            if isinstance(e, SubtaskPlanned) and e.subtask_id == modules[BRACKET].subtask
            else e
            for e in events
        ]
        monkeypatch.setattr(design_files, "read_events", lambda path, held=forged: held)
        with RECORDER.recording():
            listed = _json(live, BASE)
            status, _, body = _get(live, f"{BASE}/{modules[BRACKET].subtask}")
        assert [row["subtask"] for row in listed["modules"]] == [modules[WIRING].subtask]
        assert status == 404, (climbing, body[:200])
        assert MARKER not in body
        assert [p for p in RECORDER.opened if "/outside/" in p] == []
        assert [p for p in RECORDER.listed if p.endswith("/outside")] == []
        # The module is dropped where the plan is read, before any folder is looked at.
        context = context_over(run_dir.parent, ui_root=fake_ui(run_dir.parent.parent / "ui-plan"))
        kept = [p.subtask for p in design_files._planned(context, run_dir)]  # noqa: SLF001
        assert kept == [modules[WIRING].subtask], climbing
        shutil.rmtree(run_dir.parent.parent / "ui-plan")
    assert not design_files._plain_directory("modules/../x")  # noqa: SLF001
    assert design_files._plain_directory("modules/bracket")  # noqa: SLF001


@pytest.mark.parametrize("linked", ["record", "export", "exports folder", "module folder"])
def test_a_link_inside_the_run_is_refused_and_never_followed(
    run_dir: Path, modules: dict[str, Planted], live: Live, linked: str
) -> None:
    folder = modules[BRACKET].folder
    kept = run_dir / "kept"
    kept.mkdir()
    if linked == "record":
        path = folder / f"{PART}.result.json"
        shutil.move(path, kept / "moved-record")
        path.symlink_to(kept / "moved-record")
    elif linked == "export":
        path = folder / "exports" / f"{PART}.step"
        shutil.move(path, kept / "part.step")
        path.symlink_to(kept / "part.step")
    elif linked == "exports folder":
        shutil.move(folder / "exports", kept / "exports")
        (folder / "exports").symlink_to(kept / "exports")
    else:
        shutil.move(folder, kept / "module")
        folder.symlink_to(kept / "module")
    with RECORDER.recording():
        status, _, body = _get(live, f"{BASE}/{modules[BRACKET].subtask}")
        listed = _json(live, BASE)
    assert [p for p in RECORDER.opened if "/kept/" in p] == []
    if linked == "export":
        # One file's link is that file's refusal; the rest of the module is still shown.
        assert status == 200
        row = _rows(json.loads(body))[f"exports/{PART}.step"]
        assert (row["state"], row["sha256"]) == ("refused", None)
        assert row["reason"] == "a link in a module's folder is not followed"
    else:
        assert status == 422, body[:200]
        answer = json.loads(body)
        assert answer["error"] == "a link in a module's folder is not followed"
        assert answer["file"].startswith("worktrees/_integration/")
        (row, _) = listed["modules"]
        assert (row["state"], row["reason"]) == ("refused", answer["error"])


@pytest.mark.parametrize("linked", ["record", "export", "schematic", "report"])
def test_a_link_out_of_the_roots_is_refused_by_the_allowlist_and_never_opened(
    run_dir: Path, modules: dict[str, Planted], live: Live, linked: str
) -> None:
    target = _outside(run_dir)
    planted = modules[BRACKET if linked in ("record", "export") else WIRING]
    path = {
        "record": planted.folder / f"{PART}.result.json",
        "export": planted.folder / "exports" / f"{PART}.step",
        "schematic": planted.folder / f"{CIRCUIT}.kicad_sch",
        "report": planted.folder / "exports" / f"{CIRCUIT}.erc.json",
    }[linked]
    path.unlink()
    path.symlink_to(target)
    with RECORDER.recording():
        answers = [
            _get(live, f"{BASE}/{planted.subtask}"),
            _get(live, f"{BASE}/{planted.subtask}/schematic"),
        ]
        listed = _get(live, BASE)
    for status, _, body in answers:
        assert status == 403, body[:200]
        assert MARKER not in body
        assert str(run_dir.parent.parent) not in body.decode()
    assert listed[0] == 200 and MARKER not in listed[2]
    real = str(target.resolve())
    assert [p for p in RECORDER.opened if str(Path(p).resolve()) == real] == []


def test_merged_work_that_is_a_link_out_of_the_roots_is_refused_before_anything_in_it_is_listed(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    """The link is refused where the walk meets it: no folder beyond it is even listed."""
    away = run_dir.parent.parent / "outside" / "merged"
    away.parent.mkdir(exist_ok=True)
    merged = run_dir / "worktrees" / "_integration"
    shutil.move(merged, away)
    merged.symlink_to(away)
    with RECORDER.recording():
        status, _, body = _get(live, f"{BASE}/{modules[BRACKET].subtask}")
        listed = _json(live, BASE)
    assert status == 403, body[:200]
    assert [row["state"] for row in listed["modules"]] == ["refused", "refused"]
    beyond = (str(merged), str(away), os.path.realpath(away))
    assert [p for p in RECORDER.listed if p.startswith(beyond)] == []
    assert [p for p in RECORDER.opened if p.startswith(beyond)] == []


def test_a_file_with_a_second_name_outside_the_roots_is_refused_and_never_sent(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    """A hard link is no link to look at: only the allowlist's own test tells it, on every file."""
    target = _outside(run_dir)
    parts_list = modules[WIRING].folder / "exports" / f"{CIRCUIT}.csv"
    parts_list.unlink()
    os.link(target, parts_list)
    for route in (
        f"{BASE}/{modules[WIRING].subtask}",
        f"{BASE}/{modules[WIRING].subtask}/schematic",
    ):
        status, _, body = _get(live, route)
        assert status == 403, (route, body[:200])
        assert MARKER not in body
    listed = _get(live, BASE)
    assert listed[0] == 200 and MARKER not in listed[2]


def test_no_answer_names_a_path_of_the_machine(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    for target in (BASE, *(f"{BASE}/{planted.subtask}" for planted in modules.values())):
        status, headers, body = _get(live, target)
        assert status == 200
        assert headers["cache-control"] == "no-store"
        assert str(run_dir.parent.parent).encode() not in body
        assert b"/Users/" not in body and b"/private/" not in body and b"/tmp/" not in body


def test_a_part_names_its_drawing_only_when_the_run_s_drawings_folder_holds_its_record(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    def drawn() -> bool:
        (part,) = _module(live, modules[BRACKET])["parts"]
        return bool(part["drawing"]["exists"])

    assert drawn() is False
    folder = run_dir / "drawings" / PART
    folder.mkdir(parents=True)
    assert drawn() is False
    record = folder / f"{PART}.drawing.json"
    record.write_text("{}\n")
    with RECORDER.recording():
        assert drawn() is True
    # Only its presence is told: the drawing is another view's to read.
    assert [p for p in RECORDER.opened if p.endswith(".drawing.json")] == []
    record.unlink()
    record.symlink_to(folder.parent.parent / "run.json")
    assert drawn() is False


# -- a picture of the schematic is served only through its record, and only when plain -----------


def _served(planted: Planted, data: bytes) -> dict[str, Any]:
    return {
        **_no_picture(planted),
        "state": "served",
        "kicad_version": "10.0.8",
        "commit": merge_commit(planted),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def test_the_picture_kicad_made_is_served_as_its_bytes_as_an_image_and_says_what_made_it(
    modules: dict[str, Planted], live: Live
) -> None:
    write_picture(modules[WIRING])
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"] == _served(modules[WIRING], REAL_PICTURE)
    status, headers, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert status == 200
    assert body == REAL_PICTURE
    # The encoding is said, so a browser cannot choose another reading of the bytes.
    assert headers["content-type"] == "image/svg+xml; charset=utf-8"
    assert headers["x-content-type-options"] == "nosniff"
    policy = headers["content-security-policy"]
    assert policy == SECURITY_HEADERS["Content-Security-Policy"]
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    assert headers["cache-control"] == "no-store"


def test_a_picture_in_the_plain_vocabulary_alone_is_served_through_its_record_too(
    modules: dict[str, Planted], live: Live
) -> None:
    write_picture(modules[WIRING], PLAIN_IMAGE)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"] == _served(modules[WIRING], PLAIN_IMAGE)
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[2] == PLAIN_IMAGE


def test_the_real_picture_holds_what_kicad_writes_so_the_rows_below_are_of_a_real_file() -> None:
    """The fixture is KiCad's: its paint is in attributes, its text is hidden text, no style."""
    assert design_files.svg_refusal(REAL_PICTURE) is None
    for mark in (b'<g fill="none" stroke="#', b"stroke-width=", b"textLength=", b"stroked-text"):
        assert mark in REAL_PICTURE, mark
    assert b"style" not in REAL_PICTURE
    # And KiCad's own bytes do carry styles: the row that refuses them refuses something real.
    assert KICAD_S_OWN_STYLES.count(b' style="') > 30
    # KiCad's strokes, its text's above all, joined into lines: tens of paths, each a long line.
    assert REAL_PICTURE.count(b"<path ") > 50 and REAL_PICTURE.count(b'"/>\n') > 20


def test_an_image_file_in_a_module_s_own_exports_is_listed_and_never_served(
    modules: dict[str, Planted], live: Live
) -> None:
    """No record says what made it: a role could have written any drawing under that name."""
    (modules[WIRING].folder / "exports" / f"{CIRCUIT}.svg").write_bytes(REAL_PICTURE)
    shown = _module(live, modules[WIRING])
    assert _rows(shown)[f"exports/{CIRCUIT}.svg"]["state"] == "not_recorded"
    assert shown["circuits"][0]["image"] == _no_picture(modules[WIRING])
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0] == 404


_BITMAP = b"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEElEQVQI"
#: A document type and an entity in two-byte text: every other byte is NUL, which is valid UTF-8
#: and holds none of the byte strings a one-byte search looks for, and a parser finds the
#: encoding by itself.
_UTF16 = (
    '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE svg [<!ENTITY x "E">]>'
    '<svg xmlns="http://www.w3.org/2000/svg"><title>&x;</title></svg>'
)

HOSTILE: dict[str, tuple[bytes, str]] = {
    "a script": (
        with_inserted(b"<script>" + MARKER + b"</script>"),
        "it holds the element script",
    ),
    "an event handler": (
        with_inserted(b'<rect width="9" height="9" onclick="' + MARKER + b'"/>'),
        "carries the attribute onclick",
    ),
    "an event handler on a group that is painted": (
        with_inserted(b'<g fill="none" onload="' + MARKER + b'"></g>'),
        "carries the attribute onload",
    ),
    "a link out": (
        with_inserted(b'<a href="https://example.invalid/' + MARKER + b'"><text>x</text></a>'),
        "it holds the element a,",
    ),
    "a reference on a shape": (
        with_inserted(b'<path d="M0 0" href="https://example.invalid/' + MARKER + b'"/>'),
        "carries the attribute href",
    ),
    "a reference in the link namespace": (
        with_inserted(b'<path d="M0 0" xlink:href="https://example.invalid/' + MARKER + b'"/>'),
        "carries the attribute href",
    ),
    "an embedded image": (
        with_inserted(b'<image href="https://example.invalid/' + MARKER + b'.png"/>'),
        "it holds the element image",
    ),
    "an embedded bitmap, as KiCad writes one": (
        with_inserted(b'<image x="1" y="1" xlink:href="' + _BITMAP + MARKER + b'"/>'),
        "it holds the element image",
    ),
    "foreign content": (
        with_inserted(
            b'<foreignObject width="9" height="9"><body xmlns="http://www.w3.org/1999/xhtml">'
            + MARKER
            + b"</body></foreignObject>"
        ),
        "it holds the element foreignObject",
    ),
    "a use of another resource": (
        with_inserted(b'<use href="https://example.invalid/' + MARKER + b'#x"/>'),
        "it holds the element use",
    ),
    "a use of a shape of the file itself": (
        with_inserted(b'<use xlink:href="#' + MARKER + b'"/>'),
        "it holds the element use",
    ),
    "an animation": (
        with_inserted(b'<animate attributeName="d" to="' + MARKER + b'"/>'),
        "it holds the element animate",
    ),
    "a set": (
        with_inserted(b'<set attributeName="onclick" to="' + MARKER + b'"/>'),
        "it holds the element set",
    ),
    "kicad's own picture with its paint still in styles": (
        KICAD_S_OWN_STYLES,
        "its g element carries the attribute style",
    ),
    "a style of plain paint on a group, as KiCad writes one": (
        with_inserted(b'<g style="fill:none; stroke:#840000;"><desc>' + MARKER + b"</desc></g>"),
        "its g element carries the attribute style",
    ),
    "a style of plain paint on a path": (
        with_inserted(b'<path d="M0 0" style="fill:none"/><desc>' + MARKER + b"</desc>"),
        "its path element carries the attribute style",
    ),
    "a style that names a resource": (
        with_inserted(b'<g style="fill:url(https://example.invalid/' + MARKER + b');"></g>'),
        "its g element carries the attribute style",
    ),
    "a style on an element kicad never paints": (
        with_inserted(b'<rect style="background:url(https://example.invalid/' + MARKER + b')"/>'),
        "carries the attribute style",
    ),
    "a paint on a group that names a resource": (
        with_inserted(b'<g fill="url(https://example.invalid/' + MARKER + b')"></g>'),
        "the fill of its g element is not a plain value",
    ),
    "a paint on a path that names a shape of the file": (
        with_inserted(b'<path d="M0 0" stroke="url(#' + MARKER + b')"/>'),
        "the stroke of its path element is not a plain value",
    ),
    "a width that is more than a number": (
        with_inserted(b'<g stroke-width="1;' + MARKER + b'"></g>'),
        "the stroke-width of its g element is not a plain value",
    ),
    "a paint kicad never writes": (
        with_inserted(b'<g filter="url(#' + MARKER + b')"></g>'),
        "carries the attribute filter",
    ),
    "a paint that names a resource": (
        with_inserted(b'<rect fill="url(https://example.invalid/' + MARKER + b')"/>'),
        "carries the attribute fill",
    ),
    "a text size that is no number": (
        with_inserted(b'<text x="1" y="1" font-size="1;' + MARKER + b'">x</text>'),
        "the font-size of its text element is not a plain value",
    ),
    "an attribute of another namespace": (
        with_inserted(b'<g inkscape:label="' + MARKER + b'"></g>'),
        "carries the attribute label",
    ),
    "an element of another namespace": (
        with_inserted(b"<inkscape:page>" + MARKER + b"</inkscape:page>"),
        "it holds the element page",
    ),
    "a style sheet that imports": (
        with_inserted(b"<style>@import 'https://example.invalid/x.css';</style>"),
        "it holds the element style",
    ),
    "a style sheet that only styles": (
        with_inserted(b"<style>.stroked-text{fill:#000000}</style><desc>" + MARKER + b"</desc>"),
        "it holds the element style",
    ),
    "kicad's own opening, its document type kept": (
        KICAD_S_OWN_BYTES,
        "it holds a processing instruction or an XML declaration that is not plain",
    ),
    "a document type": (
        REAL_PICTURE.replace(b"<svg\n", b'<!DOCTYPE svg [<!ENTITY x "' + MARKER + b'">]>\n<svg\n'),
        "it declares a document type or an entity",
    ),
    "a processing instruction": (
        REAL_PICTURE.replace(b"<svg\n", b'<?xml-stylesheet href="x.css"?>\n<svg\n'),
        "it holds a processing instruction",
    ),
    "another encoding": (
        REAL_PICTURE.replace(b'encoding="UTF-8"', b'encoding="UTF-7"'),
        "it holds a processing instruction",
    ),
    "markup of another kind": (
        b"<html><body><script>" + MARKER + b"</script></body></html>\n",
        "its root is not an SVG element",
    ),
    "not text": (b"\xc3\x28" + MARKER, "it is not UTF-8 text"),
    "a byte-order mark of another encoding": (
        b"\xff\xfe" + PLAIN_IMAGE.decode().encode("utf-16-le"),
        "it holds a NUL byte",
    ),
    "two-byte text with a document type and an entity": (_UTF16.encode("utf-16-le"), "NUL byte"),
    "two-byte text, the other byte order": (_UTF16.encode("utf-16-be"), "NUL byte"),
    "two-byte text with no declaration": (
        _UTF16.partition("?>")[2].encode("utf-16-le"),
        "NUL byte",
    ),
    "a document type in small letters": (
        PLAIN_IMAGE.replace(b"<svg ", b"<!doctype svg>\n<svg "),
        "it declares a document type or an entity",
    ),
    "an attribute list that defaults a handler": (
        PLAIN_IMAGE.replace(b"<svg ", b'<!ATTLIST svg onload CDATA "x">\n<svg '),
        "it declares a document type or an entity",
    ),
    "a marked section": (
        with_inserted(b"<text><![CDATA[" + MARKER + b"]]></text>"),
        "it declares a document type or an entity",
    ),
    "not well formed": (REAL_PICTURE.replace(b"</title>", b""), "it is not well-formed XML"),
}


def test_every_hostile_file_differs_from_a_file_that_is_served() -> None:
    """Each case is the served file with one thing more, so the refusal is of that thing."""
    assert len(HOSTILE) >= 30
    for holds, (data, _) in HOSTILE.items():
        assert data not in (REAL_PICTURE, PLAIN_IMAGE), holds


@pytest.mark.parametrize("holds", list(HOSTILE))
def test_a_picture_that_is_more_than_a_plain_drawing_is_refused_whole_and_never_sent(
    modules: dict[str, Planted], live: Live, holds: str
) -> None:
    data, said = HOSTILE[holds]
    picture, _ = write_picture(modules[WIRING], data)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"]["state"] == "refused"
    assert said in circuit["image"]["reason"]
    assert "so it is not served" in circuit["image"]["reason"]
    status, headers, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert status == 422, body[:200]
    assert headers["content-type"].startswith("application/json")
    assert MARKER not in body
    assert said in json.loads(body)["error"]
    # Refused, never rewritten: the file is as it was planted.
    assert picture.read_bytes() == data


@pytest.mark.parametrize(
    "holds",
    ["a script", "an event handler", "a style of plain paint on a group, as KiCad writes one"],
)
def test_it_is_the_vocabulary_check_alone_that_refuses_a_hostile_picture(
    modules: dict[str, Planted], live: Live, holds: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the check taken out, the same file is served: nothing else stood in its way."""
    data, _ = HOSTILE[holds]
    write_picture(modules[WIRING], data)
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0] == 422
    monkeypatch.setattr(design_files, "svg_refusal", lambda data: None)
    status, _, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert (status, body) == (200, data)


def test_a_picture_whose_bytes_are_not_the_ones_its_record_names_is_said_to_be_changed(
    modules: dict[str, Planted], live: Live
) -> None:
    picture, _ = write_picture(modules[WIRING])
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0] == 200
    # Still a picture the rule would serve: only the record tells it from the recorded one.
    doctored = REAL_PICTURE.replace(b"#840000", b"#840001", 1)
    assert doctored != REAL_PICTURE and design_files.svg_refusal(doctored) is None
    picture.write_bytes(doctored)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"]["state"] == "changed"
    assert "not the ones its record names" in circuit["image"]["reason"]
    assert circuit["image"]["sha256"] == hashlib.sha256(doctored).hexdigest()
    status, _, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert status == 422 and b"#840001" not in body


@pytest.mark.parametrize("how", ["grown", "of the same size"])
def test_a_picture_of_a_schematic_that_changed_since_is_said_to_be_changed_and_not_shown(
    modules: dict[str, Planted], live: Live, how: str
) -> None:
    write_picture(modules[WIRING])
    source = modules[WIRING].folder / f"{CIRCUIT}.kicad_sch"
    held = source.read_bytes()
    changed = held + b"\n" if how == "grown" else held.replace(b"SENSOR_OUT", b"SENSOR_IN_")
    assert changed != held and (len(changed) == len(held)) == (how != "grown")
    source.write_bytes(changed)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"]["state"] == "changed"
    assert "not the one this picture was made from" in circuit["image"]["reason"]
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0] == 422


def _edit_record(planted: Planted, edit: Any) -> None:  # noqa: ANN401 - a function over a record
    edit_json(picture_folder(planted) / f"{CIRCUIT}.picture.json", edit)


RECORDS_REFUSED: dict[str, tuple[Any, str]] = {
    "a field the record does not name": (
        lambda r: r.update(made_at="2026-01-01T00:00:00"),
        "not one this view reads, at made_at",
    ),
    "a missing field": (lambda r: r.pop("kicad_version"), "at kicad_version"),
    "another kind": (lambda r: r.update(kind="drawing"), "at kind"),
    "a later layout": (lambda r: r.update(schema=2), "at schema"),
    "a bare size": (lambda r: r["picture"].update(size=98920), "at picture.size"),
    "a size in another unit": (lambda r: r["picture"]["size"].update(unit="kB"), "at picture."),
    "a picture named by a path": (
        lambda r: r["picture"].update(file="../../events.jsonl"),
        "at picture.file",
    ),
    "a version that is markup": (
        lambda r: r.update(kicad_version="<b>10</b>"),
        "at kicad_version",
    ),
    "another module": (lambda r: r.update(module="modules/other"), "of another module"),
    "another commit than the module's merge in the run's log": (
        lambda r: r.update(commit="c" * 40),
        "names a commit that is not this module's merge commit",
    ),
    "another schematic": (
        lambda r: r["schematic"].update(file="other.kicad_sch"),
        "of another module or another schematic",
    ),
    "another picture": (
        lambda r: r["picture"].update(file="other.svg"),
        "of another module or another schematic",
    ),
}


@pytest.mark.parametrize("holds", list(RECORDS_REFUSED))
def test_a_record_that_is_not_a_closed_picture_s_record_of_this_schematic_serves_nothing(
    modules: dict[str, Planted], live: Live, holds: str
) -> None:
    write_picture(modules[WIRING])
    edit, said = RECORDS_REFUSED[holds]
    _edit_record(modules[WIRING], edit)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"]["state"] == "refused"
    assert said in circuit["image"]["reason"], circuit["image"]["reason"]
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0] == 422


def test_the_rows_run_names_a_merge_commit_for_the_module_so_the_commit_row_holds_something(
    modules: dict[str, Planted],
) -> None:
    assert re.fullmatch(r"[0-9a-f]{40}", merge_commit(modules[WIRING]))
    assert merge_commit(modules[WIRING]) != "c" * 40


_ENTITY = '<!DOCTYPE svg [<!ENTITY x "E">]><svg xmlns="http://www.w3.org/2000/svg"><title>&x;</title></svg>'


@pytest.mark.parametrize("declared", ['<?xml version="1.0" encoding="UTF-16"?>', ""])
@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16-be"])
def test_a_picture_in_another_encoding_hides_no_document_type_from_the_check(
    modules: dict[str, Planted], live: Live, declared: str, encoding: str
) -> None:
    """As UTF-8 these bytes hold no ``<!DOCTYPE``; a parser would read one out of them."""
    data = (declared + _ENTITY).encode(encoding)
    assert b"<!DOCTYPE" not in data and b"\x00" in data
    data.decode("utf-8")  # valid UTF-8 text, so that test alone lets it through
    write_picture(modules[WIRING], data)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"]["state"] == "refused"
    assert "holds a NUL byte" in circuit["image"]["reason"]
    status, headers, _ = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert status == 422 and headers["content-type"].startswith("application/json")


def test_a_record_that_is_not_json_or_whose_picture_is_gone_serves_nothing(
    modules: dict[str, Planted], live: Live
) -> None:
    picture, record = write_picture(modules[WIRING])
    picture.unlink()
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert (circuit["image"]["state"], circuit["image"]["reason"]) == (
        "refused",
        "the picture its record names is not there",
    )
    assert circuit["image"]["kicad_version"] == "10.0.8"
    record.write_bytes(b"{" + MARKER)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"]["state"] == "refused"
    assert "not one this view reads" in circuit["image"]["reason"]
    assert MARKER.decode() not in json.dumps(circuit)


def test_a_picture_with_no_record_is_no_picture(modules: dict[str, Planted], live: Live) -> None:
    _, record = write_picture(modules[WIRING])
    record.unlink()
    with RECORDER.recording():
        (circuit,) = _module(live, modules[WIRING])["circuits"]
        status = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0]
    assert circuit["image"] == _no_picture(modules[WIRING])
    assert status == 404
    assert [p for p in RECORDER.opened if p.endswith(f"{CIRCUIT}.svg")] == []


@pytest.mark.parametrize("linked", ["record", "picture", "module's folder", "pictures folder"])
def test_a_link_among_the_pictures_inside_the_run_is_refused_and_never_followed(
    run_dir: Path, modules: dict[str, Planted], live: Live, linked: str
) -> None:
    picture, record = write_picture(modules[WIRING])
    kept = run_dir / "kept"
    kept.mkdir()
    path = {
        "record": record,
        "picture": picture,
        "module's folder": picture.parent,
        "pictures folder": run_dir / "schematics",
    }[linked]
    shutil.move(path, kept / "moved")
    path.symlink_to(kept / "moved")
    with RECORDER.recording():
        shown = _module(live, modules[WIRING])
        status, _, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert [p for p in RECORDER.opened if "/kept/" in p] == []
    image = shown["circuits"][0]["image"]
    assert (image["state"], image["reason"]) == (
        "refused",
        "a link in a module's folder is not followed",
    )
    # The module's own files are still shown: the pictures folder is not the module's.
    assert shown["circuits"][0]["rules_check"]["state"] == "read"
    assert status == 422 and REAL_PICTURE[:200] not in body


@pytest.mark.parametrize("linked", ["record", "picture"])
@pytest.mark.parametrize("how", ["a link", "a second name"])
def test_a_picture_or_record_that_leads_out_of_the_roots_is_refused_by_the_allowlist(
    run_dir: Path, modules: dict[str, Planted], live: Live, linked: str, how: str
) -> None:
    target = _outside(run_dir)
    picture, record = write_picture(modules[WIRING])
    path = record if linked == "record" else picture
    path.unlink()
    if how == "a link":
        path.symlink_to(target)
    else:
        os.link(target, path)
    for route in (
        f"{BASE}/{modules[WIRING].subtask}",
        f"{BASE}/{modules[WIRING].subtask}/schematic",
    ):
        status, _, body = _get(live, route)
        assert status == 403, (route, body[:200])
        assert MARKER not in body
        assert str(run_dir.parent.parent) not in body.decode()


def test_no_answer_about_a_picture_names_a_path_of_the_machine(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    write_picture(modules[WIRING], HOSTILE["a script"][0])
    for target in (
        f"{BASE}/{modules[WIRING].subtask}",
        f"{BASE}/{modules[WIRING].subtask}/schematic",
    ):
        _, _, body = _get(live, target)
        assert str(run_dir.parent.parent).encode() not in body
        assert b"/Users/" not in body and b"/private/" not in body and b"/tmp/" not in body


def test_the_view_s_record_is_the_one_the_command_writes() -> None:
    """Two models of one record: each must read what the other does, and refuse what it refuses."""
    assert (design_files.PICTURES, design_files.PICTURE_RECORD_SUFFIX) == (
        written.PICTURES,
        written.RECORD_SUFFIX,
    )
    made = written.render(
        written.record_of(
            module="modules/sensor-wiring",
            stem=CIRCUIT,
            schematic=b"(kicad_sch)",
            commit="a" * 40,
            picture=REAL_PICTURE,
            kicad_version="10.0.8",
        )
    )
    told = design_files.PictureRecord.model_validate_json(made)
    assert told.model_dump(mode="json", by_alias=True) == json.loads(made)
    doctored: list[bytes] = []
    for holds, (edit, _) in RECORDS_REFUSED.items():
        if holds.startswith("another") and holds != "another kind":
            continue  # a sound record of something else: the view tells by what it is beside
        held = json.loads(made)
        edit(held)
        doctored.append(json.dumps(held).encode())
    assert len(doctored) >= 8
    for data in doctored:
        with pytest.raises(written.PictureError):
            written.parse(data)
        with pytest.raises(design_files._NotReadError):
            design_files._picture_record(data)


def test_a_module_with_two_schematics_has_no_one_image_and_each_is_read_by_its_own_name(
    modules: dict[str, Planted], live: Live
) -> None:
    folder = modules[WIRING].folder
    write_picture(modules[WIRING])
    shutil.copyfile(folder / f"{CIRCUIT}.kicad_sch", folder / "second_sheet.kicad_sch")
    shown = _module(live, modules[WIRING])
    assert [c["name"] for c in shown["circuits"]] == ["second_sheet", CIRCUIT]
    assert shown["circuits"][0]["rules_check"]["state"] == "none"
    assert shown["circuits"][1]["rules_check"]["state"] == "read"
    status, _, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert status == 422
    assert "more than one schematic" in json.loads(body)["error"]


def test_a_comment_and_a_utf8_byte_order_mark_do_not_refuse_a_plain_image(
    modules: dict[str, Planted], live: Live
) -> None:
    data = b"\xef\xbb\xbf" + PLAIN_IMAGE.replace(b"<g ", b"<!-- drawn by hand -->\n<g ")
    write_picture(modules[WIRING], data)
    status, _, body = _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")
    assert (status, body) == (200, data)


def test_an_image_over_the_cap_is_never_parsed(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cap is what bounds the memory a judgement costs: past it, nothing is judged."""
    assert design_files.MAX_SVG_BYTES == 512 << 10
    judged: list[int] = []
    monkeypatch.setattr(design_files, "svg_refusal", lambda data: judged.append(len(data)))
    filler = b"<g/>" * ((design_files.MAX_SVG_BYTES - len(PLAIN_IMAGE)) // 4 + 2)
    write_picture(modules[WIRING], with_inserted(filler))
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit["image"]["state"] == "refused"
    assert f"over {design_files.MAX_SVG_BYTES} bytes" in circuit["image"]["reason"]
    assert _get(live, f"{BASE}/{modules[WIRING].subtask}/schematic")[0] == 422
    assert judged == []


# -- a file a session wrote may hold anything: each is its own refusal, never the listing's -----

MALFORMED: dict[str, tuple[str, bytes, str]] = {
    "a report whose sheets are a number": ("erc.json", b'{"sheets": 5}', "read"),
    "a report whose sheets are a text": ("erc.json", b'{"sheets": "all"}', "read"),
    "a report that is a list": ("erc.json", b"[1, 2]", "refused"),
    "a report that is not JSON": ("erc.json", b"{not json", "refused"),
    "a report nested past any reader": ("erc.json", b"[" * 200_000, "refused"),
    "a report whose findings are of other types": (
        "erc.json",
        b'{"sheets": [{"violations": [{"severity": 1, "type": [], "items": {"a": 1}}]}, 7],'
        b' "ignored_checks": 5, "date": 3, "kicad_version": {}}',
        "read",
    ),
    "a netlist whose lists hold nothing": ("net", b"(export (nets (net) 5 (net (node))))", "read"),
    "a netlist that is empty": ("net", b"", "refused"),
    "a netlist that is not text": ("net", b"\xff\xfe\x00(", "refused"),
    "a parts list with a NUL": ("csv", b'"Reference"\n"C\x001"\n', "read"),
    "a parts list that is not text": ("csv", b"\xff\xfe\xfd", "refused"),
    "a parts list that is empty": ("csv", b"", "refused"),
    "a parts list with an open quote": ("csv", b'"Reference","Value\n"C1', "refused"),
}


@pytest.mark.parametrize("holds", list(MALFORMED))
def test_a_malformed_export_is_its_own_refusal_and_the_module_and_the_listing_still_answer(
    modules: dict[str, Planted], live: Live, holds: str
) -> None:
    suffix, data, state = MALFORMED[holds]
    key = {"erc.json": "rules_check", "net": "netlist", "csv": "parts_list"}[suffix]
    (modules[WIRING].folder / "exports" / f"{CIRCUIT}.{suffix}").write_bytes(data)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    assert circuit[key]["state"] == state, circuit[key]
    if state == "refused":
        assert circuit[key]["reason"].startswith("the file cannot be read: ")
    others = {"rules_check", "netlist", "parts_list"} - {key}
    assert {circuit[other]["state"] for other in others} == {"read"}
    assert [row["state"] for row in _json(live, BASE)["modules"]] == ["read", "read"]


@pytest.mark.parametrize("reader", ["_rules_check", "_netlist", "_parts_list"])
@pytest.mark.parametrize("raised", [TypeError, AttributeError, KeyError, IndexError, ValueError])
def test_a_shape_a_reader_did_not_expect_is_that_file_s_refusal_never_a_failed_listing(
    modules: dict[str, Planted],
    live: Live,
    monkeypatch: pytest.MonkeyPatch,
    reader: str,
    raised: type[Exception],
) -> None:
    def met(data: bytes) -> dict[str, Any]:
        raise raised("a shape nobody expected")

    monkeypatch.setattr(design_files, reader, met)
    (circuit,) = _module(live, modules[WIRING])["circuits"]
    refused = circuit[reader.removeprefix("_")]
    assert refused["state"] == "refused"
    assert refused["reason"] == (
        f"the file cannot be read: it is not of the shape this view reads ({raised.__name__})"
    )
    assert [row["state"] for row in _json(live, BASE)["modules"]] == ["read", "read"]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda r: r.__setitem__("libraries", 5),
        lambda r: r.__setitem__("libraries", {"a": 1, "b": ["x"]}),
        lambda r: r.__setitem__("exports", 5),
        lambda r: r.__setitem__("exports", [5, "x", {"file": 3}, {"file": "a", "size": 1}]),
        lambda r: r.__setitem__("inputs", {"density": {"value": [[[1]]], "unit": "kg"}}),
        lambda r: r.__setitem__("values", []),
        lambda r: r.__setitem__("report", {"file": ["x"], "sha256": 1, "size": {}}),
    ],
)
def test_a_malformed_result_record_never_fails_the_module_or_the_listing(
    modules: dict[str, Planted], live: Live, spoil: Any
) -> None:
    edit_json(modules[BRACKET].folder / f"{PART}.result.json", spoil)
    shown = _module(live, modules[BRACKET])
    (part,) = shown["parts"]
    assert part["state"] in ("read", "refused")
    assert [row["state"] for row in _json(live, BASE)["modules"]] == ["read", "read"]


def test_a_record_s_shape_its_reader_did_not_expect_is_that_part_s_refusal(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    def met(found: object, where: str, depth: int = 0) -> list[dict[str, Any]]:
        raise TypeError("a shape nobody expected")

    monkeypatch.setattr(design_files, "_quantities", met)
    (part,) = _module(live, modules[BRACKET])["parts"]
    assert part["state"] == "refused"
    assert part["reason"] == "the record is not of the shape this view reads (TypeError)"
    assert [row["state"] for row in _json(live, BASE)["modules"]] == ["read", "read"]


# -- a name from a record is cut and made printable like every other text ------------------------


def test_a_record_s_keys_and_export_names_are_sent_cut_and_without_direction_marks(
    modules: dict[str, Planted], live: Live
) -> None:
    flipped = "‮gnp.exe‬⁦‏" + "a" * 5000

    def long_names(record: dict[str, Any]) -> None:
        record["values"][flipped] = {"value": 1.0, "unit": "kg", flipped: "a note"}
        record["values"]["group"] = {flipped: {"value": 2.0, "unit": "m"}}
        record["exports"].append({**record["exports"][0], "file": flipped})

    edit_json(modules[BRACKET].folder / f"{PART}.result.json", long_names)
    status, _, body = _get(live, f"{BASE}/{modules[BRACKET].subtask}")
    assert status == 200
    for mark in ("\\u202e", "\\u202c", "\\u2066", "\\u200f", "‮"):
        assert mark.encode() not in body, mark
    shown = json.loads(body)

    def texts(found: object) -> Iterator[str]:
        if isinstance(found, dict):
            for key, value in found.items():
                yield key
                yield from texts(value)
        elif isinstance(found, list):
            for value in found:
                yield from texts(value)
        elif isinstance(found, str):
            yield found

    assert max(len(text) for text in texts(shown)) <= design_files.MAX_TEXT
    (part,) = shown["parts"]
    names = [q["name"] for q in part["values"]]
    assert all(name.isprintable() for name in names)
    assert sum(1 for name in names if "gnp.exe" in name) == 2
    assert len(part["exports"]) == 3 and all(len(name) <= 200 for name in part["exports"])
    (odd,) = [row for row in shown["files"] if "gnp.exe" in row["file"]]
    assert (odd["state"], odd["sha256"]) == ("refused", None)


# -- two records that name one file ---------------------------------------------------------------


def test_two_records_that_name_other_bytes_for_one_file_are_a_conflict_and_neither_is_believed(
    modules: dict[str, Planted], live: Live
) -> None:
    folder = modules[BRACKET].folder
    step = f"exports/{PART}.step"
    first = json.loads((folder / f"{PART}.result.json").read_text())

    def second(sha256: str, size: int) -> None:
        told = {
            "schema": 1,
            "kind": "ecad_exports",
            "exports": [{"file": step, "sha256": sha256, "size": {"value": size, "unit": "byte"}}],
        }
        (folder / "another.result.json").write_text(json.dumps(told))

    true = first["exports"][0]
    # Two records that agree are one claim: the file matches.
    second(true["sha256"], true["size"]["value"])
    row = _rows(_module(live, modules[BRACKET]))[step]
    assert (row["state"], len(row["claims"])) == ("matches", 2)
    # The record that sorts first names other bytes; the true one sorts second.
    for sha256, size in (("ab" * 32, true["size"]["value"]), (true["sha256"], 1)):
        second(sha256, size)
        shown = _module(live, modules[BRACKET])
        row = _rows(shown)[step]
        assert row["state"] == "conflict"
        assert [claim["by"] for claim in row["claims"]] == [
            "another.result.json",
            f"{PART}.result.json",
        ]
        assert {claim["sha256"] for claim in row["claims"]} == {sha256, true["sha256"]}
        assert "another.result.json" in row["reason"] and f"{PART}.result.json" in row["reason"]
        assert "none is believed" in row["reason"]
        assert _rows(shown)[f"exports/{PART}.stl"]["state"] == "matches"
    # The other order: the true record first, the false one after it. Still a conflict.
    (folder / "another.result.json").rename(folder / "zz_later.result.json")
    row = _rows(_module(live, modules[BRACKET]))[step]
    assert row["state"] == "conflict"
    assert row["claims"][0]["by"] == f"{PART}.result.json"


# -- the names this module writes for itself are the writers' own --------------------------------


def test_the_merged_work_is_where_the_orchestrator_keeps_its_own_worktree(tmp_path: Path) -> None:
    run = RunGit(repo=tmp_path / "repo", run_dir=tmp_path / "run", run_id="r")
    assert run.integration == (tmp_path / "run").joinpath(*design_files.MERGED_WORK)


def test_the_fixed_date_and_the_export_names_are_the_circuit_helper_s_own() -> None:
    helper = (REPO / "toolenv" / "helpers" / "circuit.py").read_text()
    (stamped,) = re.findall(r'^FIXED_DATE = "([^"]+)"$', helper, flags=re.MULTILINE)
    assert stamped == design_files.FIXED_DATE
    (folder,) = re.findall(r'^EXPORTS = "([^"]+)"$', helper, flags=re.MULTILINE)
    assert folder == design_files.EXPORTS
    for suffix in (
        design_files.REPORT_SUFFIX,
        design_files.NETLIST_SUFFIX,
        design_files.PARTS_SUFFIX,
    ):
        assert f'{{_name(name)}}{suffix}"' in helper or f'{{stem}}{suffix}"' in helper, suffix
    geometry = (REPO / "toolenv" / "helpers" / "geometry.py").read_text()
    assert 'f"{name}.step"' in geometry and 'f"{name}.stl"' in geometry


def test_the_page_names_a_module_by_the_rule_the_route_holds_a_subtask_to() -> None:
    page = (REPO / "ui" / "src" / "api" / "designFiles.ts").read_text()
    (pattern,) = re.findall(r"^export const MODULE_PATTERN = /(.+)/;$", page, flags=re.MULTILINE)
    assert pattern == PARAMETERS["subtask"].pattern
    routes = [route for route in ROUTES if "/design-files/" in route.pattern]
    assert routes
    assert {kind for route in routes for name, kind in route.segments if name == "subtask"} == {
        "subtask"
    }


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_a_value_that_is_not_a_finite_number_refuses_the_part(
    modules: dict[str, Planted], live: Live, value: str
) -> None:
    record = modules[BRACKET].folder / f"{PART}.result.json"
    text = record.read_text()
    assert '"value": 0.003937393885370021' in text
    record.write_text(text.replace('"value": 0.003937393885370021', f'"value": {value}'))
    (part,) = _module(live, modules[BRACKET])["parts"]
    assert part["state"] == "refused"
    assert "mass is not a finite number" in part["reason"]


def test_the_committed_files_are_the_bytes_the_slice_s_record_names() -> None:
    """A fixture a tool rewrote would read as changed: the record is the proof it was not."""
    for entry in RECORD["exports"]:
        on_disk = FIXTURE / BRACKET / entry["file"]
        assert _sha256(on_disk) == entry["sha256"]
        assert on_disk.stat().st_size == entry["size"]["value"]


def test_the_plan_s_modules_of_the_made_run_are_two_so_each_slice_module_has_a_folder(
    made: Path,
) -> None:
    assert len(planned(made)) >= 2
