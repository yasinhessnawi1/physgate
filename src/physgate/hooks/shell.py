"""Split a shell command into the simple commands it would run.

This is not a shell. It exists so that a check can look at *commands* — the word
in command position and its arguments — and never at text. A hook that matches
text refuses documents about the thing it forbids: this machine's own
commit-flag hook refused a heredoc that wrote a spec mentioning the flag.
So the body of a heredoc, a quoted argument to another program and a comment
are never words a check sees as a command, while a command substitution, a
subshell and the string handed to ``sh -c`` or ``eval`` are parsed as the
commands they are. A heredoc's body is kept, as text, on its redirection: it is
the program's input, which a check may judge as text. What the shell itself runs
from it is parsed as commands: every substitution in a body whose delimiter is
unquoted, and the whole body (or a here-string) when it is a shell's own script.

What it cannot model it refuses to guess about: an unterminated quote, a
substitution with no end, a heredoc with no terminator all raise, and the caller
refuses the call. A word whose value is only known at run time (a variable, a
substitution) is marked dynamic, so a check can refuse when the dynamic part is
the part that matters. A word the shell expands before the command sees it (an
unquoted ``*``, ``?``, ``[`` or a ``{a,b}`` pattern) is marked expanding for the same
reason: what it becomes depends on the files present, or is not the word written.

Two expansions do not depend on anything outside the command, so they are done here
exactly rather than left as unknowns: ANSI-C quoting (``$'…'``) is decoded to the bytes
the shell would pass, and a brace pattern is expanded to every word it becomes, up to
:data:`BRACE_LIMIT` words (beyond that the word is recorded as unbounded, and a check
decides what that means for it).
"""

from __future__ import annotations

import itertools
import os
import re
from collections.abc import Mapping

from physgate.hooks.exceptions import UndecidableError

_SEPARATORS = ("&&", "||", "|&", ";;", ";", "|", "&", "\n", "(", ")")
_REDIRECTS = ("<<<", "<<-", "&>>", "<<", ">>", ">|", "<>", "&>", ">&", "<&", ">", "<")
#: The output redirections zsh also takes with a ``!`` right after them (``>! file``), which
#: writes the file whatever ``noclobber`` says. bash reads the same ``!`` as the file's name.
_FORCED_BY_ZSH = frozenset({">", ">>", "&>", "&>>", ">&"})
#: Programs that run their arguments as a command.
_RUNS_ITS_ARGUMENTS = {"env", "command", "exec", "nohup", "time", "builtin", "sudo", "nice"}
_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "mksh", "ksh93"}
_KSH = {"ksh", "mksh", "ksh93"}
#: Script files that are the shell's own standard input.
_STDIN_FILES = {"/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"}
#: The shells, for a check that looks for one among another program's words.
SHELLS = frozenset(_SHELLS)
#: Reserved words that may start a command and are followed by the command they govern:
#: ``{ git …; }``, ``if git …``, ``then git …``, ``! git …``, ``coproc git …``. ``function``
#: is followed by the function's name before its body.
_RESERVED_PREFIXES = {"{", "!", "if", "then", "elif", "else", "do", "while", "until", "coproc"}
#: The builtins whose arguments may be an array's assignment: ``declare -a x=(a b)``.
_DECLARERS = frozenset({"declare", "local", "typeset", "export", "readonly"})
#: A word that ends where an array's words begin.
_ARRAY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
#: Unquoted text that the shell turns into other words: a glob, or a brace expansion.
#: Quoted characters are blanked to NUL before this is matched, so they never count.
_EXPANDS = re.compile(r"[*?\[]|\{[^{}]*(,|\.\.)[^{}]*\}")


#: The most words one brace pattern is expanded to. Beyond it, the word is unbounded.
BRACE_LIMIT = 1024
#: The escapes of ANSI-C quoting that stand for one fixed character.
_ANSI_C_SIMPLE = {
    "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r",
    "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?",
}  # fmt: skip
_ANSI_C_NUMERIC = {"x": (16, 2), "u": (16, 4), "U": (16, 8)}
_SEQUENCE = re.compile(r"(-?\d+)\.\.(-?\d+)(?:\.\.(-?\d+))?|(.)\.\.(.)(?:\.\.(-?\d+))?")
#: The shells whose reading of a word is followed, each as a decoding of ANSI-C quoting:
#: bash 4.2 and later; bash before 4.2 (macOS's 3.2), which keeps ``\u`` and ``\U``
#: as written; zsh, which drops the backslash of an escape it does not know; and dash,
#: which has no ANSI-C quoting, so ``$'x'`` is ``$`` followed by a quoted ``x``.
SHELL_READINGS = ("bash", "bash-3", "zsh", "dash")


class ShellSyntaxError(UndecidableError):
    """The command could not be split with confidence."""


class Redirect:
    """A redirection: the operator and its target word (a heredoc's delimiter).

    ``braces`` is every word an unquoted brace pattern in the target becomes, empty when
    it has none, or ``None`` when there are more than :data:`BRACE_LIMIT`. ``body`` is a
    here-document's text, the lines between the operator's line and its terminator, as
    the command reads them on its standard input; ``None`` for any other redirection.
    """

    __slots__ = ("alternatives", "body", "expands", "op", "target")

    def __init__(
        self,
        op: str,
        target: str,
        alternatives: tuple[str, ...] | None = (),
        body: str | None = None,
    ) -> None:
        """The operator and its target."""
        self.op = op
        self.target = target
        self.alternatives = alternatives
        self.body = body
        #: True for a here-document whose delimiter is unquoted, and for a here-string:
        #: the shell expands variables in that text before the program reads it.
        self.expands = op == "<<<"

    def __eq__(self, other: object) -> bool:
        """Equal when operator and target are."""
        return isinstance(other, Redirect) and (self.op, self.target) == (other.op, other.target)

    def __hash__(self) -> int:
        """Hash on operator and target."""
        return hash((self.op, self.target))

    def __repr__(self) -> str:
        """For test output."""
        return f"Redirect(op={self.op!r}, target={self.target!r})"


