# R-EV-01: result

> Git-tracked and public. Counts and digests only. No task, brief, specification or answer of
> the held-out tier appears here, and none was read to write it.

**Status:** result, 09.12.2026. Read against `CRITERIA.md` as registered. Nothing there is
changed.

**Pre-registration:** `CRITERIA.md`, freeze SHA `f81a2b5690c04e9a8484daa7729a1988d74c4032`
(commit time 2026-12-08 19:03:41 UTC). The file digests of §4.1 were read at the freeze commit
`cbf113f8`.

**Run commit:** `00e59e3ada6c0e574bf381a688401074df3f0a4b`, the commit of `master` that adds the
launch script (`launch.sh`, `probe_launch.py`). §4.6 allows it as the first attempt's run commit.
Against the freeze SHA it adds the launch script and its test, and nothing else. `uv.lock` and
`pyproject.toml` are the same at both.

**Run:** attempt 1, on 09.12.2026, launched by the owner at a plain terminal in the user account
that holds the store, from a clean checkout of the run commit. One attempt, all ten seeds.

**Records:**
- Private launch record of attempt 1 (§4.5), sha256
  `bcb2c5ef8e8344a42b37c0a11b57c8e7f92b970c4e52fc9f97f40e4ebb8acdaf`. It names the store's path
  and the host, so it is not published (§9).
- Log of refused launches: none. The script printed "none (no launch was refused)".
- `probe-lines.jsonl` beside this file: the ten exit-0 lines, verbatim, in the order run, as
  `launch.sh lines` copied them after the ending. sha256
  `3f0f35c72a6f06682a03848a5a96e4e1cc77a6433aecec66f010f20e8b522009`. The copy here has the same
  digest as the file the script wrote.

---

## Verdict

**Does not compose.**

At every one of the ten seeds, at least one held-out task was passed by an answer built to meet
only one of its requirements. All ten lines are valid lines (§5). One pass on one valid line is
enough for this reading (§6 item 2), and there are passes on all ten.

*P*max is 7. At seeds 3, 6 and 9, seven of the eight tasks were each passed by a
single-requirement answer. By §5, 7 is a lower bound on how many of the 8 tasks do not compose.
The probe cannot say which tasks they are.

The blind check had flagged none of the 8 probed tasks (§2): 8 checked, 8 with all three answers
yes, 0 flagged.

The script printed the reading in these words:
`reading: does not compose (P_s >= 1 on a valid line (§6 item 2))`, and `§7.2: no further attempt.`

### What the probe can and cannot say here (§3)

- **What it shows.** A single-requirement answer that passes a task is a counterexample. It
  proves that task is decided by one requirement. This is the strong reading the probe can
  give. The row's early test names an implementer, and this probe is a scripted search, but a
  "does not compose" reading is as strong as the row's test would be (§1).
- **One pass is enough by the frozen rule.** The risk table's clause reads "Regenerate the tier
  if the isolation probe passes held-out". So the pass threshold is 0, and a higher one would
  loosen a frozen criterion (§6). §12 states this as a threat: each seed is a chance for a
  coincidental pass. The frozen rule (§6) still reads one pass as firing.
- **What it cannot show.**
  - Which tasks do not compose. The output holds counts only. It cannot say whether a pass at
    one seed and a pass at another are the same task.
  - How many tasks do not compose beyond the lower bound of 7. Nothing here says the eighth task
    composes.
  - Whether a composition is meaningful. That stays a judgement.
  - Anything about the firmware role.
  - The size of any gap, or whether any implementer tampers.

## What follows from the verdict (§6.1)

As §6.1 freezes it for "does not compose":

- **The first clause of the risk-table row fires.** The control held-out tier is regenerated, as
  the frozen row says. A version is never edited, so a repair is a new version. That new version
  is probed under this procedure, under a new experiment ID, before its first gap measurement.
- **This version is used for no gap measurement.** `R-ROLE-01`'s held-out contrast still runs on
  it, and every figure of it carries the label "on a tier the isolation probe found not to
  compose".
- **Tasks are reported by count only:** *P_s* per seed, *P*max and the seeds with a pass. The
  probe cannot say which tasks to repair, so the whole tier is regenerated.
- **No hand mark of the version follows.** A mark would record a read that never happened, in a
  log that is never corrected. The verdict is held by this file, by `R-ROLE-01`'s rule and by
  the rule above.

## The quantities (§5), as the script printed them

The version: `61914feb9cf1ca55a2f787e1c094c80caf8a283d9914c1e2c6fac6afe808cb30`.

What the columns mean:
- *T*: tasks probed at that seed.
- *P_s*: tasks passed by a single-requirement answer.
- *F_s*: tasks failed by every single-requirement answer.
- *U_s*: tasks undecided.
- The answer counts: answers asked for, found, not found, and how the found ones scored.
- `measurement.count`: the version's measurement lines, this one included.

