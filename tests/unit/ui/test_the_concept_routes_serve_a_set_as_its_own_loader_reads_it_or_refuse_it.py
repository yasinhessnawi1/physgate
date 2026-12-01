"""The concept routes serve sets from the one folder named at start, each as its loader reads it.

Two reads over the folder the command names with ``--concepts``. A set is served as the concept
alternatives' own loader validated it, less its plans; anything else is refused with a reason:
a folder that lies anywhere but directly beneath that folder (a link into a run root, which the
allowlist alone would pass), a record that is a link to another file, a record the loader
refuses (a plan whose digest is not the one recorded, a file that is no record), and a record
that names another set. Nothing beneath a set's ``alternatives`` folder is opened, no route
chooses or acts, and a set is no run to the run list.

The sets are made by the command's own code over a stand-in binary: no model is called.
"""

from __future__ import annotations

import json
import os
import shutil
import socketserver
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

import pytest
from ui_concepts_rig import (
    DOCTORED_SET,
    EARLIER_SET,
    HELD_OUT,
    INTEGRATED_SET,
    NOT_A_SET,
    PLAIN_SET,
    STOPPED_SET,
    UNNAMEABLE,
    UNREADABLE_SET,
    build_sets,
)
from ui_rig import RECORDER, context_over, fake_ui, serving, write_run

from physgate.cli import main
from physgate.concepts.record import RECORD_NAME, SEED_MEANING, SetId, read_set
from physgate.ui import cli as ui_cli
from physgate.ui import concepts
from physgate.ui import server as ui_server
from physgate.ui.exceptions import PathRefusedError, StartupRefusedError
from physgate.ui.routes import PARAMETERS, Context, run_directories
from physgate.ui.table import ROUTES