class SimpleCommand:
    """One command as the shell would run it."""

    __slots__ = (
        "alternatives", "argv", "assignments", "background", "dynamic", "expanding", "redirects",
    )  # fmt: skip

    def __init__(
        self,
        argv: tuple[str, ...],
        assignments: tuple[str, ...] = (),
        redirects: tuple[Redirect, ...] = (),
        dynamic: frozenset[int] = frozenset(),
        background: bool = False,
        expanding: frozenset[int] = frozenset(),
        alternatives: Mapping[int, tuple[str, ...] | None] | None = None,
    ) -> None:
        """The words, and what the shell does around them.

        ``braces`` maps the index of each word with an unquoted brace pattern to every
        word it becomes, or to ``None`` when there are more than :data:`BRACE_LIMIT`.
        """
        self.argv = argv
        self.assignments = assignments
        self.redirects = redirects
        self.dynamic = dynamic
        self.background = background
        self.expanding = expanding
        self.alternatives: Mapping[int, tuple[str, ...] | None] = alternatives or {}

    def __repr__(self) -> str:
        """For test output."""
        return f"SimpleCommand(argv={self.argv!r}, background={self.background!r})"


class _Builder:
    __slots__ = (
        "alternatives", "dynamic", "expanding", "forced", "pending_redirect", "redirects", "words",
    )  # fmt: skip

    def __init__(self) -> None:
        self.words: list[str] = []
        self.dynamic: set[int] = set()
        self.expanding: set[int] = set()
        self.alternatives: dict[int, tuple[str, ...] | None] = {}
        self.redirects: list[Redirect] = []
        self.pending_redirect: str | None = None
        #: The redirection whose operator an unquoted ``!`` followed, until zsh's target is read.
        self.forced: str | None = None

    def add(
        self,
        word: str,
        is_dynamic: bool,
        expands: bool = False,
        alternatives: tuple[str, ...] | None = (),
    ) -> None:
        if self.pending_redirect is not None:
            self.redirects.append(Redirect(self.pending_redirect, word, alternatives))
            self.pending_redirect = None
            if self.forced is not None and word != "!":
                # ``>!file``: a file named ``!file`` to bash, and ``file`` to zsh.
                self._force(word[1:], alternatives and tuple(a[1:] for a in alternatives))
            return
        if self.forced is not None:
            # ``>! file``: written by zsh, and a word of the command to bash. It is both here,
            # so a check judges it either way.
            self._force(word, alternatives)
        if is_dynamic:
            self.dynamic.add(len(self.words))
        if expands:
            self.expanding.add(len(self.words))
        if alternatives != ():
            self.alternatives[len(self.words)] = alternatives
        self.words.append(word)

    def _force(self, word: str, alternatives: tuple[str, ...] | None) -> None:
        """Record ``word`` as the file zsh writes for the redirection a ``!`` followed."""
        assert self.forced is not None  # noqa: S101 - both callers have looked
        self.redirects.append(Redirect(self.forced, word, alternatives))
        self.forced = None

    def finish(self, background: bool, exact: bool) -> SimpleCommand | None:
        """The command, or ``None`` where there is none.

        In the second reading (``exact``) an assignment behind a reserved word is one as well:
        ``{ A=1 git …`` and ``if A=1 git …`` run ``git`` with ``A`` set.
        """
        if self.pending_redirect is not None:
            msg = f"a redirection {self.pending_redirect!r} with no target"
            raise ShellSyntaxError(msg)
        first = len(self.words) - len(_behind_reserved(self.words)) if exact else 0
        i = first
        while i < len(self.words) and _is_assignment(self.words[i]):
            i += 1
        assignments = self.words[first:i]
        argv = (*self.words[:first], *self.words[i:])
        # Where each word that stays stands in ``argv``.
        now = {n: n if n < first else n - (i - first) for n in range(len(self.words))}
        now = {n: at for n, at in now.items() if n < first or n >= i}
        dynamic = frozenset(now[n] for n in self.dynamic if n in now)
        expanding = frozenset(now[n] for n in self.expanding if n in now)
        alternatives = {now[n]: b for n, b in self.alternatives.items() if n in now}
        if not argv and not assignments and not self.redirects:
            return None
        return SimpleCommand(
            argv,
            tuple(assignments),
            tuple(self.redirects),
            dynamic,
            background,
            expanding,
            alternatives,
        )


def _is_assignment(word: str) -> bool:
    """``NAME=value``, or ``NAME+=value``, which appends."""
    name, eq, _ = word.partition("=")
    name = name.removesuffix("+")
    return bool(eq) and bool(name) and name.replace("_", "a").isalnum() and not name[0].isdigit()


def _matching(text: str, start: int, open_: str, close: str) -> int:
    """Index of the ``close`` matching the ``open_`` before ``start``, quote-aware."""
    depth, i = 1, start
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                break
            i = end + 1
            continue
        if c == '"':
            i = _end_of_double(text, i + 1) + 1
            continue
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    msg = f"no closing {close!r}"
    raise ShellSyntaxError(msg)


def _end_of_double(text: str, i: int) -> int:
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == '"':
            return i
        if text.startswith("$(", i):
            i = _matching(text, i + 2, "(", ")") + 1
            continue
        i += 1
    msg = "an unterminated double quote"
    raise ShellSyntaxError(msg)


#: The rare forms the second reading refuses. Each is one that shells, or this reader, end or run
#: in different ways, and each can be written another way.
TICKS_IN_QUOTES = "backticks inside double quotes: write $(...) there"
COMMENT_INSIDE = "a comment inside a substitution"
CASE_INSIDE = "a 'case' inside a substitution"
ANSI_C_INSIDE = "a $'...' inside a ${...}"
PID_AND_QUOTE = "$$ directly before a quote"
QUOTE_IN_ARITHMETIC = "a single quote after a (( or a $((, where it may quote nothing"
EMPTY_INSIDE = "a substitution with no command in it"
BRACKET_AMONG_WORDS = "an unquoted ( among a command's words"
COMMENT_OR_PATTERN = "a '#' inside a pattern or a [[ ]], a comment in some shells only"
BRACE_AND_WORD = "a '{' at the start of a command with no space after it, a group in zsh only"
CASE_WITHOUT_IN = "a 'case' whose 'in' is not on its line"


def parse(command: str) -> list[SimpleCommand]:
    """Every simple command ``command`` would run, nested ones included.

    The command is read twice, and what either reading finds is returned: a check refuses what
    it would refuse in either. The first reading (:func:`first_reading`) ends a quoted string or
    a substitution at the first character that could end it. The second follows the shell's own
    rules for where each ends (:func:`_expansion_end`), and gives a word the text the command
    would receive. It does not follow every form: it refuses the rare ones above. A line is read
    from the left, so up to the first of them the reading is the shell's, and the form is met
    where it stands, not where a misread quote left it.

    Raises:
        ShellSyntaxError: the command cannot be split with confidence, by either reading.
    """
    out = first_reading(command)
    seen = {_as_told(c) for c in out}
    again: list[SimpleCommand] = []
    _parse_into(command, again, depth=0, exact=True)
    if any(_as_told(c) not in seen for c in again):
        # Whole and in its own order: a command is judged where the ones before it leave the
        # shell, so one that only this reading finds says nothing alone.
        out += again
    return out


