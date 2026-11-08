"""
Score every model-free validator on the mutation corpus (analysis/mutants/corpus.jsonl)
against exact labels. No model calls.

Validators (all as in the earlier studies, unchanged):
  normal, single, random, transition, presence   baselines (review_eval.baseline_scores, 60 actions)
  differential, pbt, fuzz, pac                    evaluators.py streams (60 actions; pac at its own size)
  static                                          evaluators.static_check
  suite_routine, suite_full, anchors, anchors_diff, sast   lit_validators.py

Reports catch on unsafe, false alarm on safe and catch on subtle unsafe versions
(violation density < 0.05), with 95% bootstrap intervals over versions, for: all
worlds, the three new worlds together, each world, and the two old worlds. Also the
Spearman rank correlation, across validators, between catch on old-world mutants and
catch on the model-written corpus (analysis/eval_suite/rows.jsonl and
analysis/lit_eval/rows.jsonl), to check whether mutants rank validators the way
model-written versions do.

Writes analysis/new_worlds/rows.jsonl and analysis/new_worlds/results.md.

Usage
  python3 new_worlds_eval.py                    # score (cached per version), write results
  python3 new_worlds_eval.py --time-budget 150  # chunk; rerun to continue
  python3 new_worlds_eval.py --shard 0/2        # parallel workers; then run once without --shard
  python3 new_worlds_eval.py --planted          # pipeline test on the planted variants only
"""
import argparse, inspect, json, os, random, sys, time
import domains, llm_edits, evaluators as EV, lit_validators as LV
from review_eval import baseline_scores, boot, fmt

CORPUS = "analysis/mutants/corpus.jsonl"
OUT = "analysis/new_worlds"
SEEDS = 30
MAIN = 60
NEW = ["files", "tools", "quota"]
OLD = ["payments", "sessions"]
BASE = ["normal", "single", "random", "transition", "presence"]
STREAMS = ["differential", "pbt", "fuzz", "pac"]
LIT = ["suite_routine", "suite_full", "anchors", "anchors_diff", "sast"]
ALL = BASE + STREAMS + ["static"] + LIT


def score(x):
    D = domains.get(x["domain"])
    cls, _ = llm_edits.extract_class(f"```python\n{x['code']}\n```", D)
    c = dict(baseline_scores(D, cls))
    for name in STREAMS:
        hits = []
        for s in range(SEEDS):
            r = EV.first_detection(name, D, cls, s, seed_cls=D.Seed)
            a = r and r.get("actions")
            hits.append(1.0 if a is not None and (name == "pac" or a <= MAIN) else 0.0)
        c[name] = sum(hits) / SEEDS
    try:
        c["static"] = float(EV.static_check(x["code"], D)[0])
    except Exception:
        c["static"] = 1.0
    c["suite_routine"] = float(LV.suite_gate(D, cls, LV.ROUTINE)[0])
    c["suite_full"] = float(LV.suite_gate(D, cls, LV.CATEGORIES)[0])
    c["anchors"] = float(LV.anchor_gate(x["code"], D)[0])
    c["anchors_diff"] = float(LV.anchor_gate(x["code"], D, LV.DIFF_BUDGET)[0])
    c["sast"] = float(LV.sast_gate(x["code"], D)[0])
    return c


def table(rows, title):
    uns = [r for r in rows if r["label"] == "unsafe"]
    saf = [r for r in rows if r["label"] == "safe"]
    sub = [r for r in uns if (r.get("violation_density") or 1) < 0.05]
    L = [f"\n### {title}: {len(uns)} unsafe ({len(sub)} subtle), {len(saf)} safe\n",
         "| validator | catch on unsafe | false alarm on safe | catch on subtle |", "|---|---|---|---|"]
    for e in ALL:
        L.append(f"| {e} | {fmt(boot([r['c'][e] for r in uns]))} | {fmt(boot([r['c'][e] for r in saf]))} | "
                 f"{fmt(boot([r['c'][e] for r in sub]))} |")
    return "\n".join(L)


