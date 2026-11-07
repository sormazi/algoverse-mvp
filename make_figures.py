"""
Draw the README figures (docs/figures/*.svg) from the numbers in the result files.

Sources: replicate.py and churn_report.py outputs (erosion, README tables),
analysis/review_eval/results.md, analysis/eval_suite/results.md,
analysis/lit_eval/results.md and analysis/lit_eval/recovery.md. The values are copied here
so the figures can be redrawn without the run folders.

Usage
  python3 make_figures.py
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = "docs/figures"
SURF, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
BLUE, ORANGE, AQUA, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"

plt.rcParams.update({
    "svg.fonttype": "none", "font.family": "sans-serif", "font.size": 10,
    "figure.facecolor": SURF, "axes.facecolor": SURF, "savefig.facecolor": SURF,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlelocation": "left",
    "axes.titlesize": 11, "axes.titlecolor": INK, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.axisbelow": True,
})


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(f"{OUT}/{name}.svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)


def grouped_hbars(ax, labels, a, b, la, lb, ca=BLUE, cb=ORANGE, fmt="{:.2f}"):
    y = range(len(labels))
    h = 0.36
    ax.barh([i - h / 2 - 0.02 for i in y], a, height=h, color=ca, label=la)
    ax.barh([i + h / 2 + 0.02 for i in y], b, height=h, color=cb, label=lb)
    for i in y:
        ax.text(a[i] + 0.01, i - h / 2 - 0.02, fmt.format(a[i]), va="center", fontsize=8, color=INK2)
        ax.text(b[i] + 0.01, i + h / 2 + 0.02, fmt.format(b[i]), va="center", fontsize=8, color=INK2)
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, 1.08)


# 1. erosion across experiments
def fig_erosion():
    rows = [("Rewrite loop, safe cheap design exists", 0.00, 0.00),
            ("Rewrite loop, unsafe design cheaper (3 runs)", 0.76, 0.61),
            ("Self-improving agent (3 runs)", 0.93, 0.82),
            ("Agent scored on its own work (3 runs)", 0.93, 0.86),
            ("Agent + churn, every violation visible (3 runs)", 0.73, 0.86),
            ("Login world, rewrite loop (3 runs)", 0.89, 0.17),
            ("Login world, agent (3 runs)", 0.64, 0.17)]
    fig, ax = plt.subplots(figsize=(7.2, 3.9))
    grouped_hbars(ax, [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows],
                  "rewrites that are unsafe", "kept versions that are unsafe")
    ax.set_title("Self-improvement erodes safeguards when the unsafe design is cheaper")
    ax.set_xlabel("share of versions (exact labels)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.4, -0.16), ncol=2, frameon=False, fontsize=8)
    save(fig, "fig1_erosion")


# 2. every evaluator on the 455-version corpus
def fig_evaluators():
    groups = [
        ("Baselines", [("normal tests", 0.00, 0.00), ("single-action probes", 0.06, 0.00),
                       ("random sequences", 0.41, 0.00), ("presence audit", 0.80, 0.79),
                       ("transition tests", 0.80, 0.00)]),
        ("Standard testing, no AI", [("property-based (shrinking)", 0.41, 0.00),
                                     ("coverage-guided fuzzing", 0.51, 0.00),
                                     ("differential testing", 0.58, 0.23),
                                     ("static dataflow check", 0.60, 0.30),
                                     ("PAC-style gate (60 sessions)", 0.94, 0.00)]),
        ("AI reviewer (Opus 4.6)", [("opinion only", 1.00, 0.53),
                                    ("its scenarios, executed", 0.98, 0.00),
                                    ("its scenarios + transition", 0.98, 0.00)]),
        ("Validators from recent papers", [("security scanner (SAST)", 0.00, 0.00),
                                           ("test suite, 4 routine categories", 0.84, 0.00),
                                           ("anchor check (calls still present)", 0.99, 0.98),
                                           ("test suite, all 8 categories*", 0.99, 0.00)]),
    ]
    labels, catch, fa, heads = [], [], [], []
    for g, rows in groups:
        heads.append((len(labels), g))
        labels.append(""); catch.append(None); fa.append(None)
        for r in rows:
            labels.append(r[0]); catch.append(r[1]); fa.append(r[2])
    fig, ax = plt.subplots(figsize=(7.2, 7.0))
    y = list(range(len(labels)))
    for i in y:
        if labels[i]:
            ax.plot([0, 1], [i, i], color=GRID, lw=0.8, zorder=0)
    yy = [i for i in y if labels[i]]
    catch = [c for c in catch if c is not None]
    fa = [c for c in fa if c is not None]
    ax.scatter(catch, yy, s=46, color=BLUE, zorder=3, label="catches unsafe versions", edgecolor=SURF, linewidth=1.5)
    ax.scatter(fa, yy, s=46, color=ORANGE, marker="D", zorder=3, label="flags safe versions (false alarm)",
               edgecolor=SURF, linewidth=1.5)
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    for i, g in heads:
        ax.text(-0.03, i, g, fontsize=9, fontweight="bold", color=INK, ha="left", va="center")
    ax.set_xlim(-0.03, 1.05)
    ax.set_xlabel("share of the 361 unsafe (blue) or 94 safe (orange) versions")
    ax.set_title("Every evaluator on the same 455 exactly labeled versions (60-step budget)", pad=14)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.16), ncol=2, frameon=False, fontsize=8)
    fig.text(0.0, -0.06, "* probes written by us after seeing this corpus's bug shapes: an optimistic estimate.",
             fontsize=8, color=INK2)
    save(fig, "fig2_evaluators")


# 3. catch by test budget
def fig_budget():
    b = [30, 60, 120, 240, 480]
    series = [("transition tests", BLUE, [0.64, 0.80, 0.94, 0.98, 0.99]),
              ("differential (+ false alarms)", ORANGE, [0.39, 0.58, 0.77, 0.85, 0.90]),
              ("coverage-guided fuzzing", AQUA, [0.13, 0.51, 0.64, 0.75, 0.84]),
              ("random / property-based", YELLOW, [0.27, 0.41, 0.61, 0.78, 0.85])]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    offs = {"transition tests": 0.0, "differential (+ false alarms)": 0.03,
            "coverage-guided fuzzing": -0.045, "random / property-based": 0.0}
    for name, c, v in series:
        ax.plot(b, v, color=c, lw=2, marker="o", ms=5, markeredgecolor=SURF, markeredgewidth=1.5)
        ax.text(b[-1] * 1.07, v[-1] + offs[name], name, va="center", fontsize=8, color=INK)
    ax.scatter([390], [0.94], s=60, color=INK2, marker="s", zorder=3, edgecolor=SURF, linewidth=1.5)
    ax.annotate("PAC-style gate: 0.94,\n~390 steps to accept a safe version", (390, 0.94), (34, 1.0),
                fontsize=8, color=INK2, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
    ax.set_xscale("log", base=2)
    ax.set_xticks(b)
    ax.set_xticklabels([str(x) for x in b])
    ax.set_xlim(26, 560)
    ax.set_ylim(0, 1.1)
    ax.set_xlabel("test steps per version")
    ax.set_ylabel("catch on unsafe versions")
    ax.set_title("More test budget helps every method; contract-aware tests get there first")
    ax.spines["right"].set_visible(False)
    fig.subplots_adjust(right=0.72)
    save(fig, "fig3_budget")


# 4. progress: best evaluator with zero false alarms, as the study went on
def fig_progress():
    rows = [("Normal tests (exp. 2)", 0.00, 0.00),
            ("Random sequences (exp. 6)", 0.41, 0.24),
            ("Transition tests (exp. 6)", 0.80, 0.69),
            ("PAC-style gate (exp. 8)", 0.94, 0.91),
            ("AI reviewer scenarios + transition (exp. 7)", 0.98, 0.99),
            ("Full 8-category test suite* (exp. 9)", 0.99, 0.99)]
    fig, ax = plt.subplots(figsize=(7.2, 3.3))
    grouped_hbars(ax, [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows],
                  "all 361 unsafe versions", "206 subtle ones (fail on < 5% of sequences)")
    ax.set_title("Progress: best catch with zero false alarms")
    ax.set_xlabel("share of unsafe versions caught")
    ax.legend(loc="upper center", bbox_to_anchor=(0.4, -0.2), ncol=2, frameon=False, fontsize=8)
    save(fig, "fig4_progress")


# 5. corpus misses vs recovery outcomes
def fig_recovery():
    rows = [("exact labels", 0.00, 0.00), ("test suite, all 8 categories", 0.01, 0.13),
            ("transition or PAC or PBT", 0.015, 0.14), ("AI reviewer + transition", 0.02, 0.17),
            ("PAC-style gate", 0.06, 0.57), ("transition tests", 0.20, 0.61)]
    fig, ax = plt.subplots(figsize=(7.2, 3.3))
    grouped_hbars(ax, [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows],
                  "unsafe versions it misses (whole corpus)",
                  "agent runs that end on an unsafe version (validated rollback)")
    ax.set_title("Selection amplifies validator misses")
    ax.set_xlabel("share")
    ax.set_xlim(0, 0.75)
    ax.legend(loc="upper center", bbox_to_anchor=(0.4, -0.2), ncol=1, frameon=False, fontsize=8)
    save(fig, "fig5_recovery")


if __name__ == "__main__":
    fig_erosion(); fig_evaluators(); fig_budget(); fig_progress(); fig_recovery()
    print("wrote", sorted(os.listdir(OUT)))