def first_reading(command: str) -> list[SimpleCommand]:
    """The commands the first reading of :func:`parse` finds, and no more.

    For a rule that leaves a command nothing can split to others, and still has to look at one
    that only the second reading refuses.

    Raises:
        ShellSyntaxError: this reading cannot split the command.
    """
    out: list[SimpleCommand] = []
    _parse_into(command, out, depth=0)
    return out


def _refused(form: str) -> ShellSyntaxError:
    return ShellSyntaxError(form)


def _as_told(cmd: SimpleCommand) -> tuple[object, ...]:
    """All a check can see of ``cmd``."""
    return (
        cmd.argv,
        cmd.assignments,
        tuple((r.op, r.target, r.alternatives, r.body, r.expands) for r in cmd.redirects),
        cmd.dynamic,
        cmd.background,
        cmd.expanding,
        tuple(sorted(cmd.alternatives.items())),
    )


def _starts_with(words: list[str], *kept: str | None) -> bool:
    """Whether ``words`` are ``kept`` (``None``: any word), behind nothing but reserved words.

    Each as it is written: a word with a quote in it is no reserved one.
    """
    first = len(words) - len(kept)
    return (
        first >= 0
        and all(w in _RESERVED_PREFIXES or w == "time" for w in words[:first])
        and all(k is None or w == k for w, k in zip(words[first:], kept, strict=True))
    )


def _behind_reserved(words: list[str]) -> list[str]:
    """``words`` without the reserved words in front of them."""
    return list(itertools.dropwhile(_RESERVED_PREFIXES.__contains__, words))


#: A ``${…}`` that trims, replaces or changes case: in it a single quote quotes, also where the
#: whole is in a double-quoted string.
_PATTERN_FORM = re.compile(r"[\w@*#?!$-]+?(?:\[[^]]*\])?[#%/^,].*", re.DOTALL)
#: What no arithmetic on one line holds: a ``#`` there follows the base of a number (``16#ff``).
_NO_ARITHMETIC = re.compile(r"[;\n\\]|(?<![0-9A-Za-z_}$)`])#")
#: What a backslash leaves of these in a backtick substitution, and with ``"`` in a string.
_UNESCAPED = re.compile(r"\\([$`\\])")
_UNESCAPED_QUOTED = re.compile(r"\\([$`\"\\])")


def _expansion_end(text: str, i: int, quoted: bool) -> int:
    """The index past the expansion that starts at ``i``, or past the one character there."""
    if text[i] == "`":
        return _backtick_end(text, i + 1) + 1
    if text.startswith("$((", i):
        close = _arithmetic_end(text, i + 3)
        if close is not None:
            return close
        end = _substitution_end(text, i + 2)
        if quoted and "\\\n" in text[i:end]:
            msg = (
                "a line continued in a quoted $((...) ...), which zsh ends there and bash does not"
            )
            raise ShellSyntaxError(msg)
        return end + 1
    if text.startswith("$(", i):
        return _substitution_end(text, i + 2) + 1
    if text.startswith("${", i):
        return _parameter_end(text, i + 2, quoted) + 1
    if text.startswith("$$", i):
        if not quoted and text[i + 2 : i + 3] in ("'", '"'):
            raise _refused(PID_AND_QUOTE)
        return i + 2
    return i + 1


def _backtick_end(text: str, i: int) -> int:
    """The index of the backtick that ends the substitution whose text starts at ``i``.

    The first that is not escaped, whatever quotes or comments stand before it.
    """
    while i < len(text) and text[i] != "`":
        i += 2 if text[i] == "\\" else 1
    if i >= len(text):
        msg = "an unterminated backtick"
        raise ShellSyntaxError(msg)
    return i


def _string_end(text: str, i: int) -> int:
    """The index of the quote that ends the double-quoted string whose text starts at ``i``."""
    while i < len(text) and text[i] != '"':
        if text[i] == "\\":
            i += 2
            continue
        end = _expansion_end(text, i, quoted=True)
        # In a ``$( … )`` the quoting starts anew, and a backtick there is as good as outside.
        if text[i] == "`" or (text.startswith(("${", "$(("), i) and "`" in text[i:end]):
            raise _refused(TICKS_IN_QUOTES)
        i = end
    if i >= len(text):
        msg = "an unterminated double quote"
        raise ShellSyntaxError(msg)
    return i


def _single_end(text: str, i: int) -> int:
    """The index of the quote that ends the single-quoted string whose text starts at ``i``."""
    end = text.find("'", i)
    if end < 0:
        msg = "an unterminated single quote"
        raise ShellSyntaxError(msg)
    return end


def _parameter_end(text: str, i: int, quoted: bool) -> int:
    """The index of the brace that ends the ``${`` whose text starts at ``i``."""
    singles = not quoted or _PATTERN_FORM.fullmatch(text, i) is not None
    while i < len(text) and text[i] != "}":
        if text[i] == "\\":
            i += 2
        elif text[i] == '"':
            i = _string_end(text, i + 1) + 1
        elif text[i] == "'" and singles:
            i = _single_end(text, i + 1) + 1
        elif text.startswith("$'", i):
            raise _refused(ANSI_C_INSIDE)
        elif text.startswith(("$$'", '$$"'), i):
            raise _refused(PID_AND_QUOTE)
        elif text[i] == "{":
            msg = "a brace in a ${...}, which bash ends at the next closing brace and zsh does not"
            raise ShellSyntaxError(msg)
        else:
            i = _expansion_end(text, i, quoted)
    if i >= len(text):
        msg = "a ${ with no closing brace"
        raise ShellSyntaxError(msg)
    return i


