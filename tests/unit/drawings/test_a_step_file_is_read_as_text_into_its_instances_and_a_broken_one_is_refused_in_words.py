"""A STEP file is read as text into its instances, and a broken one is refused in words.

The reader under the PMI check takes ISO 10303-21 text apart with no CAD kernel: the schemas the
header names, and each instance of the data section with its records and their values. These
rows hold it on small texts written here and on the real file the kernel wrote for the plate.
"""

from __future__ import annotations

import pytest
from pmi_helpers import PLATE_STEP

from physgate.build.drawings.check_pmi import (
    DERIVED,
    FILE_SCHEMA,
    Enum,
    Part21Error,
    Ref,
    Typed,
    parse,
)

HEADER = "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_SCHEMA(('S'));\nENDSEC;\n"


def _file(data: str, header: str = HEADER) -> bytes:
    return (header + "DATA;\n" + data + "ENDSEC;\nEND-ISO-10303-21;\n").encode("ascii")


def test_the_real_file_is_read_whole() -> None:
    file = parse(PLATE_STEP.read_bytes())
    assert file.schemas == (FILE_SCHEMA,)
    assert len(file.instances) == 764
    assert [instance.id for instance in file.all("DATUM")] == [689]
    assert file.instances[689].of("DATUM") == ("", "", Ref(4), Enum("F"), "A")
    assert len(file.all("ADVANCED_FACE")) == 10
    assert file.instances[282].of("CYLINDRICAL_SURFACE") == ("", Ref(283), 1.6)


def test_an_instance_of_several_records_is_found_under_each_of_its_keywords() -> None:
    file = parse(PLATE_STEP.read_bytes())
    tolerance = file.instances[726]
    assert tolerance.keywords == (
        "GEOMETRIC_TOLERANCE",
        "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE",
        "POSITION_TOLERANCE",
    )
    assert tolerance in file.all("POSITION_TOLERANCE")
    assert tolerance in file.all("GEOMETRIC_TOLERANCE")
    assert tolerance.of("GEOMETRIC_TOLERANCE") == ("", "", Ref(723), Ref(724))
    assert tolerance.of("GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE") == ((Ref(722),),)
    assert tolerance.of("POSITION_TOLERANCE") == ()
    assert tolerance.of("DATUM") is None
    unit = file.instances[682]
    assert unit.of("SI_UNIT") == (Enum("MILLI"), Enum("METRE"))
    assert unit.of("NAMED_UNIT") == (DERIVED,)


def test_every_kind_of_value_is_read_as_what_it_is() -> None:
    file = parse(
        _file(
            "#1 = A('it''s; here', 12, -1.5E-07, 3., $, *, .T., #2, (1, (2, #3)), "
            "LENGTH_MEASURE(0.2), ());\n"
            "/* a comment; with a mark */\n"
            "#2=B\n(\n);\n"
        )
    )
    assert file.instances[1].of("A") == (
        "it's; here",
        12,
        -1.5e-07,
        3.0,
        None,
        DERIVED,
        Enum("T"),
        Ref(2),
        (1, (2, Ref(3))),
        Typed("LENGTH_MEASURE", (0.2,)),
        (),
    )
    assert isinstance(file.instances[1].of("A")[1], int)  # type: ignore[index]
    assert file.instances[2].of("B") == ()
    assert file.schemas == ("S",)


REFUSED: list[tuple[str, bytes, str]] = [
    (
        "not ASCII",
        HEADER.encode("ascii") + b"DATA;\n#1 = A('\xe5');\nENDSEC;\nEND-ISO-10303-21;\n",
        "the file is not ASCII text",
    ),
    ("a character of no token", _file("#1 = A(~);\n"), "starts nothing an ISO 10303-21 file holds"),
    ("an unclosed string", _file("#1 = A('x);\n"), "starts nothing an ISO 10303-21 file holds"),
    ("no last mark", _file("#1 = A();\n")[:-1].rstrip(b";"), "the file does not end at a ';'"),
    (
        "no data section",
        HEADER.encode("ascii") + b"END-ISO-10303-21;\n",
        "not one header section and one data section",
    ),
    (
        "two data sections",
        _file("#1 = A();\nENDSEC;\nDATA;\n#2 = A();\n"),
        "not one header section and one data section",
    ),
    (
        "something after the end",
        _file("#1 = A();\n") + b"#2 = A();\n",
        "something outside its header and its data section",
    ),
    (
        "no schema",
        _file("#1 = A();\n", HEADER.replace("FILE_SCHEMA(('S'));\n", "")),
        "the header names no FILE_SCHEMA",
    ),
    (
        "a schema that is not a list of names",
        _file("#1 = A();\n", HEADER.replace("(('S'))", "('S')")),
        "FILE_SCHEMA is not a list of names",
    ),
    ("an instance written twice", _file("#1 = A();\n#1 = B();\n"), "instance #1 is written twice"),
    ("an instance with no number", _file("A();\n"), "is not written as an instance"),
    ("an instance with no record", _file("#1 = ;\n"), "is not written as an instance"),
    ("a record never closed", _file("#1 = A(1, 2;\n"), "is not written as an instance"),
    ("something after the record", _file("#1 = A() B();\n"), "holds more than its records"),
    (
        "a complex instance with no record",
        _file("#1 = ( );\n"),
        "holds more than its records, or none",
    ),
]


@pytest.mark.parametrize(
    ("data", "words"), [case[1:] for case in REFUSED], ids=[c[0] for c in REFUSED]
)
def test_a_broken_file_is_refused_in_words(data: bytes, words: str) -> None:
    with pytest.raises(Part21Error, match=words):
        parse(data)


def test_a_character_that_starts_nothing_is_refused_wherever_it_is_even_after_the_last_line() -> (
    None
):
    # Every token starts where the one before it ended, to the last byte: a stray character
    # after the file's final newline is refused by its place, and so is one between two tokens.
    whole = _file("#1 = A(1);\n")
    assert parse(whole) is not None
    with pytest.raises(Part21Error, match=r"character \d+ starts nothing"):
        parse(whole + b"~")
    with pytest.raises(Part21Error, match=r"character \d+ starts nothing"):
        parse(whole + b"\n~\n")
    assert parse(whole + b"\n\n") is not None
