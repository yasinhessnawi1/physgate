"""Every web call of the one session that reads the web is judged before it leaves.

Only a researcher's session is wired with this hook (ARCH-021); no other session has a web
tool at all. A fetch names its address, so it is judged here, before any request: against the
run's block lists, against the run's own endpoints, and for every spelling a second reader of
the address could take another way. A search names no address, so its words are judged, and
the provider is told every host the lists refuse whole before the search runs; what a search
then shows is judged after the turn, by the run, not here.

Three things are held before any of that. The session has web rules at all. Its fetches are
set to go through the run's recording proxy: the proxy's address, the one host exempt from it
and the certificate authority, as the binary's environment names them, are the ones the
session was installed with, so a session started without the proxy fetches nothing rather
than fetching unrecorded. And each block list is the file it was when the session was
installed, by its digest.

Every web call, refused or let through, leaves one line in the session's web record
(:data:`CALLS_FILE`, beside the recording proxy's lines and pages) before the decision is
given: the call's id, its input exactly as asked, what was decided and by which rule. The
research audit reads that file against the session's stream after the session, so a call
whose line cannot be written is refused. A refusal for a reason the lists do not give (the
environment, a list that cannot be read, an input that cannot be checked, a search held to a
domain beside a listed host) is written with a rule of the hook's own, which the audit cannot
derive again and so reads as a record that disagrees: the findings of such a session are not
released.

What a refusal says never names the entry or the list that matched: the session learns that an
address is closed to it, not what the lists hold. Whatever fails here is a refusal.

The block lists' own module is loaded inside the handler, on a web call only: every hook
process of the session imports this module, and almost none of them judges a web call.
"""

from __future__ import annotations

import os
import stat
import time
from typing import TYPE_CHECKING, NamedTuple

from physgate.hooks.runtime import ALLOW, Decision, HookSpec, refuse
from physgate.hooks.state import append_log

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from typing import Any

    from physgate.hooks.views import ConfigView, InputView, WebView
    from physgate.web.blocklist import BlockPolicy, Verdict

WEB_FETCH = "WebFetch"
WEB_SEARCH = "WebSearch"
#: The provider's own API host: an endpoint of every run, whatever the run names as its own.
#: The binary's check of a fetched domain goes there too, outside the proxy.
API_HOST = "api.anthropic.com"

#: The variables that send the binary's fetches through the proxy, in both spellings a
#: program may read, and the two that exempt a host from it.
PROXY_VARIABLES = ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")
EXEMPT_VARIABLES = ("NO_PROXY", "no_proxy")
CA_VARIABLE = "NODE_EXTRA_CA_CERTS"
#: Never set: a third proxy variable would be a second answer to where a fetch goes.
OTHER_PROXY_VARIABLES = ("ALL_PROXY", "all_proxy")
_PROXY_SCHEME = "http://"

#: The hook's file in the session's web record, and the version of its lines: the names and the
#: form the research audit reads (the hook imports nothing of the orchestrator; a row holds the
#: two equal).
CALLS_FILE = "web_calls.jsonl"
RECORD_VERSION = 1
#: The rules a line names for a refusal the lists do not give: the hook's own reasons.
RULE_MALFORMED = "malformed"
RULE_NOT_THROUGH_THE_PROXY = "not_through_the_proxy"
RULE_LISTS_UNREAD = "lists_unread"
RULE_HELD_DOMAIN = "held_domain"

NOT_OPEN = (
    "This address is not open to a research session, in this or any other spelling. The "
    "{tool} call is refused. Use another source."
)
NOT_READABLE = (
    "This address is written in a form that cannot be checked (a plain host name over http or "
    "https is the form that can), so the {tool} call is refused."
)
SEARCH_NOT_OPEN = (
    "This search names something that is not open to a research session. The WebSearch call "
    "is refused. Search for the component or the standard itself."
)
MALFORMED = "A {tool} call without {what} cannot be checked, so it is refused."
NO_RULES = (
    "This session has no web rules, so no web call of its can be checked. The {tool} call is "
    "refused."
)
NOT_THROUGH_THE_PROXY = (
    "This session's web calls are not set to go through the run's recording proxy, so none is "
    "made. The {tool} call is refused; this is the harness's fault, not the call's."
)
NOT_CHECKED = (
    "The run's block lists could not be read as they were when this session started, so no "
    "web call is made. The {tool} call is refused; this is the harness's fault, not the call's."
)
NOT_RECORDED = (
    "This web call could not be written into the session's record, so it is not made. The "
    "{tool} call is refused; this is the harness's fault, not the call's."
)


