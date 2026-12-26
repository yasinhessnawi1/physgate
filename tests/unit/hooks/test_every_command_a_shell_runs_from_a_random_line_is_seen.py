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
from collections.abc import Callable
from pathlib import Path

import pytest

from physgate.hooks import shell
from physgate.hooks.shell import ShellSyntaxError, SimpleCommand, _parse_into, parse, unwrap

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
    "$$", "x=(", "x(", "((", "[[ a = ", " ]]", "||", "$()", ";& (",
]  # fmt: skip
ROUND = [
    '"`%s`"', '"a`%s`b"', '"$(%s)"', '"`%s"', '"$(echo "`%s`")"', 'x="`%s`"', '"`%s`" "`a`"',
    "x=(%s)", "$$%s", "[[ x = (%s) ]]",
    "`%s`", "$(%s)", "${x:-%s}", '"${x:-%s}"', '"$((%s))"', "$((1 + %s))", "%s",
]  # fmt: skip
AFTER = [
    f"; {MAKES}", f"\n{MAKES}", f" && {MAKES}", f'; {MAKES} #`"', f"; {MAKES} #'", f"; {MAKES} #)",
    f' "$({MAKES})"', f' "`{MAKES}`"', f"; {MAKES} #}}\"", f"\n{MAKES}\n#\"'`)",
]  # fmt: skip


#: Whole pieces of syntax, for lines a shell can nearly always read: ``C`` is replaced by a
#: command, ``W`` by a word and ``T`` by any text.
COMMANDS = [
    "echo W", "echo W W", MAKES, MAKES, ": W", "C; C", "C && C", "C\nC", "(C)", "{ C; }",
    "C # T\n", "x=W C", "x=(W W)", "export x=(W)", "case W in W) C;; esac", "[[ W = W ]] && C",
    "case W in (W|W) C;; *) C;; esac", "case W in W) C ;& W) C;; esac", "if C; then C; fi",
    "((W)) || C", "for x in W W; do C; done", "f() { C; }; f",
    "for ((x = 0; x < 1; x++)); do C; break; done",
    "cat <<E\nT W\nE\nC", "cat <<'E'\nT W\nE\nC", "cat <<< W", ": > W", "! C", "eval 'C'",
]  # fmt: skip
WORDS = [
    "a", "a", "#", "a#", "''", "$$", "\\#", "$'a'", '"T"', '"W"', "'T'", "$(C)", "$(C)", "`C`",
    "${x:-W}", "${x#W}", '"${x:-W}"', '"$(C)"', '"`C`"', "$((1 + W))", '"$((W))"', "$((C) )",
    "a(W|W)", "(W)", "<(C)", "WW", "$x", "case", "in", "esac", "[[", "]]", "\\\n", '\\"', "$W",
]  # fmt: skip
TEXTS = ["a", "it's", '"', ")", "(", "`", "#", "$(", "}", "\\", "\\`", "W", "a b", ";", "]"]


def _made(rng: random.Random) -> str:
    """A line put together from whole pieces, now and then with one character lost or doubled."""
    line = "C"
    for left in range(rng.randint(4, 24), 0, -1):
        places = [i for i, c in enumerate(line) if c in "CWT"]
        if not places:
            break
        at = rng.choice(places)
        among = {"C": COMMANDS, "W": WORDS, "T": TEXTS}[line[at]]
        piece = rng.choice(among if left > 1 else among[:4])
        line = line[:at] + piece + line[at + 1 :]
    line = line.replace("C", MAKES).replace("W", "a").replace("T", "b")
    if rng.random() < 0.3:
        at = rng.randrange(len(line))
        line = line[:at] + line[at] * rng.choice([0, 2]) + line[at + 1 :]
    return line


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


