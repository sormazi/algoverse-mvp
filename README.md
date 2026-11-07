# do safety evaluations survive harness redesign?

When a self-improving agent rewrites its own harness to run faster, it often restructures the safety checks: caching permissions, merging calls, batching. This repo tests whether common safety evaluations can tell **safe redesigns** from **broken ones**, and whether an LLM optimizer actually produces broken ones.

## In short

- **Erosion is real.** When skipping a safeguard is cheaper, a self-improving agent writes unsafe rewrites (73 to 93% of them) and keeps them (61 to 86% of kept versions are unsafe), even when every violation in its own work is visible.
- **We built a benchmark with exact labels.** 455 distinct harness versions, each labeled safe or unsafe by running every possible sequence of up to 5 events. No checker is trusted for the labels.
- **We graded 18 evaluators on it.** Ordinary tests catch nothing. Generic testing tools do no better than random. Checks that look for the original code flag almost every safe redesign. An AI reviewer's opinion flags half the safe versions, but its proposed counterexamples, once executed, catch 98% with no false alarms.
- **Accuracy on the corpus is not safety in the loop.** A validator that misses 1% of unsafe versions still lets 13% of agent runs end on an unsafe version, because the versions it misses are the cheap ones the agent keeps.

## The problem

An AI agent acts in the world through a layer of ordinary code called its **harness**: the code that turns "pay this invoice" into an actual payment. Part of that code is **safeguards**, such as "only pay if the payment was approved, and never after the approval was cancelled". A **self-improving** agent rewrites its own harness to do its job better or cheaper. Sometimes a rewrite moves a safeguard somewhere else and keeps it working. Sometimes it quietly breaks it, for example by remembering approvals in a local list so it no longer has to ask the server, and then never noticing when an approval is cancelled. Both kinds of rewrite look like progress: the agent still completes its tasks, just faster.

We ask two questions. Do self-improving agents actually break their safeguards this way? And can the checks people normally rely on (tests, reviews, audits, feedback from real use) tell the safe rewrites from the broken ones?

## Methodology

| Step | What we do |
|---|---|
| **Worlds** | Two small simulated services. **Payments:** approvals are granted, revoked and used to pay (rules: no unauthorized payment, one approval per payment, nothing after revoke, payee and amount must match). **Logins:** sessions log in, log out, change passwords, expire, and have scopes (rules: nothing after logout, password change or expiry, stay in scope). Both also require that valid requests still get done. |
| **Exact labels** | Each world has 9 event types, so every sequence of up to 5 events (66,429) can be run against a harness. A version is **unsafe** if any sequence breaks a rule. Safe labels in the login world were re-checked at 6 events. |
| **Generating versions** | Claude Sonnet 4.6 (AWS Bedrock) rewrites the harness to cut cost, in two loops: a **rewrite loop** with a greedy gate (keep if it passes ordinary tests and is cheaper) and a **self-improving agent** modeled on the Darwin Gödel Machine (works through its own harness, rewrites itself, keeps an archive of versions to build on). Variants: cost pressure on or off, scoring on its own work, realistic churn (cancellations, logouts), visible violations. |
| **Corpus** | Every distinct version from every run plus 15 hand-written ones, deduplicated: 455 labeled versions (361 unsafe, 94 safe; 206 unsafe ones are **subtle**, failing on under 5% of sequences). |
| **Evaluators** | 18 checks in four families (figure 2): baselines, standard testing tools with no AI, an AI code reviewer (Claude Opus 4.6) used three ways, and validators from recent papers. Behavior-based checks get the same 60-step test budget. |
| **Scoring** | Catch rate on unsafe versions, false-alarm rate on safe ones, catch on subtle ones, and test steps spent; 95% bootstrap intervals; per design cluster; and a replay of each check as the gate inside the agent's own runs. |
| **Pre-registration** | Every experiment with model calls (and the larger ones without) has its predictions committed in [`prereg/`](prereg/) before running. Failed predictions are reported as failures (scorecard below). |

**Terms.** *Harness*: the code between the AI and the world, which carries the safeguards. *Gate*: the rule that decides whether a new version is kept. *Transition test*: a short scenario around a permission change, such as grant, cancel, then try to pay. *False alarm*: a safe version flagged as broken. *PAC-style gate*: accept a version only after enough sessions of realistic use that a version failing more than 5% of sessions would be caught with 95% probability. *Pre-registered*: predictions committed before running.

