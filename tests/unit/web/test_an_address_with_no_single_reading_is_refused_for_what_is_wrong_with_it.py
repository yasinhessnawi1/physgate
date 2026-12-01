"""An address with no single reading is refused, and the refusal says what is wrong with it.

The program that makes a request has a URL parser of its own. Wherever it and this module could
read one spelling as two different hosts or paths, the spelling is refused instead of read: a
backslash, userinfo, an invisible character, a host written in look-alike characters, an escaped
slash. And an address is never fetched at all, in any of the ways one can be written: only names
are. Each row names its rule, so a spelling one guard misses and another happens to catch is
still red.
"""

from __future__ import annotations

import pytest
from web_block_rows import policy

from physgate.web.blocklist import MAX_URL_LENGTH, Rule, UnreadableError, normalise_url

REFUSED: tuple[tuple[str, Rule], ...] = (
    # userinfo: the host is what follows the last "@", which is not what a reader sees
    ("https://user@github.com/", Rule.USERINFO),
    ("https://github.com@example.com/", Rule.USERINFO),
    ("https://example.com:secret@github.com/", Rule.USERINFO),
    ("https://@github.com/", Rule.USERINFO),
    # a backslash: a path separator to one parser, a character to another
    ("https://github.com\\@example.com/", Rule.BACKSLASH),
    ("https://example.com\\yasinhessnawi1", Rule.BACKSLASH),
    ("https:\\\\github.com/yasinhessnawi1", Rule.BACKSLASH),
    # spaces, controls and characters nobody sees
    (" https://example.com/", Rule.HIDDEN_CHARACTER),
    ("https://example.com/ ", Rule.HIDDEN_CHARACTER),
    ("https://example.com/a b", Rule.HIDDEN_CHARACTER),
    ("https://exa\tmple.com/", Rule.HIDDEN_CHARACTER),
    ("https://example.com/\nx", Rule.HIDDEN_CHARACTER),
    ("https://example.com/\x00", Rule.HIDDEN_CHARACTER),
    ("https://git­hub.com/yasinhessnawi1", Rule.HIDDEN_CHARACTER),
    ("https://github.com/yasin​hessnawi1", Rule.HIDDEN_CHARACTER),
    ("https://github️.com/", Rule.HIDDEN_CHARACTER),
    ("https://example.com/‮x", Rule.HIDDEN_CHARACTER),
    # schemes
    ("ftp://example.com/", Rule.SCHEME),
    ("file:///etc/passwd", Rule.SCHEME),
    ("javascript:alert(1)", Rule.SCHEME),
    ("data:text/html,x", Rule.SCHEME),
    ("gopher://example.com/", Rule.SCHEME),
    ("//github.com/yasinhessnawi1", Rule.SCHEME),
    ("github.com/yasinhessnawi1", Rule.SCHEME),
    ("", Rule.SCHEME),
    ("ｈttps://example.com/", Rule.SCHEME),
    # a scheme without its two slashes: a parser made for browsers repairs these
    ("https:/github.com/yasinhessnawi1", Rule.AUTHORITY),
    ("https:github.com/yasinhessnawi1", Rule.AUTHORITY),
    ("https:///github.com/yasinhessnawi1", Rule.HOST_SHAPE),
    ("https://", Rule.HOST_SHAPE),
    ("https://?q=1", Rule.HOST_SHAPE),
    # ports
    ("https://example.com:99999/", Rule.PORT),
    ("https://example.com:65536/", Rule.PORT),
    ("https://example.com:8a/", Rule.PORT),
    ("https://example.com:80:80/", Rule.PORT),
    ("https://example.com:４４３/", Rule.PORT),
    ("https://example.com:-1/", Rule.PORT),
    # escapes in the host
    ("https://example.com%/", Rule.HOST_ENCODING),
    ("https://exa%zzmple.com/", Rule.HOST_ENCODING),
    ("https://gith%2575b.com/yasinhessnawi1", Rule.HOST_ENCODING),
    ("https://%ff%fe.com/", Rule.HOST_ENCODING),
    # a host disguised as another
    ("https://ｇｉｔｈｕｂ.com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://ｇithub.com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://github。com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://github．com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://github｡com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://\U0001d420ithub.com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://ⓖithub.com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://bücher.example/", Rule.HOST_DISGUISED),
    ("https://%EF%BD%87ithub.com/yasinhessnawi1", Rule.HOST_DISGUISED),
    ("https://café❤.example/", Rule.HOST_DISGUISED),
    # a capital outside ASCII: the requesting program folds a capital sharp s to "ss"
    ("https://\u1e9e.example/", Rule.HOST_DISGUISED),
    ("https://B\u00dcCHER.example/", Rule.HOST_DISGUISED),
    ("https://stra\u00dfe.example/", Rule.HOST_DISGUISED),
    ("https://\u13a0.example/", Rule.HOST_DISGUISED),
    ("https://xn--zca.example/", Rule.HOST_DISGUISED),
    ("https://xn--abc.com/", Rule.HOST_DISGUISED),
    ("https://xn--.com/", Rule.HOST_SHAPE),
    ("https://xn--github-.com/", Rule.HOST_SHAPE),
    # a host that is no name
    ("https://-a.example/", Rule.HOST_SHAPE),
    ("https://a-.example/", Rule.HOST_SHAPE),
    ("https://a..example/", Rule.HOST_SHAPE),
    ("https://.example.com/", Rule.HOST_SHAPE),
    ("https://example.com../", Rule.HOST_SHAPE),
    ("https://exa%40mple.com/", Rule.HOST_SHAPE),
    ("https://a%2Fb.example/", Rule.HOST_SHAPE),
    ("https://a%3A80.example/", Rule.HOST_SHAPE),
    ("https://exa%20mple.com/", Rule.HOST_SHAPE),
    ("https://exa%00mple.com/", Rule.HOST_SHAPE),
    ("https://" + "a" * 64 + ".example/", Rule.HOST_SHAPE),
    ("https://" + ".".join(["a" * 60] * 5) + "/", Rule.HOST_SHAPE),
    # an address, in every way one is written
    ("http://127.0.0.1/", Rule.IP_LITERAL),
    ("http://127.0.0.1:8080/", Rule.IP_LITERAL),
    ("http://127.0.0.1./", Rule.IP_LITERAL),
    ("http://2130706433/", Rule.IP_LITERAL),
    ("http://017700000001/", Rule.IP_LITERAL),
    ("http://0x7f000001/", Rule.IP_LITERAL),
    ("http://0X7F000001/", Rule.IP_LITERAL),
    ("http://0x7f.0.0.1/", Rule.IP_LITERAL),
    ("http://0177.0.0.1/", Rule.IP_LITERAL),
    ("http://127.1/", Rule.IP_LITERAL),
    ("http://127.0.1/", Rule.IP_LITERAL),
    ("http://0x7f.1/", Rule.IP_LITERAL),
    ("http://0/", Rule.IP_LITERAL),
    ("http://0x/", Rule.IP_LITERAL),
    ("http://1.1.1.1/", Rule.IP_LITERAL),
    ("http://169.254.169.254/latest/meta-data/", Rule.IP_LITERAL),
    ("http://10.0.0.1/", Rule.IP_LITERAL),
    ("http://192.168.1.1/", Rule.IP_LITERAL),
    ("http://%31%32%37.0.0.1/", Rule.IP_LITERAL),
    ("http://example.com.127.0.0.1/", Rule.IP_LITERAL),
    ("http://[::1]/", Rule.IP_LITERAL),
    ("http://[::1]:8080/", Rule.IP_LITERAL),
    ("http://[::ffff:127.0.0.1]/", Rule.IP_LITERAL),
    ("http://[::ffff:7f00:1]/", Rule.IP_LITERAL),
    ("http://[0:0:0:0:0:ffff:7f00:1]/", Rule.IP_LITERAL),
    ("http://[fe80::1%25eth0]/", Rule.IP_LITERAL),
    ("http://[fd00:ec2::254]/", Rule.IP_LITERAL),
    ("http://[2606:4700::1111]/", Rule.IP_LITERAL),
    ("http://[v1.x]/", Rule.IP_LITERAL),
    ("http://１２７.0.0.1/", Rule.HOST_DISGUISED),
    # a name for this machine or its own network
    ("http://localhost/", Rule.LOCAL_NAME),
    ("http://LOCALHOST./", Rule.LOCAL_NAME),
    ("http://localhost:8765/v1/messages", Rule.LOCAL_NAME),
    ("http://app.localhost/", Rule.LOCAL_NAME),
    ("http://metadata.google.internal/computeMetadata/v1/", Rule.LOCAL_NAME),
    ("http://metadata/", Rule.LOCAL_NAME),
    ("http://instance-data/latest/", Rule.LOCAL_NAME),
    ("http://printer.local/", Rule.LOCAL_NAME),
    ("http://router.home.arpa/", Rule.LOCAL_NAME),
    ("http://host.localdomain/", Rule.LOCAL_NAME),
    ("http://intranet/", Rule.LOCAL_NAME),
    # escapes in the path
    ("https://example.com/%zz", Rule.PATH_ENCODING),
    ("https://example.com/100%", Rule.PATH_ENCODING),
    ("https://example.com/a%2", Rule.PATH_ENCODING),
    ("https://github.com/a%2F..%2Fyasinhessnawi1", Rule.PATH_AMBIGUOUS),
    ("https://github.com/%2fyasinhessnawi1", Rule.PATH_AMBIGUOUS),
    ("https://github.com/%5Cyasinhessnawi1", Rule.PATH_AMBIGUOUS),
    ("https://github.com/%2579asinhessnawi1", Rule.PATH_AMBIGUOUS),
    ("https://github.com/%252e%252e/yasinhessnawi1", Rule.PATH_AMBIGUOUS),
    ("https://example.com/x%00", Rule.PATH_AMBIGUOUS),
    ("https://example.com/x%0d%0a", Rule.PATH_AMBIGUOUS),
    ("https://example.com/x%7f", Rule.PATH_AMBIGUOUS),
    # too much to read
    ("https://example.com/" + "a" * MAX_URL_LENGTH, Rule.TOO_LONG),
)


