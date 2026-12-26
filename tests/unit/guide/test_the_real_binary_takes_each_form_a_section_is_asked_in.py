"""Each schema the writer sends is one the pinned binary takes, and a refused one says so once."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import whole_run_rig as whole
from pydantic import BaseModel
from scripted_session import KEYWORDS, Say, keywords_of
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _good, _guide, _write

from physgate.build.guide.writer.record import read_cost
from physgate.build.guide.writer.references import References
from physgate.build.guide.writer.sections import About, Texts, schema_of
from physgate.build.guide.writer.steps import Assembly
from physgate.collaborator.call import MOST_SAID, own_error
from physgate.orchestrator.credentials import REDACTED_TEXT

FORMS = (References, Assembly, Texts, About)
UNKNOWN = (
    'Error: --json-schema is not a valid JSON Schema: strict mode: unknown keyword: "discriminator"'
)
DUMMY = "sk-ant-oat01-" + "dummy0dummy" * 4


@pytest.mark.parametrize("form", FORMS)
def test_a_schema_holds_only_words_that_json_schema_has(form: Any) -> None:  # noqa: ANN401
    assert keywords_of(json.loads(schema_of(form))) <= KEYWORDS


class _Named(BaseModel):
    discriminator: str


def test_a_field_may_be_called_what_no_keyword_may() -> None:
    schema = json.loads(schema_of(_Named))
    assert list(schema["properties"]) == ["discriminator"]
    assert schema["required"] == ["discriminator"]


def test_which_form_it_is_stays_told_without_the_keyword() -> None:
    raw = References.model_json_schema()
    assert "discriminator" in keywords_of(raw)
    # Which of the forms it is stays told by the constant in each.
    schema = json.loads(schema_of(References))
    kinds = {
        one["properties"]["kind"]["const"]
        for one in schema["$defs"].values()
        if "const" in one.get("properties", {}).get("kind", {})
    }
    assert {"rows", "assembly"} <= kinds or len(kinds) >= 2


BINARY = os.environ.get("PHYSGATE_CLAUDE_BIN", "")


@pytest.mark.skipif(not BINARY, reason="PHYSGATE_CLAUDE_BIN names no pinned binary")
@pytest.mark.parametrize("form", [*FORMS, None])
def test_the_real_binary_takes_the_schema_and_only_then_misses_its_login(
    form: Any,  # noqa: ANN401
    tmp_path: Path,
) -> None:
    """With an empty home and no token it can ask nobody, so no call is made."""
    for name in ("home", "config", "cwd"):
        (tmp_path / name).mkdir()
    schema = (
        json.dumps({"oneOf": [{"type": "object"}], "discriminator": {"propertyName": "kind"}})
        if form is None
        else schema_of(form)
    )
    ended = subprocess.run(
        [BINARY, "-p", "--output-format", "stream-json", "--verbose", "--json-schema", schema,
         "--tools", ""],
        input="Say nothing.", text=True, capture_output=True, timeout=120, check=False,
        cwd=tmp_path / "cwd",
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path / "home"),
             "CLAUDE_CONFIG_DIR": str(tmp_path / "config"),
             "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"},
    )  # fmt: skip
    if form is None:
        assert "unknown keyword" in ended.stderr
        assert not ended.stdout
    else:
        assert "json-schema" not in ended.stderr.lower(), ended.stderr[:500]
        assert "Not logged in" in ended.stdout


# -- what is kept of a call that never began -----------------------------------------------------


def test_the_program_s_own_line_is_kept_short_and_without_a_token() -> None:
    assert own_error("", DUMMY) is None
    assert own_error(f"a note\n  {UNKNOWN}\n    at x\n", DUMMY) == UNKNOWN
    # The last line where none begins with "Error".
    assert own_error("one\ntwo\n", DUMMY) == "two"
    other = "sk-ant-api03-another"
    said = own_error(f"Error: token {DUMMY} or {other} or Bearer abc.def-ghi", DUMMY) or ""
    assert said == f"Error: token {REDACTED_TEXT} or {REDACTED_TEXT} or {REDACTED_TEXT}"
    # The call's own token is hidden whatever it looks like.
    assert (
        own_error("Error: not taken: dummy.odd", "dummy.odd")
        == f"Error: not taken: {REDACTED_TEXT}"
    )
    long = own_error("Error: " + "word " * 200, DUMMY) or ""
    assert len(long) == MOST_SAID
    assert "\x1b" not in (own_error("Error: \x1b[31mred", DUMMY) or "")


def test_a_call_that_never_began_is_made_once_and_blames_no_design(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    code, session = _write(tmp_path, run_dir, Say(said=UNKNOWN))
    said = capsys.readouterr()
    assert code == 2
    assert len(session.prompts) == 1
    assert UNKNOWN in json.loads(said.err.strip().splitlines()[-1])["the program said"]
    cost = read_cost(tmp_path / "guide-work" / "lamp")
    assert cost.stopped_on == "call_refused"
    assert [(one.state, one.cause, one.said) for one in cost.calls] == [
        ("no_answer", "no_result", UNKNOWN)
    ]
    missing = {one.section: " ".join(one.why) for one in _guide(run_dir).missing}
    assert set(missing) == {"assembly", "texts"}
    for why in missing.values():
        assert "design" not in why
        assert "discriminator" not in why
    assert "ended with an error before it asked anything" in missing["assembly"]


def test_a_call_that_was_cut_off_without_a_word_is_made_again(tmp_path: Path) -> None:
    run_dir = whole.plant(tmp_path)
    code, session = _write(tmp_path, run_dir, Say(cut_off=True), *_good().values())
    assert code == 0
    assert len(session.prompts) == 4


FAKE = """#!{python}
import json, sys
if "--version" in sys.argv:
    print("2.1.322 (Claude Code)")
    sys.exit()
open({log!r}, "a").write("asked\\n")
sys.stderr.write({error!r} + "\\n")
sys.exit(1)
"""


def test_the_command_hears_what_the_program_says_on_its_way_out(tmp_path: Path) -> None:
    """The whole way: the command, its call, and a program that refuses to begin."""
    run_dir, log = whole.plant(tmp_path), tmp_path / "asked.txt"
    binary = tmp_path / "binary"
    binary.write_text(FAKE.format(python=sys.executable, log=str(log), error=f"{UNKNOWN} {DUMMY}"))
    binary.chmod(0o755)
    (tmp_path / "guide-work").mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "CLAUDE"))}
    env |= {"PHYSGATE_CLAUDE_BIN": str(binary), "CLAUDE_CODE_OAUTH_TOKEN": DUMMY}
    ended = subprocess.run(
        [sys.executable, "-c",
         "import sys; from physgate.cli import main; sys.exit(main(sys.argv[1:]))",
         "build-guide", "write", "--auth", "subscription", "--run-dir", str(run_dir),
         "--work-dir", str(tmp_path / "guide-work" / "one"), "--tokens", "100000", "--seed", "7"],
        env=env, text=True, capture_output=True, timeout=300, check=False,
    )  # fmt: skip
    assert ended.returncode == 2, ended.stderr
    assert log.read_text().count("asked") == 1
    assert "unknown keyword" in ended.stderr
    assert DUMMY not in ended.stderr + ended.stdout
    held = (tmp_path / "guide-work" / "one" / "guide_cost.json").read_text()
    assert "unknown keyword" in held
    assert DUMMY not in held
