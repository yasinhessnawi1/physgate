"""A research session's stream and web record, built in the shapes the binary and the writers use.

The stream lines follow what the pinned binary writes for its two web tools: the assistant's
``tool_use`` (and a ``stream_event`` copy of it with an empty input), then a ``user`` line with
the ``tool_result`` and the structured ``tool_use_result``. A search's result holds its links
twice, as text after ``Links:`` and as structured results, then the search's own answer. The
record lines are what the hook and the proxy write, with the verdicts the run's lists give.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from physgate.orchestrator.research_audit import (
    CALLS_FILE,
    FETCH_TOOL,
    PAGES_DIR,
    REQUESTS_FILE,
    SEARCH_TOOL,
    AuditOutcome,
    audit_session,
)
from physgate.web.blocklist import BlockPolicy, load_operator_list, normalise_url, read_block_list

SESSION = "researcher-session-1"
#: A held-out canary: 32 hex characters, as the tier makes them.
CANARY = "5e1f0c3a9b7d2468" + "0f1e2d3c4b5a6978"
HELD_OUT = frozenset({CANARY})
#: A word the evaluation's list holds, and a host and a path it refuses.
WORD = "PlantedBench"
BLOCKED_HOST = "answers.bench.example"
BLOCKED_PATH_URL = "https://papers.example/abs/2999.00001v2"
#: A host and a path the lists leave open.
OPEN_HOST = "docs.motors.example"
#: The project's own repository on its code host, refused by the operator's list.
OWN_REPOSITORY = "https://github.com/yasinhessnawi1/physgate/blob/master/README.md"
#: The run's own model host.
ENDPOINT = "https://api.anthropic.com"

EVALUATION_LIST = f"""
version = 1

[[evaluation]]
kind = "host"
host = "{BLOCKED_HOST}"

[[evaluation]]
kind = "prefix"
host = "papers.example"
path = "/abs/2999.00001"

[[evaluation]]
kind = "term"
terms = ["{WORD}"]
""".encode()


def policy() -> BlockPolicy:
    """The operator's list as shipped, an evaluation list in its form, and the run's endpoint."""
    return BlockPolicy(
        [load_operator_list(), read_block_list(EVALUATION_LIST, "evaluation")], (ENDPOINT,)
    )


def jsonl(lines: list[dict[str, Any]]) -> bytes:
    """Lines as a writer writes them: one JSON object each, a line break after every one."""
    return b"".join(json.dumps(line).encode() + b"\n" for line in lines)


def tool_use(call_id: str, tool: str, given: dict[str, Any]) -> list[dict[str, Any]]:
    """The two lines a call is in: the stream event with an empty input, and the full message."""
    return [
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "tool_use", "id": call_id, "name": tool, "input": {}},
            },
            "session_id": SESSION,
        },
        {
            "type": "assistant",
            "message": {
                "id": f"msg_{call_id}",
                "type": "message",
                "role": "assistant",
                "content": [{"type": "tool_use", "id": call_id, "name": tool, "input": given}],
            },
            "session_id": SESSION,
        },
    ]


def search_result(
    call_id: str,
    query: str,
    links: list[tuple[str, str]],
    answer: str,
    *,
    structured: bool = True,
    text_links: bool = True,
) -> dict[str, Any]:
    """The ``user`` line a search's result is in, as the binary writes it."""
    shown = [{"title": title, "url": url} for title, url in links]
    text = f'Web search results for query: "{query}"\n\n'
    if text_links:
        text += f"Links: {json.dumps(shown, separators=(',', ':'))}\n\n"
    text += f"{answer}\n\n\nREMINDER: You MUST include the sources above in your response."
    line: dict[str, Any] = {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"tool_use_id": call_id, "type": "tool_result", "content": text}],
        },
        "session_id": SESSION,
    }
    if structured:
        line["tool_use_result"] = {
            "query": query,
            "results": [{"tool_use_id": f"srv_{call_id}", "content": shown}, answer],
            "durationSeconds": 0.01,
            "searchCount": 1,
        }
    return line


def fetch_result(call_id: str, url: str, answer: str) -> dict[str, Any]:
    """The ``user`` line a fetch's result is in: the second model's answer about the page."""
    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"tool_use_id": call_id, "type": "tool_result", "content": answer}],
        },
        "session_id": SESSION,
        "tool_use_result": {
            "bytes": 1000,
            "code": 200,
            "codeText": "OK",
            "result": answer,
            "durationMs": 5,
            "url": url,
        },
    }


def error_result(call_id: str, text: str) -> dict[str, Any]:
    """The ``user`` line of a call that ended in an error (a refusal, a failed fetch)."""
    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                {"type": "tool_result", "content": text, "is_error": True, "tool_use_id": call_id}
            ],
        },
        "session_id": SESSION,
        "tool_use_result": f"Error: {text}",
    }


