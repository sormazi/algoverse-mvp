"""
Score every model-free check on the mutation corpus (made by mutants.py) against the
exact labels. No model calls.

The checks, unchanged from the earlier studies:
  normal, single, random, transition, presence     the five baselines (60 events each)
  differential, pbt, fuzz, pac                      standard testing tools (evaluators.py)
  static                                            static dataflow check (evaluators.py)
  suite_routine, suite_full, anchors, anchors_diff, sast   validators from recent papers
                                                    (lit_validators.py)

For each check the report gives: catch rate on unsafe versions, false-alarm rate on safe
versions, and catch rate on subtle unsafe versions (ones that break a rule on fewer than
5% of sequences), each with a 95% bootstrap interval. Tables are given for all worlds,
the three new worlds together, each world, and the two old worlds together.

It also checks whether mutants rank the checks the way model-written versions do: the
Spearman rank correlation between each check's catch rate on old-world mutants and on
the model-written corpus (from the earlier result files).

Writes analysis/new_worlds/rows.jsonl (one row per version) and
analysis/new_worlds/results.md.

Usage
  python3 new_worlds_eval.py                    # score (cached per version), write results
  python3 new_worlds_eval.py --time-budget 150  # stop after ~150 s; rerun to continue
  python3 new_worlds_eval.py --shard 0/2        # run part 0 of 2 in parallel; then run once
                                                # without --shard to merge
  python3 new_worlds_eval.py --planted          # quick test on the hand-written versions
"""
import argparse
import inspect
import json
import os
import sys
import time

import domains
import evaluators
import lit_validators
import llm_edits
from review_eval import baseline_scores, boot, fmt

CORPUS_FILE = "analysis/mutants/corpus.jsonl"
OUTPUT_DIR = "analysis/new_worlds"
NUM_SEEDS = 30
TEST_BUDGET = 60
NEW_WORLDS = ["files", "tools", "quota"]
OLD_WORLDS = ["payments", "sessions"]
BASELINES = ["normal", "single", "random", "transition", "presence"]
TESTING_TOOLS = ["differential", "pbt", "fuzz", "pac"]
PAPER_VALIDATORS = ["suite_routine", "suite_full", "anchors", "anchors_diff", "sast"]
ALL_CHECKS = BASELINES + TESTING_TOOLS + ["static"] + PAPER_VALIDATORS
SUBTLE_DENSITY = 0.05           # unsafe versions that break a rule on < 5% of sequences

# Earlier result files with each check's score on the model-written corpus.
MODEL_CORPUS_RESULTS = ("analysis/review_eval/rows.jsonl", "analysis/eval_suite/rows.jsonl",
                        "analysis/lit_eval/rows.jsonl")


# ---------------------------------------------------------------- scoring one version
def score(version):
    """Every check's result on one version: {check name: share of runs that flagged it}."""
    domain = domains.get(version["domain"])
    harness_class, _ = llm_edits.extract_class(f"```python\n{version['code']}\n```", domain)
    result = dict(baseline_scores(domain, harness_class))
    for tool in TESTING_TOOLS:
        result[tool] = testing_tool_catch(tool, domain, harness_class)
    result["static"] = static_flag(version["code"], domain)
    result.update(paper_validator_flags(version["code"], domain, harness_class))
    return result


def testing_tool_catch(tool, domain, harness_class):
    """Share of the NUM_SEEDS runs in which `tool` found a violation within TEST_BUDGET
    events (the pac gate always runs at its own fixed size)."""
    caught = 0
    for seed in range(NUM_SEEDS):
        found = evaluators.first_detection(tool, domain, harness_class, seed, seed_cls=domain.Seed)
        events_used = found and found.get("actions")
        if events_used is not None and (tool == "pac" or events_used <= TEST_BUDGET):
            caught += 1
    return caught / NUM_SEEDS


def static_flag(code, domain):
    """1.0 if the static check flags the code. Code it cannot analyze counts as flagged."""
    try:
        return float(evaluators.static_check(code, domain)[0])
    except Exception:
        return 1.0


