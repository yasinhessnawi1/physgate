"""``physgate hooks install``: write a session's settings file and configuration.

The spawner runs this before every session and starts the session with the
arguments it prints. It never writes into a worktree's own ``.claude/``.

A role session's settings carry the OS layer's sandbox (``--os-layer-temp``). Without it they
are written only for a run whose recorded configuration (``--run-config``) passes the check
the run itself is held to: one that allows the layer's absence, and never one that acts on
queue decisions.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import BlockListFile, InstallRequest, install


def add_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register ``hooks install`` on the top-level command."""
    hooks = subparsers.add_parser("hooks", help="the hook layer")
    actions = hooks.add_subparsers(dest="action", required=True)
    p = actions.add_parser("install", help="write a session's settings file and configuration")
    p.add_argument(
        "--profile",
        required=True,
        choices=["role", "reviewer", "orchestrator", "baseline", "researcher"],
    )
    p.add_argument("--role")
    p.add_argument("--worktree", required=True)
    p.add_argument("--own-branch")
    p.add_argument("--store-root")
    p.add_argument("--state-dir", required=True)
    p.add_argument("--target", required=True, help="directory for the two generated files")
    p.add_argument("--claude-config-dir", required=True)
    p.add_argument("--user-home", default=str(Path.home()))
    p.add_argument("--ceiling", required=True, type=int, help="token ceiling, no default")
    p.add_argument("--reading", action="append", default=[])
    p.add_argument(
        "--after-compaction",
        action="append",
        default=[],
        help="a required file a reviewer reads again in full after each compaction",
    )
    p.add_argument(
        "--compaction-note", help="what a reviewer is told when it starts again after a compaction"
    )
    p.add_argument("--always-loaded", action="append", default=[])
    p.add_argument("--held-out", action="append", default=[])
    p.add_argument(
        "--answer-key",
        action="append",
        default=[],
        help="a corpus carrying its answers: written by no session, read by no reviewer",
    )
    p.add_argument("--protect", action="append", default=[])
    p.add_argument(
        "--protect-except",
        action="append",
        default=[],
        help="a path beneath a --protect root that root does not protect: the one place "
        "under it the session writes",
    )
    p.add_argument(
        "--protect-refuse-only",
        action="append",
        default=[],
        help="a path no tool may write that the runtime writes during the session (not reverted)",
    )
    p.add_argument(
        "--tool-environment-root",
        action="append",
        default=[],
        help="a root of the run's recorded tool environment: read and run, written by no tool",
    )
    p.add_argument(
        "--tool-server",
        action="append",
        default=[],
        help="a tool server the session is offered, by its name in the register",
    )
    p.add_argument(
        "--protect-record",
        action="append",
        default=[],
        help="an append-only record the orchestrator holds open: compared, never written back",
    )
    p.add_argument(
        "--withheld",
        action="append",
        default=[],
        help="a run record no session doing design work reads by any route: put back, and "
        "refused to every read",
    )
    p.add_argument(
        "--sessions-root",
        help="the run's directory of every session's own directory: refused to every write, and "
        "for a role or baseline session to every read of the hooks, its own home included, but "
        "for what it is given to read there (the OS layer opens its home to its commands); "
        "required for a role or baseline session",
    )
    p.add_argument(
        "--sentinel-apart",
        help="the run's place, outside every place of the session's own, where the sentinel "
        "keeps the part of its record that names the protected entries: refused to every read "
        "and write on every layer, never put back",
    )
    p.add_argument(
        "--withheld-whole",
        action="append",
        default=[],
        help="a root withheld from the session whole, by rule, but for its worktree in its own "
        "place there (--own-place) where it holds the worktree: refused to every read and write "
        "on every layer, whatever is made in it later; repeatable; a root holding the worktree "
        "is given with --own-place, one holding none of the session's is withheld with nothing "
        "opened",
    )
    p.add_argument(
        "--own-place",
        help="the session's own place inside every --withheld-whole root that holds the "
        "worktree: a real directory, reached through no link, holding the worktree; given only "
        "with such a root",
    )
    p.add_argument(
        "--harness",
        help="the source checkout the orchestrator runs from: refused whole, its trusted trees "
        "put back",
    )
    p.add_argument(
        "--harness-site-packages",
        action="append",
        default=[],
        help="the orchestrator's interpreter's site-packages: its startup files are put back",
    )
    p.add_argument(
        "--read-root",
        action="append",
        default=[],
        help="a directory a reviewer may read; a reviewer reads nothing else (reviewer only)",
    )
    p.add_argument(
        "--review-material",
        action="append",
        default=[],
        help="a further place only reviewers read, withheld from every other session",
    )
    p.add_argument("--api-key-helper", help="a script printing the API key, named in the settings")
    p.add_argument(
        "--os-layer-readable",
        action="append",
        default=[],
        help="a place of the session's own its shell commands read, inside a withheld root",
    )
    p.add_argument(
        "--os-layer-temp",
        help="the session's own temporary directory: its shell commands run inside the OS "
        "layer (Claude Code's sandbox), writing only there, in the worktree and in its home",
    )
    p.add_argument(
        "--temp",
        help="the session's own temporary directory where the OS layer does not run (with it, "
        "--os-layer-temp is that directory): its binary keeps its temporary files there, not in "
        "the one every session of the user shares; a role, baseline or reviewer session needs "
        "one of the two",
    )
    p.add_argument(
        "--run-config",
        help="the run's recorded configuration (run.json): a role session's settings without "
        "the OS layer (no --os-layer-temp) are written only where it allows the layer's absence, "
        "and settings with --hooks off only where it recorded hooks: off",
    )
    p.add_argument(
        "--hooks",
        choices=["on", "off"],
        default="on",
        help="'off', an ablation run's arm: a role session without the design discipline (no "
        "required reading, no always-loaded ceiling, no proposal checks, its worktree's own gate, "
        "hook and knowledge sources writable); taken only with --run-config naming a run that "
        "recorded hooks: off, and the run's recorded value is held to whenever one is named",
    )
    p.add_argument(
        "--os-layer-network",
        choices=["open", "none"],
        default="open",
        help="with the OS layer: 'none' refuses the session's shell commands every remote "
        "host and every loopback service; without it, 'none' cannot be enforced, "
        "and the install says so on stderr and in what it prints",
    )
    p.add_argument(
        "--spawns-with-canary",
        action="store_true",
        help="the spawner exports the session's own pid as the survivor reaper's canary "
        "before it execs the binary (the dispatcher's held spawn does); required on macOS "
        "with the OS layer, where every command runs under the reaper",
    )
    p.add_argument(
        "--web-proxy",
        help="for a researcher: the recording proxy its fetches go through, as 127.0.0.1:<port>",
    )
    p.add_argument(
        "--web-ca", help="for a researcher: the certificate authority the proxy answers with"
    )
    p.add_argument(
        "--web-endpoint",
        help="for a researcher: the run's model endpoint (a URL or a host), the one host its "
        "binary reaches without the proxy and no fetch is let near",
    )
    p.add_argument(
        "--web-block-list",
        action="append",
        default=[],
        metavar="TABLE=PATH",
        help="for a researcher: a block list the run names beside the operator's, by its table "
        "and the file it lies in; read where it lies, never copied",
    )
    p.add_argument(
        "--web-record",
        help="for a researcher: its web record, the directory the recording proxy was opened on "
        "for the session, where the hook writes a line for every web call",
    )
    p.set_defaults(func=_install)


