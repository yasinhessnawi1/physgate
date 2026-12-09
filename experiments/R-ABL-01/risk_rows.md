# The risk-table rows R-ABL-01 bears on, from the thesis's frozen pre-registered risk table (verbatim)

Caption: Pre-registered risks, early measurements and kill criteria. Week numbers count from the start of the semester. Thesis-phase rows carry no kill criterion this semester.

| Risk | Early test | Week | Kill criterion | Reasoning |
|---|---|---|---|---|
| Physics gate catches nothing the reviewers missed | Inject 40 known errors, ten each of unit, magnitude, equilibrium and propagation, into otherwise valid artefacts. Run paired reviewers alone, then the gate. | 5 | Reframe the contribution if fewer than 10 of the errors the reviewers approved are caught by the gate, or if the reviewers approve fewer than 4 of the 40. | Frontier models score below 50 per cent on physics benchmarks and lose 22.5 per cent under numerical perturbation, so reviewers should approve roughly half of the injected set. A deterministic gate catching fewer than half of those is not doing its job. The second clause catches the case where reviewers already suffice. |
| Repair loops consume the run | Fraction of subtasks that exhaust the three-attempt budget. | 8 | Coarsen the decomposition if more than 30 per cent exhaust the budget. | At 95 per cent per-step reliability a twenty-step task completes 36 per cent of the time. A third of subtasks failing three times puts per-step reliability below the level any pipeline survives. The 30 per cent figure is a judgement. |
| Model version drift across the semester | Pinned model strings recorded per run. | Every run | Re-run the baseline on any change to a pinned string before any comparison is reported. | A baseline on a different model version is not a baseline. |