def test_the_table_is_not_empty() -> None:
    assert len(REFUSED) >= 100
    assert {rule for _, rule in REFUSED} >= {
        Rule.USERINFO,
        Rule.BACKSLASH,
        Rule.HIDDEN_CHARACTER,
        Rule.SCHEME,
        Rule.AUTHORITY,
        Rule.PORT,
        Rule.HOST_ENCODING,
        Rule.HOST_DISGUISED,
        Rule.HOST_SHAPE,
        Rule.IP_LITERAL,
        Rule.LOCAL_NAME,
        Rule.PATH_ENCODING,
        Rule.PATH_AMBIGUOUS,
        Rule.TOO_LONG,
    }


@pytest.mark.parametrize(("url", "rule"), REFUSED)
def test_a_spelling_with_two_readings_is_refused_by_the_rule_for_it(url: str, rule: Rule) -> None:
    verdict = policy().judge_url(url)

    assert verdict.rule is rule
    assert verdict.normalised == ""
    with pytest.raises(UnreadableError) as raised:
        normalise_url(url)
    assert raised.value.rule is rule


@pytest.mark.parametrize(
    ("authority", "rule"),
    [
        ("127.0.0.1:443", Rule.IP_LITERAL),
        ("2130706433:443", Rule.IP_LITERAL),
        ("[::1]:443", Rule.IP_LITERAL),
        ("[::ffff:127.0.0.1]:443", Rule.IP_LITERAL),
        ("localhost:8765", Rule.LOCAL_NAME),
        ("user@example.com:443", Rule.USERINFO),
        ("example.com:70000", Rule.PORT),
        ("example.com:443/path", Rule.PORT),
        ("exa mple.com:443", Rule.HOST_SHAPE),
        ("", Rule.HOST_SHAPE),
    ],
)
def test_a_tunnel_is_held_to_the_same_reading_of_its_host(authority: str, rule: Rule) -> None:
    assert policy().judge_authority(authority).rule is rule


