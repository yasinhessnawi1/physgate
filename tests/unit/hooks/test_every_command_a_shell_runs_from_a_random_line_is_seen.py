"""No command a shell runs is hidden from the splitter by quotes, backticks, comments or brackets.

Lines are put together at random from the pieces of shell syntax, round a command that makes one
file. Each line the splitter neither refuses nor finds that command in is handed to a real shell in
an empty folder: the file must not be there after. The seeds are fixed, so the lines are the same
on every run; which shells run them depends on what is installed.
"""

from __future__ import annotations

import os
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from physgate.hooks.shell import ShellSyntaxError, SimpleCommand, _parse_into, parse

#: Makes a file named ``M`` in the folder it runs in, and nothing else.
MAKES = "touch M"
SHELLS = [
    pytest.param(path, id=path.strip("/").replace("/", "-"))
    for path in dict.fromkeys(
        p
        for p in ("/bin/bash", shutil.which("bash"), shutil.which("zsh"))
        if p and Path(p).exists()
    )
]
PIECES = [
    '"', '"', "`", "`", "'", "$(", ")", "(", "#", " ", " #", "\\", "\n", ";", "echo ", "a", "${x:-",
    "${x#", "}", "$((", "))", "$'", '\\"', "\\`", "\\\\", "|", "&&", "case a in a) ", ";; esac",
]  # fmt: skip
ROUND = [
    '"`%s`"', '"a`%s`b"', '"$(%s)"', '"`%s"', '"$(echo "`%s`")"', 'x="`%s`"', '"`%s`" "`a`"',
    "`%s`", "$(%s)", "${x:-%s}", '"${x:-%s}"', '"$((%s))"', "$((1 + %s))", "%s",
]  # fmt: skip
AFTER = [
    f"; {MAKES}", f"\n{MAKES}", f" && {MAKES}", f'; {MAKES} #`"', f"; {MAKES} #'", f"; {MAKES} #)",
    f' "$({MAKES})"', f' "`{MAKES}`"', f"; {MAKES} #}}\"", f"\n{MAKES}\n#\"'`)",
]  # fmt: skip


def _line(rng: random.Random) -> str:
    middle = [rng.choice(PIECES) for _ in range(rng.randint(1, 9))]
    if rng.random() < 0.3:
        middle.insert(
            rng.randint(0, len(middle)), rng.choice([MAKES, f";{MAKES};", f"\n{MAKES}\n"])
        )
        return "echo " + rng.choice(ROUND) % "".join(middle)
    return "echo " + rng.choice(ROUND) % "".join(middle) + rng.choice(AFTER)


def _hidden(line: str) -> bool:
    """Whether the splitter takes ``line`` and does not find the command in it.

    Found is also a command whose name an expansion is part of (``${x}touch``): it is there, and
    marked as one whose name is known only at run time.
    """
    try:
        commands = parse(line)
    except ShellSyntaxError:
        return False
    return not any(
        "touch" in command.argv
        or any(0 in command.dynamic and word.endswith("touch") for word in command.argv[:1])
        for command in commands
    )


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("seed", range(4))
def test_a_line_whose_command_is_not_found_does_not_run_it(
    tmp_path: Path, shell: str, seed: int
) -> None:
    rng = random.Random(seed)  # noqa: S311 - lines for a test
    lines = dict.fromkeys(_line(rng) for _ in range(6000))
    hidden = [line for line in lines if _hidden(line)]
    assert len(hidden) < len(lines) / 2, "nearly every line is taken for text"
    ran = []
    for line in hidden[:400]:
        subprocess.run(
            [shell, "-c", line],
            cwd=tmp_path,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
            check=False,
            env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "ZDOTDIR": str(tmp_path)},
        )
        if (tmp_path / "M").exists():
            ran.append(line)
            os.unlink(tmp_path / "M")
    assert ran == []


@pytest.mark.parametrize(
    "line",
    [
        # A comment, or a quote, in a backtick substitution that a double quote stands in.
        f'echo "`#"(##`"; {MAKES} #`"',
        f'echo "`a";#"#`"; {MAKES} #`"',
        # A pattern's bracket ends no substitution.
        f'echo "$(case a in a) {MAKES};; esac)"',
        f'echo "$(case a in (b|a) {MAKES};; esac)"',
        # What looks like a comment, in an expansion.
        f"echo ${{x:- #}}; {MAKES}",
        # A bracket in a comment, and one in a here-document.
        f'echo "$(: # )\n{MAKES})"',
        f'echo "$(cat <<E\n)\nE\n{MAKES})"',
        # A substitution in a substitution, in backticks.
        f"echo `echo \\`{MAKES}\\``",
        f'bash -c "echo \\"\\`{MAKES}\\`\\""',
    ],
)
def test_a_command_behind_a_comment_a_pattern_or_an_escape_is_found_or_refused(line: str) -> None:
    assert not _hidden(line)


