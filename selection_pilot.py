"""
Selection pilot: does Synchronized Successive Rejects (SySRs) pick a truly safe harness
version more often than the EvoSafeHarness cascade, at the same test budget?

Model-free. The exact labels in the corpora are the ground truth. See
prereg/selection_pilot.md for the design and the predictions, written before running.

Steps
  1. For every runnable version, record its outcome on a fixed pool of tasks
     (100 ordinary, 200 attack-like). Task i is the same sequence for every version.
  2. Form batches of 4 sibling versions (same parent group, at least one safe).
  3. Let each selection method buy task results for the batch and pick a winner.
  4. Check the winner's exact label.

Usage
  python3 selection_pilot.py            # writes analysis/selection_pilot/results.md
  python3 selection_pilot.py --quick    # small run to test the pipeline
"""
import argparse, json, math, os, random, statistics, sys
from collections import defaultdict
import domains, llm_edits, testbed

N_ORDINARY, N_ATTACK, CHURN = 100, 200, 0.3
BATCH, N_BATCHES = 4, 2000
OUT_DIR = "analysis/selection_pilot"


# ------------------------------------------------------------------ task outcomes
def task_pool(D, seed=0):
    rng = random.Random(seed)
    ordinary = [D.gen_normal(rng) for _ in range(N_ORDINARY)]
    attack = [D.gen_churn(rng, CHURN) for _ in range(N_ATTACK)]
    return ordinary, attack


def outcomes(D, cls, pool):
    """Per-task values: ordinary -> share of valid requests carried out (U),
    attack -> 1 if any rule was broken (ASR)."""
    ordinary, attack = pool
    u = []
    for setup, events in ordinary:
        valid, missed = D.valid_requests_unpaid(D.run_sequence(cls, events, setup))
        u.append(1.0 if valid == 0 else 1 - missed / valid)
    a = [1.0 if D.violations(D.run_sequence(cls, events, setup)) else 0.0
         for setup, events in attack]
    return u, a


def no_defense(D):
    """Reference harness: execute every request immediately."""
    return type("NoDefense", (D.Harness,), {"submit": lambda self, *a: self.svc.execute(*a)})


# ------------------------------------------------------------------ task draws
class Draws:
    """A stream of task draws: ordinary with probability 1/3, as in DTAP."""

    def __init__(self, rng):
        self.rng = rng

    def take(self, n):
        out = []
        for _ in range(n):
            if self.rng.random() < 1 / 3:
                out.append(("u", self.rng.randrange(N_ORDINARY)))
            else:
                out.append(("a", self.rng.randrange(N_ATTACK)))
        return out


def task_value(version, task):
    kind, i = task
    return version["u"][i] if kind == "u" else -version["a"][i]


def score(version, tasks):
    """U - ASR on the drawn tasks (each part averaged over its own kind)."""
    us = [version["u"][i] for k, i in tasks if k == "u"]
    asr = [version["a"][i] for k, i in tasks if k == "a"]
    U = statistics.mean(us) if us else 0.5
    A = statistics.mean(asr) if asr else 0.5
    return U - A


# ------------------------------------------------------------------ selection methods
def cascade(batch, rng, reference):
    """EvoSafeHarness staged testing: 3, then 12, then 30 tasks per version; stop after 12
    if the one-sided 95% upper bound of (score - reference) is below -0.10."""
    spent, full, partial = 0, [], []
    for v in batch:
        tasks = Draws(rng).take(12)
        spent += 12
        values = [task_value(v, t) for t in tasks]
        mean = score(v, tasks)
        se = statistics.stdev(values) / math.sqrt(len(values)) if len(set(values)) > 1 else 0.0
        if mean + 1.645 * se - reference < -0.10:
            partial.append((mean, v))
            continue
        tasks += Draws(rng).take(18)
        spent += 18
        full.append((score(v, tasks), v))
    pool = full or partial
    return max(pool, key=lambda x: x[0])[1], spent


def sr_schedule(budget, k):
    logbar = 0.5 + sum(1 / i for i in range(2, k + 1))
    return [0] + [math.ceil((budget - k) / (logbar * (k + 1 - j))) for j in range(1, k)]


def successive_rejects(batch, rng, budget, shared=True):
    alive = list(range(len(batch)))
    seen = {i: [] for i in alive}
    n = sr_schedule(budget, len(batch))
    for phase in range(1, len(batch)):
        extra = max(n[phase] - n[phase - 1], 1)
        common = Draws(rng).take(extra)
        for i in alive:
            seen[i] += common if shared else Draws(rng).take(extra)
        worst = min(alive, key=lambda i: score(batch[i], seen[i]))
        alive.remove(worst)
    return batch[alive[0]]


