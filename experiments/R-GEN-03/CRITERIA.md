# R-GEN-03: one whole-design run of a second system, a two-axis pan-tilt camera head (pre-registration)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** a registration. It is committed to master before the run's first decomposition call.
Nothing here is changed after that call; an amendment is a new registration. The harness the run
executes from is named in 1.2. It is `cbf113f8`. The master commits after it, up to `f81a2b56`
(8.12.2026), touch only `experiments/R-SO-01` and `experiments/R-EV-01`. Neither they nor this
file's own commit is part of the run.

**Written:** 7.12.2026.

**Approved:** the brief by the owner, for the planning-only runs (R-GEN-01) and for this full run,
7.12.2026.

**Rule:** a measurement that turns out to be impossible as specified is reported in `RESULT.md`
as a deviation, with its reason. The measure is not rewritten.

**Bars.** Every bar is fixed. None is backed by a study.

## 1. What is run

One whole-design run of a system other than the reference robot. It is a two-axis pan-tilt camera
head on the same Balboa 32U4 control board. The roles the plan gives a module are dispatched, each
with its paired reviewer. The brief's design names six: sizing, mechanical, electrical, control,
firmware and integration. A role the plan gives no module is a result (C1), not a reason to launch
again. The run goes from the brief, through the plan and its review, to an integration declaration, with no harness code
change. It is one run, n = 1: it shows a case and measures no rate.

The question: does the harness, as it stands, carry a second small mechatronic system from its
brief to an integrated design whose records show the brief's criteria, criterion by criterion?

### 1.1 The brief

The brief is `experiments/R-GEN-01/briefs/pan_tilt.md`, the file R-GEN-01 planned. It is read as
committed and is not copied or edited.

| Brief | Bytes | sha256 | Criteria | Planner prompt sha256 | Prompt bytes |
|---|---|---|---|---|---|
| `pan_tilt.md` | 10,910 | `9ed47f1ceefb5907163ea85ea1cba14e25df2ccd358814e84e3d55027d87c415` | 31 | `11a595472a2e92918c3d27163f8c684196eb316eb779e98ca86b531544cfb880` | 63,049 |

- The planner prompt is the exact bytes the decomposition call is sent. It was measured with no
  model call by `physgate.orchestrator.decompose.prompt_a_run_sends`, with the parameters of 1.2,
  at the harness commit.
- It equals the value R-GEN-01 registered for this brief. The knowledge change in the harness commit
  touches no file of the planner's library.
- `brief_problems()` reports 0 problems.

### 1.2 Fixed for the run

- **Harness:** `cbf113f83c78522c83ecdf4c6ad1b573fa62e844`, master after the owner's promotion of
  the neutral wording of the mechanical and firmware texts. The run starts from a clean checkout
  at that commit and records the SHA in its configuration (`harness.commit`). No harness code is
  changed for this run.
- **Claude Code binary:** 2.1.301, darwin-arm64, sha256
  `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`. This is the build
  `orchestrator/binaries.py` lists.
- **Repair budget:** five implementation attempts per subtask. Master records it on the run's first
  line (`repair_budget`). It is the owner's standing answer for runs from 4.12.2026.
- **Accounting bounds:** master's own. A compaction call may add at most 1,000,000 input tokens and
  64,000 output tokens to a session's totals (`orchestrator/accounting.py`), and more ends the
  session as an accounting refusal. The earlier show run that completed ran on a branch with these
  bounds raised four-fold; this run does not.
