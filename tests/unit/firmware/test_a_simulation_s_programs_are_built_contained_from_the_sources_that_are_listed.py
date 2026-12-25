"""The programs of a robot simulation's case: what a build is given, and what refuses one.

The tool environment and the build are stand-ins, so no row needs the toolchain or runs code of
a project; what the containment does to such code is asked of a real build in the integration
tests.
"""

from __future__ import annotations

import configparser
import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from firmware_helpers import ELF, StandIn, tool_environment, tool_root

from physgate.build.firmware import programs
from physgate.build.firmware.record import Toolchain
from physgate.build.firmware.run import BuildError, Found
from physgate.oslayer import regeneration
from physgate.toolenv.record import ToolEnvironment

INI = """[platformio]
default_envs = balboa ; the board
[env:balboa]
platform = platformio/atmelavr@5.3.0
board = micro
framework = arduino
build_src_flags = -Wall -Wextra -Wconversion -DFW_IMU=2
[env:stack]
extends = env:balboa
build_unflags = -flto
build_flags = -fstack-usage -save-temps=obj ${env:balboa.build_src_flags}
"""


@pytest.fixture
def found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Found:
    root = tool_root(tmp_path / "toolenv")
    environment = ToolEnvironment.model_validate_json(json.dumps(tool_environment(root)))
    identity = Toolchain(pio="platformio 6.2.0", avr_gcc="avr-gcc (GCC) 7.3.0", platformio=())
    made = Found(environment, (str(root),), root / "venv" / "bin" / "pio", identity)
    monkeypatch.setattr(programs, "toolchain", lambda _: made)
    return made


def _case(where: Path, ini: str = INI, **files: str) -> Path:
    project = where / "program" / "modules" / "firmware"
    for name, text in {"platformio.ini": ini, "src/main.cpp": "int a;", **files}.items():
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(text, encoding="utf-8")
    how = {"project": "modules/firmware", "environment": "balboa"}
    told = {"own": {"is": "a", "sources": "program", "build": how}, "old": {"is": "b"}}
    (where / "case.json").write_text(json.dumps({"firmwares": told}), encoding="utf-8")
    return where / "case.json"


def _main(case: Path, runner: Any) -> int:  # noqa: ANN401 - a stand-in
    out = case.parent / "out"
    return programs.main(
        ["--case", str(case), "--toolenv-root", "unused", "--out", str(out)], runner
    )


def test_the_record_binds_the_image_to_every_source_it_was_built_from(
    found: Found, tmp_path: Path
) -> None:
    case, runner = _case(tmp_path), StandIn()
    assert _main(case, runner) == 0
    ((argv, given, _),) = runner.calls
    assert argv[-2:] == ["-e", "balboa"] and set(given) == {"platformio.ini", "src/main.cpp"}
    told = json.loads((tmp_path / "out" / "programs.json").read_text(encoding="utf-8"))
    entry = told["programs"].pop("own")
    assert (told["kind"], told["programs"]) == ("robot_programs", {})
    # It claims no more than it shows: a source may take in what the record does not list.
    assert "can name a file of the machine" in told["not_shown"]
    assert (tmp_path / "out" / entry["elf"]).read_bytes() == ELF
    assert entry["elf_sha256"] == hashlib.sha256(ELF).hexdigest()
    assert (entry["project"], entry["environment"]) == ("modules/firmware", "balboa")
    assert entry["sources"] == {
        f"modules/firmware/{name}": hashlib.sha256(text.encode()).hexdigest()
        for name, text in (("platformio.ini", INI), ("src/main.cpp", "int a;"))
    }


