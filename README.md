# physgate

physgate is a harness for agentic mechatronic design. It supervises existing coding agents through decomposition, specification, implementation and review. A deterministic physics gate checks every derived number, and a reviewer paired to each domain judges the work. This repository holds the harness, its tests, the briefs it was run on, and the registered experiments behind the IKT464 project report (SFI CELECT WP4).

## Reading this repository beside the report

| Report chapter | Where to look |
| --- | --- |
| 1 Introduction, 2 Literature Review | No code. The design follows from the four failures that chapter 2 sets out. |
| 3 Contribution and Risk | Each experiment's `CRITERIA.md` holds the criteria it was registered with, written before it ran. |
| 4 Method | `experiments/<id>/CRITERIA.md` and the launch and scoring scripts next to it. Scenario tiers are in `src/physgate/evaluation/tiers`. |
| 5 Architecture | `src/physgate`, one package per part (see below). |
| 6 Results | `experiments/<id>/RESULT.md` and `experiments/<id>/evidence`. Every number in a results table comes from one of these folders. |
| 7 Discussion, 8 Conclusion | The same `RESULT.md` files. Nothing new is measured in these chapters. |

Every experiment id in the report, such as R-PG-02 or R-ROLE-01, is a folder under `experiments/`.

## Where the parts of the harness live

| Part (chapter 5) | Code |
| --- | --- |
| Orchestrator, task ledger, repair budget | `src/physgate/orchestrator` |
| Design-state graph and interface contracts | `src/physgate/state`, `src/physgate/contracts` |
| Hooks and mandatory reading | `src/physgate/hooks` |
| Shell and operating-system layer | `src/physgate/oslayer` |
| Physics gate and its checks | `src/physgate/gate` |
| Paired reviewers | `src/physgate/reviewers` |
| Domain and cross-cutting roles | `src/physgate/roles` |
| Standards and skill files | `knowledge/` |
| Evaluation, baselines and gaps | `src/physgate/evaluation` |
| Injected-error corpus for the gate tests | `corpora/injected-errors` |
| Design briefs | `briefs/` |
| Operator interface | `ui/`, `desktop/` |

## Running it

The harness needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run physgate --help
scripts/check.sh
```

`scripts/check.sh` runs the tests, the type checker and the linter, and stops at the first failure.

A real design run or experiment calls a hosted model and costs tokens, so the tests use recorded fixtures. To rerun an experiment, read its `CRITERIA.md` first and then its launch script. Results depend on the model version and client recorded in each `RESULT.md`, so a rerun on another version is a new measurement and does not reproduce the old one.