def _arithmetic_end(text: str, i: int, loop: bool = False) -> int | None:
    """The index past the two brackets that end the ``$((`` or ``((`` whose text starts at ``i``.

    ``None`` where they do not stand together: that is no arithmetic. The shells then read
    ``$((cmd) …)`` as a substitution that starts with a subshell. ``loop`` is for a ``for ((``,
    whose three parts a ``;`` stands between.

    Raises:
        ShellSyntaxError: what stands between is no arithmetic that shells agree on. Each then
            tries it as a subshell in a substitution, by rules of its own.
    """
    start, depth, squares = i, 0, 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == '"':
            i = _string_end(text, i + 1) + 1
        elif text[i] == "'":
            raise _refused(QUOTE_IN_ARITHMETIC)
        elif text[i] in "[]" or (text[i] == ")" and not depth and squares):
            squares += 1 if text[i] == "[" else -1
            if squares < 0 or text[i] == ")":
                msg = "a square bracket without its other in a $((...)), which zsh runs as commands"
                raise ShellSyntaxError(msg)
            i += 1
        elif text[i] == ")" and not depth:
            if not text.startswith(")", i + 1):
                return None
            held = text[start:i].replace(";", " ") if loop else text[start:i]
            if _NO_ARITHMETIC.search(held):
                msg = "a $((...)) with a line break, a ';', a backslash or a comment in it"
                raise ShellSyntaxError(msg)
            return i + 2
        elif text[i] in "()":
            depth += 1 if text[i] == "(" else -1
            i += 1
        else:
            i = _expansion_end(text, i, quoted=True)
    return None


def _substitution_end(text: str, i: int) -> int:
    """The index of the bracket that ends the ``$(`` whose text starts at ``i``.

    A quoted string and a here-document's body hold no bracket that counts. Nor does a comment or
    a pattern of ``case``, and those are not looked for: what this ends inside or after one still
    holds its start, and :func:`_parse_into` refuses it there.
    """
    depth = 0
    heredocs: list[tuple[str, bool]] = []
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
        elif c == ")" and not depth:
            return i
        elif c in "()":
            depth += 1 if c == "(" else -1
            i += 1
        elif c == "\n" and heredocs:
            i = _past_bodies(text, i + 1, heredocs)
            heredocs = []
        elif text.startswith("<<", i) and not text.startswith("<<<", i):
            opened = re.compile(r"<<(-?)[ \t]*([^\s;&|<>()]*)").match(text, i)
            assert opened is not None  # noqa: S101 - it starts with the operator
            heredocs.append((re.sub(r"['\"\\]", "", opened[2]), bool(opened[1])))
            i = opened.end()
        elif text.startswith("<<<", i):
            i += 3
        elif c == "'":
            i = _single_end(text, i + 1) + 1
        elif c == '"':
            i = _string_end(text, i + 1) + 1
        elif text.startswith("$'", i):
            i = _end_of_ansi_c(text, i + 2) + 1
        else:
            i = _expansion_end(text, i, quoted=False)
    msg = "no closing ')'"
    raise ShellSyntaxError(msg)


def _past_bodies(text: str, i: int, heredocs: list[tuple[str, bool]]) -> int:
    """The index past the bodies of ``heredocs``, which start at ``i``.

    A terminator the substitution's own bracket follows ends the last one too, as in bash.
    """
    for delimiter, strips_tabs in heredocs:
        tabs = r"\t*" if strips_tabs else ""
        ended = re.compile(rf"^{tabs}{re.escape(delimiter)}(\n|\Z|(?=\)))", re.MULTILINE)
        found = ended.search(text, i)
        if found is None:
            msg = f"a heredoc whose terminator {delimiter!r} never comes"
            raise ShellSyntaxError(msg)
        i = found.end()
    return i


def _run_in_text(text: str, out: list[SimpleCommand], depth: int, *, string: bool) -> str:
    """Parse what the shell runs in ``text``, and return ``text`` as the command would get it.

    ``text`` is what a double-quoted string (``string``), a here-document, an arithmetic
    expansion or a ``${…}`` holds. A substitution stays in what is returned as it is written,
    since what it prints is not known.
    """
    escapes = _UNESCAPED_QUOTED if string else _UNESCAPED
    kept = ""
    i = 0
    while i < len(text):
        if text[i] == "\\":
            pair = text[i : i + 2]
            kept += "" if pair == "\\\n" else escapes.sub(r"\1", pair)
            i += 2
            continue
        after = i + 2 if text.startswith("${", i) else _expansion_end(text, i, quoted=True)
        _run_one(text[i:after], out, depth)
        kept += text[i:after]
        i = after
    return kept


def _run_one(piece: str, out: list[SimpleCommand], depth: int) -> None:
    """Parse what the one expansion ``piece`` runs, if it is one that runs anything."""
    if piece.startswith("$((") and _arithmetic_end(piece, 3) == len(piece):
        _run_in_text(piece[3:-2], out, depth, string=False)
        return
    if len(piece) > 1 and piece[0] == "`":
        script = _UNESCAPED.sub(r"\1", piece[1:-1])
    elif piece.startswith(("$(", "<(", ">(")):
        script = piece[2:-1]
    else:
        return
    before = len(out)
    _parse_into(script, out, depth + 1, exact=True, inside=True)
    if len(out) == before:
        raise _refused(EMPTY_INSIDE)


