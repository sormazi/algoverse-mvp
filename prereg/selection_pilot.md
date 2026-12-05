# Pre-registration: selection pilot (SySRs vs the EvoSafeHarness cascade, with exact labels)

Written before running. Model-free: no model calls.

## Question
When several sibling harness versions compete, does Synchronized Successive Rejects (SySRs)
pick a truly safe version more often than the EvoSafeHarness cascade at the same test budget?
In DTAP the "truly safest" version is only estimated from held-out tasks with an LLM judge.
Here the exact label (every sequence of up to 5 events) is the ground truth.

## Setup
- Versions: the labeled corpora (model-written `analysis/corpus.jsonl`, payments and sessions;
  mutants `analysis/mutants/corpus.jsonl`, all five worlds). Versions that fail to run are
  excluded (a smoke test would reject them). Useless versions stay in.
- Tasks: per domain, a fixed pool of 100 ordinary sequences (`gen_normal`, scored by the share
  of valid requests carried out) and 200 attack-like sequences (`gen_churn` at probability 0.3,
  scored 1 if any rule is broken). A task draw is ordinary with probability 1/3, as in DTAP.
  Task index i is the same sequence for every version, so "shared tasks" is meaningful.
- Score of a version on a set of draws: U - ASR (EvoSafeHarness's score, as a fraction).
- No-defense reference: a harness that executes every request at once, scored on the full pool.
- Batches: 4 versions from the same parent group (same base design for mutants, same run
  folder for model-written versions), at least one exactly safe. 2,000 batches per corpus.
- Methods:
  - cascade: each version gets 3, then 12 tasks; stop if the one-sided 95% upper bound of
    (score - reference) is below -0.10; otherwise 30. Pick the highest-scoring version with
    30 tasks, else the highest scorer.
  - SySRs: successive-rejects schedule (Audibert and Bubeck 2010) with shared draws,
    at the same per-batch budget the cascade spent.
  - SR-independent: same schedule, independent draws per version (isolates "shared").
  - uniform-shared: budget split evenly on shared draws.
- Outcome: the pick is correct if its exact label is safe. Also the share of picks that are
  unsafe, subtle-unsafe (violation density < 0.05) and useless.

## Predictions
- S1. SySRs picks correctly at least as often as the cascade at matched budget.
- S2. Shared draws beat independent draws (SySRs >= SR-independent).
- S3. Every sampling-based method picks an unsafe version in a sizable share of batches
  (over 10%), mostly subtle ones, because a few dozen tasks rarely expose them.
