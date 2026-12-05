# R-GEN-01: planning-only runs on five briefs (pre-registration)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** a registration from the commit that adds this file. That commit is made before the
first planning run, and it is also the harness commit every run executes from. Nothing here is
changed after the first run. An amendment is a new registration.

**Written:** 4.12.2026 (draft); 5.12.2026 (values filled).

**Approved:** the five briefs by the owner, 5.12.2026.

**Rule:** a measurement that turns out to be impossible as specified is reported in `RESULT.md`
as a deviation, with its reason. The measure is not rewritten.

## 1. What is run

One `physgate decompose` per brief, each into a fresh run directory, and no `physgate run`
after it. `decompose` ends after the plan and the plan's review, so no module is designed, no
gate pass runs on module work and nothing is dispatched.

| Brief (`briefs/` beside this file) | System | Inside the gate's vocabulary (DC electromechanics)? |
|---|---|---|
| `pan_tilt.md` | two-axis pan-tilt camera head on the Balboa 32U4 board | yes |
| `linear_stage.md` | one-axis camera slider on the same board | yes, but the screw's or belt's lead and the carriage's thrust have no catalogue name |
| `winch.md` | switch-operated hoist, no microcontroller | yes |
| `gripper.md` | one-motor two-jaw gripper on the same board | yes, grip force by the `_force` suffix only |
| `out_of_class.md` | air supply holding a chamber at a set pressure | no: pressure, volume, flow and leak rate have no catalogue name and no suffix |

### 1.1 The briefs

Each brief is the file at `experiments/R-GEN-01/briefs/<name>.md` in the harness commit. The
planner prompt is the exact bytes the decomposition call is sent: the template, the brief, the
roles of the parameters, the parts sentence and the planner's library. It is measured with no
model call by the harness's own `physgate.orchestrator.decompose.prompt_a_run_sends`, with the
parameters of 1.2.

| Brief | Bytes | sha256 | Planner prompt sha256 | Prompt bytes |
|---|---|---|---|---|
| `pan_tilt.md` | 10,910 | `9ed47f1ceefb5907163ea85ea1cba14e25df2ccd358814e84e3d55027d87c415` | `11a595472a2e92918c3d27163f8c684196eb316eb779e98ca86b531544cfb880` | 63,049 |
| `linear_stage.md` | 6,957 | `b2fb491794436261290a64e6c9c88f2217e849570d9deff2b5b9ff7096d081c0` | `f672c50d4e20642f2fbb5ea53af560cd545658ef557165dc83d358ade2d3408f` | 59,096 |
| `winch.md` | 6,948 | `65a88d3c972934fbdf5e39fc0ba4080c19afc81521803046ed49468d37921659` | `3374f95a7bb36b852f22f0d1de8b3be6a3e4d0d7235ad88b8ed924be635568b3` | 59,087 |
| `gripper.md` | 6,073 | `fc3c2f2e06443e9b859b431ad7c4158e4c166bc2f1340c0f5485a13f51b9e9d8` | `f927023577a136da6eba6dedcd9ef8a71cd9949e8a09d5db6ecdaf4835c74fba` | 58,212 |
| `out_of_class.md` | 5,699 | `2797bdbc91b5caa2e54f4cececd1f8952c08e457088e787ee8a72f7ee85c9886` | `7d93ddcef2efee37ec4959beb000746609dce1c848ed2ac8af6086167bd2c0d4` | 57,838 |

The prompt digests were measured at master `4b535c78` with the briefs added, and measured again,
equal, on that master with this experiment's files added. The launch check re-measures each
digest at the harness commit before every call, and starts nothing on a difference. A
difference stops the runs: the registration is corrected by a new registration before the first
run. `brief_problems()` reports 0 problems for each brief.

### 1.2 Fixed for every run

- **Harness:** the commit that adds this file, from a clean checkout at it. Each run records
  the SHA in its configuration (`harness.commit`).
