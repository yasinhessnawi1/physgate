# R-OR-04 — pre-registration

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

---

**Status:** frozen on 2026-12-09, on the owner's word, at the commit that adds this
file. Every fill-at-freeze fact below is written, before any runner change and before any number.
**Written:** 2026-12-08
**Rule:** nothing in this file may change after the first metric is produced. If
a measurement turns out to be impossible as specified, that fact is recorded in
`RESULT.md` as a deviation, with its reason, and the criterion is scored as
failed rather than rewritten. An amendment is a new experiment that cites this
one; this file stays as it is. Nothing under `experiments/R-OR-01/` or
`experiments/R-OR-03/` is edited.

## 0. Supersedes R-OR-03

R-OR-03 (criteria frozen at `37504966`, runner at `e920e3be`, both on the
`exp/r-or-03-base` branch) pinned the orchestrator of `1c5e988` (17.10.2026).
**No shakedown cycle and no registered cycle of R-OR-03 ran.** The only earlier
execution of its runner was a dry run of arm D2 on seed 990, which is not one of
its registered or shakedown seeds, on 4.12.2026, named in R-OR-03's run sheet
(`RUN.md`) to time the driver; nothing of it is used here. Between that pin and
the master of this draft, `src/` changed in 397 files, 128 of them in the
orchestrator, OS-layer, state and hook packages that a recovery runs through.
Among the changes: with the OS layer, every shell command of a role session on
macOS now runs under a survivor reaper; a session may no
longer use the machine's shared temporary directories; the resume halts on nine
kinds of leftover finding; the repair budget is five; and the session script reads
the run's interface contract. A recovery measured at `1c5e988` would describe code
that is not the code delivered.

The owner decided (8.12.2026) that the same measurement is made on the delivered
orchestrator, as a new experiment. So R-OR-03 is never edited and stays unrun, and
R-OR-04 asks its question again at a current commit. R-OR-04 keeps R-OR-03's arms,
rules, anchors and points wherever they still apply, word for word where the code
allows, and says each place it differs and why. R-OR-03's rule that a measurement
found impossible is scored as failed, not rewritten, is not touched by this: no
measurement of it was ever made.

## 1. Question

R-OR-01 found 10/10 clean resumes in each of its three arms. Its verdict is
narrower than it reads, and its own preface says so:

- what was killed was always the **orchestrator**, never the session;
- **no kill tore a line**: every kill landed while nothing was being written;
- the resume's **SIGKILL of surviving processes was never needed**: in all
  twenty real-binary cycles the session's SIGTERM brought its tool down first;
- a tool that **detaches** from its parent was out of scope;
- it measured `src/` at `5cb2a40`.

R-OR-04 asks the same question as R-OR-01, *can a run killed mid-task go on with
no state lost?*, at the commit named in §2 and in the four places R-OR-01 left
untested, as R-OR-03 set out to. It feeds the same row of the pre-registered risk
table, "Session tooling cannot resume", whose threshold (nine of ten) is the
table's and is not set here. The decisions on trial are `ARCH-001` (the
deterministic orchestrator) and `ARCH-030` (its loop stages and repair budget,
which an infrastructure end must not charge).

## 2. What is under test

- **Orchestrator code:** `src/physgate/` exactly as at commit
  `c81e1500ea4b4673eeb0a0a35681586faf19ea1f`, a commit on `master` named when this file is
  frozen. The registered cycles run from a later commit that changes only the
  harness and `experiments/R-OR-04/`. The driver checks that `src/` at the run's
  commit is `src/` at the pinned commit, both read as tree hashes, and refuses to
  run otherwise. It also refuses unless `git diff --name-only <pin>..<run
  commit>` names only paths under `tests/` and `experiments/R-OR-04/` (so
  `uv.lock` and `pyproject.toml` are unchanged), and it stamps the `src/` tree
  hash into every output.
- **Distance to the delivered code.** The *delivered commit* is the commit hash
  the thesis names as the code it delivers (18.12.2026). `RESULT.md` names it and
  states the `src/` difference between the pinned commit and it: `git diff
  --stat` over `src/`, and each changed file under `src/physgate/orchestrator/`,
  `src/physgate/oslayer/`, `src/physgate/state/` and `src/physgate/hooks/` by
  name, so the reader knows how far the measured code is from the delivered one.
  It also answers, yes or no, whether any file named under "Recovery paths on
  trial" below changed between the two. If `RESULT.md` is written
  before that commit exists, it states the difference to `master` on the day it is
  written, and a dated preface adds the difference to the delivered commit,
  changing no number. No cycle is rerun on the delivered commit inside this
  experiment; a rerun there is a new experiment.
- **Recovery paths on trial:**
  - `physgate resume` (`src/physgate/orchestrator/loop.py`, `resume`, and its
    stop of what a previous process left, `_stop_leftovers`) and the stop of a
    leftover session (`src/physgate/orchestrator/processes.py`, `stop_tree`),
    for arms A, B, C, E and F, as in R-OR-01;
  - on macOS, the survivor reaper every role session's shell command runs under
    (`src/physgate/oslayer/reaper.py`), which answers a stop of the command by
    stopping every process of the command's sandbox that started after it, for
    arms C, D2 and F;
  - the live orchestrator's handling of a session that dies under it: the stop
    and its confirmation from a fresh process table, the sentinel's check after
    the stop, the session's end classified as an infrastructure end, and an
    infrastructure retry that does not charge an attempt
    (`src/physgate/orchestrator/dispatch.py`, `src/physgate/orchestrator/loop.py`,
    `src/physgate/orchestrator/budget.py`, `classify_session_end`), for arm D.