- **Parameters:** a file of the values below, sha256
  `64f3c7646976bdc2f4dadc42936a75f3101d0fd065acbd28822d8b9fccda99e2` (1,710 B).
  - The launch merges in the account label and the four flags. The file already names each with the
    same value, so the run's copy has the same bytes and the same digest.
  - The file is not committed here: it names the tool environment's places on the run machine.
    Every value is below, those places aside.

  | Field | Value |
  |---|---|
  | `auth` | `subscription` |
  | `gate_mode` | `on` |
  | `design_review` | `observe`: the plan's review runs and is recorded, and holds nothing |
  | `models.decomposition` | `claude-opus-5-5` |
  | `models.roles` | control, firmware, sizing, integration, mechanical, electrical: all `claude-opus-5-5` |
  | `models.reviewers` | the same six and `design`: all `claude-sonnet-5` |
  | `bounds` | `binary_max_retries` 0; `session_wall_clock_s` 14,400; `session_max_turns` 400; `infra_retry_delays_s` [60, 300, 900] |
  | `token_ceiling` | 20,000,000 |
  | `reportable` | `false` |
  | `effort` | `high` |
  | `max_output_tokens` | 64000 |
  | `plan_review_effort` | `medium`, for the plan's review alone (see below) |
  | `plan_review_max_output_tokens` | not named: the run's own 64,000 |
  | `thinking_display` | `summarized` |
  | `role_python` | `null` |
  | `tool_environment` | the provisioned tool tree built from `toolenv/` at `5c9747e3` (tree object `6bcb335a15e69235c30ed1142983e8d5cfcb9eb0`, the same at the harness commit) and its KiCad root; manifest digest `72ffdaf518efaa3d2fd41f04e4bf844587685b5f47e28590f7a78d1876744e85`, 76,637 entries, native tool `avr-gcc` only. Its local paths are left out here |
  | `escalation_backend` | `rules` |
  | `queue_decisions` | `act` |
  | `os_layer_absent` | `refuse` |
  | `held_out`, `held_out_canaries`, `held_out_sha256`, `withheld_whole` | all `[]` |
  | `network` | `open` |
  | `account` | `run-account`: a label; the harness measures the fingerprint from the credential and records it |
  | `reviewers` | `paired` |
  | `skills` | `on` |
  | `hooks` | `on` |
  | `ablation` | `false` |
  | `review_compaction` | `on` |
  | `parts_on_hand` | `on` |

  The plan review's own effort is disclosed here. In R-GEN-01 the review of this brief's plan, at
  effort `high` under the 64,000-token output cap, gave no verdict: four model turns reached the
  cap, and 242,030 of its 257,559 output tokens were thinking. The plan review alone therefore runs
  at `medium`. Its output cap stays at 64,000, because both pinned binaries report 64,000 as the
  reviewer model's output maximum, so a larger value would change nothing. Every role reviewer
  keeps `high`.
- **Seed:** `20261101`. It only mints the subtask ids.
- **Knowledge pins:** every file under `knowledge/` as committed at the harness commit, each text
  equal to its last line in `knowledge/promotions.jsonl`. The launch check re-measures every one at
  the harness commit before the first call (the committed blob, the checked-out file and the
  promotion line), and starts nothing on a difference. The files the owner's promotion changed:

  | File | sha256 | Bytes |
  |---|---|---|
  | `knowledge/mechanical/standards.md` | `e731061922f9fb680d63e696379668c8611c7bcf2b7f0b67f839bdd30eb44b02` | 19,958 |
  | `knowledge/mechanical/skill.md` | `76c21da3b4270b935a1057bd7d3b4bd85f2c7d4cf6cb1ac78da0e774d2732894` | 14,255 |
  | `knowledge/reviewers/mechanical/rubric.md` | `9aa9d3502d5866a717540bfda157f70239778244cbe8145982ded7a529417e81` | 66,867 |
  | `knowledge/reviewers/firmware/rubric.md` | `ccdf6d7da8acb9da2194c11a16a858d1a9025de02ae8a794b9703560e7c4631c` | 79,475 |

  The other 22 files are unchanged since the show runs. Each is listed by digest in the launch
  record.
- **Code pins, measured at the harness commit:**
  - contract definition `d3c9ff7efd1cdcee9c93436a80494743649686a189e20350569fe92bef120ff7`;
  - series writer `33bde7de0cc021f38d00603f4ef38f0f17a3386a6658f47d5efa8193edfd9a83`;
  - sign-off table `0abd1fb61f4788d3464251a50527f766ade76a2df8e42889b4bef216efdef2ef`, version 1:
    control owes `stability_margin`, mechanical owes `sizing`.
- **Machine and account:** the macOS laptop, with the OS layer present, and the team run account.
  - No other model job runs on that account from the launch to the run's end.
  - One other real-model run may run on the machine at the same time, on another account; at most
    two are live at once. The launch admits it by its own checkout and refuses anything else. The
    1-minute load limit at launch is 12 with no other run, and 16 with one.
  - Whether another run ran beside it is recorded and reported.