def proxy_address(value: str) -> str | None:
    """The ``host:port`` a proxy variable names, without its credential; ``None`` if unreadable."""
    if not value.startswith(_PROXY_SCHEME):
        return None
    rest = value[len(_PROXY_SCHEME) :]
    rest = rest.removesuffix("/")
    if "/" in rest or "?" in rest or "#" in rest:
        return None
    _, _, address = rest.rpartition("@")
    return address or None


def environment_refusal(web: WebView, environ: Mapping[str, str]) -> str | None:
    """Why the environment does not send this session's fetches through its proxy, or ``None``.

    Every proxy variable names the proxy the session was installed with, both exemption
    variables name the one exempt host and nothing else, the certificate authority is the
    installed one, and no third proxy variable is set.
    """
    for name in PROXY_VARIABLES:
        value = environ.get(name)
        if value is None or proxy_address(value) != web.proxy:
            return f"{name} does not name the session's proxy"
    for name in EXEMPT_VARIABLES:
        if environ.get(name) != web.no_proxy:
            return f"{name} is not the session's one exempt host"
    if environ.get(CA_VARIABLE) != web.ca_file:
        return f"{CA_VARIABLE} is not the session's certificate authority"
    for name in OTHER_PROXY_VARIABLES:
        if name in environ:
            return f"{name} is set"
    return None


class Policies(NamedTuple):
    """What a session's web calls are judged by, read once per call."""

    #: The lists and the run's endpoints.
    policy: BlockPolicy
    #: The lists alone: what a search provider may be told.
    lists_only: BlockPolicy
    #: Every host a list names, of any kind of entry, and every endpoint host, each with the
    #: list it came from (``run`` for an endpoint): the places a search held to its own domains
    #: may not reach, above or beneath.
    places: tuple[tuple[str, str], ...]


def load_policies(web: WebView) -> Policies:
    """The policies the session's web calls are judged by, and every place the lists name.

    Each list is read where it lies and held to the digest taken at the install.

    Raises:
        ValueError: a list is not the file it was when the session was installed.
        physgate.web.blocklist.BlockListError: a list or an endpoint cannot be read.
        OSError: a list's file cannot be opened.
    """
    import hashlib  # noqa: PLC0415 - only a web call pays for these

    from physgate.web.blocklist import (  # noqa: PLC0415
        BlockPolicy,
        UnreadableError,
        normalise_host,
        read_block_list,
    )

    lists = []
    for held in web.block_lists:
        with open(held.path, "rb") as file:  # noqa: PTH123 - no pathlib on a hook's path
            data = file.read()
        if hashlib.sha256(data).hexdigest() != held.sha256:
            msg = "a block list is not the file it was when the session was installed"
            raise ValueError(msg)
        lists.append(read_block_list(data, held.table))
    if not lists:
        msg = "the session's web rules name no block list"
        raise ValueError(msg)
    places = {(host, held.name) for held in lists for entry in held.entries for host in entry.hosts}
    for endpoint in (API_HOST, *web.endpoints):
        try:
            places.add((normalise_host(endpoint), "run"))
        except UnreadableError:
            # An address or a local name: every URL to one is refused whatever it is.
            continue
    return Policies(
        BlockPolicy(lists, endpoints=(API_HOST, *web.endpoints)),
        BlockPolicy(lists),
        tuple(sorted(places)),
    )


def _within(host: str, base: str) -> bool:
    """Whether ``host`` is ``base`` or a name beneath it, on a label boundary."""
    return host == base or host.endswith("." + base)


def held_domain_refusal(
    domain: str, policy: BlockPolicy, places: Sequence[tuple[str, str]]
) -> tuple[str, str] | None:
    """Why a search may not be held to ``domain``, as a rule and a list; ``None`` if it may.

    A search held to a domain returns pages from it and from every name beneath it, on any
    path. So a domain is refused when it is not a plain host name, when a fetch of it would be
    refused, when it lies beneath a host a list names (an entry of any kind, which holds the
    names beneath it too) or an endpoint, and when such a host lies beneath it.
    """
    from physgate.web.blocklist import UnreadableError, normalise_host  # noqa: PLC0415

    try:
        host = normalise_host(domain)
    except UnreadableError as error:
        return str(error.rule), ""
    verdict = policy.judge_url(f"https://{host}/")
    if verdict.refused:
        return str(verdict.rule), verdict.source
    for place, source in places:
        if _within(host, place):
            return "domain_beneath_a_listed_host", source
        if _within(place, host):
            return "listed_host_beneath_the_domain", source
    return None


