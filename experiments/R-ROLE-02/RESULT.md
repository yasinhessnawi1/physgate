# R-ROLE-02: result

> Git-tracked and public. Counts, rates, times and digests only. No validation or held-out task,
> id or digest of an id appears here, and none was read to write it.

**Status:** result, 17.12.2026. Read against `CRITERIA.md` as frozen (#331, `811213ff`) and its
dated fill `fills/17.12.2026-slots.json`. Nothing there is changed.

**Run commit (RUN_SHA):** `a67afe37f05b5f1282f755bb712908ef68520607`, the head of `run/r-role-02`.
Every counted trial ran at it, and the analysis ran from a checkout at it.

**Account:** one account for all three slots, `7de695ef` (the fill's prefix). The fill states
that it served the operator's one session beside the slots, which ran no agent and no workflow on
it. The sources of this result do not show that.

**Pins, as each raw call's record states them on every slot:** model `claude-opus-5-5`, client
`2.1.301`, effort high, `max_output_tokens` 64,000, harness commit RUN_SHA and clean. The raw
session's bounds are 2,400 turns and 86,400 s: a role session's bounds of §2.3 (400 turns,
14,400 s) times the repair budget 6, as the raw arm's code at RUN_SHA sets them
(`per_role/arms/raw.py`, `raw_bounds`). The pin set's digest differs by slot, as each machine's
tool environment is measured on it.

---

## The registered result, as the records were left: No verdict

The registered analysis (`scripts/experiment/r_role_02/analyse_r_role_02.py` at RUN_SHA, sha256
`fc42cde35fca7614aeb2648036bda7b1aad8bc0f9bcf563fc8fe419ca20709ae`, checked) was run unmodified
over the three slots' records. It exited 1 and printed one line
(`R-ROLE-02-analysis-literal.out`):

```
{"no_verdict": "no task holds a counted trial of all three arms", "refused_because": "no_task_complete"}
```

So N is 0, and by §5.3 both primaries read **No verdict**. In the criteria's own words for a
measurement that turned out impossible as specified: **no verdict: impossible as specified**.

The cause is in the round driver at RUN_SHA. A round writes its two records files,
`round/visible.trials.jsonl` and `round/ablation.skills_off.trials.jsonl`, only at its end, once
every place is assembled (`harness_round.py`, `_outputs`; a call that assembles one place while
places are left returns `trial_assembled` before it). Each slot ran its round place by place, and the last launch (§6) ended
every slot with places left. So neither file existed on any slot, and the script read both as
empty. The raw records (`raw/*/trials.jsonl`) did exist. This is a measurement that was
impossible as specified: §5.2 names files that a stopped round does not write.

## The figures under the owner's two decisions (deviations, not the registered verdict)

The owner decided, on 17.12.2026, after the literal result above (the order is under
Deviation 1):

1. **The gather step.** A script writes each stopped round's two records files from the round's
   own ledger, with the round's own record writer. Then the registered analysis runs on them
   unmodified. This changes §5.2's inputs. It is Deviation 1 below.
2. **The late place counted.** One place began its first call 11 s after the last launch, as the
   frozen slot code allows and §6's text does not. The owner counted it. It is Deviation 2 below.

Every figure in this section and the next is under both decisions. Source:
`R-ROLE-02-analysis.md`, the registered script's output over the gathered records, exit 0.

**N = 5 of 40.**

| Contrast | Difference | Task-cluster bootstrap 95 % | Reading (§5.3) |
|---|---|---|---|
| harness minus bare Claude Code (raw), `paired:control_visible:harness-raw` | +0.0 points | [-60.0, +60.0] | **not resolved** |
| harness minus skills off, `paired:control_visible:harness-skills_off` | +0.0 points | [-60.0, +60.0] | **not resolved** |

Both intervals hold 0, so both read "not resolved". Neither is supported and neither is
reversed. Harness trials over N that ended blocked for a person: **0 of 5**.

Bootstrap as §5.2 fixes it: one group, the per-task differences in the order of the tasks' id
digests, 10,000 draws, seed `20261124`.

### The five tasks

Each task's three arms ran on one slot, as §3.3 says. Outcomes as the records give them.

| Task | Slice | Harness | Raw | Skills off |
|---|---|---|---|---|
| `b9.hvac_damper_pi` | 0/3 | fail | fail | fail |
| `b6.prop_thirdorder_accuracy_robustness` | 1/3 | fail | pass | pass |
| `b6.prop_thirdorder_robustness_accuracy` (the late place) | 1/3 | fail | fail | fail |
| `b6.prop_integrator_resonant_damping_robustness` | 2/3 | pass | fail | fail |
| `b11.lead_unstable_stability_speed` | 2/3 | pass | pass | pass |

Per-task differences, harness minus raw: 0, -1, 0, +1, 0. Harness minus skills off: the same.
Both means are 0.

The late task failed in all three arms, so its difference is 0 in both contrasts. With it left
out, both point differences are still 0, over 4 tasks. No interval was computed for that reading,
and it is not registered.

## Secondaries (§5.4, never a verdict)

Per arm over N, as the registered script printed them:

| Arm | Passed (Wilson 95 %) | Fail | Unscored | Reviews | Blocked | Tokens | USD (list price estimate) | Wall clock |
|---|---|---|---|---|---|---|---|---|
| Harness | 2/5, [11.8, 76.9] % | 3 | 0 | 9 | 0 | 19,857,744 | 27.27 | 2.16 h |
| Raw | 2/5, [11.8, 76.9] % | 3 | 0 | 0 | 0 | 2,118,647 | 1.84 | 0.28 h |
| Skills off | 2/5, [11.8, 76.9] % | 3 | 0 | 15 | 0 | 33,400,140 | 42.53 | 4.03 h |

No USD figure is a lower bound.

- **Without trials blocked for a person:** no harness trial ended blocked, so 0 tasks are left out.
  Both differences again: +0.0 points [-60.0, +60.0] over 5 tasks.
- **Tasks left out of N, by cause and arm:** 35 in each arm, as `missing`. None of the 35 had a
  place begun. The cause of each is the last launch: each slot reached 12:00Z with places left.
- **The short tasks (§3.2 item 1).** None of the four (`b1.boiler_pole`, `b1.crane_boom`,
  `b1.pitch_pi`, `b1.valve_pi_band`) ran. Each has no record in any arm. N holds no short task, so
  both contrasts over the tasks that are not short are the primaries above: +0.0 points
  [-60.0, +60.0] each, over the same 5 tasks.
- **Cost of the process.** At the same pass count (2 of 5 in each arm), the harness used about 9.4
  times the raw arm's tokens and about 15 times its list-price estimate. The skills-off arm used
  about 1.7 times the harness's tokens. One skills-off trial (`b9.hvac_damper_pi`, 13,955,707
  tokens, 6,700 s, 5 reviews all failed) is 42 % of that arm's tokens.

Beside the registered output, these are sums over the published records, not printed by the
registered script:

- **Gate and reviews.** Harness: 117 gate checks, 0 artefacts caught; 9 reviews, 4 failed, 0
  blocked. Skills off: 156 gate checks, 0 artefacts caught; 15 reviews, 11 failed, 0 blocked. On
  these control tasks the gate checks units and magnitudes, not control performance.
- **Per machine.** Each figure is a sum of the trials' own `wall_clock_s` and tokens.

  | Machine | Slices | Trials | Wall clock | Tokens |
  |---|---|---|---|---|
  | Second rented server | 0/3, 1/3 | 9 (3 tasks) | 4.75 h | 38,912,340 |
  | The Windows PC's Linux | 2/3 | 6 (2 tasks) | 1.71 h | 16,464,191 |

  Per slice: 0/3, 3 trials, 2.49 h, 17,991,325 tokens; 1/3, 6 trials, 2.26 h, 20,921,015
  tokens; 2/3, 6 trials, 1.71 h, 16,464,191 tokens.

## The owner's reading (§3.2 item 2)

The draw `random.Random(20261216).sample(sorted ids, 8)` gave, recomputed here from the design's
40 ids: `b10.cruise_control_pi`, `b12.lag_speed_damping`, `b12.resonant_speed_gainmargin`,
`b7.boiler_invresp`, `b7.hx_bypass_valve`, `b7.radiant_floor_stab`, `b7.vav_damper_pm`,
`b9.hvac_damper_pi`. The owner read them on 17.12.2026, before the launch and before any outcome
existed. His words: "done, i read these ones and approved". He named no task to leave out. None of
the four short tasks is among the eight. One of the eight, `b9.hvac_damper_pi`, is in N.

## The runs

**Slices and machines (§3.3, §7).** Three slices of the registered order, one round each. Slices
0/3 and 1/3 ran on the second rented server, two slots. Slice 2/3 ran on the Windows PC's Linux,
one slot. Each slot was a fresh user with its own copy of the store, as §3.3 fixes.

**Times, from each slot's ledger (UTC, 17.12.2026):**

| Slice | Places in slice | Started | Places assembled | Tasks complete | Stopped |
|---|---|---|---|---|---|
| 0/3 | 28 | 09:41:07Z | 2 | 1 | 12:28:25Z |
| 1/3 | 26 | 09:46:33Z | 4 | 2 | 12:39:00Z |
| 2/3 | 26 | 09:46:43Z, again 09:51:00Z | 4 | 2 | 12:12:39Z |

Each slot's ledger ends with `last_launch_reached` and `stopped` because `last_launch`, with the
words "no place starts after the last launch". That is the registered end of a slot (§3.3, §6).

**The stops.**

- No usage-limit wait: every harness-round call line records `usage_limit` 0 (a raw call line has
  no such field), and the ledgers hold no wait line.
- No refusal, and no wait for a person. Every call exited 0.
- No excluded run, and no run once more (`--rerun-of`).
- No deferred raw round was owed. Every harness trial gave a figure (`no_figure` 0), so every raw
  trial ran right after its harness trial.
- The hard stop (18.12.2026 04:00Z) was not reached.
- Two in-line raw calls ran after 12:00Z: slice 0/3's place 1, 12:14:43Z to 12:28:25Z, and
  slice 1/3's place 3, 12:37:51Z to 12:39:00Z. Each belongs to its place, whose harness call began
  before it (§3.3: the raw trial runs right after the harness trial).

## Deviations

### 1. The gather step (the owner's decision)

- **What it is.** `scripts/experiment/r_role_02/gather_stopped_round.py`, sha256
  `5aa53708b23aa00cc29e7f1b6759891e62a90c6d800170c1138afe8983bf3cd1`. It reads a stopped round's
  ledger and writes the round's two records files with the round driver's own record writer. It
  prints only each file's digest and line count.
- **How it ran.** Once on each slot, as that slot's user, with the slot's evaluation environment.
  No value was printed. Its six outputs are published here byte for byte. The first 8 hex of
  each sha256 below equal the digest the operator recorded from the script's line on its slot.

  | Slice | `visible.trials.jsonl` | `ablation.skills_off.trials.jsonl` |
  |---|---|---|
  | 0/3 | 1 line, `9ca42439…` | 1 line, `95febef8…` |
  | 1/3 | 2 lines, `3b42ce43…` | 2 lines, `97c2fdd9…` |
  | 2/3 | 2 lines, `b39ddc4f…` | 2 lines, `d7fb8512…` |

- **When.** By the laptop's clock: the literal analysis output is timed 12:47:33Z. The gather
  script was committed as `4ac5b400`, committer time 12:57:33Z. The gathered files reached the
  analysis at 12:58:23Z to 12:58:39Z. The analysis output is timed 12:58:58Z. By the code host's
  clock, the script was merged to `master` as `d41be81d` (#332) at 13:53:26Z, with the same bytes.
  So the script was committed before its output was used, by the laptop's clock and by under a
  minute, and it was merged after the analysis ran.
- **The order of the decision.** That the owner decided both points before anyone saw an outcome
  is the operator's statement. No committed clock shows it.
- **What it changes.** §5.2 reads the round's own files. Those files do not exist for a stopped
  round at RUN_SHA. The gather writes them after the stop, from the same ledger the round would
  have used. The registered script and its digest are unchanged.

### 2. The late place in slice 1/3 (the owner's decision)

- Slice 1/3's place 2 (skills off, `b6.prop_thirdorder_robustness_accuracy`) began at 11:08:30Z
  and was assembled at 12:00:11Z. Its place 3 (the same task's harness trial) began its first call
  at **12:00:11Z**, 11 s after the last launch of 12:00:00Z.
- §6 says no place starts its first call after the last launch. The slot code at RUN_SHA
  (`r_role_02_slot.py`, `harness_place`) holds a unit's second place once its first has begun, so
  that no task is left with one arm. The two frozen texts disagree on this one place.
- The owner counted it. Its harness trial and its raw trial are in N. All three arms of the task
  failed, so it adds 0 to both differences (above).
- No other place began after 12:00:00Z. Slice 0/3's place 1 began at 11:41:12Z. Every place of
  slice 2/3 began before 11:43Z.

### 3. The PC slot's machine stop and relaunch

- Slice 2/3 started at 09:46:43Z. Its Linux shut down seconds later, and the slot's call died
  with it. The cause: the PC's task that keeps its Linux running was not running. It was started,
  and the cause was removed.
- The slot was started again at 09:51:00Z (its ledger's second start line) by the slot's operator
  kit, a shell script outside this repository. The kit's launch check had refused the slot's own round folder as readable run
  material, a folder every slot holds after its first trial. A `relaunch` case was added to the
  kit: only for a slot whose ledger already holds a start line, it runs the same check and reads
  that slot's own folder as its own. Nothing else is let through. The check passed.
- **The killed draw.** The ledger and the round's trial record show that the killed call was
  place 0, the harness trial of `b6.prop_integrator_resonant_damping_robustness`. The round driver
  at RUN_SHA recorded its first draw as `superseded` (1 in the round's record) and ran one fresh
  draw, attempt 2, with the same seed (1). The killed draw assembled nothing and gave no outcome.
  This is the round driver's own rule for a trial the machine ended. It was not run again to get
  another answer. The counted harness record of that task is attempt 2, and it passed.
- §6 says a slot stopped by such a cause goes on from its ledger once the cause is removed. That
  is what happened. The kit change is reported because the kit is not part of RUN_SHA.

## Records, digests and what is published (§9)

Published beside this file, each copied byte for byte. `SHA256SUMS` lists every one, and
`shasum -a 256 -c SHA256SUMS` passes.

| File | sha256 |
|---|---|
| `R-ROLE-02-analysis-literal.out` (the registered script, before the gather) | `b556e8fc96ea510ec730d0111ed303d8242435063c1d7840349e67649dd990df` |
| `R-ROLE-02-analysis.md` (the registered script, after the gather) | `07a106a8268d6d14805ad5109ee405eab9241cd46d619b8601479d19d0cfd185` |
| `design.visible.json` (the visible design, §3.3) | `d4668c4ac87a627b3298effc5dfdd7c8c49ca1faa36ea88310805e41243816c3` |
| `records/part-K-of-3/round/visible.trials.jsonl` | in `SHA256SUMS` |
| `records/part-K-of-3/round/ablation.skills_off.trials.jsonl` | in `SHA256SUMS` |
| `records/part-K-of-3/raw/<place>/trials.jsonl` | in `SHA256SUMS` |

- The design's sha256 equals the one §3.1 registers.
- `records/` holds, per slice, the gathered records of the three arms in the layout the
  registered script reads: 11 files. The trial records carry no path, user name or host, so none
  was changed.
- The slots' ledgers, round records and raw rounds' ledgers are **not** published. They carry
  local paths, user names, process ids and a credential prefix longer than §9 allows. Their facts
  used here are stated in the text.
- **The analysis reproduces from what is published.** The registered script at RUN_SHA, run on
  `design.visible.json` and the three `records/part-K-of-3` folders, prints `R-ROLE-02-analysis.md`
  byte for byte (sha256 `07a106a8…`, checked 17.12.2026).
- The visible tier (40 tasks, tier digest `e4cddf780fb20532766c4b492cdafa691c061d425622fc1cf8e44d439c5e703d`,
  §3.1) is published in `visible-tier/` beside this file, copied from the tier store for
  publication, as §9 says.
- The shakedown's proof is the fill's line: "PROOF: SHOWN: skills off is real (at
  a67afe37f05b5f1282f755bb712908ef68520607)".
- Nothing of the validation or held-out tier is published, and none was opened.

## Threats to validity

- **N = 5 is far too small.** At N = 5 a bootstrap end can only fall on a multiple of 20 points.
  The intervals span [-60, +60] points. This study cannot tell a large effect from none, in
  either contrast. "Not resolved" here says almost nothing.
- **One trial per task.** Each per-task difference is 0, 1 or -1. The variance across trials of
  one task is not measured.
- **The five tasks are not spread.** Three of the five are from one family (`b6`). They are the
  first units of each slice's registered order, so the draw is the registered shuffle's, but five
  units cover few of the forty tasks' kinds.
- **Two deviations from §5.2 and §6.** Both are the owner's decisions, named above. The late place
  adds 0 to both differences. The gather step is a further script between the round and the
  analysis. Its output digests equal what it printed on each slot, and the analysis reproduces
  from the published files.
- **One counted harness record is a second draw** (Deviation 3). It passed.
- **Machines differ.** The server ran two slots at once, the PC one. Each task's three arms ran on
  one machine, so the paired differences hold the machine constant. Wall clocks are not comparable
  across machines.
- **The limits differ from R-ROLE-01's** (repair budget 6, raised session bounds, the review repair
  resume). These figures are not R-ROLE-01's and are not pooled with them.

## A plain reading, for a reader outside the project (not a verdict)

> This section is not part of the registered result. It restates the figures above in plain
> words, and says nothing they do not.

- As registered, the study gave no verdict. The rounds were stopped at the last launch before
  they wrote the files the analysis reads.
- With the owner's two decisions, five tasks of forty completed in all three arms. The harness,
  plain Claude Code and the harness with its skill off each passed 2 of 5. The differences are 0,
  and their intervals run from -60 to +60 points. Five tasks cannot show a difference either way.
- The harness used about 9 times plain Claude Code's tokens for the same 2 passes. With its skill
  off it used about 1.7 times more again.
- The physics gate caught nothing in 273 checks. No review was blocked.

## Not measured here

The 35 tasks that never started; any difference small enough to need more than five tasks; the
variance across trials; any role but control; the validation and held-out tiers, which stay sealed
for later work.
