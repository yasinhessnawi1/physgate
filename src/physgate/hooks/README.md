# `physgate.hooks` — the enforced surface, as Claude Code hooks

This package is where "enforce, do not request" (ARCH-003) becomes code. Before
an agent's tool call runs, these hooks refuse what no agent session may do; after
it, and before the next one, a sentinel checks that nothing protected moved and
puts back what did. The table they implement is ARCH-090's, and every row of it
has a test that refuses a blocked input and passes an allowed one.

The hooks are generated, never hand-edited: `physgate hooks install` writes a
session's settings file and configuration outside its worktree, and the
session is started with them.

## What it owns

| | |
|---|---|
| `settings.py`, `cli.py` | The generator: the session configuration, the settings file naming one command per event, and the spawn arguments |
| `config.py` | The pydantic schema of the session configuration and of Claude Code's event description. The generator validates with it |
| `lean.py`, `views.py` | The hot path's standard-library validator for the same two shapes, and the read-only interfaces every hook is typed against |
| `runtime.py`, `__main__.py`, `trampoline.sh` | The dispatcher, the entry point, and the shell wrapper that turns every outcome but a clean pass into a refusal |
| `registry.py` | Every hook module by name; the generator wires exactly these |
| `tools.py`, `server_arguments.py` | Each profile runs on a closed list of tools; a session offered tool servers runs on their admitted tools too, each asked only the arguments its register entry names, a path among them judged as a file tool's and held inside the worktree |
| `paths.py` | No file tool writes a protected path, and nothing reads the held-out tier |
| `shell_paths.py`, `shell.py` | No shell command names a protected path unless it only reads; no background jobs; no nested Claude Code. `shell.py` splits a command into the commands it would run |
| `git_ops.py` | No force push, no skipping the repository's hooks, no rebase, no hard reset beyond the session's own branch, no ref writes |
| `hardware.py` | No upload or flash to hardware, and no board's device (a serial port, a USB node), by a shell command, a file tool or a tool server's arguments: flashers by name, the build tool and its like held to their build-only uses; the table of devices the OS layer denies |
| `graph.py`, `journal_view.py` | A graph node reaches the store only as a proposal file, checked for owner, kind, schema and quantity names that shadow none a relation reads, as it is written; the journal is read without ever opening a store |
| `reading.py` | No tool but Read until the required reading is done (ARCH-020) |
| `token_ceiling.py` | Every tool refused while the always-loaded set is over its ceiling (ARCH-023) |
| `survivors.py` | A shell command the survivor reaper stopped processes of (or could not check) is refused after it |
| `sentinel.py`, `snapshot.py` | The second layer: every protected path compared at every hook, and put back when it moved |
| `state.py`, `reasons.py`, `exceptions.py` | The hook layer's own records, the shared refusal reasons, the domain exceptions |

## What it deliberately does not own

- **The gate.** It protects `src/physgate/gate/`, which may be empty.
- **What a role must read** and **how large the always-loaded set may be.** It
  enforces a list and a ceiling it is given; the ceiling has no default.
- **Applying proposals.** The orchestrator applies them at merge, from the
  subtask's commit, under the role it recorded at dispatch, all of a subtask's
  proposals or none. It holds every proposal to this hook's rules again, in this
  hook's order and with this hook's reasons, so a proposal that reached the commit
  by a route the hook does not see is refused for the same reason. The store's
  guards run then as the last line, and the check after each step names, off the
  durable record, any write that broke a rule anyway.
- **Anything that needs a model, or the network.** A hook is deterministic and
  makes no network call; a test runs every generated command with every socket
  operation and every process start blocked.
- **The orchestrator's own session**, and anything outside a session: a process
  running as the same user outside the session is not something a hook can see.

## How a session is started

```
physgate hooks install --profile role --role electrical \
    --worktree <worktree> --own-branch <branch> --store-root <store> \
    --state-dir <state> --target <settings dir> --claude-config-dir <dir> \
    --sessions-root <run>/sessions \
    --os-layer-temp <session temp dir> --spawns-with-canary \
    --ceiling <tokens> --reading <file> ... --always-loaded <file> ...
```

