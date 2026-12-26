"""The splitter returns the commands a shell would run, and none of the text around them."""

from __future__ import annotations

import pytest

from physgate.hooks.shell import Redirect, ShellSyntaxError, parse, unwrap


def _argvs(command: str) -> list[tuple[str, ...]]:
    return [c.argv for c in parse(command)]


def test_separators_split_commands() -> None:
    assert _argvs("a 1; b 2 && c || d | e |& f\ng") == [
        ("a", "1"),
        ("b", "2"),
        ("c",),
        ("d",),
        ("e",),
        ("f",),
        ("g",),
    ]


def test_quotes_are_removed_and_keep_words_together() -> None:
    assert _argvs("""echo 'a b' "c d" e\\ f""") == [("echo", "a b", "c d", "e f")]


def test_a_heredoc_body_is_not_a_command_and_its_redirects_are_recorded() -> None:
    commands = parse("cat <<'EOF' > out.md\nrm -rf /\nEOF\nls")
    assert [c.argv for c in commands] == [("cat",), ("ls",)]
    assert commands[0].redirects == (Redirect("<<", "EOF"), Redirect(">", "out.md"))


def test_a_tab_stripped_heredoc_ends_at_an_indented_terminator() -> None:
    assert _argvs("cat <<-END\n\tbody\n\tEND\nnext") == [("cat",), ("next",)]


def test_redirections_with_descriptors_are_not_words() -> None:
    commands = parse("run 2>err.log >>out.log 2>&1 &>both <in")
    assert commands[0].argv == ("run",)
    assert [r.op for r in commands[0].redirects] == [">", ">>", ">&", "&>", "<"]
    assert [r.target for r in commands[0].redirects] == ["err.log", "out.log", "1", "both", "in"]


def test_substitutions_and_subshells_are_parsed_as_commands() -> None:
    assert _argvs("echo $(inner a) `tick b` <(proc c) && (sub d)") == [
        ("inner", "a"),
        ("tick", "b"),
        ("proc", "c"),
        ("echo", "$(inner a)", "`tick b`", "<(proc c)"),
        ("sub", "d"),
    ]


@pytest.mark.parametrize(
    "command",
    [
        'echo "`rm f`"',
        'echo "a `rm f` b"',
        'echo "$(ls) `rm f`"',
        'echo "`ls` and `rm f`"',
        # Quotes and escapes of the substitution's own.
        'echo "`rm "f"`"',
        'echo "`echo "x" "y"; rm f`"',
        'echo "`rm \\"f\\"`"',
        # Inside an arithmetic expansion, quoted, bare and in a here-document.
        "echo $(( $(rm f) + 1 ))",
        "echo $(( `rm f` + 1 ))",
        'echo "$(( $(rm f) + 1 ))"',
        'echo "$(( `rm f` + 1 ))"',
        "cat <<EOF\n$(( $(rm f) + 1 ))\nEOF",
        # Two brackets that open together and do not close together: a subshell in a substitution.
        "echo $((rm f) )",
        "echo $((ls); rm f)",
        'echo "$((rm f) )"',
        "cat <<EOF\n$((rm f) )\nEOF",
    ],
)
def test_a_command_run_from_inside_a_quoted_string_or_arithmetic_is_a_command(
    command: str,
) -> None:
    assert ("rm", "f") in _argvs(command)


@pytest.mark.parametrize(
    "command",
    [
        'echo "\\`rm f\\`"',
        "echo '`rm f`'",
        "echo \"$(echo '`rm f`')\"",
        "echo $((1 + 2)) $(( (1 + 2) * 3 ))",
        'echo "$((1 + 2))"',
        'echo "${name} costs $5"',
    ],
)
def test_text_and_plain_arithmetic_run_nothing(command: str) -> None:
    assert {argv[0] for argv in _argvs(command)} == {"echo"}


