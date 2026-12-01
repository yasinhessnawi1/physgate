"""A wrapper is judged by what it carries: an archived copy of a blocked page is the blocked page.

An archive, a code viewer or a CDN over a repository serves someone else's content under its own
host, so a deny list by host is walked around through it. A wrapper's URL is refused when what it
carries would be refused if fetched directly: a URL written out (escaped or not, in the path, the
query or the fragment), a host and path without a scheme, or a repository path alone.
"""

from __future__ import annotations

import pytest
from web_block_rows import policy

from physgate.web.blocklist import MAX_CARRIED, Rule

OWNER = "prefix: github.com/yasinhessnawi1"
FORK = "name: github.com physgate"

CARRIED: tuple[tuple[str, str, str], ...] = (
    (
        "https://web.archive.org/web/2024/https://github.com/yasinhessnawi1/physgate",
        OWNER,
        "operator",
    ),
    ("https://web.archive.org/web/2024*/github.com/yasinhessnawi1*", OWNER, "operator"),
    ("https://web.archive.org/web/2024/HTTPS://GITHUB.COM/YasinHessnawi1", OWNER, "operator"),
    (
        "https://web.archive.org/web/2024/http://github.com:80/a/../yasinhessnawi1",
        OWNER,
        "operator",
    ),
    ("https://archive.org/wayback/available?url=github.com/yasinhessnawi1", OWNER, "operator"),
    ("https://archive.ph/?run=1&url=https%3A%2F%2Fgithub.com%2Fyasinhessnawi1", OWNER, "operator"),
    (
        "https://archive.ph/?url=https%253A%252F%252Fgithub.com%252Fyasinhessnawi1",
        OWNER,
        "operator",
    ),
    ("https://archive.today/newest/https://github.com/someone/physgate", FORK, "operator"),
    ("https://gitpod.io/#https://github.com/yasinhessnawi1/physgate", OWNER, "operator"),
    ("https://sourcegraph.com/github.com/yasinhessnawi1/physgate/-/blob/x.py", OWNER, "operator"),
    ("https://github1s.com/yasinhessnawi1/physgate", OWNER, "operator"),
    ("https://github.dev/yasinhessnawi1/physgate", OWNER, "operator"),
    ("https://deepwiki.com/yasinhessnawi1/physgate", OWNER, "operator"),
    ("https://raw.githack.com/yasinhessnawi1/physgate/master/README.md", OWNER, "operator"),
    ("https://cdn.jsdelivr.net/gh/yasinhessnawi1/physgate@master/README.md", OWNER, "operator"),
    ("https://cdn.jsdelivr.net/gh/someone/physgate@main/x.py", FORK, "operator"),
    ("https://cdn.jsdelivr.net/gh/someone/PhysGate.git", FORK, "operator"),
    ("https://sub.web.archive.org/web/2024/https://github.com/yasinhessnawi1", OWNER, "operator"),
    ("https://fastly.jsdelivr.net/gh/yasinhessnawi1/physgate@main/a.py", OWNER, "operator"),
    ("https://rawcdn.githack.com/yasinhessnawi1/physgate/main/a.py", OWNER, "operator"),
    ("https://raw.githack.com/yasinhessnawi1/physgate/main/a.py", OWNER, "operator"),
    ("https://cdn.statically.io/gh/yasinhessnawi1/physgate/main/a.py", OWNER, "operator"),
    ("https://cdn.statically.io/gh/someone/physgate/main/a.py", FORK, "operator"),
    (
        "https://web.archive.org/web/2024/https://preprints.example/abs/0000.11111v3",
        "prefix: preprints.example/abs/0000.11111",
        "evaluation",
    ),
    (
        "https://deepwiki.com/ExampleBench/ExampleBench",
        "prefix: github.com/examplebench",
        "evaluation",
    ),
    ("https://web.archive.org/web/2024/https://bit.ly/3abc", "host: bit.ly", "operator"),
    ("https://web.archive.org/web/2024/bit.ly/3abc", "host: bit.ly", "operator"),
    (
        "https://web.archive.org/web/2024/https://api.anthropic.com/v1/models",
        "endpoint_host: api.anthropic.com",
        "run",
    ),
    (
        "https://web.archive.org/web/1/https://archive.ph/2/https://github.com/yasinhessnawi1",
        "wraps: archive.ph: prefix: github.com/yasinhessnawi1",
        "operator",
    ),
    (
        "https://web.archive.org/web/2024/http://127.0.0.1:8080/admin",
        "ip_literal: the host is an address, and only names are fetched",
        "operator",
    ),
    (
        "https://web.archive.org/web/2024/https://user@example.com/",
        "userinfo: the address names a user before the host",
        "operator",
    ),
    (
        "https://mirror.example/fetch?u=https://github.com/yasinhessnawi1",
        OWNER,
        "operator",
    ),
)

