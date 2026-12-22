"""The operator UI's routes, as data: one table the server dispatches from and a test enumerates.

Every route is a record: a method, a path pattern, the kind of route it is, and
its handler. The server consults this table and nothing else, so the list a test
walks is exactly the list a request can reach; there is no default handler and
no fallthrough. A method no route names is answered 405, a path no route matches
404.

**The kind decides what a handler may do while it runs** (see ``guard``). A ``read``
route answers ``GET`` and may only read. An ``act`` route answers ``POST`` only, and
the pairing is checked when a route is declared, so no ``GET`` can ever act. Before an
``act`` handler runs, the server refuses anything another page could have sent (see
``server``); the request's body is then handed to it through :func:`request_body`.

**A request never carries a filesystem path.** Path parameters are typed by a
pattern each, checked after one round of percent-decoding, segment by segment,
so an encoded separator, a doubly encoded dot, a NUL or a ``..`` is simply a
segment that matches no pattern. Runs are addressed by the position of the root
they were found in and their directory's name; the server builds the path itself
and holds it to the allowlist before any reader opens it.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, get_args
from urllib.parse import unquote

from physgate.build.drawings.record import PartName
from physgate.orchestrator.events import parse_events
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.queue import LAST_ROUND
from physgate.orchestrator.run_config import load_run_config
from physgate.series.reader import SUBTASK_PATTERN
from physgate.series.seal import NAME_PATTERN
from physgate.state.schema import NODE_ID_PATTERN
from physgate.ui.assets import Assets
from physgate.ui.engines import ABSENT, EngineCatalogue
from physgate.ui.exceptions import PathRefusedError, UIError
from physgate.ui.guard import RouteKind, require_registered
from physgate.ui.kit import KitModel
from physgate.ui.paths import Allowlist
from physgate.ui.views import ViewRegister

_NUMBER = r"[+-]?(?:[0-9]{1,18}(?:\.[0-9]{0,18})?|\.[0-9]{1,18})(?:[eE][+-]?[0-9]{1,3})?"
_ONE_CHANGE = rf"[a-z][a-z0-9_]{{0,63}}={_NUMBER}"

#: The patterns a path parameter may take. Each excludes a separator, a NUL and a
#: leading dot, so no parameter can name a parent directory or a hidden file.
PARAMETERS: Mapping[str, re.Pattern[str]] = {
    "index": re.compile(r"^(0|[1-9][0-9]{0,3})$"),
    "name": re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$"),
    # A set of concept alternatives, by its folder's name: the form the set's record holds its
    # own name to, so a folder a request can name is one a record can name.
    "concept_set": re.compile(r"^[A-Za-z0-9_-]{1,64}$"),
    "asset": re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,255}$"),
    "session": re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,127}$"),
    # A round of the decomposition after the first, up to the last a link is read for; round 1's
    # stream is the decomposition's own.
    "round": re.compile(rf"^[2-{LAST_ROUND}]$"),
    "date": re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
    "revision": re.compile(r"^(0|[1-9][0-9]{0,8})$"),
    # A line of a run's log, by its sequence number: the line a page follows the log from.
    "seq": re.compile(r"^(0|[1-9][0-9]{0,8})$"),
    # The node identifier rule itself: lowercase dotted parts, so no separator, no
    # leading dot and no parent reference can pass.
    "node": NODE_ID_PATTERN,
    # A subtask id as the series reader spells it (its own pattern, not a copy), and one of a
    # subtask's attempts, so a simulation route never names what the reader would refuse.
    "subtask": SUBTASK_PATTERN,
    "attempt": re.compile(r"^[1-9][0-9]?$"),
    # A record's id as the record format names it, from the format's own rule.
    "record": re.compile(NAME_PATTERN),
    # The curated library's files: which kind, which role (the knowledge layer's own role rule,
    # with a length cap) and which staged candidate (the id staging writes).
    "library_file": re.compile(r"^(standards|skill|bounds)$"),
    "role": re.compile(r"^[a-z][a-z0-9_]{0,63}$"),
    "candidate": re.compile(r"^[A-Za-z0-9_-]{1,128}$"),
    # A part whose drawing a run holds, by the drawing record's own rule for a part's name (its
    # pattern, not a copy): lowercase, digits, ``_`` and ``-``, so never a separator or a dot.
    "part": re.compile(get_args(PartName)[1].pattern),
    # A part's 3D view, by the name of its GLB file as the record beside it names it: a plain
    # file name ending ``.glb``, so never a separator, a leading dot or any other kind of file.
    "model_file": re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,251}\.glb$"),
    # A build file a screen offers, by the sha256 the screen shows beside it: lowercase hex alone.
    "sha256": re.compile(r"^[0-9a-f]{64}$"),
    # A file or a 3D model of a run's build guide, by the sha256 the guide or its answer names.
    "guide_sha256": re.compile(r"^[0-9a-f]{64}$"),
    # The changes of one what-if: one to eight ``name=value`` by commas, each a parameter's name
    # and a decimal number. No separator, no unit and nothing that is not a name or a number.
    "what_if_changes": re.compile(rf"^{_ONE_CHANGE}(?:,{_ONE_CHANGE}){{0,7}}$"),
}

#: The run's configuration file, whose presence makes a directory a run directory.
RUN_CONFIG = "run.json"
#: A run's event log, by its name in the run directory.
EVENTS = "events.jsonl"

Method = Literal["GET", "POST"]

#: The one method each kind answers.
KIND_METHODS: Mapping[str, str] = {"read": "GET", "act": "POST"}


#: A name a download is saved as: a plain file name, which a header carries without escaping.
DOWNLOAD_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True)
class Response:
    """What a handler answers: a status, a body and its media type.

    ``download`` is the name a body sent as an attachment is saved as, or ``None`` for a body a
    page reads. Only a plain file name is taken, so no header can be written through it.
    """

    status: int
    body: bytes
    content_type: str
    download: str | None = None

    def __post_init__(self) -> None:
        """Refuse a download name that is not a plain file name.

        Raises:
            ValueError: the name holds anything but letters, digits, ``.``, ``_`` and ``-``.
        """
        if self.download is not None and DOWNLOAD_NAME.fullmatch(self.download) is None:
            msg = f"a download is saved under a plain file name: {self.download!r}"
            raise ValueError(msg)


@dataclass(frozen=True)
class Context:
    """What every handler is given: the allowlist, the built app, and who acts, if anyone.

    ``operator`` is the name the server was started with; an action is recorded as theirs.
    Without one, every action route is refused. ``engines`` is the checkout's engine catalogue
    as the command read it at start, before listening; no request reads it again. ``views`` is
    the register of the item views this server rendered, which a decision's review time starts
    from. ``kit`` is the kit's own 3D model named at start (``--kit-model``), read then and held
    in memory, or ``None`` when none was named.
    """

    allowlist: Allowlist
    assets: Assets
    operator: str | None = None
    engines: EngineCatalogue = ABSENT
    views: ViewRegister = field(default_factory=ViewRegister)
    kit: KitModel | None = None


_body: ContextVar[bytes | None] = ContextVar("physgate_ui_request_body", default=None)


@contextmanager
def carrying(body: bytes) -> Iterator[None]:
    """Hand ``body`` to the action handler running inside the block."""
    token = _body.set(body)
    try:
        yield
    finally:
        _body.reset(token)


def request_body() -> bytes:
    """The body of the action request being handled.

    Raises:
        UIError: called outside an action request.
    """
    body = _body.get()
    if body is None:
        msg = "a request body is read only while an action request is handled"
        raise UIError(msg)
    return body


Handler = Callable[[Context, Mapping[str, str]], Response]


@dataclass(frozen=True)
class Route:
    """One route: method, pattern (``/api/runs/{root:index}``), kind, handler."""

    method: Method
    pattern: str
    kind: RouteKind
    handler: Handler
    #: A read that computes: answered only to this server's own page. A browser says where a
    #: request comes from, and one that says another site, or no page at all, is refused.
    own_page_only: bool = False
    segments: tuple[tuple[str, str | None], ...] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        """Parse the pattern and refuse a kind with no policy.

        Raises:
            UnregisteredKindError: the kind has no registered policy.
            ValueError: the method is not its kind's, the pattern does not start at the root,
                or it names an unknown type.
        """
        require_registered(self.kind)
        if KIND_METHODS.get(self.kind) != self.method:
            msg = (
                f"a {self.kind} route answers {KIND_METHODS.get(self.kind)} only: {self.pattern!r}"
            )
            raise ValueError(msg)
        if not self.pattern.startswith("/"):
            msg = f"a route pattern starts at the root: {self.pattern!r}"
            raise ValueError(msg)
        parsed: list[tuple[str, str | None]] = []
        for part in self.pattern.split("/")[1:]:
            if part.startswith("{") and part.endswith("}"):
                name, _, kind = part[1:-1].partition(":")
                if kind not in PARAMETERS:
                    msg = f"unknown parameter type in {self.pattern!r}: {kind!r}"
                    raise ValueError(msg)
                parsed.append((name, kind))
            else:
                parsed.append((part, None))
        object.__setattr__(self, "segments", tuple(parsed))

    def match(self, segments: tuple[str, ...]) -> dict[str, str] | None:
        """The parameters if the decoded ``segments`` match this route, else ``None``."""
        if len(segments) != len(self.segments):
            return None
        params: dict[str, str] = {}
        for value, (name, kind) in zip(segments, self.segments, strict=True):
            if kind is None:
                if value != name:
                    return None
            elif PARAMETERS[kind].fullmatch(value) is None:
                return None
            else:
                params[name] = value
        return params


def split_target(target: str) -> tuple[str, ...] | None:
    """The request target's path as decoded segments, or ``None`` if it is not a plain path.

    The query is dropped. Each segment is percent-decoded once, after splitting, so
    an encoded separator stays inside its segment and fails every pattern.
    """
    path = target.split("?", 1)[0].split("#", 1)[0]
    if not path.startswith("/") or path.startswith("//"):
        return None
    try:
        return tuple(unquote(part, errors="strict") for part in path.split("/")[1:])
    except UnicodeDecodeError:
        return None


#: The media type of every JSON answer.
JSON_TYPE = "application/json; charset=utf-8"


def json_response(payload: object, status: int = 200) -> Response:
    """A JSON body, keys sorted, so the same records give the same bytes."""
    body = json.dumps(payload, sort_keys=True, indent=1).encode() + b"\n"
    return Response(status=status, body=body, content_type=JSON_TYPE)


def error_response(status: int, error: Exception | str) -> Response:
    """The error body every refusal uses: the message and its context, never a traceback.

    The package's domain errors all carry a ``context`` mapping of strings; it is sent as
    it is, beside the message.
    """
    if isinstance(error, str):
        return json_response({"error": error}, status)
    context = getattr(error, "context", {})
    extra = {str(k): str(v) for k, v in context.items()} if isinstance(context, dict) else {}
    return json_response({"error": str(error), **extra}, status)


# -- the handlers ------------------------------------------------------------------


def index(context: Context, params: Mapping[str, str]) -> Response:
    """The app's page."""
    return Response(200, context.assets.index, "text/html; charset=utf-8")