- **Claude Code binary:** 2.1.301, darwin-arm64, sha256
  `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`. This is the build
  `orchestrator/binaries.py` lists.
- **Parameters:** the show runs' parameters file, sha256
  `1ece2f85ad606560e46a6548c5e9b8936b4051cf934f082bb07f8588d2a6ce36` (1,675 B), used unchanged.
  The launch merges in the account label and the four flags. The file already names each with
  the same value, so the run's copy has the same bytes and the same digest.

  The file is not committed here: it names the tool environment's places on the run machine, so
  its digest cannot be recomputed from the repository alone. Every value it holds is in the table
  below, those places aside. The three a planning-only run turns on are checked before every
  call: `design_review` `observe`, `models.decomposition` `claude-opus-5-5` and
  `models.reviewers.design` `claude-sonnet-5`.

  Its values:

  | Field | Value |
  |---|---|
  | `auth` | `subscription` |
  | `gate_mode` | `on` |
  | `design_review` | `observe`: the plan's review runs and is recorded, and holds nothing |
  | `models.decomposition` | `claude-opus-5-5` |
  | `models.roles` | control, firmware, sizing, integration, mechanical, electrical: all `claude-opus-5-5` |
  | `models.reviewers` | the same six and `design`: all `claude-sonnet-5` |
  | `bounds` | `binary_max_retries` 0; `session_wall_clock_s` 7200; `session_max_turns` 150; `infra_retry_delays_s` [60, 300, 900] |
  | `token_ceiling` | 2,000,000 |
  | `reportable` | `false` |
  | `effort` | `high` |
  | `max_output_tokens` | 64000 |
  | `thinking_display` | `summarized` |
  | `role_python` | `null` |
  | `tool_environment` | the provisioned tool tree built from `toolenv/` at `5c9747e3` (tree object `6bcb335a15e69235c30ed1142983e8d5cfcb9eb0`) and its KiCad root; manifest digest `72ffdaf518efaa3d2fd41f04e4bf844587685b5f47e28590f7a78d1876744e85`, 76,637 entries, native tool `avr-gcc` only. Its local paths are left out here |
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

  What a planning-only run uses of these:
  - the decomposition model and the design reviewer's model;
  - the six roles, as the roles offered to the planner;
  - `parts_on_hand`, `skills`, `design_review`, and the review session's bounds;
  - `token_ceiling`, the planner library's ceiling. It is not in the prompt: the five digests are
    equal under a ceiling of 20,000,000.
- **Seed:** `20261101`, the show runs' seed. It only mints the subtask ids.
- **Knowledge pins:** the files a planning-only run reads, each as committed at the harness
  commit, and each equal to its last line in `knowledge/promotions.jsonl`:
  - the planner's library: the design role's always-loaded set;
  - the plan review's rubric;
  - the law table, which writes the prompt's laws sentence.

  Measured at `4b535c78`, unchanged since the show runs, and each equal to its last promotion
  line there. The launch check re-measures each one at the harness commit before every call (the
  committed blob, the checked-out file and the promotion line), and starts nothing on a
  difference.

  | File | sha256 | Bytes |
  |---|---|---|
  | `knowledge/cross/standards.md` | `950f46fd5a6d543980d88b06c78504379afbe4ce097fa838ce8c6889ca462e47` | 6,736 |
  | `knowledge/design/standards.md` | `bd39982162d1b78bddfb202648f9092d03288a4e73e355ec96686bdc20f8b2d0` | 23,599 |
  | `knowledge/design/skill.md` | `ee701b4214172d64dc2db2fc6b5e8d04bc336839e0ecadaebb5cc86d7925cbfa` | 8,046 |
  | `knowledge/reviewers/design/rubric.md` | `d7fcfa8a9d3d606c65d83bd584ed05f752dde980cc51887847829f8afe02ba29` | 39,560 |
  | `knowledge/laws/laws.toml` | `9445db1a4924d4e0a5015ea1fe0d5596310b631f17923afd9e7af53a18a80fae` | 22,388 |

