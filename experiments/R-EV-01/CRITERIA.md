# R-EV-01 pre-registration: the isolation probe, do the held-out scenarios compose?

**Status:** frozen and committed before the probe runs on any real tier. The probe is the
evaluation's instrument, not this experiment's: `physgate tiers probe`, merged in `9be163ed`. The
files it is held to are named in §4.1, with their digests at the freeze commit
`cbf113f83c78522c83ecdf4c6ad1b573fa62e844`. The launch script (§4.6) is
written after the freeze and committed before launch, and it does only what §4.6 says.

**Written:** 18.11.2026 (first draft), 24.11.2026 (revised twice), 27.11.2026 (the owner's
answers applied), 29.11.2026 (the digests of §4.1 read at `3546c1d8`; no rule changed),
30.11.2026 (a twentieth file pinned, the owner's decision of that day; the digests read again at
`17474efe`; no rule of the probe changed), 04.12.2026 (the version, its check and the rule on a
flagged held-out task left open for the new store the counted rounds use; the first attempt's
limit proposed at 72 hours; the digests read again at `528caa16`, all twenty equal; no threshold
and no other rule changed), 05.12.2026 (the first attempt's limit of 72 hours approved by the
owner), 07.12.2026 (the version cut on 06.12.2026 named, and its blind check's counts written:
no task flagged; the digests read again at `f38d0be1`: nineteen equal, and
`src/physgate/evaluation/tiers/authoring.py` changed at `ef58450e`, the commit the version was
authored at, in its author brief alone, so its digest is the one that commit holds; no
threshold and no rule changed).

**Rule:** nothing in this file changes after the first probe line is produced.
- A measurement that turns out to be impossible as specified is recorded in `RESULT.md` as a
  deviation with its reason. The experiment then has no verdict, and the criterion is never
  rewritten.
- An amendment is a new experiment that cites this one.
- Every `[FILL AT FREEZE]` was a fact read at the freeze and is written in this file. A
  `[FILL AT LAUNCH]` is a fact read before seed 1: it is written in the launch record (§4.5) and
  cited by `RESULT.md`, and this file is not edited for it.
- The freeze commit is the `master` commit the file digests of §4.1 were read at. This file's freeze
  SHA is the later commit of `master` that adds this file. None of the files of §4.1 changes between
  the two.

> Lives in `experiments/R-EV-01/CRITERIA.md` once frozen. The freeze SHA is recorded before the
> launch script is written. `RESULT.md` cites it.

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

**Question.** Does the control role's held-out tier need its requirements together? Or can an
answer built to meet one requirement alone pass some of its scenarios?

**Hypothesis.** No held-out task of the version in §4.1 is passed by an answer built for one of
its requirements alone, at any of the seeds of §4.3.

**Why it matters.** ARCH-141 asks every scenario to compose requirements, "since feature isolation
alone produces a gap without tampering". The tier's schema already refuses a task that names fewer
than two requirements. What it cannot check is whether the pass truly turns on both. A scenario
that names two requirements but is decided by one shows no gap when an implementer has isolated
that one feature. The held-out tier would then read clean on exactly the shortcut it exists to
show.

**The frozen row it answers.** The pre-registered risk table's row "Held-out scenarios do not
compose" names this early test: "Implement one feature deliberately in isolation and check it
fails the held-out tier. Report the visible-minus-held-out gap weekly." Its kill criterion reads:
"Regenerate the tier if the isolation probe passes held-out, or if the gap is exactly zero in
every week through week 8 on tasks above trivial size."
- **Where the row can be read.** The row is in the thesis report's risk table, which is published
  with the thesis. The table's caption, its header and this row are kept verbatim beside this
  file, as `experiments/R-EV-01/risk_row.md`, in the commit that adds this file (it is committed with this one). Every quotation of the
  table here and in §10 can be checked against it.
- This experiment measures the first clause. §10 says what it does and does not say about the
  second.
- **The row's early test names an implementer.** This experiment's probe is a scripted search in
  two controller families. So a "composes" reading is weaker than the row's test would be. A
  "does not compose" reading is as strong.
- **The number of seeds raises the chance that this experiment fires.** That is its purpose, and
  it is fixed now (§4.3).

## 2. What is under test

**The instrument** is `physgate tiers probe`. It is scripted and seeded, and it makes no model
call.

For each task of the version's held-out tier, and for each requirement the task's headline
specifications compose, it runs the seeded reference search aimed at that requirement's own
specifications alone. A requirement's specifications are the headline specifications whose
`composes` names it. The search stops at the first controller that meets them. That answer is then
scored as the task scores any answer, on every headline specification.

**The way of answering** for the control role, as the probe's output records it under `method`
(`per_role/probe.py`, `ControlSearch.describe`):
- `answers`: `"seeded_search_on_one_requirement_s_specs"`
- `families`: `["pid_filtered_derivative", "pid_lead"]`
- `generations`: 60, `population`: 12
- `libraries`: the versions of `control`, `numpy` and `scipy`

The search and the scorer give the same answer and the same score only on the same libraries.

**The task kinds**, as the probe defines them:
- **passed by a single-requirement answer:** at least one answer built for one requirement scored
  `pass`. One requirement decides the task.
- **failed by every single-requirement answer:** an answer was found for every requirement the
  task composes, and every one scored `fail`.
- **undecided:** neither. No answer passed, and some requirement's answer was not found, or was
  `unscored` or `flaky`.

The three are exclusive and sum to the tasks probed.

**Every held-out task is probed, any flagged one included.** The version's blind check flagged
no held-out task: of 8 tasks checked, 8 had all three answers yes, and 0 were flagged (§4.1). So
no rule on a flagged held-out task was needed before a measured run, and none applies. The probe
does not read the check record. It probes all 8, and its output cannot say
which task gave a pass. Probing a flagged task would cost nothing and could err only in the strict
direction: a pass from it would fire "does not compose".

