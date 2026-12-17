# R-ROLE-02 pre-registration: the harness against bare Claude Code and against skills off, on forty new control tasks

**Status:** registered by the commit that adds it, 17.12.2026, with the owner's approval (freeze approved
15.12.2026; the blind check once more, the short tasks of §3.2 and the account of §7 approved 17.12.2026), before
any counted trial. Nothing in this file changes after that commit. Facts named as dated fills are separate committed
files that only add a fact this file names.
**Written:** 15.12.2026, in the form of R-ROLE-01 and R-ABL-01; the code read on `run/r-role-02` (master
`6ff90caf` plus the commits of §2.2).
**Rule:** nothing in this file changes after its freeze commit. Facts named as dated fills are separate committed
files, `experiments/R-ROLE-02/fills/<dd.mm.yyyy>-<what>.json`, that only add a fact this file names. A
measurement that turns out impossible as specified is a deviation in `RESULT.md`, reported as "no verdict:
impossible as specified"; the criterion is never rewritten. An amendment is a new experiment.

## 1. Question

On forty new visible control tasks, one trial per task and arm:

1. **Harness against raw.** Does the harness (gate, paired reviewers, the role's skill, hooks) raise the pass
   rate over bare Claude Code given the same task, model, binary, tool environment and limits?
2. **Harness against skills off.** Does the role's knowledge (its skill) matter: does the harness pass more
   with its skill than the same harness with the skill switched off?

It takes the place of a skills-off study on R-ROLE-01's eight visible tasks, which was not run: eight tasks
cannot read a difference of this size; forty tasks, read as clusters, can.

## 2. What is under test

### 2.1 The three arms

| Arm | How it runs | Parameters |
|---|---|---|
| **harness** | `physgate harness-round` on the visible tier, a reportable run per trial | `params.harness.json` (§2.3) |
| **raw** | `physgate baseline run` on the harness trial's one-entry run set, right after it: bare Claude Code, the same task, model, binary, tool environment and bounds (ARCH-143) | the harness trial's |
| **skills off** | the same round's ablation arm, `--ablation skills_off`, an ablation run (`ablation: true`, `reportable: false`, `skills: off`), every other field the harness's, held to that by the round driver | `params.arm.json` (§2.3) |

### 2.2 The commit

Runs are made at the head of `run/r-role-02` (`a67afe37f05b5f1282f755bb712908ef68520607`), cut from `master` at `6ff90caf`
(which holds #326: a session's compaction call is counted once on every path; counted twice, it had ended an
earlier run at its token ceiling). The branch adds, and is never merged:

1. the repair budget raised from 5 to 6 (the attempt limit 6 to 7) and the compaction cross-check bounds
   raised fourfold, as the demonstration runs had them, so that no trial fails for a review left unanswered or
   a session's context limit rather than for its design;
2. `per-role author --per-tier N` (the authoring rule's 8 when not given), so one round cuts 3 x 40;
3. `harness-round --part K/N`: one slice of the registered order, every N-th unit from the K-th, each unit as
   the whole order has it, so N rounds on as many machines run the cell once between them;
4. `scripts/experiment/r_role_02/`: the slot launch, the parameter derivation and the analysis (§5).

The authoring (§3) is made at the same commit. Before the freeze, every Python gate of the repository's CI
(tests, the ablation matrix, scoring, types, lint) is run once on RUN_SHA on a server, as the branch has no CI of
its own: at RUN_SHA a67afe37 on 15.12.2026, the ablation matrix, scoring, types and lint passed; the tests
ended 25,887 passed, 147 failed and 88 errors, the same 235 test ids as master's own run on the same server and
user (master passes them on CI), so they come from that machine and not from the branch (a test that pins master's value of a changed constant
is changed on the branch to the branch's value, never skipped).

### 2.3 Models, pins and limits (fixed now)

- Role and decomposition model `claude-opus-5-5`; reviewers (paired) and the plan's reviewer `claude-sonnet-5`;
  effort high; `max_output_tokens` 64,000; thinking display summarized. The client 2.1.301, linux-x64,
  sha256 `bc1aad99...` (the harness's listed build). The tool environment is built on each machine by
  `toolenv/provision.py` at the run commit; each run records its measured digest.
- The parameter files are made on each machine: R-ROLE-01's derivation
  (`scripts/experiment/r_role_01/derive_role_params.py`, its committed base, the store's own protected places
  and canaries, one role), then `scripts/experiment/r_role_02/derive_r_role_02_params.py`, which changes
  only: `token_ceiling` 20,000,000; `bounds.session_wall_clock_s` 14,400; `bounds.session_max_turns` 400;
  `review_repair_resumes` 1; `review_compaction` on; `assumptions` off. The arm's file is the harness's with
  `ablation: true`, `reportable: false`, `skills: off` alone. Each file's sha256 per slot is a dated fill
  before the slot's first counted trial.
- Every number in a parameter file is the derivation's; nothing is typed at the launch.

## 3. The tasks

### 3.1 Authoring

A new tier-set store, made on the second rented server by the user that authors, never R-ROLE-01's store. Authored blind by
`claude-sonnet-5` (another model than the implementers'), with the authoring rule of R-ROLE-01 (`per-role
author`, the session caps of the earlier authoring rounds: 8,000,000 tokens a session, 4,000,000 a task), each session's
tasks held to their references and the entry check before they are pooled. Once the pool holds 120, the
version is cut by seed **20261215**: 40 visible, 40 validation, 40 held-out. The blind check is run once (the
round driver requires a version's check record). Its first run (16.12.2026, ended about 15:19Z) ended without an
answer (`answered: false`, no check record) while the account's five-hour limit ran out; it is run once more,
with the owner's approval (17.12), and that run's answer stands. No third run is made: a second run with no
answer, or one that flags a task, stops the launch and comes to the owner. **Filled 17.12.2026** (`tiers status` and the
blind check's own line): version `15c2d5687a5980f9f362188e00e1e476679f4b629412c84f8a4ba51ef179ad80`; visible 40
`e4cddf780fb20532766c4b492cdafa691c061d425622fc1cf8e44d439c5e703d`, validation 40
`eee89e795fa86bad8ef0b2f2886dff96e660ed1829848dd3612f294f423fc314`, held-out 40
`e9c5d542d3eeba3f05ca139729f2d283b8eafd26f924b13e25343d23a54c53ff`; the second blind check answered, all 40 yes,
**0 flagged**, its record `52c6f642519e1d90288172f512b5c8f8ad16718953ebe94623520d4b527dafb4` (the check record file's
sha256 `741fb70b93485c59b5276e34be7e27e893068259b3ebe55b7eea972abc363027`). The design file (§3.3) the slots run:
sha256 `d4668c4ac87a627b3298effc5dfdd7c8c49ca1faa36ea88310805e41243816c3`, 40 tasks, one trial.

The 40 validation and 40 held-out tasks are sealed: nobody reads them; only counts and digests leave the
store. They are not used by this experiment and stay a ready set for later work.

### 3.2 The checks on the 40 visible tasks (before any trial)

1. **Automated.** `tiers values-check` on the version: exit 0, and `unread_input_or_brief` 0 in every tier
   (a number of a task's reference in its brief, or in an input the scorer does not read, would give the
   answer away). `per-role validate` on the visible tier: 40 tasks, 40 references held, nothing
   refused. Any other outcome stops the launch and comes to the owner.
   **The short tasks (added 17.12.2026, before the freeze, with the owner's approval).** The version's
   values-check exits 1 on two counts alone: `symbol_without_value.issued` (visible 3, validation 4,
   held-out 2) and `given_without_value.issued` (visible 4, validation 5, held-out 4); every leak count is 0
   in every tier (`unread_input_or_brief`, `issued_leak_unchecked`, `not_issuable`). The launch goes on with
   that outcome and no other: an exit 1 from any further count, or other figures on these two, still stops
   it. The visible tasks the two counts name, computed on 17.12 from the visible tier alone with the
   values-check's own rules, before any trial, are the **short tasks**: `b1.boiler_pole`, `b1.crane_boom`,
   `b1.pitch_pi`, `b1.valve_pi_band` (4 of 40). They run like every other task and stay in N; both primaries
   (§5) are read over all tasks as registered. The result also reports, as a secondary reading only, both
   contrasts over the tasks that are not short, and each short task's outcome in each arm.
2. **The owner's reading.** The owner reads 8 visible tasks drawn by `random.Random(20261216).sample(sorted
   ids, 8)`, **before any outcome is read** (he may read them after the first trials start; no outcome is
   shown to anyone before the analysis). His reading is stated in the result: the eight drawn and what he
   found. It changes no figure: no task is taken out of N for it (the owner named no task to leave out before the freeze).

### 3.3 Counts, order and seeds (fixed now)

- One trial per task and arm: 40 harness, 40 raw, 40 skills-off trials.
- The order is the round driver's registered order of the visible cell, R-ROLE-01's: pairs sorted by the
  tasks' id digests, shuffled by `random.Random("1124:order:control_visible")`, seed base 1 (trial 0 seeded
  1). With the arm, each task is a unit of two places, ordered by the same generator.
- **Slices.** The cell is run as **3** slices (`--part K/N`), one round per slice: K = 0 and K = 1
  on the second rented server (two fresh users); with 3, K = 2 on the Windows PC's Linux (a fresh user). Each slice runs its units in the registered order; within a unit
  the harness trial and the skills-off trial in the generator's order, the raw trial right after the harness
  trial, so a task's three arms run on one machine before that slot takes its next task.
- Each slot has its own copy of the store (copied by the machine before any trial, never read by a person),
  its own run root registered in that copy, its own target and installation, so no slot's session can read
  another's runs, records or work root. Each slot is a fresh user with a 0700 home.
- A raw pair whose harness trial gave no figure runs at the slot's end, as R-ROLE-01's deferred round, capped
  over the slot's own trials. A slot the last launch (§6) ends has reached its end: its deferred round runs
  then, before the slot records its stop. Only the hard stop ends a slot with that round unrun.

## 4. Fair play (as R-ROLE-01 §5, with these differences)

- Each machine passes, before its first counted trial: the checkout at RUN_SHA and clean; the client's digest
  and version; the OS layer present; the tool tree built and readable by the slot's user; both parameter
  files judged by the CLI's own configuration; `tiers launch-check` with no finding outside two classes read
  as benign (run material under the slot's own harness checkout's `tests/`, which the harness refuses to every
  role session whole; `not_established` for root's `/var/tmp/systemd-private-*`, which no session can list)
  but one: with the folder that holds the slot's credential named as a further place (`--also`), as R-ROLE-01
  named the owner's home, that folder is found exactly once, `not_established` (no session can list it);
  `tiers check-target` exit 0; `tiers values-check` exit 0, or the one exit 1 §3.2 item 1 allows; the count check (`versions` 1,
  `run_roots_registered` 1, every other count 0).
- **The credential's folder is sealed, and shown withheld before every launch.** The folder that holds a slot's
  credential has no permissions at all, not even for the slot's own user, whenever the credential is not being
  read. The slot's kit opens it in one place only, for the moment it reads the credential into the launch's
  environment, and seals it again at once, on a failure too, before any check or session starts. The check, the
  shakedown and every launch first seal the folder, then run the launch check above, and go on only when that
  check finds the folder exactly once, `not_established`. A slot with no such folder has no credential written,
  and its check says so and does not pass.
- **The shakedown (never counted).** On a practice store (`tiers practice --kind shaped`) on one slot: one
  task's harness, raw and skills-off trials through the slot launch. It must show (a) the role session's
  prompt, as `session_spawned` records it (`prompt_sha256`, `prompt_bytes`), differs in digest and in bytes
  between the harness trial and the skills-off trial; (b) the skills-off run's opening line carries
  `skills: off` and the harness run's does not; (c) every skills-off record carries the mark `skills=off` and
  no harness record carries a mark; (d) the raw round wrote its record; and the analysis script reads the
  shakedown's three records. Its proof is kept with the commit it ran at, and no slot launches without the
  proof at RUN_SHA. If any fails, no
  counted trial starts; the fix is a new run commit and the shakedown again. Once its proof is kept, the
  shakedown's practice place (its store, runs and records) is moved out of that slot user's home before the
  slot's launch check, so no counted session can read it.
- Nothing measured runs on a slot's account beside the study (no agent, no other run).
- **Differences from R-ROLE-01's launch.** No `baseline audit`, `baseline gather` or per-role report is run per
  slot (a slice's run sets do not cover the tier, and those readers refuse such sets); the figures are this
  file's analysis over every slot's records. A raw entry the round excluded is run once more
  (`--rerun-of`), as R-ROLE-01's launch does, and its once-more record is the task's. The launch keeps its own
  ledger per slot; no outcome is printed or logged before the analysis.

## 5. Measurements and the primary results

### 5.1 N

N is the number of the 40 visible tasks that hold exactly one counted record (not excluded) of each of the
three arms, over every slot; an excluded line beside one counted record of the same task (an entry run once
more) leaves the counted record as the task's. A task with no counted record, or more than one, in any arm is
left out of N and counted by its cause. N is stated with every figure.

### 5.2 The two primaries

For each task *t* of N, in the order of the digests of the tasks' ids, *p*_arm(*t*) is 1 where the arm's trial
passed and 0 otherwise (the scorer's outcome as R-ROLE-01 reads it). "Otherwise" is every counted record (not
excluded) whose outcome is not `pass`, in every arm alike: `fail` and `unscored` (no figure or no score) count
0, and so does a harness or skills-off trial that the round recorded as ended blocked for a person or by its
repair budget, token ceiling or session bounds. A call the slot stops at the hard stop leaves no record for its
arm, so that task leaves N as `missing` (§5.1); it is never scored 0.

- *D*_raw = mean over N of *p*_harness(*t*) - *p*_raw(*t*).
- *D*_skills = mean over N of *p*_harness(*t*) - *p*_skills-off(*t*).

Each interval: `evaluation/gaps/stats.py::cluster_bootstrap`, one group, the per-task differences in that
order, the group's mean, seed **20261124**, labels `paired:control_visible:harness-raw` and
`paired:control_visible:harness-skills_off`, 10,000 draws, the sorted means at indices 250 and 9749. Computed
by `scripts/experiment/r_role_02/analyse_r_role_02.py` at RUN_SHA (sha256 `fc42cde35fca7614aeb2648036bda7b1aad8bc0f9bcf563fc8fe419ca20709ae`), reading each slot's
`round/visible.trials.jsonl`, `round/ablation.skills_off.trials.jsonl` (through `read_arm_records`) and
`raw/*/trials.jsonl` (a once-more round's among them), and the visible design (`per-role design --tier visible --trials 1 --seed 20261124
--experiment R-ROLE-02`). Each end is printed in points to one decimal and read as printed (`+0.0` and `-0.0`
are 0). At N = 40 a real end is a multiple of 2.5 points.

### 5.3 The readings (fixed now, for each primary alike)

- **Supported:** the lower end is above 0: "the harness raises the pass rate over bare Claude Code" /
  "the role's skill raises the harness's pass rate".
- **Not resolved:** the interval holds 0.
- **Reversed:** the upper end is below 0: "bare Claude Code passes more" / "the harness passes more with its
  skill off", reported with the harness's count of trials over N that ended blocked for a person (a trial with
  at least one review blocked, as R-ROLE-01 and R-ABL-01 count it; the analysis prints the count beside the
  primaries whatever the reading).
- **No verdict:** N is 0, or the arm was dropped before any of its trials ran.

### 5.4 Secondary, reported and never a verdict

Per arm over N: trials passed with the Wilson interval; fail and unscored counts; reviews and blocked reviews;
tokens, USD with its basis, wall clock. The tasks left out of N by cause and arm. Both differences again over
the tasks whose harness trial did not end blocked for a person. Per machine: trials, wall clock, tokens. The
per-arm tokens set beside the pass rates (cost of the process).

## 6. Stop rules

- **Hard stop: 18.12.2026 04:00Z.** Nothing runs at or after it; a call still running is stopped (SIGINT, then
  SIGTERM) and recorded. **Last launch: 17.12.2026 12:00Z:** no place starts its first call after it; a place
  begun before it goes on after a usage-limit wait. A slot the last launch ends runs its deferred raw round
  (§3.3) before it stops; that round's calls are held to the hard stop like any other.
- **Usage limit.** A wait for the account's reset (exit 75) is slept to the reset the client gave, and
  recorded. A reset after the hard stop ends the slot there, recorded as a limit halt. It is never worked
  around (no other account, no other machine for that slot's tasks).
- **A refusal or a wait for a person** stops the slot with its reason; it is started again only once the cause
  is removed, as a recorded run decision of the orchestrator, and goes on from its ledger. No trial is rerun to
  get another answer; R-ROLE-01's rules on a raw round's stops (settled, rerun once, never) apply.
- **The analysis is over what completed**, with N stated, whatever stopped.

## 7. Accounts and machines

- **Account: one for all slots and the authoring**, named in the dated fill by its 8-hex prefix only (registered
  15.12.2026: shared with the runs of R-GEN-06, and with nothing else); the owner writes it for each
  slot user and the authoring user. **Changed 17.12.2026, before the freeze (owner):** the authoring and the
  first blind check ran on the account registered 15.12; that account's weekly limit had about 0.18 left,
  about what R-GEN-06's live run needs to its stop. The blind check's second run and every slot use another
  account the owner named, written by him for the authoring user and each slot user (its 8-hex prefix is in
  the dated fill `fills/17.12.2026-slots.json`; while the slots run it also serves the operator's one session,
  which runs no agent and no workflow on it, and no other study's runs). The account may be shared with another registered study's runs; the fill
  names that study, and a limit halt of either is recorded in both.
- The second rented server (4 cores, 7 GB): authoring, then slots K = 0, 1. With 3 slices, the Windows PC's
  Linux (7 GB): slot K = 2. **Slots per machine: the server two, the PC one** (filled 17.12.2026: the shakedown's lowest memory
  available was 5.80 GB of 7.6 GB with one slot running, so two slots leave about 2 GB each; the PC passed its
  check as slot 2/3); a slot starts a trial only with 2 GB available.

## 8. Threats to validity

- One trial per task: the per-task difference is 0, 1 or -1; the variance across trials is not measured.
- The repair budget (6), the limits and the review repair resume differ from R-ROLE-01's: the figures are not
  R-ROLE-01's and are not pooled with them.
- The slices run on two machines; a machine's speed may differ. Each task's three arms run on the same
  machine, so the paired differences hold machine constant.
- The raw arm's figure cap (the largest figure among the task's other trials, else the cell's middle one) is
  read over a slice, not the cell: at one trial a task has no other trials, so the slice's middle one is used.
- The account may serve another study's runs at the same time: a limit halt can shorten N; N is stated.

## 9. What is published

The criteria, the dated fills (version id, tier digests and counts, check record digest and flagged count,
the parameter files' sha256 per slot, the run commit), the visible tier (40 tasks, copied into
`experiments/R-ROLE-02/visible-tier/` after the runs, as R-ROLE-01's), the gathered records of the three arms
per slot, the analysis output, the shakedown's proof (counts and digests), and the RESULT. Never: the
validation or held-out tasks, their ids, a token, an account id beyond the 8-hex prefix of a dated fill, a
local path, a user name or a host.

## 10. Before the first counted trial

1. The owner freezes this file (and names the account).
2. The authoring done; §3.2 item 1 passed; the version filled.
3. Each slot: `kit.sh install`, `setup K/N`, `check` passed (§4).
4. The shakedown's proof shown (§4).
5. RUN_SHA, the analysis script's sha256 and the design file's sha256 filled.
6. The CI gates' run on RUN_SHA read (§2.2).