@pytest.mark.parametrize(
    "line",
    [
        "extra_scripts = pre:plant.py",
        "EXTRA_SCRIPTS = post:src/plant.py",
        "platform_packages = toolchain-atmelavr@file:///somewhere",
        "platform = file:///somewhere",
        "platform = https://example.invalid/atmelavr.git",
        "board_build.f_cpu = 8000000L",
        "lib_deps = https://example.invalid/a.zip",
        "lib_extra_dirs = ../../elsewhere",
        "build_src_filter = +<../../elsewhere/>",
        "build_flags = !echo -DA",
        "build_flags =\n  -Wall\n  !python plant.py",
        "build_flags = -I../../elsewhere",
        "build_flags = -include /etc/hosts",
        "build_flags = @/etc/hosts",
        "build_flags = -fplugin=evil.so",
        "build_flags = -fplugin",
        "build_flags = -Wl,-T,/etc/hosts",
        "build_flags = -DA=`id`",
        "build_flags = -DA=$(id)",
        "build_flags = ${sysenv.HOME}",
        "build_unflags = !id",
        "extends = other",
        "[platformio]\nextra_configs = more.ini",
        "[platformio]\nsrc_dir = ../../elsewhere",
        "[platformio]\nboards_dir = src",
        "[other]\nbuild_flags = -Wall",
        "[DEFAULT]\nextra_scripts = pre:plant.py",
        # Even an allowed option: PlatformIO knows no section that sets it for all.
        "[DEFAULT]\nboard = micro",
        "no configuration",
    ],
)
def test_a_configuration_that_asks_for_more_than_compiling_is_refused_before_any_build(
    found: Found, tmp_path: Path, line: str, capsys: pytest.CaptureFixture[str]
) -> None:
    ini = f"[env:balboa]\nboard = micro\n{line}\n"
    runner = StandIn()
    assert _main(_case(tmp_path, ini), runner) == 2
    assert runner.calls == [] and not (tmp_path / "out").exists()
    assert "platformio.ini" in capsys.readouterr().err


def _hidden(line: str, by: str) -> bytes:
    """A configuration that holds ``line`` behind a comment, a character ``by`` between them."""
    return f"{INI}[env:balboa2]\n# note{by}{line}\nboard = micro\n".encode()


@pytest.mark.parametrize(
    ("section", "option", "ini"),
    [
        ("env:a", "extra_scripts", "[env:a]\nboard = micro\n# note\rextra_scripts = pre:src/s.py"),
        ("platformio", "src_dir", "[platformio]\n; note\rsrc_dir = ../../elsewhere\n[env:a]"),
        ("platformio", "extra_configs", "[env:a]\n# a\r[platformio]\rextra_configs = src/a"),
    ],
)
def test_an_option_behind_a_lone_carriage_return_is_one_to_platformio_and_is_refused(
    found: Found, tmp_path: Path, section: str, option: str, ini: str
) -> None:
    case, runner = _case(tmp_path), StandIn()
    file = tmp_path / "program" / "modules" / "firmware" / "platformio.ini"
    file.write_bytes(ini.encode())
    # As PlatformIO opens it: its own reader sees the option.
    parser = configparser.ConfigParser(inline_comment_prefixes=("#", ";"))
    parser.read(file, "utf-8")
    assert parser.has_option(section, option)
    assert _main(case, runner) == 2 and runner.calls == []


@pytest.mark.parametrize(
    "by",
    ["\r", "\n\r", "\r\r\n", "\v", "\f", "\0", "\x1a", "\x1c", "\x1d", "\x1e", "\x1f", "\x85",
     "\xa0", "\u2028", "\u2029", "\u200b", "\u202e", "\ufeff"],
)  # fmt: skip
def test_a_character_that_one_reader_may_take_for_the_end_of_a_line_is_refused(by: str) -> None:
    with pytest.raises(BuildError, match="is not allowed here"):
        programs.refuse_code(_hidden("board_x = 1", by))


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "utf-16-le", "utf-32", "latin-1"])
def test_a_configuration_in_another_encoding_is_refused(encoding: str) -> None:
    with pytest.raises(BuildError):
        programs.refuse_code(("# bl\u00e5\n" + INI).encode(encoding))


