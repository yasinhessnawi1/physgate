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

What a refusal says never names the entry or the list that matched: the session learns that an
address is closed to it, not what the lists hold. Whatever fails here is a refusal.

The block lists' own module is loaded inside the handler, on a web call only: every hook
process of the session imports this module, and almost none of them judges a web call.
"""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

from physgate.hooks.runtime import ALLOW, Decision, HookSpec, refuse
from physgate.hooks.state import append_log

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

    from physgate.hooks.views import ConfigView, InputView, WebView
    from physgate.web.blocklist import BlockPolicy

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


def load_policies(web: WebView) -> tuple[BlockPolicy, BlockPolicy]:
    """The policy the session's web calls are judged by, and the same without the endpoints.

    Each list is read where it lies and held to the digest taken at the install. The second
    policy names only what the lists refuse: what a search provider may be told.

    Raises:
        ValueError: a list is not the file it was when the session was installed.
        physgate.web.blocklist.BlockListError: a list or an endpoint cannot be read.
        OSError: a list's file cannot be opened.
    """
    import hashlib  # noqa: PLC0415 - only a web call pays for these

    from physgate.web.blocklist import BlockPolicy, read_block_list  # noqa: PLC0415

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
    return BlockPolicy(lists, endpoints=(API_HOST, *web.endpoints)), BlockPolicy(lists)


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


def _fetch(
    hook_input: InputView, config: ConfigView, policy: BlockPolicy, list_rules: frozenset[Any]
) -> Decision:
    url = (hook_input.tool_input or {}).get("url")
    if not isinstance(url, str) or not url:
        return refuse(MALFORMED.format(tool=WEB_FETCH, what="an address"))
    verdict = policy.judge_url(url)
    if not verdict.refused:
        return ALLOW
    _note(config, hook_input, "web_refused", rule=str(verdict.rule), source=verdict.source)
    text = NOT_OPEN if verdict.rule in list_rules else NOT_READABLE
    return refuse(text.format(tool=WEB_FETCH))


def _search(
    hook_input: InputView,
    config: ConfigView,
    policy: BlockPolicy,
    lists_only: BlockPolicy,
) -> Decision:
    given = dict(hook_input.tool_input or {})
    query = given.get("query")
    if not isinstance(query, str) or not query:
        return refuse(MALFORMED.format(tool=WEB_SEARCH, what="a query"))
    verdict = policy.judge_query(query)
    if verdict.refused:
        _note(config, hook_input, "web_refused", rule=str(verdict.rule), source=verdict.source)
        return refuse(SEARCH_NOT_OPEN)
    allowed, blocked = given.get("allowed_domains"), given.get("blocked_domains")
    if allowed:
        # A search held to named domains: each is judged as an address, and the search is
        # passed as it was asked. The provider takes one of the two lists, never both, so the
        # hosts the lists refuse cannot be added to it; none of the named domains is one.
        named = _strings(allowed)
        if named is None or blocked:
            return refuse(MALFORMED.format(tool=WEB_SEARCH, what="one well-formed domain list"))
        for domain in named:
            found = policy.judge_url(domain if "://" in domain else f"https://{domain}")
            if found.refused:
                _note(config, hook_input, "web_refused", rule=str(found.rule), source=found.source)
                return refuse(SEARCH_NOT_OPEN)
        _note(config, hook_input, "web_search_passed_with_its_own_domains", domains=len(named))
        return ALLOW
    own = [] if blocked is None else _strings(blocked)
    if own is None:
        return refuse(MALFORMED.format(tool=WEB_SEARCH, what="one well-formed domain list"))
    # The provider is told every host a list refuses whole, beside what the session itself
    # leaves out. Never the run's own endpoints: a search provider is not told where a run's
    # model traffic goes.
    given.pop("allowed_domains", None)
    given["blocked_domains"] = sorted({*own, *lists_only.blocked_domains()})
    return Decision(allow=True, updated_input=given)


def pre_tool_use(hook_input: InputView, config: ConfigView) -> Decision:
    """Judge a web call; say nothing of any other tool."""
    tool = hook_input.tool_name or ""
    if tool not in (WEB_FETCH, WEB_SEARCH):
        return ALLOW
    web = config.web
    if web is None:
        return refuse(NO_RULES.format(tool=tool))
    why = environment_refusal(web, os.environ)
    if why is not None:
        _note(config, hook_input, "web_not_through_the_proxy", why=why)
        return refuse(NOT_THROUGH_THE_PROXY.format(tool=tool))
    try:
        from physgate.web.blocklist import LIST_RULES  # noqa: PLC0415 - only a web call pays

        policy, lists_only = load_policies(web)
    except Exception as exc:  # noqa: BLE001 - an unread list is a refusal that names nothing of it
        _note(config, hook_input, "web_lists_unread", error=type(exc).__name__)
        return refuse(NOT_CHECKED.format(tool=tool))
    if tool == WEB_FETCH:
        return _fetch(hook_input, config, policy, LIST_RULES)
    return _search(hook_input, config, policy, lists_only)


HOOK = HookSpec("web", {"PreToolUse": pre_tool_use})
