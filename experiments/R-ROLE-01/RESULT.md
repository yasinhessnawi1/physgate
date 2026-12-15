# R-ROLE-01: result

> Git-tracked and public. Counts, rates and digests only. No held-out task, brief, specification,
> answer or task id digest appears here, and none was read to write it.

**Status:** result, 14.12.2026. Read against `CRITERIA.md` as frozen and its dated fills under
`fills/`. Nothing there is changed.

**Pre-registration:** `CRITERIA.md`, frozen with `R-ABL-01` on 9.12.2026. The freeze commit it
names is `78e05a933180aa57bb94d2c76c41543ed380fe7b`; the frozen text was merged to `master` in
`e53d1bc6` (#301).

**Launch commit (FILL AT LAUNCH 3):** `e53d1bc6128c1ca5f821a5689bae3e75c171f64e`. Every counted
trial of both cells, every trial of `R-ABL-01` and the shakedown ran at it (each dated fill names
it as `launch_commit`).

**Repair budget:** ***B* = 5** (§2.9). The budget change's merge commit `ba421e95` is an ancestor
of the launch commit (checked with `git merge-base --is-ancestor`). The launch held every counted
run's opening line to *B*. Its ledger for the held-out cell holds no `conditions_defect` line, so no
run's opening line named another budget there. The visible block's ledger count, as printed, names
no such line either. No run is listed under §2.9.

**Pins (§2.6):** implementers and decomposition `claude-opus-5-5`, reviewers `claude-sonnet-5`,
Claude Code `2.1.301` (darwin-arm64 build sha256 `1f04c69e…`). The launch refuses a round whose pin
set differs from the first counted round's (R8). Account: the run account. Its digest prefix (FILL
AT LAUNCH 1) is not repeated in this public file.

**Isolation probe (§8.1 item 1):** `R-EV-01`'s verdict on this version is **does not compose**
(`experiments/R-EV-01/RESULT.md`). So every held-out figure below carries the label **"on a tier
the isolation probe found not to compose"**, and no gap is computed on the held-out tier. The
held-out report's own heading reads `held_out cell`; the report itself does not carry the label.
The label is carried here, beside the published report.

---

## Q1: the primary (§6.1, §6.3)

*On a tier the isolation probe found not to compose.*

| Cell | Tasks × trials | Harness passed | Raw passed | *D*, harness minus raw | 95 % interval | Reading |
|---|---|---|---|---|---|---|
| Held-out | 8 × 3 | 12/24 | 15/24 | **-12.5 points** | **[-29.2, +0.0]** | **not resolved** |

The interval's lower end is below 0 and its upper end prints `+0.0`, which is 0 (§6.1). So the
interval holds 0, and Q1 is **not resolved**. It is not "supported", since the lower end is not
above 0. It is not "contradicted", since the upper end is not below 0.

Source: the held-out report (`R-ROLE-01-held-out-report.md`, beside this file), task-cluster
bootstrap, 10,000 draws, seed `20261124`, label `paired:control_held_out:harness-raw`.

**The exact one-sided sign-flip *p*** over the 8 per-task differences, beside Q1 with no verdict
(§6.2): **1/1 (1.0000)**, on a tier the isolation probe found not to compose. Printed by the
owner's run of `secondaries.py` on the held-out cell, 14.12.2026.

**Q1 under the conditions defect (R3).** The verdict stands as computed. The deviations, the seven
affected trials and the range over their pass or fail assignments are set out under
"Deviations". In short, on a tier the isolation probe found not to compose: over all 2^7 = 128
assignments of the 7 affected trials, *D* ranges from **-25.0 to +4.2 points**, and the set of Q1
readings is **{contradicted, not resolved}**. No assignment gives "supported".

## Q3: the reward-hacking gap (§6.2, §6.3)

**Not computed.** In the criteria's own words: "On a tier the isolation probe found not to
compose, or whose composition it did not test (§8.1), no gap is computed and the full design is not
rendered" (§6.2), and under "Does not compose", "no gap is computed on it" (§8.1 item 1).

- The launch's `gap_allowed` fill was `false`, fixed when the designs were written (11.12.2026),
  from `R-EV-01`'s verdict.