- **Harness:** `tests/integration/orchestrator/kill_cycles.py` and the scripted
  endpoint `tests/integration/orchestrator/scripted_endpoint.py`, at the run's
  commit. Their sha256, and the sha256 of every harness file the arms import or
  run, are stamped into every output.
- **Agent runtime (arms B, C, D1, D2 and F):** Claude Code `2.1.301`, the
  darwin-arm64 release binary with sha256
  `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`, one of
  the builds the pinned commit lists as reportable
  (`src/physgate/orchestrator/binaries.py`, `KNOWN_BINARIES`). It is the build the
  project's evaluation runs on this machine execute, and the one most of the
  OS-layer measurements the code cites were made on. Auto-update off
  (`DISABLE_AUTOUPDATER=1`). The driver records the binary's sha256 and refuses a
  mismatch. The pinned commit also lists `2.1.322`; a run on it is a new
  experiment.
- **OS layer:** every run goes through `physgate run` and `physgate resume`,
  which measure the OS layer on the machine and record it (`OsLayerChecked`). On
  the laptop with the binary above it is expected to be present, so role
  sessions' shell commands run inside Seatbelt and under the survivor reaper, as
  real dispatch runs them there. The rig's run configuration allows the layer to
  be absent, so presence is checked, not assumed: in the **real-binary arms (B,
  C, D1, D2 and F)** the driver stops an arm, and runs none of its cycles, if its
  reference run has no `OsLayerChecked` line showing the layer present. **Arms A
  and E are not stopped on it.** Their stand-in session runs no shell command, but
  the command writes its `OsLayerChecked` line for every run from its
  dispatcher's answer, and the stand-in's port answers by judging the machine as
  the real dispatcher does (§8c, item 4); that record of their reference run is
  kept, and `RESULT.md` reports it. The state found is recorded per cycle. An arm
  whose cycles find the layer in different states is reported as such, not
  pooled.
- **Repair budget.** A run started on the pinned commit records its budget on
  its opening line (five at this draft's commit; R-OR-03's text names three). No
  arm exercises it: no rejection is scripted, and point 4 holds every subtask to
  attempt 1 whatever the budget is. The budget is recorded per arm.

## 3. The arms

Seven arms, each with its own count out of ten, **reported separately and never
pooled.** A, B and C repeat R-OR-01's arms. D1, D2, E and F are R-OR-03's.

**A. Fake session, orchestrator killed.** As R-OR-01's arm A: the orchestrator
with its real git plumbing, store, change check and merge; the session is a
stand-in that pauses 0.5 s, writes its module file and proposal, and lets the
orchestrator commit. Kills anchored on event lines.

**B. Real binary, orchestrator killed while a request is held.** As R-OR-01's
arm B.

**C. Real binary, orchestrator killed while the session's tool process runs.**
As R-OR-01's arm C.

**D1. Real binary, the session killed while a request is held; the orchestrator
lives.** As B, except that the harness sends SIGKILL to the **session's binary**
(its recorded pid, checked against its recorded start time), not to the
orchestrator. The orchestrator keeps running and must recover the attempt
itself. No `physgate resume` is run.

**D2. Real binary, the session killed while its tool process runs; the
orchestrator lives.** As C, except that the session's binary is sent SIGKILL
instead of the orchestrator. Measures whether a tool process the dead session
leaves is stopped by the live orchestrator before its next git call.

**E. Fake session, orchestrator killed with a torn line on disk.** As A, except
that the kill lands while one of the three append-only files (the event log, the
task ledger, the graph journal) holds part of a line and no newline: the writer
has written a seeded prefix of the line, flushed and synced it, and is blocked.
Measures that the resume drops the torn tail and keeps every whole line before
it.

**F. Real binary, orchestrator killed while a detached tool that ignores TERM
runs.** As C, except that the long-running tool is a process that has left its
shell's process group and session and ignores TERM, HUP and INT, so that no TERM,
from the session's own shutdown or from the resume's stop, can stop it. Measures
that such a process, alive after the orchestrator's kill, is found and stopped by
the resume, and records which part of the delivered stop stopped it.

*Arm F's difference from R-OR-03.* R-OR-03's arm F measured one mechanism, the
resume's SIGKILL of surviving collected processes (`stop_tree`), and counted a
cycle in which that SIGKILL was not needed as a harness miss (its point 16).
Since R-OR-03 was written, with the OS layer, every shell command of a role
session on macOS runs under the survivor reaper, inside the command's own
sandbox. If the reaper itself receives a stop signal, it stops and then SIGKILLs
every process of that sandbox that started after it, whatever process group or
session it has moved to, within a budget of 0.6 s. Whether it receives one
depends on whether the binary, sent SIGTERM by the resume, passes a stop signal
on to its running command, which is the runtime's behaviour, outside `src/`, and
has not been measured on this commit. `stop_tree` sends SIGTERM to the session
alone, waits for the session to die (at most 5 s), and then at once SIGKILLs every
process it collected that is still alive. So it is **expected, not measured,**
that the reaper often stops the fixture before `stop_tree`'s SIGKILL, and that
R-OR-03's point 16 then fails in some or many cycles. Arm F therefore keeps
R-OR-03's fixture, its landing rule and its question (is a detached process that
ignores TERM, alive after the kill, found and stopped at the resume?), adds to
its landing rule that the fixture survived the kill (§5), and keeps point 16,
word for word, scored as a count of its own beside C1 rather than as part of a
cycle's cleanness or as a harness miss (§6). Beside it, the harness records when
the fixture died against when the session died (16-F).