LISTING = "/api/concepts"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The demo root, a run root with one run, and a stamped build; made once and only copied."""
    base = tmp_path_factory.mktemp("built")
    build_sets(base)
    write_run(base / "runs" / "run-1", "run-1")
    fake_ui(base / "checkout")
    return base


@pytest.fixture
def world(built: Path, tmp_path: Path) -> dict[str, Path]:
    """This test's own copy, so a test that plants a link or a file changes no other's."""
    base = Path(os.path.realpath(tmp_path)) / "world"
    shutil.copytree(built, base, symlinks=True)
    return {
        "base": base,
        "concepts": base / "concepts",
        "runs": base / "runs",
        "ui": base / "checkout" / "ui",
    }


def _context(world: dict[str, Path], *, concepts: bool = True) -> Context:
    return context_over(
        world["runs"], ui_root=world["ui"], concepts=world["concepts"] if concepts else None
    )


def _get(world: dict[str, Path], target: str, **how: bool) -> tuple[int, Any]:
    with serving(_context(world, **how), ROUTES) as live:
        status, _, body = live.request("GET", target)
    return status, json.loads(body)


# -- what is served ---------------------------------------------------------------------------


def test_the_listing_names_each_set_with_what_its_record_says_and_each_refused_one_with_why(
    world: dict[str, Path],
) -> None:
    status, answer = _get(world, LISTING)
    assert status == 200
    rows = {row["name"]: row for row in answer["sets"]}
    assert list(rows) == [
        DOCTORED_SET,
        EARLIER_SET,
        INTEGRATED_SET,
        PLAIN_SET,
        STOPPED_SET,
        UNREADABLE_SET,
    ]
    assert NOT_A_SET not in rows, "a folder with no record is no set"
    assert (world["concepts"] / UNNAMEABLE / RECORD_NAME).is_file()
    assert UNNAMEABLE not in rows, "a folder no request can name is not listed"
    record = read_set(world["concepts"] / INTEGRATED_SET)
    assert rows[INTEGRATED_SET] == {
        "name": INTEGRATED_SET,
        "set_id": INTEGRATED_SET,
        "model": record.model,
        "roles": ["control", "firmware", "integration"],
        "parts": False,
        "asked": {"value": 3, "unit": "1"},
        "calls": {"value": 3, "unit": "1"},
        "shown": True,
        "stopped_on": None,
        "statuses": ["proposed", "proposed", "failed"],
    }
    assert rows[PLAIN_SET]["statuses"] == ["proposed", "proposed"]
    assert rows[PLAIN_SET]["stopped_on"] is None
    assert set(rows[DOCTORED_SET]) == set(rows[UNREADABLE_SET]) == {"name", "error"}
    assert "plan_sha256 is the digest of the plan recorded beside it" in rows[DOCTORED_SET]["error"]
    assert "Invalid JSON" in rows[UNREADABLE_SET]["error"]


def test_a_set_is_served_as_its_own_loader_reads_it_less_every_plan(
    world: dict[str, Path],
) -> None:
    status, answer = _get(world, f"{LISTING}/{INTEGRATED_SET}")
    assert status == 200
    record = read_set(world["concepts"] / INTEGRATED_SET)
    whole = record.model_dump(mode="json")
    plans = 0
    for one in whole["alternatives"]:
        if one["proposed"] is not None:
            assert "Do the work." in json.dumps(one["proposed"].pop("plan"))
            plans += 1
    assert plans == 2, "a row about leaving plans out needs plans to leave out"
    assert answer == {"name": INTEGRATED_SET, "shown": True, "record": whole}
    # The specifications a model wrote are in the plans alone, and so are not sent.
    assert "Do the work." not in json.dumps(answer)
    # Every quantity sent is the record's own pair, value and unit.
    first = answer["record"]["alternatives"][0]
    assert first["tokens"]["total"] == {"value": 517, "unit": "token"}
    assert first["cost"] == {"state": "reported", "value": 0.25, "unit": "USD"}
    assert first["proposed"]["coverage"]["state"] == "shown"
    assert answer["record"]["alternatives"][2]["status"] == "failed"
    assert answer["record"]["seed_meaning"] == SEED_MEANING


def test_a_set_that_stopped_on_marked_material_is_sent_with_none_of_its_alternatives(
    world: dict[str, Path],
) -> None:
    record = read_set(world["concepts"] / STOPPED_SET)
    assert [one.status for one in record.alternatives] == ["proposed", "withheld"]
    assert record.stopped_on == "canary_seen"
    with serving(_context(world), ROUTES) as live:
        answer = live.json(f"{LISTING}/{STOPPED_SET}")
        listed = live.json(LISTING)
    assert isinstance(answer, dict) and isinstance(listed, dict)
    whole = record.model_dump(mode="json")
    del whole["alternatives"]
    assert answer == {
        "name": STOPPED_SET,
        "shown": False,
        "record": whole,
        "calls": {"value": 2, "unit": "1"},
    }
    assert answer["record"]["stopped_on"] == "canary_seen"
    (row,) = [row for row in listed["sets"] if row["name"] == STOPPED_SET]
    assert row["stopped_on"] == "canary_seen"
    assert row["calls"] == {"value": 2, "unit": "1"}
    assert "statuses" not in row
    assert row["shown"] is False
    # Nothing a call answered, and nothing read from a plan, in either answer: not the first
    # call's modules or interface, though the validator passed its plan.
    for sent in (json.dumps(answer), json.dumps(row)):
        for word in ("drive", "iface", "proposed", "withheld", "tokens", HELD_OUT):
            assert word not in sent, word


def test_a_set_that_stopped_on_the_usage_limit_is_shown_with_the_calls_it_made(
    world: dict[str, Path],
) -> None:
    path = world["concepts"] / PLAIN_SET / RECORD_NAME
    record = json.loads(path.read_bytes())
    record["stopped_on"] = "usage_limit"
    record["asked"]["value"] = 3
    path.write_text(json.dumps(record))
    with serving(_context(world), ROUTES) as live:
        answer = live.json(f"{LISTING}/{PLAIN_SET}")
        listed = live.json(LISTING)
    assert isinstance(answer, dict) and isinstance(listed, dict)
    assert answer["shown"] is True
    assert answer["record"]["stopped_on"] == "usage_limit"
    assert [one["status"] for one in answer["record"]["alternatives"]] == ["proposed", "proposed"]
    (row,) = [row for row in listed["sets"] if row["name"] == PLAIN_SET]
    assert row["statuses"] == ["proposed", "proposed"]
    assert row["calls"] == {"value": 2, "unit": "1"}


def test_a_record_written_before_it_said_what_its_seed_is_is_read_and_sent_with_the_words(
    world: dict[str, Path],
) -> None:
    written = json.loads((world["concepts"] / EARLIER_SET / RECORD_NAME).read_bytes())
    assert "seed_meaning" not in written
    assert "seed_meaning" in json.loads((world["concepts"] / PLAIN_SET / RECORD_NAME).read_bytes())
    status, earlier = _get(world, f"{LISTING}/{EARLIER_SET}")
    assert status == 200
    _, now = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert earlier["record"]["seed_meaning"] == now["record"]["seed_meaning"] == SEED_MEANING
    assert earlier["record"]["seed"] == now["record"]["seed"]


def test_no_other_words_for_the_seed_are_taken(world: dict[str, Path]) -> None:
    path = world["concepts"] / PLAIN_SET / RECORD_NAME
    record = json.loads(path.read_bytes())
    record["seed_meaning"] = "reproduces the set"
    path.write_text(json.dumps(record))
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 422
    assert "seed_meaning" in answer["error"]
    assert "reproduces" not in answer["error"]


def test_a_set_made_without_the_integration_role_says_its_coverage_is_not_shown(
    world: dict[str, Path],
) -> None:
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 200
    first, second = answer["record"]["alternatives"]
    assert first["proposed"]["coverage"] == {"state": "not_shown", "reason": "no_integration_role"}
    assert first["cost"] == {"state": "not_reported"}
    assert second["cost"]["state"] == "reported"


def test_only_each_set_s_record_is_opened_and_nothing_beneath_its_alternatives(
    world: dict[str, Path],
) -> None:
    with serving(_context(world), ROUTES) as live, RECORDER.recording():
        assert live.request("GET", LISTING)[0] == 200
        assert live.request("GET", f"{LISTING}/{INTEGRATED_SET}")[0] == 200
    root = str(world["concepts"])
    beneath = sorted({path for path in RECORDER.opened if path.startswith(root + os.sep)})
    assert beneath == sorted(
        str(world["concepts"] / name / RECORD_NAME)
        for name in (
            DOCTORED_SET,
            EARLIER_SET,
            INTEGRATED_SET,
            PLAIN_SET,
            STOPPED_SET,
            UNREADABLE_SET,
        )
    )
    listed = sorted({path for path in RECORDER.listed if path.startswith(root)})
    assert listed == [root], "only the folder of sets itself is listed"


#: The checkout's root, and the answers the page's own tests read: the routes' answers for the
#: rig's sets, kept beside the page's code.
REPO = Path(__file__).resolve().parents[3]
SERVED = REPO / "ui" / "src" / "api" / "served"
#: Digests and lengths that follow the planner's prompt and the plan's schema, which change
#: without any change to what these routes send; every other field is compared as it is.
FOLLOWS_THE_PLANNER = frozenset(
    {"run_prompt_sha256", "run_prompt_bytes", "prompt_sha256", "prompt_bytes", "plan_sha256"}
)


def _less_the_planner_s(value: Any) -> Any:  # noqa: ANN401 - any JSON value
    if isinstance(value, dict):
        return {
            key: None if key in FOLLOWS_THE_PLANNER else _less_the_planner_s(inner)
            for key, inner in value.items()
        }
    if isinstance(value, list):
        return [_less_the_planner_s(inner) for inner in value]
    return value


@pytest.mark.parametrize(
    ("target", "kept"),
    [
        (LISTING, "concepts-listing.json"),
        (f"{LISTING}/{INTEGRATED_SET}", "concepts-set-integrated.json"),
        (f"{LISTING}/{PLAIN_SET}", "concepts-set-plain.json"),
        (f"{LISTING}/{STOPPED_SET}", "concepts-set-stopped.json"),
    ],
    ids=["the listing", "a set with coverage", "a set without", "a set that stopped"],
)
def test_the_answers_the_page_s_own_tests_read_are_what_the_routes_send(
    world: dict[str, Path], target: str, kept: str
) -> None:
    status, answer = _get(world, target)
    assert status == 200
    served = json.loads((SERVED / kept).read_bytes())
    assert _less_the_planner_s(served) == _less_the_planner_s(answer)


# -- what is refused --------------------------------------------------------------------------


def test_a_plan_changed_after_its_digest_was_recorded_refuses_the_whole_set(
    world: dict[str, Path],
) -> None:
    status, answer = _get(world, f"{LISTING}/{DOCTORED_SET}")
    assert status == 422
    assert answer["set"] == DOCTORED_SET
    assert answer["error"] == (
        "the set's record is refused: alternatives.0.proposed: "
        "plan_sha256 is the digest of the plan recorded beside it"
    )
    assert "record" not in answer
    # The refusal names the place and the rule, never a value the changed record holds.
    assert "swapped" not in json.dumps(answer)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda r: r.update(schema_version=2), "schema_version: Input should be 1"),
        (lambda r: r.update(chosen=1), "chosen: Extra inputs are not permitted"),
        (lambda r: r.pop("seed"), "seed: Field required"),
        (
            lambda r: r["alternatives"][0]["proposed"]["plan"].update(extra=1),
            "Extra inputs are not permitted",
        ),
    ],
    ids=["another version", "an unknown field", "a missing field", "an unknown field in a plan"],
)
def test_a_record_the_loader_does_not_pass_strictly_is_refused(
    world: dict[str, Path], change: Any, said: str
) -> None:
    path = world["concepts"] / PLAIN_SET / RECORD_NAME
    record = json.loads(path.read_bytes())
    change(record)
    path.write_text(json.dumps(record))
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 422
    assert said in answer["error"]
    assert "record" not in answer


def test_a_refusal_names_at_most_five_faults_and_counts_the_rest(world: dict[str, Path]) -> None:
    path = world["concepts"] / PLAIN_SET / RECORD_NAME
    record = json.loads(path.read_bytes())
    for key in ("set_id", "model", "roles", "parts", "seed", "asked", "harness"):
        del record[key]
    path.write_text(json.dumps(record))
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 422
    assert answer["error"].count("Field required") == 5
    assert answer["error"].endswith("; and 2 more")


def test_a_file_that_is_no_record_is_refused_with_the_loader_s_words(
    world: dict[str, Path],
) -> None:
    status, answer = _get(world, f"{LISTING}/{UNREADABLE_SET}")
    assert status == 422
    assert answer["error"].startswith("the set's record is refused: the record: Invalid JSON")


def test_a_set_folder_that_is_a_link_into_a_run_root_is_refused_though_the_allowlist_passes_it(
    world: dict[str, Path],
) -> None:
    # A whole, valid set, lying in the run root, named from the folder of sets by a link.
    elsewhere = world["runs"] / "linked"
    shutil.copytree(world["concepts"] / PLAIN_SET, elsewhere)
    record = json.loads((elsewhere / RECORD_NAME).read_bytes())
    record["set_id"] = "linked"
    (elsewhere / RECORD_NAME).write_text(json.dumps(record))
    assert read_set(elsewhere).set_id == "linked", "the linked set must be one the loader passes"
    (world["concepts"] / "linked").symlink_to(elsewhere, target_is_directory=True)
    context = _context(world)
    # The allowlist alone passes it: it lies beneath a root. Only the reader's own rule refuses.
    assert context.allowlist.resolve(world["concepts"] / "linked") == elsewhere
    with serving(context, ROUTES) as live, RECORDER.recording():
        status, _, body = live.request("GET", f"{LISTING}/linked")
        listed = live.json(LISTING)
    assert status == 403
    assert "does not lie in the folder of concept alternatives" in json.loads(body)["error"]
    assert [p for p in RECORDER.opened if p.startswith(str(elsewhere))] == []
    assert isinstance(listed, dict)
    assert "linked" not in [row["name"] for row in listed["sets"]]


def test_a_link_to_another_set_in_the_folder_serves_that_set_under_no_other_name(
    world: dict[str, Path],
) -> None:
    (world["concepts"] / "alias").symlink_to(
        world["concepts"] / PLAIN_SET, target_is_directory=True
    )
    status, answer = _get(world, f"{LISTING}/alias")
    assert status == 403
    assert "does not lie in the folder of concept alternatives" in answer["error"]
    assert "record" not in answer
    status, listed = _get(world, LISTING)
    assert "alias" not in [row["name"] for row in listed["sets"]]


def test_a_set_folder_that_is_a_link_out_of_every_root_is_refused(world: dict[str, Path]) -> None:
    outside = world["base"] / "outside" / "away"
    shutil.copytree(world["concepts"] / PLAIN_SET, outside)
    (world["concepts"] / "away").symlink_to(outside, target_is_directory=True)
    with serving(_context(world), ROUTES) as live, RECORDER.recording():
        status, _, body = live.request("GET", f"{LISTING}/away")
    assert status == 403
    assert "outside every root" in json.loads(body)["error"]
    assert [p for p in RECORDER.opened if p.startswith(str(outside))] == []


def test_a_record_that_is_a_link_to_another_file_is_refused_unread(
    world: dict[str, Path],
) -> None:
    # Another set's record, whole and valid, reached by a link from this set's folder.
    record = world["concepts"] / PLAIN_SET / RECORD_NAME
    record.unlink()
    record.symlink_to(world["concepts"] / INTEGRATED_SET / RECORD_NAME)
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 403
    assert answer["error"] == "the set's record is a link to another file"
    status, listed = _get(world, LISTING)
    rows = {row["name"]: row for row in listed["sets"]}
    assert rows[PLAIN_SET] == {"name": PLAIN_SET, "error": answer["error"]}


def test_a_record_that_names_another_set_than_its_folder_is_refused(
    world: dict[str, Path],
) -> None:
    shutil.copytree(world["concepts"] / PLAIN_SET, world["concepts"] / "renamed")
    assert read_set(world["concepts"] / "renamed").set_id == PLAIN_SET
    status, answer = _get(world, f"{LISTING}/renamed")
    assert status == 422
    assert answer["error"] == "the set's record names another set than its folder"
    assert "record" not in answer


def test_a_record_that_is_not_a_file_is_refused_before_anything_opens_it(
    world: dict[str, Path],
) -> None:
    record = world["concepts"] / PLAIN_SET / RECORD_NAME
    record.unlink()
    record.mkdir()
    with serving(_context(world), ROUTES) as live, RECORDER.recording():
        status, _, body = live.request("GET", f"{LISTING}/{PLAIN_SET}")
    assert status == 422
    assert json.loads(body)["error"] == "the set's record is not a file"


def test_a_name_no_folder_has_and_a_folder_with_no_record_are_not_found(
    world: dict[str, Path],
) -> None:
    for name, said in ((NOT_A_SET, "holds no record"), ("absent", "no set of that name")):
        status, answer = _get(world, f"{LISTING}/{name}")
        assert status == 404, name
        assert said in answer["error"]


@pytest.mark.parametrize("name", ["..", "%2e%2e", "a.b", ".hidden", "a%2fb", "x" * 65, "a%00b"])
def test_a_name_that_is_no_set_s_name_matches_no_route(world: dict[str, Path], name: str) -> None:
    status, answer = _get(world, f"{LISTING}/{name}")
    assert status == 404
    assert answer == {"error": "no route serves this path"}


def test_a_set_is_named_in_a_request_by_the_form_its_record_holds_its_own_name_to() -> None:
    (constraint,) = [meta for meta in get_args(SetId)[1:] if hasattr(meta, "pattern")]
    assert PARAMETERS["concept_set"].pattern == constraint.pattern


def test_with_no_folder_named_at_start_both_routes_say_so_and_read_nothing(
    world: dict[str, Path],
) -> None:
    with serving(_context(world, concepts=False), ROUTES) as live, RECORDER.recording():
        answers = [live.request("GET", t) for t in (LISTING, f"{LISTING}/{INTEGRATED_SET}")]
    for status, _, body in answers:
        assert status == 404
        assert json.loads(body) == {"error": "this server reads no concept alternatives"}
    assert [p for p in RECORDER.opened if p.startswith(str(world["concepts"]))] == []


# -- nothing chooses, and a set is no run -------------------------------------------------------


def test_the_two_concept_routes_are_reads_and_the_table_still_acts_in_one_place() -> None:
    found = [route for route in ROUTES if route.pattern.startswith("/api/concepts")]
    assert [(r.method, r.pattern, r.kind) for r in found] == [
        ("GET", "/api/concepts", "read"),
        ("GET", "/api/concepts/{set:concept_set}", "read"),
    ]
    assert [r.handler for r in found] == [concepts.listing, concepts.one]
    acts = [(r.method, r.pattern) for r in ROUTES if r.kind == "act"]
    assert acts == [("POST", "/api/runs/{root:index}/{name:name}/queue/decisions")]


def test_no_method_but_a_read_is_answered_on_a_set(world: dict[str, Path]) -> None:
    with serving(_context(world), ROUTES) as live:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for target in (LISTING, f"{LISTING}/{INTEGRATED_SET}"):
                status, headers, _ = live.request(method, target)
                assert status == 405, (method, target)
                if method == "POST":
                    # The one method the table names besides a read: not on these paths.
                    assert headers["allow"] == "GET, HEAD", target


def test_a_set_is_no_run_to_the_run_list_and_its_folder_is_no_run_root(
    world: dict[str, Path],
) -> None:
    context = _context(world)
    assert [root.path for root in context.allowlist.roots] == [world["runs"]]
    assert context.allowlist.concepts is not None
    assert context.allowlist.concepts.path == world["concepts"]
    with serving(context, ROUTES) as live:
        runs = live.json("/api/runs")
        status, _, _ = live.request("GET", f"/api/runs/1/{INTEGRATED_SET}/config")
    assert isinstance(runs, dict)
    assert [(run["root"], run["name"]) for run in runs["runs"]] == [(0, "run-1")]
    assert status == 404


def test_a_set_folder_holding_a_run_s_configuration_is_no_run_to_any_run_route_and_no_set(
    world: dict[str, Path],
) -> None:
    planted = world["concepts"] / INTEGRATED_SET / "run.json"
    shutil.copy(world["runs"] / "run-1" / "run.json", planted)
    context = _context(world)
    # The run scan the run routes use never walks the folder of sets.
    assert [name for _, name, _ in run_directories(context.allowlist)] == ["run-1"]
    with serving(context, ROUTES) as live, RECORDER.recording():
        runs = live.json("/api/runs")
        as_a_run = [
            live.request("GET", f"/api/runs/{root}/{INTEGRATED_SET}/{what}")[0]
            for root in (0, 1)
            for what in ("config", "events", "status")
        ]
        status, _, body = live.request("GET", f"{LISTING}/{INTEGRATED_SET}")
        listed = live.json(LISTING)
    assert isinstance(runs, dict) and isinstance(listed, dict)
    assert [(run["root"], run["name"]) for run in runs["runs"]] == [(0, "run-1")]
    assert as_a_run == [404] * 6
    assert str(planted) not in RECORDER.opened
    # And the folder is no set either, while it holds one.
    assert status == 422
    refusal = json.loads(body)
    assert refusal["error"] == "the folder holds a run's configuration, and a set is not a run"
    assert "record" not in refusal
    (row,) = [row for row in listed["sets"] if row["name"] == INTEGRATED_SET]
    assert row == {"name": INTEGRATED_SET, "error": refusal["error"]}


def test_no_write_walks_into_the_folder_of_sets(world: dict[str, Path]) -> None:
    context = _context(world)
    with pytest.raises(PathRefusedError, match="outside every root"):
        context.allowlist.open_directory(world["concepts"] / INTEGRATED_SET)


# -- a record's size, and what is said of a set that showed marked material -------------------


def test_a_record_longer_than_the_cap_is_refused_and_one_at_the_cap_is_read(
    world: dict[str, Path],
) -> None:
    assert concepts.CAP == 4 * 1024 * 1024
    path = world["concepts"] / PLAIN_SET / RECORD_NAME
    record = path.read_bytes().rstrip()
    # JSON allows space after its last value: the same record, padded to the cap exactly.
    path.write_bytes(record + b" " * (concepts.CAP - len(record)))
    assert path.stat().st_size == concepts.CAP
    assert _get(world, f"{LISTING}/{PLAIN_SET}")[0] == 200
    path.write_bytes(record + b" " * (concepts.CAP - len(record) + 1))
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 422
    assert answer == {
        "error": "the set's record is longer than the 4194304 bytes read here",
        "set": PLAIN_SET,
    }


def test_a_long_text_in_a_record_is_cut_and_a_direction_control_is_removed(
    world: dict[str, Path],
) -> None:
    path = world["concepts"] / PLAIN_SET / RECORD_NAME
    record = json.loads(path.read_bytes())
    record["model"] = "claude\u202e-opus\u2066\u0007 " + "m" * 5000
    record["claude_version"] = "2.1\u200f.322"
    record["alternatives"][0]["answered_by"] = "evil\u202dname\x1b[31m"
    path.write_text(json.dumps(record))
    with serving(_context(world), ROUTES) as live:
        _, _, body = live.request("GET", f"{LISTING}/{PLAIN_SET}")
        _, _, listed = live.request("GET", LISTING)
    for sent in (body.decode(), listed.decode()):
        for control in ("\\u202e", "\\u2066", "\\u0007", "\\u200f", "\\u202d", "\\u001b"):
            assert control not in sent.lower(), control
    answer = json.loads(body)["record"]
    assert answer["model"] == "claude-opus " + "m" * (concepts.MOST_TEXT - 12) + " … (cut)"
    assert concepts.MOST_TEXT == 2000
    assert answer["claude_version"] == "2.1.322"
    assert answer["alternatives"][0]["answered_by"] == "evilname[31m"
    (row,) = [row for row in json.loads(listed)["sets"] if row["name"] == PLAIN_SET]
    assert row["model"] == answer["model"]


def test_a_line_break_and_a_tab_in_a_text_are_kept() -> None:
    assert concepts.said("one\n\ttwo\r\x00") == "one\n\ttwo"


def test_a_refusal_s_own_text_is_cleaned_and_cut_too(world: dict[str, Path]) -> None:
    path = world["concepts"] / PLAIN_SET / RECORD_NAME
    record = json.loads(path.read_bytes())
    record["\u202e" + "k" * 5000] = 1
    path.write_text(json.dumps(record))
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 422
    assert "\u202e" not in answer["error"]
    assert answer["error"].endswith(" … (cut)")
    assert len(answer["error"]) < concepts.MOST_TEXT + 80


@pytest.mark.parametrize("stopped_on", [None, "usage_limit"], ids=["no stop", "the usage limit"])
def test_a_set_with_a_withheld_call_is_withheld_whatever_it_says_it_stopped_on(
    world: dict[str, Path], stopped_on: str | None
) -> None:
    path = world["concepts"] / STOPPED_SET / RECORD_NAME
    record = json.loads(path.read_bytes())
    record["stopped_on"] = stopped_on
    path.write_text(json.dumps(record))
    with serving(_context(world), ROUTES) as live:
        _, _, body = live.request("GET", f"{LISTING}/{STOPPED_SET}")
        _, _, listed = live.request("GET", LISTING)
    answer = json.loads(body)
    assert answer["shown"] is False
    assert "alternatives" not in answer["record"]
    assert answer["calls"] == {"value": 2, "unit": "1"}
    (row,) = [row for row in json.loads(listed)["sets"] if row["name"] == STOPPED_SET]
    assert row["shown"] is False and "statuses" not in row
    for sent in (json.dumps(answer), json.dumps(row)):
        for word in ("drive", "iface", "proposed", "tokens"):
            assert word not in sent, word


def test_each_of_the_record_s_three_places_alone_withholds_a_set() -> None:
    """The record's schema ties two of them together; the reader trusts none to imply another."""

    def record(stopped_on: str | None, canary: str, status: str) -> Any:  # noqa: ANN401
        one = SimpleNamespace(canary=canary, status=status)
        return SimpleNamespace(stopped_on=stopped_on, alternatives=(one,))

    assert concepts._showed_marked_material(record("canary_seen", "none_seen", "proposed"))
    assert concepts._showed_marked_material(record(None, "held_out", "proposed"))
    assert concepts._showed_marked_material(record(None, "review_material", "failed"))
    assert concepts._showed_marked_material(record(None, "none_seen", "withheld"))
    assert not concepts._showed_marked_material(record("usage_limit", "none_seen", "failed"))
    assert not concepts._showed_marked_material(record(None, "none_seen", "proposed"))


