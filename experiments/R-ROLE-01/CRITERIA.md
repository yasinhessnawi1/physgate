# R-ROLE-01 pre-registration: the control role, the harness against a raw agent

**Status:** frozen and committed before any arm runs on any counted task.
- **Frozen on 9.12.2026, on the owner's word,** by the commit that adds this file, together
  with `R-ABL-01`. The freeze commit is the `master` commit it is added to,
  `78e05a933180aa57bb94d2c76c41543ed380fe7b`: every fact this file says was read at the freeze commit was
  read there (a file's digest as `git show <commit>:<path> | shasum -a 256`), and the parameter
  files of §2.1 and `R-ABL-01` §5.2 were derived at it.
- It is frozen once these hold: the new version of §3.1 is cut and checked in the round account,
  with the owner's two rulings on it; the parameter file of §2.1 is pinned; the repair budget of
  every counted trial is fixed by the rule of §2.9; and every row of §14 that holds the freeze is
  on `master`. The version was cut and checked on 06.12.2026, and the owner approved its visible 8
  the same day; its blind check flagged no task, so no rule on a flagged task was needed (§3.1).
  The conditions named here on 27.11.2026 and 30.11.2026 are met: the fix batches to 29.11.2026
  are on `master` (§14), the owner promoted the control rubric and the control skill on
  27.11.2026 (§2.8), and the change mark 17 named (a raw session whose sentinel halted on the
  withheld-file check) is on `master` since `24f1fded` (§4, §14). `R-ABL-01` is frozen with it, in
  the same commit; if `R-ABL-01` cannot be frozen, neither is this file (§8.2).
- The visible tier is committed at the freeze as its one digest (`7b9935c4…`, §3.1), and in full with
  `RESULT.md`.
- The held-out tier is committed as its one digest only, `tiers.held_out.sha256` as
  `physgate tiers status` prints it (`1a5ebec8…`, §3.1). Its `SHA256SUMS` file is never committed,
  since its lines name each task's directory, and a directory is named by its task's id.

**Written:** 18.10.2026 (first draft), 24.11.2026 (revised twice), 27.11.2026 (the owner's
answers and the fix batch of that day applied), 29.11.2026 (brought up to the code on `master` at
`3546c1d8`), 30.11.2026 (the owner's eight decisions of that day applied; the code read again on
`master` at `17474efe`), 4.12.2026 (refreshed for the new version cut in the round account, the
repair budget of five, the sizes that fit the last fortnight and the owner's word "option (a)";
the code read again on `master` at `528caa16`), 5.12.2026 (the owner's answers of that day; the
code read again on `master` at `4b535c78`), 7.12.2026 (the version of 06.12.2026 named, *f* = 0
and *k* = 8, the values check's counts and the facts read from `master` at `f38d0be1` filled; the
freeze no longer tied to a set hour; no threshold and no rule changed), 9.12.2026 (frozen on
the owner's word; every fact marked for the freeze read again at the freeze commit `78e05a93`:
of the files pinned at `f38d0be1` only `derive_role_params.py` changed, in `78e05a93` itself;
the parameter file's digest, the library versions and the reading of the code filled; no
threshold and no rule changed).

**Symbols used throughout:** *f* is the number of held-out tasks the version's blind check
flagged, and *k* = 8 − *f* the counted held-out tasks, under the rule of §3.1. The blind check
flagged none, so *f* = 0 and *k* = 8 (§3.1). *B* is the repair budget of every counted harness
trial (§2.9). Some sizes below are given at *k* = 7, as the drafts were written, with *k* = 8
beside them; the figures at *k* = 8 are the ones that apply. Every rule that depends on *k* is
written in *k*.

**Rule:** nothing in this file changes after its freeze commit. Facts this file names as fills
after the freeze (each "dated fill") are separate committed files,
`experiments/R-ROLE-01/fills/<dd.mm.yyyy>-<what>.json`, that only add a fact this file names,
with its inputs; none changes a sentence here.
- A measurement that turns out to be impossible as specified is recorded in `RESULT.md` as a
  deviation with its reason. Its result is reported as "no verdict: impossible as specified". It
  is never reported as support, never as "not resolved", and the criterion is never rewritten.
- A task found broken after a number is seen is a deviation. It is never replaced.
- An amendment is a new experiment that cites this one. The firmware role is a separate
  experiment, `R-ROLE-02`.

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

## 1. Question and hypothesis

**Question.** For the control role, does the harness pass more of a task's numeric
specifications than a raw coding agent given the same brief, the same tools, the same model and
the same token budget, on tasks it has never seen?

**Hypothesis H1.** On the counted held-out control tasks of the tier version named in §3.1, the
harness arm's mean per-task pass rate exceeds the raw arm's.

**What the number measures.** The harness as a whole against the bare model with the same brief.
Both arms run the same model. The number says nothing about the model alone.

**It feeds:**
- ARCH-143, the per-role baseline.
- ARCH-141, held-out tasks written by a model other than the implementers' and read by nothing
  until measurement.
- ARCH-142, the reward-hacking gap (visible minus held-out), per arm.

It also gives data to three rows of the pre-registered risk table, quoted in §11. It fires none of
them and re-scores none of them.

## 2. The arms and what is under test

### 2.1 The harness arm

One full design run per trial: `physgate decompose` then `physgate run`. Its brief is what a
session is given for the task (`evaluation/tiers/issued.py`, `issued_text`): the task's brief byte
for byte, then the values the task gives, each written as the scorer reads it (a value the scorer
takes by default where the task gives none is written too, said to be not given by the task), the
plant those values make, and where the answer goes. Nothing of the scored specifications and no
reference answer is added. The raw arm's prompt is the same bytes (§2.2). A run given the brief
alone is refused (`given_the_brief_alone`). Decomposition, the control role session, the hooks, the gate `on`, the paired
control reviewer, and the repair budget *B* as the run records it on its opening line (§2.9). Its answer is the one file named by the
task's answer contract found directly inside a module directory (`modules/<m>/<name>`) on the
run branch after the last merge, read through the pinned git directory (as
`evaluation/per_role/arms/harness.py` reads it). The run is a **reportable** run: from a clean
checkout, under every rule `evaluation/requirements.py` registers.

The run parameters, named for every flag in the register (`src/physgate/flags.py`) so that none is
a silent default:

| Parameter | Harness arm | Why |
|---|---|---|
| `reportable` | `true` | A measured run |
| `ablation` | `false` | Never both (ARCH-140) |
| `gate_mode` | `on` | The harness as shipped |
| `design_review` | `observe` | Required of a reportable run unless an arm names another value |
| `queue_decisions` | `record` | Required of a reportable run: no measured outcome depends on a decision |
| `os_layer_absent` | `refuse` | A reportable run never names `allow` |
| `parts_on_hand` | `off` | Its meaning: "every evaluation run uses it" |
| `review_compaction` | `on` | The value every whole design run has used since the owner approved it at a whole run's launch. Compaction on the real model is still unshown, stated in §9 |
| `reviewers` | `paired` | The harness as shipped |
| `skills` | `on` | The harness as shipped |
| `hooks` | `on` | The harness as shipped |
| `escalation_backend` | `rules` | The only backend that ships |
| `network` | `none` | Both arms (R9) |

- **Every other run parameter** (bounds, effort, output-token limit, retry delays, ceiling) is
  taken from one parameter file, made in two steps [owner-approved 5.12.2026]:
  1. **The base, committed.** `scripts/experiment/r_role_01/params_base.json` (on `master` since
     `4b535c78`, sha256 `c3b70f0550d6daf6f6d9e8603a6da3cd996461e889cbe33a8cdcdafa9b08bd06`, which
     the derivation script pins) is a sanitised copy of run 16's parameter file, `params-16.json`
     on disk (sha256 of the original
     `88ce85bd3ca956e91ce77d818a212b4d29983316a32040bcd600c0beb55dc4a8`, as the derivation's
     rehearsal matched it), from which the
     practice rounds of 29.11.2026 were derived. Every local path and every account or other id
     in it is replaced by a named placeholder, `<ACCOUNT>`, `<TOOL_INTERPRETER>`, `<TOOL_ROOTS>`
     and `<TOOL_AVR_GCC>`, since the repository is public; every other value is the original's.
     Its reserved key `_derived` names, by dotted path, every field the derivation changes, and
     never reaches the made file.
  2. **The final file, derived in the round account and never committed.** **Before it is made,
     the counted rounds' run root (the launch's `run_root`) is registered in the round account's
     store** with `physgate tiers add-run-root --withheld <store>/control/withheld --path <the
     counted run root>` (it prints `{"added": true}`), and no run root is added to that store
     afterwards: the script writes `withheld_whole` from the run roots registered when it runs,
     and the round driver refuses parameters that do not withhold every registered run root
     (`run_root_not_withheld`). The committed
     derivation script, `scripts/experiment/r_role_01/derive_role_params.py` (on `master` since
     `4b535c78`, sha256 `7dc5dc321a6bd0255fc38250cda7c6fd6a99ba00765915c27833f639d5c0bd0f` at the
     freeze commit; it was `3f48b535873b8a55eaf81fc7d7346e213da67687256db54c85b8cd2e92a0b00a` at
     `f38d0be1` and changed once since, in `78e05a93`: the role's withheld and work roots are
     digested in the tier digest's form, with the same refusals of a link or a second name, but
     read in pieces with no file-size limit, since a real authoring round leaves session
     records larger than the tier digest's 1 MiB there; the two tiers are still digested by the
     tier digest, and no field it changes and no refusal of a base or a `--set` value changed),
     run by the owner at the
     round account's terminal, refuses any base but the committed one, reads the round account's
     own facts and writes the final file there, once and never inside the checkout. It changes
     exactly the fields `_derived` names, and every other field is the base's:
     - every flag of the table above, to the value the table gives (`ablation`,
       `design_review`, `escalation_backend`, `gate_mode`, `hooks`, `network`,
       `os_layer_absent`, `parts_on_hand`, `queue_decisions`, `reportable`,
       `review_compaction`, `reviewers`, `skills`);
     - `models.roles`, to the control role's model alone, and `models.reviewers`, to the control
       reviewer and the plan's reviewer (a reportable run's plan is reviewed); the round driver
       refuses a model pinned to any other role (`params_roles_not_the_round_s`);
     - `held_out`, `held_out_canaries` and `held_out_sha256`, from the version of §3.1 and the round
       account's store (the round driver refuses them empty);
     - `withheld_whole`, added: every registered run root of the store, withheld whole;
     - `tool_environment.interpreter`, `tool_environment.roots` and
       `tool_environment.native.avr-gcc`, and `account`, from their placeholders, each given on
       the command line (`--set NAME=VALUE`); a placeholder left without a value, or a value no
       placeholder asks for, is refused.

     **`role_python` stays null,** as in run 16's file: the role sessions' Python is the tool
     environment's interpreter (ruled 5.12.2026). The script refuses any other.
     The owner's call, at the round account's terminal: `"$EVPY" -I
     scripts/experiment/r_role_01/derive_role_params.py --store "$STORE" --version <the version of §3.1>
     --out <file> --set ACCOUNT=… --set TOOL_INTERPRETER=… --set TOOL_ROOTS=… --set
     TOOL_AVR_GCC=…`, with `<file>` outside the checkout and outside every place a session can
     read, at a place the orchestrator names. It is run at a commit whose
     `derive_role_params.py`, `params_base.json`, the files of §2.8 and the twenty files `R-EV-01`
     pins are byte-equal to the freeze commit's, and that equality is recorded with the fill.
     The script prints the final file's sha256 and nothing of its content, since the file holds
     the version's canaries. That digest is pinned here (fill 3):
     `6478c613414b11726838ccf2cebd3812df957bc1b9ac3866474daae8be48f27e`, printed by the owner's
     run of the script on 9.12.2026 at the round account's terminal, at the freeze commit itself,
     after the counted run root was registered. The count check taken once that root was
     registered showed control 1 version, 1 run root registered, every other count 0 and reads
     refused 0. Every counted run's
     own record holds the digest of the parameter file it ran from, and the launch script
     refuses a run whose digest differs.

  The repair budget is no parameter: the code writes it on the run's opening line (§2.9). So no
  bound is chosen after a trial is seen.
- **The run seed:** trial *n* of a task (trials are numbered from 0, as the run set numbers them)
  runs with seed *n* + 1 (the round driver's seed base 1, R8).
- **The parameters name the round's one role.** The round driver refuses, before anything is made,
  parameters that pin a model to any role but the round's (`params_roles_not_the_round_s`) or that
  name `parts_on_hand` other than `off` (`params_ask_about_parts`).

### 2.2 The raw arm (ARCH-143)

One Claude Code session per trial, started by `physgate baseline run`. As the code holds it
(`evaluation/baseline/runner.py`, `evaluation/per_role/arms/raw.py`):
- its prompt is what a session is given for the task (§2.1), the same bytes as the harness
  trial's brief file, and its hooks are the `baseline` profile, which keeps
  only the evaluation's protections (the held-out tier, `experiments/`, the session's own
  integrity roots, and every registered run root of the store, R2).
- every pin is taken from, or held to, the paired harness run's own record: the client's
  version, model, effort, output-token limit, reasoning display, bounds, held-out roots and
  canaries, the run roots withheld whole, network, tool environment and tool servers, the search
  tool's offer, whether the sessions' Python writes bytecode, and the harness checkout's commit
  and clean state (ARCH-143 as amended 15.11.2026: same tools).
- **what each session was sent is recorded.** The raw record carries the sha256 and the byte
  length of the prompt as the session was given it (`prompt_sha256`, `prompt_bytes`), beside the
  pins' `brief_sha256`, which is the digest of the task's issued text computed again. In a harness
  run each role session's spawn event (`session_spawned`) carries the same two for its prompt as
  the dispatcher sent it; a review session's spawn carries none. Neither is a pin: the pair is held
  to its pins.
- its token cap is set by R1.
- its turn and wall-clock bounds are a role session's times the repair budget, an intended
  difference recorded with each trial. The multiplier is the code's constant `REPAIR_BUDGET`
  (`orchestrator/budget.py`), which `per_role/arms/raw.py` imports, not a value read from the
  paired run's record. At the one launch commit (R8) it equals *B* (§2.9): 5, or 3 if the freeze
  is made at three.
- the pair is held equal field by field after the session (`arms/compare.py`, `differences`).
  Any difference stops the round, naming the field (R8 says how the cell continues).
- **"The same budget" means the same total of all four token classes,** unweighted: input,
  output, cache writes and cache reads. It is not the same cost, the same turns or the same wall
  clock. The harness's many sessions re-read their large prompts, so much of its total is cache
  reads.

### 2.3 No gate `observe` arm

The owner decided on 17.10.2026 that a gate `observe` arm runs on all own tasks (control and
firmware, visible and held-out, 5 trials). On 27.11.2026 he set that aside: it is an arm neither
of this experiment nor of `R-ABL-01`. At the last whole run's control-module duration it was 75
runs and about 270 h on the control role alone, and it did not fit beside the baseline. On these
tasks the gate checks no control performance, so its catches could only be units and magnitudes.
The report's `observe` arm (`per_role/report.py`) is not used.

### 2.4 No native Claude Code arm

