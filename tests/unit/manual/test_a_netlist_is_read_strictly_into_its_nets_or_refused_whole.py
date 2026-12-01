"""A netlist is read strictly into its nets, or refused whole.

The wiring table is built from KiCad's S-expression netlist: each net's code and name, and each
node's reference, pin and pin function. A netlist that is not one expression, not a KiCad export
of version ``E``, or holds a net or a node that is not as KiCad writes one is refused, never
shown in part.
"""

from __future__ import annotations

import pytest
from manual_helpers import FIXTURE

from physgate.build.manual.errors import ManualError
from physgate.build.manual.netlist import MAX_DEPTH, MAX_NETLIST_BYTES, Net, Pin, parse_netlist

BOARD = (FIXTURE / "wiring/board.net").read_bytes()


def _netlist(nets: str) -> bytes:
    return f'(export (version "E") (design (source "x.kicad_sch")) (nets {nets}))'.encode()


def test_the_fixture_s_nets_are_read_with_their_pins_in_order() -> None:
    nets = parse_netlist(BOARD, "board.net")
    assert [net.name for net in nets] == ["/VIN", "GND", "/ENC_A", "/ENC_B"]
    assert nets[0] == Net(code="1", name="/VIN", pins=(Pin("J1", "1", None), Pin("U1", "6", "VM")))


def test_a_quoted_name_keeps_what_its_escapes_stand_for() -> None:
    (net,) = parse_netlist(
        _netlist('(net (code "1") (name "/A \\"x\\" (b)") (node (ref "R1") (pin "1")))'), "n"
    )
    assert net.name == '/A "x" (b)'


def test_a_net_with_no_node_is_read_as_connecting_no_pin() -> None:
    (net,) = parse_netlist(_netlist('(net (code "1") (name "/A"))'), "n")
    assert net.pins == ()


REFUSED: dict[str, tuple[bytes, str]] = {
    "a list that does not close": (BOARD[:-3], "a list does not close"),
    "something after the expression": (BOARD + b" (more)", "not one expression"),
    "a byte outside a string": (_netlist("\x01"), "not one expression"),
    "not utf-8": (b'(export (version "E") (nets (net (name "\xff"))))', "not UTF-8"),
    "not an export": (b'(kicad_sch (version "E") (nets))', "not a KiCad export"),
    "another version": (b'(export (version "D") (nets))', 'version is not "E"'),
    "no list of nets": (b'(export (version "E"))', "not exactly one list of nets"),
    "two lists of nets": (b'(export (version "E") (nets) (nets))', "not exactly one list of nets"),
    "a stranger among the nets": (_netlist("(comp)"), "something that is not a net"),
    "a net with no name": (_netlist('(net (code "1"))'), "a net has not exactly one name"),
    "a net with two names": (
        _netlist('(net (code "1") (name "/A") (name "/B"))'),
        "a net has not exactly one name",
    ),
    "a node with no pin": (
        _netlist('(net (code "1") (name "/A") (node (ref "R1")))'),
        "a node has not exactly one pin",
    ),
    "an empty reference": (
        _netlist('(net (code "1") (name "/A") (node (ref "") (pin "1")))'),
        "a node's ref is empty or holds a control character",
    ),
    "a name with a line break": (
        _netlist('(net (code "1") (name "/A\nB"))'),
        "a net's name is empty or holds a control character",
    ),
    "a name with a line separator": (
        _netlist('(net (code "1") (name "/A\u2028B"))'),
        "a net's name is empty or holds a control character",
    ),
    "two nets of one name": (
        _netlist('(net (code "1") (name "/A")) (net (code "2") (name "/A"))'),
        "two nets have one name",
    ),
    "lists nested too deep": (
        b"(export " + b"(" * MAX_DEPTH + b")" * MAX_DEPTH + b")",
        f"nest deeper than {MAX_DEPTH}",
    ),
    "over the bound": (BOARD + b" " * MAX_NETLIST_BYTES, f"over {MAX_NETLIST_BYTES} bytes"),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_a_netlist_that_is_not_as_kicad_writes_one_is_refused(case: str) -> None:
    data, why = REFUSED[case]
    with pytest.raises(ManualError) as caught:
        parse_netlist(data, "wiring/x.net")
    assert str(caught.value).startswith("the netlist wiring/x.net is not one this manual reads")
    assert why in str(caught.value)