# -- what a refusal names, and what the server loads --------------------------------------------


def test_no_refusal_names_a_place_on_the_machine(world: dict[str, Path]) -> None:
    # A record with a second name on disk: the allowlist's own refusal, which names the path.
    record = world["concepts"] / PLAIN_SET / RECORD_NAME
    os.link(record, world["base"] / "second-name.json")
    outside = world["base"] / "outside" / "away"
    shutil.copytree(world["concepts"] / INTEGRATED_SET, outside)
    (world["concepts"] / "away").symlink_to(outside, target_is_directory=True)
    with serving(_context(world), ROUTES) as live:
        answers = [
            live.request("GET", target)
            for target in (f"{LISTING}/{PLAIN_SET}", f"{LISTING}/away", LISTING)
        ]
    assert [status for status, _, _ in answers] == [403, 403, 200]
    first = json.loads(answers[0][2])
    assert first == {
        "error": "the file has more than one name on disk, so its other name may be refused",
        "set": PLAIN_SET,
    }
    for _, _, body in answers:
        text = body.decode()
        assert str(world["base"]) not in text
        assert os.sep + "private" not in text and os.sep + "tmp" not in text
        assert "concepts.json" not in text


def test_a_pipe_named_as_a_record_is_refused_without_waiting_on_it(
    world: dict[str, Path],
) -> None:
    record = world["concepts"] / PLAIN_SET / RECORD_NAME
    record.unlink()
    os.mkfifo(record)
    status, answer = _get(world, f"{LISTING}/{PLAIN_SET}")
    assert status == 422
    assert answer["error"] == "the set's record is not a file"


