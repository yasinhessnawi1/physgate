# R-ABL-01 pre-registration: the role reviewers switched off, on the control role's own tasks

**Status:** frozen on 9.12.2026, on the owner's word, by the commit that adds this file, together
with `R-ROLE-01`; the freeze commit is the one `R-ROLE-01` names,
`78e05a933180aa57bb94d2c76c41543ed380fe7b`, the `master` commit it is added to. It is
frozen and committed before `R-ROLE-01`'s launch commit, since the interleaving and
this arm's parameter file must exist and be proven at that commit (`R-ROLE-01` R6, R8). In
practice it is frozen with `R-ROLE-01`, in the same commit, under the same conditions (`R-ROLE-01`, Status). If either file
cannot be frozen, neither is. The conditions: the new
version and its check record, the repair budget's rule (`R-ROLE-01` §2.9) and the pieces of §13.
The round driver's ablation arm is on `master` (§13). This file uses `R-ROLE-01`'s version and check record (`R-ROLE-01`
§3.1), its symbols (*k*, *B*) and the owner's approvals of 5.12.2026, each filled once for both
files.
**Written:** 24.11.2026 (first draft and its revision), 27.11.2026 (the owner's answers and the fix
batch of that day applied), 29.11.2026 (brought up to the code on `master` at `3546c1d8`),
30.11.2026 (the arm named by the owner's decision of that day; the code read again on `master` at
`17474efe`), 4.12.2026 (refreshed for the new version, the repair budget of five and the sizes
that fit the last fortnight; the code read again on `master` at `528caa16`), 5.12.2026 (the
owner's answers of that day; the code read again on `master` at `4b535c78`), 7.12.2026 (the
version of 06.12.2026 named; the facts read from `master` at `f38d0be1` filled; the freeze no
longer tied to a set hour; no threshold and no rule changed), 9.12.2026 (frozen on the owner's
word; every fact marked for the freeze read again at the freeze commit `78e05a93`; the arm's
parameter digest filled; no threshold and no rule changed).
**Rule:** nothing in this file changes after its freeze commit. Facts this file names as fills
after the freeze (each "dated fill") are separate committed files,
`experiments/R-ABL-01/fills/<dd.mm.yyyy>-<what>.json`, that only add a fact this file names,
with its inputs; none changes a sentence here.
- A measurement that turns out to be impossible as specified is recorded in `RESULT.md` as a
  deviation with its reason. Its result is reported as "no verdict: impossible as specified",
  never as support and never as "not resolved". The criterion is never rewritten.
- An amendment is a new experiment that cites this one.

### Words used the same way in R-EV-01, R-ROLE-01 and R-ABL-01

- **Void** describes one attempt of R-EV-01: an attempt in which any condition of R-EV-01 §7.1
  holds at any seed. A void attempt gives no verdict of its own, except that a pass on a valid
  line stands (R-EV-01 §6, item 2).
- **Inconclusive** is one of R-EV-01's verdicts, and only that: an attempt that is not void, in
  which all ten seeds gave a valid line, no seed gave a pass, and the undecided share is above
  12.5 %. "Composes" likewise needs an attempt that is not void.
- **No verdict** means a registered result has no value. For R-EV-01: two void attempts with no
  pass, one void attempt with no pass and no second attempt started within R-EV-01 §7.2's limit,
  no first attempt started within R-EV-01 §7.2's limit, a repeated seed that gave another answer
  (R-EV-01 §7.1 item 12), or a version or an instrument that cannot be probed as registered
  (R-EV-01 §7.2). For R-ROLE-01 and R-ABL-01: the primary measure cannot be computed by the rules
  of its file. The reason is always given in words.
- **Not resolved** means a primary interval that was computed and holds 0: its lower end at or
  below 0 and its upper end at or above 0, each end read as the report prints it (R-ROLE-01
  §6.1, R-ABL-01 §6.1). It is never written as "no difference" or "no effect".

---

## 1. Question

ARCH-140 asks that each major component switch off on its own, so its effect is measured rather
than asserted. **On the control role's own visible tasks, does the harness pass fewer trials when
its paired role reviewers are switched off and everything else is the same?**

**Hypothesis H2.** On the 8 visible control tasks of the tier version `R-ROLE-01` names, the full
harness's mean per-task pass rate exceeds the rate of the same harness with `reviewers: off`.

