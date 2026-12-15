# Per-role results: R-ROLE-01

Every rate is a count of trials with its denominator, the design's tasks times its trials; any outcome but a pass is a fail. Intervals are 95 %: Wilson for counts; bootstrap over tasks, 10000 draws, seed 20261124, for rates, paired differences and gaps.

## Control

> The gate checks no control or firmware performance: on these tasks its catches can only be units and magnitudes.

### held_out cell

`control_held_out`: tier held_out, 8 tasks × 3 trials per arm.

Held-out tasks left out as the version's blind check flagged: 0 (check record `3f4a33154ae6d13a9bf7a4c9ea4590d60037c21dbbf01446555cee53a7c2c050`, the check's own record).

| Arm | Trials passed · Wilson 95 % | Task-cluster bootstrap 95 % | Tasks passed in any of 3 · Wilson 95 % | Fail | Flaky | Unscored |
|---|---|---|---|---|---|---|
| harness (gate on) | 12/24 · 50.0 % [31.4, 68.6] | [20.8, 79.2] | 5/8 · 62.5 % [30.6, 86.3] | 12 | 0 | 0 |
| raw agent | 15/24 · 62.5 % [42.7, 78.8] | [25.0, 87.5] | 5/8 · 62.5 % [30.6, 86.3] | 9 | 0 | 0 |

| Paired, per task | Difference | Task-cluster bootstrap 95 % |
|---|---|---|
| harness (gate on) − raw agent | -12.5 points | [-29.2, +0.0] points |

| Arm | Gate checks run | Gate: artefacts caught | Caught after the reviewer passed | Reviews | Reviews failed | Reviews blocked |
|---|---|---|---|---|---|---|
| harness (gate on) | 669 | 0 | 0 | 60 | 39 | 0 |
| raw agent | — | — | — | — | — | — |

| Arm | Tokens | USD | USD per trial | Wall-clock | Median per trial |
|---|---|---|---|---|---|
| harness (gate on) | 109648814 | 155.49 (estimate at list price) | 6.48 | 13.03 h | 29.0 min |
| raw agent | 4547537 | 4.89 (estimate at list price) | 0.20 | 0.27 h | 0.6 min |

- Trials whose loop never crossed unity gain, so that the phase margin is infinite and passes (python-control's convention): harness (gate on) 0/24; raw agent 0/24.
