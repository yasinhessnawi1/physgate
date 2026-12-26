"""Small AVR programs written in machine code and wrapped as an ELF file, for the simulator.

A program built by a compiler may differ between machines; these are the same bytes on every
one, so a run of them can be held to a recorded digest, and none is a built file kept here.
"""

from __future__ import annotations

import struct

#: The 32U4's vector table: 43 entries of two words.
VECTORS_END = 0x56


def ldi(register: int, value: int) -> list[int]:
    return [0xE000 | ((value & 0xF0) << 4) | ((register - 16) << 4) | (value & 0x0F)]


def sts(address: int, register: int) -> list[int]:
    return [0x9200 | (register << 4), address]


def lds(register: int, address: int) -> list[int]:
    return [0x9000 | (register << 4), address]


def jmp(word: int) -> list[int]:
    return [0x940C, word]


def inc(register: int) -> list[int]:
    return [0x9403 | (register << 4)]


def store(address: int, value: int) -> list[int]:
    """``value`` into the data address, through r16."""
    return ldi(16, value) + sts(address, 16)


def wait_set(address: int, bit: int) -> list[int]:
    """Spin until ``bit`` of the data address reads one: lds r17; sbrs r17, bit; rjmp back."""
    return [*lds(17, address), 0xFE00 | (17 << 4) | bit, 0xCFFC]


def wait_clear(address: int, bit: int) -> list[int]:
    """Spin until ``bit`` of the data address reads zero: lds r17; sbrc r17, bit; rjmp back."""
    return [*lds(17, address), 0xFC00 | (17 << 4) | bit, 0xCFFC]


SEI = [0x9478]
RETI = [0x9518]


def program(setup: list[int], loop: list[int], handler: list[int]) -> list[int]:
    """Every vector to ``handler``; reset runs ``setup`` once, then ``loop`` for ever."""
    main = VECTORS_END + len(handler)
    words = jmp(main)
    for _ in range(VECTORS_END // 2 - 1):
        words += jmp(VECTORS_END)
    return [*words, *handler, *setup, *loop, *jmp(main + len(setup))]


def elf(
    words: list[int],
    symbols: dict[str, tuple[int, int]] | None = None,
    functions: dict[str, int] | None = None,
) -> bytes:
    """An AVR executable that loads ``words`` at flash 0.

    ``symbols`` names data objects, each by its data address and size in bytes; ``functions``
    names functions, each by its word address.
    """
    code = struct.pack(f"<{len(words)}H", *words)
    names = b"\0"
    table = b"\0" * 16
    for name, (address, size) in (symbols or {}).items():
        table += struct.pack("<IIIBBH", len(names), 0x800000 + address, size, 1, 0, 1)
        names += name.encode("ascii") + b"\0"
    for name, word in (functions or {}).items():
        table += struct.pack("<IIIBBH", len(names), 2 * word, 0, 2, 0, 1)
        names += name.encode("ascii") + b"\0"
    at_code = 52 + 32
    at_table = at_code + len(code)
    at_names = at_table + len(table)
    at_sections = at_names + len(names)
    head = b"\x7fELF" + bytes([1, 1, 1]) + b"\0" * 9
    head += struct.pack(
        "<HHIIIIIHHHHHH", 2, 83, 1, 0, 52, at_sections, 0, 52, 32, 1, 40, 3, 2
    )  # fmt: skip
    load = struct.pack("<IIIIIIII", 1, at_code, 0, 0, len(code), len(code), 5, 1)
    sections = b"\0" * 40
    sections += struct.pack("<10I", 0, 2, 0, 0, at_table, len(table), 2, 1, 4, 16)
    sections += struct.pack("<10I", 0, 3, 0, 0, at_names, len(names), 0, 0, 1, 0)
    return head + load + code + table + names + sections