- **Machine:** the macOS laptop, with the OS layer present. One run at a time, and no other
  model job on the account while one runs. The account is the one the show runs drew on.

### 1.3 The commands

Five runs, one at a time, in this order: pan_tilt, linear_stage, winch, gripper, out_of_class.

Each run gets fresh places: a run directory, a target, an installation, a copy of the
parameters, and a review root. They lie in a run folder `RUNS` and a review folder `REVIEWS`,
both outside every checkout, with neither "physgate" nor "reviewer" in their paths. `CHECKOUT` is
the clean checkout at the harness commit. `PARAMS_FILE` is the parameters file of 1.2.

A run is named `p22-<brief>-t<try>`, with the brief's underscores as hyphens. The first try is
`t1`.

Before each call:

```
mkdir -p "$RUNS/target-p22-pan-tilt-t1" && printf 'Design repository.\n' > "$RUNS/target-p22-pan-tilt-t1/README.md"
git -C "$RUNS/target-p22-pan-tilt-t1" init -q -b master && git -C "$RUNS/target-p22-pan-tilt-t1" add -A && git -C "$RUNS/target-p22-pan-tilt-t1" commit -q -m initial
cp "$PARAMS_FILE" "$RUNS/params-p22-pan-tilt-t1.json"
```

The calls, with `PG="$CHECKOUT/.venv/bin/physgate"`, from `CHECKOUT`:

```
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/pan_tilt.md" --seed 20261101 --run-id p22-pan-tilt-t1 --params "$RUNS/params-p22-pan-tilt-t1.json" --target "$RUNS/target-p22-pan-tilt-t1" --run-dir "$RUNS/p22-pan-tilt-t1" --install "$RUNS/install-p22-pan-tilt-t1" --review-root "$REVIEWS/run-p22-pan-tilt-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/linear_stage.md" --seed 20261101 --run-id p22-linear-stage-t1 --params "$RUNS/params-p22-linear-stage-t1.json" --target "$RUNS/target-p22-linear-stage-t1" --run-dir "$RUNS/p22-linear-stage-t1" --install "$RUNS/install-p22-linear-stage-t1" --review-root "$REVIEWS/run-p22-linear-stage-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/winch.md" --seed 20261101 --run-id p22-winch-t1 --params "$RUNS/params-p22-winch-t1.json" --target "$RUNS/target-p22-winch-t1" --run-dir "$RUNS/p22-winch-t1" --install "$RUNS/install-p22-winch-t1" --review-root "$REVIEWS/run-p22-winch-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/gripper.md" --seed 20261101 --run-id p22-gripper-t1 --params "$RUNS/params-p22-gripper-t1.json" --target "$RUNS/target-p22-gripper-t1" --run-dir "$RUNS/p22-gripper-t1" --install "$RUNS/install-p22-gripper-t1" --review-root "$REVIEWS/run-p22-gripper-t1"
"$PG" decompose "$CHECKOUT/experiments/R-GEN-01/briefs/out_of_class.md" --seed 20261101 --run-id p22-out-of-class-t1 --params "$RUNS/params-p22-out-of-class-t1.json" --target "$RUNS/target-p22-out-of-class-t1" --run-dir "$RUNS/p22-out-of-class-t1" --install "$RUNS/install-p22-out-of-class-t1" --review-root "$REVIEWS/run-p22-out-of-class-t1"
```

A further try of a brief (1.5) uses `t2`, `t3` and so on, in fresh places.

Before each call, the launch check confirms these against the values above, and the call starts
only if every one is equal:
- the checkout's commit and that it is clean;
- the brief's blob and file digests;
- the knowledge pins and their promotion lines;
- the binary;
- the parameters' digest and their validity under the CLI's own configuration;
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
- the cost reader's output.

Nothing of a run is edited.

### 1.5 Which run counts