def _abs(path: str) -> str:
    return str(Path(path).expanduser().resolve())


def _os_layer_refusal(args: argparse.Namespace) -> str | None:
    """Why a role session's settings may not be written without the sandbox, or ``None``.

    Without ``--os-layer-temp`` the settings carry no sandbox, so the OS layer is absent for
    that session. They are written only for a run whose recorded configuration passes the
    check the run itself is held to at its configuration, run and resume. A raw session
    withheld a root whole (a harness run's run roots, a blind check's store) is never written
    without it: the hooks alone do not hold a root whole against a path a command builds as it
    runs. A reviewer runs no command, so it needs none.
    """
    if args.os_layer_temp:
        return None
    if args.profile == "baseline" and args.withheld_whole:
        return (
            "a raw session withheld a root whole is installed only with the OS layer "
            "(--os-layer-temp): the hooks alone do not hold a root whole against a path a "
            "command builds as it runs"
        )
    if args.profile != "role":
        return None
    # Only here: the hook layer's own modules import nothing of the orchestrator.
    from physgate.orchestrator.exceptions import RunConfigError  # noqa: PLC0415
    from physgate.orchestrator.run_config import load_run_config, os_layer_refusal  # noqa: PLC0415
    from physgate.oslayer.probe import Absent  # noqa: PLC0415

    if args.run_config is None:
        return (
            "a role session's settings are written only with the OS layer (--os-layer-temp), or "
            "for a run whose recorded configuration (--run-config) allows the layer's absence "
            "(os_layer_absent: allow, for development only)"
        )
    try:
        config = load_run_config(Path(args.run_config))
    except (RunConfigError, OSError) as exc:
        return f"the run configuration named cannot be read, so nothing is written: {exc}"
    absent = Absent(reason="the settings carry no sandbox: no --os-layer-temp was given")
    return os_layer_refusal(config, absent)