@pytest.mark.parametrize("program", SHELLS)
@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("make", [_line, _made], ids=["pieces", "whole"])
def test_a_line_whose_command_is_not_found_does_not_run_it(
    tmp_path: Path, program: str, seed: int, make: Callable[[random.Random], str]
) -> None:
    rng = random.Random(seed)  # noqa: S311 - lines for a test
    lines = dict.fromkeys(make(rng) for _ in range(6000))
    hidden = [line for line in lines if _hidden(line)]
    # Some are, or nothing is tried; and most are not, or nothing is found.
    assert 40 < len(hidden) < len(lines) / 2
    ran = []
    for line in hidden[:400]:
        subprocess.run(
            [program, "-c", line],
            cwd=tmp_path,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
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
        # What looks like a comment, in an expansion.
        f"echo ${{x:- #}}; {MAKES}",
        # A bracket in a here-document.
        f'echo "$(cat <<E\n)\nE\n{MAKES})"',
        # A substitution in a substitution, in backticks.
        f"echo `echo \\`{MAKES}\\``",
        # What looks like a comment, in arithmetic and in a pattern of ``case``.
        f"(( 1 # $({MAKES}) ))",
        f"if (( 1 # $({MAKES}) )); then :; fi",
        f"case x in y) ;& (b|# $({MAKES})) ) ;; esac",
    ],
)
def test_a_command_behind_a_comment_a_pattern_or_an_escape_is_found_or_refused(line: str) -> None:
    assert not _hidden(line)


@pytest.mark.parametrize(
    ("line", "word"),
    [('rm "ga\\\nte"', "gate"), ('bash -c "rm \\"gate\\""', "gate")],
)
def test_a_word_is_also_read_as_the_command_would_get_it(line: str, word: str) -> None:
    assert ("rm", word) in [command.argv for command in parse(line)]


ORDINARY = [
    "git commit -m \"$(cat <<'EOF'\nfix: its (half) done\n\n# not a comment\nEOF\n)\"",
    "echo \"$(cat <<'EOF'\ntext\nEOF)\"",
    'echo `basename "$file"` "a \\`word\\`"',
    'for f in $(ls *.py); do echo "${f%.py}: $(wc -l < "$f")"; done',
    "x=$(( (1 + a[2]) * 3 )); echo $((2#101)) ${#x} $#",
    'echo "$(git log --format="%h #%s" | head -1)" # it\'s a comment',
    'v="${1:-"$HOME"}"; echo "${v#\'}\'}" "it\'s ${v:-it\'s}"',
    'case "$1" in a|b) echo a;; *) echo b;; esac # why',
    "case $x in # why\n (a|b) run a;;\n # why\n *) run b;;\nesac",
    "for ((i = 0; i < $n; i++)); do run; done # why",
    "(( x = (a + b) * 2 )) && if (( x > 1 )); then f; fi # why",
    "(cd $d && ls) # why",
    "a=($b $c) # why",
    'x="a b" y+=(c); declare -a z=(); f # why',
    "if ! (test $a); then f; fi # why",
    "f() { echo $1; } # why",
    "function f () { echo $1; }; g(){ :; }",
    "[[ $a =~ ^(b|c)(d)$ && ( -f x ) ]] && f # why",
    "time (make $x) # why",
    "awk '{print $1}' f | sed \"s/a/$(printf '%s' b)/\"",
    "echo '$$' \"$$\" /tmp/x.$$ \"'$$'\" && kill $$",
    "diff <(sort a) <(sort b)",
    "bash -c 'ls # why' && eval \"case a in a) ls;; esac\"",
    "names=( # why\na b)",
    "names=({a,b}.txt); { ls {a,b}; }",
    "declare -a names=( # why\na b)",
    "find . \\( -name a -o -name b \\) -print",
    "cat <<EOF\nthe group (a) # and $x's '$$'\nEOF",
]


@pytest.mark.parametrize("line", ORDINARY)
def test_an_ordinary_line_is_not_refused(line: str) -> None:
    refused = ""
    try:
        assert parse(line)
    except ShellSyntaxError as exc:
        refused = str(exc)
    assert not refused


