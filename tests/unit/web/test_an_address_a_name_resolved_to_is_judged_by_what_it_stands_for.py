"""An address a name resolved to is judged by what it stands for, and anything unclear is refused.

A name on no list may still resolve to this machine, the network around it or a cloud's metadata
service, on the first lookup or on a later one. Whoever resolves names calls this predicate on
every address before connecting. The class is asserted, not only the refusal: an IPv6 form that
stands for an IPv4 address must be read as that address, not caught by accident.
"""

from __future__ import annotations

import ipaddress

import pytest

from physgate.web.blocklist import AddressClass, address_is_refused, classify_address

REFUSED: tuple[tuple[str, AddressClass], ...] = (
    ("127.0.0.1", AddressClass.LOOPBACK),
    ("127.255.255.254", AddressClass.LOOPBACK),
    ("::1", AddressClass.LOOPBACK),
    ("10.0.0.1", AddressClass.PRIVATE),
    ("172.16.0.1", AddressClass.PRIVATE),
    ("172.31.255.255", AddressClass.PRIVATE),
    ("192.168.1.1", AddressClass.PRIVATE),
    ("fc00::1", AddressClass.PRIVATE),
    ("fd12:3456:789a::1", AddressClass.PRIVATE),
    ("100.64.0.1", AddressClass.SHARED),
    ("100.127.255.255", AddressClass.SHARED),
    ("169.254.0.1", AddressClass.LINK_LOCAL),
    ("fe80::1", AddressClass.LINK_LOCAL),
    ("fe80::1%eth0", AddressClass.LINK_LOCAL),
    ("169.254.169.254", AddressClass.METADATA),
    ("169.254.170.2", AddressClass.METADATA),
    ("100.100.100.200", AddressClass.METADATA),
    ("192.0.0.192", AddressClass.METADATA),
    ("168.63.129.16", AddressClass.METADATA),
    ("fd00:ec2::254", AddressClass.METADATA),
    ("fe80::a9fe:a9fe", AddressClass.METADATA),
    ("fe80::a9fe:a9fe%eth0", AddressClass.METADATA),
    ("::ffff:169.254.169.254", AddressClass.METADATA),
    ("0.0.0.0", AddressClass.UNSPECIFIED),
    ("0.1.2.3", AddressClass.UNSPECIFIED),
    ("::", AddressClass.UNSPECIFIED),
    ("224.0.0.1", AddressClass.MULTICAST),
    ("239.255.255.250", AddressClass.MULTICAST),
    ("ff02::1", AddressClass.MULTICAST),
    ("192.0.0.8", AddressClass.RESERVED),
    ("192.0.2.1", AddressClass.RESERVED),
    ("192.88.99.1", AddressClass.RESERVED),
    ("198.18.0.1", AddressClass.RESERVED),
    ("198.51.100.1", AddressClass.RESERVED),
    ("203.0.113.1", AddressClass.RESERVED),
    ("240.0.0.1", AddressClass.RESERVED),
    ("255.255.255.255", AddressClass.RESERVED),
    ("::7f00:1", AddressClass.RESERVED),
    ("fec0::1", AddressClass.RESERVED),
    ("100::1", AddressClass.RESERVED),
    ("2001::1", AddressClass.RESERVED),
    ("2001:db8::1", AddressClass.RESERVED),
    ("3fff::1", AddressClass.RESERVED),
    ("64:ff9b:1::1", AddressClass.RESERVED),
    ("4000::1", AddressClass.RESERVED),
    # an IPv6 form that stands for an IPv4 address is that address
    ("::ffff:127.0.0.1", AddressClass.LOOPBACK),
    ("::ffff:7f00:1", AddressClass.LOOPBACK),
    ("::ffff:10.0.0.1", AddressClass.PRIVATE),
    ("::ffff:100.64.0.1", AddressClass.SHARED),
    ("64:ff9b::7f00:1", AddressClass.LOOPBACK),
    ("64:ff9b::c0a8:101", AddressClass.PRIVATE),
    ("2002:7f00:1::", AddressClass.LOOPBACK),
    ("2002:a00:1::1", AddressClass.PRIVATE),
    ("2002:a9fe:a9fe::", AddressClass.METADATA),
    # not one address in its usual spelling
    ("", AddressClass.UNREADABLE),
    ("example.com", AddressClass.UNREADABLE),
    ("0177.0.0.1", AddressClass.UNREADABLE),
    ("0x7f.0.0.1", AddressClass.UNREADABLE),
    ("2130706433", AddressClass.UNREADABLE),
    ("127.1", AddressClass.UNREADABLE),
    (" 8.8.8.8", AddressClass.UNREADABLE),
    ("8.8.8.8,127.0.0.1", AddressClass.UNREADABLE),
    ("[::1]", AddressClass.UNREADABLE),
    ("8.8.8.8/32", AddressClass.UNREADABLE),
)

PUBLIC: tuple[str, ...] = (
    "8.8.8.8",
    "1.1.1.1",
    "140.82.121.4",
    "172.15.255.255",
    "172.32.0.1",
    "100.63.255.255",
    "100.128.0.1",
    "169.253.255.255",
    "192.0.1.1",
    "223.255.255.255",
    "2606:4700::1111",
    "2a00:1450:4001:81b::200e",
    "2001:4860:4860::8888",
    "::ffff:8.8.8.8",
    "64:ff9b::808:808",
    "2002:808:808::1",
)


def test_the_tables_are_not_empty() -> None:
    assert len(REFUSED) >= 50
    assert {kind for _, kind in REFUSED} == set(AddressClass)
    assert len(PUBLIC) >= 10


@pytest.mark.parametrize(("address", "kind"), REFUSED)
def test_an_address_that_is_not_public_is_refused_for_what_it_is(
    address: str, kind: AddressClass
) -> None:
    assert classify_address(address) is kind
    assert address_is_refused(address)


@pytest.mark.parametrize("address", PUBLIC)
def test_a_public_address_is_connected_to(address: str) -> None:
    assert classify_address(address) is None
    assert not address_is_refused(address)


def test_an_address_object_is_judged_as_its_text_is() -> None:
    for address, kind in REFUSED:
        if kind is AddressClass.UNREADABLE or "%" in address:
            continue
        assert classify_address(ipaddress.ip_address(address)) is kind
    for address in PUBLIC:
        assert classify_address(ipaddress.ip_address(address)) is None


@pytest.mark.parametrize("value", [None, 2130706433, 0, True, b"\x7f\x00\x00\x01", ("8.8.8.8",)])
def test_a_value_that_is_no_address_is_refused(value: object) -> None:
    assert classify_address(value) is AddressClass.UNREADABLE
    assert address_is_refused(value)
