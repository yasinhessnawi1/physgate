"""Every web call of a researcher leaves one line in its web record, before it is decided.

The research audit matches each web call of the session's stream to one line of the hook's
file in the session's web record, re-judges it with the lists, and refuses the findings of a
session whose record has a hole. So the hook writes the line, in the audit's form, before it
gives its decision: the call's id, its input exactly as asked, sent or refused, and the rule. A
line that cannot be written refuses the call. Lines are numbered without a gap or a repeat
whatever the number of calls judged at once. A refusal the lists do not give is written with
a rule of the hook's own. The web record is a directory the session neither reads nor writes,
named when the session is installed and never made by the hook.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

import pytest
from hook_helpers import SESSION, event
from researcher_rows import (
    ALL_PROXY_NAMES,
    RUN_WHOLE_HOSTS,
    proxy_environment,
    researcher_request,
    web_record,
)

from physgate.hooks import web
from physgate.hooks.config import HookInput, SessionConfig
from physgate.hooks.runtime import ALLOW
from physgate.hooks.settings import build_config, current_installation
from physgate.orchestrator import research_audit
from physgate.orchestrator.research_audit import CallLine


@pytest.fixture
def config(tmp_path: Path) -> SessionConfig:
    return build_config(researcher_request(tmp_path), current_installation())


@pytest.fixture
def through_the_proxy(config: SessionConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ALL_PROXY_NAMES:
        monkeypatch.delenv(name, raising=False)
    assert config.web is not None
    for name, value in proxy_environment(config.web.ca_file, config.web.no_proxy).items():
        monkeypatch.setenv(name, value)


def _call(config: SessionConfig, tool: str, call_id: str = "toolu_001", **given: Any) -> Any:  # noqa: ANN401
    said = event(tool_name=tool, tool_input=given, tool_use_id=call_id)
    return web.pre_tool_use(HookInput.model_validate(said), config)


def _record(config: SessionConfig) -> Path:
    assert config.web is not None
    return Path(config.web.record) / web.CALLS_FILE


def _lines(config: SessionConfig) -> list[CallLine]:
    """Every line of the hook's file, each read as the audit reads it."""
    raw = _record(config).read_bytes()
    assert raw.endswith(b"\n")
    return [CallLine.model_validate_json(text) for text in raw.split(b"\n")[:-1]]


def test_the_file_and_the_form_are_the_ones_the_audit_reads() -> None:
    assert web.CALLS_FILE == research_audit.CALLS_FILE
    assert web.RECORD_VERSION == research_audit.RECORD_VERSION
    assert (web.WEB_FETCH, web.WEB_SEARCH) == (
        research_audit.FETCH_TOOL,
        research_audit.SEARCH_TOOL,
    )


def test_a_fetch_let_through_is_written_as_sent_with_its_input_exactly_as_asked(
    config: SessionConfig, through_the_proxy: None
) -> None:
    url = "https://DOCS.python.org/3/library/socket.html?x=1#part"
    assert _call(config, "WebFetch", url=url, prompt="summarise") == ALLOW
    (line,) = _lines(config)
    assert (line.v, line.seq, line.session) == (1, 0, SESSION)
    assert (line.tool, line.tool_use_id, line.input) == ("WebFetch", "toolu_001", url)
    assert (line.outcome, line.rule, line.entry, line.source) == ("sent", None, "", "")
    assert line.normalised.startswith("https://docs.python.org/3/library/socket.html")
    assert line.blocked_domains == ()


def test_a_listed_fetch_is_written_as_refused_with_the_verdict_the_lists_give(
    config: SessionConfig, through_the_proxy: None
) -> None:
    said = _call(config, "WebFetch", url="https://deep.whole-site-madeup.example/page")
    assert not said.allow
    (line,) = _lines(config)
    assert (line.outcome, line.rule, line.source) == ("refused", "host", "madeup")
    assert line.entry == "whole-site-madeup.example"
    # What the session is told names nothing of the list; the record, which it never reads, does.
    assert "madeup" not in said.reason


def test_a_search_let_through_is_written_with_the_domains_it_was_sent_without(
    config: SessionConfig, through_the_proxy: None
) -> None:
    said = _call(config, "WebSearch", query="servo torque", blocked_domains=["forum.example"])
    assert said.allow and said.updated_input is not None
    (line,) = _lines(config)
    assert (line.tool, line.input, line.outcome, line.rule) == (
        "WebSearch",
        "servo torque",
        "sent",
        None,
    )
    assert list(line.blocked_domains) == said.updated_input["blocked_domains"]
    assert set(RUN_WHOLE_HOSTS) <= set(line.blocked_domains)


