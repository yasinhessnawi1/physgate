"""Tests of inputs.py: the committed inputs are the script's, and each is what the criteria say.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_inputs5.py``.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import inputs  # noqa: E402

OUT = HERE / "authoring"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_the_committed_inputs_are_the_script_s_and_nothing_else() -> None:
    found = inputs.verify()
    assert found["holds"], found


def test_the_listing_names_every_file_with_its_digest() -> None:
    listed = dict(
        line.split("  ")[::-1] for line in (OUT / "INPUTS.sha256").read_text().splitlines()
    )
    files = {p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file()}
    assert set(listed) == files - {"INPUTS.sha256"}
    for rel, digest in listed.items():
        assert sha((OUT / rel).read_bytes()) == digest


@pytest.mark.parametrize(
    ("rel", "digest"),
    [
        ("rules.md", "e89bdfbfeb1c9b0cd70bfea44de4c68c05d3ba5310937139f49524aec114af11"),
        ("launch.txt", "8b3c9d633bb6f8c938fccce88927b530707777aaf639caefb22998b9105ece66"),
        ("resume.txt", "cef9effd9c2c88b80ceb0b8dc172321f522d5f2a8ea2d9063b8f569523c714fc"),
        ("briefs/brief_B.md", "db3ecade7b54a17eeb578d6ebe30787bcc567eb5bde05023f8b45c3d2c0d2ff4"),
    ],
)
def test_the_byte_for_byte_files_are_at_the_criteria_s_digests(rel: str, digest: str) -> None:
    assert sha((OUT / rel).read_bytes()) == digest


def test_the_common_files_are_r_pg_02_s_byte_for_byte() -> None:
    for name in inputs.COMMONS:
        assert (OUT / "common" / name).read_bytes() == (inputs.RPG02_COMMON / name).read_bytes()


def outside_spans(system: str) -> tuple[str, str, list[tuple[int, int, str]]]:
    source = (inputs.RPG03_AUTHORING / "brief_A.md").read_text()
    pairs = inputs.substitutions(inputs.criteria_text(), system)
    made, spans = inputs.substitute(source, pairs)
    return source, made, spans


@pytest.mark.parametrize(
    ("system", "count"), [("rb", 1), ("pt", 3), ("ls", 3), ("he", 4), ("wi", 7)]
)
def test_each_brief_has_appendix_a_s_spans_and_no_other_change(system: str, count: int) -> None:
    source, made, spans = outside_spans(system)
    assert len(spans) == count
    assert made.encode() == (OUT / "briefs" / system / "brief_A.md").read_bytes()
    # Every byte outside the spans is R-PG-03's, in order.
    kept, at = [], 0
    for start, end, _ in spans:
        kept.append(source[at:start])
        at = end
    kept.append(source[at:])
    rest = made
    for piece in kept:
        assert piece in rest
        rest = rest[rest.index(piece) + len(piece) :]


def test_rb_changes_only_how_to_work() -> None:
    _, made, spans = outside_spans("rb")
    assert [new.startswith("Write `base.json` first") for _, _, new in spans] == [True]
    assert "self-balancing robot on the parts" in made


def test_the_system_slot_is_the_quoted_paragraph_of_section_2_2() -> None:
    text = inputs.criteria_text()
    para = inputs.system_paragraph(text, "he")
    assert para.startswith('"A small insulated enclosure') and para.endswith('motor."')
    assert para in (OUT / "briefs" / "he" / "brief_A.md").read_text()
    assert "There is no control loop" in (OUT / "briefs" / "wi" / "brief_A.md").read_text()


def test_the_winch_brief_has_its_two_domains_and_six_pairs() -> None:
    text = (OUT / "briefs" / "wi" / "brief_A.md").read_text()
    assert "in its two domains" in text and "at least six distinct pairs" in text
    assert "spread across both domains" in text and "at least ten" not in text
    assert "a sensor constrains" not in " ".join(text.split())


def test_an_old_text_that_matches_twice_is_refused() -> None:
    with pytest.raises(inputs.RefusedError):
        inputs.substitute("a b. a b.", [("a b.", "c.")])


def test_the_messages_are_the_criteria_s_words() -> None:
    crit = " ".join(inputs.criteria_text().replace("\n  > ", "\n").split())
    cont = (OUT / "continue.txt").read_text()
    assert cont.endswith("Then stop.\n") and cont.count("\n") == 1
    assert cont.strip() in crit
    template = (OUT / "facts_template.txt").read_text().split("\n")
    assert template[1] == inputs.PLACEHOLDER and len(template) == 4 and template[3] == ""
    head, tail = inputs.rpg03_template()
    assert template[0] == head and template[2] == tail
    assert " ".join(tail.split()) in crit