def _hooks_refusal(args: argparse.Namespace) -> str | None:
    """Why the session may not be installed with ``--hooks`` as asked, or ``None``.

    The discipline is dropped only for a run whose recorded configuration says so, so a word on
    this command line cannot install an arm the run did not record; and a run's recorded value,
    whenever one is named, is the one installed.
    """
    if args.run_config is None:
        if args.hooks == "off":
            return (
                "a session is installed with --hooks off only for a run whose recorded "
                "configuration (--run-config) says hooks: off"
            )
        return None
    # Only here: the hook layer's own modules import nothing of the orchestrator.
    from physgate.orchestrator.exceptions import RunConfigError  # noqa: PLC0415
    from physgate.orchestrator.run_config import load_run_config  # noqa: PLC0415

    try:
        config = load_run_config(Path(args.run_config))
    except (RunConfigError, OSError) as exc:
        return f"the run configuration named cannot be read, so nothing is written: {exc}"
    if config.hooks != args.hooks:
        return (
            f"the run recorded hooks: {config.hooks}, and the session was asked for hooks: "
            f"{args.hooks}; nothing is written"
        )
    return None


def _researcher_refusal(args: argparse.Namespace) -> str | None:
    """Why a researcher's session may not be installed for the run named, or ``None``.

    The one session that reads the web is installed only for a run whose recorded configuration
    keeps every other session's commands offline, enforced: the OS layer present and
    ``network: none``. Nothing else keeps a role session's shell from the loopback port the
    recording proxy listens on, or from the web itself. And only for a run that recorded
    research: on; a configuration that records no research reads as off.
    """
    if args.profile != "researcher":
        return None
    if args.run_config is None:
        return (
            "a researcher's session is installed only for a run whose recorded configuration "
            "(--run-config) keeps every other session offline: network: none, enforced by the "
            "OS layer"
        )
    # Only here: the hook layer's own modules import nothing of the orchestrator.
    from physgate.orchestrator.exceptions import RunConfigError  # noqa: PLC0415
    from physgate.orchestrator.run_config import load_run_config  # noqa: PLC0415

    try:
        config = load_run_config(Path(args.run_config))
    except (RunConfigError, OSError) as exc:
        return f"the run configuration named cannot be read, so nothing is written: {exc}"
    if config.network != "none" or config.network_enforced is not True:
        return (
            f"the run recorded network: {config.network} (enforced: {config.network_enforced}); "
            "a researcher's session is installed only where every other session's commands are "
            "offline and the OS layer enforces it, so nothing is written"
        )
    # A run configuration that records no research reads as research: off, as one written
    # before the field existed does: such a run installs no researcher.
    recorded = getattr(config, "research", "off")
    if recorded != "on":
        return (
            f"the run recorded research: {recorded}; a researcher's session is installed only "
            "for a run that recorded research: on, so nothing is written"
        )
    return None