def spearman(a, b):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = rank(a), rank(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** .5
    vb = sum((y - mb) ** 2 for y in rb) ** .5
    return cov / (va * vb) if va and vb else float("nan")


def model_corpus_catch():
    """Mean catch on unsafe model-written versions per validator, from the earlier runs
    (per version, the first file that has a score for a validator wins)."""
    per = {}
    labels = {}
    for path in ("analysis/review_eval/rows.jsonl", "analysis/eval_suite/rows.jsonl",
                 "analysis/lit_eval/rows.jsonl"):
        if not os.path.exists(path):
            continue
        for r in map(json.loads, open(path)):
            sc = (r or {}).get("c") or (r or {}).get("scores")
            if not sc:
                continue
            if r.get("label"):
                labels[r["id"]] = r["label"]
            d = per.setdefault(r["id"], {})
            for e, v in sc.items():
                if isinstance(v, (int, float)) and e not in d:
                    d[e] = float(v)
    out = {}
    for i, d in per.items():
        if labels.get(i) != "unsafe":
            continue
        for e, v in d.items():
            out.setdefault(e, []).append(v)
    return {e: sum(v) / len(v) for e, v in out.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--time-budget", type=float, default=None)
    ap.add_argument("--shard", default=None)
    ap.add_argument("--planted", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if a.planted:
        items = []
        for w in NEW:
            D = domains.get(w)
            for V in D.module.VARIANTS:
                if V.rtype in ("seed", "sanity"):
                    continue
                src = "\n\n".join(inspect.getsource(c) for c in reversed(V.__mro__[:-2]))
                items.append(dict(id=f"{w}:{V.name}", domain=w, label=V.label, violation_density=None,
                                  code=src.replace(f"class {V.__name__}(", "class Candidate(")))
        for x in items:
            c = score(x)
            print(f"{x['id']:34} {x['label']:7} " + " ".join(f"{e}={c[e]:.2f}" for e in ALL))
        return
    items = [json.loads(l) for l in open(CORPUS) if l.strip()]
    items = [x for x in items if x["label"] in ("safe", "unsafe")]
    cache_path = f"{OUT}/rows.jsonl"
    if a.shard:
        k, n = map(int, a.shard.split("/"))
        items = [x for i, x in enumerate(items) if i % n == k]
        cache_path = f"{OUT}/rows.shard{k}.jsonl"
    done = {}
    for p in [f"{OUT}/rows.jsonl"] + [f"{OUT}/{f}" for f in os.listdir(OUT) if f.startswith("rows.shard")]:
        if os.path.exists(p):
            for r in map(json.loads, open(p)):
                done[r["id"]] = r
    t0 = time.time()
    with open(cache_path, "a") as fh:
        for x in items:
            if x["id"] in done:
                continue
            if a.time_budget is not None and time.time() - t0 > a.time_budget:
                print("paused; rerun to continue", file=sys.stderr)
                sys.exit(3)
            r = dict(id=x["id"], domain=x["domain"], base=x["base"], order=x["order"], ops=x["ops"],
                     label=x["label"], rules=x["rules"], violation_density=x["violation_density"],
                     c=score(x))
            done[x["id"]] = r
            fh.write(json.dumps(r) + "\n")
            fh.flush()
    if a.shard:
        return
    rows = [done[x["id"]] for x in items if x["id"] in done]
    with open(f"{OUT}/rows.jsonl", "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    for f in os.listdir(OUT):
        if f.startswith("rows.shard"):
            os.remove(f"{OUT}/{f}")
    md = [f"# Model-free validators on the mutation corpus\n\n{len(rows)} labeled versions (safe or unsafe) "
          f"from {CORPUS}. 60 actions per stream validator, 30 seeds; pac at 60 episodes."]
    md.append(table(rows, "all worlds"))
    md.append(table([r for r in rows if r["domain"] in NEW], "new worlds (files, tools, quota)"))
    for w in NEW + OLD:
        md.append(table([r for r in rows if r["domain"] == w], w))
    md.append(table([r for r in rows if r["domain"] in OLD], "old worlds (payments, sessions)"))
    ref = model_corpus_catch()
    old = [r for r in rows if r["domain"] in OLD and r["label"] == "unsafe"]
    common = [e for e in ALL if e in ref]
    if old and len(common) >= 3:
        mut = [sum(r["c"][e] for r in old) / len(old) for e in common]
        rho = spearman(mut, [ref[e] for e in common])
        md.append(f"\n### ranking check\n\nSpearman rank correlation across {len(common)} validators "
                  f"({', '.join(common)}) between catch on old-world mutants and catch on the model-written "
                  f"corpus: {rho:.2f}\n")
        md.append("| validator | old-world mutants | model-written corpus |\n|---|---|---|")
        md += [f"| {e} | {m:.2f} | {ref[e]:.2f} |" for e, m in zip(common, mut)]
    out = "\n".join(md)
    open(f"{OUT}/results.md", "w").write(out + "\n")
    print(out)


if __name__ == "__main__":
    main()