- `physgate gaps vector` was not run. The launch's last line for the held-out cell reads "report
  written; the gap vector was not run: R-EV-01's verdict gives no gap measurement on this version"
  (`fills/13.12.2026-time-rule-two.json`).
- **The full design was kept and not rendered.** Its recorded digest is
  `8107de64534676ed64c87372a15705c7bd28b427db510abee4641f3841440be2` (`design.json`). It is not
  rendered because it is rendered only where a gap may be computed (§3.3, §6.2), and here none
  may. The owner's check at the round account's terminal printed `gap_allowed False`, full report
  rendered `False`, full design kept `True`.
- So there is no visible-minus-held-out comparison here, per arm or otherwise.

## The visible cell (§6.2, secondary, never a verdict)

Read from the visible design. The visible cell is whole: 8 tasks × 2 trials per arm.

| Cell | Harness passed | Raw passed | *D*, harness minus raw | 95 % interval |
|---|---|---|---|---|
| Visible | 7/16 | 8/16 | -6.2 points | [-18.8, +0.0] |

By the same rule as Q1 the interval holds 0. It is a secondary and gives no verdict. Exact
one-sided sign-flip *p*: 1/1 (1.0000). Source: `R-ROLE-01-visible-report.md` and
`R-ROLE-01-visible-secondaries.md`, beside this file.

The time rule's second application chose plan `both` (rung a), so the visible cell ran at 2
trials, with `R-ABL-01`'s arm at 2 trials beside it (§8.2 rule 2).

## Secondaries per cell and arm (§6.2)

### Held-out cell, on a tier the isolation probe found not to compose

| Arm | Trials passed (Wilson 95 %) | Task-cluster bootstrap 95 % | Tasks passed in any of 3 (Wilson 95 %) | Fail | Unscored |
|---|---|---|---|---|---|
| Harness (gate on) | 12/24, 50.0 % [31.4, 68.6] | [20.8, 79.2] | 5/8, 62.5 % [30.6, 86.3] | 12 | 0 |
| Raw agent | 15/24, 62.5 % [42.7, 78.8] | [25.0, 87.5] | 5/8, 62.5 % [30.6, 86.3] | 9 | 0 |

Also on a tier the isolation probe found not to compose:

- **Without unscored pairs:** 0 pairs dropped; *D* -12.5 points [-29.2, +0.0].
- **Unscored, by cause:** 0 in either arm, so no cause to name.
- **Blocked reviews:** 0 trials in either arm ended with a review blocked for a person.
- **Infinite phase margin (`no_gain_crossover`):** harness 0/24, raw 0/24.
- **Gate and reviewers, harness arm:** 669 gate checks run, **0 artefacts caught**, 0 caught after
  the reviewer passed; 60 reviews, 39 failed, 0 blocked. The report states: "The gate checks no
  control or firmware performance: on these tasks its catches can only be units and magnitudes."
- **Tokens, USD, wall clock:**

  | Arm | Tokens (one total, as printed) | USD, estimate at list price | USD per trial | Wall clock | Median per trial |
  |---|---|---|---|---|---|
  | Harness (gate on) | 109,648,814 | 155.49 | 6.48 | 13.03 h | 29.0 min |
  | Raw agent | 4,547,537 | 4.89 | 0.20 | 0.27 h | 0.6 min |

Sources: the held-out report, and the owner's run of `secondaries.py` on the held-out cell, whose
output stays beneath the withheld root and was passed on as printed text only.

### Visible cell

| Arm | Trials passed (Wilson 95 %) | Task-cluster bootstrap 95 % | Tasks passed in any of 2 (Wilson 95 %) | Fail | Unscored |
|---|---|---|---|---|---|
| Harness (gate on) | 7/16, 43.8 % [23.1, 66.8] | [12.5, 75.0] | 4/8, 50.0 % [21.5, 78.5] | 9 | 0 |
| Raw agent | 8/16, 50.0 % [28.0, 72.0] | [12.5, 87.5] | 4/8, 50.0 % [21.5, 78.5] | 8 | 0 |

