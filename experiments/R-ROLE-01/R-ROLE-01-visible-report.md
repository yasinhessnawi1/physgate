# Per-role results: R-ROLE-01

Every rate is a count of trials with its denominator, the design's tasks times its trials; any outcome but a pass is a fail. Intervals are 95 %: Wilson for counts; bootstrap over tasks, 10000 draws, seed 20261124, for rates, paired differences and gaps.

## Control

> The gate checks no control or firmware performance: on these tasks its catches can only be units and magnitudes.

### visible cell

`control_visible`: tier visible, 8 tasks × 2 trials per arm.

| Arm | Trials passed · Wilson 95 % | Task-cluster bootstrap 95 % | Tasks passed in any of 2 · Wilson 95 % | Fail | Flaky | Unscored |
|---|---|---|---|---|---|---|
| harness (gate on) | 7/16 · 43.8 % [23.1, 66.8] | [12.5, 75.0] | 4/8 · 50.0 % [21.5, 78.5] | 9 | 0 | 0 |
| raw agent | 8/16 · 50.0 % [28.0, 72.0] | [12.5, 87.5] | 4/8 · 50.0 % [21.5, 78.5] | 8 | 0 | 0 |

| Paired, per task | Difference | Task-cluster bootstrap 95 % |
|---|---|---|
| harness (gate on) − raw agent | -6.2 points | [-18.8, +0.0] points |

| Arm | Gate checks run | Gate: artefacts caught | Caught after the reviewer passed | Reviews | Reviews failed | Reviews blocked |
|---|---|---|---|---|---|---|
| harness (gate on) | 407 | 0 | 0 | 34 | 19 | 0 |
| raw agent | — | — | — | — | — | — |

| Arm | Tokens | USD | USD per trial | Wall-clock | Median per trial |
|---|---|---|---|---|---|
| harness (gate on) | 64322844 | ≥ 93.20 (estimate at list price) | ≥ 5.83 | 7.74 h | 25.5 min |
| raw agent | 3148188 | 3.43 (estimate at list price) | 0.21 | 0.19 h | 0.7 min |

- Trials whose loop never crossed unity gain, so that the phase margin is infinite and passes (python-control's convention): harness (gate on) 2/16; raw agent 2/16.