def _note(config: ConfigView, hook_input: InputView, what: str, **more: object) -> None:
    """One line in the hooks' own log, which no session reads: what was judged and how."""
    append_log(
        config,
        {
            "t": time.time(),
            "session": hook_input.session_id,
            "event": hook_input.hook_event_name,
            "tool": hook_input.tool_name,
            "hook": "web",
            "decision": what,
            **more,
        },
    )


def _strings(value: object) -> list[str] | None:
    """``value`` as a list of non-empty strings, or ``None`` if it is anything else."""
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        return None
    return list(value)


class Judged(NamedTuple):
    """What the hook decided about one web call, and what its line in the record says."""

    decision: Decision
    #: ``sent`` or ``refused``.
    outcome: str
    #: The refusing rule (a list's, a spelling's, or one of the hook's own), ``None`` if sent.
    rule: str | None = None
    entry: str = ""
    source: str = ""
    normalised: str = ""
    #: For a search let through, the domains it was told to leave out, as it was sent.
    blocked_domains: tuple[str, ...] = ()


def _refused(decision: Decision, rule: str, verdict: Verdict | None = None) -> Judged:
    if verdict is None:
        return Judged(decision, "refused", rule)
    return Judged(decision, "refused", rule, verdict.entry, verdict.source, verdict.normalised)


def _fetch(
    hook_input: InputView, config: ConfigView, policy: BlockPolicy, list_rules: frozenset[Any]
) -> Judged:
    url = (hook_input.tool_input or {}).get("url")
    if not isinstance(url, str) or not url:
        return _refused(refuse(MALFORMED.format(tool=WEB_FETCH, what="an address")), RULE_MALFORMED)
    verdict = policy.judge_url(url)
    if verdict.rule is None:
        return Judged(ALLOW, "sent", normalised=verdict.normalised)
    _note(config, hook_input, "web_refused", rule=str(verdict.rule), source=verdict.source)
    text = NOT_OPEN if verdict.rule in list_rules else NOT_READABLE
    return _refused(refuse(text.format(tool=WEB_FETCH)), verdict.rule.value, verdict)


def _search(hook_input: InputView, config: ConfigView, policies: Policies) -> Judged:
    given = dict(hook_input.tool_input or {})
    query = given.get("query")
    if not isinstance(query, str) or not query:
        return _refused(refuse(MALFORMED.format(tool=WEB_SEARCH, what="a query")), RULE_MALFORMED)
    verdict = policies.policy.judge_query(query)
    if verdict.rule is not None:
        _note(config, hook_input, "web_refused", rule=str(verdict.rule), source=verdict.source)
        return _refused(refuse(SEARCH_NOT_OPEN), verdict.rule.value, verdict)
    malformed = refuse(MALFORMED.format(tool=WEB_SEARCH, what="one well-formed domain list"))
    allowed, blocked = given.get("allowed_domains"), given.get("blocked_domains")
    if allowed:
        # A search held to named domains: each is judged with every name beneath it, and the
        # search is passed as it was asked. The provider takes one of the two lists, never both,
        # so the hosts the lists refuse cannot be added to it; no named domain reaches one.
        named = _strings(allowed)
        if named is None or blocked:
            return _refused(malformed, RULE_MALFORMED)
        for domain in named:
            found = held_domain_refusal(domain, policies.policy, policies.places)
            if found is not None:
                rule, source = found
                _note(config, hook_input, "web_refused", rule=rule, source=source)
                return _refused(refuse(SEARCH_NOT_OPEN), RULE_HELD_DOMAIN)
        _note(config, hook_input, "web_search_passed_with_its_own_domains", domains=len(named))
        return Judged(ALLOW, "sent", normalised=verdict.normalised)
    own = [] if blocked is None else _strings(blocked)
    if own is None:
        return _refused(malformed, RULE_MALFORMED)
    # The provider is told every host a list refuses whole, beside what the session itself
    # leaves out. Never the run's own endpoints: a search provider is not told where a run's
    # model traffic goes.
    given.pop("allowed_domains", None)
    sent = sorted({*own, *policies.lists_only.blocked_domains()})
    given["blocked_domains"] = sent
    return Judged(
        Decision(allow=True, updated_input=given),
        "sent",
        normalised=verdict.normalised,
        blocked_domains=tuple(sent),
    )