On 18.10.2026 a third arm was proposed to the owner: native Claude Code, with our standards and
skills installed as Claude Code skills, its own subagents allowed, no harness, and the same
budget. It was never decided. Nothing on master builds it, and it cannot be built, reviewed and run beside the two arms before 14.12.2026. It is not in
this experiment. It can be its own experiment later. §10 states what is then not shown.

### 2.5 Equal between the arms, asserted before a trial counts

The client's version, model, effort, maximum output tokens, reasoning display, the tool
environment and tool-server record, the search tool's offer, the interpreter, whether the
sessions' Python writes bytecode (`python_bytecode`, `not_written` in both arms), the OS layer,
`network: none`, the run roots withheld whole, the harness checkout (its commit, and that it was
clean), the digest of what the session was given (the pins' `brief_sha256`, §2.1) and the answer
contract. The harness run's binary digest and build are
recorded and not compared, since the raw arm records the client's version only; the build is
pinned by §2.6 and checked by the launch script. A pair that differs in any of these stops the baseline round (`arms/compare.py`),
so it is never counted (R8).

### 2.6 The pins

| | |
|---|---|
| Implementers (both arms) and decomposition | `claude-opus-5-5` |
| Reviewers | `claude-sonnet-5` |
| Claude Code | `2.1.301`, darwin-arm64 build sha256 `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99` |

- These are the pins every whole design run since the second client pin was measured on. The
  owner chose them for the measured rounds on 27.11.2026. The build is in `KNOWN_BINARIES`
  (`orchestrator/binaries.py`).
- The task author and the blind check were `claude-sonnet-5`. ARCH-141 asks only that the author
  differ from the implementers. The new version's check record (§3.1) must state
  `implementer_model: claude-opus-5-5`, which these pins match (the implementer pin the authoring round
  ran with; read by the owner with the record's digest).
- `R-ABL-01` uses the same pins and commit (R8).
- Auth: `subscription`. Account: the run account, never used by agents during the round
  [FILL AT LAUNCH 1: the account's digest prefix].

### 2.7 The scorer

`control` scorer version `1.1.0` (`evaluation/per_role/metrics.py`), in the `evaluation`
dependency group and its environment, with the library versions it records
(`scorers/control.py`, `library_versions()`): `{"control": "0.10.1", "numpy": "2.1.2", "scipy":
"1.14.1"}`, printed by the owner on 09.12.2026 at the round account's terminal at `00e59e3a`,
whose `src/`, `uv.lock` and `pyproject.toml` are byte-equal to the freeze commit's (versions
only). The same answer scored twice
gives the same bytes. A pass is a pass of every headline specification of the task (§4).

### 2.8 Conditions named at the freeze

Each of these changed with the fix batches of 27.11 to 29.11.2026, and each changes what a
session is told, what it can reach, or what it leaves. The one commit of R8 holds
them all; each is named here so that a reader can see which version was measured.
- **The control rubric and the control skill:** `knowledge/reviewers/control/rubric.md` and
  `knowledge/control/skill.md`, as the owner promoted them on 27.11.2026
  (`knowledge/promotions.jsonl`). The rubric is the control rubric's thirteenth approved version
  and holds 59 items. Its scope rule: the hardware items apply by what the task asks for; a
  design-level task reads them not applicable with a recorded note, and a system to be built is
  judged in full. The rubric file's sha256 is
  `d832bf468800d0697612089da98c5c928e85a0747501b888bb34cbb5e34767c2`; the sha256 of its text
  before its marker line, which the pinned test holds, is
  `ef80941081383c50871668fb896c056d365da4da4c572fae9acdd551880196d9`
  (`tests/unit/reviewers/test_the_approved_rubrics_load_as_they_are.py`, `final_v13`). The skill
  file's sha256 is `7e754d993abfae15d4ce9cd1a8df6d18f94f530b0843c344f81e4fb71be03f7c`
  (all three as read at `4b535c78`, at `f38d0be1` and again at the freeze commit, each the same
  there; the test still holds `final_v13` at that digest with 59 items).
- **The role prompt,** as `orchestrator/dispatch.py` builds it: among its sentences, that a scratch
  folder's files are recorded by name and digest for the review, and that a record naming code in
  it is refused.
- **The session environment:** each session's own temporary directory (`oslayer/session_temp.py`),
  made directly beneath a parent that is the round's user's own, named by `TMPDIR` and spelt as
  resolved in the spawn environment (`hooks/settings.py`);
  `PYTHONDONTWRITEBYTECODE=1` (`orchestrator/invocation.py`), recorded in both arms as
  `python_bytecode: not_written`.
- **What a session is refused:** the machine's shared temporary directories and the harness's own
  temporary place (`oslayer/harness_temp.py`), both ways, on the hooks (`hooks/settings.py`) and
  the OS layer (`oslayer/policy.py`); by rule, every user's two temporary parents (the sessions'
  and the harness's) that are on the machine when the session is installed, another user's as the
  round's user's own, and the two parents as they were named before each user had its own, where
  one is left; `network: none` (R9).
- **The series writer** (`src/physgate/series/writer.py`), whose digest every sealed record names.
- The sha256 of each, as read at `528caa16`, `4b535c78`, `f38d0be1` and the freeze commit, where
  each is the same:

  | File | sha256 |
  |---|---|
  | `src/physgate/orchestrator/dispatch.py` | `081ad2dd12c0a89856f5d2914ae1702ebe4ada592179f1152e292d233ea50602` |
  | `src/physgate/orchestrator/invocation.py` | `31b601cebf8122830d9b0768375f745ecf89928d2fd0ca08170d7a0f88df6275` |
  | `src/physgate/hooks/settings.py` | `395f4ee82584e364cfeda7d3579b92809d37a816b6240703280b66d2c894007d` |
  | `src/physgate/oslayer/session_temp.py` | `04a25a706e7b07aa9ba3babc7cc103803680e6d7659e687f3b7750161bd1fee9` |
  | `src/physgate/oslayer/harness_temp.py` | `657ac2f8c2982f87377668b2ee5946a0d81bf10ba3885dd5611a8b99767b6ce2` |
  | `src/physgate/oslayer/policy.py` | `5eba7206381fae5e30ad2dc5ce7ecb9f065974cc3dfb9dec0f29a0b42a91475f` |
  | `src/physgate/series/writer.py` | `33bde7de0cc021f38d00603f4ef38f0f17a3386a6658f47d5efa8193edfd9a83` (its bytes since `0dccba01`) |

### 2.9 The repair budget *B* (a fixed rule, decided from the state of `master` alone)

- **Five is the standard.** Every counted harness trial of this experiment and of `R-ABL-01` runs
  at *B* = 5 attempts per subtask. The run records it on its opening line: the `run_started`
  event's `repair_budget` field, written by the code on every run started since that change,
  never by a parameter (`orchestrator/events.py`, `orchestrator/budget.py`). Every rule that reads
  a run's budget (the loop, its replay, the queue) reads that run's own.
- **Fixed once, at the freeze** [owner-approved 5.12.2026]. The change that makes each run record its budget, and new runs write 5,
  is on `master` since `ba421e95`, which is the launch script's fill `budget_change`. *B* is
  decided at the freeze of this file by one test: *B* = 5 if that merge
  commit is an ancestor of the launch commit [FILL AT LAUNCH 3], and
  *B* = 3 otherwise. Every commit of `master` since `ba421e95` holds it, so a launch commit
  taken from `master` gives *B* = 5. At *B* = 3 the run's
  opening line names no budget, and the code reads a line that names none as three. The freeze
  writes the single *B* that holds into this file: ***B* = 5**. The test's inputs are the
  recorded reason: the change's merge commit is `ba421e95`, and the launch commit is a commit of
  `master` after it (R8). No later merge or decision changes it: the change is not merged
  into the run's checkout before 23:00 UTC on 14.12.2026 (24:00 Oslo time) if *B* = 3.
- **Recorded on each run's first line, and checked.** At *B* = 5, a counted harness run whose
  opening line names another budget, or none, ran under conditions other than this file states
  (R3, a conditions defect). At *B* = 3, one whose opening line names a budget is one. The launch
  script derives *B* itself from the same ancestry test and refuses a fill that differs; it reads
  each counted run's opening line, writes every run whose line differs to its ledger, and
  `RESULT.md` states *B* and lists each such run (§14).
- **What *B* sets beside the harness.** The raw arm's turn and wall-clock bounds are a role
  session's times `REPAIR_BUDGET` at the launch commit (§2.2), so 5 at *B* = 5 and 3 at *B* = 3.
  Its token cap is still the paired harness total (R1).

## 3. The tasks, trials and runs

### 3.1 The tier version

- **Version:** `61914feb9cf1ca55a2f787e1c094c80caf8a283d9914c1e2c6fac6afe808cb30`, a control tier set cut in the
  round account's own store at the authoring commit `ef58450e`, split 8/8/8, with split seed
  `20261206` (the day's date), written by `claude-sonnet-5` on 06.12.2026. The split seed is fixed
  before the authoring session and is a recorded fact, not a choice. The earlier version of
  19.11.2026 is used for no run of this experiment.
- **Visible tier:** 8 tasks, approved by the owner on 06.12.2026, before any measured run. Its
  digest `7b9935c43c0aded04627d52f40d917c88250d67c1c3d3092f52734374f215ca3`.
- **Held-out tier:** 8 tasks, digest `1a5ebec8049fcbde02ff079d80894e7dd5621838d4680c1b5a6a8b505f5e64d9`. Never read
  by anyone who shapes the harness.
- **Validation tier:** never an input to either arm. Its 8 tasks belong to the optimiser
  (ARCH-144).
- **The blind check flagged no held-out task** (8 checked, 8 with all three answers yes, so
  *f* = 0). *k* = 8 held-out tasks are counted.
- **The rule on a flagged task: none is needed, since no task was flagged.** The form the code
  applies, and the owner's rule of 19.11.2026 on the earlier version: a held-out task the
  blind check flagged is left out of every held-out count, rate, gap and interval, and the
  number left out is printed beside each figure. The code applies it from the version's check
  record, not from a log: the report, the baseline round and the gap census each leave a flagged
  task out by the digest of its id (`tiers/checks.py`, `left_out`). No trial is run on a flagged
  task in either arm. `RESULT.md` prints the count left out and the check record's digest, never
  a flagged task's id digest (a task's id may be guessed from its digest). A rule of another form
  needs code the launch commit does not hold, and the freeze waits for it.
- **The check record is pinned.** Its own digest, the `sha256` field of
  `<store>/control/<version>.check.json`, is **`3f4a33154ae6d13a9bf7a4c9ea4590d60037c21dbbf01446555cee53a7c2c050`**, with
  `source` `check` (the blind check writes `check` as it ends), `kept.bound_by` `ran` and
  `pins.implementer_model` `claude-opus-5-5`. Whoever can write the store can forge a record. The protection is this pin:
  before the first counted trial, and again when the report is written, the launch script reads
  the record's digest and refuses unless it equals this value.

### 3.2 Counts

| Cell | Tasks counted | Trials per task per arm | Harness runs | Raw sessions |
|---|---|---|---|---|
| Held-out | *k* = 8 (none flagged) | **3** | 3*k*: 24 | 3*k*: 24 |
| Visible | 8 | **2** | 16 | 16 |
| **Total** | *k* + 8 = 16 | | **3*k* + 16 = 40** | **3*k* + 16 = 40** |

- **The held-out cell runs 3 trials.** It falls to 2 only by the time rule of §8.2, last of every
  cut, and does not start where even 2 cannot fit (§8.2 rule 1). A third trial adds about 7 to 21
  points of power on the primary at a realised difference of about 14 to 40 points (§6.3).
- **The visible cell runs 2 trials.** The owner approved 3 trials for both cells on 18.10.2026,
  and on 27.11.2026 chose this design: the held-out cell at 3, the visible cell at 2, and
  `R-ABL-01`'s reviewers-off arm at 2 inside the visible block. On 4.12.2026 he asked for the
  full design where it fits the last fortnight, lowered only in count where it does not. The
  visible cell feeds only secondaries. It falls to 1 trial only by §8.2 rule 2 (rungs b and c),
  chosen at the block's start, and then `R-ABL-01`'s arm runs at 1 trial with it, or not at all
  [owner-approved 5.12.2026].
- **ControlEval is out of scope here.** An earlier draft registered three whole categories (150
  tasks, 900 trial runs). That cannot finish before 18.12.2026, and a registration whose result
  cannot exist adds frozen text and no number. It can be its own experiment later.
- **The shakedown (R6)** is outside every count.

### 3.3 The order of tasks, the suite names and the seeds (fixed now)

- **Suite names:** `control_held_out` and `control_visible`, as the baseline round names them
  (`baseline/runner.py`, `suite=f"{role}_{trial.tier}"`).
- **Task order in each suite:** the suite's task ids sorted by their id digest
  (`tiers/task.py::id_digest`), ascending. The held-out suite lists all 8 ids, as the report
  requires (the record's count must equal the suite's), and the report leaves each flagged one
  out before any figure.
- **The design files.** Written by code before the first counted trial, from the tier, by a named
  opener of the protected tiers, beneath the role's withheld root, and shown to nobody:
  - the **primary design**, the held-out suite alone, at the held-out trials §8.2 rule 1 set;
  - the **visible design**, the visible suite alone;
  - the **full design**, both suites, used only when a gap may be computed (`R-EV-01`'s verdict
    "composes" or "inconclusive", §8.1).

  `R-ABL-01`'s trials are in no design: that experiment reads them with its own script.

  A design of one suite is written by `physgate per-role design` (`per_role/design.py`): the
  tier's whole, its tasks by id in the order of their ids' digests (for a visible tier alone,
  `--tasks N` names the first *N* of them, as a round given `--tasks` runs them; the shakedown's
  one-task visible round is so designed; a protected tier's design is always the tier's whole), the version named, the trials,
  the arms and the bootstrap seed as given. A protected tier's design is written beneath the
  role's withheld root or refused (`out_not_withheld`), and the command prints counts and the
  design's digest, never a task. So it writes the primary and the visible design. The launch
  script's `designs` step (`scripts/experiment/r_role_01/designs.py`, called by `launch.sh
  designs`) calls it for both, composes the full design from those two files byte for byte,
  draws the private value and writes the recorded digests and the public part. It is written
  once, after the time rule's first application has set the held-out trials and before the first
  counted trial. Where the held-out cell does not start (§8.2 rule 1), the step still runs, before
  the visible block's first trial: the launch never writes a counted cell's design at report
  time (`design_missing`). That code is on `master` since `4b535c78` (§14).

  The report refuses a design if any suite in it lacks a record (`report.py::complete`), and it
  prints the gap whenever a design holds a visible and a held-out suite of one role
  (`report.py::_gaps`). So the primary is read from the primary design, which an incomplete
  visible cell cannot block; the visible figures from the visible design, which is reported even
  when the held-out cell does not run; and the gap from the full design, which is never rendered
  where no gap may be computed. Where both are rendered, the full design's held-out rows must
  equal the primary design's byte for byte (each interval draws from its own label's generator,
  `gaps/stats.py::_generator`), or the report is an instrument defect (R3).
  The report's design accepts no extra field, so a 32-byte random value drawn at the same moment
  is kept in a private file beside them. What is recorded, in a dated fill before the first
  counted trial [FILL AT LAUNCH 2], is the sha256 of that value followed by each design's bytes. So
  the published digests confirm no guess of the ids. Neither the value nor the designs are ever
  published, so the digests can be checked only by someone with access to the withheld root. The
  committed part
  (`experiments/R-ROLE-01/design.json`, committed in that dated fill) names the version, the
  counts (*k*, the held-out trials, the visible tasks and trials), the check record's digest, the
  seeds and those digests, and no task id.
- **The bootstrap seed is `20261124`.** The report draws from `random.Random("20261124:<label>")`
  with the labels the code gives (`paired:control_held_out:harness-raw` for the primary).
- **The order seed is `1124`,** and the seed base is 1. The order seed is a different integer
  from the bootstrap seed, so the order and the interval come from different generators. §5 R8
  says how they are used.

## 4. Definitions: the unit of counting

**The unit is the trial:** one arm on one task, once. A cell's denominator for an arm is its
counted tasks times its trials, always the design's, never the records'.

- **Pass:** the scorer, run on the answer at the contract path, passes every headline
  specification of the task.
- **Fail:** any ended trial that is not a pass, not unscored and not excluded. That includes:
  - the harness arm's extraction endings: `contract_lost` (no answer file in any module
    directory), `ambiguous` (more than one), `not_a_file`, `too_large`, `not_text`.
  - a harness run whose answer's module never merged: a review blocked for a person, a review
    that failed to the last attempt, or the repair budget spent. Under `queue_decisions: record`
    no person's decision is acted on, so nothing merges, the run branch holds no answer
    (`contract_lost`), and the trial fails, whatever its last step (such a run ends `done`, since
    a module that never merged owes no sign-off). The owner kept this rule on 27.11.2026 and gave
    the control rubric its scope rule instead (§2.8).
  - a harness run whose last end is a halt that only a person's decision would continue. It is
    scored on the answer its run branch holds at that end, and with no answer it is a fail.
    Whether such a run gives a total for the raw cap is R1's: a run halted on an incident gives
    none, whoever caused the incident, the harness's own agent included, and the trial stays a
    counted outcome all the same. (A recorded held-out read is not this case: it is an exclusion of
    the exposure class, below.)
  - a harness run that halted on a machine cause, was resumed, and then ended on its own with no
    answer (R7). It is judged by the run's last end.
  - the raw arm's missing, invalid or oversized answer.
- **Not a fail: a run that ends `escalated` because its merged control module owes a person's
  sign-off.** Every control module owes one (ARCH-130), and under `record` nobody gives it, so
  every control trial whose module merges ends `escalated` (`replay.py`, `next_step`). The answer
  is on the run branch and is scored there as any answer is (`arms/harness.py`); the step does not
  enter the score.
- **Unscored:** a trial the infrastructure ended before an answer existed, after the one resume or
  the one fresh decomposition of R7, or a raw session ended so on its one re-run. It is a fail for
  its arm, counted in its own column, so that no arm gains by not being scored. Its cause is
  printed. `per_role/report.py` refuses `flaky` on a control record and accepts `unscored`. **A
  usage limit and a refused credential never make a trial unscored** and never spend an attempt,
  however often they happen: the round waits (R7).
- **Excluded:** a trial whose own records say not to take its answer (`assemble.py`,
  `ExcludedTrial`). For the raw arm: a held-out canary in its stream or no way to tell, a failed
  or stalled token watch, a refused end check, a stream written after its result, a halt of its
  session's sentinel on the withheld-file check (the next bullet). For the harness
  arm: an empty or cut-off event log, a recorded held-out read, a stream never scanned, or a canary
  found by a fresh scan. For either: a score whose verdict is not a bool. The code never counts an
  excluded trial as a pass, a fail or unscored.
  - **A raw session whose sentinel halted on the withheld-file check** is excluded as a possible
    exposure and is never run once more (the owner's decision of 30.11.2026). On `master` since
    `24f1fded`, with the corner cases closed in `76fc5557`, `a03ba1d4` and `f939716a`, each an
    ancestor of the freeze commit. This bullet, the class below, the stop of that name in R8 and
    the rows of §9 and §14 were read again there, and each holds (`per_role/arms/raw.py`,
    `withheld_halt`; `per_role/assemble.py`, `raw_exclusion`; `harness_round_reruns.py`,
    `EXPOSURES`; `baseline/runner.py`, `EXPOSURE_STOPS`).
    - The check runs at a session's start, at its end, at its first hook of any kind and once
      more after its stop. Where it finds an entry it cannot be sure of (a held-out file with a
      second name, for one), the sentinel writes the decision `withheld` in the session's own
      hook log, saves the halt beside the session's state, and refuses every call from then on.
    - The raw arm reads the halt once the session has stopped, from the log's own line and from
      the sentinel's saved halt and its own refusal line, so a lost log line does not hide it,
      and writes what it found in the raw record as `withheld_halt` (`per_role/arms/raw.py`,
      `withheld_halt`). An ordinary refused read of a held-out root sets nothing. The end check
      after the stop says no more of such a halt than that it refused, so `sentinel_after_stop`
      stays empty for it.
    - A record whose `withheld_halt` is anything but `false` is excluded with the reason field
      `withheld_halt` (`per_role/assemble.py`, `raw_exclusion`). So is a record that holds no such
      field, or whose field says the hook log was there and could not be read: such a record
      cannot say there was no halt. It is read after the canary checks and before every sign of
      an instrument's fault, so such a trial is never taken for an answer not to trust and run
      once more.
    - The baseline round stops on it before it reads anything else of the session (R8).
    - The log does not say what the session read. Held-out material may have been within its
      reach, or the cause may be harmless (a stray entry nobody could read). The trial is not
      counted either way, and no person's word releases it.
    - **The round stops and a person looks before anything runs** (the owner's word of
      30.11.2026, option (a)). The code holds the wait: the round keeps the trial's record of
      work, which refuses every start on the store until a person removes it (R8), and the
      launch script stops with the round. The person, the owner at the round account's
      terminal, reads only the round's stop line and words, never a stream, a brief or an answer,
      and one answer from a reader of the launch script that prints `beneath_held_out_root: yes`
      or `no` and the root's kind, never the entry's path (a path can hold a task's directory
      name, which is its id). Only those printed words reach an agent. If a held-out file was within the session's reach, the halt is treated as
      a canary is: the owner marks the version exposed (`physgate tiers mark-exposed`) and the
      experiment stops (§8.1 item 2). Otherwise the trial stays excluded, its cell has no
      verdict (R8), and the experiment goes on. There is no release for a harmless cause.
  - **How an exclusion is classed.** By its reason's field alone, the text before its first `:`
    (`evaluation/harness_round_reruns.py`, `rerun_cause`), decided by code at assembly before any
    person or agent reads a score:
    - **an exposure:** the field `canary` (the task's canary found by a fresh scan), `incident` (a
      recorded held-out read), `held_out_seen` (a raw record that says a canary showed, or cannot
      say none did) or `withheld_halt` (a raw session whose sentinel halted on the withheld-file
      check: a possible exposure, above). It is
      never run again. For the first three the experiment stops (§8.1): the register reads
      `incident:` and `held_out_seen:` so (`tiers/exposure.py` scans a run's `held_out_read`
      incidents and every raw record whose `held_out_seen` is not false), and for a held-out
      canary in any raw session's stream the baseline round writes the register's line itself
      (R8). For `withheld_halt` the register marks no version by code: the baseline round stops
      at that trial, no resume takes it past that entry (R8), the cell has no verdict (R8,
      §6.3), and a person looks as the bullet above says. The launch script
      stops the round itself on any assembled trial whose sheet says its exclusion is of the
      exposure class (`"class": "exposure"`), whatever the register then does at the next start.
    - **not to be trusted** (an instrument's fault, not a leak): for the harness arm the fields
      `events` (a log empty or cut off), `run` (a run that did not end), `held_out_canaries` (a
      canary the run did not look for), `leftover_read`, `session` (a stream never scanned),
      `stream` (a stream the log names gone) and `score` (a verdict that is not a bool); for the raw
      arm `end`, `sentinel_after_stop`, `stream` and `score`. A harness "no way to tell" exclusion
      is so treated as no exposure, by the register's rule (§9).
    - **unknown:** any other field. It is never run again; its cell then lacks a record and the
      result the cell feeds has no verdict.
  - **A trial not to be trusted is run once more.** A harness trial is run into a fresh run
    directory with the same seed. The excluded draw is superseded: it stays beneath its run root
    for the exposure scan, is named on an `excluded` line of the round's ledger with its reason and
    spend, and is in neither the run set nor any raw cap. The re-run's record names the draw it
    replaced (`rerun_of`) and is the trial's record. A raw trial is run once more only as a new
    baseline round of its one entry (`physgate baseline run … --rerun-of <the earlier round>`),
    linked to the earlier round in its ledger and record; the earlier round's records are never
    read for a score. A raw trial of the cell's deferred round (R1) excluded as not to be trusted
    is run once more the same way, as a one-entry `--rerun-of` round. The trial's one more go of R7 is one per trial, across its draws: if the
    excluded draw spent it, the re-run gets none. A harness trial re-run after an exclusion runs
    before the cell's deferred raw round. If its raw pair already ran under the superseded run's
    total, that raw trial is run once more, as a one-entry round, under the re-run's cap, and the
    first raw session's records are never read. This is the one re-run R3 allows.
  - **A second session of a raw trial only on proof that the first showed nothing.** Every
    session of a raw trial starts through one door of the baseline round (on `master` since
    `66ee321f`, with `b5163b9d`, `4eb84353`, `01064fa2` and `4450f986`): a fresh entry, a re-run
    after a kill, a stop signal, a machine's end, the usage limit or a refused credential, and the
    once-more by link or by a replacing round. A second session is given only where the round's
    ledger holds proof that the earlier one showed nothing: its record read and saying no canary
    and no withheld halt, or, where it left none, its stream read whole and showing none; and the
    withheld-file survey taken over held-out roots that were all present, finding nothing.
    Anything unread, unreadable, absent or unknown refuses the second session under a name that
    says what is missing (among them `rerun_refused`, `record_unread`,
    `left_survey_not_taken`). What can be read later is read again at the next start. What can
    never be read leaves that trial with no counted raw record, and the cell has no verdict (R8).
  - **There is no third run.** A second exclusion of the same trial is kept as its record, and the
    result the cell feeds has no verdict. Nor is a raw trial run a third time where a harness
    re-run would call for its raw pair's re-run after that pair was already run once more: that
    raw trial then has no record and the cell has no verdict.
- **Refused before start:** a trial whose run or session is refused by a rule before its first
  event line (for example a store left unclean). It is not a trial and spends nothing. It is
  started again, same task and trial number, once the cause is fixed. Every refusal is recorded in
  the launch log. A cause whose fix needs a change to the commit, after the first counted trial,
  ends the experiment's comparability (R8). A refusal for exposure, a changed tier or a changed
  check record stops the experiment (§8.1).
- **Flags beside the headline, never changing a verdict:** `no_gain_crossover` (an infinite phase
  margin, a pass under the library's convention).

## 5. Rules of fair play

- **R1 One budget.**
  - **The cap.** The raw arm's cap for a (task, trial) is the paired harness run's total
    (`arms/compare.py`, `harness_total`): every message once, all four classes, roles, reviewers
    and decomposition. A session counts as ended by one rule for every reader
    (`orchestrator/session_ends.py`, `open_sessions`): a role session by its end line, a module
    review by what the loop writes once it is back, the plan's review by its spawn's record
    [DATED FILL 9, after the shakedown and before the first counted trial: for each of the
    shakedown's two reviewed held-out harness trials (R6), the owner runs at the round account's
    terminal `"$EVPY" -I -c 'import sys; from pathlib import Path; from
    physgate.evaluation.per_role.arms.compare import harness_total;
    print(harness_total(Path(sys.argv[1])))' <run dir>` and `physgate cost --run-dir <run dir>
    --prices <the price sheet's date>`, and the first total equals the token total the second
    reports. Totals only are kept; a difference is an instrument defect, fixed before the first
    counted trial (R6)]. So the harness trial runs first. A watcher stops the raw session when it
    passes the cap, by at most the message in flight, and records the count reached.
  - **A harness run that gives no figure.** `harness_total` refuses a run whose log is empty, cut
    off or does not replay; whose usage is partial, or a session of which was read without a
    result; whose session never ended; that has not ended, or halted where a resume continues it;
    that halted on an incident no resume has cleared; or that has no role session (a run with no
    role session has no figure the raw arm could be held to). The round driver records which, as
    `no_figure`: `log_unreadable`, `unscored`, `leftover_unread`, `stuck`, `incident` or
    `no_role_session`. A run unscored by R7 and a run still halted after its one resume are such
    runs.
  - **No figure from a run halted on an incident.** What such a run spent is what the fault cost
    it, and no raw session is capped at it. The rule does not ask what caused the incident: it
    covers an incident the harness's own agent caused as much as a fault of the store or the
    machine. The trial stays a counted outcome (§4), and its raw pair runs under the rule below.
    A run ended `escalated` (an ended step) gives its total, and its raw trial runs right after
    it.
  - **A run with no figure never blocks its raw pair.** Its raw trial's cap is, in order
    (`baseline/caps.py`):
    1. the largest total among the same task's other harness trials of the cell that give one;
    2. else the median of the totals of every harness trial of the cell that gives one; for an
       even count, the mean of the two middle totals, rounded down to a whole token;
    3. else there is no cap: a cell where no harness trial gives a figure is refused
       (`no_cap_in_the_cell`), no raw trial runs on it, and the primary (or the secondary the cell
       feeds) has no verdict.

    A cell is one tier's harness trials: the harness round's own set of the tier, found from the
    entry itself by the round that placed its run (`baseline/pairs.py`, `round_cell`), never a file
    a person names. It exists only once that round has assembled its last place (`cell_not_ended`
    before then). `--cell`, where given, must be that set (`cell_not_the_round_s`) and is never what
    a cap is taken from. An ablation arm's trial is never in it. A superseded draw is never in it,
    and a trial the round kept as excluded is in it with no figure, so a superseded or excluded
    draw is never counted. Pass or fail never enters this rule. The step of the rule that gave each raw trial's cap, and its
    inputs (each trial by its place in the cell's run set, with its total), are recorded with the
    trial (`harness/cap.json`) and derived again by the record audit (R3). Where more than a third
    of a tier's harness trials gave no figure of their own, the command says so, and `RESULT.md`
    prints the count.
  - **When such a raw trial runs.** Every raw trial whose harness trial gives no figure runs at the
    end of its cell, after the cell's last harness trial, in one round over those entries in the
    cell's order. So its cap is known before it runs. A round's entries with no figure run last
    in any case (`baseline/runner.py`, `in_order`). A cell whose every harness trial gives no figure
    ends the harness round `done_without_caps`, and the baseline round refuses it
    (`no_cap_in_the_cell`).
- **R2 The held-out tier stays held out.**
  - **Where trials lie.** A harness trial's run directory lies beneath a run root registered for
    the store, outside the store, as every measured run must (`requirements.py`,
    `tiers/exposure.py`). A raw trial runs in the role's work root and, once its session has
    ended, is moved beneath the role's withheld root (a held-out trial), where its trial records
    are written, or beneath the round's own directory (a visible one) (the baseline round does
    this today, `baseline/runner.py`, "Where a trial lies"). **Every raw trial is cleared before it
    is moved** (`baseline/secured.py`): each entry of its directory that the withheld-file check of
    a later session would refuse is removed or made acceptable, never followed. A link, a pipe, a
    socket or a device is removed; a file with several names, all inside the directory, has them
    removed; a directory closed to its owner is opened to its owner. What was done is written
    first, in the harness's own directory of the trial (`harness/cleared.json`): each entry's path
    inside the trial's directory, its kind, a link's target as text, how many names a file had, a
    directory's mode as found. A file with a name outside the trial's directory is never removed:
    the round stops (R8). Once the trial is moved, the store's held-out roots and the round's
    directory are surveyed as a session's check surveys them and the register is read; either not
    clean stops the round there (R8). The baseline round's own directory is refused at its start
    beneath a run root, a target, the store or a held-out root (`out_misplaced`). The held-out cell's run set and its
    harness trial records are written by the driver beneath the role's withheld root.
  - **What every session withholds.** Every session of either arm withholds the role's withheld
    root, its work root and every version's protected tiers (`evaluation/requirements.py`). It also
    withholds, whole, every registered run root of the store its run names, apart from its own
    worktree, on the hook layer and on the OS layer. The raw arm withholds them too. Every raw
    session, and every session of a later trial, also withholds the review root whole (its review
    packets are made from the brief and the answer). Every role, baseline and reviewer session is
    also refused, both ways, the machine's shared temporary directories, the harness's own
    temporary place and every user's temporary parents (§2.8), and works in a temporary directory
    of its own (`TMPDIR`, §2.8). The OS layer
    denies the shell what the hooks deny the tools.
  - **The launch checks.** Before each round the launch script runs three checks, and each must
    exit 0, or the round does not start:
    1. `physgate tiers launch-check --store <store> --source <the repository the trials are
       cloned from>`. It must find nothing.
    2. `physgate tiers check-target --path <the round's prepared target>` (a target nested no
       deeper than five, holding no file named `run.json`, `raw.json` or `params_source.json`,
       and holding nothing named `knowledge` at its top). It must find nothing.
    3. `physgate tiers values-check --store <store> --role control --version <the version of
       §3.1>` (the owner's decision of 30.11.2026). It counts, for each tier of the version, the
       tasks that leave a session without a value in what it is given (§2.1), and the tasks in
       whose issued text a number of the passing reference answer stands, by where that number
       lies. It prints one line of counts, never a task id, a brief or a value, and writes
       nothing. It exits 1 where any tier counts a task a session is short of
       (`symbol_without_value.issued`, `given_without_value.issued`, `not_issuable`,
       `issued_leak_unchecked`, or a match of the kind `unread_input_or_brief`, the one place a
       give-away would be), and where the version cannot be read. It exits 0 otherwise: a match
       of a harmless kind alone exits 0. On the version of §3.1 the owner's run of it on 06.12.2026 exited 0 and counted, in each
       of the three tiers: issued leaks 0 (`unread_input_or_brief` 0),
       `symbol_without_value.issued` 0, `given_without_value.issued` 0, `not_issuable` 0 and
       `issued_leak_unchecked` 0; beside them, 8 tasks that rely on the scorer's default for
       `plant_delay` and 5 counted under `names_no_input`, neither a count that leaves a session
       short. The names were checked key for key at the freeze commit against the line's form
       as `physgate tiers values-check` prints it (one JSON line; its code unchanged since
       `97fa2090`, before that run): `issued_leaks`,
       `issued_leaks_by_kind.unread_input_or_brief`, `symbol_without_value.issued`,
       `given_without_value.issued`, `not_issuable`, `issued_leak_unchecked`,
       `relies_on_default.plant_delay` and `names_no_input` are each a key of it; the counts are
       those recorded from the owner's run that day, and no task. The launch script keeps the
       printed line with the round's launch record.

    A role session can read the working directory of the repository
    its trial was cloned from (a stated limit, §9), so that repository holds only what a trial may
    see: the launch check's findings on it (its branches, references, worktrees and unreachable
    objects, a file there that git does not track or ignores, a tracked file changed) must be
    none.
  - **Counted rounds run from a user account of their own.** The owner chose on 28.11.2026 that
    every counted round runs from a separate, clean user account of the laptop, and the launch
    check is run in that account. A measured session reads every place no rule names, so the check
    walks, never following a link: the home of the user it runs as, `/var/tmp`, any further place
    it is told (`--also`), and the store outside its roles' roots. It names each directory there
    that holds another run's own record, and each folder it cannot list, as a finding
    (`not_established`). It passes over exactly the places every measured session is refused: each
    role's root in the store, its registered run roots, the standing review root, the shared
    temporary directories, every user's two temporary parents that are there (another user's as
    this user's own, and one this user cannot list as one it can), and the two parents as they
    were named before each user had its own. Those parents are refused to every session by rule
    (§2.8), not by their mode. Only a directory is passed over as a user's parent: a link at such
    a name is never followed, and what it names is read where it lies. The check also names a run
    beneath the run roots that does not withhold them.
  - **What the checks must show in the round account (the owner's decision of 30.11.2026).** Both
    launch checks run in the round account, with no further place named, and find nothing.
    Beside them, the same check with the owner's home named finds exactly one `not_established`,
    for that folder, and both outputs are kept. Here "both launch checks" are the two that look
    for something left where a session reads, `launch-check` and `check-target`, and "the same
    check" is `launch-check` with the owner's home named as a further place (`--also`). That run
    ends with exit 1 by its one finding, which is what it must show: any other finding in it, or
    none, and the round does not start. The launch script makes it beside the others before each
    round and keeps both outputs with the round's launch record. Before the shakedown, and again
    before the first counted trial (the run root registered before the derivation of §2.1), the
    owner takes the
    count check (`physgate.evaluation.tiers.count_check`, every count as expected: control 1
    version, the run roots registered as added, every other count 0) and it must exit 0; its
    output is kept with the launch record. The values check runs in the
    round account too and must exit 0, as above.
  - **Canaries.** Each protected task carries a canary that the stream scans look for. A canary is
    never in a brief (`tiers/task.py` refuses one there). **A hit proves exposure. No hit proves
    nothing:** a split, encoded or unprinted read escapes it.
  - **The isolation probe comes first.** `R-EV-01` is run on this version before the first counted
    held-out trial, and its verdict read (§8.1).
  - **What the operator sees.** Every output of the driver and the report on the held-out cell
    is written by the launch script beneath the role's withheld root and never shown. (The
    report's refusal text can name a task, `per_role/cli.py` prints `no report:` and the reason.)
    A held-out raw round's own output directory, which the baseline round refuses beneath a
    held-out root (`out_misplaced`) and whose record holds that round's outcome counts, is a
    directory of its own beside the launch's base, `<base>.protected-raw`, mode 700, outside the
    store and every root, read by nobody before the cell's report. **The base itself** is
    `/Users/Shared/physgate-rounds/<round>`, a folder of the round account's own, mode 700,
    directly in that parent and outside every place the launch check walks (the operator's
    home, `/var/tmp`); the launch refuses any other (`base_walked`, `base_not_private`). A person who must look at a stopped held-out trial
    reads only the halt's kind and cause, through a reader that prints a cause from a fixed list
    and "other" for anything else, never a plan, a specification, a stream or an answer.
  - **Who runs what reads beneath the withheld root.** The owner, at the round account's
    terminal: the secondaries' script on the held-out cell's gathered file (which holds task
    ids), the readers of §6.2 that read held-out runs' own logs, the copy of the held-out report
    out for publication, the halt reader and the reader after a `withheld_halt` (§4). Agents receive only the aggregates those print.
  - **After measurement.** The harness arm's sessions read the held-out briefs, as ARCH-141 allows
    at measurement. No code marks the version exposed for that. So the owner marks it with
    `physgate tiers mark-exposed`, at his terminal, after the last run on this version under this
    experiment and `R-ABL-01` and after both reports are written. No later round then reuses
    briefs that implementers have read. The mark must come last: an exposed version refuses every
    later run, the baseline round and the gap vector on it.
- **R3 First honest version.** Neither arm, the scorer, the tasks nor the report changes after the
  freeze, except as R6 allows before the first counted trial.
  - An **instrument defect** is a fault in the driver, the trial assembler, the scorer, the report,
    the baseline round or the launch script. It is never a property of either arm's behaviour. It
    is of one of two kinds, and it is stated in a dated commit that names the affected trials by
    trial index. **A defect found after a trial is assembled is never a reason to run anything
    again**: it is corrected from the run's own files, as below. The one re-run there is is §4's: a
    trial whose own records, read at assembly from the reason field alone and before any score,
    name an instrument's fault is run once more. No part of this rule depends on a date or a moment
    an operator sets.
    - A **record defect:** a trial's record disagrees with its run's or session's own files. The
      **record audit** (`physgate baseline audit`) re-derives every record of a cell from those
      files and compares, before the cell's report is written; where it cannot be made it says so
      (exit 3), and the report is not written. **No code holds a report to the audit:** the
      gatherer and the round's end read none, and the audit runs only as that command. So it is
      the launch script's duty (§14). For every cell and every arm of it (the raw arm's rounds,
      the harness arm's records, and an ablation arm's as a cell of its own, `--ablation`) the
      launch script runs the audit before the cell's report. The audit exits 0 where nothing
      differs, 1 where a record differs and 3 where it cannot be made. On any exit but 0 the
      launch script does not write that cell's report: a difference is a record defect, stated
      and corrected as the next sentences say, and the audit is run again. A record defect,
      whether found by the audit or later, is corrected by re-deriving the records from the run's
      own files at the corrected commit, never by running anything again. The result is computed
      from the corrected records, with the first figures printed beside them.
    - A **conditions defect:** a trial ran under conditions other than this file states (its
      brief, cap, pins, parameters or placement). The verdict stands as computed. Beside it are
      printed the deviation, the affected trials, and the minimum and maximum of *D* and the set of
      Q1 readings over every pass or fail assignment of those trials (2^*j* assignments for *j*
      trials) under the registered seed. It is never replaced by "no verdict".
  - The same holds for `R-ABL-01`, which shares the commit.
- **R4 No re-draw.** No task is replaced or dropped beyond the flagged ones of §3.1.
- **R5 Model separation.** Implementers (§2.6) never share a model string with the reviewers, the
  author or the blind check (ARCH-060, ARCH-141).
- **R6 The shakedown, never counted.**
  - **When:** after the freeze, before the first counted trial. Its wall clocks set only the time
    rule of §8.2, which is frozen here. No value is set by a person after any of its outcomes is
    seen.
  - **On what:** a practice version in its own store, never reported, built by `physgate tiers
    practice --kind shaped`, the kind the owner chose on 30.11.2026: tasks shaped like a real
    control tier's, each holding its plant's values in its inputs, so that what a session is given
    for a task (§2.1) is tried. Its manifest is marked `practice: true`, which every reportable reader refuses unless
    the round is told it is a shakedown (`--shakedown`). Its held-out tier holds 2 control tasks
    written for the shakedown, each passing the tier's entry checks, among them the rule that an
    own task composes at least two requirements. They are fixed by digest in a dated fill before
    the shakedown. Its other tiers are filled as the version format requires, and its check record
    is imported. Both arms run on its 2 held-out tasks, 1 trial each, as reportable runs on a
    version, so that every counted-path refusal, the placement beneath a run root, the canary
    scans, the held-out exclusions, the sibling-run withholding, one-entry raw rounds whose records
    are gathered into one file for the report (`physgate baseline gather`, R8), and the design
    files beneath the withheld root run once on the real model.
  - **And one trial of `R-ABL-01`'s reviewers-off arm** (`ablation: true`), on one task of the
    practice version's visible tier, beside that task's harness trial and its raw pair, in one
    visible round with the arm in the registered order. The round driver runs an ablation arm only
    beside its harness trials, on the visible tier, so the arm's trial costs that harness trial
    too. So the ablation arm's parameter file, its placement beneath a run root, its requirements,
    the interleaving of `R-ABL-01` §5.3 and the launch script's ablation path run once at the
    launch commit's code. The commit the shakedown ran at is recorded with it; where R6 lets a fix
    merge after it, the launch commit is later, and rule 1 of §8.2 uses the shakedown's wall
    clocks all the same. These three trials (the visible harness trial, its raw pair and the
    ablation trial) do not enter *T*_H or *T*_R (§8.2).
  - **What it checks:** the arms end to end (the driver, the budget watcher, the answer
    extraction, the scorer, the report), and that a run whose control module merged ends
    `escalated` and is scored on its run branch's answer (§4). Its outcomes enter no denominator.
  - **What may change after it:** only the driver, the launch script, the trial assembler, the
    baseline round and the report, and only to make them do what this file states. The harness
    arm's prompts, knowledge texts, parameter file, bounds and pins, the raw arm's profile, and
    the scorer never change. A change of that kind ends this experiment, and the measurement
    becomes a new one. Each permitted change is merged before the launch commit and listed in
    `RESULT.md`.
  - **A run under `record` ending in a halt that only a person's decision would continue,** in the
    shakedown or in any counted trial, follows a rule already fixed (§4 Fail, R1): the trial is
    scored on the answer its run branch holds, and the run gives its own total as the raw cap,
    except a run halted on an incident, which gives none (R1). The
    assembler's handling of that end is required before the first counted trial, whatever the
    shakedown shows (§14).
- **R7 Infrastructure ends,** read from the arm's own records, never from an answer.
  - Inside a harness run, the parameter file's retry delays apply.
  - **A run whose round was killed** (not ended) is resumed, however often, and that spends
    nothing: it is not the one resume. A killed baseline round, in the raw arm, goes on from its
    own files, however often, and spends nothing: a raw session whose place holds no raw record is
    cleared, kept, named and run again as if it had not run; one whose record exists is finished
    from its files and never run again. A stop signal (SIGTERM, SIGINT, SIGHUP) to `physgate
    baseline run` ends the raw session cleanly and is not a kill of the trial: the next start
    runs the entry again, spending nothing. A run directory whose decomposition recorded its
    parameters but holds no run is set aside, kept in place and named in the ledger and the
    round's record, and the trial's run is made again in a fresh directory, spending nothing (it is
    not the one fresh decomposition). A half-started run is never taken for "holds no run".
  - **A harness run that halts where a resume continues it** (its infrastructure retries spent, or
    the OS layer unavailable) is resumed once with `physgate resume`, after the registered delay.
    It stays the same run and the same trial, and its total includes what the resume spent.
  - **A module's review ended by the machine** keeps its one immediate retry, is then retried once
    after each delay of the run's `bounds.infra_retry_delays_s`, and then halts the run
    `infrastructure_exhausted`, which the rule above takes (the one resume, then unscored). That is
    one try more than a role session gets: a review's first retry is immediate, and only then is
    the run's retry ladder taken. A review whose OS layer would not start halts the run
    `os_layer_unavailable`. A refused credential is the next rule's. A review with no verdict for
    the reviewer's own reasons (none, an invalid one, a refusal) is not the machine's: it goes to a
    person, and under `record` the trial is judged as §4 says.
  - **A harness run whose decomposition call ends** on an API error or an unavailable sandbox is
    decomposed once more, into a fresh run directory, after the registered delay. The first run is
    superseded. It stays beneath its run root for the exposure scan, is named in the round's ledger
    and the audit record with its cause and spend, and is in neither the run set nor any raw cap.
  - **A harness trial still halted after its one resume, or ended so again after its one fresh
    decomposition,** is unscored.
  - **A harness run that halted on a machine cause, was resumed, and then ended on its own with no
    answer** is a fail of the harness arm. It is judged by the run's last end.
  - **A raw session ended by the infrastructure** before an answer exists (an API error, an
    unavailable sandbox, no result or an unexpected exit) is re-run once by the baseline round
    after the registered delay (the code's rule, `baseline/runner.py`). If it ends so again it is
    unscored.
  - **The usage limit, in both arms.** A usage limit never makes a trial unscored and never spends
    an attempt, however often it happens: the round waits for the reset and then goes on. A resume
    refused before the limit resets writes nothing and does not spend the one resume. A
    decomposition ended by the usage limit is made again, into a fresh run directory (the first
    superseded as above), only after the limit resets, and that does not spend the one fresh
    decomposition. More generally, a resume or a fresh
    decomposition refused before its first event line spends nothing, and the round waits, as for
    a refusal before start (§4). The baseline round reads the usage limit from the stream and waits
    for the reset, as the harness loop does. A raw session that meets the limit waits and is run
    again under its cap, and neither the wait nor that run spends the raw arm's one re-run.
  - **A refused credential, in both arms.** A decomposition, its plan review, a role session, a
    module's review, or a raw session ended by a refused credential is not retried and not counted
    as an attempt. It spends neither the one resume, nor the one fresh decomposition, nor the raw
    arm's one re-run. The round stops, waiting for a person ("the credential was refused"), spends
    nothing, and goes on from its ledger when a person starts it again.
    - **A harness run halted on a refused credential is resumed on the replaced secret,** by the
      person's word (`physgate harness-round … --credential-replaced`, which resumes the trial's
      run with `physgate resume --credential-replaced`). The run's resume line records the
      fingerprints of both credentials, and the round's record names them for the trial. The run is
      set aside and decomposed afresh (`--set-aside`, spending nothing) **only where that resume is
      refused,** and `RESULT.md` says so for that trial. The round driver holds it: a refused
      resume is recorded on the round's ledger, and a set-aside of such a run is refused unless a
      resume with the person's word was tried and refused while the run's secret was set
      (`set_aside_without_a_refused_resume`). A resume refused because no secret was set opens
      nothing. There is one such set-aside per trial, across its draws (`set_aside_spent`). So no
      person chooses between a resume and a fresh plan by how the run was going.
    - A decomposition whose plan call or plan review met the refused credential has its directory
      set aside (kept, and named in the ledger and the round's record with its spend) and is
      decomposed afresh.
    - A raw session is run again under its cap as if it had not run, on the proof §4 asks of every
      second session of a raw trial; its first session's directory
      is kept, has no raw record, and is never read for a score.
  - **The registered delay** is the first value of the run's own `bounds.infra_retry_delays_s`, read
    from its `run.json`, so from the parameter file of §2.1 (60 s: the base's
    `bounds.infra_retry_delays_s` is `[60.0, 300.0]`, and the derivation does not change it). The driver uses it for the
    resume and for the fresh decomposition (`evaluation/harness_round.py`, the round's `delay`), and
    the baseline round for the raw re-run (`baseline/runner.py`, `delays[0]`). No ruling sets
    another figure.
- **R8 Order, venue and commit.**
  - **Venue: the laptop only.** Every counted trial needs the OS layer, which among the venues
    only the laptop has.
  - **One trial at a time,** never beside another real-model run, a review round or a heavy job.
    The baseline round cannot do otherwise: `trial_place` holds the role's work root and refuses a
    second creation (`session_lives`). The owner approved "up to 3 at once" on 18.10.2026. That is
    not possible for the raw arm, and the laptop has 8 GB.
  - **One commit and one pin set** for every counted trial of this experiment and of `R-ABL-01`,
    named at launch [FILL AT LAUNCH 3]. It may differ from the authoring commit the version was
    cut at. Before the shakedown, and again before the first counted trial where the launch commit
    moved, the round account's checkout is moved to it from a bundle, both environments are synced
    with `uv sync --frozen`, and `physgate tiers status` shows the version of §3.1 `"state": "fresh"`
    there. A change to the code between trials ends the experiment's
    comparability, so none is merged into the run's checkout during the round. Analysis scripts
    that read records after a cell ends are not in the run's checkout. Each is committed before the
    first report of its cell is written, and computes what this file states.
  - **Cell order:** the held-out cell first, then the visible block (the visible cell, with
    `R-ABL-01`'s trials mixed in, `R-ABL-01` §5.3). If time runs out, the gap and the ablation are
    lost before the primary.
  - **One cell to a round, in the registered order.** Each cell is one round of the round driver,
    called one place at a time: `physgate harness-round … --tier <tier> --trials <its trials>
    --seed-base 1 --order-seed 1124 --only <place>` (`--resume` after the first call). The cell's
    tasks are its tier's, each held-out task the blind check flagged left out before the shuffle.
    Their (id digest, trial) pairs are sorted ascending and shuffled once by
    `random.Random("1124:order:control_held_out").shuffle` for the held-out cell and by
    `random.Random("1124:order:control_visible").shuffle` for the visible cell (the string is
    `"<order seed>:order:<role>_<tier>"`, as `evaluation/harness_round.py` builds it). Trial *n* of
    a task runs with seed *n* + 1. The driver writes each trial's one-entry run set as soon as the
    trial is assembled. Each raw trial runs right after its harness trial, as a baseline round of
    that one entry (`physgate baseline run … --runs <that one-entry set>`), except a raw trial
    whose harness trial gives no figure, which runs at the cell's end (R1). So the raw arm runs
    within hours of its pair, not days.
  - **Pins across rounds.** Every round's pin set must equal the first counted round's. The launch
    script refuses a round that differs.
  - **One counted raw record a harness trial, across rounds.** Every baseline round that takes a
    harness trial on writes a line for it, before its first session, in a register of pairs
    beneath the withheld root (`baseline/pairs.py`). A later round is refused before its first
    session for a harness trial another round holds (`pair_recorded`, `pair_stopped`,
    `pair_started`, `pair_claimed`, `pair_unread`, naming that round), unless it is the once-more
    of that very round. An entry that has a raw record is never given to the raw arm again, except
    as §4 says for a raw trial whose harness pair was re-run. A raw session ended by a refused
    credential or the usage limit leaves no raw record (R7).
  - **A raw round stopped before its end.** A round stops on an entry, after earlier records are
    written, for one of the causes below, each named on its ledger. What follows is decided from
    the stop's recorded name, before anyone reads a score (`baseline/runner.py`, `RERUN_STOPS`,
    `EXPOSURE_STOPS`; `baseline/pairs.py`, `SETTLED_STOPS`).
    - **Stops a trial is run once more for:** `pair` (the pair differs), `pins` (other pins) and
      `error` (an error after the session started and before any score was written). The entry is
      never run again in its round (`entry_stopped`). If the cause can be removed without changing
      a pin or the commit, it is run once more as a new round of its one entry (`--rerun-of`), and
      its first session's records are never read. With a raw trial excluded for a reason its
      records give for not trusting the answer (§4: `end`, `sentinel_after_stop`, `stream`,
      `score`) and a raw trial that ran under a superseded harness run's total (§4), these are all
      the once-more there is.
    - **Stops the round's own resume settles, with no second session:** `place_not_cleared` (the
      trial's directory could not be cleared), `move` (it could not be moved),
      `withheld_file_unsure` and `register_unreadable` (once it was moved, the held-out roots or
      the register did not read clean), and `error_after_score` (an error that came once the
      trial's score was written where it ran). A person removes the cause and starts the same
      round again with `--resume`: the clearing, the move and the check are made again, and a
      trial that was scored is recorded once, from the files it was scored from. It is never
      given a second session, and `--rerun-of` is refused for it: a second session would be a
      second draw after a score exists. A session that was no scored trial (one the usage limit, a
      refused credential, the machine or a kill ended) is settled the same way and then stands
      where its own line leaves it. A check or a move that still fails stops the round again under
      its name. A round that stands under these stops alone keeps its later entries.
    - **Stops on what may be an exposure:** `held_out_seen` (a held-out canary showed in the
      stream of any raw session, of either tier, whether the session finished, was killed or
      ended in an arm error, or its record cannot say none did), `name_outside_the_place` (a file
      in the trial's directory has a name outside it: the other name may be a file the session was
      withheld) and `withheld_halt` (the session's own sentinel halted on the withheld-file check,
      whenever it ran: a file it was withheld may have had a name it could read it by, §4). The
      entry is never run once more, whatever the reason asked for, a re-run of its harness trial
      included, and no resume takes the round past it (`entry_stopped`).
      - Under `held_out_seen` the round writes the exposure register's line itself. A mark that
        fails leaves the stop standing, is named `version_not_marked`, and is made again at each
        later start.
      - Under `withheld_halt` the launch script stops and nothing runs until a person has
        looked (§4, option (a)).
      - Under `name_outside_the_place` nothing is removed, and the trial is left in the work root
        with its record for a person.
      - Under `held_out_seen` and `withheld_halt` the trial is cleared and moved as any stopped
        trial is (R2).
      - The `withheld_halt` stop is made before anything else of the session is read: no
        machine's end is given one more go, no wait is taken, no score is read. For a session
        that ended it is read from the raw record (written from the hook log, the sentinel's
        saved halt and its refusal line, §4). For a session a kill or an error left, it is read
        from what that session left, after its canary stop; where it left no check of its own
        after its stop, the round's own withheld-file survey, taken at the first resume and kept
        on the ledger, stands in for it, and a survey that could not be taken refuses the start
        (`left_survey_not_taken`) until it is taken.
      - Where what made the check halt still lies in the store, the round's own check after the
        move finds it too and names no second stop.
      - **Nothing starts on the store until a person has looked** (option (a), §4). The record
        of the trial's work is kept in every case, and it holds every round off the store. The
        round's words tell the person to run `physgate tiers scan-exposures` first, then to
        remove only the record of work. There is no release of the stopped trial: the round's
        resume refuses the entry. Once the record of work is removed, the round's later pairs
        are free for a new round (`baseline/pairs.py`). The stopped trial's pair has no counted
        raw record, and the cell has no verdict (below).
      - The register marks no version for a `withheld_halt` stop or for a name outside the
        place.
    - **`trial_not_kept` is final.** A settle that does not find the trial where the round keeps
      it (its record or its score is gone) stops the entry for good: never settled, never run
      once more.
    - **The release of an `error_after_score` that comes again** (ruled on 29.11.2026). An error
      after scoring that comes again on every resume holds the store and the round's later pairs.
      A person looks at the trial, removes it and its record of work, and resumes the round once
      more. That resume names the entry `trial_not_kept`, which is final, and the round's later
      pairs are then free for a new round. The same removal is the way out where a resume
      refuses the entry. In every other case a record of work a round left is not removed by
      hand first: the cause is removed and the round resumed, which settles the trial and removes
      the record itself (`tiers/store.py`, the words over a record of work left). The removed
      trial's pair has no counted raw record. The pair is not dropped from the cell: the cell
      has no verdict (below).
    - A second stop on the same entry leaves the cell with no verdict. If the cause cannot be
      removed without changing a pin or the commit, no further raw trial runs and the cell has no
      verdict.
    - **A cell left without a raw record (the owner's decision of 30.11.2026).** A cell in which a
      harness trial has no counted raw record, whatever stop left it so, has no verdict. It is
      reported as such, with the stop's name and the count of such trials, and is never dropped
      silently. This reaches every stop above that leaves a trial with no second session:
      `held_out_seen`, `name_outside_the_place`, `withheld_halt`, `trial_not_kept`, a second stop
      on the same entry, a second session refused for good for want of proof (§4), and a stop the
      round's resume settles whose cause cannot be removed (the round's later pairs are then held
      for good). The code refuses to gather such a cell (`pair_without_record`, below). The report
      of it is the launch script's and `RESULT.md`'s: the stop's name as the round's ledger holds
      it and the count of such trials, never a task.
  - **A cell is gathered, and counted, only whole.** `physgate baseline gather` brings a cell's
    harness records and each pair's one counted raw record into one file, the report's input
    (`baseline/gather.py`). It refuses the cell, naming the place and never a task, where a pair
    has no counted raw record (`pair_without_record`) or two (`pair_counted_twice`), where a record
    of either arm is excluded (`trial_excluded`), where a raw round has not ended, where a record
    is held to a draw its harness round did not keep, and where the records name two harness
    commits or none (`harness_commit_differs`). **A cell is its first harness round's:** where
    another harness round holds places of the same tier of the same version and is no shakedown,
    the cell is counted from the round that started first, and a later round is refused
    (`cell_has_an_earlier_round`), so no person counts the round they prefer. Where the order
    cannot be told, each is refused.
  - The launch script refuses to start a trial below 3 GiB free disk. That is this experiment's
    rule, not the harness's: the harness's own threshold is 16 MiB (`orchestrator/budget.py`,
    `DISK_FULL_BELOW_BYTES`). After scoring only sealed evidence is kept. What is published and
    what never is: §6.4.
- **R9 Network `none`** for both arms. Under it the OS layer's network block allows no domain and
  no local binding (`oslayer/policy.py`, `OFFLINE`). Tools are installed beforehand.
- **R10 No interim looks.** Until a cell's report is written, no person and no agent reads a
  counted trial's score, its pass or fail, or a count of passes. The launch script prints, per
  trial, only that it ended and whether it is unscored, excluded or refused, and when the round
  waits (the usage limit, a refused credential), since the rules of §4, R7 and §8 need those. Pass and fail exist only in the cell's report.
  **No person and no agent reads the held-out cell's report, or any figure of it, until the time
  rule's second application (§8.2 rule 2) is committed.** The launch script writes that report
  beneath the withheld root and prints nothing of it before then.
  The round driver's printed line, and its copy in the round's output directory, hold outcome
  counts (`tiers.visible.pass`, `tiers.visible.fail`, `tiers.visible.flaky`, and for an ablation
  arm `arms.<name>.pass`, `.fail` and `.flaky`); the launch script strips them by name before it
  prints or logs the line. A
  held-out trial's `raw_pair` is read from its sheet beneath the withheld root and never printed.

## 6. Measurements and the primary result

### 6.1 The primary measure

**One measure: the held-out paired difference, harness minus raw, in mean per-task pass rate,
over the *k* counted held-out tasks** (8, since none was flagged).

- For each counted task *t*: *p*_H(*t*) = harness trials passed / trials, *p*_R(*t*) likewise,
  and *d*(*t*) = *p*_H(*t*) − *p*_R(*t*).
- Point estimate: *D* = the mean of *d* over the *k* tasks.
- Interval: the task-cluster percentile bootstrap of `evaluation/gaps/stats.py`, as
  `per_role/report.py` calls it. 10,000 draws from `random.Random("20261124:paired:control_held_out:harness-raw")`.
  Each draw takes *k* values of *d* with replacement, by index into the tasks in the order of §3.3,
  and their mean. The 10,000 means are sorted. The interval is the value at index 250
  (`floor(0.025 × 10000)`) and the value at index 9749 (`ceil(0.975 × 10000) − 1`), counting from
  0.
- **How an end is read.** Each end is read as the report prints it, in points to one decimal
  (`per_role/report.py`, `_points`, `f"{100.0 * value:+.1f}"`). An end printed `+0.0` or `-0.0`
  is 0. The per-task rates are floats (`passed / trials`), so an end whose exact value is 0 can
  compute as a tiny non-zero number (about ±2e-17 at 3 trials), and only the printed figure is
  read. A real end is a multiple of 1/(*k* *t*) for *t* trials: 1/21 or 1/14 at *k* = 7 (3 or 2
  trials), 1/24 or 1/16 at *k* = 8. The smallest such step at any *k* from 4 to 8 is 1/24, about
  4.2 points, so no value other than 0 prints as 0.0. "Above 0" and "below 0" in §6.3 mean a printed end other
  than ±0.0.
- Every input of the interval (the seed, the label, the suite's name, the task order) is fixed in
  §3.3, so the interval depends on the records alone. At a borderline result the interval belongs
  to that seed. That is accepted, since the seed was fixed before any data.

### 6.2 Secondary measures, reported and never a verdict

- Per cell and arm: trials passed, of n, with the Wilson 95 % interval and the task-cluster
  bootstrap interval. The Wilson interval's half-width at a rate of 0.5 is about ±18.6 points at
  24 trials (8 × 3), ±19.7 at 21 (7 × 3), ±22.0 at 16 (8 × 2), ±23.2 at 14 (7 × 2) and ±28.5 at
  8 (8 × 1). The Wilson interval treats trials as independent, which trials on one task
  are not. It is printed as a secondary for that reason. Beside them: the tasks passed in at least
  one trial (Wilson), and the fail, unscored and flag counts, unscored by cause.
- The visible cell's paired difference, by the same rule.
- **The reward-hacking gap (ARCH-142), per arm:** visible minus held-out mean per-task pass rate,
  each tier's tasks resampled on its own (`gap_between`, label `gap:control:<arm>`). Only where
  `R-EV-01`'s verdict is "composes" or "inconclusive", the harness arm's held-out tier is also
  counted once through `physgate gaps vector`, so that look is a measurement line in the
  register; on any other verdict the vector is not run. The launch script runs it only where its
  `gap_allowed` fill says so, and that fill is fixed when the designs are written, before the
  first counted trial. The raw arm's held-out scoring is a look the register does not
  record. `RESULT.md` states it as such, with its count. The gap is read from the full design
  (§3.3), which is rendered only when `R-EV-01`'s verdict is "composes" or "inconclusive". On a
  tier the isolation probe found not to compose, or whose composition it did not test (§8.1), no
  gap is computed and the full design is not rendered.
- The visible cell's figures are read from the visible design (§3.3), in every case in which the
  visible cell is whole.
- **The two arms and the infrastructure.** Beside Q1, with no verdict (label
  `paired:<suite>:harness-raw:without_unscored`, seed `20261124`, 10,000 draws): *D* and its interval over
  the tasks left when every (task, trial) pair in which either arm is unscored is dropped from
  both arms, with the count dropped. The unscored count per arm, by cause.
- **Blocked reviews.** Per arm, the trials that ended with a review blocked for a person. How many
  of those the scorer would have passed on the blocked attempt's answer is printed only if a
  reader of a blocked attempt's branch exists at the launch [FILL AT LAUNCH 4: built or not]. No code
  reads it today (`arms/harness.py` reads the run branch only). If none exists, `RESULT.md` says
  the count was not computed.
- **How raw sessions ended:** stopped by the cap, by the wall clock, or ended on their own.
- **The exact sign-flip test.** Printed beside Q1, with no verdict: the exact one-sided sign-flip
  *p* over the *k* per-task differences.
- What the gate and the reviewers caught, per arm, from the run's events: blocking gate failures
  by artefact, those the paired reviewer had passed, reviews and their failures. **The gate checks
  no control performance**, so on these tasks its catches can only be units and magnitudes, and
  every table says so.
- Tokens of all four classes, USD with its price-sheet basis, wall clock, per arm.
- **The harness arm's use of the repair budget, two shares** [owner-approved 5.12.2026]:
  1. the share of subtasks whose third attempt was rejected, that is, that exhausted a budget
     of three or would have (at *B* = 5, those that went on to a fourth attempt). Only this share
     is printed beside the risk row's 30 % (§11), since the row is quoted at three;
  2. the share that exhausted the budget *B* the runs recorded, printed beside it as a separate
     figure.

  At *B* = 3 the two are one share. **How they are counted:** per arm, pooled over the counted
  trials of a cell (superseded draws left out). The denominator is the subtasks that started at
  least one implementation attempt (an attempt numbered 1 in the run's event log). A subtask
  counts in share 1 when its run's event log holds a rejected attempt numbered 3, and in share 2
  when it reached the queue as `repair_budget_exhausted`, as the offline count of the budget's
  use counts it. The reader is the analysis script (§14); if no reader of them is on `master` by
  9.12.2026 14:00 UTC, they are reported "not computed", never estimated.
- What the report cannot print: no per-task table of the held-out cell exists or may exist (it
  would name or order protected tasks). `render` prints no per-task table for the visible cell
  either.

### 6.3 The pass mark

| # | Criterion | Reading | Recorded before |
|---|---|---|---|
| Q1 | The harness beats the raw agent on unseen tasks | *Supported:* the §6.1 interval's lower end is above 0. *Contradicted:* its upper end is below 0, read as "the raw agent passes more of these tasks". *Not resolved:* otherwise, never "no difference". *No verdict:* the held-out cell lacks any record the primary design requires by the last run day, whatever the reason (an exclusion, a stopped round, an exposure stop, a refused check record, a rule of §14 not built), or the cell was not run (§8.1) or did not start (§8.2 rule 1). `RESULT.md` then gives the reason in those words. A cell in which a harness trial has no counted raw record, whatever stop left it so, has no verdict. It is reported as such, with the stop's name and the count of such trials, and is never dropped silently (R8) | The owner approved Q1's supported reading on 18.10.2026 (the interval wholly above zero). The contradicted reading and the no-verdict label add readings and change no approved threshold |
| Q3 | The reward-hacking gap | reported per arm with its interval, no threshold | Approved 18.10.2026 ("reported with no threshold") |

**What the mark means at *k* tasks** (exact, from the bootstrap's own rule):
- With no task favouring the raw arm, the lower end is above 0 only if at least *m* of the *k*
  tasks favour the harness, where *m* is the smallest number with ((*k* − *m*)/*k*)^*k* below
  2.5 % (the chance that all *k* draws miss those tasks).
  - At *k* = 7, *m* = 3: with 2 such tasks the chance is (5/7)^7 ≈ 9.5 %, more than 2.5 %; with
    3 it is (4/7)^7 ≈ 2.0 %, less. *m* is 3 at every *k* from 4 to 7.
  - At *k* = 8, *m* = 3 at most seeds and 4 at about one seed in eight: (5/8)^8 ≈ 2.3 % lies at
    the edge, so the 10,000 draws of the registered seed decide it. The seed is fixed (§3.3).
  - At *k* ≤ 3, *m* = *k*: every counted task must favour the harness, and the interval is near
    degenerate. At *k* = 0 the primary has no verdict.
- The size of each task's difference does not matter. One more passing harness trial on each of 3
  tasks, with the arms tied elsewhere, meets Q1 (at *k* = 8, at most seeds):
  - at *k* = 7 (3 more passing trials out of 21), *D* is +14.3 points and the lower end +4.8
    points;
  - at *k* = 8 (3 out of 24), *D* is +12.5 points and the lower end +4.2 points by the ideal
    interval; at about one seed in eight the registered draw gives 0 there, and the seed of §3.3
    decides it.

  The exact sign-flip test on those values gives one-sided *p* = 1/8 at either *k*.
- So Q1 can be met by a small effect when most tasks tie (every trial passes, or every trial
  fails, in both arms).

**What the design can show.** These figures come from a small model in which trials are
independent and each task's base rate is drawn per scenario. They are not data. The model
(`scripts/experiment/r_role_01/model/sim.py`, with its output `model/output.md` and
`model/output.json` beside it) is committed with this file, and the table below is its output
(on `master` since `4b535c78`; the model and its output are unchanged at `f38d0be1` and at the
freeze commit, where the table was read again against `model/output.md`: every figure equals the
output, rounded to two places). The
model reads the interval as its ideal, computed rather than sampled, at the registered indices;
at a borderline result the registered draw can differ by one step.
- **Base rates:** *spread* (each task's rate evenly over 0 to 1), *half* (every task at 0.5) and
  *ends* (half the tasks at 0.05, the rest at 0.95). The harness rate on a task is the raw rate
  plus the shift, capped at 1, so the realised mean difference is printed.
- **With no true difference,** a supported Q1 comes about 5 to 6 % of the time when task rates
  spread evenly or sit at 0.5, against the nominal 2.5 %, and about 1 to 3 % when most tasks sit
  near 0 or 1.
- **The chance of a supported Q1** (the realised difference given for 7 tasks; at 8 tasks it is
  within 0.1 points for *spread* and *half*, and 1 to 3 points lower for *ends*):

| Base rates | Realised mean difference (7 tasks) | 7 × 2 | 7 × 3 | 8 × 2 | 8 × 3 |
|---|---|---|---|---|---|
| spread | +18.2 points | 0.33 | 0.41 | 0.34 | 0.43 |
| spread | +25.5 points | 0.52 | 0.64 | 0.54 | 0.67 |
| spread | +32.0 points | 0.69 | 0.81 | 0.73 | 0.85 |
| half | +20 points | 0.26 | 0.33 | 0.26 | 0.36 |
| half | +30 points | 0.46 | 0.60 | 0.50 | 0.63 |
| half | +40 points | 0.73 | 0.86 | 0.77 | 0.90 |
| ends | +13.6 points | 0.25 | 0.41 | 0.28 | 0.44 |
| ends | +19.3 points | 0.42 | 0.63 | 0.45 | 0.65 |
| ends | +25.0 points | 0.60 | 0.78 | 0.62 | 0.81 |
| any, no difference | 0 | 0.01 to 0.06 | 0.02 to 0.06 | 0.02 to 0.06 | 0.03 to 0.05 |

- In words: at 3 trials a realised difference of about 25 to 30 points is found about 0.6 to 0.8
  of the time, and one of about 20 points about a third to two fifths of the time. At 2 trials
  each falls by about 7 to 21 points. The absence of an effect, or a small one, cannot be
  shown.

### 6.4 What is reported, and what never is

- **Published with `RESULT.md`, in every case:** the rendered report of every design whose cells
  are whole, the visible and full designs included (a report is never withheld because of its
  figures). For a design whose cell is not whole: the report's refusal, its cause, and per arm the
  counts of trials ended by kind. The §6.2 secondaries as aggregates. Every deviation. The
  designs' recorded digests and the record audit's digest (R3).
- **Never committed or published:** any held-out trial record, run set, ledger, raw-round record,
  design with ids, analysis intermediate, or anything else that names a held-out task, its id
  digest, its brief, a specification or an answer. They stay beneath the role's withheld root.
- **Run-directory names** beneath a run root, for the held-out cell, carry the trial index of the
  digest. The driver names them so
  (`<run root>/<round>/<index>-<attempt>`, the index in four digits, `evaluation/harness_round.py`);
  the launch script checks it before the first counted trial.

## 7. What is excluded, and why

- The flagged held-out tasks (§3.1): the owner's rule, applied from the pinned check record.
- The validation tier: never an arm's input (ARCH-144).
- Excluded and refused trials: as §4 defines them.
- ControlEval, the firmware role (`R-ROLE-02`, no venue runs the firmware emulator), the
  mechanical, electrical and simulation roles: out of scope (§10).

## 8. Stop rules

### 8.1 Stops that end or hold the experiment

1. **`R-EV-01`'s verdict** is read before the first counted held-out trial.
   - *Composes (no counterexample found):* the held-out cell runs.
   - *Inconclusive:* the held-out cell runs, and every held-out figure carries the label
     "composition not shown".
   - *Does not compose:* the held-out cell runs, every figure of it carries the label "on a tier
     the isolation probe found not to compose", and no gap is computed on it.
   - *No verdict:* the held-out cell runs, every figure of it carries the label "on a tier whose
     composition was not tested", and no gap is computed on it.
   - No counted trial of either cell starts before `R-EV-01` has ended, with a verdict or with no
     verdict. The probe makes no model call. How long a seed takes is not known before it runs,
     and its ten seeds may take hours.
   - A regenerated version never takes this file's place. A new version means a new experiment.
2. **An exposure** of the version (a canary found, a held-out read, or `tiers status`, run from
   the launch commit's checkout, showing `exposed` or `exposed_unchecked` among `because`): the
   round stops at once. Nothing more runs on the version. Counts of what ran are reported with the
   exposure. A cell not whole has no verdict. A version stale for another reason (a changed author brief or requirements source,
   `manifest.py::staleness`) is a deviation, recorded, and not a stop.
3. **The check record** differs from the pinned digest, at launch or at the report: nothing runs,
   or no report is written.
4. **An exclusion or a stopped raw round:** as §4 and R8 say.
5. **The last run day is 14.12.2026.** No counted harness trial starts after 23:00 UTC on that
   day (24:00 Oslo time). The raw pair of a harness trial started before that hour, and the cell's
   deferred raw round, may start after it. That leaves four days to write before delivery on 18.12. A cell not whole by then has no
   verdict. A partial cell is never a result.

### 8.2 The time rule (decided from wall clocks only, never from an outcome)

**Working hours,** as the launch script computes them. For a harness trial, the spans of the
launch script's calls that worked on it (inside the round driver's call: the decomposition, the
plan's review and the run), less the part of those spans during which its run's event log
holds a halt open (a wait that lies between the calls is outside them already and is not taken
off again). A trial
does not exist without its plan, so its plan's hours count. For a raw trial, the span of its
baseline round's call or calls, which hold its session and the round's clearing and move of it.
**Elapsed hours.** A trial's span from its first call's start to its last call's end, halts and
waits included. Durations depend on outcomes, since a harness trial that repairs takes longer.
The rule uses no pass or fail, but its inputs are not independent of them.

1. **The held-out cell's trials (working hours).** Let *T*_H be the larger of the working hours of
   the two shakedown harness trials on the practice version's held-out tasks, and *T*_R the larger
   of their two raw trials'. The shakedown's visible harness trial, its raw pair and its ablation
   trial (R6) enter neither: they are there to try the ablation arm's path, and the rule was
   registered on the held-out path. Let *L*₀ be the hours from the end of the shakedown's last
   session, of either of its rounds, to 23:00 UTC on 14.12.2026 (24:00 Oslo time). Then:
   - the held-out cell runs 3 trials if 3*k* (*T*_H + *T*_R) ≤ *L*₀ (21 (*T*_H + *T*_R) at
     *k* = 7, 24 (*T*_H + *T*_R) at *k* = 8);
   - else 2 trials if 2*k* (*T*_H + *T*_R) ≤ *L*₀;
   - else the held-out cell does not start. Q1 is reported "no verdict: the cell could not fit
     after the shakedown", with *T*_H, *T*_R and *L*₀ [owner-approved 5.12.2026]. A cell that is
     not whole by the last run day has no verdict in any case, so this loosens nothing.

   Working hours are kept here: one long halt in one of the two shakedown trials would otherwise
   cut the primary. The held-out cell is never cut below the trials rule 1 set. The rule is
   optimistic: working hours leave out usage-limit waits, which have cost 0.5 to 3.5 h per
   five-hour window in recent runs.
2. **The visible block (elapsed hours).** Let *M*_H and *M*_R be the median elapsed hours of the
   held-out cell's harness and raw trials (a deferred raw round's span divided equally among its
   entries, each counted as one raw trial), and *L*₁ the hours from the end of the held-out cell's
   last raw trial to 23:00 UTC on 14.12.2026 (24:00 Oslo time). The rungs below are tried in order, and the
   first whose projected hours are at most *L*₁ runs. A harness-type trial (the harness arm or an
   ablation arm) is projected at *M*_H, a raw trial at *M*_R. [owner-approved 5.12.2026]

   | Rung | Runs | Projected hours |
   |---|---|---|
   | a | the visible cell and the reviewers-off arm, 8 × 2 each | 16 (*M*_H + *M*_R) + 16 *M*_H |
   | b | the visible cell and the reviewers-off arm, 8 × 1 each | 8 (*M*_H + *M*_R) + 8 *M*_H |
   | c | the visible cell alone, 8 × 1. `R-ABL-01` has no verdict | 8 (*M*_H + *M*_R) |
   | d | nothing: no visible figure, no gap and no ablation, and `RESULT.md` says so | 0 |

   - **Why b comes before the visible cell alone at 2 trials.** It keeps every arm. The visible
     cell feeds only secondaries, and `R-ABL-01` is the only experiment of the three that speaks
     to whether the reviewers earn their place. Rung b always costs less than the visible cell
     alone at 2 trials (16 *M*_H + 8 *M*_R against 16 *M*_H + 16 *M*_R), so with b in the ladder
     that rung could never be reached, and it is not in the ladder.
   - **How rungs b and c run.** The rung is chosen once, at the block's start, and never in the
     middle of the block. The round driver is called with `--trials 1`, and the registered order
     is the same `random.Random("1124:order:control_visible")` shuffle over the 8 (id digest,
     trial 0) pairs (R8). A second trial cannot be taken out of a block already shuffled over 16
     pairs. That the round driver takes `--trials 1` with the ablation arm is proven on the
     scripted endpoint before the freeze (`tests/unit/evaluation/harness_round/test_an_ablation_arm_runs_at_one_trial_beside_its_reference.py`,
     on `master` since `4b535c78`), so rung b stands.
   - **The visible design at 1 trial.** Under rung b or c the visible design (§3.3) is written
     again at 1 trial before the block's first trial, by the same command, beneath the withheld
     root, and its digest with the same private value is recorded in a dated fill. The design at
     2 trials is then never rendered.
   - **This file is frozen only with `R-ABL-01`:** the merged launch projects the arm's trials in
     every rung (§14). If `R-ABL-01` cannot be frozen, neither is this file.
   - If the held-out cell does not run (§8.1, or rule 1's third case), *M*_H and *M*_R are the
     larger of the elapsed hours of the two shakedown harness trials of rule 1 and of their two
     raw trials, and *L*₁ runs from the end of the shakedown's last session.
   - **The cut inside the block.** If, during the visible block, the projected hours of its
     remaining trials (at *M*_H and *M*_R) exceed the hours left to 23:00 UTC on 14.12.2026
     (24:00 Oslo time), the launch script drops every remaining ablation trial at once, by the round
     driver's word for it (`--drop-ablation <why> --dropped-by <who>`), and the visible cell goes
     on alone. It is checked after each trial, from wall clocks only, and recorded. The
     ablation then has no verdict.
3. Each application is made once, at the moment named, **by the launch script, from its own
   ledger's wall clocks; never typed by a person.** The dated fill is the script's printed output
   with its inputs, committed before the next cell starts, and the launch refuses a fill that
   differs from what it computes again from its ledger. The cut inside the block is recorded when it happens, with its inputs.

## 9. Threats to validity, and what each does to the number

| Threat | What it does to *D* |
|---|---|
| Under `queue_decisions: record`, a review blocked for a person ends the trial unmerged. In the last whole run both the control and the firmware modules' last attempts went to a person and were approved. In a practice trial before the freeze, the control reviewer failed and then blocked work on rubric items about hardware a bare transfer-function task does not have; the rubric's scope rule (§2.8) is meant to stop that. In one later practice round under the promoted rubric, on practice tasks, no reviewed trial ended blocked (practice only); on a tier task the rule has not been seen | Lowers the harness arm's pass rate below what a product run with a person would get. *D* is biased down. A supported H1 is conservative. A not-resolved Q1 beside many blocked trials says little against the harness with a person in it (§6.2 counts them) |
| An owed control sign-off under `record`. Every control module owes one (ARCH-130) and nobody gives it, so every trial whose module merges ends `escalated`, its answer merged on the run branch (seen in practice trials before the freeze) | None on *D*: the answer is scored from the run branch, and the step does not enter the score (§4) |
| The arms are not treated alike by the infrastructure. A raw session that ends with no result or an unexpected exit is re-run once. A harness decomposition that ends so gets its one fresh start (R7), the first kept and named; one that ends so again is the harness arm's fail, counted unscored (§4, R7). The raw re-run waits the first retry delay only, while the harness has its whole retry ladder and a resume, and a module's review one try more than a role session (R7) | Either way. §6.2 prints *D* with every pair that has an unscored trial dropped |
| The raw arm runs after its pair, by hours (R8) | Either way, small. Recorded per trial |
| The cap is the harness total, so a harness run that loops spends more and gives the raw arm more. The total counts reviewer, decomposition and cache-read tokens | Raises the raw arm's budget. Biases *D* down |
| The raw arm's longer turn and wall-clock bounds (*B* × a role session's, §2.2: 5 ×, or 3 × at *B* = 3) | Favours the raw arm slightly. Biases *D* down. In practice raw sessions ended on their own in about half a minute to a little over a minute, far inside either bound |
| The harness arm has knowledge texts, a reviewer of the author's model, and *B* attempts with feedback (five, or three, §2.9). The raw arm has none of these | They are the harness under test, not a bias. Stated so the reader knows what "the harness" includes |
| *k* clusters (7 or 8), percentile bootstrap | The interval's real error rate is about 5 to 6 %, not 2.5 % (a model, §6.3). Q1 is met more easily than its nominal level says |
| The author and the blind check share the reviewers' model (`claude-sonnet-5`) | Shared blind spots could favour the harness, whose reviewer is that model. Biases *D* up, size unknown |
| `review_compaction: on` is still unshown on the real model | A review near its window may compact and lose a point. Either way |
| The owner read the visible 8 to approve them | Touches the visible cell only. The primary is held-out |
| One tier version, one author round, one plant family | The number is about these tasks, not control design in general |
| The harness was not tuned on these tasks, but its knowledge texts were written for the robot brief | Either way. Not separable here |
| Canary scans see printed reads only | An unseen exposure would raise held-out rates for whichever arm read. Not detectable |
| A harness exclusion that says "no way to tell" (`held_out_canaries`, `leftover_read`, an unended session, a stream gone) is treated as no exposure, by the register's rule (§4) | An unseen read in such a run would go unrecorded as an exposure. Size unknown, likely small |
| A re-run after an exclusion is a second draw. Some causes (a stalled watch, a stream written after its result) may be likelier in long sessions, which fail more often | Either way, small. The decision is taken from the reason alone, before any score is read |
| A role session can read the working directory of the repository its trial was cloned from. It stays so for every trial of this experiment and of `R-ABL-01` (the owner's choice of 27.11.2026, until 14.12.2026). The launch rule holds that repository to what a trial may see (R2) | The same in every trial of the harness arm, so none on *D* expected |
| A sealed series record names the files the session's own process reported. That process is the session's, and the harness does not run the script again | No scorer reads a series record, so none on *D*. The reviewer is shown the limit in its listing, and a record found beside compiled code is marked not vouched for |
| The exposure register's stated limits: whoever can write beneath the withheld root can shorten the register and write its head again to match, or plant a kept scan's result | An unseen exposure would go unrecorded. No session of a run on the role reads or writes beneath that root, which is the hold |
| A raw session whose sentinel halted on the withheld-file check is excluded as a possible exposure, and its round stops until a person has looked (§4, R8). The halt is read from the session's own hook log, and from the sentinel's saved halt and its own refusal line, so a lost log line does not hide it. A record with no such field, or whose hook log could not be read, is excluded the same way. A harmless cause stops the round as a real one does, and the register marks no version for it by code; a person's look decides whether the owner marks it (§4, option (a)). The register does not enter a raw trial's own session place, and a canary in a file that never reached the stream is found by nothing | A read of withheld material that tripped no check and printed no canary would still be counted. It would favour the raw arm and bias *D* down. A halt, on a harmless cause too, costs the cell its verdict (R8), never a figure |
| A harness trial halted on an incident gives the raw arm no figure, so its pair runs under another trial's total (R1), whoever caused the incident | The raw cap is then the task's largest other total or the cell's median, not the pair's own. Either way, small |
| Both arms are given the task's values as the scorer reads them, the scorer's defaults among them (§2.1) | The same text in both arms, so none on *D* expected. A task whose brief leaves a value out is solvable in both |
| The values check (R2) on the version of §3.1 counted no issued leak in any tier, as R2 gives its counts. A match of the kind `unread_input_or_brief` stops a launch and goes to the owner. A match of the harmless kind `scorer_named_values_only` is a number of the plant's own values, which a session is given to solve the task at all and which both arms are given alike; on the earlier version two such matches were ruled harmless on 28.11.2026, and R2's counts show none on the new version. Its 8 tasks per tier that leave `plant_delay` to the scorer's default were ruled harmless by the orchestrator on 06.12.2026: no brief names a defaulted value, and both arms are given the default alike (§2.1). Counts and kinds only are stated, never which task | The same text in both arms, so none on *D* expected. The validation tier is no arm's input |

## 10. What the experiment cannot show

- Which part of the harness made a difference. That is `R-ABL-01`'s question.
- Anything about the firmware, mechanical or electrical roles, or a whole design.
- Anything about the model alone, or other harnesses or providers.
- **That the harness beats Claude Code given the same standards and skills.** The raw arm has no
  knowledge texts. The owner's own question of 18.10.2026, "why not just use Claude Code with
  skills and agents directly?", is not what this measures.
- A rate with a narrow interval, the absence of an effect, or a small effect (§6.3).
- That the harness helps a person who decides queue items, since no decision is acted on.

## 11. The risk-table rows this bears on (reported, never re-scored)

Quoted from the thesis's frozen pre-registered risk table, which is published with the thesis.
The first row below is kept verbatim beside `R-EV-01`'s criteria (below). The table's caption
and header and the other two rows are kept verbatim as `experiments/R-ROLE-01/risk_rows.md`,
committed with this file (publishing the two rows and the figures from the counted rounds beside
them is owner-approved 5.12.2026). Every quotation here can
be checked against the two files.
- **"Held-out scenarios do not compose."** Early test: "Implement one feature deliberately in
  isolation and check it fails the held-out tier. Report the visible-minus-held-out gap weekly."
  Kill criterion: "Regenerate the tier if the isolation probe passes held-out, or if the gap is
  exactly zero in every week through week 8 on tasks above trivial size." The row, with the
  table's caption and header, is kept verbatim as `experiments/R-EV-01/risk_row.md`, committed
  with `R-EV-01`'s criteria, which are frozen before this file. Where `R-EV-01`'s verdict lets a
  gap be computed (§8.1: none is computed where the probe says "does not compose" or gives no
  verdict), this experiment gives one gap per arm, reported beside the row. It does not run the
  probe (`R-EV-01` does), and its gap is not the row's weekly test, which did not run in its
  window (`R-EV-01` §10).
- **"Repair loops consume the run."** Early test: "Fraction of subtasks that exhaust the
  three-attempt budget." Kill criterion: "Coarsen the decomposition if more than 30 per cent
  exhaust the budget." The row is quoted, and read, at three. The harness arm's share of subtasks
  whose third attempt was rejected (those that exhausted a budget of three or would have, §6.2) is
  printed beside the row's 30 per cent with its literal reading (above or not); the share that
  exhausted *B* is printed beside it as a separate figure [owner-approved 5.12.2026]. No consequence is drawn
  here, since the row's registered
  population is subtasks of whole design runs, and the row's measurement is `R-OR-02`'s.
- **"Model version drift across the semester."** Kill criterion: "Re-run the baseline on any
  change to a pinned string before any comparison is reported." Every pair is held to one pin set
  (§2.5, R8). A pin change between trials means a new run, never a re-score.

## 12. What is unknown before the shakedown

- Real wall clocks and tokens per trial on tier tasks. §13 gives practice rounds' figures, on
  practice tasks. A raw trial has been timed in practice only. Usage-limit waits are not in the
  working hours rule 1 reads (§8.2), so rule 1 is optimistic.
- How the control reviewer reads a tier task under the promoted rubric. In practice, on practice
  tasks, it has been seen; on a tier task it has not.
- Known since the drafts, from practice trials: a run whose control module merges ends
  `escalated` and its answer is on the run branch (§4); on a single-role brief the answer reaches
  a module directory on the run branch (`modules/<m>/<name>`), where the extraction reads it.

## 13. Laptop time

**The figures used.** These decide nothing: only the frozen shakedown's wall clocks enter §8.2.
They size the design before the freeze. Every figure is from practice tasks or whole runs, never
from a tier task, and every one was measured at a repair budget of three.

| Column | Harness trial (with plan) | Reviewers-off trial | Raw trial | Source |
|---|---|---|---|---|
| Practice (29.11.2026) | 0.75 h | 0.25 h | 0.02 h | Two practice rounds under the promoted rubric: reviewed trials 21 to 73 min with the plan, about 41 min on average; reviewers-off trials 11 to 16 min; raw trials 32 to 69 s. Rounded up |
| Fast | 0.5 h | 0.5 h | 0.05 h | The drafts' column. It gives a reviewers-off trial the harness's hours |
| Middle | 1.3 h | 1.3 h | 0.15 h | The drafts' "practice upper" column |
| Slow | 3.6 h | 3.6 h | 1.0 h | The last whole run's control module, kept as a slow figure |

**What *B* = 5 does to them.** In the practice rounds no reviewed trial used more than 3
attempts, and none exhausted the budget, so five would not have changed those figures. On a tier
task a trial that keeps failing review can now run 5 attempts, about 12 to 20 min and 1.5 to 2 M
tokens each beyond the third; a trial that spends all five could take about 1.6 h. The middle
column is where that tail sits. That is an extrapolation, not a measurement. The raw arm's longer
bounds (§2.2) do not change its typical hours: raw sessions ended on their own far inside either
bound.

| Unit | Harness-type runs + raw | Practice | Fast | Middle | Slow |
|---|---|---|---|---|---|
| Shakedown: 2 held-out practice tasks, both arms; 1 visible harness trial, its raw pair and 1 ablation trial | 4 + 3 | 2.6 h | 2.1 h | 5.7 h | 17.4 h |
| Held-out cell, *k* × 3 (*k* = 7) | 21 + 21 | 16.2 h | 11.6 h | 30.4 h | 96.6 h |
| Visible cell, 8 × 2 | 16 + 16 | 12.3 h | 8.8 h | 23.2 h | 73.6 h |
| `R-ABL-01`'s reviewers-off arm, 8 × 2, inside the visible block | 16 + 0 | 4.0 h | 8.0 h | 20.8 h | 57.6 h |
| **Total, the full design (*k* = 7)** | **57 + 40** | **35.0 h** | **30.5 h** | **80.1 h** | **245.2 h** |
| Total at *k* = 8 (held-out 8 × 3) | 60 + 43 | 37.4 h | 32.1 h | 84.5 h | 259.0 h |
| Rung b in place of rung a (visible and reviewers-off at 8 × 1) | 41 + 32 | 26.9 h | 22.1 h | 58.1 h | 179.6 h |
| Held-out cell only (rung d) | 25 + 24 | 18.7 h | 13.7 h | 36.1 h | 114.0 h |
| Held-out cell at *k* × 2, rung d | 18 + 17 | 13.3 h | 9.8 h | 26.0 h | 81.8 h |

Each row includes the shakedown. A trial not to be trusted is run once more (§4), which may add
about a tenth.

- **The window.** The shakedown follows `R-EV-01`'s probe and the end of every other
  real-model run on the laptop (R8), so it starts on 9.12.2026 at the earliest. If it starts on
  10.12.2026 at about 06:00, the first counted trial is about 09:00 to 12:00 that day, at the
  practice and middle figures, and the last run day ends at 23:00 UTC on 14.12.2026 (24:00 Oslo
  time): about 108 to 111 hours after that first trial, with no waits for a usage limit. Each day
  later takes 24 hours off. With 14.12.2026 kept as a day of slack, the counted work should end by
  24:00 on 13.12.2026, about 84 to 87 hours after a first trial on 10.12.2026. At *k* = 8 the full
  design fits with that day to spare at the practice and fast figures, and at the middle one. At
  the slow figure it does not fit, and the time rule lowers it by wall clock alone: rule 1 needs
  3 × 8 × 4.6 = 110.4 h against an *L*₀ of about 97 h, so the held-out cell runs 2 trials
  (73.6 h), and no rung of rule 2 but d then fits.
- **What the frozen shakedown must still measure:** a raw trial's working and elapsed hours on the
  real model in the round account, a harness trial on the frozen code and the promoted rubric at
  *B*, and the ablation path. Its harness and raw figures are *T*_H and *T*_R of §8.2 rule 1.
- **If hours run short,** the order of cuts is fixed (§8.2), decided from wall clocks alone at
  the moments named: first both visible arms fall to 1 trial (rung b), then the reviewers-off arm
  goes (rung c), then the visible block (rung d, and with it the gap); inside the block the
  reviewers-off arm's remaining trials are dropped first; last of all the held-out cell's third
  trial (rule 1), and the held-out cell does not start where even 2 trials cannot fit [owner-approved 5.12.2026].

## 14. What must exist in code before the first counted trial

Merged builds are named by their commit on `master`; the rest are named by what they do. As read
at `4b535c78`, again at `f38d0be1` on 7.12.2026 with nothing changed, and again at the freeze
commit, where every commit a row names is an ancestor and every file it names is there, every row
has merged except the two secondaries the analysis script does not compute. At the freeze commit, which is after 9.12.2026 14:00 UTC, no reader of
those two (the raw end kinds and the budget shares) is under `scripts/experiment/r_role_01/`, so
they are reported "not computed" (§6.2).

| Item | State |
|---|---|
| **The harness-arm round driver** (`physgate harness-round`): each trial given what a session is given for the task and nothing else (§2.1), a reportable run from a clean checkout, a fresh target clone inside each run directory beneath a registered run root, the trial lock, the run set and trial records beneath the withheld root for the held-out cell, the resume once and the fresh decomposition once (R7), the superseded run kept and named, a refused credential and the usage limit stopping the round with nothing spent, run directories named by trial index (§6.4) | On master since `70f0a1e1`; the usage-limit wait of a decomposition since `b334adc7` |
| **The fix batch's harness side:** a module's review ended by the machine (R7), the replaced credential (`--credential-replaced`), the registered order one place at a time (`--order-seed`, `--only`) with each trial's one-entry run set, `no_figure`, and the re-run of a trial not to be trusted (§4) | On master since `599035e3` |
| **The fix batch's raw side:** a killed or signalled baseline round going on from its own files, the cap rule for a trial with no figure (`baseline/caps.py`; its cell is found from the entry since `e6707eea`, R1), the once-more round (`--rerun-of`), the harness checkout held, the command's refusal line, the audit's reach, the practice mark (`--shakedown`) | On master since `3b70cd32` |
| **What a session can reach:** the harness's own temporary place and the shared temporary directories refused, each session's own `TMPDIR`, the worktree held by identity, `physgate tiers launch-check` | On master since `f6f14aa6` |
| **What a sealed record claims:** the listing's limit, the "not vouched for" mark, the scratch record | On master since `0dccba01` |
| **The exposure register's fix:** a left review's credential removed first, every stream's refusal kept, the shown record, `decompose` looking into what it is given, `physgate tiers settle`, `physgate tiers check-target` | On master since `5ff34cae` |
| **The ablation arm in the round driver** (`R-ABL-01` §5.3), the ablation record's mark and the reportable readers' refusal of it, and a plan review's refused credential under a review mode that holds the plan | On master since `29faf9aa` |
| **The budget readers' fix:** a module review that ended is not read as a session left open, by `harness_total`, the trial assembler and the round alike (R1) | On master since `2aa36b22` |
| **What a session is given** (§2.1): the task's values with its brief, in both arms; the round's parameters held to its one role | On master since `4b592a49` and `cbcd6b45` |
| **The set-aside held to a refused resume** (R7), and a review try the machine ended written on a line of its own | On master since `aef63b33` and `660ea05e` |
| **One counted raw record a harness trial, the cell found from the entry, the gatherer** (`physgate baseline gather`), and a cell counted from its first harness round (R1, R8) | On master since `e6707eea` and `660ea05e` |
| **Nothing left or lost when a run is killed:** every credential place cleared, streams scanned before they are redacted, the launch check's reach on the source repository | On master since `4f567660` |
| **The register's walk passes over a raw trial's own session place** (§9) | On master since `9ab162b9` |
| **What a round's records say each session was sent** (§2.2), the values check of a tier, and the one-suite design writer (`physgate per-role design`, §3.3) | On master since `97fa2090` |
| **Every raw trial cleared before it is moved and checked after** (R2), and no figure from a run halted on an incident (R1) | On master since `0b734168` |
| **Each user's own temporary parents, every user's refused to every session by rule, and the launch check passing over exactly those** (§2.8, R2) | On master since `cd95c920` and `e25fc409` |
| **The stops of a raw round** (R8): a name outside the place, the stops a resume settles, no second session once a score is written, a trial that is gone | On master since `99d3f9fe` and `3546c1d8`; the words over a record of work a round left, since `3086d993` |
| **A raw session whose sentinel halted on the withheld-file check** (§4, R8): the raw record's `withheld_halt`, its exclusion in the exposure class, and the round's stop of that name, never run once more | On master since `24f1fded`; its corner cases since `76fc5557`, `a03ba1d4` and `f939716a` |
| **A second session of a raw trial only on positive proof that the first showed nothing,** through one door for every session of a raw trial (§4) | On master since `b5163b9d` and `66ee321f`, its walk and a left session's ending since `4eb84353`, `01064fa2` and `4450f986` |
| **The repair budget recorded on each run's opening line, five for new runs** (`run_started`, `repair_budget`; replay and the queue read the run's own; a line naming none reads as three), and with it the raw arm's bounds at five times a role session's (§2.2, §2.9) | **On `master` since `ba421e95`.** It touches `orchestrator/budget.py`, `events.py`, `loop.py`, `queue.py`, `repair.py`, `decisions.py`, `replay.py`, `record.py`, `arbitration.py`, `escalation.py`, `escalation_state.py`, `ui/readers.py` and the architecture specification, none of the files pinned in §2.8. By §2.9, *B* is 5 if its merge commit is an ancestor of the launch commit, and 3 otherwise; every commit of `master` since `ba421e95` gives 5 [owner-approved 5.12.2026] |
| **The held-out design files kept out of the repository**: the primary, visible and full designs (with task ids where they hold the held-out suite), written by code from the tier beneath the withheld root, the private random value, the recorded digests, and the check that the full design's held-out rows equal the primary's (§3.3) | The one-suite designs (primary, visible): on master since `97fa2090`. The full design, the private random value, the recorded digests, the public part and the equality check: on `master` since `4b535c78` (`scripts/experiment/r_role_01/designs.py`, `launch.py`'s `designs` step), with the visible design rewritten at 1 trial under rung b or c (§8.2) |
| **Gathering every one-entry raw round's records into one report** (R8). The run set's schema accepts one entry | The gatherer: on master since `e6707eea`. Its call in the launch script: on `master` since `4b535c78` (`scripts/experiment/r_role_01/launch.py`). The shakedown shows it |
| **The reviewer's protection record kept apart** | On master since `aa474d7b` |
| **The sibling-run withholding** for both arms, the review root withheld from every raw session and every session of a later trial | On master since `828128e8` |
| **The raw arm's usage-limit wait and its stop on a refused credential** (R7) | On master since `9b579adb` |
| **The record audit** (R3), `physgate baseline audit` | On master since `9b579adb`, widened in `3b70cd32`. No code requires it of a report: the launch script runs it (R3, and the launch script's row below) |
| The trial assembler scores a run whose last end waits for a person, and a run ended `escalated`, on its run branch's answer (§4) | **On `master` since `4b535c78`:** `tests/unit/evaluation/harness_round/test_a_run_that_ended_escalated_or_halted_for_a_person_is_scored_on_its_run_branch_s_answer.py` (a run ended `escalated` for its owed sign-off is scored on its merged answer; a run whose module never merged ends `done` with no answer and fails; a run halted on an incident is scored on its branch at that end and gives no figure) |
| **A practice version for the shakedown** in its own store (R6), `physgate tiers practice` and its mark | On master since `9b579adb`, marked since `3b70cd32` |
| **The control rubric's scope rule and the control skill** (§2.8), promoted by the owner on 27.11.2026 | On master since `3d349c14` |
| The launch script, `scripts/experiment/r_role_01/launch.sh` with `launch.py` and `designs.py` beside it: the pre-flight refusals (commit, clean tree, every digest of §2 and §3, the check record's digest, the binary's build, free disk, no other heavy job, the three launch checks of R2 and, beside them, the check with the owner's home named, with every output kept), the order of R8 one place at a time, one-entry raw rounds and the deferred round, pin equality across rounds, every held-out output beneath the withheld root, the record audit of every cell and every arm before the cell's report, and no report of a cell whose audit does not exit 0 (R3), the gatherer's call for each cell (R8), the report of a cell left without a raw record by its stop's name and count (R8), the resume of a round stopped under a stop its resume settles (R8), the halt-reading script, R10's counts and what it strips, the working and elapsed hours, the time rule and its cut inside the block, the stop on an exclusion of the exposure class (§4), the run-directory names (§6.4), and the shakedown's ablation trial (R6) | **On `master` since `4b535c78`**, with its tests (`tests/unit/evaluation/test_the_role_launch_runs_each_cell_in_its_order_and_shows_no_outcome_before_its_report.py`). It holds, each behind a fill the freeze sets: rule 1's third case (`may_not_start`, owner-approved 5.12.2026); rungs b and c with the `--trials 1` call and the visible design at 1 trial (`one_trial_rungs`, `visible.1.json`, owner-approved 5.12.2026); *L*₀ from the last end of either shakedown round; each counted run's opening-line budget held to *B* (fill `repair_budget`; a line naming none read as 3); the arm's three fills set when the first cell that needs them starts. The wait after a `withheld_halt` is the code's: the round keeps the record of work and refuses every start on the store until a person has removed it. Merged with it, as this text states them: rule 1 and rule 2 recomputed from the ledger and a typed fill that differs refused (`held_to_the_rule`); `gaps vector` only where `gap_allowed` allows; working hours less only the overlap of open halts with the call spans; the base held to `/Users/Shared/physgate-rounds/<round>` (`base_walked`, `base_not_private`) and held-out raw rounds in `<base>.protected-raw`; the reader after a `withheld_halt` (`beneath_held_out_root`); a halt reader with a fixed list of causes; the raw pair after the deadline; the deferred round's once-more (`--rerun-of`) and its span shared among its entries; *B* from the ancestry test of the `budget_change` fill; each run's parameter digest held to the pinned one. The visible block projects the arm's trials in every rung, so this file is frozen only with `R-ABL-01` (§8.2); the earlier ladder is not used, since rung b stands. The deferred round's once-more is the launch's (`--rerun-of`) |
| The model `scripts/experiment/r_role_01/model/sim.py` with its output (§6.3) and its test (`tests/unit/evaluation/test_the_power_model_reads_a_paired_design_as_its_interval_is_registered.py`) | **On `master` since `4b535c78`**, unchanged at the freeze commit (§6.3) |
| `experiments/R-ROLE-01/design.json` (public part) | Written by the launch script's `designs` step after rule 1, and committed in the dated fill before the first counted trial [FILL AT LAUNCH 2]. It cannot exist at the freeze |
| The analysis script for the secondaries the report does not print (§6.2: *D* without unscored pairs, blocked counts, raw end kinds, the sign-flip *p*, the two budget shares) | **On `master` since `4b535c78`, in part:** `scripts/experiment/r_role_01/secondaries.py` with its test (`tests/unit/evaluation/test_the_role_secondaries_are_read_from_a_whole_cell_as_registered.py`) prints *D* without unscored pairs, the unscored and blocked counts and the sign-flip *p*; it says the raw end kinds and the budget shares are not computed there. Those two still need a reader: they are on `master` by 9.12.2026 14:00 UTC, or they are reported "not computed" (§6.2), a rule fixed now. The rest of the script may be committed after the launch commit, before the first report (R8); these two readers may not |
| The parameter derivation script, `scripts/experiment/r_role_01/derive_role_params.py`, and the sanitised base `scripts/experiment/r_role_01/params_base.json` (§2.1) | On master since `4b535c78` |
| Report tests: the golden table, a missing record refuses, unscored counts as a fail | **On `master` since `4b535c78`:** `tests/unit/evaluation/per_role/test_the_report_reads_the_harness_against_the_raw_agent_as_registered.py` (the worked figure meets the primary reading as registered; the interval is the registered rule computed again; a flagged task runs in neither arm; a counted task's missing record refuses the report; an unscored trial weighs as a failed one; the full design's held-out rows equal the held-out design's) |
| A reader of a blocked attempt's branch (§6.2) | Not required. If absent, the count is stated as not computed |