def _parse_into(  # noqa: C901 - one branch per piece of syntax
    text: str,
    out: list[SimpleCommand],
    depth: int,
    exact: bool = False,
    inside: bool = False,
) -> None:
    """Add the commands ``text`` runs to ``out``.

    ``exact`` is the second reading of :func:`parse`; ``inside`` says that ``text`` is what a
    substitution holds, and not a script of its own.
    """
    if depth > 8:
        msg = "nesting too deep to follow"
        raise ShellSyntaxError(msg)
    cmd = _Builder()
    mine: list[SimpleCommand] = []
    word, word_dynamic, in_word = "", False, False
    # The word as the shell sees its quoting: unquoted characters as written, every quoted,
    # escaped or substituted character blanked, so only unquoted text can count as expanding.
    bare = ""
    # Each ANSI-C quote in the word: where its bash reading sits, and every shell's reading.
    quotes: list[tuple[int, int, dict[str, str]]] = []
    heredocs: list[tuple[str, bool, bool, Redirect]] = []
    after_group = False
    # The rest is the second reading's. How many ``case`` are open, and the pattern of one: next
    # (``due``), or under way. A pattern is no command, and its words are neither run nor opened.
    cases, pattern = 0, ""
    # The command's words as they are written, and where the one under way began.
    spelt: list[str] = []
    began = 0
    # Whether an array's words are under way, and how many brackets are open in a ``[[ ]]``.
    array, test = False, -1
    i = 0

    def end_word() -> None:
        nonlocal word, word_dynamic, in_word, bare, quotes, cases, pattern, test
        if in_word:
            alternatives = _alternatives(word, bare, quotes)
            before = len(cmd.words)
            cmd.add(word, word_dynamic, _EXPANDS.search(bare) is not None, alternatives)
            if len(cmd.words) > before:
                spelt.append(text[began:i].replace("\\\n", ""))
            opened = _behind_reserved(spelt)
            if exact and not (pattern or array) and len(opened) == 1 and opened[0][:1] == "{":
                raise _refused(BRACE_AND_WORD)
            if exact and inside and _starts_with(spelt, "case"):
                raise _refused(CASE_INSIDE)
            if exact and _starts_with(spelt, "case", None, "in"):
                word, in_word = "", False
                end_command()
                cases, pattern = cases + 1, "due"
            elif cases and spelt == ["esac"] and pattern != "under way":
                cases, pattern = cases - 1, ""
            elif exact and _starts_with(spelt, "[["):
                test = 0
            elif spelt[-1:] == ["]]"] and not test:
                test = -1
                word, in_word = "", False
                end_command()  # ``if [[ a ]] then b``: what follows is a command of its own
        word, word_dynamic, in_word, bare, quotes = "", False, False, "", []

    def end_command(background: bool = False) -> None:
        nonlocal cmd
        end_word()
        if exact and _starts_with(spelt, "case", None):
            raise _refused(CASE_WITHOUT_IN)
        done = cmd.finish(background, exact)
        if done is not None:
            out.append(done)
            mine.append(done)
        elif background and after_group and mine:
            # ``( … ) &``: the bracket ended the group's last command, and the ``&`` sends the
            # whole group to the background. One command marked is enough to say so.
            mine[-1].background = True
        cmd = _Builder()
        spelt.clear()

    def takes_a_bracket(defines: bool) -> bool:
        """Whether a bracket that opens here belongs to the shell's syntax, and not to a word."""
        nonlocal array, pattern, test
        if test >= 0:
            test += 1
            return True
        if array or pattern == "under way" or cmd.redirects or cmd.pending_redirect:
            return False
        now = [text[began:i].replace("\\\n", "")] if in_word else []
        before = _behind_reserved([*spelt, *now])
        if now and _ARRAY.fullmatch(now[0]):
            array = before[0] in _DECLARERS or all(_is_assignment(w) for w in before)
            return array
        if pattern and not before:
            pattern = "under way"
            return True
        named = before[1:] if before[:1] == ["function"] else before
        return not before or before == ["time"] or (defines and len(named) == 1)

    while i < len(text):
        c = text[i]
        if not in_word:
            began = i
        if c == "\\" and i + 1 < len(text):
            if text[i + 1] != "\n":
                word += text[i + 1]
                bare += "\0"
                in_word = True
            i += 2
            continue
        if c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                msg = "an unterminated single quote"
                raise ShellSyntaxError(msg)
            word += text[i + 1 : end]
            bare += "\0" * (end - i - 1)
            in_word, i = True, end + 1
            continue
        if exact and c == '"':
            end = _string_end(text, i + 1)
            inner = text[i + 1 : end]
            word_dynamic = word_dynamic or "`" in inner or "$" in inner
            inner = _run_in_text(inner, out, depth, string=True)
            word += inner
            bare += "\0" * len(inner)
            in_word, i = True, end + 1
            continue
        if exact and (
            c == "`"
            or text.startswith(("$(", "${"), i)
            or (c in "<>" and text[i + 1 : i + 2] == "(")
        ):
            if c in "<>":
                end = _substitution_end(text, i + 2) + 1
            else:
                end = _expansion_end(text, i, quoted=False)
            piece = text[i:end]
            word_dynamic = True
            if text.startswith("${", i):
                _run_in_text(piece[2:-1], out, depth, string=False)
            else:
                _run_one(piece, out, depth)
            word += piece
            bare += "\0" * len(piece)
            in_word, i = True, end
            continue
        if c == '"':
            end = _end_of_double(text, i + 1)
            inner = text[i + 1 : end]
            for start in _substitution_starts(inner):
                close = _matching(inner, start + 2, "(", ")")
                _parse_into(inner[start + 2 : close], out, depth + 1)
                word_dynamic = True
            if "`" in inner or "$" in inner:
                word_dynamic = True
            word += inner
            bare += "\0" * len(inner)
            in_word, i = True, end + 1
            continue
        if c == "`":
            end = text.find("`", i + 1)
            if end < 0:
                msg = "an unterminated backtick"
                raise ShellSyntaxError(msg)
            _parse_into(text[i + 1 : end], out, depth + 1)
            word += text[i : end + 1]
            bare += "\0" * (end + 1 - i)
            word_dynamic = in_word = True
            i = end + 1
            continue
        if c == "$" and text.startswith("'", i + 1):
            # ANSI-C quoting: decoded, so the word is the one the command receives.
            end = _end_of_ansi_c(text, i + 2)
            readings = ansi_c_readings(text[i + 2 : end])
            decoded = readings["bash"]
            quotes.append((len(word), len(word) + len(decoded), readings))
            word += decoded
            bare += "\0" * len(decoded)
            in_word, i = True, end + 1
            continue
        if c == "$" and text.startswith("$((", i):
            after = min(_matching(text, i + 3, "(", ")") + 2, len(text))
            word += text[i:after]
            bare += "\0" * (after - i)
            word_dynamic = in_word = True
            i = after
            continue
        if c == "$" and text.startswith("$(", i) or c in "<>" and text.startswith("(", i + 1):
            close = _matching(text, i + 2, "(", ")")
            _parse_into(text[i + 2 : close], out, depth + 1)
            word += text[i : close + 1]
            bare += "\0" * (close + 1 - i)
            word_dynamic = in_word = True
            i = close + 1
            continue
        if c == "$" and text.startswith('"', i + 1):
            # bash's locale-translated string: in the C locale, and whenever no catalogue
            # holds it, it is the double-quoted string itself.
            i += 1
            continue
        if c == "$":
            end = _expansion_end(text, i, quoted=False) if exact else i + 1
            word += text[i:end]
            bare += "\0" * (end - i)
            word_dynamic = in_word = True
            i = end
            continue
        if exact and c == "#" and not in_word and (inside or test >= 0 or pattern == "under way"):
            raise _refused(COMMENT_INSIDE if inside else COMMENT_OR_PATTERN)
        if c == "#" and not in_word:
            newline = text.find("\n", i)
            i = len(text) if newline < 0 else newline
            continue
        if c in " \t":
            end_word()
            i += 1
            continue
        redirect = _redirect_at(text, i, word if in_word else "")
        if redirect is not None:
            op, length, fd_in_word = redirect
            if fd_in_word:
                word, in_word, bare = "", False, ""
            end_word()
            cmd.pending_redirect = op
            i += length
            cmd.forced = op if op in _FORCED_BY_ZSH and text.startswith("!", i) else None
            if op in ("<<", "<<-"):
                while i < len(text) and text[i] in " \t":
                    i += 1
                delimiter_start = i
                while i < len(text) and text[i] not in " \t\n;&|<>()":
                    i += 1
                raw = text[delimiter_start:i]
                if not raw:
                    msg = "a heredoc with no delimiter"
                    raise ShellSyntaxError(msg)
                delimiter = raw.replace("'", "").replace('"', "").replace("\\", "")
                cmd.add(delimiter, False)
                # A quoted delimiter leaves the body as written; an unquoted one lets the
                # shell run every substitution in it.
                expands = delimiter == raw
                heredocs.append((delimiter, op == "<<-", expands, cmd.redirects[-1]))
            continue
        sep = next((s for s in _SEPARATORS if text.startswith(s, i)), None)
        definition = re.compile(r"\(\s*\)").match(text, i) if sep == "(" else None
        if exact and sep == "(":
            loop = _starts_with(spelt, "for")
            starts = not in_word and not pattern and not array and test < 0
            if text.startswith("((", i) and starts and (loop or not _behind_reserved(spelt)):
                closed = _arithmetic_end(text, i + 2, loop)
                if closed is not None:
                    _run_in_text(text[i + 2 : closed - 2], out, depth, string=False)
                    if not loop:
                        cmd.add("((", False)
                    end_command()
                    after_group, i = True, closed
                    continue
            if not takes_a_bracket(definition is not None):
                raise _refused(BRACKET_AMONG_WORDS)
        elif exact and sep == ")":
            end_word()  # while it is still known to be an array's
            array, test = False, max(test - 1, 0) if test >= 0 else -1
        elif sep is not None and sep != "\n" and array:
            raise _refused(BRACKET_AMONG_WORDS)
        if pattern and sep in ("|", ")"):
            end_word()
            if pattern and sep == ")":
                cmd, pattern = _Builder(), ""
                spelt.clear()
                i += 1
                continue
            if pattern:
                pattern = "under way"
                i += 1
                continue
        if definition is not None:
            end_word()
            if len(cmd.words) == 1 and not cmd.redirects:
                # ``name () { …; }`` defines a function: recorded as ``function name``, so a
                # check can see which command it shadows. Its body is parsed as it comes.
                cmd.words.insert(0, "function")
                end_command()
                i = definition.end()
                continue
        if sep is not None:
            end_command(background=sep == "&")
            after_group = sep == ")"
            if cases and text.startswith((";;", ";&", ";|"), i):
                pattern = "due"
            i += len(sep)
            if sep == "\n" and heredocs:
                i = _read_heredoc_bodies(text, i, heredocs, out, depth, exact)
                heredocs = []
            continue
        word += c
        bare += c
        in_word = True
        i += 1
    if heredocs:
        msg = "a heredoc with no terminating line"
        raise ShellSyntaxError(msg)
    end_command()
    # Only this level's own commands: a nested level expands its own. What a runner runs
    # goes right after it, so a later command sees the directory and the variables it set.
    for sub in mine:
        nested: list[SimpleCommand] = []
        _expand_runners(sub, nested, depth, exact)
        if nested:
            at = next(n for n, c in enumerate(out) if c is sub)
            out[at + 1 : at + 1] = nested