def asset(context: Context, params: Mapping[str, str]) -> Response:
    """One file of the built app, from the set loaded at start; never from disk here."""
    found = context.assets.files.get(params["name"])
    if found is None:
        return error_response(404, "no such file in the built app")
    body, content_type = found
    return Response(200, body, content_type)


def engine_catalogue(context: Context, params: Mapping[str, str]) -> Response:
    """The engine catalogue read at start, as the bytes written then; nothing is read or written.

    Its path inside the checkout, the bytes' digest and length, and their parse. A checkout
    with none is a 404; one the start-time checks refused is a 422 with their sentence, so only
    the screen's engine section shows an error, never the whole app.
    """
    held = context.engines
    if held.answer is not None:
        return Response(200, held.answer, JSON_TYPE)
    if held.state == "absent":
        return error_response(404, "this checkout lists no engines")
    return error_response(422, f"the engine catalogue could not be read: {held.reason}")


def run_directories(allowlist: Allowlist) -> list[tuple[int, str, Path]]:
    """Every run directory the roots hold: a root that is one, or a root's direct child that is.

    Each is (root position, directory name, real path), in a stable order. A child
    the allowlist refuses (a link out of its root, a corpus) is left out.
    """
    found: list[tuple[int, str, Path]] = []
    for position, root in enumerate(allowlist.roots):
        if (root.path / RUN_CONFIG).is_file():
            found.append((position, root.path.name, root.path))
            continue
        with os.scandir(root.path) as entries:
            names = sorted(entry.name for entry in entries if entry.is_dir())
        for name in names:
            if PARAMETERS["name"].fullmatch(name) is None:
                continue
            try:
                real = allowlist.resolve(root.path / name)
            except PathRefusedError:
                continue
            if (real / RUN_CONFIG).is_file():
                found.append((position, name, real))
    return found