def test_a_search_held_to_open_domains_is_written_as_sent_and_told_nothing_more(
    config: SessionConfig, through_the_proxy: None
) -> None:
    assert _call(config, "WebSearch", query="servo torque", allowed_domains=["docs.python.org"])
    (line,) = _lines(config)
    assert (line.outcome, line.blocked_domains) == ("sent", ())


def test_a_search_the_lists_refuse_is_written_with_the_term_rule(
    config: SessionConfig, through_the_proxy: None
) -> None:
    assert not _call(config, "WebSearch", query="MadeUpSuite results").allow
    (line,) = _lines(config)
    assert (line.outcome, line.rule, line.source) == ("refused", "term", "madeup")


@pytest.mark.parametrize(
    ("tool", "given", "rule"),
    [
        ("WebFetch", {"prompt": "no address"}, web.RULE_MALFORMED),
        ("WebSearch", {"query": ""}, web.RULE_MALFORMED),
        (
            "WebSearch",
            {"query": "q", "allowed_domains": ["a.example"], "blocked_domains": ["b"]},
            web.RULE_MALFORMED,
        ),
        (
            "WebSearch",
            {"query": "q", "allowed_domains": ["lab-madeup.example"]},
            web.RULE_HELD_DOMAIN,
        ),
    ],
)
def test_a_refusal_the_lists_do_not_give_is_written_with_the_hook_s_own_rule(
    config: SessionConfig, through_the_proxy: None, tool: str, given: dict[str, Any], rule: str
) -> None:
    assert not _call(config, tool, **given).allow
    (line,) = _lines(config)
    assert (line.outcome, line.rule, line.entry, line.source) == ("refused", rule, "", "")