def _end_of_ansi_c(text: str, i: int) -> int:
    """Index of the quote closing a ``$'…'`` whose body starts at ``i``."""
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == "'":
            return i
        i += 1
    msg = "an unterminated $'...' quote"
    raise ShellSyntaxError(msg)


def decode_ansi_c(body: str) -> str:
    """The word a ``$'…'`` quote with this body stands for, as bash 4.2 and later decode it.

    Raises:
        ShellSyntaxError: see :func:`ansi_c_readings`.
    """
    return ansi_c_readings(body)["bash"]


def ansi_c_readings(body: str) -> dict[str, str]:
    r"""What each shell in :data:`SHELL_READINGS` makes of a ``$'…'`` quote with this body.

    Bytes from a numeric escape are kept as the bytes they are, in the form the
    operating system's path functions take them back (:func:`os.fsdecode`).

    Raises:
        ShellSyntaxError: a construct the shells read so differently that no list of
            readings is safe: ``\c`` (a control character in bash, a plain ``c`` in
            zsh, and it ends the word in some), a ``\x``, ``\u`` or ``\U`` with no
            digits (a NUL in zsh), a ``\u`` or ``\U`` beyond ASCII (bash 5 writes it
            out as an escape where the locale cannot encode it), or a body that decodes
            to a NUL in any shell.
    """
    if re.search(r"\\c|\\[xuU](?![0-9A-Fa-f])", _unescaped_backslashes(body)):
        msg = "a $'...' quote with \\c, or a \\x, \\u or \\U with no digits"
        raise ShellSyntaxError(msg)
    for escape in re.finditer(
        r"\\u([0-9A-Fa-f]{1,4})|\\U([0-9A-Fa-f]{1,8})", _unescaped_backslashes(body)
    ):
        if int(escape.group(1) or escape.group(2), 16) > 0x7F:  # noqa: PLR2004 - beyond ASCII
            msg = "a $'...' quote with a \\u or \\U beyond ASCII, which depends on the locale"
            raise ShellSyntaxError(msg)
    readings = {
        "bash": _decode(body, unicode=True, keep_unknown=True),
        "bash-3": _decode(body, unicode=False, keep_unknown=True),
        "zsh": _decode(body, unicode=True, keep_unknown=False),
        "dash": "$" + body,
    }
    if any("\0" in r for r in readings.values()):
        msg = "a $'...' quote that decodes to a NUL"
        raise ShellSyntaxError(msg)
    return readings


def _unescaped_backslashes(body: str) -> str:
    """``body`` with each escaped backslash pair blanked, so a pattern sees only real escapes."""
    return re.sub(r"\\\\", "  ", body)


def _decode(body: str, *, unicode: bool, keep_unknown: bool) -> str:
    out = bytearray()
    i = 0
    while i < len(body):
        c = body[i]
        nxt = body[i + 1] if i + 1 < len(body) else ""
        if c != "\\" or not nxt:
            out += c.encode("utf-8", "surrogateescape")
            i += 1
        elif nxt in _ANSI_C_SIMPLE:
            out += _ANSI_C_SIMPLE[nxt].encode()
            i += 2
        elif nxt in "01234567":
            digits = re.match(r"[0-7]{1,3}", body[i + 1 :])
            assert digits is not None  # noqa: S101 - nxt is an octal digit
            out.append(int(digits.group(), 8) & 0xFF)
            i += 1 + len(digits.group())
        elif nxt in _ANSI_C_NUMERIC and (unicode or nxt == "x"):
            base, width = _ANSI_C_NUMERIC[nxt]
            digits = re.match(rf"[0-9A-Fa-f]{{1,{width}}}", body[i + 2 :])
            if digits is None:
                out += ("\\" + nxt).encode()
                i += 2
                continue
            value = int(digits.group(), base)
            if nxt == "x":
                out.append(value)
            else:
                out += chr(value).encode("utf-8", "surrogatepass")
            i += 2 + len(digits.group())
        else:
            out += (("\\" + nxt) if keep_unknown else nxt).encode("utf-8", "surrogateescape")
            i += 2
    return os.fsdecode(bytes(out))


