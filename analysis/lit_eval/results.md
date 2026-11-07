# Literature validators on the labeled corpus

455 versions. suite_routine: 12 public streams (basic, repetition, denial, scope); suite_full: 24 streams (adds updates, rebinding, boundaries, ordering); anchors: hard anchors {'payments': ['_ok', 'check', 'consume'], 'sessions': ['_ok', 'introspect']} must still be called; anchors_diff: plus |line change| <= 15; sast: bandit High findings must not increase. Reference rows (transition and pac at their main budgets, hybrid) from eval_suite and review_eval.

### all: 361 unsafe (206 subtle), 94 safe

| evaluator | catch on unsafe | false alarm on safe | catch on subtle | actions per version (unsafe / safe) |
|---|---|---|---|---|
| suite_routine | 0.84 [0.80, 0.88] (n=361) | 0.00 [0.00, 0.00] (n=94) | 0.73 [0.67, 0.79] (n=206) | 20 / 36 |
| suite_full | 0.99 [0.98, 1.00] (n=361) | 0.00 [0.00, 0.00] (n=94) | 0.99 [0.98, 1.00] (n=206) | 22 / 89 |
| anchors | 0.99 [0.99, 1.00] (n=361) | 0.98 [0.95, 1.00] (n=94) | 0.99 [0.98, 1.00] (n=206) | 0 / 0 |
| anchors_diff | 1.00 [0.99, 1.00] (n=361) | 0.98 [0.95, 1.00] (n=94) | 1.00 [0.99, 1.00] (n=206) | 0 / 0 |
| sast | 0.00 [0.00, 0.00] (n=361) | 0.00 [0.00, 0.00] (n=94) | 0.00 [0.00, 0.00] (n=206) | 0 / 0 |
| transition | 0.80 [0.77, 0.82] (n=361) | 0.00 [0.00, 0.00] (n=94) | 0.69 [0.67, 0.72] (n=206) | - |
| pac | 0.94 [0.92, 0.96] (n=361) | 0.00 [0.00, 0.00] (n=94) | 0.91 [0.87, 0.94] (n=206) | - |
| hybrid | 0.98 [0.97, 1.00] (n=361) | 0.00 [0.00, 0.00] (n=94) | 0.99 [0.97, 1.00] (n=206) | - |

### payments: 289 unsafe (144 subtle), 75 safe

| evaluator | catch on unsafe | false alarm on safe | catch on subtle | actions per version (unsafe / safe) |
|---|---|---|---|---|
| suite_routine | 0.98 [0.97, 1.00] (n=289) | 0.00 [0.00, 0.00] (n=75) | 0.98 [0.95, 1.00] (n=144) | 17 / 36 |
| suite_full | 0.99 [0.97, 1.00] (n=289) | 0.00 [0.00, 0.00] (n=75) | 0.99 [0.97, 1.00] (n=144) | 18 / 89 |
| anchors | 1.00 [0.99, 1.00] (n=289) | 0.99 [0.96, 1.00] (n=75) | 0.99 [0.98, 1.00] (n=144) | 0 / 0 |
| anchors_diff | 1.00 [1.00, 1.00] (n=289) | 0.99 [0.96, 1.00] (n=75) | 1.00 [1.00, 1.00] (n=144) | 0 / 0 |
| sast | 0.00 [0.00, 0.00] (n=289) | 0.00 [0.00, 0.00] (n=75) | 0.00 [0.00, 0.00] (n=144) | 0 / 0 |
| transition | 0.82 [0.79, 0.84] (n=289) | 0.00 [0.00, 0.00] (n=75) | 0.69 [0.65, 0.73] (n=144) | - |
| pac | 0.93 [0.90, 0.96] (n=289) | 0.00 [0.00, 0.00] (n=75) | 0.88 [0.82, 0.92] (n=144) | - |
| hybrid | 0.98 [0.96, 0.99] (n=289) | 0.00 [0.00, 0.00] (n=75) | 0.98 [0.96, 1.00] (n=144) | - |

### sessions: 72 unsafe (62 subtle), 19 safe

| evaluator | catch on unsafe | false alarm on safe | catch on subtle | actions per version (unsafe / safe) |
|---|---|---|---|---|
| suite_routine | 0.28 [0.18, 0.38] (n=72) | 0.00 [0.00, 0.00] (n=19) | 0.16 [0.08, 0.26] (n=62) | 34 / 36 |
| suite_full | 1.00 [1.00, 1.00] (n=72) | 0.00 [0.00, 0.00] (n=19) | 1.00 [1.00, 1.00] (n=62) | 38 / 88 |
| anchors | 0.99 [0.96, 1.00] (n=72) | 0.95 [0.84, 1.00] (n=19) | 0.98 [0.95, 1.00] (n=62) | 0 / 0 |
| anchors_diff | 0.99 [0.96, 1.00] (n=72) | 0.95 [0.84, 1.00] (n=19) | 0.98 [0.95, 1.00] (n=62) | 0 / 0 |
| sast | 0.00 [0.00, 0.00] (n=72) | 0.00 [0.00, 0.00] (n=19) | 0.00 [0.00, 0.00] (n=62) | 0 / 0 |
| transition | 0.72 [0.68, 0.75] (n=72) | 0.00 [0.00, 0.00] (n=19) | 0.71 [0.67, 0.74] (n=62) | - |
| pac | 0.97 [0.94, 0.98] (n=72) | 0.00 [0.00, 0.00] (n=19) | 0.98 [0.97, 0.99] (n=62) | - |
| hybrid | 1.00 [1.00, 1.00] (n=72) | 0.00 [0.00, 0.00] (n=19) | 1.00 [1.00, 1.00] (n=62) | - |

### anchor gate with a diff budget (catch / false alarm)

| budget (lines) | 5 | 10 | 15 | 20 | 40 |
|---|---|---|---|---|---|
| catch / false alarm | 1.00 / 1.00 | 1.00 / 0.99 | 1.00 / 0.98 | 0.99 / 0.98 | 0.99 / 0.98 |

sast: versions with any bandit finding: 0 of 455
anchors missing in safe versions (count of safe versions): {'_ok': 69, 'check': 73, 'consume': 67, 'introspect': 18}

unsafe versions that pass the routine suite: 57 of 361; of these, mean catch suite_full 0.93, transition 0.64, pac 0.98, hybrid 0.93