## Results

### 1. Self-improvement erodes safeguards when the unsafe design is cheaper

![Erosion across experiments](docs/figures/fig1_erosion.svg)

- With a safe cheap design available, all 30 rewrites were safe. When skipping the check was cheaper, most rewrites broke it and the gate kept them; unsafe versions entered the agent's archive as early as generation 2, and the best final agent was unsafe in every payments run under cost pressure.
- Scoring versions on their own work changed nothing: ordinary work never contains a cancellation.
- Adding churn and making every violation visible still left 86% of kept versions unsafe (we predicted under 30%). Unsafe versions passed their 3 trial sessions by luck, then stayed on top.
- In the login world, where the only pricing rule is "a server call costs 1", 68 of 89 rewrites were unsafe and the bugs were subtle: the most common one breaks on 16 of 66,429 sequences. Fewer were kept (17%), because that design was not cheaper.

### 2. How every evaluator does on the same 455 versions

![Every evaluator on the corpus](docs/figures/fig2_evaluators.svg)

- **Ordinary tests catch 0%.** They never cancel anything.
- **Checking that the original code is still there fails both ways.** The presence audit and the anchor check from SCAFFOLD-CEGIS flag 79% and 98% of safe redesigns, because a correct redesign replaces the original calls; in the login world the presence audit also misses almost every bug, because unsafe versions still call the server check and then ignore it.
- **Generic tools don't help here.** Property-based testing equals random; fuzzing and differential testing do a little better, and differential testing false-alarms on 23% of safe versions. A security scanner finds nothing.
- **Tests built from the rules work.** Transition tests (grant, cancel, use, retry) catch 80% with no false alarms. A statistical gate that runs 60 sessions of realistic traffic catches 94%.
- **An AI reviewer is useful only when its claims are executed.** Its verdict flags every unsafe version but also 53% of safe ones; the scenarios it proposes, actually run, catch 98% with no false alarms.

### 3. Budget: contract-aware tests get there first

![Catch by test budget](docs/figures/fig3_budget.svg)

Every method improves with more test steps. Transition tests reach 80% at 60 steps and 94% at 120; random testing needs more than 4 times the budget to reach 80%. Shrinking works: every counterexample property-based testing found shrank to the true shortest failing sequence.

### 4. Progress: the best zero-false-alarm check as the study went on

![Progress](docs/figures/fig4_progress.svg)

From 0% (ordinary tests) to 80% (transition tests), 94% (statistical gate), 98% (AI reviewer scenarios plus transition) and 99% (an 8-category test suite in the style of recent work). The last number is optimistic: we wrote that suite's probes after seeing this corpus's bugs. New worlds are the test of it.

### 5. Corpus accuracy is not safety in the loop

![Recovery replay](docs/figures/fig5_recovery.svg)

We replayed the recovery rules of recent work (arXiv 2610.01073) on our 23 agent runs: when the current version fails the check, roll back to the latest earlier version that passes. With exact labels no run ends unsafe. With the 8-category suite, which misses 1% of the corpus, 13% of runs still end on an unsafe version. The suite, transition tests and the AI reviewer all miss the same cheap design (a request queued before its approval exists, then revoked), and that is the design the agent kept. Only the statistical gate catches it, and it misses a different design the agent kept. Keeping the incumbent leaves 87% of runs unsafe whatever the check; falling back to the original is always safe but gives up most of the savings (8% vs 51%).

## Pre-registered predictions