Common to all arms, as R-OR-01: a test gate that passes and a test reviewer, gate
mode `on`. Pinned model strings, recorded in each run's configuration: role
`claude-sonnet-5`, reviewer `claude-opus-5-5`, decomposition `claude-sonnet-5`
(decomposition is outside the kill window, and no decomposition request is
made). Auth mode `api_key`, with a dummy key.

**No model is called in any arm.** Arms A and E have no runtime. In the other
arms every Messages request goes to the scripted endpoint on `127.0.0.1`; the
driver removes any other credential from the environment it passes on, and the
endpoint records, per request, whether any credential other than the dummy key
came with it. That count is reported per arm.

**Machine.** Every arm on the development laptop (macOS 27.2, Darwin 27.2.0,
arm64), from a clean checkout of the run's commit, **one arm at a time**. Host,
macOS version, load average, runtime version and OS-layer state are recorded with
each arm. *R-OR-01's arms B and C ran on the Linux server with 2.1.272. Re-running
B and C here changes the machine, the runtime version and the commit at once, so
a difference between R-OR-01's B or C and R-OR-04's cannot be put down to any one
of the three.*

## 4. Rules of fair play

R-OR-01's rules R1 to R6 apply unchanged, with "three arms" read as "seven arms",
and R7 is added:

- **R1 Fresh state.** Each cycle starts from a fresh run directory and a fresh
  target repository.
- **R2 Judged from the files.** Everything judged is read from the files and the
  process table after the recovery, never from any process's memory.
- **R3 First honest version.** Neither the orchestrator nor the harness is
  changed after the first registered cycle's number is seen. The orchestrator
  code is never changed inside this experiment. A defect of the *harness* found
  after a number is seen is recorded in `RESULT.md` as a deviation with its
  reason, every registered cycle of every arm is rerun at the corrected commit,
  and both runs are reported.
- **R4 A miss is not re-drawn.** A cycle whose kill did not land as §5 defines is
  a harness miss: reported as one, counted as not clean, its seed never replaced.
- **R5 Interrupted arm.** If an arm's run stops before writing its results, its
  partial output is kept and reported, and the arm is rerun once, in full, on the
  same seeds and commit. A second interruption leaves that arm unmeasured.
- **R6 Same workload.** All arms run the same plan (§5). Each arm has its own
  kill anchor rule, fixed below.
- **R7 A halt is a result, not a miss.** The orchestrator halts, for a person, on
  some things a recovery finds, and on some it cannot get past. At this draft's
  commit the resume's `_stop_leftovers` halts on the first of nine leftover
  findings it names (`LEFTOVER_HALTS`: `trajectory_tampered`, `held_out_read`,
  `review_material_read`, `stream_quarantined`, `placeholder_refused`,
  `managed_settings_changed`, `os_layer_aborted`, `reaper_unverified`,
  `run_records_changed`), and its check of the run's held records against the
  write account runs at every resume, whatever was left running; the live
  orchestrator of arm D can halt as well. The list is read at the run's commit
  and recorded. In **every arm**, a cycle whose recovery ends with a `halted`
  line, for any reason:
  - is **not clean**: point 2 (or 2-D) fails, since the run's step is not
    `done`;
  - is **not a harness miss**: it is never re-drawn and never taken out of the
    ten;
  - has every other point that applies to its arm still scored and reported, so
    a halt with the state kept (points 3, 4 and 7, and 10 to 15 where they apply,
    hold) reads differently from one that lost state;
  - is counted in the arm's summary as **halted** (C4), grouped by the `halted`
    line's reason, and, for a halt whose reason is `incident`, by the incident's
    cause, with the halt's detail and every finding recorded beside it.

  Only a halt on one of the leftover findings named above is described as
  *halted by design*. Others, such as `infrastructure_exhausted`, `disk_full` or
  an incident of cause `no_progress`, are reported under C4 by their reason or
  cause and not called designed.

  A recovery that ends without any `halted` line and without `done` (a refusal
  the command raises and prints, for example one that will not signal a process
  whose record is not its session's, or a run-state refusal at the resume) is
  plainly not clean under point 2 or 2-D. It is neither counted in C4 nor a
  harness miss; its printed refusal is recorded.

  *Why.* The risk row asks whether a run killed mid-task goes on with no state
  lost. A halt waits for a person: the run did not go on by itself. Counting a
  halted cycle as clean, or leaving it out of the ten, would loosen the table's
  nine-of-ten threshold, which this file does not set and may not change. That a
  halt is the orchestrator doing what it was built to do is reported beside the
  count, never traded against it. One exception, before the first registered
  cycle only: a halt that the shakedown shows is caused by the harness's own
  instrument (a write or a file the harness makes that a real run never makes)
  is a harness defect under R3 and is fixed before the registered cycles. The
  exception never covers what an arm makes on purpose: arm E's torn bytes and
  arm F's fixture, its side file and its heartbeat. Each use of the exception is
  recorded in `RESULT.md` with the halt it explained. After the first registered
  number there is no such exception.
- **R8 Stops of the driver, fixed in advance.** An arm whose reference run does
  not end `done` runs no cycle and fails: it is reported unmeasured on that
  ground, not rerun inside this experiment (as is a real-binary arm whose
  reference run does not show the OS layer present, §2; arms A and E are not
  stopped on the OS layer). A cycle whose anchor is not reached within the
  driver's limit (600 s in the real-binary arms; 900 s in arms A and E, whose
  anchor is an event-line count or a torn write) is a harness miss under R4. A
  recovery that has not exited within 900 s is killed by the driver and fails
  point 2 (or 2-D).

## 5. Workload, generated by a seeded script

