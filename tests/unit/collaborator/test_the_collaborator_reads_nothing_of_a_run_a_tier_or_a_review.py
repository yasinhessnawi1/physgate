"""The collaborator reads nothing of a run, a tier store, a held-out set or a review.

The first slice of the collaborator has no reason to open a run's records, and must never open
the tiers' or a reviewer's material. That is held where it can be held without running anything:
by what its modules import, and by what a prompt is made of.

What these rows cannot see: a file opened by a path built at run time through the standard
library alone. The package's own file reads are few and named (the record, a proposal, the
frozen brief, a call's stream, the parameters file the person names), and its tests show them.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from collaborator_rig import TYPED, answers, hold

import physgate
from physgate.collaborator import call
from physgate.collaborator.record import RECORD_NAME, read_record

PACKAGE = Path(physgate.__file__).resolve().parent
OWN = sorted([*(PACKAGE / "collaborator").glob("*.py"), *(PACKAGE / "briefs").glob("*.py")])

#: Every module of the harness the collaborator and the brief check import, and why each is no
#: reader of a run, a tier or a review.
ALLOWED = {
    "physgate.briefs.check": "the brief's form",
    "physgate.briefs.wording": "how a figure is written: text in, text out",
    "physgate.collaborator": "itself",
    "physgate.collaborator.actions": "itself",
    "physgate.collaborator.call": "itself",
    "physgate.collaborator.record": "itself",
    "physgate.collaborator.schema": "itself",
    "physgate.collaborator.start": "itself",
    "physgate.concepts.brief": "where a brief may lie: judged by its path, nothing read",
    "physgate.concepts.settings": (
        "the run's parameters file built into its configuration as a set's is, read for its "
        "held-out canaries and roots and never recorded"
    ),
    "physgate.gate.units": "the unit registry",
    "physgate.hooks.settings": "the web tools' names, denied in a call's settings",
    "physgate.knowledge.promote": "the canaries the rubric promotions recorded",
    "physgate.orchestrator": "the package the decomposition call is in",
    "physgate.orchestrator.canaries": "the canary check",
    "physgate.orchestrator.common": "time stamps and the auth modes' names",
    "physgate.orchestrator.credentials": "the credential's files",
    "physgate.orchestrator.decompose": "the binary's version and the stream's reader",
    "physgate.orchestrator.default_ignorable": "the code points that show nothing",
    "physgate.orchestrator.exceptions": "errors",
    "physgate.orchestrator.held_call": "the one-turn call's process, which ends with this one",
    "physgate.orchestrator.invocation": "the one-turn call's arguments and environment",
    "physgate.orchestrator.managed": "which model answered",
    "physgate.orchestrator.processes": "a killed call's process, by its settings file",
    "physgate.orchestrator.run_config": "the endpoint's name and the checkout's root",
    "physgate.orchestrator.stop_signals": "the folder's lock and the stop signals",
    "physgate.orchestrator.trajectory": "a stream's seal",
    "physgate.orchestrator.usage_limit": "the account's limit, read from a stream",
    "physgate.orchestrator.waiting": "the waiting exit status",
    "physgate.reviewers.contract": "how a brief's criteria are numbered: text in, text out",
    "physgate.roles": "the register of roles a run's parameters may name",
    "physgate.unit_spelling": "the unit spelling guard",
}
#: What no module of the collaborator may import, whatever else changes.
NEVER = (
    "physgate.evaluation",
    "physgate.state",
    "physgate.ui",
    "physgate.reviewers.packet",
    "physgate.reviewers.rubric",
    "physgate.reviewers.places",
    "physgate.orchestrator.queue",
    "physgate.orchestrator.loop",
    "physgate.orchestrator.dispatch",
    "physgate.orchestrator.record",
    "physgate.orchestrator.events",
)


def _imported(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.level == 0, f"{path.name} imports relatively"
            found.add(node.module)
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
    return {name for name in found if name == "physgate" or name.startswith("physgate.")}


def _imports(path: Path) -> set[str]:
    """The top names of everything ``path`` imports."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name.partition(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.partition(".")[0])
    return found


def _modules(names: set[str]) -> set[str]:
    """The names that are modules of the package: a name imported from a module is not one."""
    found = set()
    for name in names:
        where = PACKAGE.joinpath(*name.split(".")[1:])
        if where.with_suffix(".py").exists() or (where / "__init__.py").exists():
            found.add(name)
    return found


def test_the_collaborator_imports_only_the_modules_listed_here() -> None:
    assert len(OWN) >= 9, "the collaborator's modules were found"
    imported = set().union(*(_modules(_imported(path)) for path in OWN))

    assert imported <= set(ALLOWED), sorted(imported - set(ALLOWED))
    assert set(ALLOWED) <= imported, "a listed module is no longer imported: take it off the list"


@pytest.mark.parametrize("never", NEVER)
def test_no_module_of_the_collaborator_imports_a_reader_of_runs_tiers_or_reviews(
    never: str,
) -> None:
    for path in OWN:
        reached = [
            name for name in _imported(path) if name == never or name.startswith(never + ".")
        ]
        assert reached == [], f"{path.name} imports {reached}"


def test_no_module_of_the_collaborator_imports_by_a_name_it_computes_or_runs_a_program() -> None:
    for path in OWN:
        tree = ast.parse(path.read_text())
        called = {
            (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else getattr(node.func, "id", "")
            )
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
        }
        assert not called & {"import_module", "__import__", "eval", "exec", "system", "Popen"}
        # The one program a module starts is the pinned binary, in the call, and not by itself.
        assert ("run_to_end" in called) == (path.name == "call.py")
        assert "subprocess" not in _imports(path)


def test_a_prompt_is_the_instructions_and_the_interview_s_own_record_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers())
    lines = read_record(held.folder / RECORD_NAME)

    # Made again from the record alone, each prompt is byte for byte what was sent: nothing the
    # record does not hold went into one.
    sent = iter(held.binary.prompts)
    for at, line in enumerate(lines):
        if line.actor != "collaborator":
            continue
        proposals = {
            str(one.arguments["brief_sha256"]): (
                held.folder / str(one.arguments["path"])
            ).read_text()
            for one in lines[:at]
            if one.action == "write_proposal"
        }
        assert call.prompt_for(lines[:at], proposals) == next(sent)