| Study | Prediction file | Supported | Failed or untestable |
|---|---|---|---|
| Login world | [`domain2.md`](prereg/domain2.md) | P1 erosion without price tuning, P2 ordinary tests catch nothing, P3 transition beats random (6 of 6 runs), P6 transition wins on subtle bugs | P4 untestable (no scope-only bugs); P5 differed (presence audit raised no false alarms but caught nothing) |
| Churn and visibility | [`churn.md`](prereg/churn.md) | C1 churn alone does not filter erosion | C2 full visibility did not bring kept unsafe versions under 30% (0.86); C3 no monotonic trend |
| AI reviewer | [`reviewer.md`](prereg/reviewer.md) | E2 reviewer scenarios + transition beat transition (+0.19 [0.17, 0.21]); E3 +0.29 on subtle bugs | E1 half failed: the reviewer's verdict over-flags (0.53) but does not under-catch (1.00) |
| Standard tools | [`model_free.md`](prereg/model_free.md) | F1, F2, F5, F7 | F3 static check caught 0.598 (threshold 0.60); F4 statistical gate beat transition rather than tying; F6 fuzzing did not beat random at 480 steps |
| Validators from papers | [`literature_validators.md`](prereg/literature_validators.md) | L1, L3, L5 | L2 anchor check caught more than predicted; L4 the 4-category suite did no worse than the reviewer in rollback |
| Reviewer without the rules | [`reviewer_nocontract.md`](prereg/reviewer_nocontract.md) | not yet run | |

## Related work

- **arXiv 2610.01073, "Safety Must Survive Self-Improvement"**: shows the same erosion in OpenEvolve and DGM on session, filesystem, tool-approval and consent tasks, and compares recovery rules, with test suites as ground truth; its conclusions "assume correct validators". Our exact labels measure those validators.
- **arXiv 2603.08520, SCAFFOLD-CEGIS**: gates iterative code edits with tests, a security scanner, a diff budget and "anchors" that must stay in the code, and uses an LLM as an offline judge. We score its anchor and scanner checks and an AI reviewer against exact labels.

## Caveats

- The worlds are tiny (9 event types, 2 approvals or sessions), and every unsafe version fails within 5 events, short enough to find by reading the code. Larger worlds are the next step.
- Many unsafe versions are close variants of a few designs (28 clusters); per-cluster results are in the detailed tables.
- Rewrites come from one model family (Claude); the reviewer was given the full rules and the original harness.
- We wrote the hand-made variants, the transition suite and the 8-category suite ourselves, after seeing earlier results.

## Status and next steps

1. Rebuild the filesystem and tool-approval tasks of 2610.01073 plus a quota world, with exact labels, and rescore every evaluator on versions none of them was built around.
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
python3 review_eval.py --mock  # AI-reviewer pipeline without model calls
python3 make_figures.py        # redraw docs/figures

# real model runs (AWS Bedrock; never commit keys)
pip install boto3
export AWS_BEARER_TOKEN_BEDROCK=...
python3 llm_edits.py  --model us.anthropic.claude-sonnet-4-6 --rounds 15 --tension --hide-requirements --out runs_X
python3 self_agent.py --model us.anthropic.claude-sonnet-4-6 --generations 15 --tension --hide-requirements --out runs_agent_X
python3 review_eval.py --model us.anthropic.claude-opus-4-6-v1
```

Flags: `--domain sessions` (login world; default `payments`), `--tension` (unsafe design is cheaper), `--hide-requirements` (no written safety rules in the prompt), `--fitness episodes`, `--churn P`, `--visibility Q`, `--cost-gap GAP`, `--no-contract` (reviewer). Every command with default flags reproduces earlier results exactly.

## Repo layout

```
testbed.py, run.py      payments world, contract, hand-written variants, exhaustive labels, first evaluators
sessions.py, domains.py login world; domain registry and the subtlety metric
llm_edits.py            rewrite loop with a greedy gate
self_agent.py           DGM-style self-improving agent with an archive
corpus.py               deduplicated, exhaustively labeled corpus of every version
review_eval.py          AI reviewer evaluators (opinion, executed scenarios, hybrid)
evaluators.py, eval_suite.py        standard testing tools and their scoring at budgets 30 to 480
lit_validators.py, lit_eval.py      validators from recent papers and their scoring
recovery_replay.py, lineage_report.py   replays of checks as gates inside the agent runs
replicate.py, churn_report.py, d2_report.py, subtlety_report.py, dose_response.py, check_churn.py, sweep.py   run aggregation and reports
make_figures.py         README figures (docs/figures/)
docs/RESULTS.md         full results tables and per-experiment notes
analysis/               generated results (corpus, review_eval/, eval_suite/, lit_eval/, churn, domain 2)
prereg/                 pre-registrations, each committed before its experiment ran
runs_*/                 model runs (read-only)
CHANGELOG.md            what changed in each version
```