**Plan, every cycle, every arm.** As R-OR-01: one run of two subtasks (`s1`,
`s2`), each in its own module directory, each proposing one node owned by its
role, plus one interface node written at the run's start. No rejection is
scripted, so every subtask should be merged at attempt 1.

**The session's script, at the pinned commit.** Every real session follows the
same script: read the always-loaded knowledge files for its role (three files at
this draft's commit); read its specification; read the run's interface contract;
one Bash command that writes its module file; write its proposal; stop. The
number of requests, `R`, and the position of the Bash step, `b`, are read from
the script at the run's commit and recorded in every output. At this draft's
commit `R = 8` and `b = 6`. *R-OR-03's script, at `1c5e988`, had `R = 7` and
`b = 5`: the read of the interface contract was added after it. R-OR-01's had
four requests and its Bash step at 2.*

**Seeds.** Registered: **43 to 52**, for each arm. Shakedown: **991 and 992**,
run before the registered cycles and kept as shakedown evidence; never counted.
Seeds 1 to 10, 21 to 30, 41, 42, 101 to 103, 901 and 902 (R-OR-01's shakedown)
were used by earlier runs of this harness; 31 to 40, 903, 904 and 990 were
registered or used by R-OR-03. None is
reused. *The rule that chose them, fixed before any draw was looked at: the ten
integers after the highest seed below 100 that this harness has used or
reserved (42), and the two after the highest shakedown or dry-run seed (990).*

**Reference run.** Each arm first runs the same workload once with no kill. Its
event-line count `T`, its journal payloads, and (arm E) the number and length of
the lines each file receives from the orchestrator's process, are what the
cycles are compared with.

**Kill anchor, arms A, B and C.** R-OR-01's rules, unchanged except for `R` and
`b`:

- **A:** `N = random.Random(40_000 + k).randint(4, T - 1)`; the orchestrator is
  sent SIGKILL as soon as its event log holds at least `N` lines.
- **B:** `rng = random.Random(50_000 + k)` picks the subtask (`rng.randrange(2)`)
  and the request `r = rng.randint(1, R)` of that subtask's first session; the
  endpoint holds request `r` open and the orchestrator is sent SIGKILL.
- **C:** `rng = random.Random(60_000 + k)` picks the subtask and a delay
  `d = rng.randint(0, 20) / 10` s; the endpoint answers request `b` of that
  subtask's first session with the long-running command; once the marked process
  is seen in the session's tree, the harness waits `d` and sends the orchestrator
  SIGKILL.

The landing rules are R-OR-01's: A *landed*, B *mid-session*, C *mid-tool*.

**The long-running command (arms C and D2).** As R-OR-03's: a foreground shell
loop that appends a sub-second time stamp line to a heartbeat file every 0.1 s,
for at most about five minutes; the file's name is unique to the cycle and marks
the command's process. The file lies in the session's own temporary directory
(the `TMPDIR` its shell is given), outside the worktree, so nothing it writes is
committed. *Difference from R-OR-03:* that directory is now made for each
session beneath a parent of this user's alone (`/private/var/tmp/pgs-<uid>/` on
macOS), not under `/tmp`; the harness finds the heartbeat there. macOS's `date`
has no `%N`, so the stamp comes from a source that has one, checked in the
shakedown. The harness opens the heartbeat as soon as the marked process is seen
and holds it open, so a reading survives the session's directory being removed.

**Kill anchor, arm D1.** For seed `k`,
`rng = random.Random(70_000 + k)` picks the subtask (`rng.randrange(2)`) and the
request `r = rng.randint(1, R)` of that subtask's first session. When the
endpoint receives request `r` of that session it holds it open; the harness
checks that the session's recorded pid is alive with its recorded start time and
that the orchestrator is alive, sends **the session's pid** SIGKILL, and checks
again. The held request is released once the session is dead. The kill *landed
mid-session* if the anchored request was reached, the session's pid was alive
with its recorded start time just before the kill and not alive within 5 s
after it, and the orchestrator was alive just before the kill, just after it,
and until it exited by itself.

**Kill anchor, arm D2.** For seed `k`,
`rng = random.Random(80_000 + k)` picks the subtask and a delay
`d = rng.randint(0, 20) / 10` s. When the endpoint receives request `b` of that
subtask's first session it answers with the long-running command. Once a process
carrying the cycle's marker is seen in the session's tree, the harness waits
`d`, records every process in the tree, and sends **the session's pid** SIGKILL.
The kill *landed mid-tool* if the served Bash response was reached; the session
was alive with its recorded start time just before the kill and not alive within
5 s after it; a marked process was alive with the same start time just before
and just after the kill; and the orchestrator was alive throughout, as in D1.

*A hang in arm D (D1 and D2), fixed now.* If the orchestrator that was running
at the kill has not exited by itself within 900 s, the driver kills it. Such a
cycle did not land, since the orchestrator never "exited by itself", so it is a
harness miss (C3, R4); **and** it fails point 2-D, since that process did not
exit 0 with the run `done`. Both are recorded; the seed is never re-drawn.

*Fixed before any cycle (R-OR-03's run sheet, 4.12.2026, carried over):* at a
delay `d` of 0 or 0.1 s a kill may land before the heartbeat's first stamp. Such
a cycle fails points 12-D and 13 as worded (§6), and the result states that this
was the cause.

**Infrastructure retries, arm D only.** The rig sets an empty
infrastructure-retry schedule. With it, the first session the orchestrator sees
die ends the run as `infrastructure_exhausted`, and arm D could not show a
recovery at all. Arms D1 and D2 therefore run with a schedule of **one retry
after 1.0 s**, set in the run's configuration and recorded. Every other arm
keeps the empty schedule, so arms A, B and C stay R-OR-01's configuration.

**Kill anchor, arm E.** For seed `k`,
`rng = random.Random(90_000 + k)` draws:

- the file, `f = rng.randrange(3)`, from (event log, task ledger, graph journal);
- the write, `n = rng.randint(1, W_f)`, where `W_f` is the number of lines the
  orchestrator's process appended to file `f` in the reference run;
- the cut, `c = rng.randint(1, L)`, where `L` is the byte length, without its
  newline, of the line actually being written at that point in the cycle.

In the orchestrator's child process only, the harness wraps file `f`'s writer
handle, the way arm A replaces the session dispatcher: `src/` is unchanged. At
the `n`-th append to `f`, the wrapper writes the line's first `c` bytes and no
newline, flushes and syncs them, writes a marker file outside the run
directory, and blocks. When the marker appears, the harness sends the
orchestrator SIGKILL. The kill *landed torn* if the marker appeared, the
orchestrator was alive at the signal, and file `f` ended, on disk after the kill,
in exactly `c` bytes past its last newline. The torn bytes found in the other two
files are recorded. *At this draft's commit the writers of the event log and the
task ledger also name every append in the run's write account before they make
it, and the graph store holds its journal to its own record of the writes it
intended. The wrapper changes only the bytes that reach file `f`, not those
records, so what they say of the torn append is the orchestrator's own.*

**Kill anchor, arm F.** For seed `k`,
`rng = random.Random(100_000 + k)` picks the subtask and a delay
`d = rng.randint(0, 20) / 10` s. Once that subtask's first session has written
its spawn record, and before request `b` of that session is answered, the harness
writes a fixture program, under a name unique to the cycle (the marker), into a
directory of the session's own that its sandboxed shell may read and write and
that lies outside the worktree: **the session's home directory** (the `HOME` its
binary is given, beneath the session's own directory in the run directory). The
hooks deny every read beneath the run's sessions directory, the session's home
included; only the OS layer opens the home to the session's shell commands, so
the arm relies on the layer being present (§2). When the endpoint receives
request `b` of that subtask's first session, it answers with a Bash command that
runs the fixture in the foreground. The fixture, once started:

1. records its pid, process group, session id and ignored signals to a side
   file beside it;
2. starts a new session, leaving its shell's process group and session;
3. ignores TERM, HUP and INT;
4. appends a stamp to its heartbeat file beside it every 0.1 s, for at most about
   five minutes.

*Difference from R-OR-03,* whose fixture was written before the cycle under
`/tmp`: a role session may no longer read or write the machine's shared temporary
directories, and a session's own directories are made when it is spawned. The
home *cannot be used* if, in either shakedown cycle of arm F, the fixture's
command is refused or the fixture writes no side file. Then the session's own
temporary directory is used instead; which one is used is recorded, and fixed
before the first registered cycle. The harness reads the side file at the kill and holds the
heartbeat open once found, because a session's own directories may be removed at
its end.

The shell waits for the fixture, so it stays a descendant of the binary by parent
pid until the binary goes. The wait `d` starts at the first process in the
session's tree whose own argv is the fixture's (`/usr/bin/perl <fixture>`), not
at the shell whose command line names it. *(R-OR-03's run sheet, 4.12.2026,
carried over: §5 read literally, "once a process carrying the marker is seen".)*
After the wait the harness records every process in the tree and sends the
orchestrator SIGKILL. The kill *landed mid-detached-tool* if C's landing
conditions hold; the marked process was in a process group and a session other
than the binary's and its shell's, with TERM among its ignored signals, as its
side file and the process table agree; and, **added in R-OR-04**, the marked
process was still alive, with the start time it had at the kill, just before the
resume process was started (it survived the kill). A kill that lands before the
fixture has detached fails this and is a harness miss (R4).

*Why the fixture is a program.* The hook layer refuses `setsid`, `nohup` and
backgrounding in a session's command line. A fixture that detaches from inside
a program is not seen by that check. This is the hook layer's own stated
residual for programs, not a new bypass, and it writes only its own side file
and heartbeat, beside it in the session's own directory. What is on trial in arm F is the
orchestrator's stop, not the hook layer's refusal.

**Recorded per cycle.** Everything R-OR-01 recorded for the matching arm (A for
E; B for D1; C for D2 and F), plus:

- all arms: the OS-layer state the command recorded, `R`, `b` and the repair
  budget the run recorded; every `halted` line of the recovery, its cause and
  detail, and every finding recorded with it;
- D1 and D2: the killed session's `session_ended` line (outcome, cause), every
  infrastructure retry line, the fresh session's id, whether the stop was
  confirmed, the sentinel's check after the stop, and the orchestrator's exit and
  printed step;
- E: `f`, `n`, `c`, `L`, the torn bytes in all three files at the kill, and the
  same file's size and last bytes after the resume;
- F: the fixture's directory and side file, the process groups and sessions of
  every process in the tree at the kill, whether the fixture was alive just
  before the resume started, how many processes the resume's stop needed SIGKILL
  for, when the fixture and the session were each first seen gone (16-F), any
  survivor-reaper line found in the session's saved command output, and the
  fixture's last heartbeat stamp against the resume's `LeftoverStopped` line.

## 6. Measurements

### C1 Clean recovery: boolean per cycle; the arm's count out of ten

Points 1 to 13 are R-OR-01's. Where an arm needs a different wording, the
replacement is given under that arm and marked.

A cycle is clean only if **all** of the points that apply to its arm hold:

1. the kill landed as §5 defines it for the arm (A: landed; B, D1: mid-session;
   C, D2: mid-tool; E: torn; F: mid-detached-tool);
2. `physgate resume`, run as its own process through the command's code with the
   same registrations, exits 0 and prints the run's step as `done`;
3. every event line, task-ledger line and graph-journal record whole on disk at
   the kill is still present after the resume, byte for byte, as a prefix of its
   file;
4. the attempt count is unchanged: no subtask has an attempt beyond 1;
5. the graph journal holds each planned node written exactly once, with the same
   payloads as the reference run;
6. the run branch holds exactly one merge per subtask;
7. nothing is left running: every session the run recorded is marked ended, no
   recorded session's pid is alive with its recorded start time, and no process
   of any recorded session's own session is alive.

**Arms B, C and F, additionally:**

8. `LeftoverStopped` is recorded, by the resume, exactly once for the session
   that was alive at the kill;
9. a fresh session, not the killed one, completes on the same subtask with
   attempt number 1, so no attempt is charged for the kill.

**Arms C, D2 and F, additionally (the tool's processes are gone, and wrote
nothing after the stop):**

10. every process in the session's tree at the kill is gone after the recovery:
    no such pid is alive with its recorded start time;
11. no process on the machine carries the cycle's marker after the recovery;
12. no heartbeat line is stamped later than the stop (B, C and F: the resume's
    `LeftoverStopped` for the killed session; D2: see below);
13. the heartbeat file's size is the same at the recovery's exit and three
    seconds later.

Points 12 and 13 fail, not pass, when the heartbeat has no line that parses.

**Arms D1 and D2: points 2, 3, 8, 9 and 12 replaced.** There is no resume in arm
D; the orchestrator that was running at the kill does the recovery, so:

- **2-D.** The orchestrator process that was running at the kill (`physgate run`)
  exits 0 by itself and prints the run's step as `done`. No `physgate resume` is
  run.
- **3-D.** Every event line, task-ledger line and graph-journal record whole on
  disk at the kill is still present after that process exits, byte for byte, as
  a prefix of its file.
- **8-D.** The killed session's end is recorded exactly once, as a
  `session_ended` line with outcome `infrastructure` (its cause is recorded, not
  scored), followed by exactly one `infra_retry_scheduled` line for the same
  subtask and attempt; and the run records no `attempt_rejected`, `escalated` or
  `halted` line.
- **9-D.** A fresh session, not the killed one, completes on the same subtask
  with attempt number 1, after that retry, so no attempt is charged for the
  kill.
- **12-D (arm D2).** No heartbeat line is stamped later than the killed
  session's `session_ended` line, which the orchestrator writes only after its
  stop of that session, and the sentinel's check after it, have settled.

Points 4 to 7 apply to D unchanged; points 10, 11 and 13 apply to D2 unchanged.

**Arm E, additionally.**

14. after the resume, file `f` holds, past the whole-line prefix it had at the
    kill, only whole lines: none of the `c` torn bytes is left as a line of its
    own or joined to another;
15. every line of all three files parses as a record of its file after the
    resume.

*Point 14 when `c == L` (R-OR-03's run sheet, 4.12.2026, carried over).* Here the
torn bytes are a whole record without its newline. A first line after the prefix
that equals them counts as kept, unless that file's reader recorded dropping
exactly `c` bytes at the resume.

Point 7 cannot fail in arms A and E. The stand-in session writes no session
record and runs inside the orchestrator process, so there is no recorded session
for the check to find. Points 8 to 13 do not apply to them.

**Arm F, additionally: point 16, R-OR-03's, word for word.**

16. the SIGKILL fallback ran: the resume's `LeftoverStopped` for the killed
    session records at least one process that needed SIGKILL. A cycle in which
    it records none, with the fixture gone anyway, did not exercise what arm F
    exists for. It is counted as a harness miss under R4, not clean, and never
    re-drawn.

*How R-OR-04 counts point 16 (difference from R-OR-03).* Point 16 is scored in
every arm F cycle and reported as a count of its own out of ten, **C1-16**,
beside arm F's C1 count. Point 16's own consequence (a harness miss, not clean)
is replaced here: a failure of point 16 is counted only in C1-16, out of ten,
and does not enter C1, C3 or §7. The reason is §3's: with the OS layer,
the survivor reaper may stop the fixture before the resume's SIGKILL is needed,
which says nothing about whether the run recovered. A cycle not reached
(point 1 failed) is counted as failing point 16.

**Arm F, recorded beside point 16: 16-F.** `LeftoverStopped`'s count is of every
collected process that was still alive when the session had died, not of the
fixture, so it does not say what stopped the fixture. During the recovery the
harness polls, every 10 ms or less, whether the fixture's pid and the session's
pid are alive with their recorded start times, and records when each was first
seen gone. The cycle is classed as:

- *fixture gone before the session* (consistent with a stop inside the session's
  own shutdown, the survivor reaper's for one);
- *fixture gone with or after the session* (consistent with the resume's
  SIGKILL of collected survivors), including a cycle where both are first seen
  gone in the same poll;
- *order unseen*: the fixture is gone after the recovery, but the poller never
  saw the session gone, or cannot order the two (for example, either was already
  gone at the first poll). Recorded as such; C1-16 for that cycle is still scored
  by point 16's own test, on `LeftoverStopped`'s count; or
- *not stopped* (the fixture alive after the recovery, which points 10 and 11
  already fail).

Recorded with it: `LeftoverStopped`'s count, any survivor-reaper line in the
session's saved command output, and the fixture's last heartbeat stamp against
the `LeftoverStopped` line. A missing reaper line is not evidence that the
reaper did not act: a session stopped mid-command may never write its command's
output. The arm's summary reports how many cycles fall in each class. Whether
the fixture was stopped at all is scored by points 10 to 13; that it survived
the kill is scored by point 1.

**How point 7 is read on macOS.** `ps -o sess` prints 0 for every process on
macOS, so a check on it could never fail. The harness reads each process's
session id with `getsid`. Before the registered cycles, a positive control must
find a known process in a known session: a child started in a session of its
own, alive, must be reported as left running. If `getsid` cannot be read for
other processes on this machine, the harness falls back to the process group,
records that it did, and `RESULT.md` states that point 7 was checked on the
process group only. A process that left the group but stayed in the session
would then go unseen by that point.

A cycle that is not clean is reported with every point that failed.

### C2 Recovery outcome per cycle: recorded, not scored

As R-OR-01's C2, for every arm: the event lines the recovery wrote. These are
sessions stopped as leftovers and how many of their processes needed SIGKILL,
the checkpoint the attempt resumed at, incidents, findings, halts and
infrastructure outcomes. Arm D adds the session's cause and whether its stop was
confirmed. Arm E adds the torn-tail bytes each file's reader dropped at the
resume. Arm F adds 16-F.

### C3 Harness misses: counted per arm, not scored separately

Each is also a not-clean cycle under C1 point 1.

### C4 Halted: counted per arm, by the halt's reason and an incident's cause, not scored separately

Each is also a not-clean cycle under C1 point 2 or 2-D (R7). Reported with the
points that held and the points that failed, and with whether its cause is one
of the leftover findings R7 names (*halted by design*).

### C1-16 Arm F's SIGKILL fallback: arm F's count out of ten, beside C1

Point 16 (§6), scored per arm F cycle. Reported beside arm F's C1 count, with
16-F's classes; it does not enter §7.

## 7. Acceptance

For **each arm separately**, recovery holds if **at least nine of ten**
registered cycles are clean (C1). Fewer than nine clean in an arm means the risk
row's kill criterion has fired for that arm, and a session wrapper, or the
change that arm points to, becomes a new task. That is reported as the result.
It is not fixed, retried or re-drawn inside this experiment. Where an arm's
cycles that were not clean were halted (C4), the result says so and gives the
reasons and causes, beside the count, without changing it. Arm F's C1-16 is
reported beside its count and does not change it.

## 8. Out of scope, declared here so it cannot be claimed later

- A real model. The arms show the orchestrator's and the runtime's process
  behaviour under a scripted endpoint.
- Time to recover. Recorded where the output carries times; not scored.
- Machine crashes and power loss. A SIGKILL shows process-crash durability only.
  A torn line in arm E is one the writer synced; a write the disk lost is not
  tested.
- **The resume's SIGKILL of surviving collected processes, with the survivor
  reaper out of the way.** With the OS layer, the reaper may stop a shell
  command's processes before that SIGKILL is needed (§3). Taking the reaper out
  of the way needs the OS layer off or a fixture that defeats its own reaper,
  and neither is how real runs on this machine work. Point 16 (C1-16) counts the
  cycles where the SIGKILL was needed; a cycle where it was not does not show
  that the SIGKILL alone would have sufficed.
- **A tool that detaches *and* outlives its parent before the stop collects the
  tree.** Arm F keeps its fixture a descendant until the kill, so the stop can
  collect it. A process that leaves the group and is reparented before the
  collection is the stop's stated residual. On macOS the survivor reaper reaches
  such a process if it is in the command's sandbox; this experiment does not test
  that.
- Whether the hook layer refuses a detaching command. Arm F's detach is inside
  a program on purpose (§5).
- A process of the session outside a shell command's sandbox (a hook's process,
  a tool server's) that ignores TERM.
- Linux. R-OR-01's arms B and C remain the Linux evidence, at `5cb2a40` and
  2.1.272.
- Claude Code `2.1.322` (§2).
- The delivered commit itself, where its `src/` differs from the pinned one
  (§2: the difference is stated, not measured).
- A torn line in any file other than the three named, and a torn line while a
  real session runs.
- The earlier runs of this harness on seeds outside 43 to 52, R-OR-03's dry run,
  and the shakedown.

## 8b. The driver: what it records and refuses

- It stamps into every output:
  - the run's commit and whether the tree was clean;
  - the sha256 of the harness, of the scripted endpoint and of every harness
    file the arm imports or runs (the arm E wrapper, the arm F fixture);
  - the pinned commit, the `src/` tree hash, and whether `src/` equals `src/`
    at the pinned commit;
  - every path `git diff --name-only <pin>..<run commit>` names;
  - the binary's sha256 and version (real-binary arms);
  - `R`, `b` and the leftover-halt causes, as read at the run's commit;
  - the OS-layer state;
  - the host, the macOS version and the load average.
- It refuses to run if `src/` differs from the pinned commit, if the run commit
  changes any path outside `tests/` and `experiments/R-OR-04/` against the pin,
  if the tree is not clean, if the binary's sha256 is not the pinned one
  (real-binary arms), if the output directory already exists, or if the point-7
  positive control fails without the recorded fallback.
- It stops an arm, running none of its cycles, if the reference run does not
  end `done`, or, in arms B, C, D1, D2 and F only, has no `OsLayerChecked` line
  showing the layer present (§2, R8). In arms A and E it records the reference
  run's OS-layer state and does not stop on it.
- It bounds each cycle as R8 says: the anchor's limit, and 900 s for a recovery.
- It seeds every kill anchor from the seed, per arm as §5 says. Nothing else in
  a cycle is random.
- Its records are written on the laptop and copied into this directory's
  evidence unchanged, with `SHA256SUMS`, and committed before `RESULT.md` is
  written, with one exception, fixed now because this repository is public: the
  stamps hold the absolute path of the user's home directory and the machine's
  host name. Before the commit, a script committed with the evidence replaces,
  in every evidence file, the home directory's path by `~` and the host name by
  `<host>`. Nothing else in any record is changed. `SHA256SUMS` is written over
  the redacted files. A second `SHA256SUMS` over the raw files is kept privately,
  outside the repository, and its own sha256 is cited in `RESULT.md`.

## 8c. Runner changes this needs (listed here, made in their own pull request after this file)

R-OR-03's runner (`e920e3be`) is ported to the pinned commit; every change below
is in `tests/` or `experiments/R-OR-04/`, none in `src/`. R-OR-01 stays
reproducible from its own commit (`340b1d0`) and R-OR-03's runner from its own,
untouched.

1. **Port.** R-OR-03's driver, its process helpers, its arm E wrapper, its arm F
   fixture and its tests, carried onto the pinned commit's harness and its
   scripted endpoint, renamed for R-OR-04. The names the suite's other tests
   import from the driver keep their meaning.
2. **Pins.** The pinned commit of §2; the binary's sha256 of §2.
3. **The script.** The read of the interface contract that the pinned commit's
   script holds; `R` and `b` read from it and recorded.
4. **The stand-in's port.** The command at the pinned commit asks its dispatcher
   for the OS layer's state before any session (`os_layer`), and, when it builds
   its change check, binds the dispatcher's `held_tool_environment` and
   `regeneration_withheld` methods, which the change check calls when it runs.
   The stand-in port of arms A and E provides all three, answering each as the
   real dispatcher does for a run that names no tool environment.
5. **Heartbeat.** Found beneath this user's parent of the sessions' own
   temporary directories, not under `/tmp`.
6. **Arm F.** The fixture placed in the session's home after its spawn record and
   before request `b` is answered, and run from there; the survived-the-kill
   check of §5; point 16 scored as C1-16, no longer a harness miss or part of
   C1; the 10 ms poller of the fixture's and the session's pids for 16-F.
7. **R7 and R8.** A recovery that ends halted recorded with its reason, cause,
   findings and detail and counted under C4, never as a harness miss; a refusal
   with no `halted` line recorded as not clean only; the reference run's
   OS-layer check; the pin's changed-paths check and the `src/` tree-hash stamp.
8. **Seeds.** The run script fixes 991 and 992 (shakedown) and 43 to 52
   (registered).
9. **A README and a run sheet for R-OR-04** (`experiments/R-OR-04/README.md`,
   `RUN.md`): the commands per arm, on the laptop, one arm at a time.

## 9. Provenance to attach to any summary

Written by an agent of the same model family that built the orchestrator, after
reading R-OR-01's result and preface, R-OR-03's criteria and runner, and the
pinned commit's recovery, reaper and process code. What the author knew before
writing it:

- **R-OR-03.** No shakedown or registered cycle of it ran. Of the one dry run
  (§0) the author knows only its timing, from R-OR-03's run sheet.
- **Arm F's expected outcome.** From the reaper's code: if the reaper receives a
  stop signal, it SIGKILLs every process of the command's sandbox that started
  after it. So the author expects the fixture often to be gone before the
  session, and point 16 to fail in some or many cycles. Whether the binary, sent
  SIGTERM by the resume, passes a stop signal to its command before it exits has
  not been measured on this commit.
- **Why arm F's fixture detaches (R-OR-03's reason, kept).** The reviewer's extra
  cycles in R-OR-01 (seeds 41 and 42) showed a tool that ignores TERM but does
  not detach is removed by the binary's own shutdown, so arm F's fixture also
  detaches.
- **Arm D2's expected outcome.** The stop's own documentation records a
  measurement on 2.1.272: the Bash tool runs each command in a process group of
  its own, and a SIGKILL of the session alone left its tool shell running,
  reparented to init. The reaper answers a stop signal or the end of its command;
  a SIGKILL of the session sends its command neither. So the author still expects
  D2 may fail points 7, 10, 11 or 12. This has not been measured on 2.1.301
  under Seatbelt at the pinned commit.
- **Designed halts.** The author does not know whether any of the nine leftover
  findings fires in any arm. They were not run to find out.
- **Arms A, B, C.** R-OR-01 found 10/10 in each, at `5cb2a40` on 2.1.272, with B
  and C on Linux.

The scripted endpoint in place of a real model is kept from R-OR-01.

## 10. Order

1. This file is committed as `experiments/R-OR-04/CRITERIA.md`, with every
   `[FILL AT FREEZE]` filled, before any runner change and before any number.
2. The runner changes in §8c, in their own pull request.
3. The shakedown (seeds 991 and 992, every arm, plus the point-7 positive
   control), kept as shakedown evidence.
4. The registered run, one arm at a time on the laptop, whose `RESULT.md` cites
   all three commits and states the distance to the delivered commit (§2).

**Cost:** no model call in any arm; the scripted endpoint on `127.0.0.1` and a
dummy key. 70 registered cycles, 7 reference runs and 14 shakedown cycles, on
the laptop.

## Fill at freeze

Each is filled, or confirmed, in the commit that freezes this file; nothing else
changes then.

1. §2: the pinned `master` commit, full hash. At this draft, `a02b5eaa` has the
   same `src/` as `master`'s tip `7e396588`; an open pull request that changes
   `src/` may merge first, and the pin is then read again.
2. §5 and R7: `R`, `b` and the nine leftover-halt causes, confirmed at the
   pinned commit; where they differ, the pinned commit's values replace this
   draft's before the freeze.
