# R-GEN-02: planning-only runs on five briefs, the plan review bounded on its own (pre-registration)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** a registration from the commit that adds this file. That commit is made before the
first planning run, and it is also the harness commit every run executes from. Nothing here is
changed after the first run. An amendment is a new registration.

**Written:** 7.12.2026 (draft); revised 13.12.2026 (the lever, the machine and the account).

**Approved:** by the owner on 13.12.2026, who read this text and said "freeze"; on the same day he
approved running it on a rented server (1.2). Two values are filled in a dated fill after this
commit and before the first run: the effort precondition and the account's token prefix (both
1.2).

**Rule:** a measurement that turns out to be impossible as specified is reported in `RESULT.md`
as a deviation, with its reason. The measure is not rewritten.

## 0. Why this registration exists, and what it changes

R-GEN-01 ran `physgate decompose` once on each of five briefs (result at `123318f2`). M1 was met
on 5 of 5. M2 was not met: 1 of 5 briefs met it. Three reviews gave a fail verdict, and one gave no
verdict at all:

- `linear_stage`, `winch` and `out_of_class` failed on defects of the plan that the design rubric
  names: firmware's simulator criteria name no scenario and no quantity read; a quantity crosses
  into mechanical's criteria from no interface node; a node's consumers leave out a module that
  reads it. `linear_stage` also has two criterion lines `unmet`, where the plan tests three
  sampled speeds of a range.
- `pan_tilt` is "not shown". The plan's review thought through four model turns that each stopped
  at the 64,000-token output cap. The binary resumed the session after each of the first three.
  After the fourth it ended with no verdict (cause `no_verdict`).
- The cap was also reached by one turn in the `linear_stage` and `winch` reviews, which the
  binary's resume then finished. So 3 of the 5 reviews reached it.

A fail verdict is reported as found. It is never retried; that would be choosing results. This
registration makes one chosen change: the plan review's own effort, `medium` in place of the run's
`high` (section 1.2). Its output limit stays the run's 64,000. Three further things differ from
R-GEN-01, not by choice of lever, and are disclosed in 1.2: the machine (a rented Linux server, not
the macOS laptop), the Claude Code binary's platform (the same version, built for linux-x64), and
the account the runs draw on. Everything else is held to R-GEN-01's values.

**What the change can and cannot address, stated before any run:**

- It is aimed at `pan_tilt`'s lost verdict, and at the cap the other two reviews reached. A lower
  effort bounds the review's thinking, so that a turn fits under the 64,000 cap.
- It changes the instrument M2 reads. A review at `medium` is not comparable in depth with
  R-GEN-01's review at `high`: it may read a plan less deeply, and so pass plans that a `high`
  review would fail. A gain in M2 may therefore come from the reviewer rather than the plan. This
  is a limitation of the registration, stated before any run.
- It changes nothing the planner is given: not its prompt, its library, its model, its effort or
  its own output limit (64,000, as R-GEN-01). It also leaves the design rubric unchanged. The three
  fail verdicts of R-GEN-01 rest on what the plans say, and nothing here touches what the plans say.
- **The expectation, written before the first run: M2 is likely not met again**, for the same
  kinds of reasons. This is held less firmly than it would be under a `high` review: it assumes a
  `medium` review still finds those defects, which is not known. A plan is drawn afresh on every
  run, so a brief that failed may pass by chance,
  and one that passed may fail. Neither would be evidence about this change. More passes than in
  R-GEN-01 would not be evidence that the plans improved either, since the `medium` review may read
  less deeply. What this registration can show is whether the plan review now reaches a verdict on
  every brief (M7). It also shows what that verdict is for `pan_tilt`, which R-GEN-01 could not.

## 1. What is run

One `physgate decompose` per brief, each into a fresh run directory, and no `physgate run` after
it, as in R-GEN-01. `decompose` ends after the plan and the plan's review.

