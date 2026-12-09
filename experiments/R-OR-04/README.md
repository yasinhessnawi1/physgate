# R-OR-04 — how to run it

The pre-registration is `CRITERIA.md`. This file says how the cycles are driven,
what the records hold, and where they go. The owner's short run sheet, with the
exact commands, the times and the stop conditions, is `RUN.md`.

R-OR-04 supersedes R-OR-03, which never ran (CRITERIA §0). Its runner is
R-OR-03's, carried onto the current orchestrator; R-OR-03's own files are not
touched, and R-OR-01 stays reproducible from its own commit.

## What runs from where

- **Pin.** The orchestrator under test is `src/` at the master commit CRITERIA §2
  names at its freeze (the *pin*). The run's commit changes only `tests/` and
  `experiments/R-OR-04/` against it. The driver takes the pin as a parameter
  (`--pin`, the full hash) and refuses unless it is the commit CRITERIA §2 names
  (a §2 still to be filled refuses), it is an ancestor of the run's commit,
  `src/` at the run's commit is `src/` at the pin, both read as tree hashes, and
  `git diff --name-only --no-renames <pin>..HEAD` names only paths under
  `tests/` and `experiments/R-OR-04/`. It stamps the `src/` tree hash and every
  changed path.
- **Machine.** The development laptop (macOS, arm64), one arm at a time, from a
  clean checkout of the run's commit (CRITERIA §3). Nothing else heavy runs
  beside it: no model run, no test suite, no other `physgate run`.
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
`experiments/R-OR-04/run_arm.sh <arm> <phase> <out-root> <pin>`, which fixes the
seeds to the phase's (shakedown `991-992`, registered `43-52`) and keeps the log.

| Arm | `--arm` | Session | Killed | Recovery | Anchor (§5) |
|---|---|---|---|---|---|
| A | `fake` | stand-in | orchestrator | `physgate resume` | `Random(40_000+k)`: event-line count |
| B | `real` | real binary | orchestrator | `physgate resume` | `Random(50_000+k)`: a held request |
| C | `tool` | real binary | orchestrator | `physgate resume` | `Random(60_000+k)`: the Bash step, delay `d` |
| D1 | `session-request` | real binary | the session | the live orchestrator | `Random(70_000+k)`: a held request |
| D2 | `session-tool` | real binary | the session | the live orchestrator | `Random(80_000+k)`: the Bash step, delay `d` |
| E | `torn` | stand-in | orchestrator | `physgate resume` | `Random(90_000+k)`: file, write, cut |
| F | `detached` | real binary | orchestrator | `physgate resume` | `Random(100_000+k)`: the Bash step, delay `d` |

It refuses to start, printing why (`{"refused": [...]}`, exit 2), if
`PHYSGATE_CLAUDE_BIN` is not set, the tree is not clean, the pin is not the full
hash of a commit here, `src/` is not `src/` at the pin, the run's commit changes
a path outside `tests/` and `experiments/R-OR-04/` against the pin, the binary's
sha256 is not the pinned one (real-binary arms), `<out>/<arm>` already exists,
or the point-7 positive control fails.

It runs no cycle (exit 3) if the reference run does not end `done`, if in arm E
a file received no line from the orchestrator's process, or, in the real-binary
arms B, C, D1, D2 and F only, if the reference run has no `OsLayerChecked` line
showing the OS layer present. Arms A and E record their reference run's state
and are not stopped on it (CRITERIA §2, R8).

Limits (R8): 600 s to reach the anchor in the real-binary arms, 900 s for the
event-line count or the torn write in A and E; a recovery not exited within
900 s is killed and recorded (`recovery_timed_out`).

## The runner changes (CRITERIA §8c)

All in `tests/` and this directory; `src/` is unchanged.

1. **Port.** R-OR-03's driver (`kill_cycles.py`), its process helpers
   (`r_or_04_procs.py`), its arm E wrapper (`r_or_04_torn_writer.py`), its arm F
   fixture (`r_or_04_detached_fixture.pl`) and its tests
   (`test_the_r_or_04_runner.py`), on the current scripted endpoint, rig and
   stand-in roles. The names the suite's other tests import from the driver
   (`SUBTASKS`, `Anchor`, `build`, `child`, `printed_step`, `session_of`,
   `session_script`, `left_running`, `node`) keep their meaning; a test holds
   their signatures.
2. **Pins.** The commit pin is the `--pin` parameter (above); the binary's
   sha256 is 2.1.301's.
