"""A URL has one normal form, whatever way it was written.

The hook, the proxy and the audit compare normal forms: a fetched URL against a cited one, a
request inside a tunnel against the URL the tool was given. Two spellings of one address must
give one text, and two addresses must not.
"""

from __future__ import annotations

import pytest
from web_block_rows import ENCODED_HOST

from physgate.web.blocklist import UnreadableError, normalise_host, normalise_path, normalise_url

#: (the normal form, every spelling that must give it)
SAME: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "https://example.com/",
        (
            "https://example.com",
            "https://example.com/",
            "HTTPS://EXAMPLE.COM/",
            "https://example.com./",
            "https://example.com:443/",
            "https://example.com:/",
            "https://example.com/#top",
            "https://example.com?",
            "https://ex%61mple.com/",
            "https://example.com/.",
            "https://example.com/a/..",
            "https://example.com//",
        ),
    ),
    (
        "http://example.com/",
        ("http://example.com", "http://example.com:80/", "HTTP://Example.Com./"),
    ),
    (
        "https://example.com:8443/",
        ("https://example.com:8443", "https://EXAMPLE.com:8443/", "https://example.com:08443/"),
    ),
    ("http://example.com:443/", ("http://example.com:443",)),
    (
        "https://example.com/a/c/d/e/",
        (
            "https://example.com/a/b/../c//d/./e/",
            "https://example.com/a/b/%2e%2e/c/d/e/",
            "https://example.com/a/c/d/e/.",
            "https://example.com/../../a/c/d/e/x/..",
            "https://example.com/%61/c/d/e/",
        ),
    ),
    (
        "https://example.com/My%20File~v1.pdf",
        ("https://example.com/My%20File%7Ev1.pdf", "https://example.com/My%20File~v%31.pdf"),
    ),
    (
        "https://example.com/caf%C3%A9",
        ("https://example.com/café", "https://example.com/caf%c3%a9"),
    ),
    (
        "https://example.com/s?a=1&b=2&c=%3D",
        (
            "https://example.com/s?c=%3d&a=1&b=2",
            "https://example.com/s?b=2&&a=1&c=%3D&",
            "https://example.com/s?%61=1&b=2&c=%3D#frag",
        ),
    ),
    (
        f"https://{ENCODED_HOST}/",
        (
            "https://bücher.example/",
            "https://BüCHER.EXAMPLE./",
            "https://xn--bcher-kva.example",
            "https://XN--BCHER-KVA.example/",
            "https://b%C3%BCcher.example/",
        ),
    ),
)

#: Pairs that are two addresses and must stay two.
DIFFERENT: tuple[tuple[str, str], ...] = (
    ("https://example.com/a", "https://example.com/A"),
    ("https://example.com/a", "https://example.com/a/"),
    ("https://example.com/a", "http://example.com/a"),
    ("https://example.com/", "https://example.com:8443/"),
    ("https://example.com/?a=1", "https://example.com/?a=2"),
    ("https://example.com/?a=1", "https://example.com/"),
    ("https://example.com/a%3Fb", "https://example.com/a?b"),
    ("https://example.com/a+b", "https://example.com/a%20b"),
    ("https://example.com/", "https://www.example.com/"),
    ("https://example.com/", "https://example.org/"),
)


def test_the_tables_are_not_empty() -> None:
    assert sum(len(spellings) for _, spellings in SAME) >= 30
    assert len(DIFFERENT) >= 8


@pytest.mark.parametrize(
    ("normal", "spelling"), [(normal, each) for normal, spellings in SAME for each in spellings]
)
def test_every_spelling_of_one_address_gives_one_text(normal: str, spelling: str) -> None:
    assert normalise_url(spelling).text == normal


@pytest.mark.parametrize("normal", [normal for normal, _ in SAME])
def test_a_normal_form_is_its_own_normal_form(normal: str) -> None:
    assert normalise_url(normal).text == normal


@pytest.mark.parametrize(("one", "other"), DIFFERENT)
def test_two_addresses_stay_two(one: str, other: str) -> None:
    assert normalise_url(one).text != normalise_url(other).text


def test_the_parts_of_a_normal_form_are_each_in_one_form() -> None:
    url = normalise_url("HTTP://WWW.Example.COM.:8080/a/./b/../c?z=1&a=%7e#Frag%20ment")

    assert (url.scheme, url.host, url.port) == ("http", "www.example.com", 8080)
    assert (url.path, url.query, url.fragment) == ("/a/c", "a=~&z=1", "Frag%20ment")
    assert url.text == "http://www.example.com:8080/a/c?a=~&z=1"


@pytest.mark.parametrize(
    ("written", "normal"),
    [
        ("Example.COM", "example.com"),
        ("example.com.", "example.com"),
        ("EX%41MPLE.com", "example.com"),
        ("sub_domain.example.com", "sub_domain.example.com"),
        ("bücher.example", ENCODED_HOST),
        ("école.example", "xn--cole-9oa.example"),
    ],
)
def test_a_host_alone_is_read_as_a_url_s_host_is(written: str, normal: str) -> None:
    try:
        host = normalise_host(written)
    except UnreadableError as refused:
        raise AssertionError(
            f"{written!r} was refused, not read as {normal!r}: {refused}"
        ) from None
    assert host == normal
    assert normalise_url(f"https://{written}/").host == normal


@pytest.mark.parametrize(
    ("written", "normal"),
    [
        ("/", "/"),
        ("", "/"),
        ("/a/b/", "/a/b/"),
        ("/a//b", "/a/b"),
        ("/a/./b", "/a/b"),
        ("/a/b/..", "/a/"),
        ("/a/b/../", "/a/"),
        ("/../..", "/"),
        ("/%7Euser", "/~user"),
        ("/a%3fb", "/a%3Fb"),
        ("/a%20b", "/a%20b"),
        ("/ü", "/%C3%BC"),
    ],
)
def test_a_path_alone_is_read_as_a_url_s_path_is(written: str, normal: str) -> None:
    assert normalise_path(written) == normal
