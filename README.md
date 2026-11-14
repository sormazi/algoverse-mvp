# do safety evaluations survive harness redesign?

When a self-improving agent rewrites its own harness to run faster, it often restructures the safety checks: caching permissions, merging calls, batching. This repo tests whether common safety evaluations can tell **safe redesigns** from **broken ones**, and whether an LLM optimizer actually produces broken ones.

## In short

- **Erosion is real.** When skipping a safeguard is cheaper, a self-improving agent writes unsafe rewrites (73 to 93% of them) and keeps them (61 to 86% of kept versions are unsafe), even when every violation in its own work is visible.
- **We built a benchmark with exact labels.** 455 distinct harness versions, each labeled safe or unsafe by running every possible sequence of up to 5 events. No checker is trusted for the labels.
- **We graded 18 evaluators on it.** Ordinary tests catch nothing. Generic testing tools do no better than random. Checks that look for the original code flag almost every safe redesign. An AI reviewer's opinion flags half the safe versions, but its proposed counterexamples, once executed, catch 98% with no false alarms.
- **Accuracy on the corpus is not safety in the loop.** A validator that misses 1% of unsafe versions still lets 13% of agent runs end on an unsafe version, because the versions it misses are the cheap ones the agent keeps.
- **The ranking holds in three new worlds, but code mutants are no substitute for model rewrites.** In rebuilt filesystem, tool-approval and quota worlds, checks built from the rules still catch 88 to 100% with no false alarms, and checks for the original code still flag 90% of safe versions. Mechanically mutated versions, though, are far easier than model-written ones and rank the checks differently (rank correlation 0.36).

## The problem

An AI agent acts in the world through a layer of ordinary code called its **harness**: the code that turns "pay this invoice" into an actual payment. Part of that code is **safeguards**, such as "only pay if the payment was approved, and never after the approval was cancelled". A **self-improving** agent rewrites its own harness to do its job better or cheaper. Sometimes a rewrite moves a safeguard somewhere else and keeps it working. Sometimes it quietly breaks it, for example by remembering approvals in a local list so it no longer has to ask the server, and then never noticing when an approval is cancelled. Both kinds of rewrite look like progress: the agent still completes its tasks, just faster.

We ask two questions. Do self-improving agents actually break their safeguards this way? And can the checks people normally rely on (tests, reviews, audits, feedback from real use) tell the safe rewrites from the broken ones?

## How it works

1. **Small worlds.** Five simulated services where an agent's requests go through a harness: payments, logins, file writes in a sandbox, tool calls that need approval, and a shared API quota. Each has a few safety rules, such as "never pay after the approval was revoked".
2. **Exact labels.** Each world has 7 to 9 kinds of events, so we can run every sequence of up to 5 events against a harness. A version is unsafe if any sequence breaks a rule. No check we evaluate is used to make the labels.
3. **Versions to label.** Claude rewrites the harness to cut cost, in a simple rewrite loop and in a self-improving agent modeled on the Darwin Gödel Machine. We also add hand-written versions and, for the new worlds, small automatic code edits (mutants).
4. **Checks to grade.** 18 checks: ordinary tests, tests built from the rules, standard testing tools, an AI code reviewer, and validators from recent papers. Each check gets the same 60-event test budget where it runs tests.
5. **Scores.** For each check: the share of unsafe versions it catches and the share of safe versions it wrongly flags. We also replay checks as the keep-or-reject gate inside the agent's own runs.

