# R-ROLE-01's launch, rehearsed on the rig

The launch (`launch.sh` and `launch.py`), run end to end on the test rig with no model, no
credential, no round account and no tier store. It ran on 4–5.12.2026 on a laptop. The run
that went through was first at `c2765f18`, then again at `6f3c0174`, after the review's last
fixes, with the same result step for step (the hours differ by seconds). It ran a third time
at `d9bab8e2`, the branch rebased on `master` with #275 merged as `ba421e95`: the fills name
that commit as the budget change, the ancestry test gave *B* = 5, every one of the 60 runs'
opening lines named budget 5, and no conditions defect was said. A fourth run, at `f9e0d88a`,
after `physgate per-role design` took `--tasks`, wrote the shakedown's visible report too. A fifth,
at `85531c62`, with `role_python` null and each base held to its registered place, went through
the same way, and so did a sixth at `31e804d5`, where the designs hold the typed held-out
trials to rule one computed again. The earlier runs,
each stopped by a bug, are listed under [What failed, and the fix](#what-failed-and-the-fix).

## How it ran

```
uv run --frozen --group evaluation python \
  tests/unit/evaluation/harness_round/role_launch_rehearsal.py "$WHERE"
```

`$WHERE` is a new folder outside every shared temporary directory. The launch check passes over
shared temporary directories by rule, so a rehearsal kept in one would check nothing.

The script runs `launch.main` through each command an operator would, in order. The `physgate`
commands run in the same process, and all of them are real except three stand-ins:

- `harness-round` uses the rig's driver (`round_rig.StandInDriver`). Its decomposition and drive
  run the real loop with a stand-in session, and no model call is made. The run configuration
  is the rig's measured one. It takes the arm's fields and the store's facts from the derived
  parameter file. It does not take the file's other fields: those name the round account's tool
  environment and the plan's review, which a stand-in loop does not have. Each session's
  generated configuration is written where the command's installer leaves it.
- `baseline run` uses the rig's `StandInArm`, the fixtures' setup (no binary, no credential)
  and no installation.
- The control scorer is the rig's stand-in. It is used by both arms and by the audit.

The rest also apply:

- `HOME` is a folder of the rehearsal's own, so the launch check walks that folder and never
  the operator's home.
- The owner's home is a mode-000 folder.
- `tiers values-check` on the counted store is answered by a stand-in (see run 3). On the
  practice store it is the real check.
- The client binary is a stand-in file, pinned by its digest.

There are two stores:

- **Practice store** (the shakedown's), built by `build_practice_store(kind="shaped")`: 2
  held-out tasks and 2 visible tasks.
- **Stand-in store** (the counted cells'), the rig's: 8 held-out tasks and 8 visible tasks,
  which are the registered counts.

`derive_role_params.py` derives each store's parameter file from the committed `params_base.json`.
The arm's file is that file with `ablation: true`, `reportable: false` and `reviewers: off`.

The fill files are left at the registered counts, seeds, last run day and disk floor (the
launch fills these in). They also set:

- `budget_change: ba421e95` (#275's merge), so the ancestry test gives *B* = 5, and
  `repair_budget: 5` (the first two runs, before the rebase, named `unmerged` and 3);
- `gap_allowed: true`, `one_trial_rungs: true` and `may_not_start: true`;
- each base a folder of its own, mode 700, made before the first start, directly in a parent
  that stands for the registered one (see [Where the base lies](#where-the-base-lies)).

## The run that went through (`c2765f18`, and again at `6f3c0174`)

| Step | Command | Exit | What it did and wrote |
|---|---|---|---|
| 0 | `derive_role_params.py` (practice store, then stand-in store) | 0, 0 | Printed each file's sha256 and nothing else. Each file passes the round driver's own check of a parameter file. |
| 1 | `launch.sh check` (counted fills) | 0 | Passed:<br>• commit and clean tree<br>• *B* = 3 from the ancestry test<br>• 8 pinned digests<br>• the check record<br>• the tier digests<br>• disk and heavy jobs<br>• the three launch checks<br>• the owner's-home check (exactly one `not_established`)<br>Wrote `launch/checks/<time>/*.out`. Started nothing. |
| 2 | `launch.sh shakedown` (practice fills) | 0 | **Held-out round:** 2 places, 2 one-entry raw rounds, audits, gather and report. "report written (beneath the withheld root)".<br>**Visible round:** 1 harness place, its raw pair and 1 ablation place, then audits. Its report was refused until the fourth run (row 8 below), which wrote it.<br>**Rule 1:** *T*_H = 0.0006 h, *T*_R = 0.00003 h, *L*₀ = 240.3 h, so 3 held-out trials. |
| 3 | `launch.sh designs --shakedown-fills …` | 0 | Rule 1 computed again from the shakedown's ledgers; the typed trials held to it. Wrote the primary (3 trials), visible (2) and full designs, the private value and `fills.json` (the frozen fills' digest and `held_out_trials`) beneath the withheld root. Printed the public record: counts, seeds and digests, and no task id. |
| 4 | `launch.sh held-out --shakedown-fills …` | 0 | Rule 1 computed again from the shakedown's ledgers. Held to the designs.<br>24 places (8 tasks × 3 trials), each with its one-entry raw round in `<base>.protected-raw/` (mode 700, outside the base).<br>Audits, gather and report beneath the withheld root, then `gaps vector` (exit 0). |
| 5 | `launch.sh rule-two` | 0 | *M*_H = 0.0011 h, *M*_R = 0.00004 h, *L*₁ = 240.3 h, so the rung is `both`. |
| 6 | `launch.sh visible --shakedown-fills …` | 0 | Rule 2 computed again. Held to the designs; `rule_two.json` recorded once.<br>32 places (8 tasks × 2 trials × 2 arms), 16 raw pairs in `<base>/raw/`.<br>Audits, gather, the visible report, then the full design's report: "its held-out rows equal the primary's". |

In all, 60 harness-round places were assembled (every call exited 0), 43 raw rounds ran, 49
audits exited 0, and 4 reports were written. The launch check exits 1 once at each start. That
is the owner's-home check, which must find exactly that one folder.

## What failed, and the fix

Each fix has a row in the launch's tests that fails without it.

| Run | What happened | Cause | Fix |
|---|---|---|---|
| 1 | `check` crashed with a traceback (`FileNotFoundError`). | The free-disk check read a base that a fresh launch has not yet made. | The disk is read at the base's nearest folder that exists (`launch.free_bytes`). |
| 2 | `check`: the owner's-home check found nothing. | The rehearsal lay in a shared temporary directory, which the launch check passes over by rule. | No code change: the rehearsal is kept outside such directories. |
| 3 | `check`: `values-check` exited 1 on the stand-in store (8 tasks whose briefs give a reference number). | The rig's synthetic briefs; the check is right. | No code change: on that store the rehearsal stands in for it, as said above. |
| 4 | `shakedown`: the first raw round stopped `pair_differs: tools`. | The rig's stand-in session installs no tool list. | No code change: the rehearsal's driver writes it, as the rig's own tests do. |
| 5 | `shakedown`: every raw audit exited 3 (`practice_version`). | The launch did not tell the audit it was a shakedown. | Every audit of a shakedown carries `--shakedown`. |
| 5 | `held-out`: the launch check found the shakedown's round and raw records under `HOME` (5 findings), so the counted cell could never start. | The bases lay in the operator's home, which the launch check walks. | The base is held to its registered place at `check`, before anything runs (`base_walked`, `base_not_private`; see below). |
| 6 | Another session's `pytest` was alive: `heavy_job` refused every step. | The refusal working as intended. | None in the launch. The rehearsal starts a refused step again a minute later, as an operator would. |
| 7 | `shakedown` crashed while logging `per-role design`'s line. | That line prints `tiers` as a list, and the outcome stripper took it for an object. | The outcome stripper passes any field that is not an object through untouched. |
| 8 | `shakedown`: `per-role report` refused (`practice version`). | The report was not told it was a shakedown. | A shakedown's reports carry `--shakedown`. |
| 8 | `visible`: "instrument defect: the full design's held-out rows differ from the primary's", though the rows were equal. | The full report has a blank line before its next section, which the primary report does not. | The held-out section is compared without the blank lines that part it from the next section. |
| 8 | `shakedown`: the visible round's report refused 2 of its 4 trials as missing. | The round runs one task (`--tasks 1`), but `per-role design` wrote the whole visible tier. | `per-role design --tasks N` names a visible tier's first N tasks in the order of their ids' digests, the round's own cut. A protected tier's design stays the tier's whole. The launch passes the cell's count. |

## Where the base lies

Every round's base is `/Users/Shared/physgate-rounds/<round>`. This is outside the round
account's home and `/var/tmp`, which the launch check walks, and outside the store and the run
roots, where the baseline round refuses its output. The round account creates it, mode 700,
as its own. `launch.sh check` refuses:

- a base that is not directly in that parent, or that lies where the launch check walks
  (`base_walked`);
- a base that is there but is not a folder of the user the launch runs as, mode 700
  (`base_not_private`).

A held-out cell's raw rounds write beside the base, in `<base>.protected-raw`, mode 700, in
the same parent. In the rehearsal, a folder of its own stands for the parent.

`role_python` stays null in the counted rounds' parameters, as in run 16's: the role
sessions' Python is the tool environment's interpreter. The `~/role-python` interpreter of the
pgrun sheet is the tier authoring command's `--role-python`, not a run parameter.

## Open: not fixed here

- **Rig limits, which the round account removes:**
  - The stand-in loop runs with the plan's review `off` and `os_layer_absent: allow` (the
    rig's), not the table's `observe` and `refuse`.
  - The derived file's tool environment and account are never measured,
    because no real `decompose` runs.
  - `values-check` on the counted store is a stand-in.
- **The hours are seconds**, so the time rule took the first rung both times. The other rungs
  are covered by the launch's tests, not by this run.
- **Not met by a real command in this run.** These paths are held only by the launch's
  scripted rows, so against the real commands they are unconfirmed. The run had no exclusion,
  no trial without a figure and no halt, so none of them ran:
  - the deferred round, and its audit with `--cell`;
  - a once-more (`--rerun-of`, with `--cell` for the deferred round's);
  - the reader after a `withheld_halt` (`launch.sh withheld`). It reads the sentinel's
    `withheld` log lines in `<place>/session/state/hooks.log.jsonl`, where the raw arm's own
    check reads them. Its fallback, where it finds no line, is `yes` (`not_established`).
  The rig has rows for each cause (a trial with no figure, an excluded raw entry, a halt under
  the real hooks), and a rehearsal that ran them would confirm these paths.

## The pull request's files

| File | What it is |
|---|---|
| `scripts/experiment/r_role_01/launch.sh`, `launch.py` | The launch and its pre-flight refusals, cells, time rule and readers |
| `scripts/experiment/r_role_01/designs.py` | The design files, the private value and the published digests |
| `scripts/experiment/r_role_01/derive_role_params.py`, `params_base.json` | The parameter file derived in the round account from the committed, sanitised base |
| `scripts/experiment/r_role_01/secondaries.py` | The secondaries the report does not print |
| `scripts/experiment/r_role_01/model/sim.py`, `output.json`, `output.md` | The power model and its output |
| `scripts/experiment/r_role_01/REHEARSAL.md` | This record |
| `tests/unit/evaluation/harness_round/role_launch_rehearsal.py` | The rehearsal (a script, not a test) |
| `tests/unit/evaluation/test_the_role_launch_runs_each_cell_in_its_order_and_shows_no_outcome_before_its_report.py` | The launch's rows |
| `tests/unit/evaluation/test_the_role_parameter_file_is_derived_from_a_sanitised_base_inside_the_round_account.py` | The base and the derivation |
| `tests/unit/evaluation/test_the_role_secondaries_are_read_from_a_whole_cell_as_registered.py` | The secondaries |
| `tests/unit/evaluation/test_the_power_model_reads_a_paired_design_as_its_interval_is_registered.py` | The power model |
| `tests/unit/evaluation/per_role/test_the_report_reads_the_harness_against_the_raw_agent_as_registered.py` | The report as registered |
| `tests/unit/evaluation/harness_round/test_a_run_that_ended_escalated_or_halted_for_a_person_is_scored_on_its_run_branch_s_answer.py` | The assembler's scoring of such runs |
| `tests/unit/evaluation/harness_round/test_an_ablation_arm_runs_at_one_trial_beside_its_reference.py` | The arm at one trial |