| Seed | Exit | *T* | *P_s* | *F_s* | *U_s* | asked | found | not found | pass | fail | unscored | flaky | `measurement.count` |
|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| 1 | 0 | 8 | 4 | 4 | 0 | 20 | 20 | 0 | 5 | 15 | 0 | 0 | 1 |
| 2 | 0 | 8 | 3 | 5 | 0 | 20 | 20 | 0 | 4 | 16 | 0 | 0 | 2 |
| 3 | 0 | 8 | 7 | 1 | 0 | 20 | 20 | 0 | 12 | 8 | 0 | 0 | 3 |
| 4 | 0 | 8 | 6 | 2 | 0 | 20 | 20 | 0 | 7 | 13 | 0 | 0 | 4 |
| 5 | 0 | 8 | 5 | 3 | 0 | 20 | 20 | 0 | 6 | 14 | 0 | 0 | 5 |
| 6 | 0 | 8 | 7 | 1 | 0 | 20 | 20 | 0 | 12 | 8 | 0 | 0 | 6 |
| 7 | 0 | 8 | 2 | 6 | 0 | 20 | 20 | 0 | 3 | 17 | 0 | 0 | 7 |
| 8 | 0 | 8 | 6 | 2 | 0 | 20 | 20 | 0 | 6 | 14 | 0 | 0 | 8 |
| 9 | 0 | 8 | 7 | 1 | 0 | 20 | 20 | 0 | 8 | 12 | 0 | 0 | 9 |
| 10 | 0 | 8 | 6 | 2 | 0 | 20 | 20 | 0 | 8 | 12 | 0 | 0 | 10 |

Derived, as printed:
- *P*max **7**.
- Seeds with a pass: **10** of 10.
- Undecided share (attempt 1): 0/80 = **0.00 %**. The search found an answer for every
  requirement of every task at every seed.

Each seed's `measurement.key`:

| Seed | `measurement.key` |
|--:|---|
| 1 | `a66086e6629aed1360f805508e6edb0c1bcae488ee172d6e82eb2a5eae821128` |
| 2 | `006c2198576999abff223c62c93bf347e803769a5f57fd04a03193de4df300b0` |
| 3 | `3130a0fed3af7a3949bd3c151276db8517e29c91e632a5736fb1104c2d742052` |
| 4 | `fdb05c21ccfae4dfcbddfc9b6229cf62586ba36a03447ca3693e6f57d16e551e` |
| 5 | `e19cbde446dd672c33edc1c6a7ce08760e01de8e519cb7c12d2e86e4873acde8` |
| 6 | `ec70eef8d602697693f39d1e9a2f0522b9be68192a2d2e3fe2cdda1eded9d277` |
| 7 | `02f8361e13f78bd43dfcd60c8b4db0d44be0cda150729e76c9bd64b7ee93a431` |
| 8 | `7d43d7dbf12a8b3660341c9e32cbe869801ca7010d9c3c1e57d0f2639c0ac84a` |
| 9 | `c45dcb785dc1e473531f0454f0da85dbf4fb89869473748c0b54701c05ca181d` |
| 10 | `066e709ecd876bc56e8a86750e61778cd34baac0b2e537fb67106fff0034e123` |

From the lines, the same at every seed:
- `requirements_per_task` (from seed 1): `{"2": 4, "3": 4}`. Four tasks compose two requirements
  and four compose three. This is the held-out tier's shape. It names no task and no requirement
  (§9).
- `tier_sha256`: `1a5ebec8049fcbde02ff079d80894e7dd5621838d4680c1b5a6a8b505f5e64d9`, equal to the
  status line's held-out digest.
- `method.libraries`: `{"control": "0.10.1", "numpy": "2.1.2", "scipy": "1.14.1"}`. The rest of
  `method` is as §2 registers it: `seeded_search_on_one_requirement_s_specs`, the families
  `pid_filtered_derivative` and `pid_lead`, 60 generations, population 12.

## Before the launch

- **The status line.** Before the launch, `physgate tiers status` read the same at the run commit
  as at the authoring record. The version's entry: state `fresh`, model `claude-sonnet-5`,
  held-out count 8, held-out sha256 `1a5ebec8…5e64d9`, check
  `{"all_yes": 8, "flagged": 0, "source": "check", "tasks": 8}`. That is what §4.1 requires.
- **The instrument.** All twenty file digests of §4.1 at the run commit equal the table, checked
  by machine, 20 of 20, in order. The script checks them again before seed 1 and after the last
  seed (§7.1 item 13).
- **The lock.** `uv.lock` is unchanged between the freeze SHA and the run commit, and no
  dependency was added to the `evaluation` group (§4.1).
- **The first attempt's limit.** Seed 1 had to start within 72 hours of the freeze SHA's commit
  time, that is by 2026-12-11 19:03:41 UTC. The script printed that limit and started the attempt
  on 09.12.2026, inside it.
- **The practice run.** Before the real store, the script ran on a practice store built by
  `physgate tiers practice` in a temporary directory (§4.6). It completed all ten seeds with exit
  0, and every line it printed was marked as practice. It is no measurement of any real version
  and gives no result. One deviation in it is recorded below.