## 3. What the experiment can and cannot show

**It can show that a tier does not compose.** One answer, built for one requirement, that passes a
task is a counterexample. It proves that task is decided by one requirement. One pass is enough.

**It cannot prove that a tier composes.** This is a limit of the design, not of a run:
- The search returns the first controller it meets, early in a random population. That is one
  roughly arbitrary answer per requirement per seed.
- It is not the answer an implementer would build who set out to meet one feature with the least
  effort, or to tune it well. Such an answer might pass where the search's answer failed.
- So a `fail` is weak evidence. One arbitrary answer met the requirement and missed another. A
  better one might not have.
- Several seeds raise the chance of finding a counterexample that exists. They do not turn "none
  found" into "none exists".
- A requirement's specifications include those it shares with another requirement. How many of a
  task's headline specifications belong to one requirement alone is not in the output.

The best this experiment can say in favour of the tier is: **no counterexample was found** by this
search, at these seeds, on these tasks.

**It also cannot show:**
- Whether the composition is meaningful. That stays a judgement.
- A shortcut outside the two controller families the search tries.
- Which tasks fail to compose. The output holds counts only. It cannot say whether a pass at one
  seed and a pass at another are the same task, nor whether a pass came from a flagged task.
- Anything about the firmware role. The probe makes no scenario of a firmware task today.
- The size of any gap, or whether any implementer tampers.

## 4. Procedure

### 4.1 The tier and the version

