# R-OR-03 — how to run it

The pre-registration is `CRITERIA.md`, frozen at `37504966`. This file says how
the cycles are driven, what the records hold, and where they go. The owner's
short run sheet, with the exact commands, the times and the stop conditions, is
`RUN.md`.

## What runs from where

- **Base.** The runner is built on the freeze commit `37504966`, whose `src/` is
  `src/` at `1c5e988` (CRITERIA §2). The run's commit changes only
  `tests/integration/orchestrator/`, `tests/` helpers it imports, and this
  directory. It is not a commit on `master`: `master`'s `src/` has moved on, and
  the driver refuses any `src/` but the pinned one.
- **Machine.** The development laptop (macOS, arm64), one arm at a time, from a
  clean checkout of the run's commit (CRITERIA §3). Nothing else heavy runs
  beside it: no model run, no test suite.
- **Binary.** Claude Code `2.1.301`, darwin-arm64, sha256
  `1f04c69e…0276b99`, named by `PHYSGATE_CLAUDE_BIN` (every arm: the run's
  configuration records the binary's version even where the stand-in session
  never starts it). The driver refuses another binary in the real-binary arms.
- **No model is called.** Real sessions talk to a scripted endpoint on
  `127.0.0.1` with a dummy key; every other credential is taken out of the
  environment the driver passes on, and the endpoint counts any request that
  carried one (`requests_with_another_credential`, per arm).

## The driver

`tests/integration/orchestrator/kill_cycles.py`, one invocation per arm, or
`experiments/R-OR-03/run_arm.sh <arm> <phase> <out-root>`, which fixes the seeds
to the phase's (shakedown `903-904`, registered `31-40`) and keeps the log.

| Arm | `--arm` | Session | Killed | Recovery | Anchor (§5) |
|---|---|---|---|---|---|
| A | `fake` | stand-in | orchestrator | `physgate resume` | `Random(40_000+k)`: event-line count |
| B | `real` | real binary | orchestrator | `physgate resume` | `Random(50_000+k)`: a held request |
| C | `tool` | real binary | orchestrator | `physgate resume` | `Random(60_000+k)`: the Bash step, delay `d` |
| D1 | `session-request` | real binary | the session | the live orchestrator | `Random(70_000+k)`: a held request |
| D2 | `session-tool` | real binary | the session | the live orchestrator | `Random(80_000+k)`: the Bash step, delay `d` |
| E | `torn` | stand-in | orchestrator | `physgate resume` | `Random(90_000+k)`: file, write, cut |
| F | `detached` | real binary | orchestrator | `physgate resume` | `Random(100_000+k)`: the Bash step, delay `d` |

The driver refuses to start, printing why, if `PHYSGATE_CLAUDE_BIN` is not set,
the tree is not clean, `src/` is not `src/` at `1c5e988`, the binary's sha256 is
not the pinned one (real-binary arms), `<out>/<arm>` already exists, or the
point-7 positive control fails.

## The runner changes (CRITERIA §8c)

All in `tests/`; `src/` is unchanged.

1. **Pins.** `SRC_COMMIT = "1c5e988"`, `BINARY_SHA256` the darwin-arm64 2.1.301
   hash; the 2.1.272 / linux-x64 comments are gone.
2. **Session check on macOS (point 7).** `left_running` reads each process's
   session with `getsid` (`r_or_03_procs.py`), not `ps -o sess`. Before any
   cycle the driver runs the positive control: a leader started in a session of
   its own forks a child and exits; the child must be reported as left running
   in that session, and nothing once it is killed. If `getsid` cannot be read
   for other processes, the process group stands in and the output says so
   (`point7_reads`, `point7_fallback_to_process_group`).
3. **The Bash step's position.** `R` and `b` are read from the session script
   (`script_shape`): at this commit `R = 7`, `b = 5`. Both are in every output.
