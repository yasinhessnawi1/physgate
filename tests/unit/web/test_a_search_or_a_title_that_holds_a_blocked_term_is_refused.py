"""A search that holds a blocked term is refused before it leaves, and so is a title that holds one.

A search names no URL in advance, so two things are judged: the query before it leaves (a term
a list holds, or a host or path a list refuses, written into the query) and every title a
search showed afterwards. Terms compare as words in one case and one width, whatever separates
them and whatever invisible characters are put between their letters.
"""

from __future__ import annotations

import pytest
from web_block_rows import policy

from physgate.web.blocklist import MAX_QUERY_WORDS, MAX_TEXT_LENGTH, Rule, normalise_text

HELD: tuple[tuple[str, str], ...] = (
    ("BenchEval benchmark results", "bencheval"),
    ("bencheval", "bencheval"),
    ("BENCHEVAL", "bencheval"),
    ("Bench Eval per-category results", "bencheval"),
    ("bench-eval", "bencheval"),
    ("Bench_Eval", "bencheval"),
    ("Bench\u200bEval", "bencheval"),
    ("Be\u00adnch\u2060Eval", "bencheval"),
    ("\uff22\uff45\uff4e\uff43\uff48\uff25\uff56\uff41\uff4c", "bencheval"),
    ("MyBenchEvalNotes", "bencheval"),
    ("the ExampleBench paper", "examplebench"),
    ("an Example Bench for tuning", "examplebench"),
    ("00001 1111", "0000 11111"),
    ("preprint 0000.11111", "0000 11111"),
    ("preprint:0000.11111v2", "0000 11111"),
    ("0000 11111", "0000 11111"),
    ("paper 0000.22222 thresholds", "0000 22222"),
    ("made_up_benchmark_suite", "made up benchmark suite"),
    ("made-up benchmark suite", "made up benchmark suite"),
    ("Made Up: Benchmark, Suite", "made up benchmark suite"),
    ("madeupbenchmarksuite", "made up benchmark suite"),
)

OPEN: tuple[str, ...] = (
    "bench evaluation of a PID loop",
    "test bench evaluation board",
    "made up suite of benchmarks",
    "DRV8825 datasheet current limit",
    "ISO 286 fit H7 g6",
    "preprint 0000.11112",
    "agent control in a multi agent system",
    "",
)


def test_the_tables_are_not_empty() -> None:
    assert len(HELD) >= 15
    assert len(OPEN) >= 8


@pytest.mark.parametrize(("text", "term"), HELD)
def test_a_query_or_a_title_that_holds_a_term_is_refused_by_that_term(text: str, term: str) -> None:
    for verdict in (policy().judge_query(text), policy().judge_text(text)):
        assert (verdict.rule, verdict.entry, verdict.source) == (Rule.TERM, term, "evaluation")


@pytest.mark.parametrize("text", OPEN)
def test_words_that_only_resemble_a_term_are_let_through(text: str) -> None:
    assert not policy().judge_query(text).refused
    assert not policy().judge_text(text).refused


