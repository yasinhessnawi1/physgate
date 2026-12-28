"""The ``physgate`` command: hooks, orchestrator, observability, instruments, tiers, gaps, UI."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from physgate.build.bom import cli as bom_cli
from physgate.build.drawings import cli as drawing_cli
from physgate.build.guide.writer import after_run
from physgate.build.guide.writer import cli as guide_cli
from physgate.collaborator import cli as collaborator_cli
from physgate.evaluation import evidence, gaps_cli, harness_round_cli, tierset_cli
from physgate.evaluation import requirements as evaluation_requirements
from physgate.evaluation.baseline import cli as baseline_cli
from physgate.evaluation.gap_trend_census import TREND
from physgate.evaluation.inject import cli as inject_cli
from physgate.evaluation.observe import cli as observe_cli
from physgate.evaluation.observe import compare
from physgate.evaluation.per_role import cli as per_role_cli
from physgate.evaluation.tier_status_census import TIERS
from physgate.gate.catalogue import catalogue_digest
from physgate.gate.laws import load_laws
from physgate.hooks import cli as hooks_cli
from physgate.knowledge import cli as knowledge_cli
from physgate.orchestrator import catches, requirements
from physgate.orchestrator import cli as orchestrator_cli
from physgate.ui import cli as ui_cli
from physgate.ui import library, table

#: What the comparison classes and how it compares, the gate's catch count, and the published
#: gap trend's and tier status's names and parsers, handed to the Evidence screen's routes.
CENSUS = evidence.Census(
    drift=compare.DRIFT,
    reported=compare.REPORTED,
    compare=compare.compare,
    catches=catches.catches,
    trend=TREND,
    tiers=TIERS,
)


def gate_digest(table: Path, promotions: Path) -> library.GateDigest:
    """The digest a gate built from the law table at ``table`` stamps on every result.

    The gate's own two steps, the ones it takes when it is built: the table loaded and held to
    its promotion record, then the catalogue's digest with its laws. Handed to the Library
    screen, whose package may not import the law module.

    Raises:
        LawTableError: the table does not load.
    """
    laws = load_laws(table, promotions)
    return library.GateDigest(
        sha256=catalogue_digest(laws), table_sha256=laws.sha256, laws=len(laws.laws)
    )


def compose() -> None:
    """Wire the evaluation into the core, here and nowhere else.

    The evaluation's conditions on a run, and what it tells the person who starts one: the core
    states none of its own, and runs without them where there is no evaluation. And the Evidence
    screen's reads over the evaluation's records, served beside the UI's own routes: no module of
    the UI imports the evaluation, and the routes are handed the comparison's own census and
    function here, since the server's import fence does not admit the comparison's module. The
    Library screen is handed the gate's digest of a law table the same way, since the fence does
    not admit the law module either.
    """
    requirements.register(evaluation_requirements.REQUIREMENTS)
    requirements.register_warnings(evaluation_requirements.WARNINGS)
    table.register(evidence.routes(CENSUS))
    library.register_digester(gate_digest)


def main(
    argv: Sequence[str] | None = None,
    registrations: orchestrator_cli.Registrations | None = None,
) -> int:
    """Entry point for the ``physgate`` command.

    ``registrations`` is for tests; the command itself runs with the orchestrator's
    default registrations.

    ``argv`` is ``None`` only for the installed ``physgate`` command, which a person starts. Every
    program that drives a run itself (a round, a repeated run, an experiment's runner, a test)
    names its arguments, and no build guide is made after such a run.
    """
    compose()
    parser = argparse.ArgumentParser(prog="physgate")
    subparsers = parser.add_subparsers(dest="command", required=True)
    hooks_cli.add_parser(subparsers)
    knowledge_cli.add_parser(subparsers)
    orchestrator_cli.add_parsers(subparsers, registrations)
    observe_cli.add_parsers(subparsers, registrations)
    inject_cli.add_parser(subparsers, registrations)
    per_role_cli.add_parser(subparsers)
    tierset_cli.add_parser(subparsers)
    gaps_cli.add_parser(subparsers)
    baseline_cli.add_parser(subparsers)
    harness_round_cli.add_parser(subparsers)
    ui_cli.add_parser(subparsers)
    bom_cli.add_parser(subparsers)
    drawing_cli.add_parser(subparsers)
    guide_cli.add_parser(subparsers)
    collaborator_cli.add_parser(subparsers)
    args = parser.parse_args(argv)
    ends_a_run = args.command in after_run.COMMANDS
    if ends_a_run:
        after_run.choose(args.run_dir, args.build_guide, args.build_guide_tokens, args.command)
    result: int = args.func(args)
    if ends_a_run and argv is None:
        after_run.after(
            args.run_dir,
            args.command,
            result,
            wanted=args.build_guide,
            tokens=args.build_guide_tokens,
        )
    return result
