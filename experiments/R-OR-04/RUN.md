# R-OR-04 — the owner's run sheet

Every registered cycle is run by the owner, on the laptop, in his own terminal,
one arm at a time. No model is called; nothing here spends tokens. How the
driver works and what it records: `README.md`. What is measured: `CRITERIA.md`
(frozen, never edited).

## Before the first arm (once, about 5 min)

```sh
git -C ~/dev/physgate fetch origin
RUN_SHA=<full sha>            # the reviewed run commit, named with the go-ahead; never a branch
PIN=<full sha>                # the pinned master commit, as CRITERIA.md section 2 names it
# RUN_SHA sits on the pin: the pin is its ancestor, and every commit between them changes
# only tests/ and experiments/R-OR-04/ (the driver refuses otherwise).
git -C ~/dev/physgate worktree add --detach ../physgate-r-or-04-cycles "$RUN_SHA"
cd ~/dev/physgate-r-or-04-cycles
test "$(git rev-parse HEAD)" = "$RUN_SHA" && echo "run commit $RUN_SHA"   # RESULT.md cites it
git merge-base --is-ancestor "$PIN" HEAD && echo "the pin is an ancestor"
git diff --name-only "$PIN"..HEAD   # must name only tests/… and experiments/R-OR-04/…
grep -n "$PIN" experiments/R-OR-04/CRITERIA.md                            # must print the pin's line
uv sync --frozen
shasum -a 256 ~/pinned/claude-2.1.301-macos
#   must print 1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99
OUT=~/r-or-04-runs            # outside every repository; must not exist yet per phase/arm
```

**Do not touch the checkout while an arm runs** (no edit, no new file, no `git`
command that writes): every command a cycle starts checks the harness checkout
against the one its run recorded, and a changed file breaks the run. The laptop
must be quiet: no model run, no test suite, no other `physgate run` (arms C and
D2 look for their heartbeat beneath `/private/var/tmp/pgs-<your uid>/`, which
every session of yours shares as a parent). On mains power for the registered
phase.

## The commands, one per arm and phase

Shakedown first (seeds 991 and 992, every arm), then the registered cycles
(seeds 43 to 52). The seeds are fixed by the script.

Each line runs under `caffeinate -i`, so the laptop does not sleep mid-arm (an
interrupted arm is rerun once, in full, under R5).

```sh
caffeinate -i experiments/R-OR-04/run_arm.sh fake            shakedown  $OUT $PIN   # A
caffeinate -i experiments/R-OR-04/run_arm.sh real            shakedown  $OUT $PIN   # B
caffeinate -i experiments/R-OR-04/run_arm.sh tool            shakedown  $OUT $PIN   # C
caffeinate -i experiments/R-OR-04/run_arm.sh session-request shakedown  $OUT $PIN   # D1
caffeinate -i experiments/R-OR-04/run_arm.sh session-tool    shakedown  $OUT $PIN   # D2
caffeinate -i experiments/R-OR-04/run_arm.sh torn            shakedown  $OUT $PIN   # E
caffeinate -i experiments/R-OR-04/run_arm.sh detached        shakedown  $OUT $PIN   # F
```

then the same seven lines with `registered` in place of `shakedown`.

Each line prints a stamp first (commit, `pin`, `src_is_src_of_pin: true`,
`changed_outside_allowed: []`, the positive control, `R: 8`, `b: 6`, the
leftover-halt causes), then the reference run, then one JSON line per cycle,
then the summary. Records: `$OUT/<phase>/<arm>/results.json`; log:
`$OUT/<phase>/<arm>.log`.

## After the shakedown, before the first registered cycle

1. **The point-7 control.** Every stamp shows `"passed": true` under
   `point7_positive_control`. If `point7_fallback_to_process_group` is `true`,
   `RESULT.md` says point 7 was checked on the process group only.
2. **The OS layer.** Every real-binary arm's reference shows an `os_layer` state
   `present` (otherwise that arm stopped with exit 3; see stop condition 2).
3. **Arm F's fixture place.** CRITERIA §5: the home *cannot be used* if, in
   either arm F shakedown cycle, the fixture's command is refused or the fixture
   writes no side file. So, in each of the two cycles, look at `fixture`: either
   `side_file_at_kill` or `side_file_after_recovery` holds a record (any stage),
   and the session's stream (`seed-<k>/run/sessions/<id>/stdout.jsonl`) shows
   no refusal of the `/usr/bin/perl "$HOME/…"` command. If either cycle fails
   one of these, the harness is changed to the session's own temporary directory
   (`FIXTURE_PLACE = "own-temp"` in `kill_cycles.py`), a new run commit is made
   and reviewed, and the whole shakedown is rerun from it. Which place is used is
   in every arm F stamp (`fixture_place`). A `placement_error` that is not
   `null` is not a reason to move the fixture: the harness failed to write it,
   which is a harness defect (item 5).
