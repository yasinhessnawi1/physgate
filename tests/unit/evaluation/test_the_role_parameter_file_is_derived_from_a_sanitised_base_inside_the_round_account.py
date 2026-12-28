"""R-ROLE-01's parameter file is derived from a committed, sanitised base by fixed rules alone.

The base holds named placeholders where the round account's paths and ids go; the script fills
each from a value given for it, refuses one left unfilled or a value nothing asks for, sets every
registered flag, keeps the control role alone, and reads the protected places, their digests, the
canaries and the run roots from the store. On the stand-in store the file it makes passes the
round driver's own refusals of a parameter file, where the base (four roles, nothing withheld)
does not; the file is written once, never inside the checkout, and only its digest is printed.

The committed base itself (``params_base.json``, beside the script) holds no path, home, address
or id, only placeholders and plain words; it marks exactly the fields the derivation changes; the
command reads no other base; and filled on the rig it makes a file the round's own check accepts.

The withheld and work roots hold what sessions and rounds wrote, session records among it, so a
file there may be larger than any task file: the two are digested as a tier is, to the same
digest wherever a tier's digest can be made, but with no size limit, and with the same refusals
of a link. A tier still refuses a file larger than any task file.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

ROUND_TESTS = Path(__file__).resolve().parent / "harness_round"
SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_01"
for _where in (ROUND_TESTS, SCRIPTS):
    if str(_where) not in sys.path:
        sys.path.insert(0, str(_where))

import derive_role_params as make_params  # noqa: E402
from round_rig import Rig, make_rig  # noqa: E402

from physgate.evaluation.harness_round import (  # noqa: E402
    RoundError,
    _require_params,
    version_tasks,
)
from physgate.evaluation.per_role.exceptions import PerRoleError  # noqa: E402
from physgate.evaluation.tiers.heldout import MAX_TIER_FILE_BYTES, tier_digest  # noqa: E402
from physgate.evaluation.tiers.store import role_root, withheld_root, work_root  # noqa: E402

#: The committed base, as the round account's terminal reads it.
COMMITTED = SCRIPTS / "params_base.json"
#: A string of the committed base other than a placeholder: an enum value or a model's name,
#: never a path, a home, an address or an id of anyone's.
PLAIN = re.compile(r"^[a-z0-9_][a-z0-9_.-]*$")


def _committed() -> dict[str, Any]:
    fields: dict[str, Any] = json.loads(COMMITTED.read_bytes())
    return fields


def _strings(value: Any) -> list[str]:  # noqa: ANN401 - any JSON value
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [*value, *(s for v in value.values() for s in _strings(v))]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _values(rig: Rig) -> dict[str, str]:
    """A value for every placeholder of the committed base, from the rig where it has one."""
    tools = rig.root / "toolenv"
    return {
        "ACCOUNT": json.loads(rig.params.read_bytes())["account"]["name"],
        "TOOL_ROOTS": str(tools),
        "TOOL_INTERPRETER": str(tools / "venv" / "bin" / "python"),
        "TOOL_AVR_GCC": str(tools / "bin" / "avr-gcc"),
    }


def base_marks() -> list[str]:
    marks: list[str] = _committed()[make_params.DERIVED]
    return marks


def _base(rig: Rig) -> dict[str, Any]:
    """The rig's parameters sanitised as the committed base is.

    A placeholder for the account, three roles pinned, and nothing of the store in it.
    """
    fields: dict[str, Any] = json.loads(rig.params.read_bytes())
    fields["account"] = {**fields["account"], "name": "<ACCOUNT>"}
    models = fields["models"]
    models["roles"] = {r: models["roles"]["control"] for r in ("control", "firmware", "mechanical")}
    models["reviewers"] = {**models["reviewers"], "firmware": "claude-sonnet-5"}
    for name in ("held_out", "held_out_sha256", "held_out_canaries", "withheld_whole"):
        fields[name] = []
    fields["reportable"] = False
    fields[make_params.DERIVED] = sorted(make_params.derived_fields(fields))
    return fields


def _check(rig: Rig, params: Path) -> None:
    found = version_tasks(rig.made.store, "control", rig.made.version)
    _require_params(rig.inputs(params=params), found.canaries)


def test_the_made_file_passes_the_round_s_refusals_where_the_base_does_not(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path / "rig")
    base = _base(rig)
    name = json.loads(rig.params.read_bytes())["account"]["name"]
    raw = tmp_path / "base.json"
    raw.write_text(json.dumps(base))
    with pytest.raises(RoundError):
        _check(rig, raw)
    made = make_params.make(base, {"ACCOUNT": name}, rig.made.store, rig.made.version)
    out = tmp_path / "params.json"
    out.write_bytes(make_params.canonical(made))
    _check(rig, out)
    assert made["models"]["roles"] == {"control": base["models"]["roles"]["control"]}
    assert set(made["models"]["reviewers"]) == {"control"}
    assert made["account"]["name"] == name
    for flag, value in make_params.TABLE.items():
        assert made[flag] == value


def test_a_placeholder_left_unfilled_or_a_value_nothing_asks_for_is_refused(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path / "rig")
    base = _base(rig)
    with pytest.raises(make_params.MakeError, match="without a value: ACCOUNT"):
        make_params.make(base, {}, rig.made.store, rig.made.version)
    with pytest.raises(make_params.MakeError, match="no placeholder asks for: STRAY"):
        make_params.make(base, {"ACCOUNT": "a", "STRAY": "b"}, rig.made.store, rig.made.version)


def test_a_base_with_no_control_model_is_refused() -> None:
    with pytest.raises(make_params.MakeError, match="control"):
        make_params.one_role({"roles": {"firmware": "m"}, "reviewers": {"firmware": "r"}})


def test_the_command_prints_the_digest_alone_writes_once_and_never_in_the_checkout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = make_rig(tmp_path / "rig")
    out = tmp_path / "made" / "params.json"
    out.parent.mkdir()
    argv = [
        *("--base", str(COMMITTED), "--store", str(rig.made.store)),
        *("--version", rig.made.version),
        *(f"--set={k}={v}" for k, v in _values(rig).items()),
    ]
    assert make_params.main([*argv, "--out", str(out)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert set(printed) == {"params_sha256"}
    assert make_params.main([*argv, "--out", str(out)]) == 1, "the file was made twice"
    capsys.readouterr()
    inside = Path(make_params.__file__).resolve().parent / "params.json"
    assert make_params.main([*argv, "--out", str(inside)]) == 1
    assert not inside.exists()


def test_a_place_in_the_checkout_is_known_without_asking_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Git answers nothing in a checkout another account owns, nor where it is not installed.
    for programs in (tmp_path / "none", tmp_path / "failing"):
        programs.mkdir()
    refuses = tmp_path / "failing" / "git"
    refuses.write_text("#!/bin/sh\nexit 128\n")
    refuses.chmod(0o755)
    top = Path(make_params.__file__).resolve().parents[3]
    linked = tmp_path / "linked"
    linked.symlink_to(top / "scripts")
    beside = top.with_name(top.name + "-made")
    for programs in (tmp_path / "failing", tmp_path / "none"):
        monkeypatch.setenv("PATH", str(programs))
        for inside in (top / "p.json", top / "scripts" / "new" / "p.json", linked / "p.json"):
            assert make_params._inside_this_checkout(inside), inside
        for outside in (tmp_path / "p.json", beside / "p.json", top.parent / "p.json"):
            assert not make_params._inside_this_checkout(outside), outside
    # Another spelling of the same folder, where the volume tells no letter case apart.
    shouted = top.with_name(top.name.upper())
    if shouted.exists():
        assert make_params._inside_this_checkout(shouted / "scripts" / "p.json")


def test_the_committed_base_holds_no_path_home_address_or_id_only_placeholders_and_words() -> None:
    base = _committed()
    for text in _strings(base):
        if make_params.PLACEHOLDER.fullmatch(text):
            continue
        assert PLAIN.fullmatch(text), f"the committed base holds {text!r}: not a plain word"
    raw = COMMITTED.read_text()
    for kind in ("/", "~", "@", "\\"):
        assert kind not in raw, f"the committed base holds {kind!r}"


def test_the_committed_base_marks_exactly_the_fields_the_derivation_changes() -> None:
    base = _committed()
    fields = {k: v for k, v in base.items() if k != make_params.DERIVED}
    assert sorted(base[make_params.DERIVED]) == sorted(make_params.derived_fields(fields))
    # Every flag of the table, the two model pins, the store's facts and every placeholder.
    assert set(make_params.TABLE) <= set(base[make_params.DERIVED])
    assert {"models.roles", "models.reviewers", "account"} <= set(base[make_params.DERIVED])


def test_the_committed_base_on_the_rig_makes_a_file_the_round_s_own_check_accepts(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path / "rig")
    with pytest.raises(RoundError):
        _check(rig, COMMITTED)
    values = _values(rig)
    made = make_params.make(_committed(), values, rig.made.store, rig.made.version)
    out = tmp_path / "params.json"
    out.write_bytes(make_params.canonical(made))
    _check(rig, out)
    assert make_params.DERIVED not in made
    assert not make_params.placeholders(made)
    assert made["account"] == values["ACCOUNT"]
    # The role sessions' Python is the tool environment's: role_python stays null, as run 16's.
    assert made["role_python"] is None
    assert "role_python" not in base_marks()
    assert made["tool_environment"]["roots"] == [values["TOOL_ROOTS"]]
    # Every field the base does not mark is the original's, byte for byte.
    base = _committed()
    touched = {path.split(".", 1)[0] for path in base[make_params.DERIVED]}
    kept = {name for name in base if name not in touched and name != make_params.DERIVED}
    assert kept, "the base keeps no field of the original"
    for name in kept:
        assert made[name] == base[name], name
    assert made["models"]["decomposition"] == base["models"]["decomposition"]


def test_a_base_whose_marks_differ_from_the_derivation_s_fields_is_refused(tmp_path: Path) -> None:
    rig = make_rig(tmp_path / "rig")
    base = _committed()
    base[make_params.DERIVED] = [x for x in base[make_params.DERIVED] if x != "network"]
    with pytest.raises(make_params.MakeError, match="marks"):
        make_params.make(base, _values(rig), rig.made.store, rig.made.version)
    del base[make_params.DERIVED]
    with pytest.raises(make_params.MakeError, match="marks"):
        make_params.make(base, _values(rig), rig.made.store, rig.made.version)


def test_the_command_refuses_a_base_that_is_not_the_committed_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = make_rig(tmp_path / "rig")
    other = tmp_path / "base.json"
    base = _committed()
    base["effort"] = "low"
    other.write_text(json.dumps(base))
    argv = [
        *("--store", str(rig.made.store), "--version", rig.made.version),
        *(f"--set={k}={v}" for k, v in _values(rig).items()),
    ]
    assert make_params.main([*argv, "--base", str(other), "--out", str(tmp_path / "p.json")]) == 1
    assert json.loads(capsys.readouterr().out)["refused_because"] == "params"
    assert make_params.main([*argv, "--out", str(tmp_path / "q.json")]) == 0
    assert set(json.loads(capsys.readouterr().out)) == {"params_sha256"}


def test_the_committed_base_is_held_to_the_digest_the_script_pins(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    assert hashlib.sha256(COMMITTED.read_bytes()).hexdigest() == make_params.BASE_SHA256
    rig = make_rig(tmp_path / "rig")
    argv = [
        *("--store", str(rig.made.store), "--version", rig.made.version),
        *(f"--set={k}={v}" for k, v in _values(rig).items()),
    ]
    monkeypatch.setattr(make_params, "BASE_SHA256", "0" * 64)
    assert make_params.main([*argv, "--out", str(tmp_path / "p.json")]) == 1
    assert json.loads(capsys.readouterr().out)["refused_because"] == "params"
    assert not (tmp_path / "p.json").exists()


def test_a_refusal_prints_fixed_words_never_a_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = make_rig(tmp_path / "rig")
    missing = tmp_path / "secret-place" / "base.json"
    argv = [
        *("--base", str(missing), "--store", str(rig.made.store)),
        *("--version", rig.made.version, "--out", str(tmp_path / "p.json")),
    ]
    assert make_params.main(argv) == 1
    printed = capsys.readouterr().out
    assert "secret-place" not in printed and str(tmp_path) not in printed
    assert json.loads(printed)["refused_because"] == "params"


def test_a_store_that_cannot_be_read_is_said_in_fixed_words(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = make_rig(tmp_path / "rig")

    def unreadable(_store: Path, _version: str) -> dict[str, Any]:
        raise RuntimeError(f"{tmp_path}/secret-place/held_out: not as expected")

    monkeypatch.setattr(make_params, "store_facts", unreadable)
    argv = [
        *("--store", str(rig.made.store), "--version", rig.made.version),
        *(f"--set={k}={v}" for k, v in _values(rig).items()),
        *("--out", str(tmp_path / "p.json")),
    ]
    assert make_params.main(argv) == 1
    printed = capsys.readouterr().out
    assert "secret-place" not in printed and json.loads(printed)["refused_because"] == "params"


def test_the_file_is_written_once_even_where_it_appears_after_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Made between the derivation's look and its write, the file is never written over, and the
    # refusal is said in fixed words.
    rig = make_rig(tmp_path / "rig")
    out = tmp_path / "made" / "params.json"
    out.parent.mkdir()
    real = make_params.make

    def make_then_appear(*args: Any, **kwargs: Any) -> dict[str, Any]:  # noqa: ANN401
        made: dict[str, Any] = real(*args, **kwargs)
        out.write_text("someone else's\n")
        return made

    monkeypatch.setattr(make_params, "make", make_then_appear)
    argv = [
        *("--store", str(rig.made.store), "--version", rig.made.version),
        *(f"--set={k}={v}" for k, v in _values(rig).items()),
        *("--out", str(out)),
    ]
    assert make_params.main(argv) == 1
    assert out.read_text() == "someone else's\n"
    printed = capsys.readouterr().out
    assert json.loads(printed)["refused_because"] == "params" and str(tmp_path) not in printed


def _argv(rig: Rig, out: Path) -> list[str]:
    return [
        *("--store", str(rig.made.store), "--version", rig.made.version),
        *(f"--set={k}={v}" for k, v in _values(rig).items()),
        *("--out", str(out)),
    ]


def test_a_place_that_is_no_tier_is_digested_as_a_tier_is_where_a_tier_s_digest_can_be_made(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path / "rig")
    store = rig.made.store
    nested = withheld_root(store, "control") / "author" / "a-session"
    nested.mkdir(parents=True)
    (nested / "record.jsonl").write_bytes(b"{}\n" * 10)
    (work_root(store, "control") / "note.txt").write_bytes(b"small\n")
    tiers = role_root(store, "control") / rig.made.version
    for place in (
        withheld_root(store, "control"),
        work_root(store, "control"),
        tiers / "validation",
        tiers / "held_out",
    ):
        assert make_params.place_digest(place) == tier_digest(place), place.name


def test_a_withheld_root_holding_a_file_larger_than_any_task_file_still_derives(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A real authoring round leaves session records of several MiB beneath the withheld root.
    rig = make_rig(tmp_path / "rig")
    store = rig.made.store
    big = withheld_root(store, "control") / "author" / "session.jsonl"
    big.parent.mkdir(parents=True)
    big.write_bytes(b"x" * (MAX_TIER_FILE_BYTES * 3 + 1))
    with pytest.raises(PerRoleError):
        tier_digest(withheld_root(store, "control"))
    out = tmp_path / "made" / "params.json"
    out.parent.mkdir()
    assert make_params.main(_argv(rig, out)) == 0
    assert set(json.loads(capsys.readouterr().out)) == {"params_sha256"}
    _check(rig, out)
    made = json.loads(out.read_bytes())
    tiers = role_root(store, "control") / rig.made.version
    assert made["held_out"] == [
        str(withheld_root(store, "control")),
        str(work_root(store, "control")),
        str(tiers / "validation"),
        str(tiers / "held_out"),
    ]
    assert made["held_out_sha256"] == [
        make_params.place_digest(withheld_root(store, "control")),
        make_params.place_digest(work_root(store, "control")),
        tier_digest(tiers / "validation"),
        tier_digest(tiers / "held_out"),
    ]


def test_a_tier_holding_a_file_larger_than_any_task_file_is_still_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = make_rig(tmp_path / "rig")
    tier = role_root(rig.made.store, "control") / rig.made.version / "held_out"
    (tier / "big.bin").write_bytes(b"x" * (MAX_TIER_FILE_BYTES + 1))
    out = tmp_path / "p.json"
    assert make_params.main(_argv(rig, out)) == 1
    printed = capsys.readouterr().out
    assert json.loads(printed)["refused_because"] == "params" and str(tmp_path) not in printed
    assert not out.exists()


def test_a_link_or_a_second_name_in_the_withheld_root_is_refused_in_fixed_words(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for kind in ("link", "second name"):
        rig = make_rig(tmp_path / kind / "rig")
        withheld = withheld_root(rig.made.store, "control")
        target = tmp_path / kind / "elsewhere.txt"
        target.write_text("outside\n")
        if kind == "link":
            (withheld / "planted").symlink_to(target)
        else:
            (withheld / "planted").hardlink_to(target)
        with pytest.raises(make_params.MakeError):
            make_params.place_digest(withheld)
        out = tmp_path / kind / "p.json"
        assert make_params.main(_argv(rig, out)) == 1
        printed = capsys.readouterr().out
        assert json.loads(printed)["refused_because"] == "params", kind
        assert str(tmp_path) not in printed and "planted" not in printed
        assert not out.exists()