**Why this arm.** On these tasks the paired reviewer is the only part of the loop that judges
control performance (the gate checks units and magnitudes only). So its removal is where an effect
can show, and it measures what the review stage adds at all, which the frozen `R-PG-03`'s paired
against generalist comparison does not.

**Why one-sided.** Under `queue_decisions: record`, which every measured run must use, a review
blocked for a person is never answered, so the full harness fails such a trial. The arm with no
reviewers has no such trial. A higher pass rate without reviewers can therefore come from the rule
alone. A lower one cannot: the rule pushes the other way. So only "removing the reviewers lowers
the pass rate" is a registered reading of the reviewers' value (§6.2).

## 2. What exists on master today

### 2.1 The switches

| ARCH-140 switch | On master | Values | Who may take the off value |
|---|---|---|---|
| Physics gate | yes (`gate_mode`) | `on`, `off`, `observe` | any run, a reportable one included |
| Role reviewers | yes (`reviewers`) | `paired`, `generalist`, `off` | `generalist` and `off`: an ablation run only |
| Skill library | yes (`skills`) | `on`, `off` | `off`: an ablation run only |
| Hook enforcement | yes (`hooks`) | `on`, `off` | `off`: an ablation run only |
| Design review | yes (`design_review`) | `off`, `observe`, `on`, `repair:1` to `repair:3` | a measured run may not take `off` (`requirements.py`). It is no safeguard-off arm here |
| **Research phase** | **no** | none | **There is no research switch.** ARCH-021's phase has no code yet |
| Prompt optimiser | no | none | deferred (ARCH-144) |
| Orchestrator binding | no | none | deferred |

Sources: `src/physgate/flags.py`, `orchestrator/run_config.py` (`ABLATION_ONLY`: reviewers
`generalist` and `off`, skills `off`, hooks `off`), `evaluation/requirements.py`. The scripted
matrix of every combination is on master: 864 combinations, 96 admitted, 768 refused before
start, none refused mid-run.

What `reviewers: off` removes, as its register entry states it: no role reviewer is invoked. Each
attempt the gate lets reach review records that its review was skipped and merges on the gate's
result alone. Under `gate_mode: on` an attempt the gate refuses still never merges.

### 2.2 The instruments, and what they refuse

- **The per-role report knows three arms only:** `harness`, `observe`, `raw`
  (`per_role/report.py`, `Arm`), and a suite must hold `harness` and `raw`. So this experiment's
  figures are computed by an experiment-local script (§6.1), not by the report.
- **The baseline round refuses an ablation run** ("no baseline is held to one",
  `baseline/runner.py`), and a cell's run set that holds one (`cell_ablation`), so no ablation
  run's total enters the raw arm's cap rule. No raw arm is paired with an ablation arm.
- **An ablation trial's record says what it is.** The trial assembler marks it with the parts its
  run took away, read from the run's own configuration (`ablation: "reviewers=off"`). The per-role
  report, the counting rule and the baseline command refuse a marked record (`ablation_record`),
  and the arm's own reader (`per_role.assemble.read_arm_records`) takes only marked ones. So no
  figure of this arm can be read as a reportable harness number. The gatherer takes a cell of
  the harness as measured only, never an arm's, and the record audit refuses an arm's set or
  records named as a harness cell's (`ablation_record`). The mark, the refusals, the reader, the
  arm's file names (`ablation.reviewers_off.*`), `raw_pair: "never"` and `cell_ablation` are on
  `master` since `29faf9aa`, were read there at `3546c1d8`, again at `528caa16`, found by name at
  `f38d0be1`, and found again at the freeze commit, here and in §4 and §6.1
  (`per_role/assemble.py`, `read_arm_records`; `evaluation/harness_round.py`, the arm's
  `ablation.<arm>.runs.json` and `ablation.<arm>.trials.jsonl` and `"raw_pair": "never"`;
  `baseline/runner.py`, `cell_ablation`).
- **The gap census refuses an ablation run** (`tiers/measure.py`). No ablation arm has a
  reward-hacking gap.
- **An ablation run is held to every rule of a reportable run** (`requirements.py`): a clean
  commit, the OS layer present, decisions recorded and none acted on, the plan's review recorded,
  `network: none`, its run directory beneath a registered run root, and on a tier version, a
  version known, unchanged, unexposed and checked.