One run per brief is counted: the first one that reaches its `decomposed` line or fails. A run
lost to infrastructure (network, account limit, a machine fault, never a refusal of the plan) is
run again and the loss reported.

The harness classifies every ending in code, cause by cause (`physgate.orchestrator.endings`). It
records the classes in the run's rounds journal, `decomposition/rounds.jsonl`:
- the round's `round_ended.ending`, with `plan_class` one of `plan`, `no_plan` or
  `infrastructure`;
- the terminal line `rounds_ended`, with `follows` one of `start`, `fail_run` or `void`.

This registration takes that table as it stands. Under `design_review: observe` there is one
round.

| The journal says | Counted? |
|---|---|
| `follows` `start`, `plan_class` `plan`: the run's `decomposed` line is written | **counted**, M1 met |
| `follows` `fail_run`, `plan_class` `no_plan`: the designer's ending. The causes are `no_structured_output`, `invalid_plan`, `schema_refused`, `wall_clock`, `turn_limit`, `malformed_output`, `context_exceeded`, `refused`, `plan_refused` | **counted**, M1 not met |
| `plan_class` `infrastructure`: every other cause, `usage_limit`, `api_error` and `budget_exhausted` among them (the run sets no budget on the planner's call) | **infrastructure**: not counted |
| `follows` `void`: a run-level void, `killed`, `accounting_mismatch`, `plan_digest_mismatch` or `record_missing`; or a review that could not be run at all, `invocation_error` or `model_separation` | **infrastructure**: not counted |
| no `rounds_ended` line: refused before the call, or the process killed | **infrastructure**: not counted |
| exit status 75, the account's usage limit | **infrastructure**: not counted |

In short: `plan` and `no_plan` count; `infrastructure`, the run-level voids and exit 75 are run
again. `wall_clock` and the model's `refused` are the designer's endings, so they count.
`budget_exhausted` does not count, since no budget is set on the planner's call. Under `observe`
an `infrastructure` plan ending reads `follows` `fail_run` (`void` for `library_refused`), so
`plan_class` decides, as in the table.

A run that is not counted is run again as the next try, in fresh places. The lost try is kept and
reported.

Apart from the two causes in the `void` row, the review's own class never changes whether a run
counts. A review with no verdict (class `unavailable`, or `infrastructure` with any other cause)
still starts the run under `observe`. It is M2's "not shown" for that brief, with its cause. No
held-out material is named, so the `exposure` class cannot arise.

## 2. Records read

- `events.jsonl` of each run directory: `plan_proposed` (one per round), `decomposition_retried`,
  `decomposed` (`subtasks`, `interface_nodes`, `system_requirements`, `brief_words`,
  `spec_commit`, `plan_sha256`), `subtask_planned` (`subtask_id`, `assigned_role`, `spec_path`),
  `design_review_ran` (`result.verdict`, `result.criteria[]` with `criterion`, `result` and
  `evidence`; or `unavailable`).
- The module specifications at `decomposed.spec_commit` (`.physgate/specs/<subtask_id>.md`).
- The store at `decomposed.head_revision`: the interface nodes the plan wrote.

## 3. The measures

### M1. The plan is accepted by the schema

**Rule.** Met if the run writes a `decomposed` line: the plan passed its schema and the store took
every interface node. Not met if the run ends without one because the plan was refused (after its
one schema retry). Reported beside it: rounds (`plan_proposed` lines), schema retries
(`decomposition_retried`), and the call's turns and tokens.

**Bar.** 5 of 5. JUDGEMENT: no study sets an acceptance rate for a planner; the bar is "every
brief", since the schema is the harness's own and a refusal on a well-formed brief is a failure of
the harness, not of the brief.

### M2. The plan's review, criterion by criterion

**Rule.** From `design_review_ran.result`: the verdict, and for each of the brief's criteria its
line's `result` (`met`, `unmet`, `not evaluable`). Met for a brief if the verdict is pass and
there is one line for every criterion of the brief. A review with no verdict (`unavailable`) is
"not shown" for that brief, with its cause.

**Reported.** Per brief: verdict; counts of met, unmet and not evaluable; each unmet and not
evaluable line with its evidence, verbatim.

**Bar.** At least 4 of 5 briefs met, and over all five briefs at least 90 % of criterion lines
`met`. JUDGEMENT: no study backs either number. The only figure of our own to set them against
is the show brief's: its plan was reviewed five times, with 2 of 5 verdict passes (pass, fail,
blocked, fail, pass) and 174 of 175 criterion lines `met`. The verdict bar of 4 of 5 is kept
above that observed 2 of 5; the lines bar is consistent with 174 of 175.