OPEN: tuple[str, ...] = (
    "https://web.archive.org/web/2024/https://example.com/page",
    "https://web.archive.org/web/2024/https://www.ti.com/lit/ds/symlink/drv8825.pdf",
    "https://web.archive.org/web/2024/https://github.com/torvalds/linux",
    "https://archive.org/details/servo-handbook-v1.2",
    "https://github1s.com/torvalds/linux/blob/v6.1/kernel/sched/core.c",
    "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js",
    "https://sourcegraph.com/github.com/torvalds/linux",
    "https://deepwiki.com/",
    "https://fastly.jsdelivr.net/npm/three@0.160.0/build/three.module.js",
    "https://cdn.statically.io/gh/torvalds/linux/master/README",
)


def test_the_tables_are_not_empty() -> None:
    assert len(CARRIED) >= 25
    assert len(OPEN) >= 8


@pytest.mark.parametrize(("url", "carried", "source"), CARRIED)
def test_a_wrapper_that_carries_a_blocked_address_is_refused_by_that_entry(
    url: str, carried: str, source: str
) -> None:
    verdict = policy().judge_url(url)
    wrapper = verdict.normalised.removeprefix("https://").partition("/")[0]

    assert verdict.rule is Rule.WRAPS
    assert verdict.entry.partition(": ")[2] == carried
    assert wrapper.endswith(verdict.entry.partition(": ")[0])
    assert verdict.source == source


@pytest.mark.parametrize("url", OPEN)
def test_a_wrapper_that_carries_an_open_address_stays_open(url: str) -> None:
    verdict = policy().judge_url(url)

    assert not verdict.refused, (verdict.rule, verdict.entry)


def test_the_same_address_carried_by_a_host_that_is_no_wrapper_is_not_judged_as_carried() -> None:
    # Only listed wrappers are read for what they carry; the audit and the scan cover the rest.
    verdict = policy().judge_url("https://example.com/fetch?u=https://example.org/yasinhessnawi1")

    assert not verdict.refused


def test_wrappers_nested_deeper_than_is_read_are_refused() -> None:
    layers = "https://web.archive.org/web/1/" * 4

    verdict = policy().judge_url(layers + "https://example.com/")

    assert verdict.rule is Rule.WRAPS
    assert verdict.entry.endswith("wrapped too deep")
    assert (
        not policy()
        .judge_url("https://web.archive.org/web/1/" * 2 + "https://example.com/")
        .refused
    )


def test_a_wrapper_that_carries_more_addresses_than_are_read_is_refused() -> None:
    many = "/".join(f"https://example{n}.com" for n in range(MAX_CARRIED + 1))
    few = "/".join(f"https://example{n}.com" for n in range(3))

    verdict = policy().judge_url(f"https://web.archive.org/web/{many}")

    assert verdict.rule is Rule.WRAPS
    assert verdict.entry == "web.archive.org: too_long: more carried addresses than are read"
    assert not policy().judge_url(f"https://web.archive.org/web/{few}").refused


def test_a_carried_address_escaped_more_times_than_is_read_is_refused() -> None:
    escaped = "https%3A%2F%2Fexample.com"
    for _ in range(8):
        escaped = escaped.replace("%", "%25")

    verdict = policy().judge_url(f"https://example.com/?u={escaped}")

    assert verdict.rule is Rule.ENCODING_DEPTH