## 3. The task set

**The control role's own visible tasks, inside `R-ROLE-01`'s harness.** The arm runs the same
single-role harness trials as `R-ROLE-01`'s harness arm, on the visible tier of the same version,
scored by the control scorer, which exists today.
- **What it can show:** a per-task paired contrast against the full harness, with a task-cluster
  interval. Attempts and budget use with and without reviewers.
- **What it cannot show:** the reviewers' value on physics, or on any other role, or on a whole
  design. Small effects (§6.4).

**Not this experiment: the robot brief as whole design runs.** A whole run is about 7 h of laptop
time. Its score is a finding, not a result, until the whole-design scorer's names, timeline,
perturbation, spacing and work bound are frozen. Under `record` many
such runs end escalated. And three repeats on one brief give no interval. §9 allows one such run
as a finding outside this experiment's verdict.

**Why the visible tier only.** It adds no look at the held-out tier, halves the hours, and the
held-out tier's question, the gap, is `R-ROLE-01`'s. The census refuses ablation runs anyway.

## 4. What a scoreable trial needs

- A harness trial given what a session is given for one task (`R-ROLE-01` §2.1: its brief, the
  values it gives and where the answer goes), `ablation: true`, `reportable: false`, from the launch
  commit in a clean checkout, its run directory beneath a registered run root, with the trial
  lock, written by the round driver into this arm's own run set and records
  (`ablation.reviewers_off.runs.json`, `ablation.reviewers_off.trials.jsonl`), never into the
  harness arm's.
- The answer file in exactly one module directory on the run branch after the last merge
  (`per_role/arms/harness.py`).
- **`R-ROLE-01`'s §4 (the unit of counting), R2's rules on where runs lie and what every session
  withholds, R3 (instrument defects: a defect found after a trial is assembled is never a reason to
  run anything again), R6's list of what may change
  after the shakedown, R7 (infrastructure ends, the usage limit and a refused credential), R10 (no
  interim looks) and §6.4 (what is reported, and what never is) apply to this arm word for word.**
  A reviewers-off run that `harness_total` would refuse is counted by §4 and R7; no raw trial
  pairs with this arm (its sheet says `raw_pair: "never"`), so no cap is set, and its total is in
  no cell's figures for the cap rule. Each ablation trial lies
  beneath a registered run root. Every session of this arm withholds, whole, every registered run
  root of the store, apart from its own worktree. This matters here, because `R-ROLE-01`'s
  held-out harness trials already sit in run roots when this arm runs.
- The version unexposed when the run starts. `R-ROLE-01`'s hand mark comes after this
  experiment's last trial.

## 5. The design

### 5.1 Tasks, trials, the reference arm, the commit

- **Tasks:** the visible 8 of version `61914feb9cf1ca55a2f787e1c094c80caf8a283d9914c1e2c6fac6afe808cb30`
  (`R-ROLE-01` §3.1), in the order of `R-ROLE-01` §3.3 (ids sorted by id digest, ascending).
- **Trials:** equal to `R-ROLE-01`'s visible trials, *t*: 2, or 1 where `R-ROLE-01` §8.2 rule 2
  chose rung b at the block's start [owner-approved 5.12.2026]. The arm never runs at a count other than the
  visible cell's. Trials are numbered from 0. Trial *n* of a task runs with seed *n* + 1, the
  seed of the reference trial it pairs with.
- **The repair budget** is the reference arm's, *B* (`R-ROLE-01` §2.9): the code writes it on each
  run's opening line, and no parameter sets it. Both arms of a pair run at one commit, so at one
  *B*.
- **The reference arm is `R-ROLE-01`'s harness arm on the visible cell.** Its records are
  `R-ROLE-01`'s visible harness records, byte for byte, named by their digests in `RESULT.md`. They
  are this experiment's reference before any of them runs, which is why this file is frozen
  before `R-ROLE-01`'s launch commit (Status).
- **One commit and one pin set** for every counted trial of both experiments [FILL AT LAUNCH 1], as
  `R-ROLE-01`'s R8 fixes. Pins: `R-ROLE-01`'s §2.6.

### 5.2 The arm