def test_a_call_not_sent_through_the_proxy_is_written_with_the_hook_s_own_rule(
    config: SessionConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ALL_PROXY_NAMES:
        monkeypatch.delenv(name, raising=False)
    assert not _call(config, "WebFetch", url="https://docs.python.org/3/").allow
    (line,) = _lines(config)
    assert (line.outcome, line.rule) == ("refused", web.RULE_NOT_THROUGH_THE_PROXY)


def test_a_call_whose_lists_cannot_be_read_is_written_with_the_hook_s_own_rule(
    config: SessionConfig, through_the_proxy: None, tmp_path: Path
) -> None:
    (tmp_path / "private" / "run_list.toml").unlink()
    assert not _call(config, "WebSearch", query="servo torque").allow
    (line,) = _lines(config)
    assert (line.outcome, line.rule) == ("refused", web.RULE_LISTS_UNREAD)


def test_lines_are_numbered_in_the_order_they_were_written(
    config: SessionConfig, through_the_proxy: None
) -> None:
    _call(config, "WebFetch", "toolu_a", url="https://docs.python.org/3/")
    _call(config, "WebFetch", "toolu_b", url="https://whole-site-madeup.example/")
    _call(config, "WebSearch", "toolu_c", query="servo torque")
    lines = _lines(config)
    assert [(line.seq, line.tool_use_id) for line in lines] == [
        (0, "toolu_a"),
        (1, "toolu_b"),
        (2, "toolu_c"),
    ]


def test_calls_judged_at_once_leave_lines_without_a_gap_or_a_repeat(
    config: SessionConfig, through_the_proxy: None
) -> None:
    ids = [f"toolu_{n:03d}" for n in range(40)]
    gate = threading.Barrier(len(ids))

    def one(call_id: str) -> None:
        gate.wait()
        _call(config, "WebFetch", call_id, url=f"https://docs.python.org/3/{call_id}")

    threads = [threading.Thread(target=one, args=(call_id,)) for call_id in ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    lines = _lines(config)
    assert [line.seq for line in lines] == list(range(len(ids)))
    assert sorted(line.tool_use_id for line in lines) == ids


def test_another_tool_leaves_no_line(config: SessionConfig, through_the_proxy: None) -> None:
    assert _call(config, "Read", file_path="/given/spec.md") == ALLOW
    assert not _record(config).exists()


def test_a_call_without_its_id_is_refused_and_leaves_no_line(
    config: SessionConfig, through_the_proxy: None
) -> None:
    said = web.pre_tool_use(
        HookInput.model_validate(
            event(tool_name="WebFetch", tool_input={"url": "https://a.example/"})
        ),
        config,
    )
    assert not said.allow
    assert said.reason == web.NOT_RECORDED.format(tool="WebFetch")
    assert not _record(config).exists()


def _unusable(config: SessionConfig, how: str, tmp_path: Path) -> None:
    record = Path(config.web.record) if config.web is not None else tmp_path
    if how == "the directory is gone":
        record.rmdir()
    elif how == "the directory is a link":
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        record.rmdir()
        record.symlink_to(elsewhere)
    elif how == "the file is a link":
        target = tmp_path / "elsewhere.jsonl"
        target.write_bytes(b"")
        (record / web.CALLS_FILE).symlink_to(target)
    elif how == "the file has a second name":
        target = tmp_path / "elsewhere.jsonl"
        target.write_bytes(b"")
        os.link(target, record / web.CALLS_FILE)
    elif how == "the last line is unended":
        (record / web.CALLS_FILE).write_bytes(b'{"v": 1, "seq": 0')
    elif how == "the file is a directory":
        (record / web.CALLS_FILE).mkdir()


@pytest.mark.parametrize(
    "how",
    [
        "the directory is gone",
        "the directory is a link",
        "the file is a link",
        "the file has a second name",
        "the last line is unended",
        "the file is a directory",
    ],
)
@pytest.mark.parametrize(
    "url", ["https://docs.python.org/3/", "https://whole-site-madeup.example/"]
)
def test_a_call_whose_line_cannot_be_written_is_refused(
    config: SessionConfig, through_the_proxy: None, tmp_path: Path, how: str, url: str
) -> None:
    _unusable(config, how, tmp_path)
    said = _call(config, "WebFetch", url=url)
    assert not said.allow
    assert said.reason == web.NOT_RECORDED.format(tool="WebFetch")
    log = (Path(config.state_dir) / "hooks.log.jsonl").read_text().splitlines()
    assert json.loads(log[-1])["decision"] == "web_unrecorded"
    # Nothing was written through a link or after an unended line.
    elsewhere = tmp_path / "elsewhere.jsonl"
    assert not elsewhere.exists() or elsewhere.read_bytes() == b""
    assert not (tmp_path / "elsewhere" / web.CALLS_FILE).exists()


# -- the install ---------------------------------------------------------------------------------


def test_a_researcher_is_installed_only_with_its_web_record(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="web_record"):
        build_config(researcher_request(tmp_path, web_record=None), current_installation())


@pytest.mark.parametrize(
    "where", ["out", "out/records", "given", "given/web", "session/state", "sessions", "."]
)
def test_a_web_record_where_the_session_reads_or_writes_is_refused(
    tmp_path: Path, where: str
) -> None:
    record = tmp_path / where
    record.mkdir(parents=True, exist_ok=True)
    with pytest.raises(ValueError, match="web record lies where the session reads or writes"):
        build_config(researcher_request(tmp_path, web_record=str(record)), current_installation())


@pytest.mark.parametrize("how", ["absent", "a link", "a file"])
def test_a_web_record_that_is_not_a_directory_of_its_own_is_refused(
    tmp_path: Path, how: str
) -> None:
    record = tmp_path / "records" / "other"
    if how == "a link":
        record.symlink_to(web_record(tmp_path))
    elif how == "a file":
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text("x")
    with pytest.raises(ValueError, match="not a directory of its own"):
        build_config(researcher_request(tmp_path, web_record=str(record)), current_installation())


def test_the_web_record_is_named_in_the_researcher_s_configuration(tmp_path: Path) -> None:
    config = build_config(researcher_request(tmp_path), current_installation())
    assert config.web is not None
    assert config.web.record == str(web_record(tmp_path))


def test_no_other_profile_is_given_a_web_record(tmp_path: Path) -> None:
    fields = {
        "profile": "reviewer",
        "web_proxy": None,
        "web_ca_file": None,
        "web_endpoint": None,
        "web_block_lists": (),
    }
    with pytest.raises(ValueError, match="web_record"):
        build_config(researcher_request(tmp_path, **fields), current_installation())