3. **The script.** It reads the run's interface contract before its Bash step.
   `R` and `b` are read from it (`script_shape`) and recorded in every output:
   `R = 8`, `b = 6` at this commit.
4. **The stand-in's port (arms A and E).** The command asks its dispatcher for
   the OS layer's state before any session, and binds its
   `held_tool_environment` and `regeneration_withheld` for the change check. The
   stand-in port hands all three to a real dispatcher built from the arguments
   the command gave, so each is the real dispatcher's answer for a run that
   names no tool environment. That dispatcher starts no session; the only
   programs it runs are the OS-layer probe's own trial commands, as the real
   command's dispatcher does when asked for the layer.
5. **Heartbeat (arms C and D2).** Found beneath this user's parent of the
   sessions' own temporary directories (`/private/var/tmp/pgs-<uid>/` on macOS),
   one to three levels down, or failing that from the marked process's open
   output; held open once found.
6. **Arm F.** When request `b` of the subtask's first session arrives, and before
   it is answered, the endpoint's anchor reads the session's spawn record, writes
   the fixture into the session's home (`run/sessions/<id>/home/`) under a name
   unique to the cycle (the marker), and serves `/usr/bin/perl
   "$HOME/<name>"; true`. The side file is read and copied at the kill. Just
   before the resume starts, the fixture must still be alive with its kill-time
   start (added to the landing check). A 16-F poller then reads, every 5 ms, the
   fixture's and the session's start times from the kernel's record of each pid
   (one `sysctl` each; `ps` of the machine is too slow), records when each is
   first seen gone, the largest gap between polls and whether it kept within
   10 ms (`interval_kept`), and the cycle is classed
   *fixture gone before the session*, *with or after the session*, *order
   unseen* or *not stopped*. Point 16 (`LeftoverStopped.killed ≥ 1`, with the
   kill landed) is scored in every arm F cycle and counted only as C1-16: it is
   not in `checks`, `clean` or `harness_miss`. Any survivor-reaper line in the
   session's saved stream is recorded beside it. The fixture's place is the
   constant `FIXTURE_PLACE` (`home`), stamped; the session's own temporary
   directory is the shakedown's fallback (RUN.md).
7. **R7 and R8.** Every `halted` line a recovery writes is recorded with its
   reason, its cause (an incident's, from the `incident` or `findings_recorded`
   line before it), its detail and the findings, and whether it is *by design*
   (cause among the loop's `LEFTOVER_HALTS`, stamped as read at the run's
   commit). The summary counts them under C4 by reason and by incident cause. A
   halt is never a harness miss. A recovery with neither `done` nor a `halted`
   line keeps its printed end (`refusal`). The pin check and the OS-layer stop
   are above.
8. **Seeds.** `run_arm.sh` fixes 991 and 992 (shakedown) and 43 to 52
   (registered).
9. **This README** and `RUN.md`.

Also carried from R-OR-03: the point-7 positive control and the `getsid` read
(with the process-group fallback, recorded), the heartbeat's Perl stamp, arm D's
one-retry schedule, arm E's torn writer and points 14 and 15, and arm F's
landing check against the kernel's record of ignored signals.

## The records

Each invocation writes `<out>/<arm>/results.json`, a summary and one record per
cycle, and prints the same records as JSON lines (the arm's log). Every cycle's
run directory and target repository stay under `<out>/<arm>/seed-<k>/`.

Each cycle record has `checks`, one boolean per C1 point that applies to the arm,
named by its number (`"7 nothing left running"`, `"8-D …"`), and `clean`, all of
them. `harness_miss` is C3. `halted` and `halts` are C4's record; `refusal` a
recovery's printed end when it neither finished nor halted. `R`, `b`,
`repair_budget`, `os_layer` and `src_tree` are recorded per cycle. Arm F adds
`fixture`, `point_16` and `16F`. `recovery_outcome` is C2.

The summary holds `kills_landed`, `harness_misses`, `clean`, `not_clean` (the
failed points per seed), `halted` (C4: count, by reason, by incident cause, by
design, and each seed's halts), `refused_without_halt`, `recovery_timed_out`,
`repair_budgets_seen`, `os_layer_states_seen` and whether there was one state
only, the endpoint's credential count, and, in arm F, `c1_16` and
`16F_classes`.

## Evidence

- `evidence/shakedown/`: seeds 991 and 992, every arm, before the registered
  cycles, with the positive control each arm's stamp carries. Never counted.
- `evidence/registered/`: each arm's `results.json` and log, copied from the
  laptop unchanged, with `SHA256SUMS` over every file there, committed before
  `RESULT.md` is written (CRITERIA §8b).
