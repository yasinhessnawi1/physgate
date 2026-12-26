"""A sketch whose module directory is not plainly written is proposed, and only a run refuses it.

A run refuses a plan for how a module directory is written and asks for it once more, told the
rule. A set never asks again, and nothing before the answer says the rule, so refusing a sketch
for it would lose a paid call. The command therefore makes its calls without that one rule.
Every other rule of a plan is held as before, and a run's own call still refuses the directory.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from concepts_command_rig import run_command
from concepts_rig import BRIEF, FIRST, SECRET, config_of, interface, stand_in_binary, stream

from physgate.concepts.record import read_set
from physgate.orchestrator import decompose
from physgate.orchestrator.credentials import Credential

DIRECTORIES = ["modules/drive/", "modules//drive", "modules/./drive", "modules/.drive"]


def _in(module_dir: str) -> dict[str, Any]:
    """The rig's first plan with its first module in ``module_dir``."""
    plan = copy.deepcopy(FIRST)
    plan["modules"][0]["module_dir"] = module_dir
    return plan


@pytest.mark.parametrize("module_dir", DIRECTORIES)
def test_the_command_proposes_a_sketch_whose_directory_is_not_plainly_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    module_dir: str,
) -> None:
    ran = run_command(tmp_path, monkeypatch, capsys, stream(_in(module_dir)))
    (one,) = read_set(ran.folder).alternatives
    assert (one.status, one.failed) == ("proposed", None)
    assert len(ran.binary.spawns) == 1


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        pytest.param(_in("modules/../drive"), "outside the modules' space", id="outside"),
        pytest.param(_in("modules/.git"), "with a .git component", id="git's own"),
        pytest.param(_in("modules/fw/"), "overlap", id="another module's"),
        pytest.param(
            _in("modules/drive/")
            | {
                "interface_nodes": [
                    interface(f"iface.n{n}", "control")
                    for n in range(decompose.MAX_INTERFACE_NODES + 1)
                ]
            },
            "interface nodes; at most",
            id="too many interfaces",
        ),
    ],
)
def test_every_other_rule_still_fails_a_sketch_and_the_directory_s_form_is_not_named(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: dict[str, Any],
    said: str,
) -> None:
    ran = run_command(tmp_path, monkeypatch, capsys, stream(answer))
    (one,) = read_set(ran.folder).alternatives
    assert one.status == "failed" and one.failed is not None
    assert said in one.failed.detail
    assert "names joined by single slashes" not in one.failed.detail


@pytest.mark.parametrize("module_dir", DIRECTORIES)
def test_a_run_s_own_call_still_refuses_the_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, module_dir: str
) -> None:
    stand_in_binary(monkeypatch, stream(_in(module_dir)))
    outcome = decompose.call(
        BRIEF,
        config=config_of(),
        workdir=tmp_path / "call",
        base_url=None,
        credential=Credential(mode="api_key", secret=SECRET),
    )
    assert (outcome.cause, outcome.plan) == ("schema_refused", None)
    assert "names joined by single slashes" in outcome.detail