| Brief | System | Inside the gate's vocabulary (DC electromechanics)? |
|---|---|---|
| `pan_tilt.md` | two-axis pan-tilt camera head on the Balboa 32U4 board | yes |
| `linear_stage.md` | one-axis camera slider on the same board | yes, but the screw's or belt's lead and the carriage's thrust have no catalogue name |
| `winch.md` | switch-operated hoist, no microcontroller | yes |
| `gripper.md` | one-motor two-jaw gripper on the same board | yes, grip force by the `_force` suffix only |
| `out_of_class.md` | air supply holding a chamber at a set pressure | no: pressure, volume, flow and leak rate have no catalogue name and no suffix |

### 1.1 The briefs

The five briefs are R-GEN-01's, read where R-GEN-01 committed them:
`experiments/R-GEN-01/briefs/<name>.md`. They are read at this registration's harness commit and
not copied: nothing under R-GEN-01 is edited, and the digests below pin the bytes.

The planner prompt is the exact bytes the decomposition call is sent. It is measured with no
model call by the harness's own `physgate.orchestrator.decompose.prompt_a_run_sends`, with the
parameters of 1.2. None of its inputs differs from R-GEN-01's: the briefs, the planner's library,
the law table, the roles, `parts_on_hand`, `skills` and `token_ceiling` are the same, and the code
that builds the prompt is unchanged since R-GEN-01's harness commit. So the digests are expected to
equal R-GEN-01's.

| Brief | Bytes | sha256 | Planner prompt sha256 | Prompt bytes |
|---|---|---|---|---|
| `pan_tilt.md` | 10,910 | `9ed47f1ceefb5907163ea85ea1cba14e25df2ccd358814e84e3d55027d87c415` | `11a595472a2e92918c3d27163f8c684196eb316eb779e98ca86b531544cfb880` | 63,049 |
| `linear_stage.md` | 6,957 | `b2fb491794436261290a64e6c9c88f2217e849570d9deff2b5b9ff7096d081c0` | `f672c50d4e20642f2fbb5ea53af560cd545658ef557165dc83d358ade2d3408f` | 59,096 |
| `winch.md` | 6,948 | `65a88d3c972934fbdf5e39fc0ba4080c19afc81521803046ed49468d37921659` | `3374f95a7bb36b852f22f0d1de8b3be6a3e4d0d7235ad88b8ed924be635568b3` | 59,087 |
| `gripper.md` | 6,073 | `fc3c2f2e06443e9b859b431ad7c4158e4c166bc2f1340c0f5485a13f51b9e9d8` | `f927023577a136da6eba6dedcd9ef8a71cd9949e8a09d5db6ecdaf4835c74fba` | 58,212 |
| `out_of_class.md` | 5,699 | `2797bdbc91b5caa2e54f4cececd1f8952c08e457088e787ee8a72f7ee85c9886` | `7d93ddcef2efee37ec4959beb000746609dce1c848ed2ac8af6086167bd2c0d4` | 57,838 |

The prompt digests were re-measured on 13.12.2026 at master `1f05e4eb`, on the run machine (1.2),
with the parameters of 1.2: all five equal R-GEN-01's, byte for byte, at the sizes above. The launch check re-measures each
digest at the harness commit before every call and starts nothing on a difference.
`brief_problems()` reports 0 problems for each brief.

### 1.2 Fixed for every run

- **Harness:** the commit that adds this file, from a clean checkout at it. Each run records the
  SHA in its configuration (`harness.commit`).
- **What differs from R-GEN-01's harness** (`f2e949c5`), on the path a planning-only run takes:
  - the run configuration gains two optional fields for the plan review alone,
    `plan_review_effort` and `plan_review_max_output_tokens`. The design reviewer runs at them
    where a run names them, and at the run's own `effort` and `max_output_tokens` where it does
    not. A field left at its default is absent from the recorded configuration
    (`orchestrator/run_config.py`, `orchestrator/cli.py`, `reviewers/claude.py`,
    `concepts/settings.py`);
  - the knowledge tree differs, in role texts that no planning-only session loads: the mechanical
    standards and skill, and the mechanical and firmware review rubrics. They now name the system
    generically. The five files a planning-only run reads (below) are byte for byte R-GEN-01's;
  - other changes on master since `f2e949c5` (firmware build files, the desktop app's design
    files, evaluation scripts) lie off the `decompose` path.