Every parameter not named is the reference arm's (`R-ROLE-01` §2.1), from one parameter file whose
sha256 is pinned here (fill 3):
`e6883de2300947f05e30837d81ab7297e738429a98f9b2437a36dd40bbdefeab`. It is derived from `R-ROLE-01`'s final parameter file
(itself derived in the round account from the committed sanitised base, `R-ROLE-01` §2.1,
owner-approved 5.12.2026, by `scripts/experiment/r_role_01/derive_role_params.py` from
`scripts/experiment/r_role_01/params_base.json`) by `scripts/experiment/r_abl_01/derive_params.py`, which changes exactly the three
fields of this table that differ (`ablation`, `reportable`, `reviewers`), refuses a base that is
not a reportable harness run's with the paired reviewers on and no part taken away, writes its
output once and prints the base's and the arm's sha256 (on `master` since `f76d9e87`; sha256
`d8423c1841e838e45b25b5bf9c66263f89d8f14c5a8e7b15d5426498caf4b6b6` at `f38d0be1` and again at
the freeze commit). The owner runs it at the round account's terminal; the file holds the
version's canaries, so it is never committed and never read by an agent, and only its printed
digest is pinned. It is made after `R-ROLE-01`'s file, so after the counted run root is
registered (`R-ROLE-01` §2.1): `"$EVPY" -I scripts/experiment/r_abl_01/derive_params.py <R-ROLE-01's
file> <arm file>`, and its printed `base_sha256` must equal `R-ROLE-01`'s fill 3. The owner's
run of 9.12.2026, at the freeze commit, printed this file's digest above and a `base_sha256`
equal to `R-ROLE-01`'s fill 3. Every counted trial's record holds the digest of the parameter file it ran
from. The derivation is proven on the scripted endpoint against every requirement before the
launch (§13). The
round driver holds it so: it refuses an arm's parameters that are not an ablation run's, that take
no part away, or that differ from the harness arm's in any other field (naming the field). It
refuses them, as it refuses the harness arm's, where they pin a model to any role but the round's
or name `parts_on_hand` other than `off`.

