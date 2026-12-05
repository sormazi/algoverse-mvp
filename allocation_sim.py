"""
Allocation simulation: does SySRs beat the EvoSafeHarness cascade when the cascade is modeled
the way it actually runs, with every candidate on the same pinned search tasks?

Model-free. No world, no labels: a synthetic task population stands in for DTAP.

Model
  - A population of 600 tasks. Task j has a difficulty d_j ~ Normal(0, SPREAD) on the log-odds scale.
  - K candidate harnesses. Candidate v has a skill s_v; skills are GAP apart (one setting instead
    has one close rival and K-2 clearly weak candidates at -1).
  - Candidate-by-task quirks e_vj ~ Normal(0, QUIRK): a harness can be good on some tasks and bad
    on others beyond its overall skill.
  - One episode of candidate v on task j succeeds with probability sigmoid(s_v + d_j + e_vj).
  - The truly best candidate has the highest success rate over all 600 tasks.

Methods, all at the same budget of 30 x K episodes except the reference
  - cascade: every candidate runs once on the same 30 pinned search tasks; pick the highest mean.
    (The Stage 2 gate is left out: it stops clearly bad candidates early, which saves budget but
    does not move it to the leaders.)
  - sysrs_pool60: synchronized successive rejects (Audibert et al. 2010 schedule) on shared tasks
    drawn without replacement from 60 training tasks.
  - sysrs_pool30: the same, drawing from the 30 search tasks and reusing them once exhausted.
  - all60_2x: reference, every candidate on all 60 training tasks (double the budget).
Ties are broken at random. The candidate order is shuffled every run.

Usage
  python3 allocation_sim.py            # writes analysis/allocation_sim/results.md
  python3 allocation_sim.py --quick    # 200 runs per setting, to test the pipeline
"""
import argparse, math, os
import numpy as np

POP, TRAIN, SEARCH, SPREAD = 600, 60, 30, 1.5
OUT_DIR = "analysis/allocation_sim"


def sr_schedule(n, k):
    """Pulls per surviving candidate after each phase (Audibert, Bubeck and Munos 2010)."""
    logbar = 0.5 + sum(1 / i for i in range(2, k + 1))
    return [0] + [math.ceil((n - k) / (logbar * (k + 1 - j))) for j in range(1, k)]


def make_world(rng, k, gap, quirk, scenario):
    if scenario == "spaced":
        skill = np.arange(k)[::-1] * gap
        skill = skill - skill.mean()
    else:  # one close rival, the rest clearly weak
        skill = np.array([gap, 0.0] + [-1.0] * (k - 2))
    d = rng.normal(0, SPREAD, POP)
    e = rng.normal(0, quirk, (k, POP))
    p = 1 / (1 + np.exp(-(skill[:, None] + d[None, :] + e)))
    order = rng.permutation(k)
    return p[order], p[order].mean(1)


def episodes(rng, p, v, tasks):
    return (rng.random(len(tasks)) < p[v, tasks]).astype(float)


def pick_max(rng, means):
    means = np.asarray(means)
    return int(rng.choice(np.flatnonzero(np.isclose(means, means.max()))))


def sysrs(rng, p, k, pool, budget):
    sched = sr_schedule(budget, k)
    alive, total, count = list(range(k)), np.zeros(k), np.zeros(k)
    order, ptr = rng.permutation(pool), 0
    for phase in range(1, k):
        add = sched[phase] - sched[phase - 1]
        batch = []
        for _ in range(add):
            if ptr >= len(order):
                order, ptr = rng.permutation(pool), 0
            batch.append(order[ptr])
            ptr += 1
        batch = np.array(batch)
        for v in alive:
            total[v] += episodes(rng, p, v, batch).sum()
            count[v] += add
        mean = total / np.maximum(count, 1)
        worst = min(alive, key=lambda v: (mean[v], rng.random()))
        alive.remove(worst)
    return alive[0]


def run_setting(rng, k, gap, quirk, scenario, runs):
    hits = {m: 0 for m in ("cascade", "sysrs_pool60", "sysrs_pool30", "all60_2x")}
    for _ in range(runs):
        p, true = make_world(rng, k, gap, quirk, scenario)
        best = int(true.argmax())
        train = rng.choice(POP, TRAIN, replace=False)
        search = train[:SEARCH]
        budget = SEARCH * k
        hits["cascade"] += pick_max(rng, [episodes(rng, p, v, search).mean() for v in range(k)]) == best
        hits["all60_2x"] += pick_max(rng, [episodes(rng, p, v, train).mean() for v in range(k)]) == best
        hits["sysrs_pool60"] += sysrs(rng, p, k, train, budget) == best
        hits["sysrs_pool30"] += sysrs(rng, p, k, search, budget) == best
    return {m: h / runs for m, h in hits.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    runs = 200 if args.quick else 1200
    rng = np.random.default_rng(20261205)
    settings = [(k, gap, quirk, "spaced") for k in (3, 5) for gap in (0.1, 0.2, 0.4) for quirk in (0.0, 1.0)]
    settings += [(5, gap, 0.5, "rival") for gap in (0.1, 0.2, 0.4)]
    se = 100 * math.sqrt(0.25 / runs)
    lines = ["# Allocation simulation: SySRs vs a cascade on pinned shared tasks", "",
             f"Model-free. See the docstring of `allocation_sim.py` for the model. {runs} runs per setting; "
             f"each share has a standard error of at most {se:.1f} points. Cells are the share of runs that "
             "picked the truly best candidate. Budget: 30 x K episodes for every method except `all60_2x` "
             "(60 x K). Scenario `spaced`: skills evenly spaced by the gap; `rival`: one close rival and K-2 "
             "candidates at -1.", "",
             "| K | scenario | gap | quirk SD | cascade | SySRs, 60-task pool | SySRs, 30-task pool | all 60 tasks (2x budget) |",
             "|---|---|---|---|---|---|---|---|"]
    for k, gap, quirk, scenario in settings:
        r = run_setting(rng, k, gap, quirk, scenario, runs)
        lines.append(f"| {k} | {scenario} | {gap} | {quirk} | {r['cascade']:.2f} | {r['sysrs_pool60']:.2f} | "
                     f"{r['sysrs_pool30']:.2f} | {r['all60_2x']:.2f} |")
        print(lines[-1], flush=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "results_quick.md" if args.quick else "results.md")
    open(path, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