- **Claude Code binary:** 2.1.301, linux-x64, sha256
  `bc1aad9982c7b59c7d889ff92595d61cf46e0a6eae074cb551d932a989bcd222`, measured on the run server
  on 13.12.2026. It is the build `orchestrator/binaries.py` lists for that platform. R-GEN-01 ran the same
  version built for darwin-arm64 (sha256
  `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`) on the macOS laptop; the
  laptop's build cannot run on the Linux server, so the file differs. This is a disclosed
  difference, not a lever (see **Machine** below). A later version is also listed by
  `orchestrator/binaries.py`, but it is not used: a different version would be a second change.
- **Models:** as R-GEN-01. The planner is `claude-opus-5-5` and the plan's reviewer
  `claude-sonnet-5`.
- **Parameters:** R-GEN-01's parameters file with one value added. Only the local places (the tool
  environment's) differ, since they are the server's:

  | Field | R-GEN-01 | R-GEN-02 |
  |---|---|---|
  | `plan_review_effort` | absent (the run's `high`) | **`medium`** |
  | `plan_review_max_output_tokens` | absent (the run's 64,000) | absent (the run's 64,000) |
  | `effort` | `high` | `high`: in a planning-only run this now reaches the planner's call alone |
  | `max_output_tokens` | 64,000 | 64,000: the planner's call and the plan's review both |

  Every other value is R-GEN-01's (its section 1.2 table), unchanged. The file's sha256 is
  `3a4b5a0b3a9f26483e850be463798f65414170557263a6fddba30e57aab06ec1` at 1,600 B (R-GEN-01's was `1ece2f85…` at 1,675 B). It is not committed, for the reason
  R-GEN-01 gives: it names the tool environment's places on the run machine. The values a
  planning-only run turns on are checked before every call:
  - `design_review` `observe`;
  - `models.decomposition` `claude-opus-5-5` and `models.reviewers.design` `claude-sonnet-5`;
  - `effort` `high` and `max_output_tokens` 64,000;
  - `plan_review_effort` `medium`, and `plan_review_max_output_tokens` absent or `null`.

  **Why not a higher output limit for the review.** The first proposal raised the review's output
  limit to 128,000 and left its effort at `high`. It is void: the pinned binaries report 64,000 as
  their largest output, so a higher limit is not available to the review. R-GEN-01 bounds the need
  from below only. Three reviews needed more than 64,000 in one turn; `pan_tilt`'s needed more four
  times in a row. The two that did not reach the cap used at most 51,136 (`gripper`) and 53,534
  (`out_of_class`).

  **Why `medium`.** With the limit fixed at 64,000, the lever left is how much the review thinks.
  A lower effort bounds the thinking, so that a turn fits under the cap. JUDGEMENT: no figure says
  how much `medium` shortens a turn. `medium` is the step below `high`; `low` would bound the
  thinking further and change the reading more. A turn that still needs more than 64,000 is cut
  and resumed as before.

  **The limitation this brings, stated before any run.** The review is the instrument M2 reads. A
  lower effort also changes how deeply the plan is read, and a shallower review may pass more plans.
  That would look like a gain in M2 that came from the reviewer rather than the plan. So M2 here is
  not comparable with R-GEN-01's M2 (section 0, M2, section 4).

  **The planner's own cap stays 64,000**, disclosed. Raising it would be a second lever, and would
  change how the plan is produced. In R-GEN-01, four of the five planner calls had their first turn
  stopped at it and finished on the next turn (1.5).

  **The precondition [TO MEASURE before the first run]:** that binary 2.1.301 linux-x64 honours
  `plan_review_effort` `medium`: the plan review's session is started with the effort the harness
  passes for it (`medium`), and the binary sends that level in its requests, not `high`. On an
  earlier build (2.1.272) it was measured that the binary sends the level it is given
  (`--effort low` sent `effort: low`); this has not been measured on 2.1.301. It is measured in one
  of two ways, and the fill says which. With no model and no credential, one no-tool call to a
  scripted local endpoint, the request body recorded: this shows what the binary sends. Or read
  from the recorded configuration and process record of a session the harness starts with this
  value: this shows only what the harness passed, not what the binary sent. If either shows a level
  other than `medium`, this registration is not run as written: the lever is ruled again.

- **Seed:** `20261101`, as R-GEN-01. It only mints the subtask ids.
- **Knowledge pins:** the files a planning-only run reads, each as committed at the harness commit
  and each equal to its last line in `knowledge/promotions.jsonl`. All five equal R-GEN-01's, and
  they were measured equal at `f2e949c5`, at master `f38d0be1` and on the branch that changes the
  role texts:

  | File | sha256 | Bytes |
  |---|---|---|
  | `knowledge/cross/standards.md` | `950f46fd5a6d543980d88b06c78504379afbe4ce097fa838ce8c6889ca462e47` | 6,736 |
  | `knowledge/design/standards.md` | `bd39982162d1b78bddfb202648f9092d03288a4e73e355ec96686bdc20f8b2d0` | 23,599 |
  | `knowledge/design/skill.md` | `ee701b4214172d64dc2db2fc6b5e8d04bc336839e0ecadaebb5cc86d7925cbfa` | 8,046 |
  | `knowledge/reviewers/design/rubric.md` | `d7fcfa8a9d3d606c65d83bd584ed05f752dde980cc51887847829f8afe02ba29` | 39,560 |
  | `knowledge/laws/laws.toml` | `9445db1a4924d4e0a5015ea1fe0d5596310b631f17923afd9e7af53a18a80fae` | 22,388 |

  The launch check re-measures each one at the harness commit before every call: the committed
  blob, the checked-out file and the promotion line. It starts nothing on a difference. The
  knowledge tree's object id at the harness commit is recorded in the launch log, not pinned.

- **Machine:** a rented Linux server (4 vCPU, 8 GB memory, Ubuntu 26.04), with the OS layer
  present (the Linux sandbox). R-GEN-01 ran on the macOS laptop. The machine and the binary's
  platform therefore differ from R-GEN-01's. A planning-only run's output is not expected to depend
  on them; this is a disclosed difference, not a claim, and nothing here measures it. The tool
  environment is built on the server, so its digest differs from R-GEN-01's: `83cdf4c8a6db60d6eeb18b8a8ceee8ace0608496ec389e634bebb98700e057da`
  (57,995 files), measured on the run server on 13.12.2026. One planning run at a time on the server, and no other physgate run on
  the same server while one runs.
- **Account:** the owner's own subscription account, not the account R-GEN-01 drew on. Its
  identity is recorded only as the first 8 hex characters of the sha256 of its token: [TO MEASURE
  at launch, recorded in a dated fill before the first run]. The account is shared: whole design
  runs of another study and the operator's own session draw on it while the planning runs run, so
  its usage limit may halt a planning run because of them. That is disclosed, not prevented; it
  changes no output of a planning run. A halt at the account's usage limit is handled as R-GEN-01
  handled it (1.5): the try is infrastructure, not counted, and the brief is run again as the next
  try, in fresh places.

### 1.3 The commands

Five runs, one at a time, in R-GEN-01's order: pan_tilt, linear_stage, winch, gripper,
out_of_class. All five run, whatever the first ones show.

Each run gets fresh places, as in R-GEN-01: a run directory, a target, an installation, a copy of
the parameters, and a review root, in a run folder `RUNS` and a review folder `REVIEWS` outside
every checkout, with neither "physgate" nor "reviewer" in their paths. `CHECKOUT` is the clean
checkout at the harness commit. `PARAMS_FILE` is the parameters file of 1.2.

A run is named `rg2-<brief>-t<try>`, with the brief's underscores as hyphens. The first try is
`t1`. The prefix differs from R-GEN-01's, so no place of R-GEN-01 is reused.

Before each call:

```
mkdir -p "$RUNS/target-rg2-pan-tilt-t1" && printf 'Design repository.\n' > "$RUNS/target-rg2-pan-tilt-t1/README.md"
git -C "$RUNS/target-rg2-pan-tilt-t1" init -q -b master && git -C "$RUNS/target-rg2-pan-tilt-t1" add -A && git -C "$RUNS/target-rg2-pan-tilt-t1" commit -q -m initial
cp "$PARAMS_FILE" "$RUNS/params-rg2-pan-tilt-t1.json"
```

The calls, with `PG="$CHECKOUT/.venv/bin/physgate"`, from `CHECKOUT`:

```
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/pan_tilt.md" --seed 20261101 --run-id rg2-pan-tilt-t1 --params "$RUNS/params-rg2-pan-tilt-t1.json" --target "$RUNS/target-rg2-pan-tilt-t1" --run-dir "$RUNS/rg2-pan-tilt-t1" --install "$RUNS/install-rg2-pan-tilt-t1" --review-root "$REVIEWS/run-rg2-pan-tilt-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/linear_stage.md" --seed 20261101 --run-id rg2-linear-stage-t1 --params "$RUNS/params-rg2-linear-stage-t1.json" --target "$RUNS/target-rg2-linear-stage-t1" --run-dir "$RUNS/rg2-linear-stage-t1" --install "$RUNS/install-rg2-linear-stage-t1" --review-root "$REVIEWS/run-rg2-linear-stage-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/winch.md" --seed 20261101 --run-id rg2-winch-t1 --params "$RUNS/params-rg2-winch-t1.json" --target "$RUNS/target-rg2-winch-t1" --run-dir "$RUNS/rg2-winch-t1" --install "$RUNS/install-rg2-winch-t1" --review-root "$REVIEWS/run-rg2-winch-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/gripper.md" --seed 20261101 --run-id rg2-gripper-t1 --params "$RUNS/params-rg2-gripper-t1.json" --target "$RUNS/target-rg2-gripper-t1" --run-dir "$RUNS/rg2-gripper-t1" --install "$RUNS/install-rg2-gripper-t1" --review-root "$REVIEWS/run-rg2-gripper-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/out_of_class.md" --seed 20261101 --run-id rg2-out-of-class-t1 --params "$RUNS/params-rg2-out-of-class-t1.json" --target "$RUNS/target-rg2-out-of-class-t1" --run-dir "$RUNS/rg2-out-of-class-t1" --install "$RUNS/install-rg2-out-of-class-t1" --review-root "$REVIEWS/run-rg2-out-of-class-t1"
```

A further try of a brief (1.5) uses `t2`, `t3` and so on, in fresh places.

Before each call, the launch check confirms these against the values above. The call starts only
if every one is equal:
- the checkout's commit, and that it is clean;
- the brief's blob and file digests;
- the knowledge pins and their promotion lines;
- the binary;
- the parameters' digest, the values listed in 1.2, and their validity under the CLI's own
  configuration;
- the tool environment's digest;
- the planner prompt's digest;
- that the OS layer is present;
- that the places are fresh.

### 1.4 Records kept per run

The run directory, the review root and the launch logs, kept as they are. The logs hold:
- `decompose.out` and `decompose.err`;
- the counts-only settings audit;
- a token scan, counts only;
- tool calls naming another run's places, a count;
- the cost reader's output;
- **(added)** the plan review's output limit and effort as the run's recorded configuration names
  them, and the review's ending (verdict, or class and cause), read from `events.jsonl`;
- **(added)** the machine's OS and the binary's platform, and the account's 8-hex token prefix.

Nothing of a run is edited.

### 1.5 Which run counts

As R-GEN-01 section 1.5, unchanged. One run per brief is counted: the first that reaches its
`decomposed` line or fails. The harness's own classification (`physgate.orchestrator.endings`),
read from `decomposition/rounds.jsonl`, decides:

| The journal says | Counted? |
|---|---|
| `follows` `start`, `plan_class` `plan`: the run's `decomposed` line is written | **counted**, M1 met |
| `follows` `fail_run`, `plan_class` `no_plan`: the designer's ending. The causes are `no_structured_output`, `invalid_plan`, `schema_refused`, `wall_clock`, `turn_limit`, `malformed_output`, `context_exceeded`, `refused`, `plan_refused` | **counted**, M1 not met |
| `plan_class` `infrastructure`: every other cause, `usage_limit`, `api_error` and `budget_exhausted` among them | **infrastructure**: not counted |
| `follows` `void`: `killed`, `accounting_mismatch`, `plan_digest_mismatch` or `record_missing`; or a review that could not be run at all, `invocation_error` or `model_separation` | **infrastructure**: not counted |
| no `rounds_ended` line: refused before the call, or the process killed | **infrastructure**: not counted |
| exit status 75, the account's usage limit | **infrastructure**: not counted |

A run that is not counted is run again as the next try, in fresh places. The lost try is kept and
reported. A halt at the account's usage limit is handled this way, as in R-GEN-01, although the
account differs from R-GEN-01's (1.2).

Two consequences, stated before the runs:
- A planner call that stops at its own output cap after the binary's resumes ends
  `no_structured_output`. That is the designer's ending, so it is **counted, M1 not met**. The
  planner's cap is R-GEN-01's 64,000. In R-GEN-01, four of the five planner calls had their first
  turn stopped at it and finished on the next turn.
- A review with no verdict (class `unavailable`, or `infrastructure` with any cause outside the
  `void` row) still starts the run under `observe`, as in R-GEN-01. It is M2's "not shown" for that
  brief, with its cause, and it counts against M7.

## 2. Records read

As R-GEN-01 section 2, and in addition:
- the run's recorded configuration: `plan_review_max_output_tokens` and `plan_review_effort`
  (recorded whatever the review came to);
- `design_review_ran.result.max_output_tokens`: the output limit a review with a verdict ran under;
- the plan review's process record, for the `--effort` its session was started with;
- the review session's own records, for the output tokens of each model turn and the binary's
  resume messages. These are counts; no text of the session is quoted except the verdict's
  evidence, as in M2.

## 3. The measures

M1 to M6 are R-GEN-01's, with the same rules and bars. Where a rule differs, the difference is
marked **CHANGED** with its reason. M7 is **NEW**.

### M1. The plan is accepted by the schema

**Rule.** Met if the run writes a `decomposed` line: the plan passed its schema and the store took
every interface node. Not met if the run ends without one because the plan was refused (after its
one schema retry). Reported beside it: rounds (`plan_proposed` lines), schema retries
(`decomposition_retried`), and the call's turns and tokens. (Which endings count is section 1.5,
unchanged; R-GEN-01's result also reported the planner turns that stopped at the output cap, and
this one does the same.)

**Bar.** 5 of 5. JUDGEMENT, as R-GEN-01.

### M2. The plan's review, criterion by criterion

**Rule.** From `design_review_ran.result`: the verdict, and for each of the brief's criteria its
line's `result` (`met`, `unmet`, `not evaluable`). Met for a brief if the verdict is pass and there
is one line for every criterion of the brief. A review with no verdict is "not shown" for that
brief, with its cause.

**CHANGED (the lines share's denominator, stated).** The share of lines `met` is computed over
every numbered criterion of the five briefs: 31 + 19 + 22 + 17 + 20 = 109. A criterion with no line
(a review with no verdict, or a line missing) counts as not `met`. The share over the lines that
exist is reported beside it. *Reason:* R-GEN-01's wording ("over all five briefs") could not be
computed as written when a review gave no lines, and its result had to report two readings. This
fixes the stricter of the two as the one read against the bar. It does not loosen the bar.

**Reported.** Per brief: verdict; counts of met, unmet and not evaluable; each unmet and not
evaluable line with its evidence, verbatim; the failing rubric items the verdict names. Beside each
brief, R-GEN-01's verdict and counts, for reading only (section 4).

**Limitation (the reviewer's effort).** Here the review runs at effort `medium`; R-GEN-01's ran at
`high`. A `medium` review is not comparable in depth with a `high` one, and may pass plans a `high`
review would fail. So M2 is not comparable with R-GEN-01's M2, and a rise in M2 is not read as a
better plan.

**Bar.** At least 4 of 5 briefs met, and at least 90 % of the 109 criterion lines `met`.
JUDGEMENT, unchanged from R-GEN-01. **Expected, written before the runs: likely not met**, held
less firmly than under a `high` review (section 0). If it is met, the shallower review is one
possible reason, and it is reported as such.

### M3. Every criterion of the brief reaches a module

As R-GEN-01 M3: the rule (a) or (b), the pattern, the hand list of out-of-scope sentences. **Bar.**
100 % for each brief.

### M4. The module set fits the brief

As R-GEN-01 M4, with the same table of required, allowed and excluded roles. **Bar.** 5 of 5.

### M5. Interface nodes carry units

As R-GEN-01 M5: reported as a check that the store's schema held.

### M6. How much of the plan's interface the gate can read (reported, no bar)

As R-GEN-01 M6. `physgate.gate.catalogue.kind_of(name)` at the harness commit. No file under
`src/physgate/gate/` changed between `f2e949c5` and master `f38d0be1` [re-checked at the harness
commit]. Expected: `out_of_class` lowest, as in R-GEN-01.

### M7. The plan review reaches a verdict under its own bound (NEW)

**Why it is added.** It is the measure of the one chosen change. M2 reads the verdict. M7 reads
whether a verdict could be given at all.

**Rule.** For each brief:
- (a) **Bound applied:** the run's recorded configuration names `plan_review_effort` `medium` and
  no `plan_review_max_output_tokens`; the review session was started with effort `medium` (its
  process record); and, where the review gave a verdict, `design_review_ran.result.max_output_tokens`
  is 64,000. A record that shows another value is reported, and that brief is "not shown" for M7.
- (b) **Verdict reached:** `design_review_ran` carries a verdict (`pass`, `fail` or `blocked`),
  not `unavailable`.
- (c) **Reported, no bar:** the output tokens of each model turn of the review; the turns that
  stopped at the 64,000 cap; the largest turn; the number of times the binary resumed the session;
  the review's wall-clock time and total output.

**Bar.** 5 of 5 briefs with (a) and (b). JUDGEMENT: the lower effort is meant to let every review
finish under the 64,000 cap. One review lost to the cap again means the lower effort is not enough
for that brief. That would be reported as found, with its turn sizes; it is not met.

## 4. Headline, fixed now

Per brief: M1, M2, M3, M4 and M7 as met / not met / not shown, and M6 as a share. Over the five: how
many briefs meet all of M1 to M4, and whether M7 is met.

Beside it, for reading only: R-GEN-01's per-brief M2 verdicts against R-GEN-02's. With one run per
brief and a plan drawn afresh each time, a verdict that changes is not attributed to the change.
The reviews also differ in effort (`high` there, `medium` here), so the two sets of verdicts are not
comparable in depth. The one comparison this registration is built for is M7, the review reaching a
verdict, against R-GEN-01's 4 of 5. The machine, the binary's platform and the account also differ
from R-GEN-01's (1.2); they are disclosed beside the headline.

The plans are a first step only: a plan that passes says nothing about whether the modules it asks
for can be designed. No planning-only run is a design.

## 5. What is not measured here

As R-GEN-01: the quality of a plan beyond its review's verdict; whether its interfaces are the
right ones; anything after the plan. The design reviewer is a model, and its verdict is reported as
its verdict, not as a person's.

Also not measured:
- whether a review at effort `medium` judges a plan differently from one at `high`. One run per
  brief cannot separate that from the variation between plans;
- whether the planner's own cut-and-resume affects its plan. The planner's limit is unchanged here,
  on purpose;
- whether the machine, the binary's platform or the account affects a planning-only run. They
  differ from R-GEN-01's and are expected not to; that is not tested.