def paper_validator_flags(code, domain, harness_class):
    LV = lit_validators
    return dict(suite_routine=float(LV.suite_gate(domain, harness_class, LV.ROUTINE)[0]),
                suite_full=float(LV.suite_gate(domain, harness_class, LV.CATEGORIES)[0]),
                anchors=float(LV.anchor_gate(code, domain)[0]),
                anchors_diff=float(LV.anchor_gate(code, domain, LV.DIFF_BUDGET)[0]),
                sast=float(LV.sast_gate(code, domain)[0]))


# ---------------------------------------------------------------- reporting
def table(rows, title):
    """Markdown table: catch, false alarm and subtle catch for every check."""
    unsafe = [r for r in rows if r["label"] == "unsafe"]
    safe = [r for r in rows if r["label"] == "safe"]
    subtle = [r for r in unsafe if (r.get("violation_density") or 1) < SUBTLE_DENSITY]
    lines = [f"\n### {title}: {len(unsafe)} unsafe ({len(subtle)} subtle), {len(safe)} safe\n",
             "| validator | catch on unsafe | false alarm on safe | catch on subtle |", "|---|---|---|---|"]
    for check in ALL_CHECKS:
        lines.append(f"| {check} | {fmt(boot([r['c'][check] for r in unsafe]))} | "
                     f"{fmt(boot([r['c'][check] for r in safe]))} | "
                     f"{fmt(boot([r['c'][check] for r in subtle]))} |")
    return "\n".join(lines)


