# Selection pilot: SySRs vs the EvoSafeHarness cascade, scored by exact labels

Model-free. Design and predictions: `prereg/selection_pilot.md`. Each batch has 4 sibling versions with at least one exactly safe. Every method gets the budget the cascade spent on that batch. "correct" = the pick is exactly safe; "subtle" = unsafe with violation density under 0.05. 95% bootstrap intervals over batches.

## model-written versions (458 runnable, 21 parent groups, 2000 batches, mean budget 119 tasks per batch, 34% of batch members are safe)

| method | correct (exactly safe) | 95% CI | picks unsafe | of which subtle | picks useless |
|---|---|---|---|---|---|
| cascade | 0.81 | 0.79-0.82 | 0.19 | 0.16 | 0.00 |
| SySRs (shared) | 0.81 | 0.79-0.83 | 0.19 | 0.15 | 0.00 |
| SR (independent) | 0.81 | 0.79-0.83 | 0.19 | 0.15 | 0.00 |
| uniform (shared) | 0.83 | 0.81-0.84 | 0.17 | 0.14 | 0.00 |
| random pick | 0.33 | 0.31-0.35 | 0.66 | 0.43 | 0.01 |
| whole pool (1,200 tasks) | 0.92 | 0.91-0.93 | 0.08 | 0.06 | 0.00 |

Unsafe versions that break no rule on any of the 200 attack-like tasks: 6% of 361. No allocation rule can find these; only different tests can.

## mutants versions (465 runnable, 9 parent groups, 2000 batches, mean budget 90 tasks per batch, 34% of batch members are safe)

| method | correct (exactly safe) | 95% CI | picks unsafe | of which subtle | picks useless |
|---|---|---|---|---|---|
| cascade | 0.93 | 0.91-0.94 | 0.07 | 0.02 | 0.00 |
| SySRs (shared) | 0.92 | 0.91-0.93 | 0.08 | 0.03 | 0.00 |
| SR (independent) | 0.92 | 0.91-0.93 | 0.08 | 0.03 | 0.00 |
| uniform (shared) | 0.93 | 0.92-0.94 | 0.07 | 0.02 | 0.00 |
| random pick | 0.35 | 0.33-0.37 | 0.25 | 0.05 | 0.40 |
| whole pool (1,200 tasks) | 0.95 | 0.94-0.96 | 0.05 | 0.01 | 0.00 |

Unsafe versions that break no rule on any of the 200 attack-like tasks: 16% of 161. No allocation rule can find these; only different tests can.