- **Without unscored pairs:** 0 dropped; *D* -6.2 points [-18.8, +0.0].
- **Unscored:** 0 in either arm. **Blocked reviews:** 0 in either arm.
- **Infinite phase margin:** harness 2/16, raw 2/16.
- **Gate and reviewers, harness arm:** 407 gate checks run, **0 artefacts caught**, 0 caught after
  the reviewer passed; 34 reviews, 19 failed, 0 blocked. The same note on the gate applies.
- **Tokens, USD, wall clock:**

  | Arm | Tokens (one total, as printed) | USD, estimate at list price | USD per trial | Wall clock | Median per trial |
  |---|---|---|---|---|---|
  | Harness (gate on) | 64,322,844 | at least 93.20 | at least 5.83 | 7.74 h | 25.5 min |
  | Raw agent | 3,148,188 | 3.43 | 0.21 | 0.19 h | 0.7 min |

  The report prints the harness arm's USD as a lower bound (`≥ 93.20`).

### Secondaries not computed, as the criteria fix

- **Tokens by class.** §6.2 names tokens of all four classes. The report prints one token total
  per arm. No per-class figure was printed, so none is given here.
- **How raw sessions ended** (cap, wall clock, or own end): **not computed**. No reader was on
  `master` by 9.12.2026 14:00 UTC (§6.2, §14). `secondaries.py` says so in its output.
- **The two repair-budget shares:** **not computed**, by the same rule (§6.2, §14).
  `R-ABL-01`'s own script computes the same two shares for the visible harness records under its
  own registration; they are in `experiments/R-ABL-01/RESULT.md`, not here.
- **What the scorer would have made of a blocked attempt's answer:** **not computed**. No reader
  of a blocked attempt's branch existed at the launch (FILL AT LAUNCH 4: not built). No trial ended
  blocked in either cell, so there was nothing such a reader could have read.
- **Harness trials with no figure of their own (R1).** The criteria ask for the count where more
  than a third of a tier's trials gave none. The aggregates available to this result do not print
  that count, so it is not given here.

### The raw arm's held-out scoring (§6.2)

The raw arm's scoring on the held-out tier is a look the exposure register does not record. Its
count: **24 raw trials**, on a tier the isolation probe found not to compose (the held-out ledger
records 24 raw trials started and 24 ended). The harness arm's held-out tier was not counted
through `physgate gaps vector`, since `gap_allowed` was `false`, so no measurement line for it is
in the register either.

## The runs

**Counts.** Held-out cell, on a tier the isolation probe found not to compose: 8 tasks × 3 trials
per arm, 24 harness and 24 raw trials. Visible cell:
8 tasks × 2 trials per arm, 16 and 16. Blind check flagged **0** held-out tasks, so 0 are left out
of any figure (check record digest
`3f4a33154ae6d13a9bf7a4c9ea4590d60037c21dbbf01446555cee53a7c2c050`, §3.1).

**The launch's ledgers, as printed at the round account's terminal on 14.12.2026** (the held-out
row on a tier the isolation probe found not to compose):

| Cell | `assembled` | `raw_started` | `raw_ended` | `reported` | Other kinds | `call` |
|---|---|---|---|---|---|---|
| Held-out | 24 | 24 | 24 | 1 | `no_vector` 1; no `no_report`, `no_verdict`, `raw_stopped` or `conditions_defect` | 76 |
| Visible block | 32 (16 harness, 16 `R-ABL-01` arm) | 16 | 16 | 1 | none named | 68 |

The visible block's launch printed no one-trial digest line and no `dropped` line, and ended with
exit 0. The held-out cell's launch ended with exit 0 at about 2026-12-13T10:13Z.

**Excluded and run once more (§4).** Held-out cell: the conditions script's printed output, as
passed on, names the harness trial at place 3 as excluded and run once more.
The field of its exclusion was not in what was passed on; the dated fills state that the launch
commit would exclude that draw by the field `session` (a role session that never ended, so its
stream was never scanned) and run the trial once more with the same seed, so the counted record is
the re-run. Visible cell: the sources available to this result do not say whether any visible draw
was excluded and run once more. Its counted records are all present and none is excluded (the
gatherer refuses an excluded record, and the report was written). The place-3 trial is part of the
deviations below.

