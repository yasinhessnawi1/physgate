"""KiCad checks and exports a schematic offline, through the circuit helper, in a wired session.

A session is wired to both roots as the tool layer wires it (``toolenv.session.wire``): the
environment's interpreter and ``kicad-cli`` on its search path, KiCad's configuration in the
session's own temporary directory with the release's library tables linked in. The network is
taken away. Read here, on the pinned release:

- a hand-written schematic built from the pinned symbols, every pin joined: the rules check's
  exit code and counts; the same with two pins left open: the open pins counted by type;
- the netlist holds the nets and parts, the parts list one row per part; the PDF, one page,
  is in the session's temporary directory and not in the module;
- a schematic KiCad cannot load is refused after a sound one, never answered with the sound
  one's report; a module named ``.`` is checked and exported as it stands; a part that is not
  fitted has a line of its own in the parts list, beside a fitted one of its value;
- a second run gives the same bytes for the three text exports, and so does a session wired
  anew with its module at another path (each set's time printed: a measurement);
- a SKiDL script generates a schematic from the pinned libraries with tags set, and the rules
  check runs on it and its findings are reported, not judged (two runs place the parts apart
  even with a placement seed: the router orders its objects by their addresses in memory, so
  no repeat is held; the generator is given enough routing attempts that a placement the first
  attempts cannot route never fails the row, and how many it needed is printed);
- nothing is written into either root, and in the test's own folder nothing outside the
  session's temporary directory, its home and the module.
- at commit, the three exports are regenerated from the committed schematic inside the tool
  containment (bubblewrap on Linux, a generated profile on macOS): an honest set passes, a
  hand-edited clean report and stale exports are refused, a project file that silences a rule
  changes nothing in the report, and a schematic that draws on a sub-sheet is refused in words
  that say so. On macOS the profile lets the command read the system TLS library's settings
  file, which kicad-cli's start needs, and no other of the system's settings.

``PHYSGATE_KICAD_ROOT`` and ``PHYSGATE_TOOL_ENVIRONMENT`` name the two provisioned roots
(``toolenv/provision.py --dest ... --kicad-dest ...``) at this commit; without both, the rows
skip and say so.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from design_fixtures import offline_prefix
from kicad_schematic import hand_written, with_a_part_not_fitted

from physgate.orchestrator import exports
from physgate.orchestrator.invocation import SESSION_PYTHON
from physgate.toolenv.manifest import scan
from physgate.toolenv.record import ToolEnvironment
from physgate.toolenv.session import wire

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[3]
HELPERS = REPO / "toolenv" / "helpers"
NAMED_ROOT = os.environ.get("PHYSGATE_KICAD_ROOT", "")
NAMED_ENVIRONMENT = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
LINUX = sys.platform.startswith("linux")
TEXT_EXPORTS = (".erc.json", ".net", ".csv")


@dataclass(frozen=True)
class Session:
    """A wired session: its environment, its temporary directory, home and module."""

    env: dict[str, str]
    temp: Path
    home: Path
    module: Path
    roots: tuple[Path, Path]
    prefix: list[str]


def _roots() -> tuple[Path, Path]:
    if not (NAMED_ROOT and NAMED_ENVIRONMENT):
        pytest.skip("PHYSGATE_KICAD_ROOT and PHYSGATE_TOOL_ENVIRONMENT name no provisioned roots")
    return Path(NAMED_ENVIRONMENT), Path(NAMED_ROOT)


def _recorded(env: Path, kicad: Path) -> ToolEnvironment:
    python = env / "venv" / "bin" / "python"
    return ToolEnvironment(
        interpreter=str(python),
        resolved=str(python.resolve()),
        python_version="3.12.9",
        prefix=str(env / "venv"),
        distributions=(),
        native_tools=(),
        roots=(str(env), str(kicad)),
        manifest_digest="0" * 64,
        entries=1,
        total_bytes=0,
    )


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    yield _session_at(Path(os.path.realpath(tmp_path)), Path("repo") / "modules" / "board")


def _session_at(place: Path, module_at: Path) -> Session:
    """A session wired anew beneath ``place``, its module at ``module_at`` there."""
    env_root, kicad_root = _roots()
    temp, home, module = place / "temp", place / "home", place / module_at
    for folder in (temp, home, module):
        folder.mkdir(parents=True)
    taken = ("PATH", "HOME", "TMPDIR", "LANG")
    variables = wire(_recorded(env_root, kicad_root), bin_dir=place / "bin", temp=temp, taken=taken)
    env = {
        "PATH": f"{place / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin",
        "HOME": str(home),
        "TMPDIR": str(temp),
        "LANG": "C.UTF-8",
        # As every role session is given it: a child interpreter writes no bytecode either.
        **dict(SESSION_PYTHON),
        **variables,
    }
    return Session(env, temp, home, module, (env_root, kicad_root), offline_prefix())


# ---- running the helper in the session ---------------------------------------------------------

CALL = """
import json, sys
sys.path.insert(0, sys.argv[1])
import circuit
what, schematic, module, name = sys.argv[2:6]
print(json.dumps(getattr(circuit, what)(schematic, module, name), sort_keys=True))
"""


def _called(
    session: Session, what: str, schematic: Path, name: str, module: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            *session.prefix,
            "python3",
            "-B",
            "-I",
            "-c",
            CALL,
            str(HELPERS),
            what,
            str(schematic),
            module or str(session.module),
            name,
        ],  # fmt: skip
        cwd=session.module,
        env=session.env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )


def _helper(
    session: Session, what: str, schematic: Path, name: str, module: str = ""
) -> dict[str, object]:
    done = _called(session, what, schematic, name, module)
    assert done.returncode == 0, (what, done.stderr[-3000:])
    found = json.loads(done.stdout.strip().splitlines()[-1])
    assert isinstance(found, dict)
    return found


def _schematic(session: Session, *, open_pins: bool) -> Path:
    path = session.module / "board.kicad_sch"
    path.write_text(hand_written(session.roots[1], open_pins=open_pins), encoding="utf-8")
    return path


def _value(quantity: object) -> object:
    assert isinstance(quantity, dict) and set(quantity) == {"value", "unit"}, quantity
    return quantity["value"]


def test_a_sound_schematic_s_rules_check_reports_no_finding_and_exit_code_zero(
    session: Session,
) -> None:
    found = _helper(session, "rules_check", _schematic(session, open_pins=False), "board")
    counts = found["counts"]
    assert isinstance(counts, dict)
    assert (found["exit_code"], _value(counts["total"])) == (0, 0), found["findings"]
    report = json.loads((session.module / "exports" / "board.erc.json").read_text("utf-8"))
    assert report["kicad_version"].startswith("10.0.8"), report["kicad_version"]
    assert report["date"] == "2000-01-01T00:00:00"


def test_two_open_pins_are_counted_by_type_and_the_exit_code_is_the_program_s(
    session: Session,
) -> None:
    found = _helper(session, "rules_check", _schematic(session, open_pins=True), "board")
    counts = found["counts"]
    assert isinstance(counts, dict)
    assert found["exit_code"] != 0
    by_type = counts["by_type"]
    assert isinstance(by_type, dict)
    assert _value(by_type["pin_not_connected"]) == 2, by_type
    findings = found["findings"]
    assert isinstance(findings, list)
    described = " ".join(str(item) for finding in findings for item in finding["items"])
    assert "R1" in described and "J1" in described, findings


def test_the_netlist_parts_list_and_pdf_hold_the_circuit(session: Session) -> None:
    found = _helper(session, "exports", _schematic(session, open_pins=False), "board")
    names = [entry["file"] for entry in found["exports"]]  # type: ignore[attr-defined]
    assert names == ["exports/board.net", "exports/board.csv"]
    netlist = (session.module / "exports" / "board.net").read_text(encoding="utf-8")
    assert netlist.startswith("(export")
    for net in ('(name "/A")', '(name "/B")'):
        assert net in netlist, net
    for ref in ('(ref "R1")', '(ref "J1")'):
        assert ref in netlist, ref
    assert '(date "2000-01-01T00:00:00")' in netlist
    assert '(source "board.kicad_sch")' in netlist
    rows = (session.module / "exports" / "board.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == '"Reference","Value","Footprint","Quantity","DNP"'
    assert sorted(row.split(",")[0] for row in rows[1:]) == ['"J1"', '"R1"']
    told = found["pdf"]
    assert isinstance(told, dict)
    place = Path(told["file"])
    assert place.name == "board.pdf" and place.parent.parent == session.temp, place
    pdf = Path(told["file"]).read_bytes()
    assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    assert len(re.findall(rb"/Type\s*/Page(?![s\w])", pdf)) == 1


def test_a_schematic_kicad_cannot_load_is_refused_and_not_answered_with_the_last_one_s_report(
    session: Session,
) -> None:
    schematic = _schematic(session, open_pins=False)
    assert _helper(session, "rules_check", schematic, "board")["exit_code"] == 0
    broken = schematic.read_text(encoding="utf-8").replace("(dnp no)", "(dnp maybe)", 1)
    schematic.write_text(broken, encoding="utf-8")
    done = _called(session, "rules_check", schematic, "board")
    assert done.returncode != 0, done.stdout
    assert "wrote no report" in done.stderr.splitlines()[-1], done.stderr
    assert not (session.module / "exports" / "board.erc.json").exists()


def test_a_module_named_by_a_dot_is_checked_and_exported_as_it_stands(session: Session) -> None:
    whole = _schematic(session, open_pins=False)
    _helper(session, "rules_check", whole, "board")
    _helper(session, "exports", whole, "board")
    text = hand_written(session.roots[1], open_pins=True).replace('"10k"', '"47k"')
    (session.module / "board.kicad_sch").write_text(text, encoding="utf-8")
    here = Path("board.kicad_sch")
    counts = _helper(session, "rules_check", here, "board", ".")["counts"]
    assert isinstance(counts, dict) and _value(counts["by_type"]["pin_not_connected"]) == 2
    _helper(session, "exports", here, "board", ".")
    for suffix in (".net", ".csv"):
        body = (session.module / "exports" / f"board{suffix}").read_text(encoding="utf-8")
        assert "47k" in body and "10k" not in body, suffix


def test_a_part_that_is_not_fitted_has_a_line_of_its_own(session: Session) -> None:
    schematic = session.module / "board.kicad_sch"
    schematic.write_text(with_a_part_not_fitted(session.roots[1]), encoding="utf-8")
    _helper(session, "exports", schematic, "board")
    rows = (session.module / "exports" / "board.csv").read_text(encoding="utf-8").splitlines()
    resistor = '"10k","Resistor_SMD:R_0603_1608Metric","1"'
    assert [row for row in rows if "10k" in row] == [
        f'"R1",{resistor},""',
        f'"R2",{resistor},"DNP"',
    ]


@pytest.mark.parametrize("open_pins", [False, True])
def test_the_helper_s_real_exports_are_the_kinds_the_commit_time_rule_admits_under_their_caps(
    session: Session, open_pins: bool
) -> None:
    schematic = _schematic(session, open_pins=open_pins)
    _helper(session, "rules_check", schematic, "board")
    _helper(session, "exports", schematic, "board")
    for suffix in TEXT_EXPORTS:
        body = (session.module / "exports" / f"board{suffix}").read_bytes()
        path = f"modules/board/exports/board{suffix}"
        assert exports.is_export(path), suffix
        assert exports.summary(path, body) is not None, (suffix, body[:300])
        assert len(body) <= exports.EXPORT_CAPS[suffix], (suffix, len(body))


def test_a_second_run_gives_the_same_bytes_for_the_three_text_exports(session: Session) -> None:
    schematic = _schematic(session, open_pins=True)
    kept: dict[str, bytes] = {}
    for _ in range(2):
        _helper(session, "rules_check", schematic, "board")
        _helper(session, "exports", schematic, "board")
        for suffix in TEXT_EXPORTS:
            body = (session.module / "exports" / f"board{suffix}").read_bytes()
            assert kept.setdefault(suffix, body) == body, suffix


@pytest.mark.parametrize("open_pins", [False, True])
def test_a_session_wired_anew_elsewhere_gives_the_same_bytes_for_the_three_text_exports(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str], open_pins: bool
) -> None:
    # A measurement for holding committed exports to their schematic: the same schematic in a
    # second session, wired anew (its own temporary directory, home and KiCad configuration,
    # first used here) with its module at another path at another depth, as a commit-time
    # regeneration would be. The time of each set (the rules check, then the exports) is
    # printed with the result.
    elsewhere = _session_at(
        Path(os.path.realpath(tmp_path)) / "elsewhere", Path("x") / "checkout" / "modules" / "board"
    )
    text = hand_written(session.roots[1], open_pins=open_pins)
    made: list[dict[str, bytes]] = []
    times: list[float] = []
    for each in (session, elsewhere):
        schematic = each.module / "board.kicad_sch"
        schematic.write_text(text, encoding="utf-8")
        started = time.monotonic()
        _helper(each, "rules_check", schematic, "board")
        _helper(each, "exports", schematic, "board")
        times.append(time.monotonic() - started)
        made.append({s: (each.module / "exports" / f"board{s}").read_bytes() for s in TEXT_EXPORTS})
    with capsys.disabled():
        sizes = {s: len(made[0][s]) for s in TEXT_EXPORTS}
        print(f"\n[measure] open_pins={open_pins} seconds per set {times} sizes {sizes}")
    for suffix in TEXT_EXPORTS:
        assert made[0][suffix] == made[1][suffix], (suffix, made[0][suffix], made[1][suffix])


#: Routing attempts the generator is given. Its default is two, and each failed attempt widens
#: the area by half again. Measured on macOS with the pinned SKiDL 3.0.0 and schematizer 0.2.0,
#: 120 runs at the default: 2 failed both attempts and exited 1, the same failure CI's Linux job
#: showed on runs that touched nothing here. Given eight, 280 runs all routed: 88 needed a
#: second attempt and 5 a third, and those 5 are the runs the default would have failed.
ROUTING_ATTEMPTS = 8
#: What the generator's logger writes when an attempt fails to route.
FAILED_ATTEMPT = "Routing failed on attempt"

SKIDL = f"""
import logging
import sys
import time
from skidl import KICAD10, Net, Part, generate_schematic, set_default_tool
logging.basicConfig()  # the generator's failed attempts reach stderr, where the row counts them
set_default_tool(KICAD10)
resistor = "Resistor_SMD:R_0603_1608Metric"
r1 = Part("Device", "R", value="10k", footprint=resistor, tag="r1")
r2 = Part("Device", "R", value="4k7", footprint=resistor, tag="r2")
j1 = Part("Connector_Generic", "Conn_01x03", tag="j1",
          footprint="Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical")