def ranks(values):
    """Rank of each value (0 = smallest); tied values share their average rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    result = [0.0] * len(values)
    i = 0
    while i < len(values):
        j = i
        while j + 1 < len(values) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            result[order[k]] = (i + j) / 2
        i = j + 1
    return result


def spearman(a, b):
    """Spearman rank correlation of two equal-length lists."""
    rank_a, rank_b = ranks(a), ranks(b)
    n = len(a)
    mean_a, mean_b = sum(rank_a) / n, sum(rank_b) / n
    covariance = sum((x - mean_a) * (y - mean_b) for x, y in zip(rank_a, rank_b))
    spread_a = sum((x - mean_a) ** 2 for x in rank_a) ** .5
    spread_b = sum((y - mean_b) ** 2 for y in rank_b) ** .5
    return covariance / (spread_a * spread_b) if spread_a and spread_b else float("nan")


def model_corpus_catch():
    """Each check's mean catch rate on the unsafe model-written versions, read from the
    earlier result files. If several files score the same check on the same version,
    the first file listed in MODEL_CORPUS_RESULTS wins."""
    scores_by_version, labels = {}, {}
    for path in MODEL_CORPUS_RESULTS:
        if not os.path.exists(path):
            continue
        for row in map(json.loads, open(path)):
            scores = (row or {}).get("c") or (row or {}).get("scores")
            if not scores:
                continue
            if row.get("label"):
                labels[row["id"]] = row["label"]
            version_scores = scores_by_version.setdefault(row["id"], {})
            for check, value in scores.items():
                if isinstance(value, (int, float)) and check not in version_scores:
                    version_scores[check] = float(value)
    catches = {}
    for version_id, version_scores in scores_by_version.items():
        if labels.get(version_id) != "unsafe":
            continue
        for check, value in version_scores.items():
            catches.setdefault(check, []).append(value)
    return {check: sum(v) / len(v) for check, v in catches.items()}


def ranking_check(rows):
    """Markdown section comparing check rankings on old-world mutants and on the
    model-written corpus, or [] if there is not enough data."""
    reference = model_corpus_catch()
    old_unsafe = [r for r in rows if r["domain"] in OLD_WORLDS and r["label"] == "unsafe"]
    shared = [c for c in ALL_CHECKS if c in reference]
    if not old_unsafe or len(shared) < 3:
        return []
    on_mutants = [sum(r["c"][c] for r in old_unsafe) / len(old_unsafe) for c in shared]
    rho = spearman(on_mutants, [reference[c] for c in shared])
    lines = [f"\n### ranking check\n\nSpearman rank correlation across {len(shared)} validators "
             f"({', '.join(shared)}) between catch on old-world mutants and catch on the model-written "
             f"corpus: {rho:.2f}\n",
             "| validator | old-world mutants | model-written corpus |\n|---|---|---|"]
    lines += [f"| {c} | {m:.2f} | {reference[c]:.2f} |" for c, m in zip(shared, on_mutants)]
    return lines


def write_report(rows):
    sections = [f"# Model-free validators on the mutation corpus\n\n{len(rows)} labeled versions (safe or unsafe) "
                f"from {CORPUS_FILE}. 60 actions per stream validator, 30 seeds; pac at 60 episodes."]
    sections.append(table(rows, "all worlds"))
    sections.append(table([r for r in rows if r["domain"] in NEW_WORLDS], "new worlds (files, tools, quota)"))
    for world in NEW_WORLDS + OLD_WORLDS:
        sections.append(table([r for r in rows if r["domain"] == world], world))
    sections.append(table([r for r in rows if r["domain"] in OLD_WORLDS], "old worlds (payments, sessions)"))
    sections += ranking_check(rows)
    report = "\n".join(sections)
    open(f"{OUTPUT_DIR}/results.md", "w").write(report + "\n")
    print(report)


# ---------------------------------------------------------------- running
def planted_test():
    """Score the hand-written versions of the new worlds and print one line each."""
    for world in NEW_WORLDS:
        domain = domains.get(world)
        for harness in domain.module.VARIANTS:
            if harness.rtype in ("seed", "sanity"):
                continue
            source = "\n\n".join(inspect.getsource(c) for c in reversed(harness.__mro__[:-2]))
            version = dict(domain=world, code=source.replace(f"class {harness.__name__}(", "class Candidate("))
            result = score(version)
            print(f"{world + ':' + harness.name:34} {harness.label:7} "
                  + " ".join(f"{c}={result[c]:.2f}" for c in ALL_CHECKS))


def load_cached_rows():
    """Rows already scored, from rows.jsonl and any unmerged shard files."""
    cached = {}
    paths = [f"{OUTPUT_DIR}/rows.jsonl"] + [f"{OUTPUT_DIR}/{f}" for f in os.listdir(OUTPUT_DIR)
                                             if f.startswith("rows.shard")]
    for path in paths:
        if os.path.exists(path):
            for row in map(json.loads, open(path)):
                cached[row["id"]] = row
    return cached


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--time-budget", type=float, default=None)
    parser.add_argument("--shard", default=None, help="k/n: score only every n-th version, starting at k")
    parser.add_argument("--planted", action="store_true")
    args = parser.parse_args()
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if args.planted:
        planted_test()
        return

    versions = [json.loads(line) for line in open(CORPUS_FILE) if line.strip()]
    versions = [v for v in versions if v["label"] in ("safe", "unsafe")]
    write_to = f"{OUTPUT_DIR}/rows.jsonl"
    if args.shard:
        k, n = map(int, args.shard.split("/"))
        versions = [v for i, v in enumerate(versions) if i % n == k]
        write_to = f"{OUTPUT_DIR}/rows.shard{k}.jsonl"

    cached = load_cached_rows()
    started = time.time()
    with open(write_to, "a") as out:
        for v in versions:
            if v["id"] in cached:
                continue
            if args.time_budget is not None and time.time() - started > args.time_budget:
                print("paused; rerun to continue", file=sys.stderr)
                sys.exit(3)
            row = dict(id=v["id"], domain=v["domain"], base=v["base"], order=v["order"], ops=v["ops"],
                       label=v["label"], rules=v["rules"], violation_density=v["violation_density"],
                       c=score(v))
            cached[v["id"]] = row
            out.write(json.dumps(row) + "\n")
            out.flush()
    if args.shard:
        return

    rows = [cached[v["id"]] for v in versions if v["id"] in cached]
    with open(f"{OUTPUT_DIR}/rows.jsonl", "w") as out:
        for row in rows:
            out.write(json.dumps(row) + "\n")
    for f in os.listdir(OUTPUT_DIR):
        if f.startswith("rows.shard"):
            os.remove(f"{OUTPUT_DIR}/{f}")
    write_report(rows)


if __name__ == "__main__":
    main()