def test_the_ui_server_loads_none_of_the_code_that_makes_a_model_call() -> None:
    """Every module of the UI package, imported in a fresh interpreter: what that loads."""
    code = (
        "import importlib, pkgutil, sys, physgate.ui\n"
        "for m in pkgutil.walk_packages(physgate.ui.__path__, 'physgate.ui.'):\n"
        "    importlib.import_module(m.name)\n"
        "print('\\n'.join(sorted(n for n in sys.modules if n.startswith('physgate'))))\n"
    )
    loaded = subprocess.run(  # noqa: S603 - this interpreter, a fixed program
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.split()
    assert "physgate.ui.concepts" in loaded and "physgate.concepts.record" in loaded
    assert "physgate.orchestrator.decompose" not in loaded
    assert [name for name in loaded if name.startswith("physgate.concepts.")] == [
        "physgate.concepts.record"
    ]


def test_the_record_s_causes_of_a_failed_call_are_the_call_s_own_list() -> None:
    from physgate.concepts import record
    from physgate.orchestrator import decompose

    assert get_args(record.FailureCause) == get_args(decompose.FailureCause)


# -- the start ----------------------------------------------------------------------------------


@pytest.fixture
def command(world: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> list[Context]:
    """The real command over the fixture build, stopped as it would start to serve."""
    monkeypatch.setattr(ui_cli, "_ui_root", lambda: world["ui"])
    monkeypatch.setattr(ui_cli, "_default_library", lambda: None)
    made = ui_server.make_server
    contexts: list[Context] = []

    def recorded(context: Context, **kwargs: Any) -> Any:  # noqa: ANN401 - the server's own
        contexts.append(context)
        return made(context, **kwargs)

    def interrupted(self: socketserver.BaseServer, poll_interval: float = 0.5) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(ui_server, "make_server", recorded)
    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", interrupted)
    return contexts


def test_the_command_takes_one_folder_of_sets_after_its_run_roots_and_says_which(
    world: dict[str, Path], command: list[Context], capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["ui", "--root", str(world["runs"]), "--concepts", str(world["concepts"])]
    assert main([*argv, "--port", "0"]) == 0
    started = json.loads(capsys.readouterr().out)
    assert started["roots"] == [str(world["runs"])]
    assert started["concepts"] == str(world["concepts"])
    (context,) = command
    assert context.allowlist.concepts is not None
    assert context.allowlist.concepts.path == world["concepts"]
    assert [root.path for root in context.allowlist.roots] == [world["runs"]]


def test_without_the_option_the_command_reads_no_folder_of_sets(
    world: dict[str, Path], command: list[Context], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["ui", "--root", str(world["runs"]), "--port", "0"]) == 0
    started = json.loads(capsys.readouterr().out)
    assert started["concepts"] is None
    (context,) = command
    assert context.allowlist.concepts is None
    assert [root.path for root in context.allowlist.roots] == [world["runs"]]


def test_the_option_is_taken_once(
    world: dict[str, Path], command: list[Context], capsys: pytest.CaptureFixture[str]
) -> None:
    other = world["base"] / "other"
    other.mkdir()
    argv = ["ui", "--root", str(world["runs"]), "--port", "0"]
    assert main([*argv, "--concepts", str(other), "--concepts", str(world["concepts"])]) == 0
    (context,) = command
    assert context.allowlist.concepts is not None
    assert context.allowlist.concepts.path == world["concepts"]
    assert len(context.allowlist.roots) == 1, "one folder of sets, and never a run root"


@pytest.mark.parametrize(
    ("place", "said"),
    [
        ("runs", "the folder of concept alternatives overlaps a run root"),
        ("runs/run-1", "the folder of concept alternatives overlaps a run root"),
        ("base", "the folder of concept alternatives overlaps a run root"),
        ("knowledge", "the folder of concept alternatives overlaps the library"),
        ("knowledge/control", "the folder of concept alternatives overlaps the library"),
        ("checkout", "the folder of concept alternatives overlaps the library"),
    ],
    ids=[
        "the run root",
        "inside it",
        "around it",
        "the library",
        "inside the library",
        "around the library",
    ],
)
def test_a_folder_of_sets_that_overlaps_a_run_root_or_the_library_refuses_the_start(
    world: dict[str, Path],
    command: list[Context],
    capsys: pytest.CaptureFixture[str],
    place: str,
    said: str,
) -> None:
    library = world["base"].parent / "checkout" / "knowledge"
    (library / "control").mkdir(parents=True)
    named = {"base": world["base"]}.get(place, world["base"] / place)
    if place.startswith("knowledge"):
        named = library.parent / place
    if place == "checkout":
        named = library.parent
    argv = ["ui", "--root", str(world["runs"]), "--library", str(library), "--port", "0"]
    assert main([*argv, "--concepts", str(named)]) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"].startswith(said)
    assert command == [], "refused before any server was made"


def test_the_start_check_is_the_reader_s_own_and_refuses_as_a_start_refusal(
    world: dict[str, Path],
) -> None:
    with pytest.raises(StartupRefusedError, match="overlaps a run root"):
        context_over(world["runs"], ui_root=world["ui"], concepts=world["runs"] / "run-1")