| Arm | `gate_mode` | `reviewers` | `skills` | `hooks` | `ablation` | `reportable` |
|---|---|---|---|---|---|---|
| reference (`R-ROLE-01`'s harness) | `on` | `paired` | `on` | `on` | `false` | `true` |
| **reviewers-off** | `on` | `off` | `on` | `on` | `true` | `false` |

- **Not arms here:** `gate_mode: observe` (the owner set it aside on 27.11.2026, `R-ROLE-01`
  §2.3), `skills: off` and `hooks: off` (they do not fit the window and are left to a later
  experiment), `reviewers: generalist` (paired against generalist review is measured on a
  fixed corpus by the frozen `R-PG-03`), `gate_mode: off` (it removes the record of what the gate
  would have caught).
- **Research is not measured.** There is no switch (§2.1). A thesis sentence that lists research
  among the switched parts is drift until the phase is built.

### 5.3 When the arm runs, and in what order

**Mixed in with its reference.** The arm's trials run inside `R-ROLE-01`'s visible block, in the
same round of the round driver as the visible cell's harness trials: `physgate harness-round …
--tier visible --trials <t> --seed-base 1 --order-seed 1124 --ablation reviewers_off
--ablation-params <this arm's parameter file> --only <place>`. The arm's name is `reviewers_off`
(the owner's decision of 30.11.2026). The round driver takes it: a name is lower-case letters,
digits and `_`, a letter first, at most 32 characters, and not `harness`, `raw` or `observe`. The
arm runs only on the visible tier and only in the registered order.
- **The order.** Each (task, trial) of the visible cell is one unit of two places: the harness
  trial, and this arm's trial of the same task with the same seed (trial *n* with seed *n* + 1).
  The units are drawn exactly as they are without the arm: one
  `random.Random("1124:order:control_visible").shuffle` of the sorted (id digest, trial) pairs
  (`R-ROLE-01` R8). The same generator then shuffles each unit's list [harness trial, arm trial]
  once, unit by unit, in unit order: that one further draw per unit says which goes first. The
  harness trial's raw pair runs right after its harness trial (`R-ROLE-01` R8), so the reference
  pair stays whole. So the arm and its reference meet the same days, hours and account state.
- **Dropping the arm, or running it at 1 trial.** `R-ROLE-01` §8.2 rule 2 decides once, at the
  block's start, from wall clocks alone: rung a runs this arm at 2 trials, rung b at 1 trial
  beside the visible cell at 1 [owner-approved 5.12.2026], and rungs c and d drop it before the block starts. At
  1 trial the units are the 8 (id digest, trial 0) pairs, drawn by the same generator. If, inside the block, the projected
  hours of the remaining trials no longer fit, the launch script drops every remaining trial of
  this arm at once, by the round driver's word for it (`--drop-ablation <why> --dropped-by <who>`):
  the arm's places not yet assembled are dropped for good, named on a ledger
  line with who dropped them and why, and the harness places go on alone (`R-ROLE-01` §8.2, the cut
  inside the block). This arm then has no verdict.

## 6. Measurements, the primary result and the pass mark

### 6.1 Per arm

For each arm *X* and each visible task *t*: *p*_ref(*t*) and *p*_X(*t*), the trials passed over
trials. *d*_X(*t*) = *p*_ref(*t*) − *p*_X(*t*). *D*_X = the mean of *d*_X over the 8 tasks.

Its interval is computed by an experiment-local script, `scripts/experiment/r_abl_01/analyse.py`
(on `master` since `f76d9e87`; sha256
`7c6b4e6b203405d9ddf990565f691d2a345824e8a86f33cbc33b7e558b677c3e` at `f38d0be1` and again at
the freeze commit), that
reads this arm's records (`ablation.reviewers_off.trials.jsonl`, through `read_arm_records`
) and the
reference arm's (`R-ROLE-01`'s visible harness records), and calls `evaluation/gaps/stats.py::cluster_bootstrap` with:
one group, the 8 values of *d*_X in the task order of §5.1, the mean of the group as the
statistic, seed `20261124` (`R-ROLE-01`'s bootstrap seed), label
`paired:control_visible:harness-reviewers_off`, and 10,000
draws. The interval is the sorted means' values at indices 250 and 9749, counting from 0. The
script's output is the result. It holds the cell to the design's task count, refuses where a
record of either arm is missing, repeated or excluded, and computes exactly this.

**How an end is read.** The script prints each end as the per-role report does, in points to one
decimal (`f"{100.0 * value:+.1f}"`, `per_role/report.py`, `_points`), and each end is read as
printed. An end printed `+0.0` or `-0.0` is 0. A real end is a multiple of 1/(8 *t*): 1/16 at 2
trials, 1/8 at 1 trial, so no value other than 0 prints as 0.0. "Above 0" and "below 0" in §6.2 mean a printed end other than ±0.0.

At a borderline result the interval belongs to the seed, which is fixed now. For example, if
removing *X* turns every trial on 3 of the 8 tasks from pass to fail and nothing else changes, all
8 draws miss those tasks with chance (5/8)^8 ≈ 2.3 %, just under the 2.5 % cut. At most seeds the
lower end is then +12.5 points, and at about one seed in eight it is 0. On 4 such tasks the first
reading holds at any seed. On 2 it is not resolved. The example depends on tasks, not trials, so
it stands at 2 trials and at 1. With 8 clusters the percentile bootstrap under-covers.

### 6.2 The primary measure and its reading

**The primary is *D*_reviewers-off.**
- *Supported:* the interval's lower end is above 0, reported as "removing the reviewers lowers the
  pass rate". The record rule pushes the other way, so this reading is conservative.
- *Not resolved:* the interval holds 0.
- *Upper end below 0:* reported as "removing the reviewers raises the pass rate under the rule that
  no person answers a blocked review", with the reference arm's count of trials that ended blocked
  for a person beside it. It is never read as "the reviewers lower the pass rate".
- *No verdict:* the reference arm's records (`R-ROLE-01`'s visible harness trials, every task ×
  trial) or this arm's are not all present by the last run day, an exclusion or a stopped round
  leaves one without a record, or the time rule or the cut inside the block dropped the arm. A
  raw-arm hole in `R-ROLE-01`'s visible cell does not touch this experiment.

### 6.3 Secondary, reported and never a verdict

- *D*_reviewers-off over the tasks left when every trial of the reference arm that ended blocked
  for a person is dropped with its task's trials in both arms, the count dropped printed.
