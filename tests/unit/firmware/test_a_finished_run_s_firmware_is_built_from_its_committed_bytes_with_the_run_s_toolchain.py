"""A finished run's firmware is built from its committed bytes with the run's toolchain.

The run is a real git repository with its integration worktree where a run keeps it; the tool
environment is a stand-in root whose programs answer the versions the run recorded, and the build
is a stand-in that leaves an ELF and a HEX where PlatformIO would. No row needs the toolchain.
Held:

- only a module the log plans for the firmware role and merges is built, from the bytes git holds
  at its merge commit, given to the build alone in a folder of the call's own; a module that
  lies otherwise in the merged work, or that commits a link, is not built, and says so; a
  ``.gitignore`` and a ``.gitkeep`` are left out of the build, and the record names each;
- the ELF, the HEX and the record are written into the run's ``firmware`` folder and nowhere
  else, the same bytes every time; the record says whether the ELF is the simulated image, and
  a rebuilt ELF that is not is still written, said to differ;
- the toolchain is the one the run recorded: ``avr-gcc`` and PlatformIO answering otherwise
  refuses the whole call; a root that moved is found where it is named;
- nothing is written while a command drives the run, into a folder inside the run that is not
  its own, or through a link; whatever the build does other than leave one environment's
  image is no image.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from firmware_helpers import (
    ELF,
    ELF_SHA256,
    FILES,
    HEX,
    MODULE,
    Run,
    StandIn,
    finished_run,
    git,
    tool_root,
    tree_of,
)

from physgate.build.firmware import record, run
from physgate.build.firmware.run import (
    Found,
    RunError,
    build_roots,
    build_run,
    exit_status,
    main,
    toolchain,
)
from physgate.build.schematics.kicad import Kicad, exported
from physgate.oslayer import regeneration
from physgate.oslayer.containment import ContainmentError, seatbelt_profile
from physgate.roles import ROLES
from physgate.roles.role import Role
from physgate.toolenv.session import SessionWiring
from physgate.ui import design_files


@pytest.fixture
def made(tmp_path: Path) -> Run:
    return finished_run(tmp_path)


@pytest.fixture
def found(made: Run) -> Found:
    return toolchain(made.run_dir)


def _build(made: Run, found: Found, runner: StandIn, out: Path | None = None) -> run.Outcome:
    return build_run(made.run_dir, out or made.run_dir / "firmware", found, runner=runner)


def _record(made: Run) -> record.ImageRecord:
    return record.parse((made.images / "firmware.image.json").read_bytes())


# -- what is built, and from what ---------------------------------------------------------------


def test_the_firmware_module_is_built_into_the_run_s_own_folder_with_its_record(
    made: Run, found: Found
) -> None:
    runner = StandIn()
    outcome = _build(made, found, runner)
    assert [(line.module, line.change, line.reason) for line in outcome.lines] == [
        (MODULE, "built", None)
    ]
    assert outcome.lines[0].matches_simulated is True
    assert exit_status(outcome) == run.EXIT_MADE
    assert (made.images / "firmware.elf").read_bytes() == ELF
    assert (made.images / "firmware.hex").read_bytes() == HEX
    told = _record(made)
    assert (told.module, told.commit, told.environment) == (MODULE, made.commit, "balboa")
    assert (told.elf.sha256, told.simulated.elf_sha256, told.matches_simulated) == (
        ELF_SHA256,
        ELF_SHA256,
        True,
    )
    assert told.simulated.records == ("avrsim_results.json",)
    # Every file the merge commit holds of the module, as built: the build's whole input.
    assert {one.file: one.sha256 for one in told.sources} == {
        place: record.sha256_of(data) for place, data in FILES.items()
    }
    assert told.toolchain.avr_gcc == "avr-gcc (GCC) 7.3.0"
    assert told.toolchain.pio == "platformio 6.2.0"
    assert told.toolchain.platformio == (
        "platformio/atmelavr@5.3.0",
        "platformio/toolchain-atmelavr@1.70300.191015",
        "pololu/Balboa32U4@1.1.2",
    )
    assert sorted(os.listdir(made.images)) == [
        "firmware.elf",
        "firmware.hex",
        "firmware.image.json",
    ]
    # The record says nothing of when or where: no path of this machine is in it.
    text = (made.images / "firmware.image.json").read_text()
    assert str(made.run_dir.parent.parent) not in text and "2026" not in text


def test_the_build_is_given_the_committed_files_alone_and_runs_pio_on_them(
    made: Run, found: Found
) -> None:
    runner = StandIn()
    _build(made, found, runner)
    ((argv, given, roots),) = runner.calls
    assert given == FILES
    assert argv[:3] == [str(found.pio), "run", "-d"]
    assert "-e" not in argv
    assert str(made.run_dir) not in " ".join(argv)
    assert roots[: len(found.roots)] == list(found.roots)


def test_the_screen_reads_the_record_the_command_wrote(made: Run, found: Found) -> None:
    _build(made, found, StandIn())
    assert record.parse(record.render(_record(made))) == _record(made)
    assert design_files.IMAGE_SAME == "rebuilt, the same bytes as the simulated image"


def test_only_merged_modules_of_the_firmware_role_are_built(made: Run, found: Found) -> None:
    assert [one.module for one in run.firmware_modules(made.run_dir)] == [MODULE]


def test_nothing_else_of_the_run_is_written(made: Run, found: Found) -> None:
    before = tree_of(made.run_dir)
    _build(made, found, StandIn())
    assert tree_of(made.run_dir, without="firmware") == before
    assert sorted(set(tree_of(made.run_dir)) - set(before)) == [
        "firmware",
        "firmware/modules",
        f"firmware/{MODULE}",
        f"firmware/{MODULE}/firmware.elf",
        f"firmware/{MODULE}/firmware.hex",
        f"firmware/{MODULE}/firmware.image.json",
    ]


def test_a_second_build_gives_the_same_bytes_and_changes_nothing(made: Run, found: Found) -> None:
    _build(made, found, StandIn())
    first = tree_of(made.run_dir)
    stamp = (made.images / "firmware.image.json").stat().st_mtime_ns
    outcome = _build(made, found, StandIn())
    assert [line.change for line in outcome.lines] == ["unchanged"]
    assert tree_of(made.run_dir) == first
    assert (made.images / "firmware.image.json").stat().st_mtime_ns == stamp


def test_a_rebuilt_image_that_is_not_the_simulated_one_is_written_and_said_to_differ(
    made: Run, found: Found
) -> None:
    other = ELF + b"\x00 built at another path"
    outcome = _build(made, found, StandIn({"balboa": (other, HEX)}))
    ((line),) = outcome.lines
    assert (line.change, line.matches_simulated) == ("built", False)
    told = _record(made)
    assert (told.matches_simulated, told.simulated.elf_sha256) == (False, ELF_SHA256)
    assert told.elf.sha256 == record.sha256_of(other)


def test_a_module_that_lies_otherwise_than_its_commit_holds_it_is_not_built(
    made: Run, found: Found
) -> None:
    (made.module / "src" / "main.cpp").write_bytes(b"void setup() { /* edited */ }\n")
    runner = StandIn()
    outcome = _build(made, found, runner)
    ((line),) = outcome.lines
    assert line.change == "not built" and line.image is None
    assert "not the bytes its module's merge committed" in (line.reason or "")
    assert runner.calls == []
    assert not (made.run_dir / "firmware").exists()
    assert exit_status(outcome) == run.EXIT_NOT_ALL


def test_a_module_that_commits_a_link_is_not_built(made: Run, found: Found) -> None:
    os.symlink("../platformio.ini", made.module / "src" / "linked.ini")
    made.commit_all("a link merged")
    made.log({"kind": "merged", "subtask_id": "t1", "merge_commit": made.commit})
    runner = StandIn()
    ((line),) = _build(made, found, runner).lines
    assert (line.change, runner.calls) == ("not built", [])
    assert "as a link or a submodule" in (line.reason or "")


@pytest.mark.parametrize(
    "name",
    [
        "src/my file.h",
        "src/two\nlines.h",
        ".gitattributes",
        ".gitignore.bak",
        ".gitignores",
        ".GITIGNORE",
        ".gitkeep\n",
        "x.gitkeep ",
        ".gitignore/main.h",
        "src/.gitkeep/.gitkeep",
        ".hidden/.gitignore",
    ],
)
def test_a_module_that_commits_a_name_that_is_not_plain_is_refused_by_that_name(
    made: Run, found: Found, name: str
) -> None:
    place = made.module / name
    place.parent.mkdir(exist_ok=True)
    place.write_bytes(b".pio\n")
    made.commit_all("a name merged")
    made.log({"kind": "merged", "subtask_id": "t1", "merge_commit": made.commit})
    runner = StandIn()
    ((line),) = _build(made, found, runner).lines
    assert (line.change, runner.calls) == ("not built", [])
    assert f"the module commits {name!r}, whose name is not plain" in (line.reason or "")
    assert "\n" not in (line.reason or "")


def _merges(made: Run, files: Mapping[str, bytes]) -> None:
    """Commit ``files`` into the module and merge it again."""
    for inside, data in files.items():
        path = made.module.joinpath(*inside.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    made.commit_all("files merged")
    made.log({"kind": "merged", "subtask_id": "t1", "merge_commit": made.commit})


#: What the module commits for git alone, in its own folder and in one that holds nothing else.
FOR_GIT = {".gitignore": b".pio\n", "include/.gitkeep": b"", "src/.gitignore": b"*.o\n"}


def test_a_gitignore_and_a_gitkeep_are_left_out_of_the_build_and_the_record_says_so(
    made: Run, found: Found
) -> None:
    _merges(made, FOR_GIT)
    runner = StandIn()
    ((line),) = _build(made, found, runner).lines
    assert (line.change, line.reason) == ("built", None)
    assert line.left_out == tuple(sorted(FOR_GIT))
    assert runner.calls[0][1] == FILES
    told = _record(made)
    assert {one.file for one in told.sources} == set(FILES)
    assert {one.file: (one.size.value, one.sha256) for one in told.left_out} == {
        place: (len(data), record.sha256_of(data)) for place, data in FOR_GIT.items()
    }


def test_the_folder_a_gitkeep_holds_open_is_there_for_the_build(made: Run, found: Found) -> None:
    _merges(made, FOR_GIT)
    seen: list[bool] = []

    class Looks(StandIn):
        def __call__(
            self,
            argv: Sequence[str],
            work: Path,
            env: Mapping[str, str],
            timeout_s: float,
            roots: Sequence[str],
        ) -> tuple[int | None, str]:
            project = Path(argv[argv.index("-d") + 1])
            seen.append((project / "include").is_dir() and not any((project / "include").iterdir()))
            return super().__call__(argv, work, env, timeout_s, roots)

    _build(made, found, Looks())
    assert seen == [True]


def test_a_record_with_nothing_left_out_is_written_as_it_was_before_the_field(
    made: Run, found: Found
) -> None:
    _build(made, found, StandIn())
    data = (made.images / "firmware.image.json").read_bytes()
    assert b"left_out" not in data
    assert _record(made).left_out == ()
    assert record.render(record.parse(data)) == data


def test_a_record_with_nothing_left_out_tells_no_field_for_it_in_any_form() -> None:
    held = _record_of({"platformio.ini": b"[env:uno]\n"})
    for told in (held.model_dump(), json.loads(held.model_dump_json())):
        assert "left_out" not in told


@pytest.mark.parametrize("name", [".gitignore", "src/.gitkeep"])
def test_a_link_and_a_submodule_named_like_a_file_for_git_are_refused(
    made: Run, found: Found, name: str
) -> None:
    os.symlink("platformio.ini", made.module / name)
    linked = made.commit_all("a link merged")
    (made.module / name).unlink()
    place = f"{MODULE}/{name}"
    git(made.integration, "update-index", "--force-remove", place)
    git(made.integration, "update-index", "--add", "--cacheinfo", f"160000,{linked},{place}")
    git(made.integration, "commit", "-q", "-m", "a submodule merged")
    submodule = git(made.integration, "rev-parse", "HEAD")
    for commit in (linked, submodule):
        made.log({"kind": "merged", "subtask_id": "t1", "merge_commit": commit})
        runner = StandIn()
        ((line),) = _build(made, found, runner).lines
        assert (line.change, runner.calls) == ("not built", [])
        assert f"commits {name} as a link or a submodule" in (line.reason or "")


def test_a_left_out_file_counts_toward_the_limits(
    made: Run, found: Found, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = sum(len(data) for data in FILES.values())
    _merges(made, {".gitignore": b"#" * 100})
    monkeypatch.setattr(run, "MAX_MODULE_BYTES", size + 100)
    assert _build(made, found, StandIn()).lines[0].change == "built"
    monkeypatch.setattr(run, "MAX_MODULE_BYTES", size + 99)
    ((line),) = _build(made, found, StandIn()).lines
    assert line.change == "not built" and "in all" in (line.reason or "")
    # The bound on one file alone: the module as a whole is far below its own.
    most = max(len(data) for data in FILES.values())
    monkeypatch.setattr(run, "MAX_MODULE_BYTES", 100 * size)
    monkeypatch.setattr(run, "MAX_FILE_BYTES", most)
    _merges(made, {".gitignore": b"#" * most})
    assert _build(made, found, StandIn()).lines[0].change == "built again"
    _merges(made, {".gitignore": b"#" * (most + 1)})
    ((line),) = _build(made, found, StandIn()).lines
    assert line.change == "not built" and "bytes in a file" in (line.reason or "")


def test_a_left_out_file_that_lies_otherwise_in_the_merged_work_is_no_image(
    made: Run, found: Found
) -> None:
    _merges(made, FOR_GIT)
    (made.module / ".gitignore").write_bytes(b"other\n")
    ((line),) = _build(made, found, StandIn()).lines
    assert line.change == "not built"
    assert ".gitignore in the run's merged work is not the bytes" in (line.reason or "")


def test_a_module_of_nothing_but_files_for_git_holds_nothing_to_build(
    made: Run, found: Found
) -> None:
    for inside in FILES:
        (made.module / inside).unlink()
    _merges(made, FOR_GIT)
    runner = StandIn()
    ((line),) = _build(made, found, runner).lines
    assert (line.change, runner.calls) == ("not built", [])
    assert "holds no file of the module" in (line.reason or "")


@pytest.mark.parametrize(
    ("place", "data"),
    [
        ("platformio.ini", b"[platformio]\nextra_configs = .gitignore\n"),
        ("src/extra.h", b'#include "../.gitignore"\n'),
        ("tools/before.py", b'open(".gitignore")\n'),
        ("tools/list.txt", b".gitignore\n"),
        ("platformio.ini", b"[platformio]\nextra_configs = .GitIgnore\n"),
    ],
)
def test_a_left_out_file_the_build_s_own_files_name_is_no_image(
    made: Run, found: Found, place: str, data: bytes
) -> None:
    _merges(made, {**FOR_GIT, place: data})
    runner = StandIn()
    ((line),) = _build(made, found, runner).lines
    assert (line.change, runner.calls) == ("not built", [])
    assert f"{place} names .gitignore" in (line.reason or "")


@pytest.mark.parametrize("key", ["extra_configs", "EXTRA_CONFIGS"])
@pytest.mark.parametrize("place", ["more.conf", "notes.md"])
def test_a_configuration_of_any_name_that_names_a_left_out_file_is_no_image(
    made: Run, found: Found, place: str, key: str
) -> None:
    more = b"[platformio]\nextra_configs = .gitignore\n"
    _merges(made, {**FOR_GIT, place: more, "platformio.ini": f"[x]\n{key} = {place}\n".encode()})
    runner = StandIn()
    ((line),) = _build(made, found, runner).lines
    assert (line.change, runner.calls) == ("not built", [])
    assert f"{place} names .gitignore" in (line.reason or "")


@pytest.mark.parametrize(
    "pattern", [".git*", ".*", ".gitignor?", ".git[ik]*", "./.g*", "a.ini,src/.git*", ".GIT*"]
)
@pytest.mark.parametrize("place", ["platformio.ini", "more.conf"])
def test_a_pattern_in_a_configuration_that_takes_in_a_left_out_file_is_no_image(
    made: Run, found: Found, place: str, pattern: str
) -> None:
    held = {"platformio.ini": b"[platformio]\nextra_configs = more.conf\n"}
    _merges(made, {**FOR_GIT, **held, place: f"[platformio]\nextra_configs = {pattern}\n".encode()})
    runner = StandIn()
    ((line),) = _build(made, found, runner).lines
    assert (line.change, runner.calls) == ("not built", [])
    last = pattern.rpartition("/")[2].rpartition(",")[2]
    assert f"{place} holds the pattern {last}, which takes in .gitignore" in (line.reason or "")


def test_a_pattern_that_takes_in_no_left_out_file_stops_no_image(made: Run, found: Found) -> None:
    said = b"[platformio]\nextra_configs = *.conf\n[env:uno]\nbuild_src_filter = +<*> -<.git/>\n"
    code = {"src/a.h": b"/* .* and .git* are no pattern here */\n", "tool.py": b"R = '.*'\n"}
    _merges(made, {".gitignore": b"*.o\n", "platformio.ini": said + b"; .pio/* .gitk*\n", **code})
    assert _build(made, found, StandIn()).lines[0].change == "built"


def test_a_readme_may_name_a_left_out_file_and_so_may_a_source_name_one_that_is_not_there(
    made: Run, found: Found
) -> None:
    _merges(
        made,
        {"README.md": b"See .gitignore.\n", "src/a.h": b"// .gitkeep\n", ".gitignore": b".pio\n"},
    )
    assert _build(made, found, StandIn()).lines[0].change == "built"


@pytest.mark.parametrize(
    "left_out",
    [
        [],
        None,
        [{"file": "src/main.cpp"}],
        [{"file": ".gitattributes"}],
        [{"file": ".hidden/.gitignore"}],
        [{"file": "../.gitignore"}],
        [{"file": ".gitignore\n"}],
        [{"file": ".gitignore"}, {"file": ".gitignore"}],
        [{"file": "src/.gitkeep"}, {"file": ".gitignore"}],
    ],
)
def test_a_record_names_as_left_out_only_the_two_names_each_once_and_in_order(
    made: Run, found: Found, left_out: list[dict[str, Any]] | None
) -> None:
    _merges(made, FOR_GIT)
    _build(made, found, StandIn())
    told = json.loads((made.images / "firmware.image.json").read_bytes())
    entry = {"size": {"value": 1, "unit": "byte"}, "sha256": "0" * 64}
    told["left_out"] = None if left_out is None else [{**entry, **one} for one in left_out]
    with pytest.raises(record.ImageError, match="left"):
        record.parse(json.dumps(told).encode())


def test_the_command_says_which_files_were_left_out(
    made: Run, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(run, "default_runner", StandIn)
    assert main([str(made.run_dir)]) == run.EXIT_MADE
    assert "left out" not in capsys.readouterr().out
    _merges(made, FOR_GIT)
    assert main([str(made.run_dir)]) == run.EXIT_MADE
    said = capsys.readouterr().out
    assert "; left out of the build: .gitignore, include/.gitkeep, src/.gitignore" in said
    assert main([str(made.run_dir), "--json"]) == run.EXIT_MADE
    assert json.loads(capsys.readouterr().out)["modules"][0]["left_out"] == sorted(FOR_GIT)


def test_a_module_merged_again_is_built_from_the_later_commit(made: Run, found: Found) -> None:
    _build(made, found, StandIn())
    earlier = made.commit
    (made.module / "src" / "main.cpp").write_bytes(FILES["src/main.cpp"] + b"\n")
    later = made.commit_all("merged again")
    made.log({"kind": "merged", "subtask_id": "t1", "merge_commit": later})
    runner = StandIn({"balboa": (ELF + b"!", HEX)})
    outcome = _build(made, found, runner)
    assert [line.change for line in outcome.lines] == ["built again"]
    assert runner.calls[0][1]["src/main.cpp"] == FILES["src/main.cpp"] + b"\n"
    assert _record(made).commit == later != earlier


@pytest.mark.parametrize(
    ("runner", "words"),
    [
        (StandIn(code=1), "ended with an error"),
        (StandIn(code=None), "ran out of its"),
        (StandIn(leaves={}), "its build folder that is a link, no folder"),
        (StandIn(leaves={"balboa": (ELF, HEX), "stack": (ELF, HEX)}), "left 2 environments"),
        (StandIn(raises=ContainmentError("no wrapper")), "cannot be contained"),
    ],
)
def test_whatever_the_build_does_but_leave_one_image_is_no_image(
    made: Run, found: Found, runner: StandIn, words: str
) -> None:
    ((line),) = _build(made, found, runner).lines
    assert line.change == "not built"
    assert words in (line.reason or "")
    assert not (made.run_dir / "firmware" / "modules").exists()


def test_a_named_environment_is_asked_for_by_name(made: Run, found: Found) -> None:
    runner = StandIn()
    build_run(made.run_dir, made.run_dir / "firmware", found, "balboa", runner)
    assert runner.calls[0][0][-2:] == ["-e", "balboa"]


# -- the toolchain the run used ------------------------------------------------------------------


def test_a_compiler_that_answers_another_version_refuses_the_call(made: Run) -> None:
    tool_root(made.root, compiler="avr-gcc (GCC) 14.1.0")
    with pytest.raises(RunError, match="not the version line the run recorded"):
        toolchain(made.run_dir)


def test_another_platformio_refuses_the_call(made: Run) -> None:
    tool_root(made.root, platformio="6.1.18")
    with pytest.raises(RunError, match="not the version the run recorded"):
        toolchain(made.run_dir)


def test_a_root_that_moved_is_found_where_it_is_named_and_held_the_same(
    made: Run, tmp_path: Path
) -> None:
    moved = tmp_path / "moved-toolenv"
    shutil.move(made.root, moved)
    with pytest.raises(RunError):
        toolchain(made.run_dir)
    found = toolchain(made.run_dir, moved)
    assert found.roots == (os.path.realpath(moved),)
    assert str(found.pio).startswith(os.path.realpath(moved))
    assert found.identity.avr_gcc == "avr-gcc (GCC) 7.3.0"


def test_a_run_that_records_no_tool_environment_is_refused(made: Run) -> None:
    (made.run_dir / "run.json").write_text(json.dumps({"run_id": "run-1"}), encoding="utf-8")
    with pytest.raises(RunError, match="names no tool environment"):
        toolchain(made.run_dir)


def test_on_macos_the_build_reads_and_runs_only_the_system_places_it_needs(found: Found) -> None:
    assert build_roots(found, "linux") == list(found.roots)
    on_mac = build_roots(found, "darwin")
    assert on_mac[: len(found.roots)] == list(found.roots)
    assert set(on_mac[len(found.roots) :]) <= set(run.MACOS_BUILD_PLACES)
    assert run.MACOS_BUILD_PLACES == (
        "/private/etc/paths",
        "/bin",
        "/Library/Apple/usr/libexec/oah",
    )


# -- where it is written, and when ---------------------------------------------------------------


def test_nothing_is_built_while_a_command_drives_the_run(made: Run, found: Found) -> None:
    descriptor = os.open(made.run_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        runner = StandIn()
        with pytest.raises(RunError, match="driving this run"):
            _build(made, found, runner)
        assert runner.calls == []
    finally:
        os.close(descriptor)
    assert not (made.run_dir / "firmware").exists()


@pytest.mark.parametrize("inside", ["worktrees", "store", "firmware-other", "."])
def test_a_folder_inside_the_run_that_is_not_its_own_is_refused(
    made: Run, found: Found, inside: str
) -> None:
    with pytest.raises(RunError, match="inside the run's directory"):
        _build(made, found, StandIn(), made.run_dir / inside)


def test_another_folder_outside_the_run_is_written_into(
    made: Run, found: Found, tmp_path: Path
) -> None:
    out = tmp_path / "images"
    _build(made, found, StandIn(), out)
    assert (out / MODULE / "firmware.elf").read_bytes() == ELF
    assert not (made.run_dir / "firmware").exists()


def test_a_name_in_the_folder_that_is_a_link_is_not_replaced(
    made: Run, found: Found, tmp_path: Path
) -> None:
    made.images.mkdir(parents=True)
    away = tmp_path / "away.elf"
    away.write_bytes(b"not to be replaced")
    os.symlink(away, made.images / "firmware.elf")
    ((line),) = _build(made, found, StandIn()).lines
    assert line.change == "not built" and "link or no file" in (line.reason or "")
    assert away.read_bytes() == b"not to be replaced"


def test_the_command_refuses_in_words_and_exits_two(
    made: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(made.run_dir), "--env", "../x"]) == run.EXIT_REFUSED
    (made.run_dir / "run.json").unlink()
    assert main([str(made.run_dir)]) == run.EXIT_REFUSED
    said = capsys.readouterr().err.strip().splitlines()
    assert "--env" in json.loads(said[0])["error"]
    assert "record" in json.loads(said[1])["error"]


def test_the_command_and_the_screen_take_simulation_records_by_one_rule() -> None:
    """A part's result record or a file in a folder never stands as the simulation record."""
    named = json.dumps({"elf_sha256": ELF_SHA256}).encode()
    for name, taken in (
        ("avrsim_results.json", True),
        ("sim.json", True),
        ("bracket.result.json", False),
        (".credentials.json", False),
        ("results.jsonl", False),
        ("scenarios/nominal.json", False),
    ):
        assert record.simulation_candidate(name) is taken, name
        assert record.simulated_of({name: named}).elf_sha256 == (ELF_SHA256 if taken else None)
    # Two records that name different programs name none.
    other = json.dumps({"elf_sha256": "e" * 64}).encode()
    assert record.simulated_of({"a.json": named, "b.json": other}).elf_sha256 is None