A role session's settings carry the OS layer's sandbox, which `--os-layer-temp` names
the session's own temporary directory for; without it the command refuses (exit 2)
and writes nothing. A development run that allows the layer's absence names its
recorded configuration instead, `--run-config <run>/run.json`, and the settings are
written without the sandbox only where that configuration says `os_layer_absent:
allow` and does not act on queue decisions. `--spawns-with-canary` says the spawner
exports the session's pid as the survivor reaper's canary before it starts the
binary, as the dispatcher's held spawn does; on macOS, where the reaper runs, a
sandboxed role session is refused without it.

Every role, baseline and reviewer session is installed with a temporary directory of
its own (`--os-layer-temp` with the layer, `--temp` without it), of 32 characters at
most, and the printed environment points the binary at it (`CLAUDE_CODE_TMPDIR`,
which moves the binary's own files; `TMPDIR` alone was measured to move none of them)
and every program it runs (`TMPDIR`, where the directory really is: a tool that writes a
path relative to the place it resolves writes the one its `TMPDIR` names). Inside the OS
layer the binary points each sandboxed command at a directory beneath it, spelt resolved
(measured on 2.1.301 and 2.1.322), and on macOS a command's plain `mktemp`, which ignores
`TMPDIR` there, makes its file in it too (a `mktemp` the survivor reaper's front puts first
on the command's search path). Without one the install is refused: the
binary would keep the session's temporary files, its background commands' output
among them, in `/tmp/claude-<uid>`, which every session of the user on the machine
shares and which these sessions may not read or write by any route. A role or
baseline install is refused without `--sessions-root` too.

The machine's shared temporary directories (`/tmp`, and on macOS the per-user one) are
refused to every role, baseline and reviewer session both ways, on every layer: the file
tools' hook, the shell hook (whose refusal says to write in `$TMPDIR`) and the OS layer's
denials; no sandboxed command writes there. A place of the session's own that lies in one
(only a session without the OS layer can be installed so) is opened again there alone. So is
`/var/tmp/pgh-<uid>`, where each harness process of the user keeps its own temporary files (the
stores it reads a change check and a review's packet through), and so are `/var/tmp/pgh` and
`/var/tmp/pgs`, the two parents as they were named before each user had its own, where one is
left. Each user of the machine has its own two parents (`/var/tmp/pgs-<uid>` for the sessions'
own temporary directories, `/var/tmp/pgh-<uid>` for the harness's), so two accounts run the
harness at once.

Every user's two parents are refused so, another user's as this user's own: each directory in
`/var/tmp` named exactly `pgs-` or `pgh-` and decimal digits that is there as the session is
installed. Another user's would otherwise be kept from a session by its mode alone. They are
found by reading `/var/tmp`, so no pattern is handed to a rule; a link or a file at such a name
is not one and is never followed. One made after a session was installed is not named for that
session: its mode alone keeps that session out, and the next session installed is refused it.

The installer records the worktree's device and inode, and refuses a worktree whose path is a
link. Every hook call holds the worktree's path to them before any hook runs, and refuses every
call where the path no longer leads to that directory (renamed away, a link or another
directory left at it); the sentinel opens the worktree itself, no link followed, holds it to the
same identity and puts back only relative to it.

It prints the spawn arguments: `--setting-sources ""` and `--settings <file>`,
and a scratch `CLAUDE_CONFIG_DIR`. All of it is outside the worktree, and all of
it is protected. This is measured, not assumed: with any settings file inside
the worktree loaded, one write of `disableAllHooks` into it switched every hook
off for the rest of the session, and an `env` block written the same way
changed what every hook saw. With no worktree settings loaded and the hooks in
a file passed by flag, neither write changed anything, and the flag file itself
is not re-read when edited.

Every hook command carries the path of the session configuration and its
sha256, and a hook whose configuration no longer matches refuses every call.

`--api-key-helper <script>` names a script that prints the API key in the
settings file (`apiKeyHelper`), so the key is not in the session's environment,
where any tool call could print it. The script must sit in the session's own
files or its state directory, both protected roots; anywhere else is refused.
A session running as the same user can still read and run it, which is a known
limit, not a closure.

Three profiles: `role` (a domain agent writing one module), `reviewer` (reads,
writes nothing) and `orchestrator` (a harness session). None of the three
writes the gate.

## Fail closed

Claude Code runs a tool on every hook outcome except exit status 2 or an
explicit JSON refusal: an exit of 1, an uncaught exception, a killed process, a
missing interpreter and a hook that outlives its timeout all let the tool run
(measured on the pinned version). So every hook command is wrapped by
`trampoline.sh`, which passes a clean 0 and a 2 through and turns everything
else into a 2, with a watchdog at least ten seconds shorter than Claude Code's
own hook timeout. Every refusal is a JSON refusal and exit 2 at once, so the
agent is told the reason and nothing else. The hook code runs from an
installation outside the worktree, with the interpreter in isolated mode.

## Two layers against the shell

A Write hook alone proves nothing: `cat > gate/check.py <<EOF` reaches the gate
without calling the Write tool. So the shell is covered twice.

1. **Before the call**, `shell_paths.py` refuses a command that names a
   protected path anywhere in it unless the command only reads, and output
   redirected into one whatever the command. It finds paths in globs, `~` and
   `$VAR`, after a `cd`, inside `dd of=…` and `python -c "open('…')"`. A reader
   carrying a flag that writes (`git diff --output`, `find -fprint`, `tree -o`,
   `rg --pre`, …), run together with others (`tree -ao`) or shortened
   (`file --comp`) too, is a writer. `less`, and `more`, which is the same
   program on macOS, is no reader near a protected path, and is given no option with
   an `o` in it anywhere: it can write a log file by one. `cat`, `head`, `tail` and
   `sed -n` show the same. The rule is deliberately coarse, because a shell cannot
   be modelled completely.
2. **After the call, and before the next one**, the sentinel compares every
   protected path's `lstat` signature (type, mode, device, inode, size,
   modification and change time, link count) with the record it took at the
   session's first hook, and acts by the root's watch class:
   - `revert`: put back from the bytes kept at the start, by replacing the
     file; anything new is moved into a quarantine, never deleted. No byte is
     kept of a file the session may not read (the held-out tier, a withheld run
     record): a change to one is found by its digest, nothing is put back, and
     every later call is refused. A folder in the way that was closed is opened,
     and gets its recorded mode back at the end. Nothing is written, moved or given
     a mode through a link that stands above it, and what such a link leads to is
     never taken for the path. One path that cannot be put back
     keeps no other from it, nor does a root whose way down is now a link: the
     rest is put back and logged, and then the call is refused, as is every later
     one while the path is not back (for the link, to the session's end). A place in
     a root where writing is allowed is that root's alone: another root that lies in
     it is watched like any other. A folder above a root that was moved, with a link
     left in its place, holds the same files, so the link is looked for by itself: one
     that was not there at the session's first hook, or led elsewhere then, is
     reported at once, and the session is refused to its end. So it is where those links
     cannot be read. Whatever else that same check finds (the journal, the run's records,
     the node files, the withheld files) is looked for and logged first, since no later
     check of the session compares anything.
     The record says in one field how it was made. One without the field was made
     by an older version and is read the old way: every allowed place counts for
     every root, and no link is looked for. One whose field is unknown or damaged
     is refused, and nothing is put back;
   - `journal` (the graph store): the journal's existing bytes must be
     unchanged, and a rewritten or replaced one is never put back: the session
     is refused to its end and the orchestrator halts the run as an incident,
     which no command lifts. A session already halted for another cause has its
     journal compared at every later check too, and nothing else: its refusal
     stays, and the change is logged once;
     appends are the orchestrator's, and the store's own staleness guard refuses
     one that was not; node files must hold what the journal says, and one that
     does not, or that is missing while the journal names it, is rebuilt from
     the journal with the store's own write, and the session halts; a node's
     name becomes a path only through the store's own name rule, and a node
     directory replaced by a link, or a journal line naming a node no store
     could serve, halts with nothing rebuilt;
   - `halt` (the hook code): every later call is refused;
   - `log`: recorded, because other processes write it legitimately;
   - `none`: the hooks' own state and the session's Claude Code directory,
     which the hooks and Claude Code write themselves.

What the first layer can work out from the command alone it does, the way the
shell running it would: a brace pattern is checked as every word it becomes in
any shell (up to 1,024; a writing word with more is refused), ANSI-C quoting
(`$'…'`) as each shell decodes it, a variable the call assigns as every literal
value it may hold, and a `cd` is followed to every directory the command could
then be in, since a `cd` can fail, be skipped or run in a subshell, with `HOME`,
`OLDPWD`, `CDPATH`, `~-` and `$PWD` followed as bash and zsh follow them. What
shells read too differently (`\c` in `$'…'`, a zero step, a ksh command
string), and a `cd` through a value set at run time, is refused. A call whose
working directory is not absolute is refused. A test puts every such construct
through each shell installed and holds the layer to checking every word the
shell produces. A command line is read twice, and what either reading finds is judged: once ending a
string or a substitution at the first character that could end it, and once by the
shell's own rules. The second reading refuses the rare forms that shells split in
different ways, or that this reader would need long rules for:

- backticks inside double quotes (`$(…)` does the same there);
- a comment or a `case` inside a substitution;
- `$'…'` inside `${…}`, and `$$` directly before a quote;
- a substitution with no command in it;
- an unquoted `(` among a command's words, as in `ls !(a)`. An array's assignment, a
  function's `()`, a group, `[[ ]]`, `(( ))` and a pattern of `case` keep theirs;
- a `#` inside a pattern of `case` or a `[[ ]]`;
- a `case` whose `in` is on another line, and a `{` with no space after it;
- in `$((…))` and `((…))`: a single quote, half a pair of square brackets, a line break,
  a `;`, a backslash or a comment.

What the shell runs from inside a double-quoted string or an arithmetic expansion is
otherwise parsed as the command it is. A test with fixed seeds has each installed shell
run random lines and holds the reading to seeing every command that ran; it shows no
more than the shapes it makes. A call that names a `GIT_CONFIG` variable anywhere in
its text is refused, unless each of its commands only reads (`sort` and `sed` do not
count). A name spelt in pieces that only the running call puts together is not seen:
`export "$A$B=…"`, one with a backslash that `read` takes out of its input, or one from a
brace pattern of more than 1,024 words that a later command picks up. A `&` after a
`( … )` sends that whole group to the background, `coproc` is a background job,
and zsh's `>! file` writes `file`. A quoted `$` is a literal character, a word whose written
prefix is already inside a root is judged by that prefix, a variable that could
hold more than 1,024 values is refused, `eval` runs where it stands, `chdir` is
`cd`, `$"…"` is its string, `~N` is a directory the call has been in, `~name`
is a user's or a parameter's directory, `NAME+=` appends, `$_` is a word before,
`${#x}` and the default and trim forms of `${…}` are evaluated (replacement,
substring, case change and indirection are refused), a script read from
`/dev/stdin` and a `trap` action are parsed, and a command name is one key for
every rule (its last path part, case-folded), a reader trusted by its name only
while the name means the usual program, run as usual: not `./cat`, not with an
environment of its own (`GIT_PAGER=…`), and not once the call defines a function
or an alias or changes how names are looked up (`PATH`, `hash -p`, `enable`,
`command -p`). From that point every command is judged as a possible writer:
refused where a literal word reaches a protected root, otherwise the residual.
`git -C`, `make -C` and `env -C` are judged in the directory they name. A shell
option that changes how words are read is refused; after `source <file>` no
variable value is taken as complete. What the first layer cannot see is the
second layer's: a
value known only at run time (a substitution, `read`, `printf -v`,
`mapfile`/`readarray`, `getopts`, `$$` and other special parameters, positional
parameters and a function's arguments, arrays, namerefs and `IFS`), a file
named by a number under a loop too long to list (one number stands for all, so
a link of that one name is not seen), the directory after `cd $(…)`, a
script a shell reads by another route (`… | sh`, `xargs`, `source <file>`, which
can also set any variable or directory unseen), a
path a program builds from its input (`python -`, `node`, `awk`, `sqlite3`), a
variable with an operator inside an unquoted heredoc or here-string fed to such a
program (`${d:-y}`, `${d%X}`, `${HOME:+…}`: the body is cut into words before the
variable is expanded, so `.output ${d:-y}/series/f` read by `sqlite3` is not
followed), a string assembled in a script, an archive, a patch. The tests assert those forms
as allowed by the first layer so that the boundary is on record. For a root
watched `none` there is no second layer, so those forms reach it: a recorded
residual of the same-user kind. One more residual underlies all of these: the
rules here are lists (the readers and their write options, the constructs
followed or refused), and a list of what a command may do can never be complete.
That, not any one form, is why the OS layer exists. The put-back has a residual of its own:
it looks at a path and then acts on it, so a process still running beside the hook could put a
link in between. **This list is the honest
boundary of what parsing alone can claim.** A further difference between how this layer and a
shell read a command is added here, not patched in the parser: the OS layer is
the closing layer (below). The bypass suite runs fifty attempts
through the real Claude Code binary, each judged by the bytes of the protected
trees and by which layer logged the refusal; its tolerance is zero.

## The OS layer

Where the platform allows it, a role session's shell commands run inside
Claude Code's own sandbox: Seatbelt on macOS, bubblewrap on Linux (which needs
`bubblewrap` and `socat` installed, and on Ubuntu 24.04 the AppArmor profile
Claude Code's documentation gives). The hook installer generates its settings
from the same session configuration these hooks read
(`physgate.oslayer.policy`), so the two layers cannot disagree about what is
protected:

- **Writes** land only in the worktree, a temporary directory of the session's
  own and the session's home. Every write-protected path inside them is denied
  by name; one that does not exist yet is denied where its parent exists, and
  left to these hooks and the sentinel where its parent is missing too, since a
  denied path with a missing parent keeps a command from making that parent.
  The series outbox is left to the scripts that write it; the collector judges
  what arrives. The node proposals directory is denied to every command, and
  made before the session starts so that it can be: a proposal is the Write and
  Edit tools' alone, which the sandbox does not wrap, so these hooks check each
  one before it exists. A command that reaches it by a path built as it runs,
  or by copying or moving a directory into place, names nothing these hooks
  can see.
- **Reads** are denied for the held-out tier, the answer keys, review material,
  the harness checkout and the installed package these hooks run from (the rest of
  that installation stays readable: the reaper runs on its interpreter), every session's own files (its credentials and these
  hooks' records), the queue's decisions file, and the series outbox: whole on
  macOS; on Linux every record an earlier command wrote, unless the command that
  wrote it kept a copy (it can read it back, and link or copy it elsewhere).
- **Nothing a command starts outlives it.** On Linux bubblewrap runs each command
  in a process namespace of its own, which the kernel empties when the command
  ends. On macOS the survivor reaper (`physgate.oslayer.reaper`), named by
  `CLAUDE_CODE_SHELL_PREFIX`, runs as each command's first process inside the
  command's own Seatbelt sandbox. When the command ends it stops what the
  command left running. The profile lets it signal only processes of that same
  sandbox, and it signals nothing unless it is sandboxed, the session's Claude
  Code (the canary) refuses its signal, and the target started after it.
  `survivors.py` turns its word into a refusal. A command that kills its own
  reaper is not caught.
- **The file tools stay these hooks'**: no permission rule is written, because
  Claude Code applies one before any hook runs, without the reason or the log
  line a refusal here gives.

The session is started in strict mode, so a command cannot be retried outside
the sandbox, and a session whose sandbox cannot start does not start. Where the
platform cannot provide the layer (native Windows, Linux without bubblewrap, a
container that refuses its mounts), the run records it as absent, with the
reason, and says so; the shell is then bounded by this layer alone, and the
residual above is open.

Known limits of the OS layer: a hard link that already exists is read by its
other name (the sentinel refuses a held-out or answer-key file with a second
name at the session's start and end, and the orchestrator before the commit);
a child made in the knowledge tree after the session starts is these hooks'
alone; a literal `/tmp` path, and on macOS plain `mktemp` and a process
substitution, write outside the session's places and are refused.

## Matching commands, not text

The git hook looks only at a command whose command position is git, including
git reached through a path, `env`, `command`, `exec`, a substitution, a
subshell or the string given to `sh -c`. A heredoc body, a quoted argument to
another program and the content of a Write are never matched as commands, so a
document or a test that names a forbidden flag can be written. What the shell
runs from a heredoc is: a substitution in a body whose delimiter is unquoted,
and the whole body when it is a shell's own script (`bash <<'EOF'`).

**Text a command is fed is judged as its own words.** The shell layer scans a
heredoc body and a here-string for the paths they name, as written: some
programs open the paths their input names (`sqlite3`'s `.import`). For a
command that only reads, only what may not even be named refuses (the held-out
tier, a corpus with its answers, a reviewer's material), so `cat > notes.md
<<'EOF'` may still mention a protected file; for any other command, every
protected path does, as its arguments would. A path a program builds at run
time from its input is out of any parser's reach.

**A commit message that names a protected path** is the one place this costs
something: `git commit -m '… src/physgate/gate/check.py …'` names the path in
the command, and the shell layer refuses it. Write the message to a file and
commit with `git commit -F <file>`: the file's content is not read as part of
the command. The refusal says so itself.

## The graph: proposals, never the store

No agent tool writes any file in the store's directory: a direct write to a
node file is served until the next open, and a line appended to the journal is
replayed as if the store had written it. An agent proposes a node instead, by
writing the whole node to `.physgate/proposals/<node id>.json` in its worktree
with the Write or Edit tool. The hook checks it as it is written, in the store's
order and with the store's reasons: a legal identifier matching the file name;
ownership (a new node names the session's role, an existing node is already
owned by it and keeps that owner and its kind); no write to an interface node; every
quantity a value with a unit, a source and a writer; the whole node valid. The
current owner is read from the journal, opened read-only; a hook never opens a
store, because opening one runs recovery, which writes.

## The hot path

Every agent tool call starts a hook process, and a hook has 200 ms. The
validation library and the state package's models cost more than that to
import before any check ran, so the hot path uses the standard library only.
`lean.py` validates the configuration and the event with the same rules as the
pydantic models in `config.py`, which stay the schema. A test holds the two
together: on the configuration's own cases, on thousands of generated variants
and on thousands of documents mutated character by character, both must accept
or both must refuse, and where both accept every field must be the same. Two
validators that drift apart is the defect the equivalence test exists to catch;
a change to either that makes them disagree fails it.

The validation library and the state package are imported only on the paths
that need them: a Write or Edit of a node proposal, of the completion
declaration or of a dispute, and the sentinel's node check after the store
changed. A test reads the interpreter's
own import log from every generated command and fails if any other call loads
them.

To measure the hooks on a realistic role session, beside a same-day control:

```
uv run python tests/integration/hooks/measure_latency.py latency.json
```

## Known limits

- **The same user.** Anything a hook can write, a command run as the same user
  can write too: the hooks' state directory, the session's Claude Code
  directory, and the interpreter's own installation where that user can write
  it. On Linux the installer hard-links the environment from its cache, which
  gives each installed file a second, unprotected name. The closure is to
  install the harness where the session's user cannot write.
- **A hook decides before the client opens a path.** What the client itself opens after a
  hook allowed it (a file tool's read or write) is opened by its path, at that instant: a
  worktree renamed between the hook's check and the client's open would send that one call
  elsewhere. Inside the OS layer the rename is refused (a standing real-client row on both pins
  and both platforms' layers), which is what holds it in a measured session; the hooks hold it
  only from the next call.
- **The halt is detection only.** Code that tampers with the hooks' own code
  runs before any check inside it.
- **Reads of the held-out tier have one layer** where the OS layer is absent. A
  read moves no signature, so the sentinel cannot see one; where the OS layer
  runs, a shell command's read is refused by the operating system.
- **A read of a folder above a withheld place is not refused by the first layer.**
  `grep -rn torque .` in a worktree that holds the reviewers' material, or
  `tar -cf a.tar <folder>` on the folder the held-out tier lies in, names only the
  folder above. The command is allowed, nothing the sentinel compares moves, and no
  log line says so. Where the OS layer runs, it denies the read of the withheld
  files; without it (development only) nothing does. To refuse it here would
  refuse an ordinary search of the worktree.
- **The first hook of a session** takes the sentinel's record: it keeps the
  bytes of every protected file the session may read in one pack, and finds the files of the code
  the rare paths load, without importing them, so a change to them is seen from
  the start. It costs about twice an ordinary hook, and more where the hook
  state directory sits on a network filesystem; keep it on a local disk.