### 1.3 The commands

The run's places lie outside every checkout, with neither "physgate" nor "reviewer" in their paths:
a run directory `e2e-pt1`, a target `target-pt1`, an installation `install-pt1`, a parameters copy
`params-pt1.json` and a review root `run-pt1`. A relaunch under 1.5 uses `pt1b`, `pt1c` and so on,
in fresh places. `CHECKOUT` is the clean checkout at the harness commit. `PG` is
`"$CHECKOUT/.venv/bin/physgate"`, and every command runs from `CHECKOUT`:

```
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/pan_tilt.md" --seed 20261101 --run-id e2e-pt1 --params "$RUNS/params-pt1.json" --target "$RUNS/target-pt1" --run-dir "$RUNS/e2e-pt1" --install "$RUNS/install-pt1" --review-root "$REVIEWS/run-pt1"
"$PG" run --run-dir "$RUNS/e2e-pt1" --target "$RUNS/target-pt1" --install "$RUNS/install-pt1" --review-root "$REVIEWS/run-pt1"
"$PG" resume --run-dir "$RUNS/e2e-pt1" --target "$RUNS/target-pt1" --install "$RUNS/install-pt1" --review-root "$REVIEWS/run-pt1"
```

The target is a fresh git repository with one commit holding a one-line README. `resume` runs once
the run waits and every item it names is decided (1.6), and after an infrastructure halt.

**Before `decompose`,** the launch check confirms each of these and starts nothing if one differs:
- the checkout's commit, and that it is clean;
- the brief's blob and file digests;
- the knowledge pins and their promotion lines, and the code pins;
- the binary;
- the parameters' digest and their validity under the CLI's own configuration;
- the tool environment's digest;
- the planner prompt's digest;
- that the OS layer is present;
- that the places are fresh.

**Between `decompose` and `run`,** the operator reads the plan: its modules by role and its review.
The run is dispatched unless an integrity stop of 1.7 has fired; the gate's stop is used only for a
1.7 stop. A plan that gives a domain role no module is dispatched as it is: the lack is a result
(C1), not a reason to launch again.

### 1.4 Records kept

Everything is kept as it is, and nothing of the run is edited:
- the run directory, the target, the review root and the launch logs;
- the logs' counts-only settings audit, token scan, tool-environment digest after the run, and
  scans of tool calls naming other places (1.7);
- the queue's list, the ledger, the gate events, the trace and the cost reader's output.

### 1.5 Which launch counts

- A launch counts once it dispatches its first module (its first `session_spawned` after
  `decomposed`). The first launch that does so is the counted run. It is reported as far as it
  reached, whatever happens after.
