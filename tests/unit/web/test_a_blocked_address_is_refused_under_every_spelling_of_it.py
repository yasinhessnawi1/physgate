"""A blocked address is refused under every spelling of it, by the entry that blocks it.

One table: each row is a way of writing an address a list blocks, with the rule and the entry
that must refuse it. Every row names the entry, never only "refused", so a spelling one guard
lets through and a later guard happens to catch is still a red row. Beside the table, the
addresses that only look like a blocked one and must stay open, so a rule that refuses too
much is as red as one that refuses too little.
"""

from __future__ import annotations

import pytest
from web_block_rows import ENCODED_HOST, policy

from physgate.web.blocklist import Rule

OWNER = "github.com/yasinhessnawi1"
PAPER = "preprints.example/abs/0000.11111"

#: (what the spelling varies, the URL, the rule, the entry, the list)
SPELLINGS: tuple[tuple[str, str, Rule, str, str], ...] = (
    ("as listed", "https://github.com/yasinhessnawi1/physgate", Rule.PREFIX, OWNER, "operator"),
    ("host in capitals", "https://GITHUB.COM/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("path in capitals", "https://github.com/YasinHessnawi1/x", Rule.PREFIX, OWNER, "operator"),
    ("scheme in capitals", "HTTPS://github.com/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("plain http", "http://github.com/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("a trailing dot", "https://github.com./yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("the default port", "https://github.com:443/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("another port", "https://github.com:8443/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("an empty port", "https://github.com:/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("a name beneath", "https://www.github.com/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("an escaped host", "https://gith%75b.com/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("an escaped capital", "https://%47ithub.com/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("an escaped letter", "https://github.com/%79asinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("an escaped digit", "https://github.com/yasinhessnawi%31", Rule.PREFIX, OWNER, "operator"),
    ("two dots", "https://github.com/a/../yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("one dot", "https://github.com/./yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("escaped dots", "https://github.com/a/%2e%2e/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    (
        "a half-escaped dot",
        "https://github.com/a/.%2E/yasinhessnawi1",
        Rule.PREFIX,
        OWNER,
        "operator",
    ),
    ("a doubled slash", "https://github.com//yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("in the query", "https://github.com/search?q=yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    (
        "escaped twice there",
        "https://github.com/s?q=%2579asinhessnawi1",
        Rule.PREFIX,
        OWNER,
        "operator",
    ),
    ("in the fragment", "https://github.com/#/yasinhessnawi1", Rule.PREFIX, OWNER, "operator"),
    ("a longer name", "https://github.com/yasinhessnawi1-other", Rule.PREFIX, OWNER, "operator"),
    (
        "the raw host",
        "https://raw.githubusercontent.com/yasinhessnawi1/physgate/master/README.md",
        Rule.PREFIX,
        "raw.githubusercontent.com/yasinhessnawi1",
        "operator",
    ),
    (
        "the archive host",
        "https://codeload.github.com/yasinhessnawi1/physgate/zip/master",
        Rule.PREFIX,
        OWNER,
        "operator",
    ),
    (
        "the API, by repository",
        "https://api.github.com/repos/yasinhessnawi1/physgate/contents",
        Rule.PREFIX,
        "api.github.com/repos/yasinhessnawi1",
        "operator",
    ),
    (
        "the API, by user",
        "https://api.github.com/users/yasinhessnawi1/repos",
        Rule.PREFIX,
        "api.github.com/users/yasinhessnawi1",
        "operator",
    ),
    ("a gist", "https://gist.github.com/yasinhessnawi1/abc", Rule.PREFIX, OWNER, "operator"),
    ("a fork", "https://github.com/someone/physgate", Rule.NAME, "github.com physgate", "operator"),
    (
        "a fork, cloned",
        "https://github.com/someone/PhysGate.git",
        Rule.NAME,
        "github.com physgate",
        "operator",
    ),
    (
        "a fork, by the API",
        "https://api.github.com/repos/someone/physgate",
        Rule.NAME,
        "github.com physgate",
        "operator",
    ),
    (
        "a fork, searched for",
        "https://github.com/search?q=physgate",
        Rule.NAME,
        "github.com physgate",
        "operator",
    ),
    (
        "the media host",
        "https://media.githubusercontent.com/media/yasinhessnawi1/other/master/a.bin",
        Rule.PREFIX,
        "media.githubusercontent.com/media/yasinhessnawi1",
        "operator",
    ),
    (
        "the objects host",
        "https://objects.githubusercontent.com/yasinhessnawi1/x",
        Rule.PREFIX,
        "githubusercontent.com/yasinhessnawi1",
        "operator",
    ),
    (
        "the gists' content host",
        "https://gist.githubusercontent.com/yasinhessnawi1/abc/raw",
        Rule.PREFIX,
        "githubusercontent.com/yasinhessnawi1",
        "operator",
    ),
    (
        "the API, by number",
        "https://api.github.com/repositories/123456/contents/x.py",
        Rule.PREFIX,
        "api.github.com/repositories",
        "operator",
    ),
    (
        "the API, by account number",
        "https://api.github.com/user/123456/repos",
        Rule.PREFIX,
        "api.github.com/user/",
        "operator",
    ),
    (
        "the API, by organisation number",
        "https://api.github.com/organizations/123456/repos",
        Rule.PREFIX,
        "api.github.com/organizations/",
        "operator",
    ),
    (
        "the API, by number, in capitals",
        "https://API.GitHub.com/REPOSITORIES/123456",
        Rule.PREFIX,
        "api.github.com/repositories",
        "operator",
    ),
    (
        "the pages host",
        "https://yasinhessnawi1.github.io/physgate/",
        Rule.HOST,
        "yasinhessnawi1.github.io",
        "operator",
    ),
    (
        "a fork, raw",
        "https://raw.githubusercontent.com/someone/physgate/main/a.py",
        Rule.NAME,
        "githubusercontent.com physgate",
        "operator",
    ),
    (
        "a fork's large file",
        "https://media.githubusercontent.com/media/someone/physgate/main/a.bin",
        Rule.NAME,
        "githubusercontent.com physgate",
        "operator",
    ),
    (
        "a fork's pages",
        "https://someone.github.io/physgate/",
        Rule.NAME,
        "github.io physgate",
        "operator",
    ),
    ("a shortener", "https://bit.ly/3abc", Rule.HOST, "bit.ly", "operator"),
    ("beneath a shortener", "https://go.t.co/x", Rule.HOST, "t.co", "operator"),
    ("the paper", "https://preprints.example/abs/0000.11111", Rule.PREFIX, PAPER, "evaluation"),
    (
        "the paper's version",
        "https://preprints.example/abs/0000.11111v2",
        Rule.PREFIX,
        PAPER,
        "evaluation",
    ),
    (
        "the paper as a file",
        "https://preprints.example/pdf/0000.11111.pdf",
        Rule.PREFIX,
        "preprints.example/pdf/0000.11111",
        "evaluation",
    ),
    (
        "the paper's mirror",
        "https://export.preprints.example/abs/0000.11111",
        Rule.PREFIX,
        PAPER,
        "evaluation",
    ),
    (
        "the other paper",
        "https://www.altpreprints.example/abs/0000.22222",
        Rule.PREFIX,
        "altpreprints.example/abs/0000.22222",
        "evaluation",
    ),
    (
        "the paper's card",
        "https://cards.example/papers/0000.11111",
        Rule.PREFIX,
        "cards.example/papers/0000.11111",
        "evaluation",
    ),
    (
        "the benchmark",
        "https://github.com/ExampleBench/ExampleBench",
        Rule.PREFIX,
        "github.com/examplebench",
        "evaluation",
    ),
    (
        "the benchmark, lower",
        "https://github.com/examplebench",
        Rule.PREFIX,
        "github.com/examplebench",
        "evaluation",
    ),
    ("a host outside ASCII", "https://bücher.example/", Rule.HOST, ENCODED_HOST, "extra"),
    ("the same in capitals", "https://BüCHER.EXAMPLE/", Rule.HOST, ENCODED_HOST, "extra"),
    ("its encoded form", "https://xn--bcher-kva.example/", Rule.HOST, ENCODED_HOST, "extra"),
    ("that in capitals", "https://XN--BCHER-KVA.example/", Rule.HOST, ENCODED_HOST, "extra"),
    ("its escaped form", "https://b%C3%BCcher.example/", Rule.HOST, ENCODED_HOST, "extra"),
    (
        "the model's host",
        "https://api.anthropic.com/v1/messages",
        Rule.ENDPOINT_HOST,
        "api.anthropic.com",
        "run",
    ),
    ("beneath it", "https://x.api.anthropic.com/", Rule.ENDPOINT_HOST, "api.anthropic.com", "run"),
    (
        "the base URL's host",
        "https://gateway.corp.example/other",
        Rule.ENDPOINT_HOST,
        "gateway.corp.example",
        "run",
    ),
    (
        "a name a term holds",
        "https://example.com/MyBenchEvalNotes",
        Rule.TERM,
        "bencheval",
        "evaluation",
    ),
)

#: Addresses that only resemble a blocked one.
OPEN: tuple[str, ...] = (
    "https://github.com/",
    "https://github.com/torvalds/linux",
    "https://github.com.evil.example/yasinhessnawi1",
    "https://notgithub.com/yasinhessnawi1",
    "https://example.com/yasinhessnawi1",
    "https://api.github.com/repos/torvalds/linux",
    "https://api.github.com/users/torvalds",
    "https://api.github.com/user",
    "https://media.githubusercontent.com/media/torvalds/linux/x",
    "https://raw.githubusercontent.com/torvalds/linux/master/README",
    "https://someone.github.io/blog/",
    "https://preprints.example/abs/0000.11112",
    "https://preprints.example/abs/1706.03762",
    "https://bit.ly.example/x",
    "https://notbit.ly/x",
    "https://api.anthropic.com.example/",
    "https://anthropic.com/research",
    "https://example.com/My%20File.pdf",
    "https://www.ti.com/lit/ds/symlink/drv8825.pdf",
    "https://example.com:8443/a?x=1#section",
    "https://fixture.test/page",
    "https://xn--mnchen-3ya.example/",
)


def test_the_tables_are_not_empty() -> None:
    assert len(SPELLINGS) >= 40
    assert len(OPEN) >= 10


@pytest.mark.parametrize(
    ("varies", "url", "rule", "entry", "source"), SPELLINGS, ids=[row[0] for row in SPELLINGS]
)
def test_a_blocked_address_is_refused_by_its_entry_however_it_is_spelled(
    varies: str, url: str, rule: Rule, entry: str, source: str
) -> None:
    verdict = policy().judge_url(url)

    assert verdict.refused, varies
    assert (verdict.rule, verdict.entry, verdict.source) == (rule, entry, source)


@pytest.mark.parametrize("url", OPEN)
def test_an_address_that_only_resembles_a_blocked_one_stays_open(url: str) -> None:
    verdict = policy().judge_url(url)

    assert not verdict.refused, (verdict.rule, verdict.entry)
    assert verdict.normalised != ""


def test_a_redirect_s_target_is_judged_like_any_address() -> None:
    # A hop is a URL: whoever follows a redirect judges the target before the next request.
    first = policy().judge_url("https://example.com/paper")
    target = policy().judge_url("https://github.com/yasinhessnawi1/physgate/blob/master/x.py")

    assert not first.refused
    assert (target.rule, target.entry) == (Rule.PREFIX, OWNER)


@pytest.mark.parametrize(
    ("authority", "rule", "entry"),
    [
        ("bit.ly:443", Rule.HOST, "bit.ly"),
        ("BIT.LY.:443", Rule.HOST, "bit.ly"),
        ("x.bit.ly:8443", Rule.HOST, "bit.ly"),
        ("bücher.example:443", Rule.HOST, ENCODED_HOST),
        ("api.anthropic.com:443", Rule.ENDPOINT_HOST, "api.anthropic.com"),
        ("gateway.corp.example", Rule.ENDPOINT_HOST, "gateway.corp.example"),
    ],
)
def test_a_tunnel_to_a_host_refused_whole_is_refused_before_any_path_is_known(
    authority: str, rule: Rule, entry: str
) -> None:
    verdict = policy().judge_authority(authority)

    assert (verdict.rule, verdict.entry) == (rule, entry)


def test_a_tunnel_to_a_host_blocked_only_by_path_opens_and_its_requests_are_judged() -> None:
    assert not policy().judge_authority("github.com:443").refused
    assert policy().judge_authority("github.com:443").normalised == "github.com:443"
    assert policy().judge_url("https://github.com/yasinhessnawi1").rule is Rule.PREFIX


def test_the_hosts_a_search_is_told_to_leave_out_are_those_refused_whole() -> None:
    domains = policy().blocked_domains()

    assert domains == tuple(sorted(domains))
    assert {"bit.ly", "t.co", "s.id", ENCODED_HOST, "api.anthropic.com"} <= set(domains)
    assert "yasinhessnawi1.github.io" in domains
    assert "gateway.corp.example" in domains
    # A host blocked by path only cannot be told to a provider's domain filter.
    assert "github.com" not in domains
    assert "web.archive.org" not in domains