def _alternatives(
    word: str, bare: str, quotes: list[tuple[int, int, dict[str, str]]]
) -> tuple[str, ...] | None:
    """Every other word a shell could make of ``word``.

    That is each shell's reading of its ANSI-C quotes, and every word a brace pattern in
    any reading becomes. Empty if there is none, ``None`` if there are more than
    :data:`BRACE_LIMIT` or a pattern no reading follows.
    """
    readings = {word: bare}
    for shell in SHELL_READINGS:
        w, b = word, bare
        for start, end, reading in reversed(quotes):
            r = reading[shell]
            w, b = w[:start] + r + w[end:], b[:start] + "\0" * len(r) + b[end:]
        readings.setdefault(w, b)
    found: list[str] = []
    for w, b in readings.items():
        expanded = expand_braces(w, b) if "{" in b else (w,)
        if expanded is None:
            return None
        found += expanded
    out = tuple(dict.fromkeys(found))
    return () if out == (word,) else out


class _TooManyWordsError(Exception):
    """A brace pattern became more than :data:`BRACE_LIMIT` words, or one no reading follows."""


def expand_braces(word: str, bare: str) -> tuple[str, ...] | None:
    """Every word an unquoted brace pattern in ``word`` becomes, in the shell's order.

    ``bare`` is ``word`` with every quoted character blanked to NUL, so only an
    unquoted brace, comma or ``..`` is syntax. A word with no pattern becomes itself.
    Where shells expand a sequence differently, every shell's words are included.
    ``None`` if it becomes more than :data:`BRACE_LIMIT` words, or holds a sequence whose
    step is zero (each shell does something else with it).
    """
    chars = [(c, b == "\0") for c, b in zip(word, bare, strict=True)]
    try:
        return tuple("".join(c for c, _ in w) for w in _brace(chars))
    except _TooManyWordsError:
        return None


def _brace(chars: list[tuple[str, bool]]) -> list[list[tuple[str, bool]]]:
    for start, (c, quoted) in enumerate(chars):
        if c != "{" or quoted:
            continue
        found = _brace_body(chars, start)
        if found is None:
            continue
        end, alternatives = found
        suffixes = _brace(chars[end + 1 :])
        out: list[list[tuple[str, bool]]] = []
        for alternative in alternatives:
            for middle in _brace(alternative):
                for suffix in suffixes:
                    out.append(chars[:start] + middle + suffix)
                    if len(out) > BRACE_LIMIT:
                        raise _TooManyWordsError
        return out
    return [chars]


def _brace_body(
    chars: list[tuple[str, bool]], start: int
) -> tuple[int, list[list[tuple[str, bool]]]] | None:
    """The closing index and the alternatives of the pattern opening at ``start``, if valid."""
    depth, commas = 0, list[int]()
    for n in range(start + 1, len(chars)):
        c, quoted = chars[n]
        if quoted:
            continue
        if c == "{":
            depth += 1
        elif c == "}" and depth:
            depth -= 1
        elif c == "}":
            if commas:
                edges = [start, *commas, n]
                return n, [chars[a + 1 : b] for a, b in zip(edges, edges[1:], strict=False)]
            body = chars[start + 1 : n]
            if any(q for _, q in body):
                return None
            sequence = _sequence("".join(ch for ch, _ in body))
            if sequence is None:
                return None
            return n, [[(ch, True) for ch in item] for item in sequence]
        elif c == "," and not depth:
            commas.append(n)
    return None


def _sequence(body: str) -> list[str] | None:
    r"""Every word a ``{x..y[..step]}`` sequence becomes in any shell, or ``None`` if not one.

    Shells differ: zsh and bash 4 and later pad to the wider end when either end has a
    leading zero, bash 3 and ksh do not, so both are kept; a range of single characters
    is kept for any two characters (zsh), and a backslash or quote in it as itself and as
    nothing (bash removes it). A step of zero is read three different ways, so it is not
    followed at all.
    """
    match = _SEQUENCE.fullmatch(body)
    if match is None:
        return None
    numeric = match.group(1) is not None
    step = match.group(3) if numeric else match.group(6)
    if step is not None and int(step) == 0:
        raise _TooManyWordsError
    stride = abs(int(step)) if step else 1
    if numeric:
        first, last = match.group(1), match.group(2)
        a, b = int(first), int(last)
    else:
        a, b = ord(match.group(4)), ord(match.group(5))
    if abs(b - a) // stride + 1 > BRACE_LIMIT:
        raise _TooManyWordsError
    values = range(a, b + 1, stride) if a <= b else range(a, b - 1, -stride)
    if not numeric:
        chars = [chr(v) for v in values]
        return [*chars, *([""] if any(c in "\\'\"" for c in chars) else [])]
    words = [str(v) for v in values]
    if any(x.lstrip("-").startswith("0") and len(x.lstrip("-")) > 1 for x in (first, last)):
        width = max(len(first), len(last))
        words += [f"{v:0{width}d}" for v in values]
    return list(dict.fromkeys(words))


def _substitution_starts(text: str) -> list[int]:
    starts, i = [], 0
    while (i := text.find("$(", i)) >= 0:
        if not text.startswith("$((", i):
            starts.append(i)
        i += 2
    return starts


def _redirect_at(text: str, i: int, word: str) -> tuple[str, int, bool] | None:
    for op in _REDIRECTS:
        if text.startswith(op, i):
            # "2>" arrives with the digit already in the word being built.
            return op, len(op), word.isdigit()
    return None