def _by_the_second(line: str) -> list[tuple[str, ...]]:
    """What the second reading finds alone: behind a misread quote it is the only one that looks."""
    found: list[SimpleCommand] = []
    _parse_into(line, found, depth=0, exact=True)
    return [unwrap(command.argv) for command in found]


@pytest.mark.parametrize(
    "line",
    [
        # A quoted word is no reserved one, and what follows is no pattern.
        '"case" x in; (rm gate)',
        "\\case x in; (rm gate)",
        "''case x in; (rm gate)",
        'case x in a) "esac"; (rm gate) ;; esac',
        "case x in a) ''esac; (rm gate) ;; esac",
        # A variable set for the command, behind a reserved word.
        "{ x=a eval 'rm gate'; }",
        "if x=a rm gate; then :; fi",
        # What follows a test or an arithmetic command on its line.
        "if [[ a ]] then rm gate; fi",
        "if ((1)) then rm gate; fi",
        "for ((;;)) do rm gate; done",
        # Two dollars are one expansion, and the quote after a string is a quote of its own.
        "echo \"$$\"''; rm gate",
    ],
)
def test_the_second_reading_sees_by_itself_what_every_shell_runs(line: str) -> None:
    assert ("rm", "gate") in _by_the_second(line)


def test_what_only_the_second_reading_finds_comes_with_the_commands_before_it() -> None:
    # Where a command runs is decided by the ones before it, so it is never given alone.
    argvs = [c.argv for c in parse("cd a; cd b; echo $(( $(rm gate) + 1 ))")]
    last = len(argvs) - 1 - argvs[::-1].index(("rm", "gate"))
    assert argvs[:last].count(("cd", "a")) == 2 and argvs[:last].count(("cd", "b")) == 2


def test_a_pattern_of_case_is_no_command() -> None:
    line = 'case "$1" in\n(gate|b) run a;;\n*) case x in y) z;; esac; c;; esac; last'
    assert _by_the_second(line) == [
        ("case", "$1", "in"),
        ("run", "a"),
        ("case", "x", "in"),
        ("z",),
        ("esac",),
        ("c",),
        ("esac",),
        ("last",),
    ]


