"""A commit's option for new files takes its value in its own word, and hides no other option.

git reads a word of short options letter by letter, up to the first that takes a value: what is
left of the word is that value. So the letter that skips the repository's own hooks is one before
such a letter, and is not one after it. The option for new files takes a value only there: the
word after it is read as options again.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from hook_helpers import write_config

from physgate.hooks import git_ops
from physgate.hooks.shell import SimpleCommand

#: Two letters that take no value, the one that skips the hooks, and one that takes its value in
#: its own word alone.
LETTERS = "anuv"
SKIPS = "n"


def _words(size: int) -> list[str]:
    return ["".join(w) for n in range(1, size + 1) for w in itertools.product(LETTERS, repeat=n)]


def _skips(word: str) -> bool:
    return SKIPS in word.split("u")[0]


def _reason(tmp_path: Path, *words: str) -> str | None:
    _, _, config = write_config(tmp_path, profile="orchestrator")
    cmd = SimpleCommand(("git", "commit", *(f"-{w}" for w in words)))
    return git_ops.check_command(cmd, config, str(tmp_path), False)


def test_a_letter_after_the_one_for_new_files_is_its_value(tmp_path: Path) -> None:
    refused = 0
    for word in _words(4):
        expected = git_ops.SKIP_HOOKS if _skips(word) else None
        assert _reason(tmp_path, word) == expected, word
        refused += expected is not None
    assert refused > 100


def test_the_word_after_it_is_read_as_options_again(tmp_path: Path) -> None:
    for first, second in itertools.product(_words(2), repeat=2):
        expected = git_ops.SKIP_HOOKS if _skips(first) or _skips(second) else None
        assert _reason(tmp_path, first, second) == expected, (first, second)


@pytest.mark.parametrize("value", ["no", "normal", "all"])
def test_a_commit_that_lists_no_new_files_passes(tmp_path: Path, value: str) -> None:
    for before in ("", "a", "v"):
        assert _reason(tmp_path, f"{before}u{value}") is None, (before, value)