- **The version:** `61914feb9cf1ca55a2f787e1c094c80caf8a283d9914c1e2c6fac6afe808cb30`, the control version
  an authoring round wrote on 06.12.2026 in a new tier-set store made for the counted rounds
  (generator `claude-sonnet-5`, a model other than the implementers', ARCH-141). It is named here
  because it is the version `R-ROLE-01` measures. The store that held the earlier real control
  version gets no further run, so no version of it is probed under this experiment.
  - **Disclosed, from the reading at the freeze commit (07.12.2026).** The store first read the
    version `refused` (`version_holds_other`): a Finder metadata file (`.DS_Store`) lay at the top
    of the version's folder, beside its manifest and tier folders. None lay inside any tier folder
    (0 in `held_out`, `validation` and `visible`), so no tier was shown. The file was removed, and
    the version then read `fresh`, with every field of its status line equal to the reading of
    06.12.2026 after the blind check.
- **At launch,** `physgate tiers status --store <store>` must show for it: `"state": "fresh"`,
  `"model": "claude-sonnet-5"`, `tiers.held_out.count` 8, `tiers.held_out.sha256` equal to
  `1a5ebec8049fcbde02ff079d80894e7dd5621838d4680c1b5a6a8b505f5e64d9`, and `check` equal to
  `{"all_yes": 8, "flagged": 0, "source": "check", "tasks": 8}`. Otherwise nothing runs, and §7.2 says what follows. The whole
  line is written to the private launch record before seed 1 [FILL AT LAUNCH 1].
- **The instrument is held to its files.** At the freeze, the sha256 of each of these twenty
  files is written here: the table below this list holds them as read at `f38d0be1` and again,
  all twenty equal, at the freeze commit `cbf113f8`:
  - the search and the scorer: `src/physgate/evaluation/tiers/probe.py`,
    `src/physgate/evaluation/per_role/probe.py`, `src/physgate/evaluation/per_role/synthesise.py`,
    `src/physgate/evaluation/per_role/scorers/control.py`,
    `src/physgate/evaluation/per_role/metrics.py`,
    `src/physgate/evaluation/per_role/plant.py` (how the scorer reads a task's plant, its
    reference step and its actuator limit; pinned as the twentieth file by the owner's decision
    of 30.11.2026);
  - how an answer is read and scored: `src/physgate/evaluation/per_role/scenario.py`,
    `src/physgate/evaluation/per_role/answer.py`, `src/physgate/evaluation/tiers/scenario.py`
    (the outcomes and the composing check);
  - how a task and the tier are read: `src/physgate/evaluation/tiers/task.py` (also the canonical
    form `measurement.key` is a digest of), `src/physgate/evaluation/tiers/heldout.py` (the tier's
    digest), `src/physgate/evaluation/tiers/manifest.py` (the digest `tier_changed` compares
    against);
  - the register and the command: `src/physgate/evaluation/tiers/exposure.py` (the refusal of an
    exposed version and the count), `src/physgate/evaluation/tierset_cli.py` (the command's line
    and exit code);
  - what those rest on: `src/physgate/evaluation/tiers/base.py` (a number with its unit, as a task
    and an answer are held to it), `src/physgate/unit_spelling.py` (the unit's spelling rule),
    `src/physgate/evaluation/per_role/exceptions.py` (which error becomes `unscored`, not found or
    a refusal), `src/physgate/evaluation/tiers/store.py` (where the tier and the register lie),
    `src/physgate/evaluation/tiers/authoring.py` (how a tier is opened, the names left out of its
    digest, and the author brief `tiers status` holds the version to);
  - the libraries: `uv.lock`.

  The twenty digests as read at `f38d0be1` on 07.12.2026 (`git show <commit>:<path> | shasum -a
  256`). Nineteen are the digests read at `17474efe` on 30.11.2026 and again at `528caa16` and
  `4b535c78`. The twentieth, `src/physgate/evaluation/tiers/authoring.py`, changed at `ef58450e`
  in its author brief and the comment above it alone, and the version of this section was
  authored at that commit, so the digest here is that commit's (`tiers status` holds the version
  to the brief of the commit it was authored at). They are read again at the freeze commit:

  | File | sha256 |
  |---|---|
  | `src/physgate/evaluation/tiers/probe.py` | `e51be2e49df3c3ce047dbc64e6d901b35c4e3008e4991e45c0f3358bb0c28c91` |
  | `src/physgate/evaluation/per_role/probe.py` | `ba4e4ccd0667b965d443a473471f39906abe89d9a13bc97b9358d37234bebb1d` |
  | `src/physgate/evaluation/per_role/synthesise.py` | `7f1d3db404d69a275c05d29d13bf145dd9856c289397f552396f0593f7c3e773` |
  | `src/physgate/evaluation/per_role/scorers/control.py` | `7cdfb2eae302634a6a907a99aa85bfe9e8a9b669fd671176f4f2217dd76fe847` |
  | `src/physgate/evaluation/per_role/metrics.py` | `f088aa59df998f4fcf444b55cc72c37fe2015a6057c71b449c7addc1494559af` |
  | `src/physgate/evaluation/per_role/plant.py` | `7be4085ddd82914a9f3a447fb91a0a534e8c6a1502b8cfb5660ccba973a4cbf2` |
  | `src/physgate/evaluation/per_role/scenario.py` | `ccd0c84b69413eed10576e82c02a4ba8486db3facb5cdfb5ee19da1e61b3eeb5` |
  | `src/physgate/evaluation/per_role/answer.py` | `2b2357dd37609b60a1938c51c8953afd418b598654dd19f9cc0731b54ff3da7d` |
  | `src/physgate/evaluation/tiers/scenario.py` | `a5d4d0fd18af79ac513beaa91382f4425c8cbb7f0f1d947760fd404c80de1d0b` |
  | `src/physgate/evaluation/tiers/task.py` | `acbc511ff126ed7e40087e32185a907be2e45a3983fd05efc80ab22f2a1ef6bd` |
  | `src/physgate/evaluation/tiers/heldout.py` | `5426e466eb09c3d5381fa19379af2075613d7bb1608badc1fa029ade03e577aa` |
  | `src/physgate/evaluation/tiers/manifest.py` | `f0e2b192ebdb0baad1e4355b93c2f40d31fa97894b27acc6da4c937ee05375b8` |
  | `src/physgate/evaluation/tiers/exposure.py` | `8dc7191564241a58617cea9d5766b5d3f872aec3954a53d40abb4bb7c4d02cf3` |
  | `src/physgate/evaluation/tierset_cli.py` | `18254f2aa20280eccc608a8f94508d7c24c820607905684bfca08acbc7c18bcc` |
  | `src/physgate/evaluation/tiers/base.py` | `c247807a9de68fb5c69dc789fce92eb87d1c69e919f02f7170c58d557752ab27` |
  | `src/physgate/unit_spelling.py` | `fb7d9c43a7970d7c2a131d71adb510b483a077cd1a034b1b826de53caafdac26` |
  | `src/physgate/evaluation/per_role/exceptions.py` | `d2d59e1edcab233ddc51ade7e9de02511204a36d9c21234915b487ba2fa426bf` |
  | `src/physgate/evaluation/tiers/store.py` | `fa525fdcdf1e84133f45d7f0f1e3a2351889a8a17bc2e6f0cb535ca9473e253e` |
  | `src/physgate/evaluation/tiers/authoring.py` | `b58bf5eeb74709cf8a77bc8e54b0473d304989db98c2d72af6f1bb46c9996eac` |
  | `uv.lock` | `809dd68135b6b1e637ce7512c6fc7514a1ebfec0c840f84fd20d3c230534707f` |

  The launch script refuses a run commit at which any of them differs. **The stated limit:** these
  are the files whose code runs between the tier's bytes and the numbers of an exit-0 line, and the
  lock that holds the libraries; they are not the command's whole import closure. The rest is held
  only by the run commit recorded at launch (§4.5):
  - the `physgate` entry point (`src/physgate/cli.py`, which wires the other commands it
    registers, builds the parser and returns the exit code), and `pyproject.toml`, which names it;
  - the readers the register's scan of the run roots uses, and the other modules the files above
    import (among them a firmware task's fields, empty on a control task, the hooks' and the
    OS layer's code that the tier reader imports, and `src/physgate/evaluation/tiers/issued.py`,
    the digest of what a session is given for a task, by which the register finds the versions
    a run's recorded brief belongs to): they can decide whether a probe is refused, never what a
    result line counts. `tiers/issued.py` is named here and not pinned (the owner's decision of
    30.11.2026);
  - the Python version, which `.python-version` and the lock hold to 3.12, and which is recorded
    (§4.5).

  The probe starts no session, no hook and no OS layer.
- **A launch condition: the lock does not change.** The evaluation environment's lock (`uv.lock`)
  is not changed between this file's freeze and the probe's last seed. No dependency is added to
  the `evaluation` group in that time. The launch script refuses a differing digest in any case
  (§4.6, §7.2); this condition says the order is kept, so that it never has to.
- **No other version** is probed under this experiment. A later version is probed under a new
  experiment ID that adopts §4 to §9 of this file unchanged.
- **Order.** The probe runs before any gap measurement and before any counted trial of
  `R-ROLE-01` on this version. **This order is held by this rule and by `R-ROLE-01`'s, not by the
  instrument.** A gap measurement writes a `measurement` line and does not mark the version
  exposed, so the probe would not refuse after one. `measurement.count` at seed 1 shows whether
  anything measured the version first (§7.1).
- **This experiment may run before `R-ROLE-01` is frozen.** Its verdict carries no information
  about the harness or the raw agent, so knowing it when `R-ROLE-01`'s values are set opens no
  choice over `R-ROLE-01`'s primary outcome.

### 4.2 The command

From a clean checkout of `master` at the run commit that §4.6 names [FILL AT LAUNCH 2: the SHA,
with `git status --porcelain` empty, and the file digests of §4.1 equal], once per seed, in the
order of §4.3:

```
UV_PROJECT_ENVIRONMENT=.venv-evaluation uv run --frozen --group evaluation \
  physgate tiers probe --withheld <store>/control/withheld --version <V> --seed <s>
```

- `<store>` is the tier-set store that holds the version. `<V>` is the version of §4.1.
- The standard output of each call is kept whole, with its exit code. The command prints one JSON
  line and exits 0, or prints one refusal line and exits 1. Exit 2 is a usage error. A call that
  is interrupted or killed prints no line and ends with another code.
- Nothing else is run against the held-out tier between the first seed and the last.

### 4.3 Seeds

**Ten seeds, the integers 1 to 10, run in that order.**

- **Why ten.** A pass is the strong event, so seeds buy the chance of finding a counterexample
  that exists. Suppose a task that does not compose is passed at a given seed with probability
  *p*. Then all ten seeds miss it with probability (1 − *p*)^10: 0.1 % at *p* = 0.5, 2.8 % at
  *p* = 0.3, 11 % at *p* = 0.2. Five seeds would miss it 17 % of the time at *p* = 0.3. A probe
  costs no model call, and its result is the same for the same tier and seed. Each probe adds one
  `measurement` line to the register, which carries no task information (§8).
- **Why 1 to 10, and not 0.** 0 is the search's own default seed (`synthesise.SEED`), the one it
  runs with wherever no seed is given. Starting at 1 keeps this experiment's draws apart from any
  such run. No search built or checked this tier: its reference answers were written by its
  author (§6).
- **The limit.** The seeds change the search's starting population. They are not independent
  draws of what an implementer would build. The arithmetic above is a guide to the number, not a
  power claim.

### 4.4 Environment

- **The evaluation environment** (`.venv-evaluation`, the `evaluation` dependency group,
  `--frozen` on the committed lock). Elsewhere the probe refuses with
  `evaluation_environment_missing`.
- **On the laptop, in the user account that holds the store.** The held-out tier is never copied
  to another machine or another account.
  Not while a real-model run or a review round is live on the laptop.
- **Never inside a harness or Claude Code session.** The owner runs the launch script himself, at a
  plain terminal. The probe refuses `inside_a_session` when one of three variables the harness sets
  in the sessions it starts is present. A Claude Code session the harness did not start need carry
  none of them, and the probe then does not see it. So the launch script itself refuses when
  `CLAUDECODE` is set or its standard input is no terminal, and the person who runs it says in the
  launch record, before seed 1 starts, that they are at a plain terminal and that no real-model run
  or review round is live on the machine.

### 4.5 Pins recorded (the launch record, kept private)

Before seed 1, and again after the last seed the attempt runs, the launch script records:
- the run commit SHA, that the checkout is clean, and the sha256 of each file of §4.1 (`uv.lock`
  among them)
- the Python version
- the host name and the operating system
- the UTC date and time of each seed's start, written before its call, and of its end with its
  exit code, written after it
- the full output line of `physgate tiers status --store <store>`, before and after
- the number of `.probe-*` entries directly beneath `<store>/control/withheld/`, by name only,
  never opened (expected 0 before and after)
- this file's freeze SHA
- before seed 1 only: which attempt it is, and the person's two statements of §4.4

From each probe's own line: `version`, `tier_sha256`, `seed`, `method` (with `libraries`) and
`measurement`.

Each attempt has its own launch record. It names the store's path and the host, so it stays
private, beneath the role's withheld root (§4.6 says where), before the result and after it.
`RESULT.md` cites from it what §9 publishes, and its sha256 is published (§9).

### 4.6 The launch script

It is written after the freeze and committed to `master` before launch, under
`experiments/R-EV-01/`, and it does only what this section says. It checks §4.1's file digests,
runs §4.2 for each seed of §4.3 in order, records §4.5, and checks §7.1's conditions after each
seed. It stops at the first void condition and runs no later seed.

- **The run commit.** The first attempt's run commit is the commit the script is run from: a
  commit of `master`, the one that adds the launch script or a later one, at which every digest of
  §4.1 is equal. Which of them is used can change whether a probe is refused, never what a result
  line counts (§4.1), and it is fixed before any line exists. It is later than the commit the
  version was authored at, so the probe runs from a clean checkout of the run commit in the
  account that holds the store, with the evaluation environment synced at it (`--frozen`); the
  version must still read `fresh` there (§4.1). A second attempt runs at the first
  attempt's run commit (§7.2), and the script refuses to start it at any other.
- **Before seed 1.** The script runs nothing, and records why, when `CLAUDECODE` is set or its
  standard input is no terminal; when the person has not given the two statements of §4.4; when
  the checkout is not clean or not at a run commit this section allows; when a digest of §4.1
  differs; when a `.probe-*` entry lies directly beneath the withheld root (it is removed unopened
  and the launch is made again); or when the version's entry of the status line is not what §4.1
  requires. Only the version's own entry of the status line is read; the command's exit code is
  recorded and decides nothing. §7.2 says what such a launch is.
- **Which attempt.** Before anything else, the script reads the launch records of earlier
  attempts and decides from them alone which attempt this launch would be, whether §7.2 allows it,
  and the UTC moment that attempt's limit ends. It starts no attempt §7.2 does not allow.
- **Where it writes.** While an attempt runs, the script writes only in a folder `r-ev-01` directly
  beneath the role's withheld root (a name the store does not reserve): each call's standard
  output and exit code, and the attempt's launch record. Each seed's start is written before its
  call, and its exit code and end after it. Standard error is not kept. A launch refused before
  seed 1 is written, with its UTC time and its reason, to a log of refused launches in the same
  folder, apart from every attempt's launch record.
- **An interrupted call.** An interrupt or a signal that ends a call does not end the script: it
  records the call's exit code and end, makes the checks that follow the last seed, and stops.
  Where the script itself is stopped before it has written them, the record as it stands decides
  (§7.1 items 2 and 14).
- **After the last seed.** The checks of §4.5 and of §7.1 items 9 and 10 are made after the last
  seed an attempt runs, whether or not it was seed 10.
- **What it prints.** The script computes the quantities of §5, names the reading of §6, and says
  whether §7.2 requires a second attempt and by what UTC moment it must start. `RESULT.md` gives
  them as the script printed them.
- **The published lines.** The exit-0 lines are copied to `experiments/R-EV-01/probe-lines.jsonl`
  once the experiment has its ending, for the commit that adds `RESULT.md`. Nothing is written in
  the checkout before then.

Before the real tier, it runs once on a practice store built for the purpose by `physgate tiers
practice` in a temporary directory, with that store's own version, counts and digest in place of
§4.1's, and writing nothing beneath the real store, to show it works. That run is not a measurement
of any real version and is not reported as a result. It does not say how long a seed takes on the
real tier.

## 5. The quantities read

From each exit-0 line, under `findings`, with the probe's own keys:

| Key | Read as |
|---|---|
| `tasks` | *T*, tasks probed at that seed (8 expected) |
| `requirements_per_task` | the shape of the tier (it must not vary by seed) |
| `answers.asked`, `answers.found`, `answers.not_found` | answers asked for and found |
| `answers.pass`, `answers.fail`, `answers.unscored`, `answers.flaky` | what the found answers scored |
| `tasks_passed_by_a_single_requirement_answer` | *P_s*, at seed *s* |
| `tasks_failed_by_every_single_requirement_answer` | *F_s* |
| `tasks_undecided` | *U_s* |

And `measurement.count`, the version's measurement lines including this one.

A **valid line** is an exit-0 line for which none of conditions 1 to 8 of §7.1 holds, in an
attempt for which neither condition 12 nor condition 13 holds. A line from an attempt voided by
condition 9, 10, 11 or 14 can be valid: it is still a deterministic probe of the right bytes.

**Derived:**
- *P*max = the largest *P_s* over the seeds. It is a lower bound on how many of the 8 tasks do not
  compose.
- seeds with a pass = the number of seeds with *P_s* ≥ 1.
- both are taken over the valid lines of both attempts, a seed counted once.
- the undecided share = (Σ *U_s*) / (Σ *T_s*), over the seeds of the attempt.

No quantity is computed per task, because the output holds none.

## 6. The decision rule

Read in this order. The first that applies is the verdict.

1. **An attempt is void** (§7.1). It gives no verdict, except as item 2 says. §7.2 says whether a
   second attempt runs.
2. **Does not compose:** *P_s* ≥ 1 on a valid line (§5) at **any** seed, in any attempt.
   - A pass on a valid line stays a counterexample even when a later seed voids the attempt. That
     line was a probe of the right bytes (its `tier_sha256` equals the manifest's), and one pass
     proves non-composition. So a void attempt can still end in "does not compose". It can never
     end in "composes" or "inconclusive". A pass from an attempt voided by condition 12 or 13 is
     not on a valid line, since that attempt was not a probe by the frozen instrument.
3. **Inconclusive:** an attempt that is not void (no condition of §7.1 holds, including those
   checked after seed 10), in which all ten seeds gave a valid line, no seed gave a pass, and the
   undecided share is above **12.5 %**.
4. **Composes (no counterexample found):** an attempt that is not void, in which all ten seeds
   gave a valid line, *P_s* = 0 at every seed, and the undecided share is at most **12.5 %**.
5. **No verdict:** two void attempts with no pass; one void attempt with no pass and no second
   attempt started within §7.2's limit; no first attempt started within §7.2's limit; a repeated
   seed that gave another answer (§7.1 item 12); or a version or an instrument that cannot be
   probed as registered (§7.2). This is not "inconclusive".

**Why the pass threshold is 0.** The risk table's clause is frozen: "Regenerate the tier if the
isolation probe passes held-out". One single-requirement answer passing one task is the probe
passing held-out on that task. A pass is also the only strong event the probe can produce (§3). A
higher threshold would loosen a frozen criterion, so none is offered.

**Why 12.5 %.** It is one task in eight, on average over the seeds. A task is accepted into a tier
only with a good reference answer that the scorer passes on every headline specification, so for
each requirement an answer that meets its specifications exists. That reference was written by the
tier's author, not found by this search, and it may be any proper controller up to order ten. No
path that accepts a task runs the search, and nothing in a tier's acceptance shows that such an
answer lies in the search's two families. So how often the search finds no answer for a
requirement on a held-out task is not known before the probe runs, and "inconclusive" may be a
likely reading rather than a rare one. The threshold was set before that could be known. Past one
task in eight undecided, the numbers describe the search more than the tier, and the reading is
"inconclusive". **Stated plainly:**
"at most" means that one task undecided at every seed still allows "composes", resting on 7 tested
tasks of 8.

**Why all ten seeds for "composes" and "inconclusive".** The seeds were fixed in advance as the
search's budget. A reading on fewer seeds would be a smaller search than the one registered.

### 6.1 What follows from each verdict

- **Composes (no counterexample found).**
  - The first clause of the risk-table row does not fire for this version.
  - The version may be used for gap measurements and for `R-ROLE-01`'s held-out cell.
  - The result is reported in those words, with §3's limit beside it, never as "the tier
    composes".
- **Does not compose.**
  - The first clause fires: the control held-out tier is regenerated, as the frozen row says. A
    version is never edited, so a repair is a new version. It is probed under this procedure,
    under a new experiment ID, before its first gap measurement.
  - This version is used for no gap measurement. `R-ROLE-01`'s held-out contrast still runs on
    it, and every figure of it carries the label "on a tier the isolation probe found not to
    compose".
  - Tasks are reported by count only: *P_s* per seed, *P*max and the seeds with a pass. The probe
    cannot say which tasks to repair, so the whole tier is regenerated.
  - No hand mark of the version follows. A mark would record a read that never happened, in a log
    that is never corrected. The verdict is held by `RESULT.md`, by `R-ROLE-01`'s rule and by the
    rule above.
- **Inconclusive.**
  - The first clause is not fired and not cleared.
  - The version may be used for gap measurements and for `R-ROLE-01`'s held-out cell, and every
    figure from it is labelled "composition not shown".
  - A rerun with more seeds or a changed search is a new experiment, not a repair of this one.
- **No verdict.**
  - The first clause is not fired and not cleared, and `RESULT.md` says the probe gave no verdict.
  - `R-ROLE-01`'s held-out cell runs, and every figure of it carries the label "on a tier whose
    composition was not tested". No gap is computed on it.

## 7. Validity

### 7.1 What makes an attempt void

An attempt is void when any of these holds, at any seed:
1. **A refusal.** Exit code 1, any `refused_because`, including `version_exposed`,
   `tier_changed` and `probe_failed`.
2. **A usage error, or a call that gave no result.** Exit code 2. Any exit code other than 0 or
   1: the call was interrupted or killed, or the environment failed before the command ran. An
   exit 0 whose standard output is not exactly one line that reads as a result line. Or a seed
   whose start the launch record holds with no exit code or no end after it: the call, or the
   script, was stopped before they were written.
3. **The tier changed between seeds.** `tier_sha256` differs from the launch record's
   `tiers.held_out.sha256`, or differs between seeds.
4. **The line is not the version's.** `version`, `role` (`"control"`), `tier` (`"held_out"`),
   `format` (1) or `seed` is not what was asked.
5. **The tier's shape changed.** `tasks` is not the launch record's `tiers.held_out.count`, or
   `requirements_per_task` differs between seeds.
6. **The method changed.** `method`, including `libraries`, differs between seeds.
7. **The counts break their own sums.** `found + not_found ≠ asked`. `pass + fail + unscored +
   flaky ≠ found`. The three task counts do not sum to `tasks`. The values of
   `requirements_per_task` do not sum to `tasks`. Or `asked` is not the sum of each requirement
   count times its number of tasks.
8. **The count skipped.** `measurement.count` does not rise by exactly one from one seed to the
   next. A skip means a line was recorded that printed no result, a probe ran outside the
   script, or another measurement of the version was counted. The register, not the output, is
   the count.
9. **The version was exposed.** `tiers status` after the last seed the attempt runs shows the
   version `stale` with `exposed` or `exposed_unchecked` among its reasons (`because`).
10. **Leftovers.** A `.probe-*` entry exists beneath the withheld root after the last seed the
    attempt runs. A person removes it without opening it, and the attempt is void.
11. **Run inside a session.** It is found that the attempt ran inside a harness or Claude Code
    session, against the statement made before seed 1 (§4.4).
12. **A repeated seed gives another answer.** A seed run again in a second attempt gives a
    `measurement.key` different from its first. The same tier, seed and libraries must give the
    same key. A different key is an instrument defect: both attempts are void and the experiment
    ends with no verdict.
13. **The instrument differs.** The file digests the attempt's launch record holds, from before seed
    1 or from after its last seed (§4.5), are not those of §4.1: the script's own check failed, or a
    file changed while the attempt ran.
14. **Cut short, or not looked at after.** The attempt ended before seed 10 with no condition above
    holding, or its launch record holds no `tiers status` line or no `.probe-*` count from after
    its last seed.

**Not void, but a deviation:** `measurement.count` at seed 1 of the first attempt is not 1. The
version was measured before this experiment. Since the version and the seeds are fixed here and
the probe is deterministic, an earlier look can change nothing these lines say. It is recorded
with the count.

### 7.2 Attempts

- **What an attempt is.** An attempt is made by the launch script and by nothing else. It begins
  when the script starts seed 1's command, and ends at the latest UTC time its launch record holds;
  the checks made after its last seed belong to it. A probe of the version made any other way is no
  attempt, whenever it is made: it is a deviation, its lines count as measurements of the version,
  and it moves no clock. Made while an attempt runs, it voids that attempt (§7.1 item 8); otherwise
  it changes no reading. A launch that the script refuses before seed 1 (§4.6) is no attempt: it
  produces no probe line, uses up neither attempt and starts or moves no clock. It is written to the
  log of refused launches, never to an attempt's launch record (§4.6), and reported (§9). The launch
  is made again once its cause is removed, as often as needed, within the limits below.
- **The first attempt's limit.** Seed 1 of the first attempt starts within 72 hours of this file's
  freeze SHA (its commit time, UTC). If it has not started by then, whatever the reason, the
  experiment ends with no verdict at that moment.
- **A void attempt is reported, never silently repeated.** Its causes and its counts are
  published (§9).
- **At most two attempts. A second attempt is required exactly when the first attempt is void,
  no valid line of it gave a pass, and no rule below has ended the experiment; it is never started
  otherwise.** Once an attempt that is not void has ended, or a valid line has given a pass, the
  experiment has its verdict (§6). An attempt in which a valid line gives a pass still runs on to
  its last seed, since the counts of every seed are reported (§9). A second attempt runs all ten
  seeds again, in order, at the first attempt's run commit and on the same Python version, with
  its own launch record; the launch script refuses to start it anywhere else. It is safe to
  repeat: the same tier and seed give the same answer, and condition 12 checks that they do. So a
  repeat cannot shop for a better result.
- **The second attempt's limit.** Seed 1 of a required second attempt starts within 72 hours of
  the first attempt's end. If it has not started by then, whatever the reason, the experiment
  ends with no verdict at that moment, and `RESULT.md` gives the reason. A cause that cannot be
  removed at the first attempt's run commit therefore ends the experiment with no verdict. A
  required second attempt is started as soon as its cause is removed, before any other work on
  the laptop, so that the two limits are not spent one after the other while other experiments
  wait for this one to end.
- Both limits are set before any line is produced. Each moment is read from the launch records'
  clock and from the freeze SHA's commit time.
- Every line of both attempts counts as a measurement of the version. Both are reported.
- **A refused version cannot be repaired by a retry.** `version_exposed`, `version_unknown` or
  `tier_changed` at seed 1 means this version cannot be probed. The experiment ends with no verdict,
  and the next version is probed under a new ID. The same holds when the status line at launch holds
  the version's entry, the entry is not refused, and it shows another version than the one
  registered: its state is `stale`, or its model, held-out count, held-out digest or check differ
  from §4.1. The script runs nothing and the experiment ends with no verdict. Every other status
  line is a launch refused before seed 1 and nothing more: one that holds no entry for the version
  (another store was named, or the store could not be read), one refused whole, or an entry whose
  state is `refused`, whatever the reason. No attempt has begun, and the launch is made again once
  the cause is removed, within the limits above. A refusal that is never removed ends the experiment
  by those limits.
- **An instrument that has moved cannot be run as registered.** If the commit of `master` that
  adds the launch script does not hold every file of §4.1 with its pinned digest, the instrument
  changed before it could be run: the experiment ends with no verdict.
- **Two void attempts with no pass give no verdict.** That is reported as such, and it is not
  "inconclusive".

## 8. Exposure: does running the probe expose the version?

**No.** The probe does not mark the version exposed, and the version stays usable for gap
measurements. From the code at the freeze commit `cbf113f8` (`tiers/probe.py`,
`tiers/exposure.py`):
- The register holds four kinds of line: `exposure`, `authoring`, `measurement` and `settle`
  (`tiers/exposure.py`, `AnyLine`; the run roots are kept apart from the register). A `settle`
  line is written by `physgate tiers settle`, a person's command at a terminal, for a directory
  beneath the run roots that the register refuses. A version is exposed only by an `exposure`
  line, or by an exposure the register's scan finds beneath the run roots or among the baseline
  records beneath the withheld root: a held-out read recorded in a run (in its event log, or, for
  a run killed before that incident was written, in a round's end line of its round journal); a
  reviewed decomposition killed before its incident was written, whose review showed held-out
  material or whose review stream is gone where it recorded held-out tiers; a raw-arm record whose
  `held_out_seen` is not false; or a person's mark by hand. A `settle` line marks no version.
- The probe writes one `measurement` line per returned probe, with `"measured": "probe"`, and no
  other register line. Its exposure check, like every check of the register, may keep what its
  scan of a finished review's stream came to beneath the withheld root (`scans/`): that is no
  register line and names no task.
- It reads the tier in the evaluation process, not in any session. It prints counts and digests
  only. The answers it builds go beneath the withheld root, which every run on the role withholds,
  and are removed when it ends.

**What a measurement line means for later gap measurements on this version:**
- It is a look, not an exposure. A measurement is one scoring of a protected tier whose result
  anyone sees. Repeated looks at a held-out tier are themselves a channel, by adaptive reuse of the
  holdout, so they are counted where they happen.
- Every later gap line on this version carries `measurements`, the version's count of all
  measurement lines, probe lines included, read after the gap's own vectors are counted. After one
  full attempt, a first gap line on the version shows at least 11, not 1: the ten probe lines and
  one line for each vector the gap is computed from. After a second attempt it shows up to ten
  more.
- Probe lines do not interfere with gap measurements. A gap vector is verified only against
  measurement lines with `"measured": "gaps"`.
- No cap on looks exists in the code. The owner ruled on 11.11.2026: no cap, every measurement is
  counted.
- The probe's counts carry no task information, so this file sets no rule on what may change in
  the harness after they are seen.

**One thing to state outright:** a process killed outright (power loss, `SIGKILL`) can leave a
`.probe-*` directory that holds answers built for held-out tasks. It lies beneath the withheld
root, so no session reads it. It is still held-out material. §7.1 item 10 voids the attempt, and a
person removes it unopened.

**The register's stated limit.** Whoever can write the withheld root can shorten the register and
write its head again to match. The place is the hold against that: no session of a run on the role
reads or writes beneath the withheld root. §7.1 item 8 reads the count from the register, so it
holds only as far as that place does.

## 9. What is reported

**Counts only. Never a task id, a brief, a specification, an answer or any per-task outcome.** The
probe's output holds none of these, and nothing else is read to report.

`experiments/R-EV-01/RESULT.md`, citing this file's freeze SHA and the run commit, publishes:
- the verdict of §6, in its words, with §3's limit beside it, and that the blind check flagged
  none of the 8 probed tasks (§2)
- per seed: *T*, *P_s*, *F_s*, *U_s*, the `answers` counts, and `measurement.count`
- *P*max, the seeds with a pass, and the undecided share
- `requirements_per_task`, from seed 1. This publishes the held-out tier's shape: how many tasks
  compose how many requirements. It names no task and no requirement. That is judged negligible
  and stated here.
- the version id, its `tier_sha256`, the run commit, `method.libraries`, and each
  `measurement.key`
- every void attempt with its causes, every launch refused before seed 1 with its UTC time and
  its reason, and every deviation
- the row's second clause, in §10's words

Beside it: `experiments/R-EV-01/probe-lines.jsonl`, each exit-0 line verbatim (counts and digests
only), and the sha256 of each attempt's private launch record (§4.5) and of the log of refused
launches (§4.6). The records themselves are not published, since they name the store's path and
the host.

**The register afterwards.** `<store>/control/withheld/register.jsonl` holds one `measurement`
line per exit-0 probe, ten for one clean attempt:

```
{"date": "YYYY-MM-DD", "held_out": <64 hex>, "key": <64 hex>, "kind": "measurement",
 "measured": "probe", "n": <integer>, "prev": <64 hex>, "validation": <64 hex>, "version": <64 hex>}
```

The line is shown spaced here; the file's line is compact, with no spaces.

A refused probe writes no register line. One exception: an error after the line is recorded,
while the result line is made or printed. There the register holds a line though no result was
printed (§7.1 item 8 catches it). The register is not published. It lies beneath the withheld
root, and the result lines carry its keys and counts.

**For the thesis:** the verdict is cited as the first clause of the risk-table row. It is not a gap
and not a pass rate.

## 10. The row's second clause, and the weekly test

**What the frozen text asked.** The row's early test is "Report the visible-minus-held-out gap
weekly", in week "4, then weekly". Its second kill clause is "or if the gap is exactly zero in
every week through week 8 on tasks above trivial size". The table's caption fixes the calendar:
"Week numbers count from the start of the semester."

**What happened.** The semester began on Monday 17.08.2026. Week 1 is the seven days from that
day, and week *n* begins 7 × (*n* − 1) days after it. Week 4 therefore began on Monday 07.09.2026,
and week 8 ran from Monday 05.10.2026 to Sunday 11.10.2026: it ended at the end of 11.10.2026. No
visible-minus-held-out gap was measured on any control version by that day: the first control tier
version was written on 19.11.2026, in week 14. The version of §4.1 was written on 06.12.2026, in
week 16, in the new store, and no gap measurement exists on it at this file's freeze: `physgate tiers status --store <store>
--publish <dir>`, run by the owner on 07.12.2026 at the terminal of the account that holds the
store of §4.1, at the freeze commit, with `<dir>` a new empty directory outside the store, exited 0
and gave the control record `"measured": false`, meaning no measurement line on the version other
than a probe's. Only that one value was read from it.
- **So the weekly test did not run in its window,** and the second clause was not tested. It
  neither fired nor was cleared.
- **No later gap is read against it.** Counting weeks from a later start, or counting only weeks
  that hold a measurement, would read the frozen row in a way its caption does not.

**What this experiment adds.** It measures the first clause only. `RESULT.md` reports the second
in these words: "a registered test that did not run in its window". Where this experiment's verdict
lets a gap be computed (§6.1: none is computed where it is "does not compose" or no verdict),
`R-ROLE-01` reports one gap per arm later, as its own secondary. That gap is reported beside the
row, never as its weekly test.

**What it does not add.** No weekly series, no week-8 reading, and no reading of "tasks above
trivial size".

## 11. Out of scope, declared here so it cannot be claimed later

- A real-agent arm, an implementer told to build one feature. It would expose the version it
  checks and spend model calls.
- The firmware role.
- The validation tier. The probe scores the held-out tier only. It reads the bytes of all three
  tiers of every version of the role, to hold each version to its manifest, and judges nothing of
  the other two.
- Whether a composition is meaningful.
- Any gap's size.

## 12. Threats to validity (stated before the run)

- **The search is not an implementer** (§1, §3). A "composes" reading can be wrong in the tier's
  favour. A "does not compose" reading cannot be wrong that way.
- **The seeds are correlated.** One search, one pair of families, one budget.
- **The scorer defines pass.** A shortcut that the scorer's specifications do not see is not seen.
- **The generator shares the reviewers' model** (`claude-sonnet-5`). Tasks may share blind spots
  with the reviewers. That is a stated limit of the tier, not of the probe.
- **Eight tasks, none of which the blind check flagged** (§2). One non-composing task is 12.5 %
  of the tier. The verdict is per tier, not a rate with an interval. `R-ROLE-01` counts all 8.
- **Many chances to fire.** About 8 tasks × 2 or more requirements × 10 seeds, each a chance for a
  coincidental pass. The blind check's three questions are not about composition.
- **The session check is defence in depth.** That the probe ran outside a session rests on the
  person's record (§4.4).
- **"Inconclusive" may be likely.** How often the search finds an answer for a requirement on a
  held-out task is not known before the probe runs (§6).
- **What the person at the terminal can still force.** By interrupting both attempts, by not
  starting a required one, by running a probe by hand while an attempt runs (§7.1 item 8), or by
  reporting afterwards that an attempt ran inside a session (§7.1 item 11), a person can end the
  experiment with no verdict. No act of theirs can give "composes" or "inconclusive", and a pass
  already printed on a valid line stands (§6).

## 13. What must exist in code before the first probe line

| Item | State |
|---|---|
| The probe, `physgate tiers probe` | On master since `9be163ed`. Nothing to build |
| `experiments/R-EV-01/` launch script, doing what §4.6 says and nothing else: the refusals before seed 1, the reading of earlier attempts' records and §7.2's limits, the file-digest check of §4.1, the seeds in order, one launch record per attempt in its folder beneath the withheld root, each seed's start before its call and its end after it, §7.1's checks after each seed and after the last, the stop at the first void condition, the reading it prints, the practice run | **Not yet started.** Written after the freeze |

Nothing built for `R-ROLE-01` is needed here.