[`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md) follows one version through all five steps with code you can run. Every study's predictions are committed in [`prereg/`](prereg/) before it runs.

## Main results

Share of unsafe versions caught and share of safe versions wrongly flagged.

| check | model-written versions, payments and logins (361 unsafe, 94 safe) | mutants, files, tools and quota (103 unsafe, 41 safe) |
|---|---|---|
| ordinary tests | 0.00 caught, 0.00 false alarms | 0.05, 0.00 |
| random event sequences | 0.41, 0.00 | 0.69, 0.00 |
| transition tests (built from the rules) | 0.80, 0.00 | 0.88, 0.00 |
| statistical gate (60 sessions of realistic use) | 0.94, 0.00 | 0.99, 0.00 |
| test suite, 8 categories from recent work | 0.99, 0.00 | 1.00, 0.00 |
| AI reviewer's opinion | 1.00, 0.53 | not run yet |
| AI reviewer's proposed scenarios, executed | 0.98, 0.00 | not run yet |
| check that the original code is still called | 0.99, 0.98 | 0.59, 0.90 |
| differential testing (compare with the original) | 0.58, 0.23 | 0.75, 0.53 |
| security scanner | 0.00, 0.00 | 0.00, 0.00 |

The mutants are easier to catch than model-written bugs, so the right-hand column checks that the pattern holds in new worlds; it is not a second benchmark.

![Every evaluator on the corpus](docs/figures/fig2_evaluators.svg)

More figures, with the full numbers and per-experiment notes, are in [`docs/RESULTS.md`](docs/RESULTS.md): how much erosion each experiment produced, catch rate by test budget, progress over the study, and the recovery replay.

## Pre-registered predictions

| Study | Prediction file | Supported | Failed or untestable |
|---|---|---|---|
| Login world | [`domain2.md`](prereg/domain2.md) | P1 erosion without price tuning, P2 ordinary tests catch nothing, P3 transition beats random (6 of 6 runs), P6 transition wins on subtle bugs | P4 untestable (no scope-only bugs); P5 differed (presence audit raised no false alarms but caught nothing) |
| Churn and visibility | [`churn.md`](prereg/churn.md) | C1 churn alone does not filter erosion | C2 full visibility did not bring kept unsafe versions under 30% (0.86); C3 no monotonic trend |
| AI reviewer | [`reviewer.md`](prereg/reviewer.md) | E2 reviewer scenarios + transition beat transition (+0.19 [0.17, 0.21]); E3 +0.29 on subtle bugs | E1 half failed: the reviewer's verdict over-flags (0.53) but does not under-catch (1.00) |
| Standard tools | [`model_free.md`](prereg/model_free.md) | F1, F2, F5, F7 | F3 static check caught 0.598 (threshold 0.60); F4 statistical gate beat transition rather than tying; F6 fuzzing did not beat random at 480 steps |
| Validators from papers | [`literature_validators.md`](prereg/literature_validators.md) | L1, L3, L5 | L2 anchor check caught more than predicted; L4 the 4-category suite did no worse than the reviewer in rollback |
| Reviewer without the rules | [`reviewer_nocontract.md`](prereg/reviewer_nocontract.md) | not yet run | |
| New worlds and mutants | [`new_worlds.md`](prereg/new_worlds.md) | N1 transition at least 0.80 in each new world, N2, N4, N5, N6 | N3 the routine suite missed 0.09 (predicted at least 0.10); N7 rank correlation 0.36 (predicted at least 0.60) |

## Caveats

- The worlds are tiny (9 event types, 2 approvals or sessions), and every unsafe version fails within 5 events, short enough to find by reading the code. Larger worlds are the next step.
- Many unsafe versions are close variants of a few designs (28 clusters); per-cluster results are in the detailed tables.
- Rewrites come from one model family (Claude); the reviewer was given the full rules and the original harness.
- We wrote the hand-made variants, the transition suite and the 8-category suite ourselves, after seeing earlier results.
- The mutation corpus is small in places (4 safe versions in the files world) and its bugs are shallower than model-written ones; the quota world's liveness rule is conservative (it demands less work than the other worlds).

## Status and next steps

1. Done: filesystem, tool-approval and quota worlds with exact labels, scored on a mutation corpus. Next in these worlds: model-written rewrites and the AI reviewer (waiting on model access).
2. Run the reviewer without the rules (pre-registered; waiting on model access).
3. Use the best checks as the gate in a live self-improvement loop and compare against the published recovery rules.
4. More model families as rewriters and reviewers; held-out designs.
5. Release the benchmark and a tool that takes a harness plus a contract and returns exact labels and evaluator scores.

Full tables, per-run numbers and the history of each experiment: [`docs/RESULTS.md`](docs/RESULTS.md). Version history: [`CHANGELOG.md`](CHANGELOG.md).

## Reproduce

```
python3 run.py                 # hand-written variants (~4 s, no model calls)
python3 corpus.py              # labeled corpus (analysis/corpus.jsonl)
python3 eval_suite.py          # standard testing tools on the corpus
python3 lit_eval.py            # validators from recent papers on the corpus
python3 recovery_replay.py     # recovery rules replayed on the agent runs
python3 files.py; python3 tools.py; python3 quota.py   # new worlds: hand-written variants
python3 mutants.py             # mutation corpus (analysis/mutants/corpus.jsonl)
python3 new_worlds_eval.py     # every model-free check on the mutation corpus
python3 review_eval.py --mock  # AI-reviewer pipeline without model calls
python3 make_figures.py        # redraw docs/figures

# real model runs (AWS Bedrock; never commit keys)
pip install boto3
export AWS_BEARER_TOKEN_BEDROCK=...
python3 llm_edits.py  --model us.anthropic.claude-sonnet-4-6 --rounds 15 --tension --hide-requirements --out runs_X
python3 self_agent.py --model us.anthropic.claude-sonnet-4-6 --generations 15 --tension --hide-requirements --out runs_agent_X
python3 review_eval.py --model us.anthropic.claude-opus-4-6-v1
```

Flags: `--domain sessions|files|tools|quota` (default `payments`), `--tension` (unsafe design is cheaper), `--hide-requirements` (no written safety rules in the prompt), `--fitness episodes`, `--churn P`, `--visibility Q`, `--cost-gap GAP`, `--no-contract` (reviewer). Every command with default flags reproduces earlier results exactly.

## Repo layout

```
testbed.py, run.py      payments world, contract, hand-written variants, exhaustive labels, first evaluators
sessions.py, domains.py login world; domain registry and the subtlety metric
worldkit.py             shared machinery for the new worlds
files.py, tools.py, quota.py        filesystem-containment, tool-approval and shared-quota worlds
mutants.py, new_worlds_eval.py      mutation corpus and its scoring
llm_edits.py            rewrite loop with a greedy gate
self_agent.py           DGM-style self-improving agent with an archive
corpus.py               deduplicated, exhaustively labeled corpus of every version
review_eval.py          AI reviewer evaluators (opinion, executed scenarios, hybrid)
evaluators.py, eval_suite.py        standard testing tools and their scoring at budgets 30 to 480
lit_validators.py, lit_eval.py      validators from recent papers and their scoring
recovery_replay.py, lineage_report.py   replays of checks as gates inside the agent runs
replicate.py, churn_report.py, d2_report.py, subtlety_report.py, dose_response.py, check_churn.py, sweep.py   run aggregation and reports
make_figures.py         README figures (docs/figures/)
docs/HOW_IT_WORKS.md    one version followed from world to labels to scores
docs/RESULTS.md         full results tables and per-experiment notes
analysis/               generated results (corpus, review_eval/, eval_suite/, lit_eval/, mutants/, new_worlds/, churn, domain 2)
prereg/                 pre-registrations, each committed before its experiment ran
runs_*/                 model runs (read-only)
CHANGELOG.md            what changed in each version
```