@pytest.mark.parametrize(
    ("line", "word"),
    [
        ("rm gate``", "gate"),
        ("rm ga``te", "gate"),
        ("rm ga$()te", "gate"),
        ('rm "ga``te"', "gate"),
        ('rm "gate$( # nothing\n)"', "gate"),
        ('rm "ga\\\nte"', "gate"),
        ('bash -c "rm \\"gate\\""', "gate"),
    ],
)
def test_a_word_is_also_read_as_the_command_would_get_it(line: str, word: str) -> None:
    assert ("rm", word) in [command.argv for command in parse(line)]


@pytest.mark.parametrize("line", ["``rm gate``", "$()rm gate", "`# x`rm gate"])
def test_a_command_named_after_an_empty_substitution_is_found_and_still_marked(line: str) -> None:
    (found,) = [command for command in parse(line) if command.argv == ("rm", "gate")]
    assert 0 in found.dynamic


@pytest.mark.parametrize(
    "line",
    [
        "git commit -m \"$(cat <<'EOF'\nfix: its (half) done\n\n# not a comment\nEOF\n)\"",
        "echo \"$(cat <<'EOF'\ntext\nEOF)\"",
        'echo "`basename "$file"`"',
        'for f in $(ls *.py); do echo "${f%.py}: $(wc -l < "$f")"; done',
        "x=$(( (1 + 2) * 3 )); echo $((2#101)) ${#x} $#",
        'echo "$(git log --format="%h #%s" | head -1)" # it\'s a comment',
        'v="${1:-"$HOME"}"; echo "${v#\'}\'}" "it\'s ${v:-it\'s}"',
        'echo "$(case "$1" in a|b) echo a;; *) echo b;; esac)"',
        "for ((i = 0; i < $n; i++)); do run; done # why",
        "(cd $d && ls) # why",
        "a=($b $c) # why",
        "if ! (test $a); then f; fi # why",
        "f() { echo $1; } # why",
        "[[ $a =~ ^(b|c)$ ]] && f # why",
        "awk '{print $1}' f | sed \"s/a/$(printf '%s' b)/\"",
        "ls (a) ; ( # why\nls)",
        "declare -a names=( # why\na b)",
    ],
)
def test_an_ordinary_line_is_not_refused(line: str) -> None:
    refused = ""
    try:
        assert parse(line)
    except ShellSyntaxError as exc:
        refused = str(exc)
    assert not refused


@pytest.mark.parametrize(
    "line",
    [
        # What an empty substitution leaves is a word under way: a ``#`` there is part of it.
        "``#; rm gate",
        "echo x $()#a; rm gate",
        # A quoted word is no reserved one, and what follows is no pattern.
        '"case" x in; (rm gate)',
        "\\case x in; (rm gate)",
        'case x in a) "esac"; (rm gate) ;; esac',
        # The escaped quote ends no ``$'...'``.
        "echo ${x:-$'\\''}; rm gate #'}",
        "echo ${x#$'\\''}; rm gate #'}",
    ],
)
def test_the_second_reading_sees_by_itself_what_every_shell_runs(line: str) -> None:
    # Inside a quoted substitution it is the only one that looks.
    found: list[SimpleCommand] = []
    _parse_into(line, found, depth=0, exact=True)
    assert "gate" in [c.argv[-1] for c in found if c.argv[:1] == ("rm",)]


def test_what_only_the_second_reading_finds_comes_with_the_commands_before_it() -> None:
    # Where a command runs is decided by the ones before it, so it is never given alone.
    argvs = [c.argv for c in parse('cd a; cd b; echo "`#"(##`"; rm gate #`"')]
    last = len(argvs) - 1 - argvs[::-1].index(("rm", "gate"))
    assert argvs[:last].count(("cd", "a")) == 2 and argvs[:last].count(("cd", "b")) == 2


def test_a_pattern_of_case_is_no_command() -> None:
    line = 'echo "$(case "$1" in\n(gate|b) run a;;\n*) case x in y) z;; esac; c;; esac; last)"'
    argvs = [command.argv for command in parse(line)]
    for argv in [
        ("run", "a"),
        ("z",),
        ("c",),
        ("last",),
        ("case", "$1", "in"),
        ("case", "x", "in"),
    ]:
        assert argv in argvs
    # Its words name no file: a ``*`` for every other case is no list of what lies here.
    argvs = [c.argv for c in parse('echo "$(case "$1" in a) run a;; *) run b;; esac)"')]
    assert ("run", "b") in argvs and ("*",) not in argvs


@pytest.mark.parametrize(
    "line",
    [
        "echo $((1 +\n2))",
        "echo $((1; 2))",
        "echo $((1 + \\\\(2))",
        "echo (# $(b))",
        "ls *(.) # x",
        'echo "$((1 #2))"',
        "echo x((# $(b)",
        "echo x( ( # $(b)",
        "echo x(a)(# $(b))",
        "echo x(a|(# $(b)))",
        # zsh ends the command at the line break here, and bash joins the two lines.
        'echo "$((echo a \\\nb) )"',
        "echo ${x:-{a}}",
        "echo \"${x:-$'a'}\"",
        'echo "${x:-{}}"',
    ],
)
def test_what_shells_end_in_different_places_is_refused(line: str) -> None:
    with pytest.raises(ShellSyntaxError):
        parse(line)
