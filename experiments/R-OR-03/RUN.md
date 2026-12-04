# R-OR-03 — the owner's run sheet

Every registered cycle is run by the owner, on the laptop, in his own terminal,
one arm at a time. No model is called; nothing here spends tokens. How the
driver works and what it records: `README.md`. What is measured: `CRITERIA.md`
(frozen, never edited).

## Before the first arm (once, about 5 min)

```sh
git -C ~/dev/physgate fetch origin
RUN_SHA=<full sha>            # the reviewed run commit, named with the go-ahead; never a branch
git -C ~/dev/physgate worktree add --detach ../physgate-r-or-03-cycles "$RUN_SHA"
cd ~/dev/physgate-r-or-03-cycles
test "$(git rev-parse HEAD)" = "$RUN_SHA" && echo "run commit $RUN_SHA"   # RESULT.md cites it
uv sync --frozen
shasum -a 256 ~/pinned/claude-2.1.301-macos
#   must print 1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99
OUT=~/r-or-03-runs            # outside every repository; must not exist yet per phase/arm
```

**Do not touch the checkout while an arm runs** (no edit, no new file, no `git`
command that writes): every command a cycle starts checks the harness checkout
against the one its run recorded, and a changed file breaks the run. The laptop
must be quiet: no model run, no test suite, no other `physgate run`
(arm C and D2 find their heartbeat under `/private/tmp/pg-*`). On mains power
for the registered phase.

## The commands, one per arm and phase

Shakedown first (seeds 903 and 904, every arm), then the registered cycles
(seeds 31 to 40). The seeds are fixed by the script.

Each line runs under `caffeinate -i`, so the laptop does not sleep mid-arm (an
interrupted arm is rerun once, in full, under R5).

```sh
caffeinate -i experiments/R-OR-03/run_arm.sh fake            shakedown  $OUT   # A
caffeinate -i experiments/R-OR-03/run_arm.sh real            shakedown  $OUT   # B
caffeinate -i experiments/R-OR-03/run_arm.sh tool            shakedown  $OUT   # C
caffeinate -i experiments/R-OR-03/run_arm.sh session-request shakedown  $OUT   # D1
caffeinate -i experiments/R-OR-03/run_arm.sh session-tool    shakedown  $OUT   # D2
caffeinate -i experiments/R-OR-03/run_arm.sh torn            shakedown  $OUT   # E
caffeinate -i experiments/R-OR-03/run_arm.sh detached        shakedown  $OUT   # F
```

then the same seven lines with `registered` in place of `shakedown`.

Each line prints a stamp first (commit, `src_is_src_of: "1c5e988"`, the
positive control, `R: 7`, `b: 5`), then the reference run, then one JSON line
per cycle, then the summary. Records: `$OUT/<phase>/<arm>/results.json`; log:
`$OUT/<phase>/<arm>.log`.

## How long

Measured on the laptop (4.12, a dry run of arm D2 on seed 990, which is not a
registered or shakedown seed): installation, reference run and one cycle took
2 min 21 s; the reference alone about 1.5 min, one real-binary cycle about
40 s. From that, as an estimate, not a measurement of each arm:

| Phase | Per arm | All seven arms |
|---|---|---|
| shakedown (2 cycles) | 3–5 min | about 30 min |
| registered (10 cycles) | 4–6 min (A, E), 8–12 min (B, C, D1, D2, F) | about 1–1.5 h |

So about 1.5 to 2 h of laptop time in all, with the gaps between arms; plan for
up to 4 h. A cycle that hangs is bounded by the driver's own limits (10 min to
reach an anchor, 15 min for a recovery), so one bad cycle costs at most about
25 min. A line every minute or so in the log means it is moving.

## Stop conditions

Stop and report (do not rerun, do not change anything) if:

1. **The driver refuses** (`{"refused": [...]}`, exit 2): a dirty tree, another
   `src/`, another binary, an existing output, or a failed point-7 positive
   control. Fix the cause outside the repository (clean checkout, the pinned
   binary, a new `$OUT`), never by editing the harness.
2. **The reference run does not end `done`**: the driver then runs no cycle,
   prints `"stopped": "the reference run did not end done…"` and exits 3.
   Every cycle would have been judged against a broken reference. Report it,
   with `$OUT/<phase>/<arm>/reference/run.out`.
3. **The shakedown shows a harness defect** (a check that fails for a reason
   in the harness, not the orchestrator; a heartbeat with `lines_parsed: 0`; a
   harness miss on both seeds of an arm). The harness may be fixed only before
   the first registered cycle (CRITERIA R3); after a fix the shakedown is rerun
   from the new commit.
4. **`requests_with_another_credential` is not 0**, or `endpoint_failures` is
   not empty, in any summary.
5. **An arm is interrupted** before its `results.json` (Ctrl-C, crash, the
   laptop sleeps): keep the partial log and directory, and rerun that arm once,
   in full, on the same seeds and commit, into a new `$OUT` (CRITERIA R5). A
   second interruption leaves that arm unmeasured.
6. **After the first registered number is seen, nothing is changed** — not the
   harness, not the orchestrator (R3). A cycle that is not clean, a harness
   miss, a failed arm: all are results, reported as they are (R4, §7).

## After the registered phase

Copy `$OUT/registered/*` (each arm's `results.json`, log and seed directories'
`results` you choose to keep) into `experiments/R-OR-03/evidence/registered/`
unchanged, the shakedown into `evidence/shakedown/`, write `SHA256SUMS` over
each, and commit them before `RESULT.md` (CRITERIA §8b). `RESULT.md` cites the
criteria commit `37504966`, the runner commit, and the run commit.

## Interpretations fixed before the shakedown, 4.12.2026

These are fixed before any shakedown or registered cycle. `CRITERIA.md` is not
changed.

1. **D2 kills at a delay `d` of 0 or 0.1 s.** The criteria are not reread. If a
   kill lands before the heartbeat's first stamp, the cycle fails points 12-D
   and 13 as worded (§8c item 4), and the result states that this was the
   cause.
2. **Arm F's wait `d`.** The wait starts at the first process in the session's
   tree whose own argv is the fixture's (`/usr/bin/perl <fixture>`), not at the
   shell whose command line names it. This is §5 read literally ("once a
   process carrying the marker is seen"). A kill that lands before the fixture
   has detached fails arm F's landing check and is a harness miss, as the
   criteria say (R4).
   *Withdrawn ruling, 4.12.2026.* An earlier ruling started the wait when the
   fixture's side-file record said it had detached. It was withdrawn the same
   day after independent review. At `d = 0` it always found the fixture already
   detached, which in effect loosened point 1 (the landing check) against §5's
   wording.
3. **Point 14 when `c == L`.** Here the torn bytes are a whole record without
   its newline. A first line after the prefix that equals them counts as kept,
   unless that file's reader recorded dropping exactly `c` bytes at the resume.
4. **Machine.** The criteria name macOS 26.2; the laptop runs macOS 27.2
   (Darwin 27.2.0). This is a recorded deviation, stated here and in
   `RESULT.md`. Each arm's stamp records the version it ran on.
5. **Arm D2's expected outcome** (§9). What is observed is reported. Nothing is
   adjusted toward or away from the author's prediction.
