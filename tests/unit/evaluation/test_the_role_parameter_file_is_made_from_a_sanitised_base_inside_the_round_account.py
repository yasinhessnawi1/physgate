"""R-ROLE-01's parameter file is made from a committed, sanitised base by fixed rules alone.

The base holds named placeholders where the round account's paths and ids go; the script fills
each from a value given for it, refuses one left unfilled or a value nothing asks for, sets every
registered flag, keeps the control role alone, and reads the protected places, their digests, the
canaries and the run roots from the store. On the stand-in store the file it makes passes the
round driver's own refusals of a parameter file, where the base (four roles, nothing withheld)
does not; the file is written once, never inside the checkout, and only its digest is printed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROUND_TESTS = Path(__file__).resolve().parent / "harness_round"
SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_01"
for _where in (ROUND_TESTS, SCRIPTS):
    if str(_where) not in sys.path:
        sys.path.insert(0, str(_where))

import make_params  # noqa: E402
from round_rig import Rig, make_rig  # noqa: E402

from physgate.evaluation.harness_round import (  # noqa: E402
    RoundError,
    _require_params,
    version_tasks,
)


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
    base = tmp_path / "base.json"
    base.write_text(json.dumps(_base(rig)))
    name = json.loads(rig.params.read_bytes())["account"]["name"]
    out = tmp_path / "made" / "params.json"
    out.parent.mkdir()
    argv = [
        *("--base", str(base), "--store", str(rig.made.store)),
        *("--version", rig.made.version, "--set", f"ACCOUNT={name}"),
    ]
    assert make_params.main([*argv, "--out", str(out)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert set(printed) == {"params_sha256"}
    assert make_params.main([*argv, "--out", str(out)]) == 1, "the file was made twice"
    capsys.readouterr()
    inside = Path(make_params.__file__).resolve().parent / "params.json"
    assert make_params.main([*argv, "--out", str(inside)]) == 1
    assert not inside.exists()