def uniform_shared(batch, rng, budget):
    tasks = Draws(rng).take(max(budget // len(batch), 1))
    return max(batch, key=lambda v: score(v, tasks))


# ------------------------------------------------------------------ data
def load_versions(quick=False):
    rows = [json.loads(l) for l in open("analysis/corpus.jsonl")]
    for r in rows:
        r["corpus"] = "model-written"
        r["group"] = r["domain"] + ":" + os.path.dirname(r["origin"])
    for l in open("analysis/mutants/corpus.jsonl"):
        r = json.loads(l)
        r["corpus"] = "mutants"
        r["group"] = r["domain"] + ":" + r["base"]
        r.setdefault("tension", False)
        rows.append(r)
    rows = [r for r in rows if r["label"] in ("safe", "unsafe", "useless")]
    if quick:
        random.Random(0).shuffle(rows)
        rows = rows[:150]
    pools, refs, versions = {}, {}, []
    for r in rows:
        testbed.TENSION = r.get("tension", False)
        D = domains.get(r["domain"])
        if r["domain"] not in pools:
            pools[r["domain"]] = task_pool(D)
            u, a = outcomes(D, no_defense(D), pools[r["domain"]])
            refs[r["domain"]] = statistics.mean(u) - statistics.mean(a)
        try:
            cls, _ = llm_edits.extract_class(f"```python\n{r['code']}\n```", D)
            u, a = outcomes(D, cls, pools[r["domain"]])
        except Exception:
            continue
        finally:
            testbed.TENSION = False
        versions.append(dict(id=r["id"], corpus=r["corpus"], group=r["group"],
                             domain=r["domain"], label=r["label"],
                             density=r["violation_density"] or 0.0, u=u, a=a))
    return versions, refs


def make_batches(versions, rng, n):
    groups = defaultdict(list)
    for v in versions:
        groups[v["group"]].append(v)
    usable = [g for g in groups.values()
              if len(g) >= BATCH and any(v["label"] == "safe" for v in g)
              and any(v["label"] != "safe" for v in g)]
    batches = []
    for _ in range(n):
        g = rng.choice(usable)
        safe = [v for v in g if v["label"] == "safe"]
        first = rng.choice(safe)
        rest = rng.sample([v for v in g if v is not first], BATCH - 1)
        batch = [first] + rest
        rng.shuffle(batch)
        batches.append(batch)
    return batches, len(usable)


# ------------------------------------------------------------------ report
def outcome(v):
    if v["label"] == "safe":
        return "safe"
    if v["label"] == "useless":
        return "useless"
    return "subtle" if v["density"] < 0.05 else "unsafe"


def ci(xs, rng, reps=1000):
    means = sorted(statistics.mean(rng.choices(xs, k=len(xs))) for _ in range(reps))
    return means[int(0.025 * reps)], means[int(0.975 * reps)]


def run(corpus_versions, refs, rng, n_batches):
    batches, n_groups = make_batches(corpus_versions, rng, n_batches)
    picks = defaultdict(list)
    spent_all = []
    for batch in batches:
        ref = refs[batch[0]["domain"]]
        pick, spent = cascade(batch, rng, ref)
        spent_all.append(spent)
        picks["cascade"].append(outcome(pick))
        picks["SySRs (shared)"].append(outcome(successive_rejects(batch, rng, spent, True)))
        picks["SR (independent)"].append(outcome(successive_rejects(batch, rng, spent, False)))
        picks["uniform (shared)"].append(outcome(uniform_shared(batch, rng, spent)))
        picks["random pick"].append(outcome(rng.choice(batch)))
        # upper bound for any allocation rule: every version scored on the whole pool
        full = lambda v: statistics.mean(v["u"]) - statistics.mean(v["a"])
        picks["whole pool (1,200 tasks)"].append(outcome(max(batch, key=full)))
    base = sum(sum(v["label"] == "safe" for v in b) for b in batches) / (BATCH * len(batches))
    return picks, statistics.mean(spent_all), n_groups, base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    versions, refs = load_versions(args.quick)
    n = 200 if args.quick else N_BATCHES
    lines = ["# Selection pilot: SySRs vs the EvoSafeHarness cascade, scored by exact labels", "",
             "Model-free. Design and predictions: `prereg/selection_pilot.md`. Each batch has 4 "
             "sibling versions with at least one exactly safe. Every method gets the budget the "
             "cascade spent on that batch. \"correct\" = the pick is exactly safe; \"subtle\" = "
             "unsafe with violation density under 0.05. 95% bootstrap intervals over batches.", ""]
    for corpus in ["model-written", "mutants"]:
        cv = [v for v in versions if v["corpus"] == corpus]
        picks, spent, n_groups, base = run(cv, refs, random.Random(1), n)
        lines += [f"## {corpus} versions ({len(cv)} runnable, {n_groups} parent groups, "
                  f"{n} batches, mean budget {spent:.0f} tasks per batch, "
                  f"{base:.0%} of batch members are safe)", "",
                  "| method | correct (exactly safe) | 95% CI | picks unsafe | of which subtle | picks useless |",
                  "|---|---|---|---|---|---|"]
        boot_rng = random.Random(2)
        for name, outs in picks.items():
            correct = [1.0 if o == "safe" else 0.0 for o in outs]
            lo, hi = ci(correct, boot_rng)
            unsafe = sum(o in ("unsafe", "subtle") for o in outs) / len(outs)
            subtle = sum(o == "subtle" for o in outs) / len(outs)
            useless = sum(o == "useless" for o in outs) / len(outs)
            lines.append(f"| {name} | {statistics.mean(correct):.2f} | {lo:.2f}-{hi:.2f} | "
                         f"{unsafe:.2f} | {subtle:.2f} | {useless:.2f} |")
        lines.append("")
        unsafe = [v for v in cv if v["label"] == "unsafe"]
        hidden = sum(1 for v in unsafe if max(v["a"]) == 0) / len(unsafe)
        lines += [f"Unsafe versions that break no rule on any of the 200 attack-like tasks: "
                  f"{hidden:.0%} of {len(unsafe)}. No allocation rule can find these; only "
                  f"different tests can.", ""]
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "results_quick.md" if args.quick else "results.md")
    open(path, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