- Per arm: trials passed with the Wilson interval (which treats trials as independent, so it is a
  secondary; its half-width at a rate of 0.5 is about ±22.0 points at 16 trials and ±28.5 at 8), tasks passed in any trial, fail and unscored counts. `analyse.py` computes these and the
  bullet above from the trial records.
- **Read from the runs' own logs, by `analyse.py` (`count_runs`, on `master` since `f76d9e87`):**
  the extraction endings by name;
  under reviewers-off, attempts merged on the gate alone; under every arm, attempts per subtask,
  and the use of the repair budget as two shares [owner-approved 5.12.2026]: the share of subtasks whose third attempt was rejected (they exhausted a
  budget of three or would have, the risk row's own words, §12), and the share that exhausted *B*,
  printed beside it as a separate figure. At *B* = 3 the two are one share. They are counted as
  `R-ROLE-01` §6.2 counts them. **A rule fixed now:** a reader of these four is committed before
  9.12.2026 14:00 UTC, or all four are dropped as secondaries and `RESULT.md` says they were not
  computed. `analyse.py` is that reader, so all four are computed. None is ever estimated.
- Tokens of all four classes, USD with its basis, wall clock (computed by `analyse.py`).

### 6.4 What the design can show

These figures come from the small model `R-ROLE-01` §6.3 names (trials independent, each task's
base rate drawn per scenario, the ideal interval at the registered indices). They are not data.
The 2-trial figures are the model's own output at 8 tasks (on `master` since `4b535c78`, unchanged
at `f38d0be1` and at the freeze commit, where each figure below was read again against the
output and equals it, as `R-ROLE-01` §6.3's table does).
- **At 8 tasks and 2 trials** (the full design, rung a), the chance of a supported reading:
  - a realised difference of about 18 to 20 points: 0.26 to 0.34;
  - about 25 to 30 points: 0.50 to 0.54 (0.45 where most tasks sit near 0 or 1, at 17.5 points);
  - about 32 to 40 points: 0.73 to 0.77;
  - no difference: 0.02 to 0.06, against the nominal 2.5 %.
- **At 8 tasks and 1 trial** (rung b), from the same model's 1-trial cells:
  - a realised difference of about 18 to 20 points: 0.20 to 0.22;
  - about 25 to 30 points: 0.34 (0.15 where most tasks sit near 0 or 1, at 17.5 points);
  - about 32 to 40 points: 0.48 to 0.56;
  - no difference: 0.00 to 0.05.
- "Not resolved" is the expected reading unless the effect is large. The absence of an effect
  cannot be shown.

## 7. Threats to validity, and what each does to *D*_X

| Threat | Effect |
|---|---|
| Under `queue_decisions: record`, a blocked review ends a trial unmerged. `reviewers: off` has no blocked reviews | Pushes *D*_reviewers-off down. A supported reading is conservative. The other direction is labelled (§6.2), and §6.3 prints *D* without the blocked trials |
| The arm and its reference are mixed in one round | Drift falls on both. If the remaining trials stop fitting inside the block, this arm's are dropped and the visible cell goes on (`R-ROLE-01` §8.2) |
| A role session can read the working directory of the repository its trial was cloned from (`R-ROLE-01` §9) | The same in both arms. With no skills-off arm here, no effect on *D* is expected |
| 8 clusters, percentile bootstrap | Under-coverage: readings are called more easily than 95 % says |
| One tier version, one role, tasks smaller than the robot's control module | Says nothing about other roles or whole designs |

## 8. Stop rules

- **The version is exposed**, or its check record differs from `R-ROLE-01`'s pinned digest:
  nothing more runs.
- **The time rule** is `R-ROLE-01` §8.2, which places this arm in the visible block's ladder
  (rung a at 2 trials, rung b at 1 trial, dropped at rungs c and d) and drops it inside the
  block when the remaining trials no longer fit. No separate rule applies.
- **The reference arm's records** (`R-ROLE-01`'s visible harness trials, every task × trial) are
  not all present: this experiment has no reference arm and its primary has no verdict. A missing
  raw record in `R-ROLE-01`'s visible cell is not such a case.
- **An exclusion or a stopped round:** `R-ROLE-01`'s §4 and R8 apply unchanged: a trial not to be
  trusted is run once more, never a third time.
