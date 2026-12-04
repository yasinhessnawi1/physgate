"""A block list is read whole or not at all, and the operator's own list holds what it must.

A list read in part is a list with a hole in it, and nobody would see the hole: so an unknown
kind, an unknown key, an entry that lacks what its kind needs, a host this module would refuse
as written, or an empty list each refuse the whole file. The digest a run records is over the
file's bytes, so a changed comment is a changed list.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from web_block_rows import ENCODED_HOST, EVALUATION_LIST_FILE, evaluation_list, extra_list

from physgate.web.blocklist import (
    OPERATOR_LIST_FILE,
    OPERATOR_TABLE,
    BlockListError,
    BlockPolicy,
    Rule,
    load_block_list,
    load_operator_list,
    read_block_list,
)

GOOD = b"""
version = 2

[[mine]]
kind = "host"
hosts = ["Example.COM.", "b\xc3\xbccher.example"]
reason = "two hosts"

[[mine]]
kind = "prefix"
host = "code.example"
paths = ["/Owner/./Repo", "/other%2Downer"]

[[mine]]
kind = "name"
host = "code.example"
repository_name = "Thing.git"

[[mine]]
kind = "wraps"
host = "mirror.example"

[[mine]]
kind = "term"
terms = ["Some_Benchmark", "1234.5678"]
"""


def _with(row: str) -> bytes:
    return f"version = 1\n\n[[mine]]\n{row}\n".encode()


def test_a_list_is_read_with_every_value_in_the_form_it_is_compared_in() -> None:
    held = read_block_list(GOOD, "mine")

    assert (held.name, held.version) == ("mine", 2)
    assert held.digest == hashlib.sha256(GOOD).hexdigest()
    assert [entry.kind for entry in held.entries] == ["host", "prefix", "name", "wraps", "term"]
    assert held.entries[0].hosts == ("example.com", ENCODED_HOST)
    assert held.entries[1].paths == ("/owner/repo", "/other-owner")
    assert held.entries[2].repository_name == "thing"
    assert held.entries[4].terms == ("some benchmark", "1234 5678")


def test_a_list_read_this_way_refuses_what_it_names() -> None:
    held = BlockPolicy([read_block_list(GOOD, "mine")])

    assert held.judge_url("https://EXAMPLE.com/x").rule is Rule.HOST
    assert held.judge_url("https://code.example/OWNER/repo/x").rule is Rule.PREFIX
    assert held.judge_url("https://code.example/Other-Owner").rule is Rule.PREFIX
    assert held.judge_url("https://code.example/someone/thing").rule is Rule.NAME
    assert held.judge_url("https://mirror.example/https://example.com/").rule is Rule.WRAPS
    assert held.judge_query("the some-benchmark tasks").rule is Rule.TERM
    assert held.digests == (("mine", hashlib.sha256(GOOD).hexdigest()),)
    assert not held.judge_url("https://code.example/owner2/else").refused


@pytest.mark.parametrize(
    ("row", "why"),
    [
        ('kind = "domain"\nhost = "example.com"', "an unknown kind"),
        ('kind = "host"\nhost = "example.com"\nnote = "x"', "an unknown key"),
        ('host = "example.com"', "no kind"),
        ('kind = "host"', "a host entry without a host"),
        ('kind = "host"\nhosts = []', "a host entry with no host"),
        ('kind = "host"\nhost = "example.com"\nhosts = ["example.org"]', "both forms of one key"),
        ('kind = "host"\nhost = "example.com"\npath = "/x"', "a host entry with a path"),
        ('kind = "host"\nhosts = "example.com"', "hosts that are no list"),
        ('kind = "prefix"\nhost = "example.com"', "a prefix without a path"),
        ('kind = "prefix"\npath = "/x"', "a prefix without a host"),
        ('kind = "prefix"\nhost = "example.com"\npath = "x"', "a path without its slash"),
        ('kind = "prefix"\nhost = "example.com"\npath = "/"', "a path that is the whole host"),
        ('kind = "prefix"\nhost = "example.com"\npath = "/a/.."', "a path that resolves to it"),
        ('kind = "prefix"\nhost = "example.com"\npath = "/a%2Fb"', "a path with two readings"),
        ('kind = "name"\nhost = "example.com"', "a name entry without the name"),
        ('kind = "name"\nhost = "example.com"\nrepository_name = "a/b"', "a name with a slash"),
        ('kind = "name"\nrepository_name = "thing"', "a name entry without a host"),
        ('kind = "wraps"\nterms = ["abc"]', "a wrapper without a host"),
        ('kind = "term"\nterms = []', "a term entry with no term"),
        ('kind = "term"\nterms = ["ab"]', "a term too short to mean anything"),
        ('kind = "term"\nterms = ["--"]', "a term with no letter in it"),
        ('kind = "term"\nterm = "abc"\nhost = "example.com"', "a term entry with a host"),
        ('kind = "host"\nhost = "127.0.0.1"', "an address as a host"),
        ('kind = "host"\nhost = "localhost"', "a local name as a host"),
        ('kind = "host"\nhost = "user@example.com"', "userinfo in a host"),
        ('kind = "host"\nhost = "example.com:443"', "a port in a host"),
        ('kind = "host"\nhost = "https://example.com"', "a URL as a host"),
        ('kind = "host"\nhost = "ｅxample.com"', "a disguised host"),
        ('kind = "host"\nhost = 7', "a host that is no text"),
        ('kind = "host"\nhost = "example.com"\nreason = 7', "a reason that is no text"),
    ],
)
def test_one_entry_that_cannot_be_read_refuses_the_whole_list(row: str, why: str) -> None:
    with pytest.raises(BlockListError) as raised:
        read_block_list(_with(row), "mine")

    assert raised.value.context["table"] == "mine", why
    assert raised.value.context["where"].startswith("entries"), why


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"", "an empty file"),
        (b"version = 1\n", "no table"),
        (b"version = 1\nmine = []\n", "an empty table"),
        (b'[[mine]]\nkind = "host"\nhost = "example.com"\n', "no version"),
        (b'version = 0\n[[mine]]\nkind = "host"\nhost = "example.com"\n', "version zero"),
        (b'version = "1"\n[[mine]]\nkind = "host"\nhost = "example.com"\n', "a version in quotes"),
        (b'version = true\n[[mine]]\nkind = "host"\nhost = "example.com"\n', "a version of true"),
        (b'version = 1\n[[other]]\nkind = "host"\nhost = "example.com"\n', "another table"),
        (
            b'version = 1\n[[mine]]\nkind = "host"\nhost = "a.example"\n[[other]]\nkind = "host"\n',
            "a second table",
        ),
        (b'version = 1\nextra = 2\n[[mine]]\nkind = "host"\nhost = "a.example"\n', "an extra key"),
        (b'version = 1\nmine = "x"\n', "a table that is text"),
        (b"version = 1\n[[mine]\n", "broken TOML"),
        (
            b'version = 1\n[[mine]]\nkind = "host"\nhost = "\xff.example"\n',
            "bytes that are no text",
        ),
    ],
)
def test_a_file_that_is_no_block_list_is_refused(data: bytes, why: str) -> None:
    with pytest.raises(BlockListError):
        read_block_list(data, "mine")


def test_a_refusal_quotes_nothing_of_the_file(tmp_path: Path) -> None:
    with pytest.raises(BlockListError) as raised:
        read_block_list(_with('kind = "host"\nhost = "secret-host.internal"'), "mine")

    assert "secret-host" not in str(raised.value)
    assert all("secret-host" not in value for value in raised.value.context.values())
    with pytest.raises(BlockListError) as missing:
        load_block_list(tmp_path / "absent.toml", "mine")
    assert str(tmp_path) not in str(missing.value)


def test_a_list_s_digest_is_over_the_bytes_of_its_file(tmp_path: Path) -> None:
    path = tmp_path / "list.toml"
    path.write_bytes(GOOD)
    changed = GOOD + b"# a comment\n"

    assert load_block_list(path, "mine").digest == hashlib.sha256(GOOD).hexdigest()
    assert read_block_list(changed, "mine").digest == hashlib.sha256(changed).hexdigest()
    assert read_block_list(changed, "mine").entries == read_block_list(GOOD, "mine").entries


def test_the_operator_s_list_ships_beside_the_module_and_holds_what_it_must() -> None:
    held = load_operator_list()
    by_kind = {
        kind: [e for e in held.entries if e.kind == kind]
        for kind in ("host", "prefix", "name", "wraps", "term")
    }

    assert OPERATOR_LIST_FILE.parent.name == "web"
    assert (held.name, held.version) == (OPERATOR_TABLE, 1)
    assert held.digest == hashlib.sha256(OPERATOR_LIST_FILE.read_bytes()).hexdigest()
    # the project's own owner on its code host, and on every host that serves the same files
    assert {(host, path) for e in by_kind["prefix"] for host in e.hosts for path in e.paths} == {
        ("github.com", "/yasinhessnawi1"),
        ("raw.githubusercontent.com", "/yasinhessnawi1"),
        ("githubusercontent.com", "/yasinhessnawi1"),
        ("media.githubusercontent.com", "/media/yasinhessnawi1"),
        ("codeload.github.com", "/yasinhessnawi1"),
        ("api.github.com", "/repos/yasinhessnawi1"),
        ("api.github.com", "/users/yasinhessnawi1"),
        ("api.github.com", "/repositories"),
        ("api.github.com", "/user/"),
        ("api.github.com", "/organizations/"),
        ("gist.github.com", "/yasinhessnawi1"),
    }
    assert [(e.hosts, e.repository_name) for e in by_kind["name"]] == [
        (("github.com", "githubusercontent.com", "github.io"), "physgate")
    ]
    refused_whole = {host for e in by_kind["host"] for host in e.hosts}
    assert {"bit.ly", "t.co", "tinyurl.com", "goo.gl", "is.gd", "s.id"} <= refused_whole
    assert "yasinhessnawi1.github.io" in refused_whole
    assert len(refused_whole) == 15
    wrappers = {host for e in by_kind["wraps"] for host in e.hosts}
    assert {
        "web.archive.org",
        "archive.ph",
        "jsdelivr.net",
        "githack.com",
        "statically.io",
    } <= wrappers
    assert len(wrappers) == 12
    assert by_kind["term"] == []
    assert len(held.entries) == 15


def test_the_fixture_in_the_evaluation_s_form_holds_the_papers_and_the_benchmarks() -> None:
    held = evaluation_list()
    paths = {(host, path) for e in held.entries for host in e.hosts for path in e.paths}

    assert held.digest == hashlib.sha256(EVALUATION_LIST_FILE.read_bytes()).hexdigest()
    assert {
        ("preprints.example", "/abs/0000.11111"),
        ("preprints.example", "/pdf/0000.22222"),
    } <= paths
    assert ("github.com", "/examplebench") in paths
    assert {term for e in held.entries for term in e.terms} >= {"bencheval", "0000 22222"}
    assert extra_list().entries[0].hosts == (ENCODED_HOST,)


def test_a_policy_is_built_only_with_endpoints_it_can_read() -> None:
    held = BlockPolicy(
        [],
        [
            "api.anthropic.com",
            "https://Gateway.Example:8443/v1",
            "http://127.0.0.1:8765",
            "http://localhost:1",
        ],
    )

    assert held.blocked_domains() == ("api.anthropic.com", "gateway.example")
    # The loopback endpoint is refused already, by the rule for every address.
    assert held.judge_url("http://127.0.0.1:8765/v1/messages").rule is Rule.IP_LITERAL
    assert held.judge_url("http://localhost:1/").rule is Rule.LOCAL_NAME
    assert held.judge_url("https://gateway.example/").rule is Rule.ENDPOINT_HOST
    for unreadable in (
        "https://user@host.example",
        "ftp://host.example",
        "https://exa mple.com",
        "",
    ):
        with pytest.raises(BlockListError):
            BlockPolicy([], [unreadable])


def test_a_policy_with_no_list_still_refuses_every_spelling_rule() -> None:
    held = BlockPolicy([])

    assert held.digests == ()
    assert held.blocked_domains() == ()
    assert not held.judge_url("https://github.com/yasinhessnawi1").refused
    assert held.judge_url("http://2130706433/").rule is Rule.IP_LITERAL
    assert held.judge_url("https://user@example.com/").rule is Rule.USERINFO
