"""``physgate ui``: serve the operator UI on loopback, over the roots named and nothing else.

The roots are the only directories the server reads beneath. Each is a run
directory, or a directory whose direct children are run directories. The
held-out tier and any evaluation corpus that carries its answers are named the
way the hook layer takes them, explicit and absolute; the harness checkout's
own ``corpora`` is always refused; and a root that overlaps any of them refuses
the start. So does a missing or stale build of the app, and any address that is
not loopback.

The curated library, the checkout's ``knowledge`` folder, is read as well: what the next
run from this checkout reads. ``--library`` names another; it is held to the same checks,
and one that fails them refuses the start. Without a checkout holding that folder and
without the flag, the server reads no library. Its reviewers' folder is never read.

``--concepts`` names one more folder: sets of concept alternatives, shown side by side and
never measured. It is no run root: nothing scans it for runs, and its own two routes alone read
it. One that fails a root's checks, or overlaps a run root or the library, refuses the start.

``--kit-model`` names one GLB file made from a kit maker's published model, with the record the
converter writes beside it: read once at start, held in memory and served as that file alone,
beside a run's own parts. Without it there is no kit model; one whose folder or file is not there
is a warning and no kit model; one that is there and fails its checks refuses the start.

``--operator`` names the person decisions taken in the UI are recorded under, and the
command then prints ``operator_url``: the app's address with this start's action token in
its fragment. Only a page opened at that address can decide; the token is served by no
route. Without ``--operator`` the UI reads everything and acts on nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from physgate.orchestrator.run_config import harness_root

#: The port the command listens on unless told otherwise.
DEFAULT_PORT = 8765

#: The address it binds unless told otherwise; only loopback is accepted.
DEFAULT_BIND = "127.0.0.1"


def _ui_root() -> Path | None:
    """The app's sources in the checkout this command runs from, or ``None`` with no checkout.

    Its own function so a test can name a fixture build.
    """
    root = harness_root()
    return None if root is None else root / "ui"


def _default_library() -> Path | None:
    """The checkout's own library, or ``None`` without a checkout or without that folder.

    The folder the gate loads its bounds tables from and decomposition copies role files
    from, so the server shows what the next run from this checkout reads. Its own function so
    a test can name another.
    """
    from physgate.ui.paths import LIBRARY_NAME

    root = harness_root()
    if root is None:
        return None
    library = root / LIBRARY_NAME
    return library if library.is_dir() else None


def add_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register ``physgate ui`` on the top-level command."""
    p = subparsers.add_parser(
        "ui",
        help="serve the operator UI on loopback, read-only, over the roots named",
        description=__doc__,
    )
    p.add_argument(
        "--root",
        action="append",
        required=True,
        dest="roots",
        help="a run directory, or a directory of run directories; repeat for more",
    )
    p.add_argument("--held-out", action="append", default=[], help="an absolute path never read")
    p.add_argument(
        "--answer-key",
        action="append",
        default=[],
        help="an absolute path of a corpus carrying its answers, never read",
    )
    p.add_argument(
        "--library",
        default=None,
        help="the curated library folder to read, named knowledge; default: this checkout's",
    )
    p.add_argument(
        "--concepts",
        default=None,
        help="one folder of concept alternatives sets to show; they are never measured",
    )
    p.add_argument(
        "--kit-model",
        default=None,
        help="one GLB file of the kit as its maker models it, with its record beside it; "
        "read once at start and shown beside a run's parts (default: none)",
    )
    p.add_argument("--bind", default=DEFAULT_BIND, help="127.0.0.1 or ::1; nothing else")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument(
        "--operator",
        default=None,
        help="who decides in the UI, recorded on every decision; without it nothing acts",
    )
    p.set_defaults(func=_serve)


def _library_argument(named: str | None) -> str | None:
    """The library to read: the one named, else this checkout's own, else none."""
    if named is not None:
        return named
    default = _default_library()
    return None if default is None else str(default)


def _fail(message: str, **context: str) -> int:
    print(json.dumps({"error": message, **context}, sort_keys=True), file=sys.stderr)
    return 2


def _serve(args: argparse.Namespace) -> int:
    from physgate.ui import assets, concepts, engines, kit
    from physgate.ui.exceptions import StartupRefusedError
    from physgate.ui.paths import Allowlist
    from physgate.ui.routes import Context
    from physgate.ui.server import make_server, operator_url, require_loopback
    from physgate.ui.table import served

    try:
        require_loopback(args.bind)
        allowlist = Allowlist.build(
            args.roots,
            held_out=args.held_out,
            answer_keys=args.answer_key,
            harness=harness_root(),
            library=_library_argument(args.library),
        )
        if args.concepts is not None:
            # A slot of its own beside the run roots, never one of them.
            allowlist = concepts.with_sets(
                allowlist,
                args.concepts,
                held_out=args.held_out,
                answer_keys=args.answer_key,
                harness=harness_root(),
            )
        # Read once, here, before the server listens: no request reads the kit's model again.
        # A kit model whose folder or file is not there turns the kit off, with a warning; one
        # that is there and fails a check refuses the start.
        kit_model, kit_warning = kit.load_or_none(
            args.kit_model,
            held_out=args.held_out,
            answer_keys=args.answer_key,
            harness=harness_root(),
        )
        if kit_warning is not None:
            print(json.dumps({"warning": kit_warning}, sort_keys=True), file=sys.stderr)
        # Read once, here, before the server listens: no request reads the catalogue again.
        catalogue = engines.load(harness_root(), allowlist)
        ui_root = _ui_root()
        if ui_root is None:
            msg = "the operator UI is served from a source checkout, and this is none"
            raise StartupRefusedError(msg)
        built = assets.load(ui_root)
        server = make_server(
            Context(
                allowlist=allowlist,
                assets=built,
                operator=args.operator,
                engines=catalogue,
                kit=kit_model,
            ),
            bind=args.bind,
            port=args.port,
            # The product's routes and the reads the command's composition root registered.
            routes=served(),
        )
    except StartupRefusedError as exc:
        return _fail(str(exc), **exc.context)
    except OSError as exc:
        return _fail("the server could not listen", reason=str(exc))
    host, port = str(args.bind), int(server.server_address[1])
    literal = f"[{host}]" if ":" in host else host
    # The address is the readiness signal: a caller that has read it may interrupt at once.
    # So it is printed inside the block that turns the interrupt into a clean stop; printed
    # before it, an interrupt landing as the print returns ended the command by the signal.
    try:
        print(
            json.dumps(
                {
                    "url": f"http://{literal}:{port}/",
                    "roots": [str(root.path) for root in allowlist.roots],
                    "concepts": (
                        None if allowlist.concepts is None else str(allowlist.concepts.path)
                    ),
                    "operator": args.operator,
                    **(
                        {"operator_url": operator_url(server, host)}
                        if args.operator is not None
                        else {}
                    ),
                    "refused": list(allowlist.refused),
                    "library": None if allowlist.library is None else str(allowlist.library.path),
                    "kit_model": None if kit_model is None else args.kit_model,
                },
                indent=1,
                sort_keys=True,
            ),
            flush=True,
        )
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