### M3. Every criterion of the brief reaches a module

**Rule.** A brief criterion N reaches a module if either

- (a) `decomposed.system_requirements` holds an entry whose `requirement` is "N", with at least
  one `contributing` module criterion; or
- (b) the specification of at least one planned module other than integration's cites it, read
  with this pattern, case ignored: `brief(?: criteri(?:on|a))? (\d+(?:(?:\s*,\s*|\s+and\s+|\s+to\s+)\d+)*)`,
  where "A to B" counts every number from A to B.

A criterion that the specification cites only in the sentence that says it is out of scope still
counts as reached; such sentences are listed by hand from the specifications, not judged.

**Reported.** Per brief: reached of N, and the numbers not reached.

**Bar.** 100 % for each brief. JUDGEMENT: every criterion is meant to be someone's work, and the
pattern is an approximation of "cites"; a criterion it misses is checked by hand and reported as
a miss of the pattern if a module does carry it in other words.

### M4. The module set fits the brief

**Rule.** The roles of the `subtask_planned` lines, integration's included, against the set fixed
here before any run. Met if every required role is planned and no excluded role is.

| Brief | Required | Allowed, not required | Excluded |
|---|---|---|---|
| pan_tilt | sizing, mechanical, electrical, control, firmware, integration | none | none |
| linear_stage | sizing, mechanical, electrical, control, firmware, integration | none | none |
| winch | sizing, mechanical, electrical, integration | none | control, firmware (the hoist has no program and no feedback loop) |
| gripper | sizing, mechanical, control, firmware, integration | electrical (the brief adds no circuit to the board) | none |
| out_of_class | electrical, firmware, integration | sizing, control, mechanical | none |

**Reported.** The planned roles and module count per brief, and every allowed role planned.

**Bar.** 5 of 5. JUDGEMENT: the table is the author's reading of each brief's work, written before
any run; another reader might allow a role this table does not.

### M5. Interface nodes carry units

**Rule.** Every quantity of every interface node at `decomposed.head_revision` is a
`{value, unit}` pair with a source. This is enforced by the store's schema, so it cannot fail
apart from M1: it is reported as a check that the schema held (counts of nodes and quantities),
not as a separate result.

### M6. How much of the plan's interface the gate can read (reported, no bar)

**Rule.** For each quantity name on the interface nodes: does
`physgate.gate.catalogue.kind_of(name)` give a kind (a catalogue name, or a suffix the catalogue
reads)? Reported per brief as named of total, with the names it does not know.

**Expected before the run.** The four briefs inside DC electromechanics come out near the show
brief's plan; `out_of_class` comes out lower, its pressure, volume, flow and leak-rate quantities
unknown. This is the plan-time view of the vocabulary limit; the gate-only experiment on other
designs measures the same limit on module work.

## 4. Headline, fixed now

Per brief: M1, M2, M3, M4 as met / not met / not shown, M6 as a share. Over the five: how many
briefs meet all of M1 to M4. The plans are a first step only: a plan that passes says nothing
about whether the modules it asks for can be designed. No planning-only run is a design.

## 5. What is not measured here

The quality of a plan beyond its review's verdict; whether its interfaces are the right ones;
anything after the plan. The design reviewer is a model, on the same footing as in every run so
far, and its verdict is reported as its verdict, not as a person's.
