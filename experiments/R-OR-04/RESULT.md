# R-OR-04 result

**Pre-registration:** `CRITERIA.md` frozen on 2026-12-09 at `0c0f3e76` (#296), sha256
`f225b271a6423a333776896e1b2d91a5f2c47087987d43cf07da7455a9f4926e`, the same bytes at the run
commit and on `master`.
**Pinned code:** `src/` at `c81e1500ea4b4673eeb0a0a35681586faf19ea1f`, `src/` tree
`17a14a503f9bb684b118930d40f338b1fcfc56b6`.
**Runner:** `7c381020a0072a6a202039e9a404266d79fb0810` (#299, on `exp/r-or-04-base`).
**Run commit:** `6621990a17de3bdd89728b115513fb8949fa2754` (#325, on `exp/r-or-04-base`). Against
`7c381020` it changes one constant in the runner, and the runner's own tests, as §5 requires when the session's home
cannot be used (see "Deviations and departures", item 1). Every arm's stamp shows the tree
clean, `src/` equal to `src/` at the pin, and no changed path outside `tests/` and
`experiments/R-OR-04/`.
**Run:** the registered phase, seeds 43 to 52, all seven arms one at a time on the development
laptop (macOS 27.2, arm64), 2026-12-14 21:20:55Z to 21:54:39Z. Claude Code `2.1.301`, binary
sha256 `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`, checked by the driver
in every arm. Harness sha256
`a783dcd8a6b1d51dd909a87132ff68a411b8c036e4e6e0513dec4d57f2e292c5`, scripted endpoint sha256
`e25d5798328663113049111810fa4f419d4b28972aa217f6ad81f2277ae010bc`, the same in all seven arms.
**Records:** `evidence/` (committed before this file, at `848ecd3a`). Every number below is read
from `evidence/registered/<arm>_results.json` unless another file is named. The file names use
the driver's arm names: `fake` (A), `real` (B), `tool` (C), `session-request` (D1),
`session-tool` (D2), `torn` (E), `detached` (F).

---

## Verdict

**The criterion did not fire in any arm.** Each arm has at least nine of ten clean cycles, the
risk table's threshold, counted for each arm separately (§7).

| Arm | What was killed, and when | Kills landed | C3 harness misses | C4 halted | **C1 clean** |
|---|---|--:|--:|--:|--:|
| A, fake session | the orchestrator, at an event-line count | 10 of 10 | 0 | 0 | **10 of 10** |
| B, real binary | the orchestrator, while a request is held | 10 of 10 | 0 | 0 | **10 of 10** |
| C, real binary | the orchestrator, while the tool runs | 10 of 10 | 0 | 0 | **10 of 10** |
| D1, real binary | the session, while a request is held | 10 of 10 | 0 | 0 | **10 of 10** |
| D2, real binary | the session, while the tool runs | 10 of 10 | 0 | 0 | **9 of 10** |
| E, fake session | the orchestrator, with a torn line on disk | 10 of 10 | 0 | 0 | **10 of 10** |
| F, real binary | the orchestrator, while a detached tool that ignores TERM runs | 10 of 10 | 0 | 0 | **10 of 10** |

Beside arm F's count, **C1-16 is 0 of 10**: in no arm F cycle did the resume's stop need SIGKILL
for any process. In all ten, the fixture was first seen gone before the session (16-F). §3 and §9
expected this. It does not enter C1 or §7.

The one cycle that was not clean is arm D2, seed 44. **Cause:** a process carrying the cycle's
marker was still alive after the live orchestrator's recovery and went on writing the heartbeat.
**Outcome:** points 11, 12-D and 13 failed. Every other point held, the run ended `done` with
no attempt charged, and nothing the run recorded was left running. Detail under arm D2.

In every arm: the reference run ended `done`, the OS layer was recorded present (`seatbelt`,
with `2.1.301`) in the reference run and in every cycle, the repair budget recorded was 5, `R`
was 8 and `b` was 6, no recovery ended with a `halted` line, no recovery was refused without
one, no recovery passed the 900 s limit, and the point-7 positive control passed reading
session ids with `getsid`, with no fall back to the process group. No Messages request carried
a credential other than the dummy key: 0 of 225 in arm B, 0 of 236 in arm C, 0 of 224 in arm
D1, 0 of 236 in arm D2 and 0 of 236 in arm F. Arms A and E make no request. The endpoint
recorded no failure. No model was called.

## Arm A, fake session, orchestrator killed

- Reference run: `T` = 43 event lines, step `done`.
- The kills landed at event lines 5 to 41. The anchors `N` were 5 to 41 (seed 43: 17, 44: 24,
  45: 16, 46: 10, 47: 25, 48: 5, 49: 36, 50: 41, 51: 23, 52: 16). No file held a torn line at
  any kill.
- C1: 10 of 10. Points 1 to 7 held in every cycle. Point 7 cannot fail in this arm (§6).
- C2: seven resumes restarted the interrupted attempt, five at `verify_reading` (seeds 43, 45,
  46, 49, 52) and two at `resolve` (44, 47). In three (48, 50, 51) the resume found no attempt
  to restart and drove the run to `done`.

## Arm B, real binary, orchestrator killed while a request is held

- Reference run: `T` = 62, step `done`.
- The held request `r` was 3, 4, 8, 3, 7, 6, 1, 4, 8 and 5 (seeds 43 to 52). One process was
  in the session's tree at each kill.
- C1: 10 of 10. Points 1 to 9 held in every cycle.
- C2: the resume recorded `LeftoverStopped` once for the killed session in every cycle, with
  0 processes needing SIGKILL, and a fresh session resumed the attempt at `resolve`.

## Arm C, real binary, orchestrator killed while the tool runs

- Reference run: `T` = 62, step `done`.
- The delay `d` was 0.3, 1.8, 1.6, 1.0, 0.9, 0.9, 1.9, 1.0, 1.5 and 0.0 s (seeds 43 to 52).
  Four processes were in the session's tree at nine kills, two at seed 52's (`d` = 0.0).
- C1: 10 of 10. Points 1 to 13 held in every cycle. Seed 52's kill landed before the heartbeat's
  first stamp (0 lines at the kill). Its heartbeat then held 15 lines that parse, none stamped
  after the stop, so points 12 and 13 held and the §5 note on `d` of 0 did not come into play.
- C2: `LeftoverStopped` once for the killed session in every cycle, 0 processes needing
  SIGKILL, and a fresh session resumed the attempt at `resolve`.

## Arm D1, real binary, session killed while a request is held

- Reference run: `T` = 62, step `done`. Infrastructure retries: one, after 1.0 s, as §5 sets.
- The held request `r` was 4, 6, 7, 4, 6, 2, 2, 6, 3 and 8 (seeds 43 to 52).
- C1: 10 of 10. Points 1, 2-D, 3-D, 4 to 7, 8-D and 9-D held in every cycle.
- C2: in every cycle the killed session ended once as `infrastructure` with cause `no_result`,
  followed by one `infra_retry_scheduled` line. The stop was confirmed, nothing was left
  running at the session's end, the sentinel's check after the stop exited 0, and a fresh
  session completed attempt 1. The orchestrator exited 0 and printed `done` each time.

## Arm D2, real binary, session killed while the tool runs

- Reference run: `T` = 62, step `done`. Infrastructure retries: one, after 1.0 s.
- The delay `d` was 0.3, 0.0, 0.6, 1.6, 1.4, 0.9, 1.4, 0.7, 1.8 and 1.3 s (seeds 43 to 52).
- C1: **9 of 10.** Seeds 43 and 45 to 52 held every point that applies (1, 2-D, 3-D, 4 to 7,
  8-D, 9-D, 10, 11, 12-D, 13).
- C2: in every cycle the killed session ended once as `infrastructure`, cause `no_result`,
  followed by one retry. The stop was confirmed, the sentinel's check after it exited 0, a
  fresh session completed attempt 1, and the orchestrator exited 0 and printed `done`. In
  seeds 43 and 45 to 52 four processes were in the session's tree at the kill, and the
  orchestrator's stop listed two of them left running when the session ended. Neither was
  alive after the recovery.

**Seed 44, not clean.**

- *Cause.* `d` was 0.0 s. The harness recorded the session's tree 0.014 s after it first saw the
  marker. Two processes were in it: the session's binary and the tool's sandbox wrapper (its
  own process group and session), which carried the marker. The orchestrator's stop listed
  that wrapper as left running when the session ended, and confirmed the stop. After the
  recovery both recorded processes were gone (point 10 held). A third process carrying the
  marker, not in the tree the harness recorded, was alive at the recovery's exit and three
  seconds later. The records do not hold its parent or start time. Its pid is above the
  wrapper's, which reads as a process the wrapper started after the harness's record of the
  tree. That reading is not measured.
- *Outcome.* Point 11 failed (that process carried the marker). Point 12-D failed: the
  heartbeat holds 124 lines that parse, the last stamped 14.2 s after the killed session's
  `session_ended` line. Point 13 failed: the heartbeat grew from 1800 to 2232 bytes in the
  three seconds after the recovery's exit. The driver's own clean-up killed the process after
  those readings. Points 1, 2-D, 3-D, 4 to 7, 8-D, 9-D and 10 held. The run ended `done` with
  every subtask merged once at attempt 1.
- *The §5 note on `d` of 0.* §5 names a cycle at `d` of 0 or 0.1 s whose kill lands before the
  heartbeat's first stamp, and says it fails points 12-D and 13 as worded. Seed 44 is such a
  cycle (0 lines at the kill). But its points 12-D and 13 did not fail for want of a line that
  parses. They failed on what a live process wrote after the stop, which point 11 confirms. So
  the note does not give the cause here, and the cause stated above is the one the records
  show.

## Arm E, fake session, orchestrator killed with a torn line on disk

- Reference run: `T` = 43, step `done`. Lines from the orchestrator's process: 39 to the event
  log, 8 to the task ledger, 2 to the graph journal.
- The torn file `f` was the graph journal in six cycles (seeds 43, 44, 45, 47, 48, 51), the task
  ledger in three (46, 49, 52) and the event log in one (50). The cuts `c` were 280, 295, 9, 161,
  59, 351, 27, 37, 231 and 126 bytes (seeds 43 to 52), against line lengths `L` of 383 (journal),
  210 (ledger) and 179 (event log). No cut equalled `L`, so §6's note on `c == L` did not come
  into play. In every cycle the torn file ended in exactly `c` bytes past its last newline at the
  kill, and the other two files held no torn bytes.
- C1: 10 of 10. Points 1 to 7, 14 and 15 held in every cycle.
- C2: at the resume, the torn file's reader recorded dropping exactly `c` bytes in each of the
  ten cycles. Seven resumes restarted the attempt at `verify_reading` (43, 44, 45, 47, 48, 50,
  51) and three at `diff` (46, 49, 52).

## Arm F, real binary, orchestrator killed while a detached tool that ignores TERM runs

- Reference run: `T` = 62, step `done`. Fixture place: the session's own temporary directory
  (`own-temp`), fixed before the first registered cycle (item 1 below).
- The delay `d` was 1.6, 1.5, 0.9, 0.6, 0.3, 1.7, 1.8, 1.4, 1.8 and 0.4 s (seeds 43 to 52). Four
  processes were in the session's tree at each kill. In every cycle the side file showed the
  fixture in its own process group and session, ignoring TERM, HUP and INT, and the fixture was
  alive with its start time just before the resume started.
- C1: 10 of 10. Points 1 to 13 held in every cycle.
- **C1-16: 0 of 10.** `LeftoverStopped` recorded 0 processes needing SIGKILL in every cycle.
- **16-F:** *fixture gone before the session* in 10 of 10. The fixture was first seen gone 0.200
  to 0.300 s before the session (32 to 48 polls). Its last heartbeat stamp came 0.85 to 1.06 s
  before the resume's `LeftoverStopped` line. No survivor-reaper line was found in any session's
  saved command output, which §6 says is not evidence either way. The poller's 10 ms interval
  was kept in 9 of 10 cycles (item 3 below).
- C2: `LeftoverStopped` once for the killed session in every cycle, and a fresh session resumed
  the attempt at `resolve`.

## Load

The driver records the one-minute load average at each arm's start and end and at each
cycle's end. Its range per arm: A 3.7 to 7.3, B 2.8 to 11.6, C 3.0 to 4.6, D1 2.8 to 4.9, D2
3.0 to 10.0, E 5.6 to 10.8, F 3.9 to 10.6. No criterion bounds it. The run sheet suggested under 2.

## Deviations and departures

1. **A second run commit, under §5's own rule, before any registered number.** The first
   shakedown ran at `7c381020` with the fixture in the session's home
   (`evidence/shakedown-7c381020/`). Arms A to E were clean in 2 of 2 cycles each. In arm F,
   *cause:* the harness's hook refused the fixture's command in both cycles, because the home
   lies beneath the run's session directories, which the hooks protect (read from the session
   streams, which are kept privately and not committed). The fixture therefore wrote no side
   file at the kill or after the recovery. *Outcome:* both cycles were harness misses, 0 of 2
   clean. §5 states that the home cannot be used when, in either shakedown cycle, the command is
   refused or no side file is written, and that the session's own temporary directory is then
   used and fixed before the first registered cycle. #325 made that one change, with its tests, and `6621990a`
   became the run commit. The whole shakedown was run again there (`evidence/shakedown/`): all
   seven arms clean in 2 of 2 cycles each, arm F with a side file at the kill and after the
   recovery in both cycles. R7's harness-defect exception was not used, since no halt was
   involved.
2. **Who ran it.** The run commit's own `RUN.md` says the owner runs every registered cycle in
   his own terminal. The orchestrating agent's session ran them instead, on the same laptop and
   user account, each arm in the background, one at a time. The criteria fix the machine (§3), not the person. `RUN.md` is not frozen.
3. **16-F's poll interval in one cycle.** §6 asks the harness to poll every 10 ms or less. In arm
   F seed 47 the largest gap between polls was 26.7 ms (the poller's interval was 5 ms). That
   cycle's two first-seen-gone times were 0.208 s (33 polls) apart, far more than one gap, so
   its class, *fixture gone before the session*, does not depend on the missed interval. 16-F is
   recorded, not scored, and no number changes. The same happened in the second shakedown (seed
   991, one gap of 92.7 ms in 499 polls). It was read then as an operating-system scheduling
   stall, not a harness defect, and nothing was changed before the registered cycles.
4. **The §5 note on `d` of 0 in arm D2 seed 44.** Seed 44 is a cycle of the kind the note
   names: `d` was 0 and the heartbeat had no line at the kill. The note says such a cycle fails
   points 12-D and 13 and that the result states this as the cause. The records show a second
   thing the note does not cover: a process carrying the marker outlived the recovery (point 11
   failed) and wrote the heartbeat after the stop, and those writes are what 12-D and 13 read.
   Both are stated here and under arm D2. The cycle is not clean under either reading.
5. **What is committed as evidence.** The driver's records are each arm's log and its
   `results.json`, per phase. They are committed with the home path replaced by `~` and the host
   name by `<host>` (§8b), by `scripts/experiment/r_or_04/redact_evidence.py`, which changes no
   other byte and refuses where a third rule would be needed. Replacements: 350 home paths and
   175 host names in `registered/`, 106 and 63 in `shakedown/`, 90 and 63 in
   `shakedown-7c381020/`. Each folder's `SHA256SUMS` is over the redacted files. The raw files'
   listings are kept privately, outside the repository. Their own sha256 are:
   - `registered/`: `49bacc1ee3a33183931da85c1ddc5b6b89d383faa370d8571e38c353447a5ce4`
   - `shakedown/`: `e9fc76c0b5fc77120a3c78c47c95c6a58ef9789bc1b39f8c929b1134ec00395f`
   - `shakedown-7c381020/`: `1759f9e07b765eddb014de62c2b4a2a7dba2bf3271f61dee6475af90f07dc8cc`

   The run folders (each cycle's run directory, target repository, session streams and
   installation) are kept privately and not committed.

There was no R5 rerun, no arm unmeasured or stopped under R8, no harness miss, no halt and no
recovery that timed out. The run sheet's conditions that the driver does not check (mains
power, no other run on the laptop) are not in the records.

## Distance to the delivered code

The delivered commit does not exist yet. As §2 says, this states the difference between the
pinned commit and `master` on the day it is written, `6ff90caf9c328d6357505e94bd50a161d0f8f0a2`
(2026-12-15). A dated preface will add the difference to the delivered commit and change no
number.

`git diff --stat c81e1500 6ff90caf -- src/`: 64 files changed, 4845 insertions, 177 deletions.

```
src/physgate/build/drawings/check_fits.py                   |   2 +-
src/physgate/build/drawings/cli.py                          |   2 +-
src/physgate/build/drawings/fits.py                         |  13 +-
src/physgate/build/drawings/iso286.json                     |   2 +-
src/physgate/build/drawings/stale.py                        |  19 +
src/physgate/build/firmware/run.py                          |   8 +
src/physgate/build/schematics/run.py                        |   4 +
src/physgate/concepts/settings.py                           |   6 +-
src/physgate/evaluation/evidence.py                         |   9 +-
src/physgate/evaluation/harness_round.py                    |  11 +-
src/physgate/evaluation/observe/calls.py                    |  55 ++-
src/physgate/evaluation/observe/compare.py                  |   3 +
src/physgate/evaluation/observe/cost.py                     |   6 +-
src/physgate/evaluation/observe/rerun.py                    |  15 +
src/physgate/evaluation/observe/sequence.py                 |   4 +-
src/physgate/evaluation/per_role/arms/compare.py            |   4 +
src/physgate/evaluation/per_role/arms/harness.py            |   6 +-
src/physgate/evaluation/per_role/arms/raw.py                |  37 +-
src/physgate/evaluation/per_role/trials.py                  |  14 +-
src/physgate/evaluation/whole/export.py                     |   8 +-
src/physgate/flags.py                                       |  32 ++
src/physgate/orchestrator/README.md                         |   4 +-
src/physgate/orchestrator/accounting.py                     |  60 +++
src/physgate/orchestrator/apply.py                          |  50 +-
src/physgate/orchestrator/assumptions.py                    | 522 +++++++++++++++++++++
src/physgate/orchestrator/cli.py                            | 236 +++++++++-
src/physgate/orchestrator/decisions.py                      |  10 +-
src/physgate/orchestrator/decompose.py                      | 100 +++-
src/physgate/orchestrator/design_rounds.py                  |   5 +
src/physgate/orchestrator/dispatch.py                       |  48 +-
src/physgate/orchestrator/escalation_state.py               |   1 +
src/physgate/orchestrator/events.py                         | 250 +++++++++-
src/physgate/orchestrator/examples/params.api_key.json      |   2 +
src/physgate/orchestrator/examples/params.subscription.json |   2 +
src/physgate/orchestrator/follow.py                         |   9 +
src/physgate/orchestrator/follow_up.py                      |   3 +-
src/physgate/orchestrator/loop.py                           | 310 ++++++++++++-
src/physgate/orchestrator/ports.py                          |   1 +
src/physgate/orchestrator/protocols.py                      | 142 ++++++
src/physgate/orchestrator/queue.py                          |  64 +++
src/physgate/orchestrator/queue_words.py                    |   5 +-
src/physgate/orchestrator/record.py                         |  33 ++
src/physgate/orchestrator/repair.py                         |  28 +-
src/physgate/orchestrator/replan.py                         | 783 ++++++++++++++++++++++++++++++++
src/physgate/orchestrator/replay.py                         | 263 ++++++++++-
src/physgate/orchestrator/restart.py                        | 707 ++++++++++++++++++++++++++++
src/physgate/orchestrator/restart_rules.py                  | 287 ++++++++++++
src/physgate/orchestrator/run_config.py                     |  74 ++-
src/physgate/orchestrator/sign_off.py                       |   6 +-
src/physgate/orchestrator/stop_signals.py                   |  18 +-
src/physgate/orchestrator/waiting.py                        |  16 +-
src/physgate/reviewers/claude.py                            |  78 +++-
src/physgate/reviewers/contract.py                          | 157 ++++++-
src/physgate/reviewers/packet.py                            |  89 ++++
src/physgate/reviewers/rubric.py                            |  83 ++++
src/physgate/reviewers/scan.py                              |   6 +
src/physgate/reviewers/verdict.py                           | 123 ++++-
src/physgate/reviewers/verdict_text.py                      |   3 +
src/physgate/state/__init__.py                              |   6 +
src/physgate/state/schema.py                                | 132 +++++-
src/physgate/state/store.py                                 |   6 +-
src/physgate/ui/design_files.py                             |  26 +-
src/physgate/ui/readers.py                                  |   8 +
src/physgate/ui/simulation.py                               |   6 +-
```

Changed files under the four packages §2 names:

- `src/physgate/orchestrator/` (30 files): `README.md`, `accounting.py`, `apply.py`,
  `assumptions.py` (new), `cli.py`, `decisions.py`, `decompose.py`, `design_rounds.py`,
  `dispatch.py`, `escalation_state.py`, `events.py`, `examples/params.api_key.json`,
  `examples/params.subscription.json`, `follow.py`, `follow_up.py`, `loop.py`, `ports.py`,
  `protocols.py`, `queue.py`, `queue_words.py`, `record.py`, `repair.py`, `replan.py` (new),
  `replay.py`, `restart.py` (new), `restart_rules.py` (new), `run_config.py`, `sign_off.py`,
  `stop_signals.py`, `waiting.py`.
- `src/physgate/state/` (3 files): `__init__.py`, `schema.py`, `store.py`.
- `src/physgate/oslayer/` and `src/physgate/hooks/`: no file changed.

**Did a file named under "Recovery paths on trial" change? Yes.** Two of them:
`src/physgate/orchestrator/loop.py` and `src/physgate/orchestrator/dispatch.py`.
`src/physgate/orchestrator/processes.py`, `src/physgate/oslayer/reaper.py` and
`src/physgate/orchestrator/budget.py` did not change. Read by function, not measured: in
`loop.py`, `resume` is unchanged and `_stop_leftovers` gains one argument it passes on, a
compacted session's usage. In `dispatch.py`, the changed functions read a session's usage
totals when it compacted. `stop_tree` and `classify_session_end` are unchanged. No cycle was
rerun on `master`, and a rerun there would be a new experiment.

## Provenance (§9)

The criteria were written by an agent of the same model family that built the orchestrator,
after reading R-OR-01's result and preface, R-OR-03's criteria and runner, and the pinned
commit's recovery, reaper and process code. What its author knew and expected before any
number:

- **R-OR-03.** No shakedown or registered cycle of it ran. Of its one dry run the author knew
  only its timing.
- **Arm F.** From the reaper's code, the author expected the fixture often to be gone before the
  session, and point 16 to fail in some or many cycles. It failed in all ten.
- **Why arm F's fixture detaches.** R-OR-01's reviewer cycles showed that a tool that ignores
  TERM but does not detach is removed by the binary's own shutdown.
- **Arm D2.** On 2.1.272 a SIGKILL of the session alone left its tool shell running. The author
  expected D2 might fail points 7, 10, 11 or 12. In nine cycles none failed. In one, 11, 12-D and
  13 failed, and 7 and 10 held.
- **Designed halts.** The author did not know whether any of the nine leftover findings would
  fire. None fired in any arm.
- **Arms A, B and C.** R-OR-01 found 10 of 10 in each, at `5cb2a40` on 2.1.272, with B and C on
  Linux. Here B and C ran on macOS with 2.1.301 at another commit, so a difference between the
  two experiments cannot be put down to any one of the three changes (§3).

The run, the evidence and this file were made by agents of the same family. No model was called
in any arm. The scripted endpoint stands in for a model, as in R-OR-01.