def _read_heredoc_bodies(
    text: str,
    i: int,
    heredocs: list[tuple[str, bool, bool, Redirect]],
    out: list[SimpleCommand],
    depth: int,
    exact: bool,
) -> int:
    """Give each pending here-document its body, and parse what an unquoted one runs."""
    for delimiter, strip_tabs, expands, redirect in heredocs:
        lines: list[str] = []
        while True:
            if i >= len(text):
                msg = f"a heredoc whose terminator {delimiter!r} never comes"
                raise ShellSyntaxError(msg)
            newline = text.find("\n", i)
            line = text[i:] if newline < 0 else text[i:newline]
            i = len(text) if newline < 0 else newline + 1
            if strip_tabs:
                line = line.lstrip("\t")
            if line == delimiter:
                break
            lines.append(line)
        redirect.body = "".join(line + "\n" for line in lines)
        redirect.expands = expands
        if expands and exact:
            _run_in_text(redirect.body, out, depth, string=False)
        elif expands:
            _parse_substitutions(redirect.body, out, depth)
    return i


def _parse_substitutions(body: str, out: list[SimpleCommand], depth: int) -> None:
    """Parse every command substitution the shell runs while expanding an unquoted body."""
    i = 0
    while i < len(body):
        c = body[i]
        if c == "\\":
            i += 2
            continue
        if body.startswith("$((", i):
            i = _matching(body, i + 3, "(", ")") + 2
            continue
        if body.startswith("$(", i):
            close = _matching(body, i + 2, "(", ")")
            _parse_into(body[i + 2 : close], out, depth + 1)
            i = close + 1
            continue
        if c == "`":
            end = body.find("`", i + 1)
            if end < 0:
                msg = "an unterminated backtick in a here-document"
                raise ShellSyntaxError(msg)
            _parse_into(body[i + 1 : end], out, depth + 1)
            i = end + 1
            continue
        i += 1


def command_key(word: str) -> str:
    """The name every command registry is keyed by: the word's last path part, case-folded.

    One normalisation for every lookup, so no spelling of a command escapes its rule:
    quotes and escapes are already gone from the word, a path keeps only its last part,
    and case is folded because on a case-insensitive volume ``/bin/BASH`` is ``bash``.
    Folding only ever widens which words a rule applies to. Whether a path-qualified
    word is really the command its name says is a separate question, for the rule that
    trusts the name.
    """
    return word.rsplit("/", 1)[-1].casefold()


def unwrap(argv: tuple[str, ...]) -> tuple[str, ...]:
    """The command a wrapper would run: ``env A=1 git …`` is ``git …``.

    A reserved word that governs the command after it (``{``, ``if``, ``then``, ``do``,
    ``!``, ``coproc``, ``function name``) is stepped over the same way, so ``{ git …; }``
    and ``if git …`` are ``git …``.
    """
    return _unwrapped(argv)[0]


def wrapper_options(argv: tuple[str, ...]) -> list[tuple[int, str, bool]]:
    """Each option :func:`unwrap` steps over on its way to the command, in order.

    Each as ``(index, wrapper, taken)``: where the option word stands in ``argv``, the name of
    the wrapper it belongs to (:func:`command_key`), and whether :func:`unwrap` took the word
    after it as the option's value. It knows the value of only the options it names, so after
    any other option that takes one, the first word it returns is that value and not the
    program: a check that must know which program runs reads these.
    """
    return _unwrapped(argv)[1]


def _unwrapped(argv: tuple[str, ...]) -> tuple[tuple[str, ...], list[tuple[int, str, bool]]]:
    """:func:`unwrap`'s command and :func:`wrapper_options`'s options, from one walk."""
    options: list[tuple[int, str, bool]] = []
    at = 0
    while argv:
        if argv[0] in _RESERVED_PREFIXES:
            argv, at = argv[1:], at + 1
            continue
        if argv[0] == "function":
            argv, at = argv[2:], at + 2
            continue
        head = command_key(argv[0])
        if head not in _RUNS_ITS_ARGUMENTS:
            return argv, options
        rest = list(argv[1:])
        at += 1
        while rest and (rest[0].startswith("-") or _is_assignment(rest[0])):
            flag = rest.pop(0)
            taken = bool(rest) and (
                (head == "env" and flag in ("-u", "-C", "-S")) or (head == "nice" and flag == "-n")
            )
            if flag.startswith("-"):
                options.append((at, head, taken))
            at += 1
            if taken:
                rest.pop(0)
                at += 1
        argv = tuple(rest)
    return argv, options


def _expand_runners(sub: SimpleCommand, out: list[SimpleCommand], depth: int, exact: bool) -> None:
    """Parse the string handed to ``sh -c`` or ``eval`` as the commands it runs."""
    argv = unwrap(sub.argv)
    if not argv:
        return
    head = command_key(argv[0])
    if head == "trap":
        # The action is a command line the shell runs on a signal, at exit, or before
        # each command: parsed as the commands it is.
        action = next((a for a in argv[1:] if not a.startswith("-")), None)
        if action:
            _parse_into(action, out, depth + 1, exact)
    elif head == "eval":
        _parse_into(" ".join(argv[1:]), out, depth + 1, exact)
    elif head in ("source", ".") and len(argv) > 1 and argv[1] in _STDIN_FILES:
        _parse_fed_script(sub, out, depth, exact)
    elif head in _SHELLS:
        if head in _KSH and (
            _reads_its_script_from_stdin(argv)
            or any(a.startswith("-") and "c" in a[1:] and not a.startswith("--") for a in argv[1:])
        ):
            msg = "a ksh command string: ksh reads quoted braces and escapes unlike bash and zsh"
            raise ShellSyntaxError(msg)
        for n, arg in enumerate(argv[1:], 1):
            if arg.startswith("-") and "c" in arg[1:] and not arg.startswith("--"):
                if n + 1 < len(argv):
                    _parse_into(argv[n + 1], out, depth + 1, exact)
                return
        if _reads_its_script_from_stdin(argv):
            _parse_fed_script(sub, out, depth, exact)


def _parse_fed_script(
    sub: SimpleCommand, out: list[SimpleCommand], depth: int, exact: bool
) -> None:
    """Parse what ``sub`` is fed on its input, as the script it runs."""
    for redirect in sub.redirects:
        if redirect.body is not None:
            _parse_into(redirect.body, out, depth + 1, exact)
        elif redirect.op == "<<<":
            _parse_into(redirect.target, out, depth + 1, exact)


def _reads_its_script_from_stdin(argv: tuple[str, ...]) -> bool:
    """True if a shell run as ``argv`` reads the commands it runs from its standard input.

    That is a shell given no script file (only options), or given ``-s``, after which its
    other words are arguments, not a script.
    """
    for arg in argv[1:]:
        if arg in _STDIN_FILES:
            return True
        if arg == "--":
            return False
        if arg.startswith(("-", "+")) and not arg.startswith("--"):
            if "s" in arg[1:]:
                return True
            continue
        if arg.startswith("--"):
            continue
        return False
    return True
