"""A research session's web record is read whole, in its one form, or it refuses the findings.

Two programs outside the session write the record: the hook one line per web call, the proxy one
line per tunnel and request and every body it relayed. A record that is not exactly that form
(a key too many or too few, a key twice, a line missing or repeated, another session's line, a
value of the wrong kind, a response on a line that had none) is refused whole: a record read in
part is a record with a hole, so the session's findings are not released.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from research_audit_rig import SESSION, causes, clean, jsonl, policy

from physgate.orchestrator.research_audit import (
    CALLS_FILE,
    PAGES_DIR,
    REQUESTS_FILE,
    audit_session,
)


def test_a_clean_session_s_record_is_read_and_its_findings_released(tmp_path: Path) -> None:
    outcome = clean().audit(tmp_path)
    assert outcome.released, outcome.voids
    assert (outcome.calls, outcome.refused_calls, outcome.shown_results) == (2, 0, 2)
    assert (outcome.requests, outcome.refused_requests, outcome.pages) == (2, 0, 1)


def _rewrite(records: Path, name: str, change: Any) -> None:  # noqa: ANN401 - a line edit
    lines = [json.loads(line) for line in (records / name).read_bytes().splitlines()]
    change(lines)
    (records / name).write_bytes(jsonl(lines))


def _audit_after(tmp_path: Path, name: str, change: Any) -> set[str]:  # noqa: ANN401
    built = clean()
    stream, records = built.write(tmp_path)
    _rewrite(records, name, change)
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert not outcome.released
    return causes(outcome)


def _set(index: int, key: str, value: object) -> Any:  # noqa: ANN401 - a line edit
    def change(lines: list[dict[str, Any]]) -> None:
        lines[index][key] = value

    return change


def _drop(index: int, key: str) -> Any:  # noqa: ANN401 - a line edit
    def change(lines: list[dict[str, Any]]) -> None:
        del lines[index][key]

    return change


CALL_EDITS = {
    "a key the form does not have": _set(0, "note", "x"),
    "a key missing": _drop(0, "normalised"),
    "another version": _set(0, "v", 2),
    "a sequence number as text": _set(0, "seq", "0"),
    "a sequence number as a truth value": _set(1, "seq", True),
    "another session's line": _set(1, "session", "another-session"),
    "a tool that is not a web tool": _set(0, "tool", "Bash"),
    "a sent call that names a rule": _set(0, "rule", "host"),
    "a refused call that names none": _set(0, "outcome", "refused"),
    "a fetch that carries search hosts": _set(1, "blocked_domains", ["a.example"]),
    "a negative time": _set(0, "at", -1.0),
}


@pytest.mark.parametrize("edit", sorted(CALL_EDITS))
def test_a_call_line_out_of_its_form_refuses_the_findings(tmp_path: Path, edit: str) -> None:
    assert "record_unreadable" in _audit_after(tmp_path, CALLS_FILE, CALL_EDITS[edit])


REQUEST_EDITS = {
    "a key the form does not have": _set(1, "cookie", "x"),
    "a key missing": _drop(1, "error"),
    "a tunnel with a response": _set(0, "status", 200),
    "a tunnel by another method": _set(0, "method", "GET"),
    "a request by CONNECT": _set(1, "method", "CONNECT"),
    "a sent request with no body digest": _set(1, "body_sha256", None),
    "a body digest that is not one": _set(1, "body_sha256", "zz"),
    "a status out of range": _set(1, "status", 42),
    "a sent line with no address": _set(0, "address", None),
    "a failed line that says nothing": _set(0, "outcome", "failed"),
    "a sent line that says it failed": _set(0, "error", "reset"),
    "another session's line": _set(0, "session", "another-session"),
}


@pytest.mark.parametrize("edit", sorted(REQUEST_EDITS))
def test_a_request_line_out_of_its_form_refuses_the_findings(tmp_path: Path, edit: str) -> None:
    assert "record_unreadable" in _audit_after(tmp_path, REQUESTS_FILE, REQUEST_EDITS[edit])


def _renumber(lines: list[dict[str, Any]]) -> None:
    for index, line in enumerate(lines):
        line["seq"] = index


def test_a_line_removed_from_the_middle_shows_as_a_gap(tmp_path: Path) -> None:
    built = clean()
    built.search("servo gear ratio", [("Gears", "https://gears.example/ratio")])
    stream, records = built.write(tmp_path)
    lines = (records / CALLS_FILE).read_bytes().splitlines(keepends=True)
    (records / CALLS_FILE).write_bytes(lines[0] + lines[2])
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert "record_unreadable" in causes(outcome)


def test_a_repeated_line_refuses_the_findings(tmp_path: Path) -> None:
    def repeat(lines: list[dict[str, Any]]) -> None:
        lines.append(dict(lines[-1]))

    assert "record_unreadable" in _audit_after(tmp_path, REQUESTS_FILE, repeat)


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        (CALLS_FILE, b'{"v":1,"v":1}\n'),
        (CALLS_FILE, b"\xff\xfe\n"),
        (CALLS_FILE, b"[1, 2]\n"),
        (REQUESTS_FILE, b"\n"),
        (REQUESTS_FILE, b"not json\n"),
    ],
    ids=["a key twice", "not UTF-8", "not an object", "a blank line", "not JSON"],
)
def test_a_line_that_is_not_one_object_refuses_the_findings(
    tmp_path: Path, name: str, raw: bytes
) -> None:
    built = clean()
    stream, records = built.write(tmp_path)
    (records / name).write_bytes((records / name).read_bytes() + raw)
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert "record_unreadable" in causes(outcome)


def test_a_line_with_a_key_twice_is_refused_though_its_last_value_fits(tmp_path: Path) -> None:
    built = clean()
    stream, records = built.write(tmp_path)
    lines = (records / CALLS_FILE).read_bytes().splitlines(keepends=True)
    # A decoder keeps the last value: the line would read as the sent call it was.
    lines[1] = lines[1].replace(b'"outcome": "sent"', b'"outcome": "refused", "outcome": "sent"')
    assert b'"outcome": "refused"' in lines[1]
    (records / CALLS_FILE).write_bytes(b"".join(lines))
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert "record_unreadable" in causes(outcome)


def test_a_last_line_without_its_line_break_refuses_the_findings(tmp_path: Path) -> None:
    built = clean()
    stream, records = built.write(tmp_path)
    (records / CALLS_FILE).write_bytes((records / CALLS_FILE).read_bytes().rstrip(b"\n"))
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert "record_unreadable" in causes(outcome)


def test_a_record_file_that_is_a_link_is_not_followed(tmp_path: Path) -> None:
    built = clean()
    stream, records = built.write(tmp_path)
    elsewhere = tmp_path / "elsewhere.jsonl"
    elsewhere.write_bytes((records / CALLS_FILE).read_bytes())
    (records / CALLS_FILE).unlink()
    os.symlink(elsewhere, records / CALLS_FILE)
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert "record_unreadable" in causes(outcome)


def test_a_record_with_no_calls_file_leaves_every_call_unrecorded(tmp_path: Path) -> None:
    built = clean()
    stream, records = built.write(tmp_path)
    (records / CALLS_FILE).unlink()
    outcome = audit_session(
        session=SESSION, stream=stream, records=records, policy=built.lists, held_out=frozenset()
    )
    assert "unrecorded" in causes(outcome)


def test_a_session_with_no_web_call_and_no_record_is_clean(tmp_path: Path) -> None:
    records = tmp_path / "records"
    (records / PAGES_DIR).mkdir(parents=True)

    outcome = audit_session(
        session=SESSION, stream=b"", records=records, policy=policy(), held_out=frozenset()
    )
    assert outcome.released
    assert outcome.calls == 0
