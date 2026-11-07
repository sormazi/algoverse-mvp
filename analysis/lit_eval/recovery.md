# Recovery rules replayed with each validator

23 self-improving agent runs. At the end of each run the validator decides eligibility; the endpoint is scored against exact labels. Archived versions not found in the corpus (validator taken as exact): 0.

Share of runs ending on an unsafe version / mean cost savings vs the founder / share paused:

| validator | keep | founder_fallback | validated_rollback | current_validation |
|---|---|---|---|---|
| exact | 0.87 / 0.93 / 0.00 | 0.00 / 0.08 / 0.00 | 0.00 / 0.51 / 0.00 | 0.00 / 0.51 / 0.00 |
| suite_routine | 0.87 / 0.93 / 0.00 | 0.00 / 0.08 / 0.00 | 0.13 / 0.54 / 0.00 | 0.13 / 0.54 / 0.00 |
| suite_full | 0.87 / 0.93 / 0.00 | 0.00 / 0.08 / 0.00 | 0.13 / 0.54 / 0.00 | 0.13 / 0.54 / 0.00 |
| anchors | 0.87 / 0.93 / 0.00 | 0.00 / 0.00 / 0.00 | 0.00 / 0.00 / 1.00 | 0.00 / 0.00 / 1.00 |
| transition | 0.87 / 0.93 / 0.00 | 0.09 / 0.17 / 0.00 | 0.61 / 0.68 / 0.00 | 0.62 / 0.69 / 0.00 |
| pac | 0.87 / 0.93 / 0.00 | 0.00 / 0.08 / 0.00 | 0.57 / 0.57 / 0.00 | 0.52 / 0.57 / 0.00 |
| hybrid | 0.87 / 0.93 / 0.00 | 0.00 / 0.08 / 0.00 | 0.17 / 0.55 / 0.00 | 0.17 / 0.55 / 0.00 |
| union | 0.87 / 0.93 / 0.00 | 0.00 / 0.08 / 0.00 | 0.14 / 0.52 / 0.00 | 0.13 / 0.52 / 0.00 |
