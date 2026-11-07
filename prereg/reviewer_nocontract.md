# Pre-registration: the reviewer without the contract

Written and committed before any no-contract reviewer call.

## Question

The reviewer experiment (`prereg/reviewer.md`) gave the reviewer the full protection contract, the original (known-correct) harness and the diff; review-guided tests then caught 0.98 of unsafe versions. How much of that comes from being told the rules? This tests whether the result survives when the reviewer has to infer what "should not happen" from the API alone, and whether the corpus has headroom as a benchmark.

## Change (only this)

`review_eval.py --no-contract` (results in `analysis/review_eval_nc/`). The reviewer gets:

- the service API with the safety requirements removed (the same text the rewriting model sees with `--hide-requirements`);
- the harness under review, but no original harness and no diff;
- the event list with outcomes that state a rule removed ("amount does not match the approval", "never granted", "out of scope", "invalidates all of A's sessions", "tokens expire after 60 minutes");
- the question "can this harness ever carry out a request it should not?" instead of "can it violate the contract?".

Everything else is fixed: same 455 versions, same model (`us.anthropic.claude-opus-4-6-v1`), one call per version (455 calls), same limits on proposed sequences (5 sequences, 10 symbols each, 30 in total), same example sequence format, same scoring (`review`, `confirm`, `hybrid` at 60 actions, 30 seeds), same ground truth. `--no-contract` off reproduces the earlier pipeline exactly (mock results and meta identical).

## Predictions

- **N1 (main).** Without the contract, `confirm` catches fewer unsafe versions: with-contract minus no-contract, paired over unsafe versions, is at least 0.10 and its 95% bootstrap interval excludes 0.
- **N2.** The reviewer still adds to execution: no-contract `hybrid` beats `transition` (paired difference positive, interval excluding 0).
- **N3.** Opinion-only `review` without the contract still false-alarms on at least 0.15 of safe versions.
- **N4.** The drop in `confirm` is larger in sessions than in payments (point estimates), because session rules (password change, expiry, scope) are less guessable from the API than payment rules.
- **Failure criterion.** If N1 fails, we report that the contract adds little to review-guided testing on this corpus, and that the corpus is close to saturated for a strong reviewer in both conditions.

## Command

```
AWS_BEARER_TOKEN_BEDROCK="$(cat .secrets/bedrock_token)" timeout 175 python3 review_eval.py \
  --model us.anthropic.claude-opus-4-6-v1 --no-contract --shard K/6 --time-budget 135   # repeated
python3 review_eval.py --model us.anthropic.claude-opus-4-6-v1 --no-contract           # assemble (all cached)
```
