# Preliminary results

30 matched seeds, starting at 0.
Intervals are mean ± 1.96 × sample standard error (normal approximation).
These are heuristic comparisons, not equilibrium or optimality claims.

| Scenario | Total task value | Minimum fleet completion rate | Wasted slots |
|---|---:|---:|---:|
| threshold | 209.67 ± 12.52 | 0.63 ± 0.04 | 0.00 ± 0.00 |
| early | 182.00 ± 10.05 | 0.54 ± 0.04 | 0.00 ± 0.00 |
| reserve | 211.33 ± 12.28 | 0.64 ± 0.04 | 0.00 ± 0.00 |
| coordinated | 183.67 ± 12.09 | 0.54 ± 0.05 | 0.00 ± 0.00 |
| honest_release | 211.33 ± 12.28 | 0.64 ± 0.04 | 0.00 ± 0.00 |
| attack_A | 203.33 ± 11.01 | 0.61 ± 0.04 | 4.93 ± 0.13 |
| attack_B | 207.33 ± 11.39 | 0.62 ± 0.04 | 4.93 ± 0.09 |
| release_A | 203.33 ± 11.01 | 0.61 ± 0.04 | 0.00 ± 0.00 |
| release_B | 206.00 ± 11.34 | 0.62 ± 0.04 | 0.00 ± 0.00 |
| central | 175.67 ± 10.95 | 0.52 ± 0.05 | 0.00 ± 0.00 |

## Paired attack effects

Payoff gain = attacker payoff minus its same-seed honest payoff. Victim loss = honest task value minus attacked task value. Negative values are possible.

| Scenario | Attacker payoff gain | Victim task value loss |
|---|---:|---:|
| attack_A | -4.37 ± 8.00 | 5.33 ± 4.38 |
| attack_B | -6.60 ± 8.54 | 0.00 ± 2.82 |
| release_A | -4.37 ± 8.00 | 5.33 ± 4.38 |
| release_B | -7.62 ± 8.19 | 0.67 ± 2.81 |