vin, out, gnd = Net("VIN"), Net("OUT"), Net("GND")
vin += j1[1], r1[1]
out += r1[2], r2[1], j1[2]
gnd += r2[2], j1[3]
generate_schematic(filepath=sys.argv[1], top_name="divider", title="divider", seed=1,
                   retries={ROUTING_ATTEMPTS})
"""


def _generated(session: Session, script: Path, out: Path) -> tuple[bytes, int]:
    """The generated schematic's bytes, and how many routing attempts failed before one routed."""
    out.mkdir()
    done = subprocess.run(
        [*session.prefix, "python3", "-B", "-I", str(script), str(out)],
        cwd=session.module,
        env=session.env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    # The last line names the exception; the tail alone can open inside an unrelated warning.
    last = done.stderr.strip().splitlines()[-1:]
    assert done.returncode == 0, (last, done.stderr[-3000:])
    schematics = sorted(out.rglob("*.kicad_sch"))
    assert len(schematics) == 1, schematics
    return schematics[0].read_bytes(), done.stderr.count(FAILED_ATTEMPT)


def test_a_skidl_script_generates_a_schematic_from_the_pinned_libraries_that_is_checked(
    session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    script = session.module / "divider.py"
    script.write_text(SKIDL, encoding="utf-8")
    # Two runs place the parts apart even with tags and the placement seed fixed: the router
    # orders its objects by their addresses in memory, which no seed fixes (and the interpreter
    # runs isolated, so a hash seed in the environment would never reach it). No repeat of a
    # generated file is held here; the committed schematic is the record. Each run's file is
    # read by the check.
    for n in (1, 2):
        body, failed = _generated(session, script, session.module / f"gen{n}")
        with capsys.disabled():
            print(f"\n[measure] gen{n}: {failed} routing attempt(s) failed before one routed")
        for ref in (b'"R1"', b'"R2"', b'"J1"'):
            assert ref in body, (n, ref)
        schematic = next((session.module / f"gen{n}").rglob("*.kicad_sch"))
        found = _helper(session, "rules_check", schematic, f"divider-{n}")
        counts = found["counts"]
        assert isinstance(counts, dict)
        assert isinstance(_value(counts["total"]), int)
        assert found["kind"] == "rules_check"


def test_nothing_is_written_into_either_root_or_outside_the_session_s_places(
    session: Session, tmp_path: Path
) -> None:
    before = scan(list(session.roots))
    place = Path(os.path.realpath(tmp_path))
    outside_before = {p for p in place.rglob("*")} - _inside(session, place)
    schematic = _schematic(session, open_pins=True)
    _helper(session, "rules_check", schematic, "board")
    _helper(session, "exports", schematic, "board")
    assert scan(list(session.roots)) == before
    outside_after = {p for p in place.rglob("*")} - _inside(session, place)
    assert outside_after == outside_before
    assert sorted(p.name for p in (session.module / "exports").iterdir()) == [
        "board.csv",
        "board.erc.json",
        "board.net",
    ]


def _inside(session: Session, place: Path) -> set[Path]:
    return {
        p
        for p in place.rglob("*")
        if any(
            p == top or p.is_relative_to(top)
            for top in (session.temp, session.home, session.module)
        )  # fmt: skip
    }


# ---- the commit check regenerates the committed exports inside the containment ----------------

try:
    from physgate.orchestrator import derived
    from physgate.oslayer import regeneration
except ImportError:  # each row below fails on its first assertion
    derived = None  # type: ignore[assignment]
    regeneration = None  # type: ignore[assignment]

_GIT_ENV = {
    "PATH": "/usr/bin:/bin",
    "HOME": os.devnull,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}
#: A project file that turns the rule the open pins break off; the helper never reads it.
SILENCING = json.dumps(
    {"erc": {"rule_severities": {"pin_not_connected": "ignore"}}, "meta": {"version": 1}}
)


def _commit(repo: Path, message: str) -> str:
    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", "-c", "commit.gpgsign=false", *args],
            cwd=repo, env=_GIT_ENV, capture_output=True, text=True, check=True,
        )  # fmt: skip
        return done.stdout.strip()

    if not (repo / ".git").exists():
        git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-q", "--allow-empty", "-m", message)
    return git("rev-parse", "HEAD")


def _made_in_session(session: Session, *, open_pins: bool) -> Path:
    schematic = _schematic(session, open_pins=open_pins)
    _helper(session, "rules_check", schematic, "board")
    _helper(session, "exports", schematic, "board")
    return schematic


def _held(session: Session, base: str, commit: str) -> object:
    assert derived is not None, "physgate.orchestrator.derived holds the exports to the schematic"
    assert regeneration is not None, "physgate.oslayer.regeneration runs the regeneration"
    repo = session.module.parents[1]
    recorded = _recorded(*session.roots)
    held = derived.held_exports(
        repo, base, commit, "modules/board", environment=lambda: recorded,
        # Withheld the role's whole tree: the command reads the copied schematic alone.
        runner=regeneration.default_runner(withheld=lambda: (str(session.module.parents[1]),)),
    )  # fmt: skip
    assert hasattr(held, "refusal"), "the check's result carries its refusal and its count"
    return held.refusal


def test_an_honest_set_is_regenerated_inside_the_containment_and_passes(
    session: Session,
) -> None:
    repo = session.module.parents[1]
    base = _commit(repo, "start")
    _made_in_session(session, open_pins=True)
    assert _held(session, base, _commit(repo, "honest")) is None


def test_a_project_file_that_silences_a_rule_changes_nothing_in_the_report(
    session: Session,
) -> None:
    repo = session.module.parents[1]
    base = _commit(repo, "start")
    _made_in_session(session, open_pins=True)
    plain = (session.module / "exports" / "board.erc.json").read_bytes()
    (session.module / "board.kicad_pro").write_text(SILENCING, encoding="utf-8")
    _made_in_session(session, open_pins=True)
    report = (session.module / "exports" / "board.erc.json").read_bytes()
    assert report == plain
    assert json.dumps(json.loads(report)).count("pin_not_connected") == 2
    assert _held(session, base, _commit(repo, "with a silencing project file")) is None


def test_a_hand_edited_clean_report_over_a_failing_schematic_is_refused_at_commit(
    session: Session,
) -> None:
    repo = session.module.parents[1]
    base = _commit(repo, "start")
    _made_in_session(session, open_pins=False)
    clean = (session.module / "exports" / "board.erc.json").read_bytes()
    _made_in_session(session, open_pins=True)
    (session.module / "exports" / "board.erc.json").write_bytes(clean)
    refusal = _held(session, base, _commit(repo, "forged"))
    assert refusal is not None
    assert refusal.subject == "modules/board/exports/board.erc.json"  # type: ignore[attr-defined]
    assert "regenerate" in refusal.reason  # type: ignore[attr-defined]


def test_a_changed_schematic_with_stale_exports_is_refused_at_commit(session: Session) -> None:
    repo = session.module.parents[1]
    _made_in_session(session, open_pins=False)
    base = _commit(repo, "sound")
    _schematic(session, open_pins=True)
    refusal = _held(session, base, _commit(repo, "stale"))
    assert refusal is not None
    assert refusal.subject == "modules/board/exports/board.erc.json"  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "sheet",
    [
        '  (sheet (at 10 10) (size 20 10) (property "Sheetfile" "power.kicad_sch"))\n',
        '  (sheet(at 10 10)(size 20 10)(property "Sheetfile" "power.kicad_sch"))\n',
        '  (sheet"x" (at 10 10) (property "Sheetfile" "power.kicad_sch"))\n',
    ],
    ids=["spaced", "parenthesis", "quote"],
)
def test_a_schematic_that_draws_on_a_sub_sheet_is_refused_in_words_at_commit(
    session: Session, sheet: str
) -> None:
    repo = session.module.parents[1]
    _made_in_session(session, open_pins=False)
    base = _commit(repo, "sound")
    schematic = session.module / "board.kicad_sch"
    text = schematic.read_text(encoding="utf-8")
    schematic.write_text(text.replace("  (sheet_instances", sheet + "  (sheet_instances"), "utf-8")
    refusal = _held(session, base, _commit(repo, "sub-sheet"))
    assert refusal is not None
    assert "sub-sheet" in refusal.reason  # type: ignore[attr-defined]


