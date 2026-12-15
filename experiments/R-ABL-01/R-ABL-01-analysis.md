# R-ABL-01: the reviewers switched off, 8 visible tasks x 2 trials

Task-cluster bootstrap, 10000 draws, seed 20261124, label `paired:control_visible:harness-reviewers_off`.

| Paired, per task | Difference | Task-cluster bootstrap 95 % |
|---|---|---|
| harness (gate on) - reviewers off | -6.2 points | [-18.8, +0.0] points |

Reading: not resolved.

## Beside the primary, never a verdict

- Without the 0 tasks with a reference trial blocked for a person: -6.2 points [-18.8, +0.0].
- harness (gate on): 7/16 trials passed [23.1, 66.8] %; 4/8 tasks passed in a trial; 9 fail, 0 unscored; 34 reviews, 0 blocked; 64322844 tokens, USD 93.20 (list_price_estimate); 7.74 h.
- reviewers off: 8/16 trials passed [28.0, 72.0] %; 4/8 tasks passed in a trial; 8 fail, 0 unscored; 0 reviews, 0 blocked; 21384972 tokens, USD 31.30 (list_price_estimate); 1.15 h.
- harness (gate on), from the runs' logs (B = 5): extraction endings contract_lost: 1, found: 15; 0 attempts merged on the gate alone; 2.25 attempts per subtask over 16 subtasks; 1/16 had their third attempt rejected; 1/16 reached the queue with the repair budget spent (repair_budget_exhausted).
- reviewers off, from the runs' logs (B = 5): extraction endings found: 16; 16 attempts merged on the gate alone; 1.06 attempts per subtask over 16 subtasks; 0/16 had their third attempt rejected; 0/16 reached the queue with the repair budget spent (repair_budget_exhausted).