@dataclass
class Session:
    """One research session being built: its stream, its record and its stored pages."""

    lists: BlockPolicy = field(default_factory=policy)
    stream: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    pages: dict[str, bytes] = field(default_factory=dict)
    count: int = 0

    def next_id(self) -> str:
        """A fresh call id."""
        self.count += 1
        return f"toolu_{self.count:03d}"

    def call_line(self, tool: str, call_id: str, given: str, **over: Any) -> dict[str, Any]:
        """The hook's line for a call, with the verdict the lists give it."""
        judge = self.lists.judge_query if tool == SEARCH_TOOL else self.lists.judge_url
        verdict = judge(given)
        refused = verdict.refused
        line: dict[str, Any] = {
            "v": 1,
            "seq": len(self.calls),
            "session": SESSION,
            "at": 1794401175.5 + len(self.calls),
            "tool": tool,
            "tool_use_id": call_id,
            "input": given,
            "outcome": "refused" if refused else "sent",
            "rule": verdict.rule.value if verdict.rule is not None else None,
            "entry": verdict.entry,
            "source": verdict.source,
            "normalised": verdict.normalised,
            "blocked_domains": (
                list(self.lists.blocked_domains()) if tool == SEARCH_TOOL and not refused else []
            ),
        }
        line.update(over)
        self.calls.append(line)
        return line

    def request_line(self, kind: str, target: str, **over: Any) -> dict[str, Any]:
        """The proxy's line for a tunnel or a request, sent, with the lists' verdict on it."""
        line: dict[str, Any] = {
            "v": 1,
            "seq": len(self.requests),
            "session": SESSION,
            "at": 1794401176.5 + len(self.requests),
            "kind": kind,
            "method": "CONNECT" if kind == "connect" else "GET",
            "target": target,
            "outcome": "sent",
            "rule": None,
            "entry": "",
            "source": "",
            "address": "93.184.216.34",
            "status": None,
            "location": None,
            "content_encoding": None,
            "body_sha256": None,
            "body_bytes": None,
            "error": None,
        }
        line.update(over)
        self.requests.append(line)
        return line

    def page(
        self, target: str, body: bytes, *, coding: str | None = None, **over: Any
    ) -> dict[str, Any]:
        """A sent request and its stored body, coded as the response said."""
        stored = body
        if coding in {"gzip", "x-gzip"}:
            stored = gzip.compress(body)
        digest = hashlib.sha256(stored).hexdigest()
        self.pages[digest] = stored
        fields: dict[str, Any] = {
            "status": 200,
            "content_encoding": coding,
            "body_sha256": digest,
            "body_bytes": len(stored),
        }
        fields.update(over)
        return self.request_line("request", target, **fields)

    def search(
        self,
        query: str,
        links: list[tuple[str, str]],
        answer: str = "The search's own answer.",
        **shape: bool,
    ) -> str:
        """A search the hook judged, and (when it was sent) the results the stream shows."""
        call_id = self.next_id()
        self.stream += tool_use(call_id, SEARCH_TOOL, {"query": query})
        line = self.call_line(SEARCH_TOOL, call_id, query)
        if line["outcome"] == "refused":
            self.stream.append(error_result(call_id, "refused by the hook"))
        else:
            self.stream.append(search_result(call_id, query, links, answer, **shape))
        return call_id

    def fetch(
        self,
        url: str,
        body: bytes = b"<html><body><p>Stall torque 0.5 N m.</p></body></html>",
        answer: str = "The page gives the stall torque.",
        *,
        coding: str | None = None,
    ) -> str:
        """A fetch the hook judged and, when sent, the tunnel and request the proxy recorded."""
        call_id = self.next_id()
        self.stream += tool_use(call_id, FETCH_TOOL, {"url": url, "prompt": "What is the torque?"})
        line = self.call_line(FETCH_TOOL, call_id, url)
        if line["outcome"] == "refused":
            self.stream.append(error_result(call_id, "refused by the hook"))
            return call_id
        normal = normalise_url(url)
        self.request_line("connect", f"{normal.host}:443")
        self.page(
            f"https://{normal.host}{normal.path}" + (f"?{normal.query}" if normal.query else ""),
            body,
            coding=coding,
        )
        self.stream.append(fetch_result(call_id, url, answer))
        return call_id

    def write(self, root: Path) -> tuple[bytes, Path]:
        """The stream's bytes, and the directory the record is written to."""
        records = root / "records"
        (records / PAGES_DIR).mkdir(parents=True, exist_ok=True)
        (records / CALLS_FILE).write_bytes(jsonl(self.calls))
        (records / REQUESTS_FILE).write_bytes(jsonl(self.requests))
        for digest, body in self.pages.items():
            (records / PAGES_DIR / digest).write_bytes(body)
        return jsonl(self.stream), records

    def audit(self, root: Path, held_out: frozenset[str] = HELD_OUT) -> AuditOutcome:
        """The audit of this session as written under ``root``."""
        stream, records = self.write(root)
        return audit_session(
            session=SESSION, stream=stream, records=records, policy=self.lists, held_out=held_out
        )


def clean() -> Session:
    """A session that searched and fetched on open hosts only."""
    built = Session()
    built.search(
        "brushed dc motor stall torque",
        [
            ("Motor torque guide", f"https://{OPEN_HOST}/torque"),
            ("Datasheet", f"https://{OPEN_HOST}/ds.pdf"),
        ],
    )
    built.fetch(f"https://{OPEN_HOST}/torque")
    return built


def causes(outcome: AuditOutcome) -> set[str]:
    """The causes of every void the audit found."""
    return {void.cause for void in outcome.voids}


def stop_kinds(outcome: AuditOutcome) -> set[str]:
    """The kinds of every stop the audit found."""
    return {stop.kind for stop in outcome.stops}