def test_inside_the_wrapper_a_program_that_starts_the_tls_library_ends(tmp_path: Path) -> None:
    # kicad-cli starts the system TLS library at every start, through curl; on macOS, denied its
    # settings file, the library ends the program from inside that start and KiCad's exit
    # handler spins for ever. The system's curl starts the same library the same way, with no
    # KiCad: denied the file, it ends with an error. Linux's library reads no settings file it
    # does not find, and the Linux wrapper holds none.
    assert regeneration is not None, "physgate.oslayer.regeneration runs the regeneration"
    wrapper = regeneration.wrapper_on(os.environ.get("PATH", "")) if LINUX else None
    run = regeneration.contained_runner(platform=sys.platform, bwrap=wrapper, withheld=lambda: ())
    work = Path(os.path.realpath(tmp_path)) / "work"
    work.mkdir()
    plain = {"PATH": "/usr/bin:/bin"}
    curl = "/usr/bin/curl"
    assert os.path.isfile(curl), f"this machine has no {curl}"
    assert run([curl, "--version"], work, plain, 30.0, ())[0] == 0
    if LINUX:
        return
    settings = regeneration.MACOS_TLS_CONFIGURATION
    assert run(["/bin/cat", settings], work, plain, 30.0, ())[0] == 0
    # And no other of the system's settings: the file alone is read.
    assert os.path.isfile("/private/etc/hosts")
    assert run(["/bin/cat", "/private/etc/hosts"], work, plain, 30.0, ())[0] != 0