4. **Heartbeat.** Arms C and D2 serve a foreground loop that appends a Perl
   `Time::HiRes` stamp (sub-second) every 0.1 s to a file named for the cycle in
   the session's own temporary directory (`$TMPDIR`), for about five minutes at
   most. The loop's output is redirected once, so the shell holds the file open;
   the harness opens it as soon as the marked process is seen, so arm D2's
   reading survives the live orchestrator removing that directory. Points 12
   and 13 fail when the heartbeat has no line that parses.
5. **Arm D.** The harness sends SIGKILL to the session's recorded pid (checked
   against its recorded start time), lets the orchestrator recover by itself,
   runs no resume, and gives D's run configuration the one-retry schedule
   (`infra_retry_delays_s = (1.0,)`); every other arm keeps the rig's empty
   schedule. Points 2-D, 3-D, 8-D, 9-D and 12-D are scored.
6. **Arm E.** `torn_writer.py`, in the `physgate run` child only: `Path.open`
   is wrapped so the three files' writer handles count their writes; at the
   drawn write the line's first `c` bytes are written, flushed and synced, a
   marker file is written beside the run directory, and the process blocks
   until the SIGKILL. The reference run counts each file's lines from the
   orchestrator's process (`W_f`) and their lengths. In the resume child each
   reader's torn-tail drop is recorded (C2). Points 14 and 15 are scored.
7. **Arm F.** `detached_fixture.pl`, copied per cycle to
   `/private/tmp/r-or-03-<tag>-seed-<k>/` (where the sandboxed shell may read,
   run and write, outside the worktree): it records itself, calls `setsid`,
   ignores TERM, HUP and INT, records itself again, and stamps its heartbeat
   beside it. The wait `d` starts at the first process in the tree whose own
   argv is the fixture's (not at the shell whose command line names it); a kill
   before the fixture has detached is a harness miss. The landing check holds its side file to the
   process table: the
   group and session from `getpgid` and `getsid`, and the ignored signals from
   the kernel's own record of the process (`sysctl` `kinfo_proc`, because macOS
   `ps` has no column for them). Point 16 reads `LeftoverStopped.killed`.
8. **Stamps.** Per arm: commit, clean tree, `src/` equality, the sha256 of every
   harness file the arm imports or runs, the binary's sha256 and version, `R`
   and `b`, the point-7 reading and its control, host, macOS version and load
   average. Per cycle: the OS-layer state from every `OsLayerChecked` line.
9. **This README**, and `RUN.md`.

Three further harness fixes were needed for the driver to run at this commit:
the role register at `1c5e988` lacks the suite's `electrical` stand-in, so the
driver registers it (`tests/stand_in_roles.py`); the command refuses a review
root whose path holds a word naming what is measured, so the (never used)
review root is a fixed path outside the output; and the command asks its
dispatcher for the OS layer's state before any spawn, which the rig's stand-in
port could not answer, so arms A and E stopped at once. The stand-in port
(`StandInPort`) now judges the machine as the real dispatcher does, so A and E
record the OS-layer state the command measured.

The driver also runs no cycle when the reference run does not end `done`, or,
in arm E, when a file received no line from the orchestrator's process.

## The records

Each invocation writes `<out>/<arm>/results.json`, a summary and one record per
cycle, and prints the same records as JSON lines (the arm's log). Every cycle's
run directory and target repository stay under `<out>/<arm>/seed-<k>/`.

Each cycle record has `checks`, one boolean per C1 point that applies to the arm,
named by its number (`"7 nothing left running"`, `"8-D …"`), and `clean`, all of
them. `harness_miss` is C3 (and, in arm F, a cycle where point 16 failed). The
summary holds `kills_landed`, `harness_misses`, `clean`, `not_clean` (the failed
points per seed), `os_layer_states_seen` and whether there was one state only,
and the endpoint's credential count. `recovery_outcome` per cycle is C2.

## Evidence

- `evidence/shakedown/`: seeds 903 and 904, every arm, before the registered
  cycles, with the positive control each arm's stamp carries. Never counted.
- `evidence/registered/`: each arm's `results.json` and log, copied from the
  laptop unchanged, with `SHA256SUMS` over every file there, committed before
  `RESULT.md` is written (CRITERIA §8b).