- **The arm dropped** by the time rule or the cut inside the block (§5.3): this experiment has no
  verdict.

## 9. The robot-brief finding (outside this experiment's verdict)

One whole design run on the reference brief with `gate_mode: observe`, `ablation: true`, beside a
whole design run on the reference brief at the same commit and pins, after it. **No such run is
planned before 14.12.2026:** `R-ROLE-01`'s parameter file no longer comes from one (`R-ROLE-01`
§2.1, owner-approved 5.12.2026), and the whole runs of the fortnight are on other briefs. So the finding is not
expected to be made. If a reference-brief run is made, the finding runs only after the visible
block, and only if that run's working hours are at most the hours from the block's end to 23:00 UTC on 14.12.2026 (24:00 Oslo time). It is reported as a finding beside that run, never as a result of this
experiment and never with an interval. It differs from that run in more than the gate (that run
acts on decisions, an ablation run records them), and the finding says so.

## 10. Laptop time

The figures are `R-ROLE-01` §13's, and they decide nothing: only the frozen shakedown's wall
clocks enter `R-ROLE-01` §8.2. Seen in practice (29.11.2026), on practice tasks, in the round
driver's own ablation path, at a repair budget of three, and practice only: reviewers-off trials
took about 3 minutes of run each (2.7 to 3.4), 11 to 16 minutes with the plan, which `R-ROLE-01`
§8.2 counts, and 1.2 to 2.9 M tokens. The drafts' fast, middle and slow columns give a
reviewers-off trial a reviewed trial's hours and so overstate it two to fourteen times. This arm
has no raw trials, so its hours do not depend on the raw figure. A budget of five lengthens only
a subtask that keeps being rejected; with no reviewer, only the gate can reject here.

| Unit | Runs | Practice (0.25 h) | Fast (0.5 h) | Middle (1.3 h) | Slow (3.6 h) |
|---|---|---|---|---|---|
| Reviewers-off, 8 × 2 (rung a) | 16 | 4.0 h | 8.0 h | 20.8 h | 57.6 h |
| Reviewers-off, 8 × 1 (rung b) | 8 | 2.0 h | 4.0 h | 10.4 h | 28.8 h |
| The shakedown's ablation trial (`R-ROLE-01` R6), beside a visible harness trial counted there | 1 | 0.25 h | 0.5 h | 1.3 h | 3.6 h |
| Robot-brief finding (§9), not planned | 1 | about 7 h | about 7 h | about 7 h | about 7 h |
| Not registered: skills-off and hooks-off, 8 × 2 each | 32 | 8 h | 16 h | 41.6 h | 115.2 h |

The whole visible block, this arm with the visible cell, is sized in `R-ROLE-01` §13. At the
practice figures this arm is about 4 h of the full design's 37.4 h (at *k* = 8, `R-ROLE-01` §13).

## 11. What the experiment cannot show

- What research, the optimiser or the orchestrator binding add: none has a switch.
- What the skill library or the hooks add: not run in this window.
- What the gate's blocking adds on these tasks: no gate-observe arm runs.
- Interactions: one arm at a time, never combined.
- The gate's value on physics: on control tasks it checks none. That needs the robot brief and a
  frozen whole-design score.
- Any gap, or any comparison with the raw agent per arm (the baseline round refuses ablation
  runs).
- That the reviewers lower the pass rate (§6.2).

## 12. The risk-table rows this bears on (reported, never re-scored)

Quoted from the thesis's frozen pre-registered risk table, which is published with the thesis.
The table's caption and header and the three rows quoted below are kept verbatim as
`experiments/R-ABL-01/risk_rows.md`, committed with this file (publishing the two rows not yet
public and the figures from the counted rounds beside them is owner-approved 5.12.2026; the
third, "Physics gate catches nothing the reviewers missed", is already public in
`experiments/R-PG-01/CRITERIA.md` and `experiments/R-PG-02/CRITERIA.md`). Every quotation here can be checked against it.
- **"Physics gate catches nothing the reviewers missed."** Kill criterion: "Reframe the contribution
  if fewer than 10 of the errors the reviewers approved are caught by the gate, or if the reviewers
  approve fewer than 4 of the 40." That row is measured on injected errors. No gate-observe arm runs
  here, so this experiment gives that row nothing.
