"""The lists and the policy the block-list rows share."""

from __future__ import annotations

from pathlib import Path

from physgate.web.blocklist import (
    BlockList,
    BlockPolicy,
    load_block_list,
    load_operator_list,
    read_block_list,
)

#: A list in the form an evaluation supplies, beside these rows.
EVALUATION_LIST_FILE = Path(__file__).with_name("evaluation_block_list.fixture.toml")
#: What a run itself talks to: the model's own host, and a gateway named as a base URL.
ENDPOINTS = ("https://api.anthropic.com", "https://gateway.corp.example/anthropic/v1")
#: A list with a host written outside ASCII, and a wrapper beside it.
EXTRA_LIST = b"""
version = 3

[[extra]]
kind = "host"
host = "b\xc3\xbccher.example"

[[extra]]
kind = "wraps"
host = "mirror.example"
"""
#: The ASCII form of the host :data:`EXTRA_LIST` names.
ENCODED_HOST = "xn--bcher-kva.example"


def evaluation_list() -> BlockList:
    """The fixture list in the evaluation's form."""
    return load_block_list(EVALUATION_LIST_FILE, "evaluation")


def extra_list() -> BlockList:
    """The list with a host outside ASCII."""
    return read_block_list(EXTRA_LIST, "extra")


def policy() -> BlockPolicy:
    """The operator's list as shipped, the evaluation fixture, the extra list, the endpoints."""
    return BlockPolicy([load_operator_list(), evaluation_list(), extra_list()], ENDPOINTS)