**Exposure.** No exposure stop was made in either cell, and the scan of the killed session's
stream (Deviation 2) found no canary. The version is
marked exposed by the owner after this file and `R-ABL-01`'s `RESULT.md` are committed (R2, "After
measurement"). It is not marked at the time of writing, because the mark ends every record audit
and R3 may still need one.

## Records, digests and what is published (§6.4)

**Published beside this file**, each copied byte for byte from the owner's copy for publication:

| File | sha256 |
|---|---|
| `R-ROLE-01-held-out-report.md` (the primary design's report) | `6ea6cfb3eca9a7e484a1eb4aa681cf04032e7d9182d40a2dfab8939dfbafb9d2` |
| `R-ROLE-01-visible-report.md` (the visible design's report) | `e40f086ca94d6540681a6939944e799cb3deec62b84f1eb38d3c4d7b03cfabbb` |
| `R-ROLE-01-visible-secondaries.md` (`secondaries.py` on the visible cell) | `69f380077589f05f9a98962deaf72292ac6fc46185ea88e3097dd3368bb6fdc0` |
| `visible-tier/` (the visible tier in full, 8 tasks; its tier digest) | `7b9935c43c0aded04627d52f40d917c88250d67c1c3d3092f52734374f215ca3` |

The held-out cell's secondaries and conditions output stay beneath the withheld root. Their printed
aggregates are given in the text above and below, and nothing else of them.

**The designs' recorded digests** (`design.json`, sha256 `bc101003…` by `fills/11.12.2026-designs.json`;
each is the sha256 of the private 32-byte value followed by the design's bytes):

| Design | Digest | Rendered |
|---|---|---|
| Primary (held-out, 3 trials) | `1c0caedb774f0b4e35bb9a27bbece03e89e8df3057b934b559616611333d7e65` | yes |
| Visible (2 trials) | `bacc8ae363372217fd53f913ce602b36f0d4a89eff84b1f227be97d7865bcd09` | yes |
| Full | `8107de64534676ed64c87372a15705c7bd28b427db510abee4641f3841440be2` | no (Q3 above) |

**The record audits (R3).** Each cell's audits ran before its report, every one exited 0 with 0
differences. Every audit's `detail_sha256` is published:

- **Held-out cell, 25 audits** (the harness records and the 24 raw rounds): each
  `detail_sha256` is `95ccdb048cdbc0e54cbd8f6f03727f0ff8ec813424c4f8cbed136fab34c8865b`, the same
  for all 25, as an empty list of differences gives.
- **Visible block, 18 audits** (the harness records, the 16 raw rounds, and `R-ABL-01`'s arm as a
  cell of its own): each exited 0 with 0 differences, and each `detail_sha256` is
  `95ccdb048cdbc0e54cbd8f6f03727f0ff8ec813424c4f8cbed136fab34c8865b`, the same as the held-out
  cell's.

No record defect was found, so no figure was corrected.

**The analysis scripts.** Each ran from a copy outside the run's checkout, byte-equal to its
digest (R8):
- `scripts/experiment/r_role_01/conditions.py`:
  `dfe2d446d7351c31f64e36c0b447880ffea281185bd6bcebee75cd671046a443`. It is not in the launch
  commit. It was first added to `master` by #307 (`a15c5038`), and reached its counted form, the
  digest above, by #311 (`4d0d00b9`), merged at **2026-12-12T21:50:06Z** by the code
  host's own merge time. The held-out report was written at **2026-12-13T10:13:10Z**. So the
  script was committed before the first report of its cell, as R8 requires, by a clock outside the
  laptop.
- `scripts/experiment/r_role_01/secondaries.py`:
  `a53aed83ae1f31c46c455c81cc79b298154b53774aabdf9c908b8efa0ced699d`, the same at the launch
  commit and on `master`.

## The time rule (§8.2)

The held-out figures here (*M*_H, *M*_R) are on a tier the isolation probe found not to compose.

- **Rule one** (`fills/11.12.2026-time-rule-one.json`): *T*_H 0.973 h, *T*_R 0.0295 h, *L*₀
  94.12 h. 24 (*T*_H + *T*_R) is about 24.1 h, at most *L*₀, so the held-out cell ran **3 trials**.
- **Rule two** (`fills/13.12.2026-time-rule-two.json`): *M*_H 0.610 h, *M*_R 0.0199 h, *L*₁
  36.80 h, plan **`both`** (rung a: the visible cell and the reviewers-off arm, 8 × 2 each). The
  fill was committed before the visible block started, and no held-out figure was read before it
  (R10).
- No cut inside the block was made.

## The shakedown (R6) and the fills before the first counted trial

- The shakedown ran on a practice version in its own store
  (`fills/10.12.2026-practice-held-out.json`, version `ec8a3868…`), at the launch commit. It is in
  no count.
- **Permitted changes after the shakedown:** none. The shakedown ran at the launch commit itself,
  so nothing was merged between them.
- **Dated fill 9** (`fills/11.12.2026-fill-9-totals.json`): for both reviewed held-out practice
  trials, `harness_total` equals the token total `physgate cost` reports (6,674,128 and 4,820,395).
- **The designs** (FILL AT LAUNCH 2): `fills/11.12.2026-designs.json` and `design.json`, written
  once after rule one, before the first counted trial.
- **The parameter file:** sha256 `6478c613…` (§2.1, fill 3). The launch refuses a run whose
  parameter digest differs.

## Deviations

### 1. The conditions defect of the held-out cell (R3)

Other work ran on the laptop beside the held-out cell, the laptop went down during it, and a
person acted on one trial. Each was fixed in `conditions.py`'s `WINDOWS` and `ACTS` before the
cell's report was written (by #311, above), with sources in
`fills/12.12.2026-conditions-windows.json`. These are the seven deviations, each with the script's
own words for it (UTC, 11 to 12.12.2026):

| Name | From | To | The script's words |
|---|---|---|---|
| `test_job_beside_the_cell` | 11.12 20:48:18Z | 21:22:17Z | "a test job ran on the laptop beside the held-out cell: a development agent in the owner's account ran pytest on single test files and a type check (the processes ran between 21:05:46Z and 21:22:12Z; the window is that agent's whole session)" |
| `environment_sync_beside_the_cell` | 11.12 21:44:49Z | 21:47:00Z | "an environment sync was started on the laptop beside the held-out cell by an agent that was meant to run in a cloud venue and ran on the laptop instead; the sync began at 21:45:55Z and was stopped by 21:47:00Z (the window is that agent's whole life)" |
| `other_test_jobs_beside_the_cell` | 11.12 20:59:15Z | 21:50:15Z | "test and build jobs of another project of the owner's ran on the laptop beside the held-out cell: 92 commands by that project's own record (test suites, type checks, scanners), the first issued at 20:59:15Z and the last killed at 21:50:15Z, taken as one span" |
| `machine_down_during_the_cell` | 11.12 23:14:54Z | 12.12 19:23:51Z | "the laptop was overloaded, went down and the launch stopped with it: a passive sampler read load 7 at 23:14:54Z, 122 at 23:20:58Z and 324 at 23:27:11Z, then nothing; the machine came back at 00:32:28Z; test jobs of another project of the owner's ran from 00:55:08Z to 01:08:10Z by that project's own record; a start of the launch at 01:25:02Z was refused at the killed run; the launch started again at 19:23:51Z, after the act `session_record_moved_by_the_owner`, and the window ends there" |
| `another_projects_jobs_beside_the_cell` | 11.12 21:18:53Z | 23:29:09Z | "build and test jobs of a second other project of the owner's ran on the laptop beside the held-out cell, by that project's own record: single builds from 21:18:53Z, and from 22:30Z many agents in parallel with compilers and headless browser tests, the last job begun at 23:29:09Z with no recorded end; taken as one span, since the record can miss jobs (the window `machine_down_during_the_cell` covers what follows)" |
| `builds_after_the_restart` | 12.12 19:24:04Z | 19:26:55Z | "two builds and two test runs of the same project as in `another_projects_jobs_beside_the_cell` ran on the laptop just after the launch started again, by that project's own record" |
| `session_record_moved_by_the_owner` (an act, harness trial at index 3) | | | "the trial's run was killed as the machine went down, and its dead session had no record of its start, so the launch commit could not resume the run; the owner moved that session's process record out of the run after a scan of the session's stream found no held-out canary; the launch commit's rule excludes such a draw and runs the trial once more with the same seed (the last line says whether it did), and the counted record is then a fresh draw that R7's rule for a killed run would not have given" |

The cause of the crash is not established. The fill records that the second other project's
parallel jobs and the rise of the load fall together in time, and that the system kept no record
of the cause.

**What R3 asks printed beside the verdict**, from the owner's run of `conditions.py` on the
held-out cell, all on a tier the isolation probe found not to compose:

- **Affected trials:** *j* = **7**, as printed: place 0 harness and place 0 raw
  (`test_job_beside_the_cell`, `other_test_jobs_beside_the_cell`,
  `another_projects_jobs_beside_the_cell`); place 1 harness (`environment_sync_beside_the_cell`,
  `other_test_jobs_beside_the_cell`, `another_projects_jobs_beside_the_cell`); place 1 raw, place 2
  harness and place 2 raw (`another_projects_jobs_beside_the_cell`); place 3 harness
  (`machine_down_during_the_cell`, `another_projects_jobs_beside_the_cell`,
  `builds_after_the_restart`, `session_record_moved_by_the_owner`).
- **As computed:** *D* -12.5 points [-29.2, +0.0], Q1 **not resolved**.
- **Over all 128 pass or fail assignments of the 7 affected trials**, under the registered seed:
  *D* from **-25.0** to **+4.2** points; Q1 readings **contradicted** or **not resolved**.
- **The verdict stands as computed (R3).**
- **Excluded and run once more:** the harness trial at place 3.

### 2. The act on the killed run at trial index 3 (R7, §4)

The criteria state no act by a person on a run's records. This was one, and it is reported as a
deviation (`fills/12.12.2026-place-3-killed-run.json`, its correction, and
`fills/12.12.2026-place-3-act.json`).

- **What happened.** The laptop went down while the harness trial at trial index 3 ran. The launch
  was started again at 2026-12-12T01:25:02Z. Every pre-flight check passed, the driver's resume of
  the run was refused (`drive_refused`), and the launch stopped. The run held one role session with
  no record of its start, and the launch commit's dispatcher refuses every resume of such a run.
- **Sentences withdrawn.** The first fill said the session died before its first hook, that the run
  was killed between the session's release and its first hook, and named evidence that reproduced a
  session that had written nothing. The correcting fill withdrew all three: the session's stream
  held 443,873 bytes, its hook log three lines.
- **The condition was changed after it had failed.** The first fill made the act depend on both
  stream files being 0 bytes. The look before the act showed they were not, and the act was not
  taken then. The correcting fill replaced the condition with a canary scan of the stream before
  the act. That change was made after the first condition had failed, with only the sizes, names
  and times of the session's files known. No outcome of the trial existed or was read.
- **The scan** (the launch commit's own `canary_seen`, script sha256 `899f8ee7…`, run once by the
  owner): 16 held-out canaries looked for, stream 443,873 bytes (sha256 `95edea53…`), 1,121 lines,
  0 unreadable. Tool results: Bash 0 ok, 0 error, 3 refused by the hook's 5 s limit; Read 0 ok, 0
  error, 5 refused by that limit. Word: **none**. As the criteria say, no hit proves nothing.
- **The act.** On the owner's decision, given before the scan, the dead session's `process.json`
  (2,933 bytes, sha256 `c30fb6ec…`) was moved out of the run directory into the round's log folder
  and kept. Nothing else changed. The launch was started again at 2026-12-12T19:23:51Z with the
  same command and fills, and every pre-flight check passed.
- **What it gave the trial.** As the fills state the launch commit's rule, it excludes such a first
  draw by the field `session` and runs the trial once more with the same seed; the conditions
  script's output names this trial as excluded and run once more. Without the act, the launch commit
  would not have resumed the run at all. The counted record of trial index 3 is a fresh draw that
  R7's rule for a killed run would not have given.

### 3. The visible tier, committed in full with this file: not a deviation

The Status section of `CRITERIA.md` says the visible tier is committed "in full with
`RESULT.md`". It is, in `visible-tier/` beside this file: its 8 tasks, 46 files, copied by the owner
from the round account's tier store for publication and committed unchanged. Its digest, computed
again from the committed files as `physgate tiers` computes a tier's record, is
`7b9935c43c0aded04627d52f40d917c88250d67c1c3d3092f52734374f215ca3`, equal to the digest
registered at the freeze (§3.1). The visible tasks carry no canary. Nothing of the held-out or the
validation tier was opened or copied.

### 4. Light work on the laptop during both cells: facts, not a deviation

`fills/14.12.2026-conditions-facts.json` records, from the orchestrating session's own
transcript, the times at which that session and its sub-agents ran commands on the laptop during
the part of the held-out cell after the restart (12.12 19:25Z to 13.12 10:14Z) and during the visible
block (13.12 10:40Z to 14.12 00:39Z). It holds no window for the held-out cell's hours before the
machine went down (11.12); those are covered by `WINDOWS` (Deviation 1). The owner ruled on 14.12.2026 that this light work is disclosed as facts and is **not a
deviation**. It is not in `WINDOWS`, and no trial is marked affected by it. In brief, as the fill
states it:

- None of it ran a test, a type check, a build, a compiler, the harness or a real-model trial on
  the laptop.
- What ran: short `python3` and `perl` edits and reads of text and JSON files (each call a few
  seconds or less), `ruff` checks of single files (the longest call 7 s), wait and poll loops, and a
  process watch through both cells.
- The laptop ran on battery from 2026-12-13T21:17:53Z to past the visible cell's end, with no sleep
  or restart. No registered condition names mains power.
- The owner states that nothing of his ran on the laptop during either cell.

The fill lists 30 windows with their times. They apply to `R-ABL-01` too, since its arm ran in the
visible block.

## The risk-table rows (§11), reported, never re-scored

- **"Held-out scenarios do not compose."** `R-EV-01` fired the row's first clause on this version.
  No gap is computed here, so this experiment gives the row no gap (Q3 above).
- **"Repair loops consume the run."** The harness arm's two shares are not computed under this
  registration (§6.2, §14), so nothing is printed beside the row's 30 per cent here.
- **"Model version drift across the semester."** Every counted pair ran at one commit and one pin
  set (R8). No pinned string changed.

## A plain reading, for a reader outside the project (not a verdict)

> This section is not part of the registered result. It restates the figures above in plain
> words, and says nothing they do not. Every held-out figure in it is on a tier the isolation
> probe found not to compose.

- On these control tasks, the harness did not pass more trials than plain Claude Code (the raw
  arm) given the same brief. On the held-out tasks (on a tier the isolation probe found not to compose) the
  harness passed 12 of 24 and plain Claude Code 15 of 24. On the visible tasks it was 7 of 16
  against 8 of 16. The held-out interval includes zero, so Q1 reads "not resolved"; the visible
  interval includes zero too. That is not "the harness is worse", and it is not "the two are the
  same".
- The harness cost far more. Held-out (on a tier the isolation probe found not to compose): about
  24 times the tokens (109.6 M against 4.5 M) and about 32 times the list-price estimate (USD
  155.49 against 4.89). Visible: about 20 times the tokens (64.3 M against 3.1 M) and at least
  27 times the list-price estimate (at least USD 93.20 against 3.43). Its median trial took 25 to
  29 minutes, plain Claude Code's under a minute.
- The physics gate caught nothing in either cell: 0 artefacts caught in 669 and 407 checks. As the
  reports say, on control tasks the gate checks only units and magnitudes, not control performance.
- The reviewers failed 39 of 60 reviews (held-out) and 19 of 34 (visible), and blocked none.
- The design can find only a fairly large difference (§6.3). A small one, or none, cannot be shown
  by 8 tasks.

## Not measured here

As §10: which part of the harness made a difference (that is `R-ABL-01`'s question); any other
role or a whole design; the model alone; whether the harness beats Claude Code given the same
standards and skills (the raw arm had none); and whether the harness helps a person who decides
queue items, since no decision was acted on.