#: The most of a log's first line read to tell when the run started; a run_started line is a few
#: kilobytes, so a longer one is no line this package wrote, and the start is not told.
FIRST_LINE_LIMIT = 1 << 16


def _started(context: Context, run_dir: Path) -> str | None:
    """When the run's log began: its first line's time, read through the event model.

    ``None`` when the run has no log or no complete first line yet, or its first line is not one
    this package could have written; only that one line is read, so a page can name and order
    every run without reading every log.
    """
    try:
        path = context.allowlist.resolve(run_dir / EVENTS)
        with path.open("rb") as handle:
            first = handle.readline(FIRST_LINE_LIMIT)
    except (FileNotFoundError, PathRefusedError):
        return None
    try:
        found = parse_events(first, log=str(path))
    except OrchestratorError:
        return None
    return found[0].model_dump(mode="json")["ts"] if found else None


def runs(context: Context, params: Mapping[str, str]) -> Response:
    """The runs the roots hold, each with its run id and manifest id, or why it is unreadable.

    Each readable run also names when its log began (``started``), or ``None``.
    """
    listed: list[dict[str, object]] = []
    for position, name, run_dir in run_directories(context.allowlist):
        entry: dict[str, object] = {"root": position, "name": name}
        try:
            config = load_run_config(context.allowlist.resolve(run_dir / RUN_CONFIG))
        except (OrchestratorError, UIError) as exc:
            entry |= {"error": str(exc)}
        else:
            entry |= {
                "run_id": config.run_id,
                "manifest_id": config.sha256(),
                "gate_mode": config.gate_mode,
                "os_layer": (
                    None if config.os_layer is None else config.os_layer.model_dump(mode="json")
                ),
                "started": _started(context, run_dir),
            }
        listed.append(entry)
    return json_response({"runs": listed})