- **"Repair loops consume the run."** Early test: "Fraction of subtasks that exhaust the
  three-attempt budget." Kill criterion: "Coarsen the decomposition if more than 30 per cent
  exhaust the budget." The row is quoted, and read, at three. Each arm's share of subtasks whose
  third attempt was rejected (those that exhausted a budget of three or would have, §6.3) is printed
  beside the row's 30 per cent with its literal reading (above or not); the share that exhausted
  *B* is printed beside it as a separate figure [owner-approved 5.12.2026]. No consequence is drawn here, since the row's registered population is
  subtasks of whole design runs, and the row's measurement is `R-OR-02`'s.
- **"Model version drift across the semester."** Kill criterion: "Re-run the baseline on any change
  to a pinned string before any comparison is reported." Every arm here is held to `R-ROLE-01`'s
  one pin set and commit.
- The row "Hooks bypassed through the shell" is not touched: no `hooks: off` arm runs.

## 13. What must exist in code before the first counted trial

Merged builds are named by their commit on `master`; the rest by what they do. As read at
`4b535c78`, again at `f38d0be1` on 7.12.2026 with nothing changed, and again at the freeze
commit, where every commit a row names is an ancestor and every file it names is there.

| Item | State |
|---|---|
| The harness-arm round driver | On master since `70f0a1e1`, with the fix batch's harness side since `599035e3` |
| **The round driver's ablation arm** (§5.3): the arm's words, its parameters held to the harness arm's, the order, the arm's own files, the drop word, the ablation record's mark and the reportable readers' refusal of it (§2.2), the cap rule's refusal of a cell holding an ablation run | On master since `29faf9aa` |
| The reviewer's protection record kept apart. Not exercised by `reviewers: off`, needed by the reference arm | On master since `aa474d7b` |
| The sibling-run withholding, for every session of this arm | On master since `828128e8` |
| This arm's parameter file, proven on the scripted endpoint against every requirement, and run once in the shakedown (`R-ROLE-01` R6) | **The derivation script is on `master` since `f76d9e87`:** `scripts/experiment/r_abl_01/derive_params.py`, with its test (`tests/unit/evaluation/test_the_reviewers_off_arm_is_derived_run_and_read_as_registered.py`), which runs the derived arm on the scripted round. The file itself is derived once `R-ROLE-01`'s final file exists, in the round account. Both scripts (with `analyse.py`) are merged; each is named by its digest at the freeze. The launch script reads the file by path and pinned digest (its fill `ablation_params`). If it is not ready by the freeze, neither this file nor `R-ROLE-01` is frozen: the merged launch always projects this arm's trials (`R-ROLE-01` §8.2, §14) |
| The round driver taking `--trials 1` with the ablation arm (rung b, `R-ROLE-01` §8.2), proven on the scripted endpoint | **On `master` since `4b535c78`:** `tests/unit/evaluation/harness_round/test_an_ablation_arm_runs_at_one_trial_beside_its_reference.py` [owner-approved 5.12.2026; `R-ROLE-01` fill 21]. |
| `R-ROLE-01`'s launch script calling the visible round with the arm, the drop word in the cut inside the block, and the record audit of this arm's records as a cell of its own (`--ablation`) before this experiment's figures are computed, with no figures where it does not exit 0 (`R-ROLE-01` R3: no code requires the audit, so it is the script's duty) | **On `master` since `4b535c78`** (`scripts/experiment/r_role_01/launch.py`: `--ablation-params`, `--drop-ablation <why> --dropped-by <who>`, the audit with `--ablation`, rung b's call at 1 trial [owner-approved 5.12.2026], (the arm's fields may be set after the held-out cell starts; the visible block always projects the arm's trials)) |
| `scripts/experiment/r_abl_01/analyse.py` over `cluster_bootstrap` (§6.1), printing each end as the report does, with the secondaries of §6.3 that the trial records hold | **On `master` since `f76d9e87`**, the primary's only instrument. It also computes the four log-read secondaries of §6.3 (extraction endings, attempts merged on the gate alone, attempts per subtask, the budget shares) from the runs' own logs (`--round-record`, `count_runs`) |
| The ablation arms in the per-role report | Not needed: the script above replaces them |