def _judged(hook_input: InputView, config: ConfigView, web: WebView, tool: str) -> Judged:
    why = environment_refusal(web, os.environ)
    if why is not None:
        _note(config, hook_input, "web_not_through_the_proxy", why=why)
        return _refused(refuse(NOT_THROUGH_THE_PROXY.format(tool=tool)), RULE_NOT_THROUGH_THE_PROXY)
    try:
        from physgate.web.blocklist import LIST_RULES  # noqa: PLC0415 - only a web call pays

        policies = load_policies(web)
    except Exception as exc:  # noqa: BLE001 - an unread list is a refusal that names nothing of it
        _note(config, hook_input, "web_lists_unread", error=type(exc).__name__)
        return _refused(refuse(NOT_CHECKED.format(tool=tool)), RULE_LISTS_UNREAD)
    if tool == WEB_FETCH:
        return _fetch(hook_input, config, policies.policy, LIST_RULES)
    return _search(hook_input, config, policies)


def record_call(web: WebView, hook_input: InputView, call_id: str, judged: Judged) -> None:
    """Write the call's one line into the session's web record, before the decision is given.

    Lines are numbered in the order they are written, under a lock on the file, since a
    session's parallel calls are judged by parallel hook processes. The directory is the one
    the session was installed with and is never made here; the file is never followed through
    a link, and a file whose last line is unended (a writer that died mid-line) takes no more.

    Raises:
        OSError: the directory or the file cannot be used, or the line cannot be written whole.
        ValueError: the record is not a plain directory and file, or its last line is unended.
    """
    import fcntl  # noqa: PLC0415 - only a web call pays for these
    import json  # noqa: PLC0415

    tool = hook_input.tool_name or ""
    key = "url" if tool == WEB_FETCH else "query"
    asked = (hook_input.tool_input or {}).get(key)
    fields: dict[str, object] = {
        "v": RECORD_VERSION,
        "seq": 0,
        "session": hook_input.session_id,
        "at": time.time(),
        "tool": tool,
        "tool_use_id": call_id,
        "input": asked if isinstance(asked, str) else "",
        "outcome": judged.outcome,
        "rule": judged.rule,
        "entry": judged.entry,
        "source": judged.source,
        "normalised": judged.normalised,
        "blocked_domains": list(judged.blocked_domains),
    }
    if not stat.S_ISDIR(os.lstat(web.record).st_mode):
        msg = "the session's web record is not a directory"
        raise ValueError(msg)
    flags = os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC
    descriptor = os.open(os.path.join(web.record, CALLS_FILE), flags, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        found = os.fstat(descriptor)
        if not stat.S_ISREG(found.st_mode) or found.st_nlink != 1:
            msg = "the session's call record is not a file of its own"
            raise ValueError(msg)
        held = os.pread(descriptor, found.st_size, 0)
        if len(held) != found.st_size or (held and not held.endswith(b"\n")):
            msg = "the session's call record ends in an unended line"
            raise ValueError(msg)
        fields["seq"] = held.count(b"\n")
        line = (json.dumps(fields) + "\n").encode()
        if os.write(descriptor, line) != len(line):
            msg = "the call's line was not written whole"
            raise OSError(msg)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def pre_tool_use(hook_input: InputView, config: ConfigView) -> Decision:
    """Judge a web call and write its line; say nothing of any other tool."""
    tool = hook_input.tool_name or ""
    if tool not in (WEB_FETCH, WEB_SEARCH):
        return ALLOW
    web = config.web
    if web is None:
        return refuse(NO_RULES.format(tool=tool))
    # Read where it is given (the event's parsed forms carry it), not required of every view: no
    # other hook reads it, and the views other callers build need not name it.
    call_id = getattr(hook_input, "tool_use_id", None)
    if not isinstance(call_id, str) or not call_id:
        # Nothing to match a line to the session's stream by: the call cannot be recorded.
        _note(config, hook_input, "web_unrecorded", why="no tool_use_id")
        return refuse(NOT_RECORDED.format(tool=tool))
    judged = _judged(hook_input, config, web, tool)
    try:
        record_call(web, hook_input, call_id, judged)
    except Exception as exc:  # noqa: BLE001 - a call that is not recorded is not made
        _note(config, hook_input, "web_unrecorded", error=type(exc).__name__)
        return refuse(NOT_RECORDED.format(tool=tool))
    return judged.decision


HOOK = HookSpec("web", {"PreToolUse": pre_tool_use})