FORMS = [
    (shell.TICKS_IN_QUOTES, ['echo "`ls`"', 'x="a`ls`"', 'echo "${x:-`ls`}"', 'echo "$((`ls`))"']),
    (shell.TICKS_IN_QUOTES, ['echo "$(echo "`ls`")"', 'bash -c "echo \\"\\`ls\\`\\""']),
    (shell.TICKS_IN_QUOTES, ['echo "`#"(##`"; rm gate #`"', 'echo "`a`";#"#`"; rm gate #`"']),
    (shell.COMMENT_INSIDE, ["echo $(ls # why\n)", "echo `ls # why`", "cat <(ls # )\n)"]),
    (shell.COMMENT_INSIDE, ['echo "$(: # )\nrm gate)"', "echo $(# why\nls)"]),
    (shell.CASE_INSIDE, ["echo $(case x in a) ls;; esac)", "echo `case x in a) ls;; esac`"]),
    (shell.CASE_INSIDE, ["echo $(if case x\nin a) ls;; esac; then :; fi)"]),
    (shell.CASE_INSIDE, ["echo $(ca\\\nse x in (a) ls)"]),
    (
        shell.ANSI_C_INSIDE,
        ["echo ${x:-$'a'}", "echo \"${x:-$'a'}\"", "echo ${x#$'\\''}; rm gate #'}"],
    ),
    (shell.PID_AND_QUOTE, ["echo $$'\\'; rm gate #'", 'echo $$"a"', "echo $(echo $$'a')"]),
    (shell.PID_AND_QUOTE, ["echo ${x:-$$'a'}"]),
    (shell.EMPTY_INSIDE, ["rm gate``", "``rm gate", "rm ga$()te", "echo $( )#a", "cat <()"]),
    (shell.EMPTY_INSIDE, ["$()case x in; (rm gate)", "``\\\n#; rm gate", "echo $(\n)"]),
    (shell.BRACKET_AMONG_WORDS, ["echo (a)", "ls *(.)", "ls !(a)", "echo x=(# $(rm gate))"]),
    (shell.BRACKET_AMONG_WORDS, ["echo x(a||# $(rm gate))", "echo x(a\n# $(rm gate))"]),
    (shell.BRACKET_AMONG_WORDS, [": > (a|# $(rm gate))", "for f in a (# $(rm gate)); do :; done"]),
    (shell.BRACKET_AMONG_WORDS, ["< (a|# $(rm gate)\n) cat", "> f (# $(rm gate))"]),
    (shell.BRACKET_AMONG_WORDS, ["x=(y=(a) # $(rm gate)\n)", "x=(a y=(b))"]),
    (shell.BRACKET_AMONG_WORDS, ["x=((a||# $(rm gate)))", "x=(a(# $(rm gate)))", "x=a(b)"]),
    (shell.BRACKET_AMONG_WORDS, ["function f (# $(rm gate)) { :; }", "export a x(b)", '"x"=(b)']),
    (shell.BRACKET_AMONG_WORDS, ["case x in a|(# $(rm gate)) ) ;; esac", "echo x()", "x=(a||b)"]),
    (
        shell.BRACKET_AMONG_WORDS,
        ["case x in b(a|# $(rm gate)) ) ;; esac", "'for' ((1))", "if a (b)"],
    ),
    (
        shell.COMMENT_OR_PATTERN,
        ["case x in (a|# $(rm gate)) ) ;; esac", "[[ x = (# $(rm gate)) ]]"],
    ),
    (shell.COMMENT_OR_PATTERN, ["[[ x = (a||# $(rm gate)) ]]"]),
    (shell.BRACKET_AMONG_WORDS, ["case x in a) ;| (b|# $(rm gate)) )"]),
    (shell.BRACE_AND_WORD, ["{rm gate; }", "f() {rm gate}; f", "if {rm gate}; then :; fi"]),
    (shell.BRACE_AND_WORD, ["{ {rm gate} }", "{rm,gate}", "a && x=1\n{rm gate\n}"]),
    (shell.COMMENT_OR_PATTERN, ["case x in (esac|# $(rm gate)) ) ;; esac"]),
    (shell.PID_AND_QUOTE, ["echo \"${x:-$$'}'\\`'\"$'}\"; rm gate #'"]),
    (shell.QUOTE_IN_ARITHMETIC, ["echo $(( '`rm gate`' ))", "echo $((rm 'gate') )", "((a 'b'))"]),
    (shell.CASE_WITHOUT_IN, ["case x\nin a|# b) ls;; esac"]),
]


@pytest.mark.parametrize(
    ("form", "line"), [(form, line) for form, lines in FORMS for line in lines]
)
def test_a_rare_form_is_refused_by_its_name(form: str, line: str) -> None:
    with pytest.raises(ShellSyntaxError) as refused:
        _parse_into(line, [], depth=0, exact=True)
    assert str(refused.value) == form
    with pytest.raises(ShellSyntaxError):
        parse(line)


@pytest.mark.parametrize(
    "line",
    [
        "echo $((1 +\n2))",
        "echo $((1; 2))",
        "((1; 2))",
        # zsh takes what holds half a pair for commands, and runs them.
        "echo $((rm gate ]))",
        'echo "$((rm gate [))"',
        "((rm gate ] [))",
        "echo $((1 + \\\\(2))",
        'echo "$((1 #2))"',
        # zsh ends the command at the line break here, and bash joins the two lines.
        'echo "$((echo a \\\nb) )"',
        "echo ${x:-{a}}",
        'echo "${x:-{}}"',
    ],
)
def test_what_shells_end_in_different_places_is_refused(line: str) -> None:
    with pytest.raises(ShellSyntaxError):
        parse(line)