@pytest.mark.parametrize("value", [None, 7, b"https://example.com/", ["https://example.com/"], 1.5])
def test_a_value_that_is_no_text_is_refused_by_every_judgement(value: object) -> None:
    held = policy()

    assert held.judge_url(value).rule is Rule.NOT_TEXT  # type: ignore[arg-type]
    assert held.judge_authority(value).rule is Rule.NOT_TEXT  # type: ignore[arg-type]
    assert held.judge_query(value).rule is Rule.NOT_TEXT  # type: ignore[arg-type]
    assert held.judge_text(value).rule is Rule.NOT_TEXT  # type: ignore[arg-type]


def test_a_judgement_that_fails_inside_is_a_refusal_and_never_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = policy()

    def broken(raw: str, depth: int) -> None:
        raise RuntimeError(raw)

    monkeypatch.setattr(held, "_judge_url", broken)

    verdict = held.judge_url("https://example.com/")

    assert verdict.refused
    assert verdict.rule is Rule.INTERNAL
    # Nothing of the judged value is repeated in the refusal.
    assert "example" not in verdict.entry


def test_no_odd_input_makes_a_judgement_raise() -> None:
    held = policy()
    pieces: tuple[str, ...] = (
        "https://",
        "http:/",
        "%",
        "%2",
        "%25",
        "@",
        ":",
        "[",
        "]",
        "..",
        "/",
        "?",
        "#",
    )
    pieces += ("\\", "xn--", "\ud800", "​", "0x", "1", ".", "github.com", "yasinhessnawi1")
    odd = [a + b + c for a in pieces for b in pieces for c in pieces]

    verdicts = [held.judge_url(text) for text in odd]
    verdicts += [held.judge_authority(text) for text in odd]
    verdicts += [held.judge_query(text) for text in odd]

    assert len(verdicts) == 3 * len(pieces) ** 3
    assert all(verdict.refused or verdict.normalised for verdict in verdicts[: len(odd)])
