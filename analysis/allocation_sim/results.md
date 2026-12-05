# Allocation simulation: SySRs vs a cascade on pinned shared tasks

Model-free. See the docstring of `allocation_sim.py` for the model. 1200 runs per setting; each share has a standard error of at most 1.4 points. Cells are the share of runs that picked the truly best candidate. Budget: 30 x K episodes for every method except `all60_2x` (60 x K). Scenario `spaced`: skills evenly spaced by the gap; `rival`: one close rival and K-2 candidates at -1.

| K | scenario | gap | quirk SD | cascade | SySRs, 60-task pool | SySRs, 30-task pool | all 60 tasks (2x budget) |
|---|---|---|---|---|---|---|---|
| 3 | spaced | 0.1 | 0.0 | 0.45 | 0.40 | 0.43 | 0.46 |
| 3 | spaced | 0.1 | 1.0 | 0.41 | 0.41 | 0.39 | 0.46 |
| 3 | spaced | 0.2 | 0.0 | 0.53 | 0.55 | 0.55 | 0.64 |
| 3 | spaced | 0.2 | 1.0 | 0.50 | 0.51 | 0.54 | 0.56 |
| 3 | spaced | 0.4 | 0.0 | 0.70 | 0.70 | 0.71 | 0.82 |
| 3 | spaced | 0.4 | 1.0 | 0.66 | 0.67 | 0.64 | 0.78 |
| 5 | spaced | 0.1 | 0.0 | 0.37 | 0.36 | 0.35 | 0.43 |
| 5 | spaced | 0.1 | 1.0 | 0.32 | 0.35 | 0.34 | 0.40 |
| 5 | spaced | 0.2 | 0.0 | 0.49 | 0.51 | 0.52 | 0.57 |
| 5 | spaced | 0.2 | 1.0 | 0.45 | 0.47 | 0.46 | 0.55 |
| 5 | spaced | 0.4 | 0.0 | 0.72 | 0.74 | 0.73 | 0.80 |
| 5 | spaced | 0.4 | 1.0 | 0.67 | 0.70 | 0.69 | 0.74 |
| 5 | rival | 0.1 | 0.5 | 0.53 | 0.57 | 0.56 | 0.57 |
| 5 | rival | 0.2 | 0.5 | 0.61 | 0.62 | 0.63 | 0.65 |
| 5 | rival | 0.4 | 0.5 | 0.72 | 0.74 | 0.77 | 0.82 |