4. **The 16-F poller's interval.** In every arm F cycle, `16F.poller.interval_kept`
   is `true` (the largest gap between polls at most 10 ms; the summary's
   `16F_interval_kept` counts them). If not, it is a harness defect (item 5).
5. **Harness defects.** Any halt or failed check the shakedown shows to come from
   the harness's own instrument (a write or a file a real run never makes) is
   fixed now, under R7's one exception, and recorded for `RESULT.md`. Arm E's
   torn bytes and arm F's fixture, side file and heartbeat are never such a
   defect. After a fix, the shakedown is rerun from the new commit.

## How long

Measured on the laptop for R-OR-03's runner (a dry run of arm D2 on a seed that
is no registered or shakedown seed): installation, reference run and one cycle
took 2 min 21 s; the reference alone about 1.5 min, one real-binary cycle about
40 s. R-OR-04's script has one request more. From that, as an estimate, not a
measurement of each arm:

| Phase | Per arm | All seven arms |
|---|---|---|
| shakedown (2 cycles) | 3–5 min | about 30–45 min |
| registered (10 cycles) | 4–6 min (A, E), 8–12 min (B, C, D1, D2, F) | about 1–1.5 h |

So about 1.5 to 2 h of laptop time in all, with the gaps between arms; plan for
up to 4 h. A cycle that hangs is bounded by the driver's own limits (10 min to
reach an anchor in the real-binary arms, 15 min in A and E, 15 min for a
recovery), so one bad cycle costs at most about 30 min. A line every minute or
so in the log means it is moving.

## Stop conditions

Stop and report (do not rerun, do not change anything) if:

1. **The driver refuses** (`{"refused": [...]}`, exit 2): a dirty tree, a pin
   that is not a full commit hash here, another `src/`, a run commit that changes
   something outside `tests/` and `experiments/R-OR-04/` against the pin,
   another binary, an existing output, or a failed point-7 positive control. Fix
   the cause outside the repository (clean checkout, the right pin, the pinned
   binary, a new `$OUT`), never by editing the harness.
2. **The arm stops after its reference run** (`"stopped": …`, exit 3): the
   reference did not end `done`; or, in arm E, a file received no line; or, in a
   real-binary arm, the reference shows no OS layer present. Report it, with
   `$OUT/<phase>/<arm>/reference/run.out`.
   - **In the shakedown** this is a harness defect until shown otherwise: it may
     be fixed before the first registered cycle (R3, R7), and the whole
     shakedown is then rerun from the new run commit.
   - **In the registered phase** it is final (R8): the arm ran no cycle, is
     reported unmeasured on that ground, and is not rerun inside this
     experiment.
3. **The shakedown shows a harness defect** (a check that fails for a reason in
   the harness, not the orchestrator; a heartbeat with `lines_parsed: 0`; a
   harness miss on both seeds of an arm; arm F's home unusable, as above). The
   harness may be fixed only before the first registered cycle (R3, R7); after a
   fix the shakedown is rerun from the new commit.
4. **`requests_with_another_credential` is not 0**, or `endpoint_failures` is
   not empty, in any summary.
5. **An arm is interrupted** before its `results.json` (Ctrl-C, crash, the
   laptop sleeps): keep the partial log and directory, and rerun that arm once,
   in full, on the same seeds and commit, into a new `$OUT` (R5). A second
   interruption leaves that arm unmeasured.
6. **After the first registered number is seen, nothing is changed** — not the
   harness, not the orchestrator (R3). A cycle that is not clean, a harness
   miss, a halt, a failed arm: all are results, reported as they are (R4, R7,
   §7).

## After the registered phase

Copy `$OUT/registered/*` (each arm's `results.json`, log and the seed
directories you choose to keep) into `experiments/R-OR-04/evidence/registered/`
unchanged, the shakedown into `evidence/shakedown/`, write `SHA256SUMS` over
each, and commit them before `RESULT.md` (CRITERIA §8b). `RESULT.md` cites the
criteria commit, the runner commit and the run commit, and states the distance
from the pin to the delivered commit (CRITERIA §2).