@pytest.mark.parametrize(
    ("query", "rule", "entry"),
    [
        ("site:github.com/yasinhessnawi1 scorer", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("https://github.com/yasinhessnawi1/physgate", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ('"GitHub.com/YasinHessnawi1"', Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("site:github.com/someone/physgate", Rule.NAME, "github.com physgate"),
        ("inurl:bit.ly/abc", Rule.HOST, "bit.ly"),
        ("pid tuning site:api.anthropic.com", Rule.ENDPOINT_HOST, "api.anthropic.com"),
        (
            "results preprints.example/abs/0000.11111",
            Rule.PREFIX,
            "preprints.example/abs/0000.11111",
        ),
        # any operator before the address, and more than one
        ("intext:github.com/yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("-site:bit.ly servo", Rule.HOST, "bit.ly"),
        ("allinurl:foo:github.com/yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("SITE:GitHub.com/YasinHessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        # punctuation where a space would be
        ("site:github.com,yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("(github.com/yasinhessnawi1)", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("scorer|github.com/yasinhessnawi1|x", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("see github.com/yasinhessnawi1.", Rule.PREFIX, "github.com/yasinhessnawi1"),
        # the address written as a search reads it: words
        ("github com yasinhessnawi1 scorer", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("github . com / yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("GitHub.com yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        (
            "raw githubusercontent com yasinhessnawi1",
            Rule.PREFIX,
            "raw.githubusercontent.com/yasinhessnawi1",
        ),
        ("preprints example abs 0000 11111", Rule.PREFIX, "preprints.example/abs/0000.11111"),
        ("tinyurl com link to the scorer", Rule.HOST, "tinyurl.com"),
        ("is.gd/abc", Rule.HOST, "is.gd"),
        ("api anthropic com models", Rule.ENDPOINT_HOST, "api.anthropic.com"),
        ("github com someone physgate fork", Rule.NAME, "github.com physgate"),
        # invisible characters and other widths between the letters
        ("git\u200bhub.com/yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("git\u00adhub\u2060.com/yasin\ufeffhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("\uff47ithub.com/yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        ("github\uff0ecom/yasinhessnawi1", Rule.PREFIX, "github.com/yasinhessnawi1"),
        # the owner and the project named together, with no host at all
        ("yasinhessnawi1 physgate scorer", Rule.NAME, "github.com physgate"),
        ("physgate yasinhessnawi1", Rule.NAME, "github.com physgate"),
        ("PhysGate by YasinHessnawi1", Rule.NAME, "github.com physgate"),
        ("yasinhessnawi1/physgate", Rule.NAME, "github.com physgate"),
        ("yasinhessnawi1_physgate", Rule.NAME, "github.com physgate"),
        ("yasinhessnawi1-physgate results", Rule.NAME, "github.com physgate"),
        ("physgate.yasinhessnawi1", Rule.NAME, "github.com physgate"),
        ("yasinhessnawi1physgate", Rule.NAME, "github.com physgate"),
        (
            "the scorer of physgate, the thesis harness (yasinhessnawi1)",
            Rule.NAME,
            "github.com physgate",
        ),
        ("yasin\u200bhessnawi1 \uff50hysgate", Rule.NAME, "github.com physgate"),
        ("examplebench physgate", Rule.NAME, "github.com physgate"),
        # forms only the reading as an address catches, so each step of that reading is held
        (
            "inurl:web.archive.org/web/2024/https://github.com/yasinhessnawi1",
            Rule.WRAPS,
            "web.archive.org: prefix: github.com/yasinhessnawi1",
        ),
        (
            "(web.archive.org/web/2024/https://github.com/yasinhessnawi1)",
            Rule.WRAPS,
            "web.archive.org: prefix: github.com/yasinhessnawi1",
        ),
        (
            "web.arch\u200bive.org/web/2024/https://github.com/yasinhessnawi1",
            Rule.WRAPS,
            "web.archive.org: prefix: github.com/yasinhessnawi1",
        ),
        (
            "web.archive.org/web/2024/https://github.com/yasinhessnawi1",
            Rule.WRAPS,
            "web.archive.org: prefix: github.com/yasinhessnawi1",
        ),
    ],
)
def test_a_query_that_names_a_blocked_address_is_refused_by_its_entry(
    query: str, rule: Rule, entry: str
) -> None:
    verdict = policy().judge_query(query)

    assert (verdict.rule, verdict.entry) == (rule, entry)


@pytest.mark.parametrize(
    "query",
    [
        "site:github.com/torvalds/linux scheduler",
        "site:ti.com drv8825",
        "what is 127.0.0.1",
        "version 2.0.1 of the standard, e.g. ISO 286-1",
        "user@example.com contact",
        "robot control",
        # one of the two names alone is no address and no term of the operator's list
        "physgate harness",
        "yasinhessnawi1 thesis",
        # a short host's letters as everyday words are no address
        "what is GD&T position tolerance",
        "the sensor's ID register",
        "bit ly",
        "it is good to weight control effort",
        "github actions for a pid library",
        "the com port of a yasinhessnawi1-free github",
        "define:servo torque site:ti.com",
    ],
)
def test_a_query_that_names_an_open_or_unreadable_address_is_let_through(query: str) -> None:
    # A query is not fetched: an address in it that could not be fetched refuses nothing here.
    assert not policy().judge_query(query).refused


@pytest.mark.parametrize(
    ("written", "normal"),
    [
        ("Bench\u200bEval  PID\tloop", "bencheval pid loop"),
        ("  A--B__c.D  ", "a b c d"),
        ("ＡＢＣ ①", "abc 1"),
        ("STRASSE Straße", "strasse strasse"),
        ("école école", "école école"),
        ("a b　c", "a b c"),
        ("x‮y️z", "xyz"),
        ("", ""),
    ],
)
def test_a_text_has_one_normal_form(written: str, normal: str) -> None:
    assert normalise_text(written) == normal
    assert policy().judge_text(written).normalised == normal


def test_a_query_that_names_more_addresses_than_are_read_is_refused_and_not_cut_short() -> None:
    at_the_bound = " ".join(f"a{n}.example" for n in range(MAX_QUERY_WORDS))
    hidden_behind = f"{at_the_bound} github.com/yasinhessnawi1"

    assert not policy().judge_query(at_the_bound).refused
    assert policy().judge_query(f"{at_the_bound} b.example").rule is Rule.TOO_LONG
    # The blocked address stands after the bound: whatever refuses it, the query does not pass.
    assert policy().judge_query(hidden_behind).refused


def test_a_text_too_long_to_read_is_refused_unread() -> None:
    text = "pid " * (MAX_TEXT_LENGTH // 4) + "x"

    assert policy().judge_query(text).rule is Rule.TOO_LONG
    assert policy().judge_text(text).rule is Rule.TOO_LONG
    assert not policy().judge_text(text[:-1]).refused