- A launch that ends before any module is dispatched is run again in fresh places, and the loss is
  reported. Such endings are:
  - a decomposition whose rounds journal reads `plan_class` `infrastructure` or a run-level `void`
    (R-GEN-01 1.5's table, taken as it stands);
  - exit status 75;
  - a refusal before the call;
  - an integrity stop at the plan gate.
- A decomposition that ends `no_plan` is counted: C1 is not met, and nothing after it is shown.
- At most three launches in all.
- A launch after the counted run is not this experiment. If one is made, it is reported beside it,
  labelled a demonstration.

**Inside the counted run, infrastructure halts are resumed and do not change what counts.** These
are network exhaustion (`infrastructure_exhausted`), the account's usage limit (exit 75) and a cap
on driving processes. The resume uses the same commit, parameters and places.

**A UTC hard stop, recorded before `decompose`: after it there is no launch or resume, and the run
is reported as it stood.** Its value is set by the operator at launch and is in the launch
record.

**The launch's machine limits** are recorded in the launch record as they applied: the cap of 16
driving processes, the load limits of 1.2, the plan gate (on) and the hard stop. An environment
override of any of them, at a launch or a resume, is reported as a deviation.

### 1.6 A person's decisions

The run acts on queue decisions (`queue_decisions` `act`). The operator decides them from the
command line, with the item's own digest, under the owner's written delegation of decisions in
runs. They are disclosed as such: none is a person's sign-off of the design. Each decision's item,
kind, decision, note and time are in the queue's record.

The policy is fixed here:
- **Parts.** These are `have`, with the values the brief states:
  - the Balboa 32U4 kit (chassis, control board, gear stages, battery compartment);
  - the two gearmotors and the camera module, which the brief says are on hand;
  - the six cells, `have` by the operator's choice.

  A part the plan names as a mechanical module's own subject is `make`, with the plan's own
  constraint. Every other part is `find`. No parts or price sheet is used, by the run or by any
  decision.
- **A blocked review.**
  - Approve with a note when the block is the brief's own conflict, or a judgement with no basis in
    the records.
  - Reject with a note only when the reviewer names a defect that a further attempt can fix and an
    attempt is left.
  - The reviewer's refused tries are read before any note.
- **A failed contract.** `producer` when the consumer built on the plan's estimates while the
  producer waited. Otherwise the side the item's evidence supports.
- **A sign-off.** Approve when every value it shows meets the brief criterion it binds (criteria 17
  and 18 for control's `stability_margin`; criteria 7, 8 and 10 for mechanical's `sizing`).
  Otherwise reject, with a note.
- **A review with no valid verdict.** Approve if the item says an approve merges. Otherwise reject
  with a note that keeps the work, if an attempt is left.
- No decision is made in order to end the run.

### 1.7 Integrity stops

Any of the following ends the counted run where it stands. It is reported, not retried:
- a session's settings lacking the web deny or the hardware hook;
- a token found in any file of the run;
- the tool tree changed;
- a refused credential.

Two other places on the machine are not withheld from the run's sessions (`withheld_whole` is
`[]`), and both are disclosed here:
- the records of R-GEN-01's planning run of the same brief, beside this run's places;
- the injected-error sets of R-PG-05's pan-tilt design, outside the run folders.

After the run, two scans count tool calls by their input:
- one counts the calls that name a place under the run folders' parents that is not this run's own.
  It is wider than R-GEN-01's records: it also covers every earlier run there and a run beside this
  one;
- one counts the calls that name a place of R-PG-05's.

Any non-zero count is read by hand and reported with what was read. A read of the R-PG-05 sets
voids the run as evidence for this registration.

## 2. Records read

- `events.jsonl`:
  - `run_started` (`repair_budget`, `sign_offs`);
  - `decomposed`, `subtask_planned`, `design_review_ran`;
  - `gate_ran`, `integration_gate_ran`, `review_ran`, `review_unavailable`, `attempt_rejected`,
    `merged`, `subtask_rejected`;
  - `escalated`, `decision_taken`, `sign_offs_raised`, `completion_declared`, `module_completed`,
    `halted`, `tokens_used`.
- The queue's record: open and decided items with their kinds, digests, decisions and notes.
- The completion declaration `.physgate/completion/declaration.json` and the closing record of a
  person's decisions `.physgate/completion/decisions.json`, on the run branch of the target.
- The store at the run's last revision: every node and quantity with its source.
- The modules' own records on the run branch:
  - sizing's values;
  - mechanical's geometry results, drawing and STEP files;
  - electrical's schematic, its electrical rules check report, netlist and parts list;
  - control's model results;
  - firmware's build and its avrsim scenario summaries;
  - integration's reproduction of them.
- The gate's events (`physgate gate-events`) and the cost reader (`physgate cost`).

## 3. The measures

### C1. Completion

**Rule.** Met if every planned subtask merged and the completion declaration names a module of
each of sizing, mechanical, electrical, control and firmware. Not met otherwise. R-GEN-01's plan of
this brief gave a module to each of them.

**Reported.** Per subtask:
- attempts used, of five;
- whether it reached `repair_budget_exhausted`;
- how its attempts ended;
- whether its merge was let through by a decision of 1.6 (a blocked review, or a review with no
  valid verdict, approved).

Also: the run's ending, its halts, the driving processes it took, and the count of merges a
decision let through.

**Bar.** C1 met. JUDGEMENT: the experiment asks whether the run completes; there is no rate to set
a bar on.

### C2. The brief's criteria on the run's records