def test_a_configuration_with_windows_line_ends_tabs_and_letters_is_read_as_platformio_does(
    tmp_path: Path,
) -> None:
    ini = tmp_path / "platformio.ini"
    ini.write_bytes(
        ("; hjul p\u00e5 90\u00b0\n" + INI).replace(" ;", "\t;").replace("\n", "\r\n").encode()
    )
    programs.refuse_code(ini.read_bytes())
    theirs, ours = (
        configparser.ConfigParser(inline_comment_prefixes=("#", ";"), interpolation=None)
        for _ in range(2)
    )
    theirs.read(ini, "utf-8")
    ours.read_string(programs.plain_text(ini.read_bytes()))
    assert {k: dict(v) for k, v in theirs.items()} == {k: dict(v) for k, v in ours.items()}


@pytest.mark.parametrize(
    "name", ["boards/micro.json", "lib/a/library.json", "plant.py", "more.ini", ".hidden"]
)
def test_a_file_where_platformio_looks_for_more_is_refused(
    found: Found, tmp_path: Path, name: str
) -> None:
    runner = StandIn()
    assert _main(_case(tmp_path, **{name: "{}"}), runner) == 2
    assert runner.calls == []


@pytest.mark.parametrize("how", ["outside", "link", "linked folder", "linked top", "two names"])
def test_a_source_that_is_not_plainly_the_project_s_is_refused(
    found: Found, tmp_path: Path, how: str
) -> None:
    case, runner = _case(tmp_path), StandIn()
    project = tmp_path / "program" / "modules" / "firmware"
    other = tmp_path / "other"
    other.mkdir()
    (other / "a.h").write_text("int b;", encoding="utf-8")
    if how == "outside":
        (tmp_path / "program" / "a.h").write_text("int b;", encoding="utf-8")
    elif how == "link":
        (project / "src" / "a.h").symlink_to(other / "a.h")
    elif how == "linked folder":
        (project / "src" / "more").symlink_to(other)
    elif how == "linked top":
        (tmp_path / "program").rename(other / "program")
        (tmp_path / "program").symlink_to(other / "program")
    else:
        os.link(other / "a.h", project / "src" / "a.h")
    assert _main(case, runner) == 2
    assert runner.calls == []


@pytest.mark.parametrize("project", ["../other", "/tmp", "modules/../../other", ""])
def test_a_project_out_of_the_sources_is_refused(
    found: Found, tmp_path: Path, project: str
) -> None:
    case, runner = _case(tmp_path), StandIn()
    told = json.loads(case.read_text(encoding="utf-8"))
    told["firmwares"]["own"]["build"]["project"] = project
    case.write_text(json.dumps(told), encoding="utf-8")
    assert _main(case, runner) == 2 and runner.calls == []


class Meddling(StandIn):
    """A build that leaves its project otherwise than it was given it."""

    meddles: str = ""

    def __call__(
        self,
        argv: Sequence[str],
        work: Path,
        env: Mapping[str, str],
        timeout_s: float,
        roots: Sequence[str],
    ) -> tuple[int | None, str]:
        ended = super().__call__(argv, work, env, timeout_s, roots)
        main = Path(argv[argv.index("-d") + 1]) / "src" / "main.cpp"
        if self.meddles == "changed":
            main.write_text("int b;", encoding="utf-8")
        elif self.meddles == "added":
            main.with_name("more.cpp").write_text("", encoding="utf-8")
        elif self.meddles == "removed":
            main.unlink()
        elif self.meddles == "linked":
            (main.parent / "more").symlink_to("/")
        return ended


@pytest.mark.parametrize("how", ["changed", "added", "removed", "linked"])
def test_a_build_that_changed_its_sources_gives_no_program(
    found: Found, tmp_path: Path, how: str, capsys: pytest.CaptureFixture[str]
) -> None:
    runner = Meddling()
    runner.meddles = how
    assert _main(_case(tmp_path), runner) == 2
    assert "changed the project it was given" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_nothing_is_built_where_nothing_contains_the_build(
    found: Found, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    uncontained = regeneration.contained_runner(platform="plan9", withheld=tuple)
    assert _main(_case(tmp_path), uncontained) == 2
    assert "cannot be contained on this machine" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_the_configuration_of_the_design_is_read_as_plain() -> None:
    programs.refuse_code(INI.encode())
    with pytest.raises(BuildError):
        programs.refuse_code(b"\xff\xfe")