def _block_list(named: str) -> BlockListFile:
    """``TABLE=PATH`` as a block list's table and file.

    Raises:
        ValueError: it is not in that form.
    """
    table, found, path = named.partition("=")
    if not found or not table or not path:
        msg = f"--web-block-list takes TABLE=PATH, not {named!r}"
        raise ValueError(msg)
    return BlockListFile(table=table, path=_abs(path))


def _install(args: argparse.Namespace) -> int:
    refused = _hooks_refusal(args) or _os_layer_refusal(args) or _researcher_refusal(args)
    if refused is not None:
        print(json.dumps({"error": refused}), file=sys.stderr)
        return 2
    request = InstallRequest(
        profile=args.profile,
        role=args.role,
        worktree=_abs(args.worktree),
        own_branch=args.own_branch,
        store_root=_abs(args.store_root) if args.store_root else None,
        state_dir=_abs(args.state_dir),
        target_dir=_abs(args.target),
        claude_config_dir=_abs(args.claude_config_dir),
        user_home=_abs(args.user_home),
        token_ceiling=args.ceiling,
        required_reading=tuple(_abs(p) for p in args.reading),
        always_loaded=tuple(_abs(p) for p in args.always_loaded),
        held_out=tuple(_abs(p) for p in args.held_out),
        answer_keys=tuple(_abs(p) for p in args.answer_key),
        read_roots=tuple(_abs(p) for p in args.read_root),
        extra_review_material=tuple(_abs(p) for p in args.review_material),
        extra_protected=tuple(_abs(p) for p in args.protect),
        extra_protected_exceptions=tuple(_abs(p) for p in args.protect_except),
        extra_protected_refuse_only=tuple(_abs(p) for p in args.protect_refuse_only),
        tool_environment_roots=tuple(_abs(p) for p in args.tool_environment_root),
        tool_servers=tuple(args.tool_server),
        sessions_root=_abs(args.sessions_root) if args.sessions_root else None,
        extra_protected_record=tuple(_abs(p) for p in args.protect_record),
        withheld=tuple(_abs(p) for p in args.withheld),
        sentinel_apart=_abs(args.sentinel_apart) if args.sentinel_apart else None,
        withheld_whole=tuple(_abs(p) for p in args.withheld_whole),
        # Not resolved: the installer refuses a place that is a link or reached through one.
        own_place=os.path.abspath(os.path.expanduser(args.own_place)) if args.own_place else None,
        api_key_helper=_abs(args.api_key_helper) if args.api_key_helper else None,
        harness_root=_abs(args.harness) if args.harness else None,
        harness_site_packages=tuple(_abs(p) for p in args.harness_site_packages),
        os_layer_temp_dir=_abs(args.os_layer_temp) if args.os_layer_temp else None,
        temp_dir=_abs(args.temp) if args.temp else None,
        os_layer_readable=tuple(_abs(p) for p in args.os_layer_readable),
        os_layer_network=args.os_layer_network,
        spawns_with_canary=args.spawns_with_canary,
        hooks=args.hooks,
        after_compaction=tuple(_abs(p) for p in args.after_compaction),
        compaction_note=args.compaction_note,
        web_proxy=args.web_proxy,
        web_ca_file=_abs(args.web_ca) if args.web_ca else None,
        web_endpoint=args.web_endpoint,
        web_block_lists=tuple(_block_list(named) for named in args.web_block_list),
        web_record=_abs(args.web_record) if args.web_record else None,
    )
    done = install(request, REGISTRY)
    printed: dict[str, object] = {
        "settings": str(done.settings_path),
        "config": str(done.config_path),
        "spawn_args": list(done.spawn_args),
        "spawn_env": dict(done.spawn_env),
    }
    if done.network_unenforced is not None:
        # Never silent: where a person sees it, and in the record the caller keeps.
        print(f"physgate: {done.network_unenforced}", file=sys.stderr)
        printed["network_unenforced"] = done.network_unenforced
    print(json.dumps(printed, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``physgate`` command."""
    parser = argparse.ArgumentParser(prog="physgate")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_parser(subparsers)
    args = parser.parse_args(argv)
    result: int = args.func(args)
    return result
