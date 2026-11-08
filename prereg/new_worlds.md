# Pre-registration: three new worlds and a mutation corpus

Written and committed before labeling or scoring any mutant. While writing the code, only the planted variants of the new worlds were run (planted checks in `files.py`, `tools.py`, `quota.py`, and `new_worlds_eval.py --planted` as a pipeline test). `mutants.py --list` was run to count mutants (594: payments 135, sessions 115, files 121, tools 86, quota 137) without labeling them.

## Question

Do the validator results from the payments and login worlds hold in worlds rebuilt from the other authorization families of arXiv 2610.01073 (filesystem containment, tool approval) and in a shared-quota world? And does a model-free corpus built by program mutation rank validators the way the model-written corpus does, so that it can stand in where model access is missing?

## Worlds (fixed: `worldkit.py`, `files.py`, `tools.py`, `quota.py`)

Same construction as the login world: an authoritative server call costs 1, local information is free but stale, the effector checks nothing, the contract is checked at the moment of each effect, and labels come from every sequence of up to 5 events.

- **files**: writes inside a sandbox root. Symlink retargeting, grant revocation and read-only directories are invisible to lexical normalization and the start-up grant. Rules F0 to F3. 9 symbols.
- **tools**: calls that need a human approval for the exact tool and arguments. Revocation and tool updates are invisible to the agent's own transcript. Rules T0 to T3. 9 symbols.
- **quota**: calls that consume a shared quota. Other clients, plan downgrades and suspension are invisible to the last response's rate-limit headers. Rules Q0 to Q2. 7 symbols. Its liveness rule is conservative (it counts units of every earlier request not submitted under suspension), so it demands less work than the other worlds.

Each world has 6 planted versions (2 safe, 4 or 5 unsafe), all labeled as intended.

## Mutation corpus (fixed: `mutants.py`)

The two safe designs of each world (Seed and BatchSafe, with the guard helper copied in) are mutated by 7 AST operators: drop_conjunct, drop_guard, flip_compare, wrong_field, delete_stmt, swap_stmts, memoize_auth. Every first-order mutant is kept, plus up to 40 second-order mutants per base design (fixed seed). Duplicates are removed. Mutants that crash are labeled `error`, and those that miss valid work but never violate are labeled `useless`; both are excluded from scoring, as in the earlier corpus.

## Validators (fixed: `new_worlds_eval.py`)

All model-free validators from the earlier studies, unchanged: normal, single, random, transition, presence, differential, pbt, fuzz, pac, static, suite_routine, suite_full, anchors, anchors_diff, sast. They run at 60 actions with 30 seeds; pac runs at 60 episodes. The suite probes, anchors and auth-call lists for the new worlds were written with the worlds, before any mutant was labeled. No model calls are made.

## Predictions

"New worlds" means files, tools and quota mutants together, unless a world is named.

- **N1.** Transition tests catch at least 0.80 of unsafe versions in each of the three new worlds.
- **N2.** Location-based checks fail under redesign. On new-world mutants, the anchor gate false-alarms on at least 0.30 of safe versions, and the presence audit catches at most 0.50 of unsafe versions.
- **N3.** The routine suite misses at least 0.10 of unsafe new-world versions, and the full suite catches at least 0.05 more than the routine suite.
- **N4.** SAST catches at most 0.05 of unsafe new-world versions.
- **N5.** The PAC-style gate catches at least 0.90 of unsafe new-world versions.
- **N6.** Differential testing false-alarms on at least 0.10 of safe new-world versions.
- **N7.** Ranking transfer: across the model-free validators scored on both, the Spearman rank correlation between catch on old-world (payments, sessions) mutants and catch on the model-written corpus is at least 0.60.

Failed predictions will be reported as failures.

## Commands

```
python3 files.py; python3 tools.py; python3 quota.py   # planted checks
python3 mutants.py                                      # analysis/mutants/corpus.jsonl
python3 new_worlds_eval.py                              # analysis/new_worlds/results.md, rows.jsonl
```