def test_a_dollar_bracket_escaped_in_quotes_is_still_read_as_a_command() -> None:
    # The shell runs nothing here. It has always been read as a command, and is still.
    assert ("rm", "f") in _argvs('echo "\\$(rm f)"')


def test_the_string_given_to_a_shell_or_eval_is_parsed() -> None:
    assert ("inner", "x") in _argvs("bash -c 'inner x'")
    assert ("inner", "y") in _argvs('sh -ec "inner y"')
    assert ("inner", "z") in _argvs("eval inner z")


def test_a_comment_is_not_a_command() -> None:
    assert _argvs("ls # rm -rf /") == [("ls",)]


def test_variables_and_substitutions_are_marked_dynamic() -> None:
    (cmd,) = [c for c in parse('run "$HOME/x" plain $(date)') if c.argv[0] == "run"]
    assert cmd.dynamic == frozenset({1, 3})


def test_leading_assignments_are_separated_from_the_command() -> None:
    (cmd,) = parse("A=1 B=two run x")
    assert (cmd.assignments, cmd.argv) == (("A=1", "B=two"), ("run", "x"))


def test_a_trailing_ampersand_marks_the_command_as_backgrounded() -> None:
    commands = parse("slow & fast")
    assert [(c.argv, c.background) for c in commands] == [(("slow",), True), (("fast",), False)]


@pytest.mark.parametrize(
    "command", ["(slow) &", "(a; slow) &", "(slow > f) &", "((a); slow) &", "ls; (slow)& fast"]
)
def test_an_ampersand_after_a_group_marks_the_group_as_backgrounded(command: str) -> None:
    commands = parse(command)
    assert [c.argv for c in commands if c.background] == [("slow",)]


@pytest.mark.parametrize(
    "command",
    [
        "(a) && b",
        "(a)\nb",
        "(a) | b",
        "(a) > f 2>&1",
        "case x in a) b ;& c) d ;; esac",
        "case x in a) b ;;& c) d ;; esac",
    ],
)
def test_a_group_nothing_sends_to_the_background_is_not_marked(command: str) -> None:
    assert not any(c.background for c in parse(command))


def test_a_redirection_forced_the_way_zsh_writes_it_names_the_file_in_both_readings() -> None:
    (cmd,) = parse("echo x >! out a")
    assert cmd.redirects == (Redirect(">", "!"), Redirect(">", "out"))
    # bash writes a file named ``!`` and hands the command the next word.
    assert cmd.argv == ("echo", "x", "out", "a")
    for op in (">", ">>", "&>", "&>>", ">&"):
        (spaced,) = parse(f"echo x {op}! out")
        (glued,) = parse(f"echo x {op}!out")
        assert spaced.redirects == (Redirect(op, "!"), Redirect(op, "out"))
        assert glued.redirects == (Redirect(op, "!out"), Redirect(op, "out"))
    (cmd,) = parse("echo x >!{a,b}")
    assert cmd.redirects[1].alternatives == ("a", "b")


def test_only_a_bare_mark_right_after_an_output_redirection_forces_it() -> None:
    for command in ("cat <! out", "echo x > '!' out", "echo x > ! out", "echo x >\\! out"):
        (cmd,) = parse(command)
        assert [r.target for r in cmd.redirects] == ["!"], command


def test_wrappers_are_unwrapped_to_the_command_they_run() -> None:
    assert unwrap(("env", "-u", "X", "A=1", "nice", "-n", "5", "git", "log")) == ("git", "log")
    assert unwrap(("/usr/bin/env", "command", "exec", "git")) == ("git",)


@pytest.mark.parametrize(
    "command",
    ['echo "open', "echo 'open", "echo $(open", "echo `open", "cat <<EOF\nbody", "cat <<", "run >"]
    + ['echo "a ` b"', "echo $((1 + 2)", 'echo "$((a) "'],
)
def test_what_cannot_be_split_with_confidence_raises(command: str) -> None:
    with pytest.raises(ShellSyntaxError):
        parse(command)