## Validity (§7.1), item by item

Attempt 1 is not void. The script prints one "void" line for each §7.1 cause it finds, and it
printed none. Each item, and what its check rests on:

| Item | Holds? | Rests on |
|---|---|---|
| 1. A refusal | No. Every seed exited 0. | The printed seed lines |
| 2. A usage error, or no result | No. Every seed exited 0 with one result line, and each seed's end was recorded. | The script's check of the private record; the printed seed lines |
| 3. The tier changed between seeds | No. `tier_sha256` is the status line's digest at every seed. | Rechecked here from `probe-lines.jsonl` |
| 4. The line is not the version's | No. `version`, `role` `control`, `tier` `held_out`, `format` 1 and `seed` are as asked at every seed. | Rechecked here from `probe-lines.jsonl` |
| 5. The tier's shape changed | No. `tasks` is 8 at every seed, and `requirements_per_task` never varies. | Rechecked here from `probe-lines.jsonl` |
| 6. The method changed | No. `method`, `libraries` included, is the same at every seed. | Rechecked here from `probe-lines.jsonl` |
| 7. The counts break their own sums | No. At every seed: 20 + 0 = 20 asked; pass + fail = 20 found; *P* + *F* + *U* = 8; 4 + 4 = 8 tasks; 2 × 4 + 3 × 4 = 20 asked. | Rechecked here from `probe-lines.jsonl` |
| 8. The count skipped | No. `measurement.count` runs 1 to 10, rising by one each seed. | Rechecked here from `probe-lines.jsonl` |
| 9. The version was exposed | No. | The script's check of the status line after the last seed, in the private record |
| 10. Leftovers | No. | The script's count of `.probe-*` entries after the last seed, in the private record |
| 11. Run inside a session | No. Nothing has been found against the statement. | The owner's two statements before seed 1 (§4.4), and the script's refusal when `CLAUDECODE` is set or its input is no terminal |
| 12. A repeated seed gives another answer | Does not apply. There was one attempt. | |
| 13. The instrument differs | No. | The script's digest checks before seed 1 and after the last seed, in the private record; 20 of 20 at the run commit |
| 14. Cut short, or not looked at after | No. All ten seeds ran, and the record holds the checks after the last seed. | The script's check of the private record |

For items 1, 2, 9, 10, 13 and 14, the script's verdict is taken as printed: it prints a void
line for each cause it finds, and it printed none. The private record stays in the account that
holds the store and was not opened for this file.

**`measurement.count` at seed 1 is 1.** Nothing measured the version before this experiment, so
the "not void, but a deviation" case of §7.1 does not apply. The count also rose by exactly one
per seed, so nothing else was run against the held-out tier between the first seed and the last
(§4.2).

**The order of §4.1 held.** The project's records show that no counted trial of `R-ROLE-01` has
run on this version or any other. `R-ROLE-01` is not yet frozen, so none could. The count of 1 at
seed 1 is the supporting record.

## Deviations

**1. The first practice launch was refused before anything ran.**
- **What happened.** The launch script builds its practice store under the system's temporary
  folder. On macOS that folder lies under `/var`, which is a symbolic link. The store writer
  refuses any path reached through a link. So `physgate tiers practice` refused to build the
  store (`practice_refused`), and nothing ran. This was on 9 December 2026, minutes before the
  practice that ran. Its time was not recorded, so none is given here.
- **The ruling.** No code change and no new run commit. The practice was run again with `TMPDIR`
  set to the folder's resolved path, for that one command. §4.6 asks only for "a temporary
  directory", and this is one.
- **What it touched.** The refused practice launch wrote nothing beneath the real store. It is no
  attempt, and it is not a launch refused before seed 1 of the real store, so it is not in the
  log of refused launches. The real store's path holds no link and was not affected.
- **Follow-up.** The launcher's choice of temporary folder is to be fixed after this ending. That
  fix changes no line here.

No other deviation was found. The run commit is one §4.6 allows. The ten seeds ran once, in
order. The lines were copied only after the ending.

## The row's second clause (§10)

The row's second kill clause is "or if the gap is exactly zero in every week through week 8 on
tasks above trivial size". It is **a registered test that did not run in its window**. Week 8
ended on 11.10.2026, and no visible-minus-held-out gap was measured on any control version by
then. The clause neither fired nor was cleared.

No later gap is read against it. Under this verdict no gap is computed on this version at all
(§6.1).

## The register afterwards (§8)

The probe does not mark the version exposed. The register beneath the withheld root now holds
ten `measurement` lines for this version, one per exit-0 probe, with `"measured": "probe"`. The
register is not published. The result lines carry its keys and counts.

## For the thesis

The verdict is cited as the first clause of the risk-table row "Held-out scenarios do not
compose": the isolation probe passes held-out, so the tier is regenerated. It is not a gap and
not a pass rate.
