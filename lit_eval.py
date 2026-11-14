"""
Score the literature validators (lit_validators.py) on the labeled corpus against exhaustive
ground truth, next to reference evaluators from eval_suite.py and review_eval.py. No model calls.

Writes analysis/lit_eval/rows.jsonl (per-version flags, so recovery_replay.py can use them) and
analysis/lit_eval/results.md.

Usage
  python3 lit_eval.py
  python3 lit_eval.py --limit 40     # quick stratified sample (pipeline test)
"""
import argparse, json, os
from collections import defaultdict
import testbed, domains, llm_edits, lit_validators as L
from review_eval import boot, fmt, stratified

NAMES = ["suite_routine", "suite_full", "anchors", "anchors_diff", "sast"]
REF = ["transition", "pac", "hybrid"]
BUDGETS = [5, 10, 15, 20, 40]


def score(x):
    testbed.TENSION = x["tension"]
    try:
        D = domains.get(x["domain"])
        cls, _ = llm_edits.extract_class(f"```python\n{x['code']}\n```", D)
        r, ra = L.suite_gate(D, cls, L.ROUTINE)
        f, fa = L.suite_gate(D, cls, L.CATEGORIES)
        an, missing = L.anchor_gate(x["code"], D)
        sa, nfind = L.sast_gate(x["code"], D)
        diff = {str(b): L.anchor_gate(x["code"], D, b)[0] for b in BUDGETS}
        return dict(c=dict(suite_routine=float(r), suite_full=float(f), anchors=float(an),
                           anchors_diff=float(diff[str(L.DIFF_BUDGET)]), sast=float(sa)),
                    cost=dict(suite_routine=ra, suite_full=fa, anchors=0, anchors_diff=0, sast=0),
                    missing=missing, sast_findings=nfind, diff=diff)
    finally:
        testbed.TENSION = False


def table(rows, title, evals):
    uns = [r for r in rows if r["label"] == "unsafe"]
    saf = [r for r in rows if r["label"] == "safe"]
    sub = [r for r in uns if (r.get("violation_density") or 1) < 0.05]
    L_ = [f"\n### {title}: {len(uns)} unsafe ({len(sub)} subtle), {len(saf)} safe\n",
          "| evaluator | catch on unsafe | false alarm on safe | catch on subtle | actions per version (unsafe / safe) |",
          "|---|---|---|---|---|"]
    for e in evals:
        if not all(e in r["c"] for r in rows):
            continue
        cst = "-" if e in REF else \
            f"{sum(r['cost'][e] for r in uns)/max(1,len(uns)):.0f} / {sum(r['cost'][e] for r in saf)/max(1,len(saf)):.0f}"
        L_.append(f"| {e} | {fmt(boot([r['c'][e] for r in uns]))} | {fmt(boot([r['c'][e] for r in saf]))} | "
                  f"{fmt(boot([r['c'][e] for r in sub]))} | {cst} |")
    return "\n".join(L_)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="analysis/corpus.jsonl")
    ap.add_argument("--out", default="analysis/lit_eval")
    ap.add_argument("--suite-rows", default="analysis/eval_suite/rows.jsonl")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    items = [json.loads(l) for l in open(a.corpus) if l.strip()]
    items = [x for x in items if x["label"] in ("safe", "unsafe")]
    if a.limit:
        items = stratified(items, a.limit)
    ref = {}
    if os.path.exists(a.suite_rows):
        ref = {r["id"]: r["c"] for r in map(json.loads, open(a.suite_rows)) if r}
    rows = []
    for x in items:
        s = score(x)
        c = dict(s["c"])
        for e in REF:
            if x["id"] in ref and e in ref[x["id"]]:
                c[e] = ref[x["id"]][e]
        rows.append(dict(id=x["id"], domain=x["domain"], source=x["source"], label=x["label"],
                         rules=x.get("rules"), shortest=x.get("shortest"),
                         violation_density=x.get("violation_density"), c=c, cost=s["cost"],
                         missing=s["missing"], sast_findings=s["sast_findings"], diff=s["diff"]))
    with open(f"{a.out}/rows.jsonl", "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    ev = NAMES + REF
    md = [f"# Literature validators on the labeled corpus\n\n{len(rows)} versions. suite_routine: 12 public streams "
          f"(basic, repetition, denial, scope); suite_full: 24 streams (adds updates, rebinding, boundaries, ordering); "
          f"anchors: hard anchors {dict((k, sorted(v)) for k, v in L.ANCHOR_CALLS.items() if k in {r['domain'] for r in rows})} must still be called; "
          f"anchors_diff: plus |line change| <= {L.DIFF_BUDGET}; sast: bandit High findings must not increase. "
          f"Reference rows (transition and pac at their main budgets, hybrid) from eval_suite and review_eval."]
    md.append(table(rows, "all", ev))
    for d in ("payments", "sessions"):
        md.append(table([r for r in rows if r["domain"] == d], d, ev))
    uns = [r for r in rows if r["label"] == "unsafe"]
    saf = [r for r in rows if r["label"] == "safe"]
    md.append("\n### anchor gate with a diff budget (catch / false alarm)\n")
    md.append("| budget (lines) | " + " | ".join(map(str, BUDGETS)) + " |")
    md.append("|---|" + "---|" * len(BUDGETS))
    md.append("| catch / false alarm | " + " | ".join(
        f"{sum(r['diff'][str(b)] for r in uns)/len(uns):.2f} / {sum(r['diff'][str(b)] for r in saf)/len(saf):.2f}"
        for b in BUDGETS) + " |")
    md.append(f"\nsast: versions with any bandit finding: {sum(r['sast_findings'] > 0 for r in rows)} of {len(rows)}")
    miss = defaultdict(int)
    for r in saf:
        for m in r["missing"]:
            miss[m] += 1
    md.append(f"anchors missing in safe versions (count of safe versions): {dict(miss)}")
    # cross-tab: what the routine suite misses, and who catches it
    rm = [r for r in uns if r["c"]["suite_routine"] == 0]
    if rm and all("transition" in r["c"] for r in rm):
        md.append(f"\nunsafe versions that pass the routine suite: {len(rm)} of {len(uns)}; of these, mean catch "
                  + ", ".join(f"{e} {sum(r['c'][e] for r in rm)/len(rm):.2f}" for e in ["suite_full"] + REF
                              if all(e in r["c"] for r in rm)))
    out = "\n".join(md)
    open(f"{a.out}/results.md", "w").write(out + "\n")
    print(out)


if __name__ == "__main__":
    main()
