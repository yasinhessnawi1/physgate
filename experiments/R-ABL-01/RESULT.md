# R-ABL-01: result

> Git-tracked and public. Counts, rates and digests only. The tasks are the visible tier's; no
> task, brief or answer appears here.

**Status:** result, 14.12.2026. Read against `CRITERIA.md` as frozen, with `R-ROLE-01`'s fills
that this file shares (`experiments/R-ROLE-01/fills/`). Nothing there is changed.

**Pre-registration:** `CRITERIA.md`, frozen with `R-ROLE-01` on 9.12.2026 (freeze commit named
there `78e05a933180aa57bb94d2c76c41543ed380fe7b`; the frozen text merged to `master` in `e53d1bc6`,
#301).

**Launch commit (FILL AT LAUNCH 1):** `e53d1bc6128c1ca5f821a5689bae3e75c171f64e`, the one commit of
every counted trial of this experiment and of `R-ROLE-01` (R8). Pins: `R-ROLE-01` §2.6
(implementers `claude-opus-5-5`, reviewers `claude-sonnet-5`, Claude Code `2.1.301`).

**Repair budget:** *B* = 5, the reference arm's (§5.1; `R-ROLE-01` §2.9). `analyse.py` read it from
the runs' own logs in both arms ("B = 5").

**The arm:** `reviewers_off` (`reviewers: off`, `ablation: true`, `reportable: false`), every other
parameter the reference arm's, from the parameter file pinned in §5.2 (sha256 `e6883de2…`).

**Trials:** the 8 visible tasks of version `61914feb…` × **2 trials** per arm. The time rule's
second application chose plan `both`, rung a (`R-ROLE-01` `fills/13.12.2026-time-rule-two.json`).
The arm's 16 trials ran mixed into `R-ROLE-01`'s visible block in the registered order. The block's
ledger holds 32 assembled places (16 harness, 16 arm), no `dropped` line and no one-trial line, and
the launch ended with exit 0. The arm was not dropped and not cut.

---

## The primary: *D*_reviewers-off (§6.1, §6.2)

| Paired, per task | *D* | 95 % interval | Reading |
|---|---|---|---|
| harness (gate on) minus reviewers off | **-6.2 points** | **[-18.8, +0.0]** | **not resolved** |

*D* is the reference arm's mean per-task pass rate minus the arm's, over the 8 visible tasks.
Interval: task-cluster bootstrap, 10,000 draws, seed `20261124`, label
`paired:control_visible:harness-reviewers_off`, as `analyse.py` prints it.

The lower end is below 0. The upper end prints `+0.0`, which is 0 (§6.1). So the interval holds 0
and the reading is **not resolved** (§6.2). It is not "removing the reviewers lowers the pass
rate", since the lower end is not above 0. It is not the labelled reading "removing the reviewers
raises the pass rate under the rule that no person answers a blocked review", since the upper end is
not below 0.

Source: `R-ABL-01-analysis.md`, beside this file, the output of `analyse.py`. §6.1 says the
script's output is the result.

## Secondaries (§6.3), never a verdict

- **Without blocked reference trials:** 0 tasks had a reference trial that ended blocked for a
  person, so 0 were dropped; *D* -6.2 points [-18.8, +0.0].

| Arm | Trials passed (Wilson 95 %) | Tasks passed in a trial | Fail | Unscored | Reviews (blocked) | Tokens (one total, as printed) | USD, list-price estimate | Wall clock |
|---|---|---|---|---|---|---|---|---|
| Harness (gate on), the reference | 7/16 [23.1, 66.8] % | 4/8 | 9 | 0 | 34 (0) | 64,322,844 | 93.20 | 7.74 h |
| Reviewers off | 8/16 [28.0, 72.0] % | 4/8 | 8 | 0 | 0 (0) | 21,384,972 | 31.30 | 1.15 h |

**Read from the runs' own logs** (`analyse.py`, `count_runs`, *B* = 5):

| | Harness (gate on) | Reviewers off |
|---|---|---|
| Extraction endings | `found` 15, `contract_lost` 1 | `found` 16 |
| Attempts merged on the gate alone | 0 | 16 |
| Attempts per subtask | **2.25** over 16 subtasks | **1.06** over 16 subtasks |
| Share whose third attempt was rejected | 1/16 | 0/16 |
| Share that reached the queue with *B* spent (`repair_budget_exhausted`) | 1/16 | 0/16 |

All four log-read secondaries are computed, since `analyse.py`, their reader, was on `master`
before 9.12.2026 14:00 UTC (§6.3, §13).

**Tokens by class.** §6.3 names tokens of all four classes. `analyse.py` prints one total per arm,
so no per-class figure is given here.

**USD.** `analyse.py` prints the reference arm's USD as `93.20` with basis `list_price_estimate`.
`R-ROLE-01`'s visible report prints the same arm's USD as `≥ 93.20`, a lower bound. Both printed
forms are given here as printed.

## The reference arm and the records (§5.1)

The reference arm is `R-ROLE-01`'s harness arm on the visible cell, its records byte for byte.

| Records | sha256 of the file |
|---|---|
| Reference: `R-ROLE-01`'s visible harness trial records | `56adb956569643fe7ddffafc17cef3cc30c472195ef4929e69e51f65e6dc1f45` |
| This arm: `ablation.reviewers_off.trials.jsonl` | `96b28b3d90a318d010e019ebe846f525fc5d478ba3fab7884df774236d955ba0` |

**One digest per record** is in `R-ABL-01-record-digests.txt`, beside this file: 16 lines
`reviewers_off <i> <sha256>` and 16 lines `reference <i> <sha256>`, *i* from 0 to 15.

**Published beside this file,** each copied byte for byte from the owner's copy for publication:

| File | sha256 |
|---|---|
| `R-ABL-01-analysis.md` (`analyse.py`'s output) | `55232e1c326e16b4ece73a0b0651b38be337a2b94648aa1fc9a7fb394f7b9888` |
| `R-ABL-01-record-digests.txt` | `ba5990c28d6f55e663e64dc7e02b0c399b7fb1fec64d47e12eae7fc905300f3d` |

**`analyse.py`** ran from a copy outside the run's checkout, byte-equal to its pinned digest
`7c6b4e6b203405d9ddf990565f691d2a345824e8a86f33cbc33b7e558b677c3e` (§6.1), and exited 0.

**The record audit** (`R-ROLE-01` R3; §13): this arm's records were audited as a cell of their own
(`--ablation`) among the visible block's 18 audits, before the figures were computed. Every one
exited 0 with 0 differences, and each `detail_sha256` is
`95ccdb048cdbc0e54cbd8f6f03727f0ff8ec813424c4f8cbed136fab34c8865b`. No record defect was found.

## Stop rules (§8)

None fired. The version was not exposed and its check record equalled `R-ROLE-01`'s pinned digest
(the launch refuses otherwise). Every reference record and every arm record is present (16 and
16), and none is missing, repeated or excluded (`analyse.py` refuses otherwise, and it exited 0).
The arm was not dropped.

## Deviations

- **None of this experiment's own.** No measure was impossible as specified.
- **The conditions of the visible block.** `R-ROLE-01`'s conditions script refuses a cell with an
  ablation arm, and every deviation in its `WINDOWS` and `ACTS` lies in the held-out cell. So no
  trial of this experiment is a conditions defect's affected trial, and there is no R3 range here.
- **Facts disclosed, not a deviation.** `R-ROLE-01`'s
  `fills/14.12.2026-conditions-facts.json` applies to this arm, which ran in the visible block. The
  orchestrating session and its sub-agents ran light work on the laptop during the block: short
  `python3` and `perl` edits and reads of text and JSON files, `ruff` checks of single files, wait
  and poll loops and a process watch. None of it ran a test, a type check, a build, a compiler, the
  harness or a real-model trial on the laptop. The owner ruled on 14.12.2026 that this is disclosed
  as facts and is not a deviation. The laptop ran on battery from 2026-12-13T21:17:53Z to past the
  block's end, with no sleep or restart; no registered condition names mains power. The owner
  states that nothing of his ran on the laptop during the block.

## The risk-table rows (§12), reported, never re-scored

- **"Physics gate catches nothing the reviewers missed."** No gate-observe arm ran, so this
  experiment gives the row nothing.
- **"Repair loops consume the run."** Read at three, beside the row's 30 per cent:
  - harness (gate on): 1/16 subtasks had their third attempt rejected (6.25 %), **not above** 30
    per cent; 1/16 exhausted *B* = 5.
  - reviewers off: 0/16 (0 %), **not above** 30 per cent; 0/16 exhausted *B*.

  No consequence is drawn: the row's population is subtasks of whole design runs, and its
  measurement is `R-OR-02`'s.
- **"Model version drift across the semester."** Both arms ran at one commit and one pin set.
- "Hooks bypassed through the shell" is not touched: no `hooks: off` arm ran.

## The robot-brief finding (§9)

None was planned before 14.12.2026, and none is reported.

## A plain reading, for a reader outside the project (not a verdict)

> This section is not part of the registered result. It restates the figures above in plain
> words, and says nothing they do not.

- On these 8 visible control tasks the full harness passed 7 of 16 trials and the harness without
  reviewers 8 of 16. The interval includes zero, so the registered reading is "not resolved". That is not "the reviewers add nothing": the
  design can find only a fairly large effect (§6.4).
- Without reviewers the harness made fewer attempts per subtask (1.06 against 2.25). It used about
  a third of the tokens (21.4 M against 64.3 M) and about a third of the cost (USD 31.30 against
  93.20, or at least 93.20 as the visible report prints it). It took about a seventh of the wall
  clock (1.15 h against 7.74 h).
- As plain arithmetic on two published totals (this experiment makes no comparison with the raw
  agent): `R-ROLE-01`'s visible raw arm used 3,148,188 tokens and USD 3.43 (list-price estimate).
  The reviewers-off arm used about 7 times those tokens and about 9 times that cost; the full
  harness about 20 times the tokens and at least 27 times the cost.
- On these tasks only the reviewers read the control work against the brief before a merge. The
  gate checks units and magnitudes only.

## What the experiment cannot show (§11)

What research, the optimiser or the orchestrator binding add; what the skill library or the hooks
add; what the gate's blocking adds; interactions; the gate's value on physics; any gap, or any
comparison with the raw agent per arm; and that the reviewers lower the pass rate.