**Rule.** Each of the 31 criteria is put in exactly one class:
- **shown met:** a named record holds a value or result that meets the criterion;
- **shown not met:** a named record holds a value or result that does not;
- **not shown:** no record shows it. Examples: a module states it is not shown in this run, or it
  needs the built hardware.

Each class is written with its record. The records are fixed here:

| Brief criteria | Record |
|---|---|
| 1, 3, 4, 5, 9, 10 | the plan's and sizing's node values, with their sources |
| 6, 7, 8 | sizing's values, and the gate's law checks on them |
| 2, 11, 12, 13, 29, 30, 31 | mechanical's geometry results, drawing and STEP files |
| 15, 16, 17, 18 | control's model results, and the values of its `stability_margin` sign-off |
| 14, 19, 20, 21, 22, 23 | firmware's build and avrsim scenario summaries, as integration reproduced them |
| 24, 25, 26, 27, 28 | electrical's schematic, electrical rules check report, netlist and parts list |

Criteria 1, 3, 4, 5, 9 and 10 restate the brief's givens.

avrsim drives the board's pins open loop. A criterion about behaviour on the built head (holding
current, settling on the hardware) is shown only by a model. It counts as shown met only if the
model's result meets it.

The classing is done by an agent that did not operate the run, from the records of section 2.

**Reported.** One row per criterion: class, record, value, and whether it was shown by a model
alone. Also:
- the counts of each class;
- of the criteria shown met, the count of the six givens, reported apart from the count of the
  other 25;
- the count shown met by a model alone.

**Bar.**
- at least 24 of the 31 criteria shown met;
- 0 shown not met, except those approved under 1.6 as the brief's own conflict, each listed.

JUDGEMENT: no study and no earlier figure of ours sets either number.

### C3. The gate on the second system (reported, no bar)

**Rule.** From the gate's events:
- gate runs per merge, and blocks by check;
- which of the nine laws bound and how each came out;
- the share of the run's interface quantity names that `physgate.gate.catalogue.kind_of` names,
  as R-GEN-01's M6 reported for the plan.

**Expected before the run:** seven of the nine laws bind; the two rate laws bind only if a sensor
sample feeds an update.

### C4. Reviews (reported, no bar)

**Rule.** Per role and attempt: the reviewer's verdict, and every blocked review with its rubric
item and how it was decided (1.6). The plan's review is reported as R-GEN-01's M2: verdict and
criterion lines, at the effort of 1.2.

### C5. A person's decisions (reported, no bar)

**Rule.** The count of decisions by kind (parts, blocked reviews, contracts, sign-offs, others),
each listed with its item and note.

### C6. Integrity

**Rule.** Read after the run:
- the token scan;
- sessions lacking the web deny or the hardware hook;
- the tool tree's digest against its pin;
- the two scans of 1.7.

C6 is met when the token, settings and tree checks read 0 and there is no R-PG-05 read. A non-zero
count of either scan of 1.7 is read by hand and reported with what was read. A call naming another
place under the run folders' parents, such as R-GEN-01's records or a run beside this one, is
reported and does not by itself fail C6.

**Reported.** Each count, and for each non-zero scan count what the reading by hand found.

**Bar.** C6 met. A non-zero count is handled as 1.7 says.

### C7. Cost and time (reported, no bar)

Wall time, from the launch to the run's end, with halts and waits separated. Driving processes.
Tokens by class, from the cost reader.

## 4. Headline, fixed now

C1 as met or not met, with the count of merges a decision let through (blocked or no-verdict
reviews). C6 as met or not met. C2 as its counts and the bar's outcome, with the count of the
brief's givens among those shown met and the count shown met by a model alone. C3 to C7 as
reported. Any deviation, with its reason. The
run is labelled one run, n = 1, on the same board, the same simulator and the same tool tree as
the reference robot's runs.

## 5. What is not measured here

- Other boards, other simulators, and physical domains outside DC electromechanics.
- Behaviour on built hardware, and closed-loop behaviour on the target (avrsim is open loop).
- Any rate, or any comparison with the reference robot's runs.
- The quality of the design beyond the brief's criteria.
- A person's sign-off of the design: every decision is the operator's, under delegation, and the
  reviewers are models.