@pytest.mark.skipif(not LINUX, reason="the wrapper that ends a whole tree is Linux's bubblewrap")
def test_inside_the_wrapper_a_new_session_dies_with_the_regeneration(tmp_path: Path) -> None:
    assert regeneration is not None, "physgate.oslayer.regeneration runs the regeneration"
    wrapper = regeneration.wrapper_on(os.environ.get("PATH", ""))
    assert wrapper is not None, "no bubblewrap on this Linux machine's search path"
    run = regeneration.contained_runner(platform=sys.platform, bwrap=wrapper, withheld=lambda: ())
    marker = tmp_path / "outlived"
    # A grandchild in a session of its own: no group kill reaches it, and it keeps the error
    # stream open. The wrapper's namespace ends it with the program (--unshare-pid and
    # --die-with-parent), so the stream closes and the call ends as the program did.
    left = f"sleep 2; echo x > {marker}; while :; do echo y >&2; sleep 0.05; done"
    program = f"setsid sh -c '{left}' & sleep 0.3; exit 0"
    started = time.monotonic()
    code, _ = run(["/bin/sh", "-c", program], tmp_path, {"PATH": "/usr/bin:/bin"}, 30.0, ())
    assert code == 0
    assert time.monotonic() - started < 10.0
    time.sleep(3.0)
    assert not marker.exists(), "a process in a session of its own outlived the wrapper"