# -- the macOS places are this command's alone -----------------------------------------------------


def _profiles(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Every Seatbelt profile the regeneration runner builds, by its arguments; nothing is run.

    The program's run stands in: a build leaves its ELF and HEX in PlatformIO's build folder,
    KiCad its one picture in the folder its arguments name.
    """
    built: list[dict[str, Any]] = []
    real = seatbelt_profile

    def capture(**kwargs: Any) -> str:  # noqa: ANN401 - the profile's arguments
        built.append(kwargs)
        return real(**kwargs)

    def ran(
        command: Sequence[str], work: Path, env: Mapping[str, str], timeout_s: float
    ) -> tuple[int | None, str]:
        if "PLATFORMIO_BUILD_DIR" in env:
            out = Path(env["PLATFORMIO_BUILD_DIR"]) / "balboa"
            out.mkdir(parents=True)
            (out / "firmware.elf").write_bytes(ELF)
            (out / "firmware.hex").write_bytes(HEX)
        else:
            out = Path(command[list(command).index("--output") + 1])
            out.mkdir(parents=True, exist_ok=True)
            (out / "wiring.svg").write_bytes(b"<svg/>")
        return 0, ""

    monkeypatch.setattr(regeneration, "seatbelt_profile", capture)
    monkeypatch.setattr(regeneration, "_run", ran)
    return built


def _darwin() -> regeneration.Runner:
    return regeneration.contained_runner(platform="darwin", withheld=tuple)


def test_only_the_firmware_build_is_given_the_macos_places(
    made: Run, found: Found, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The places go in by the command's own roots; the runner every other user shares adds none."""
    built = _profiles(monkeypatch)
    # The firmware build: its roots, then on macOS the places, read and run from.
    run.built(found, FILES, "firmware", None, _darwin())
    (firmware,) = built
    assert list(firmware["exec_roots"]) == build_roots(found)
    if sys.platform == "darwin":
        places = [p for p in run.MACOS_BUILD_PLACES if os.path.exists(p)]
        assert places and build_roots(found) == [*found.roots, *places]
    # A schematic's picture: KiCad's root alone, none of the places.
    kicad_root = tmp_path / "kicad-root"
    kicad_root.mkdir()
    picture = Kicad(kicad_root, kicad_root / "kicad-cli", SessionWiring(), "10.0.8")
    built.clear()
    exported(picture, b"(kicad_sch)", "wiring.kicad_sch", _darwin())
    (kicad,) = built
    assert list(kicad["exec_roots"]) == [str(kicad_root)]
    assert not set(kicad["read_roots"]) & set(run.MACOS_BUILD_PLACES)
    # The runner itself, as the change check runs a module's exports again: the roots it is given.
    built.clear()
    work = tmp_path / "work"
    work.mkdir()
    _darwin()(["/x/tool", "--output", str(work / "out")], work, {}, 1.0, ["/x"])
    (plain,) = built
    assert list(plain["exec_roots"]) == ["/x"]
    assert not set(plain["read_roots"]) & set(run.MACOS_BUILD_PLACES)


def test_no_other_module_names_the_macos_build_places() -> None:
    source = Path(run.__file__).resolve().parents[3]
    naming = sorted(
        str(path.relative_to(source))
        for path in source.rglob("*.py")
        if "libexec/oah" in path.read_text(encoding="utf-8")
        or "/private/etc/paths" in path.read_text(encoding="utf-8")
    )
    assert naming == ["physgate/build/firmware/run.py"]


# -- what the build left is read through no link ---------------------------------------------------


@dataclass
class Tampering(StandIn):
    """A build whose script leaves, after the image, something in place of what is read.

    ``how`` names what: the build folder, the call's temporary folder or the environment's
    folder as a link to a folder outside the call that holds an image; the ELF as a pipe; the
    ELF as a second name of a file outside the call.
    """

    how: str = "build"
    outside: Path = Path()

    def __call__(
        self,
        argv: Sequence[str],
        work: Path,
        env: Mapping[str, str],
        timeout_s: float,
        roots: Sequence[str],
    ) -> tuple[int | None, str]:
        """Build as the stand-in does, then put the link, the pipe or the second name."""
        said = super().__call__(argv, work, env, timeout_s, roots)
        build = Path(env["PLATFORMIO_BUILD_DIR"])
        planted = self.outside / "pio-build" / "balboa"
        planted.mkdir(parents=True, exist_ok=True)
        (planted / "firmware.elf").write_bytes(OUTSIDE)
        (planted / "firmware.hex").write_bytes(OUTSIDE)
        if self.how == "build":
            shutil.rmtree(build)
            build.symlink_to(self.outside / "pio-build", target_is_directory=True)
        elif self.how == "temp":
            temp = Path(env["TMPDIR"])
            temp.rename(work / "moved-temp")
            temp.symlink_to(self.outside, target_is_directory=True)
        elif self.how == "environment":
            shutil.rmtree(build / "balboa")
            (build / "balboa").symlink_to(planted, target_is_directory=True)
        elif self.how == "fifo":
            (build / "balboa" / "firmware.elf").unlink()
            os.mkfifo(build / "balboa" / "firmware.elf")
        elif self.how == "second name":
            (build / "balboa" / "firmware.elf").unlink()
            os.link(planted / "firmware.elf", build / "balboa" / "firmware.elf")
        return said


#: Bytes outside the call's folder, which no image may carry.
OUTSIDE = b"bytes of a file outside the build's own folder"


@pytest.mark.parametrize("how", ["build", "temp", "environment", "fifo", "second name"])
def test_a_link_a_pipe_or_a_second_name_the_build_leaves_is_never_read_as_the_image(
    made: Run, found: Found, tmp_path: Path, how: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    ((line),) = _build(made, found, Tampering(how=how, outside=outside)).lines
    assert line.change == "not built", line
    assert not (made.run_dir / "firmware" / "modules").exists()
    for path in made.run_dir.rglob("*"):
        if path.is_file() and not path.is_symlink():
            assert OUTSIDE not in path.read_bytes(), path


def test_nothing_is_built_where_the_filesystem_cannot_say_whether_the_run_is_driven(
    made: Run, found: Found, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "driven", lambda _: None)
    runner = StandIn()
    with pytest.raises(RunError, match="cannot say whether a command is driving"):
        _build(made, found, runner)
    assert runner.calls == []
    assert not (made.run_dir / "firmware").exists()


def test_a_path_the_run_recorded_is_found_beneath_its_root_once_made_plain(
    made: Run, found: Found
) -> None:
    recorded = found.environment
    root = recorded.roots[0]
    assert run._moved(f"{root}/venv/../venv/bin/python", recorded, found.roots) == Path(
        root, "venv", "bin", "python"
    )
    with pytest.raises(RunError):
        run._moved(f"{root}/../elsewhere/avr-gcc", recorded, found.roots)


def test_the_roles_are_the_registered_domain_roles_of_the_firmware_domain() -> None:
    assert {
        name for name, role in ROLES.items() if isinstance(role, Role) and role.domain == "firmware"
    } == record.FIRMWARE_ROLES


def test_the_command_imports_no_module_of_the_operator_ui() -> None:
    source = Path(run.__file__).read_text(encoding="utf-8")
    assert "physgate.ui" not in source
    assert "physgate.build.schematics" not in source


def test_a_later_firmware_subtask_s_merge_of_the_same_folder_is_the_commit_built(
    made: Run, found: Found
) -> None:
    (made.module / "src" / "main.cpp").write_bytes(FILES["src/main.cpp"] + b"// closing\n")
    later = made.commit_all("a closing subtask merged the same folder")
    made.log(
        {
            "kind": "subtask_planned",
            "subtask_id": "t4",
            "assigned_role": "firmware",
            "module_dir": MODULE,
        },
        {"kind": "merged", "subtask_id": "t4", "merge_commit": later},
    )
    assert [(one.module, one.commit) for one in run.firmware_modules(made.run_dir)] == [
        (MODULE, later)
    ]
    runner = StandIn()
    _build(made, found, runner)
    assert _record(made).commit == later
    assert runner.calls[0][1]["src/main.cpp"].endswith(b"// closing\n")


def test_the_one_rule_takes_a_folder_s_last_firmware_merge_and_nothing_else() -> None:
    a, b, c = "a" * 40, "b" * 40, "c" * 40
    lines = [
        ("subtask_planned", "f1", "firmware", "modules/fw", None),
        ("subtask_planned", "e1", "electrical", "modules/fw", None),
        ("subtask_planned", "f2", "firmware", "modules/fw", None),
        ("subtask_planned", "f3", "firmware", "../out", None),
        ("subtask_planned", "f1", "electrical", "modules/other", None),
        ("merged", "f2", None, None, a),
        ("merged", "f1", None, None, b),
        ("merged", "e1", None, None, c),
        ("merged", "f3", None, None, c),
        ("merged", "nobody", None, None, c),
    ]
    assert record.firmware_merges(lines) == {"modules/fw": b}
    assert record.firmware_merges(lines[:5]) == {}


# -- a record the screen would refuse is never written ---------------------------------------------


def _record_of(sources: Mapping[str, bytes]) -> record.ImageRecord:
    return record.record_of(
        module=MODULE,
        commit="a" * 40,
        environment="balboa",
        toolchain=record.Toolchain(
            pio="platformio 6.2.0", avr_gcc="avr-gcc (GCC) 7.3.0", platformio=()
        ),
        elf=ELF,
        hex_image=HEX,
        simulated=record.simulated_of({}),
        sources=sources,
    )


def _sources_rendering_to(size: int) -> dict[str, bytes]:
    """Files whose record renders to exactly ``size`` bytes: as many long names as it takes.

    Each name is plain and sorted by its index, so a letter added to the last name adds one byte
    to the record and moves nothing; the last name is made of segments a plain name may be.
    """
    segment = "s" * 127

    def padding(length: int) -> str:
        parts: list[str] = []
        while length > 0:
            take = min(127, length)
            if length - take == 1:
                take -= 1
            parts.append("t" * take)
            length -= take + (1 if length > take else 0)
        return "/".join(parts)

    def named(count: int, last: int) -> dict[str, bytes]:
        names = [f"f{i:04d}/{segment}/{segment}/{segment}" for i in range(count - 1)]
        names.append(f"f{count - 1:04d}/" + padding(last))
        return dict.fromkeys(names, b"x")

    def rendered(count: int, last: int) -> int:
        # As render writes it, without its bound: the size asked for may be past it.
        told = _record_of(named(count, last)).model_dump(mode="json", by_alias=True)
        return len((json.dumps(told, indent=1, sort_keys=True) + "\n").encode("utf-8"))

    one, two = rendered(2, 1), rendered(3, 1)
    count = 2 + (size - 600 - one) // (two - one)
    last = 1 + size - rendered(count, 1)
    assert 0 < last <= 900, last
    assert rendered(count, last) == size
    return named(count, last)


def test_render_writes_a_record_at_the_screen_s_bound_and_refuses_one_byte_more() -> None:
    most = record.MAX_RECORD_BYTES
    at = _record_of(_sources_rendering_to(most))
    data = record.render(at)
    assert len(data) == most
    assert record.parse(data) == at
    over = _record_of(_sources_rendering_to(most + 1))
    with pytest.raises(record.ImageError, match="screen reads at most"):
        record.render(over)


def test_the_largest_record_the_command_can_make_is_refused_not_written(
    made: Run, found: Found, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2048 files of long names render past the bound: the command says so and writes nothing."""
    long = {f"d{i:04d}/" + "/".join(["n" * 120] * 3): b"x" for i in range(record.MAX_SOURCES)}
    with pytest.raises(record.ImageError):
        record.render(_record_of(long))
    monkeypatch.setattr(record, "MAX_RECORD_BYTES", 400)
    ((line),) = _build(made, found, StandIn()).lines
    assert line.change == "not built"
    assert "screen reads at most 400" in (line.reason or "")
    assert not (made.run_dir / "firmware" / "modules").exists() or not any(
        (made.run_dir / "firmware").rglob("*.json")
    )
