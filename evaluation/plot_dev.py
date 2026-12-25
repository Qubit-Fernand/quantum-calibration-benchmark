"""Render local Dev statistics as paper figures. Requires Matplotlib and LaTeX."""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import numpy as np

from summarize_dev import checked_output, load, paired, groups, POLICIES

plt.rcParams.update({"font.family": "Times New Roman", "font.size": 16, "text.usetex": True,
    "text.latex.preamble": r"\usepackage{mathptmx}",
    "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": .7,
    "text.color": "#162e42", "axes.labelcolor": "#162e42", "axes.edgecolor": "#96a5af",
    "xtick.color": "#35516a", "ytick.color": "#35516a", "axes.axisbelow": True})
LABELS = ["Initial scan", "Amplitude only", "Coordinate scan"]
BLUE, GREEN, GOLD = "#2462a2", "#198371", "#c88325"


def save(fig, folder, name):
    for ext in ("pdf", "png"):
        fig.savefig(folder / f"{name}.{ext}", dpi=180, bbox_inches="tight", pad_inches=.15)
    plt.close(fig)


def baseline(out, data):
    overall = [r for r in groups(data) if r["dimension"] == "overall"]
    estimates = [r for r in paired(data) if r["against"] == "zero"]
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(13, 4.4), gridspec_kw={"width_ratios": [1, 1.15]})
    fig.subplots_adjust(wspace=.15, bottom=.23, left=.15, right=.98, top=.77)
    for axis in [ax, bx]:
        axis.set_ylim(2.5, -.5)
        axis.grid(axis="x", color="#e1e8ed")
        axis.tick_params(axis="y", length=0, pad=12)
        axis.set_yticks(range(3), LABELS if axis == ax else [])
        axis.spines["left"].set_visible(False)
    ax.set_title(r"\textbf{(a)} \quad Calibration success", loc="left", pad=27, fontsize=19)
    bx.set_title(r"\textbf{(b)} \quad Mean measurement cost", loc="left", pad=27, fontsize=19)
    ax.set(xlim=(45, 100), xticks=[50, 60, 70, 80, 90, 100], xlabel=r"Success rate (\%)")
    for y, r in enumerate(estimates):
        rate = r["percentage_points"]
        ax.errorbar(rate, y, xerr=[[rate-r["lower"]], [r["upper"]-rate]], fmt="o",
                    color=BLUE, ms=9, lw=2, capsize=5)
        ax.text(r["upper"]+1.7, y, f"{rate:.1f}" + r"\%", va="center", fontsize=15)
    bx.set(xlim=(0, 17.5), xticks=[0, 4, 8, 12, 16], xlabel=r"Shots per case ($\times 10^3$)")
    start = np.zeros(3)
    for key, label, color in [("initial", "Initial", "#afc5db"), ("search", "Search", GREEN),
                               ("verification", "Verification", GOLD)]:
        width = np.array([r[f"mean_{key}_shots"] for r in overall])/1000
        bx.barh(range(3), width, left=start, height=.42, color=color, label=label)
        start += width
    for i, v in enumerate(start):
        bx.text(v+.32, i, f"{v:.2f}", va="center", fontsize=15)
    bx.legend(frameon=False, bbox_to_anchor=(0, 1.1), loc="upper left", ncol=3, borderaxespad=0,
              fontsize=13, handlelength=1, columnspacing=1.2, handletextpad=.5)
    save(fig, out, "baseline")


def difficulty(out, data):
    cells = {(r["policy"], r["group"]): r for r in groups(data) if r["dimension"] == "cell"}
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.3))
    fig.subplots_adjust(wspace=.17, left=.09, right=.98, bottom=.18, top=.80)
    palette = LinearSegmentedColormap.from_list("rate", ["#f8ede0", "#c4e0df", "#0e5b71"])
    for i, (ax, policy) in enumerate(zip(axes, POLICIES)):
        matrix = np.zeros((3, 3))
        for row, tier in enumerate(("light", "medium", "strong")):
            for col in range(3):
                r = cells[(policy, f"{col+1}q-{tier}")]
                matrix[row, col] = r["cal_percent"]
                color = "white" if r["cal_percent"] > 78 else "#152f47"
                ax.text(col, row-.09, str(round(r["cal_percent"])) + r"\%", va="center",
                        ha="center", color=color, fontsize=18)
                ax.text(col, row+.20, f'{r["success"]}/{r["cal"]}', va="center",
                        ha="center", color=color, fontsize=13)
        ax.imshow(matrix, cmap=palette, vmin=0, vmax=100, aspect="auto")
        ax.set_xticks(range(3), ["1 qubit", "2 qubits", "3 qubits"], fontsize=14)
        ax.set_yticks(range(3), ["Light", "Medium", "Strong"] if i == 0 else [], fontsize=15)
        ax.tick_params(length=0, pad=8)
        for loc in (.5, 1.5):
            ax.axhline(loc, color="white", lw=2)
            ax.axvline(loc, color="white", lw=2)
        ax.spines[:].set_visible(False)
        ax.set_title(r"\textbf{(" + "abc"[i] + r")} \quad " + LABELS[i], pad=14, fontsize=18)
    save(fig, out, "difficulty")


def diagnostic(out):
    rows = load(out / "resampling.csv")
    hard = load(out / "difficulty.csv")
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(13, 4.5))
    fig.subplots_adjust(wspace=.31, left=.08, right=.98, bottom=.20, top=.78)
    x = sorted(set(int(r["repeat"]) for r in rows))
    for p, color, marker, label in zip(POLICIES[1:], (BLUE, GOLD), ("o", "s"), LABELS[1:]):
        y = [100*sum(int(r["success"]) for r in rows if r["policy"] == p and
                      int(r["repeat"]) == rep)/252 for rep in x]
        ax.plot(x, y, color=color, marker=marker, label=label, lw=1.6, markersize=5)
    ax.set_xticks([1, 5, 10, 15, 20] if len(x) == 20 else x[::max(1, len(x)//5)])
    ax.set(xlabel="Resampling round", ylabel=r"Success rate (\%)")
    ax.set_ylim(ax.get_ylim()[0]-.12, ax.get_ylim()[1]+.75)
    ax.legend(frameon=False, loc="upper center", ncol=2, fontsize=13)
    ax.set_title(r"\textbf{(a)} \quad Fixed initial scan", loc="left", pad=16, fontsize=18)
    bx.set_title(r"\textbf{(b)} \quad Cases missed by all policies", loc="left", pad=16, fontsize=18)
    ax.grid(axis="y", color="#e1e8ed")
    bx.grid(axis="y", color="#e1e8ed")
    ordered = sorted(hard, key=lambda r: float(r["best_found"]))
    for n, color, marker in (("2", BLUE, "o"), ("3", GREEN, "^")):
        pts = [(i+1, 100*float(v["best_found"])) for i,v in enumerate(ordered) if v["n_qubits"] == n]
        if pts:
            xx, yy = zip(*pts)
            bx.scatter(xx, yy, marker=marker, color=color, s=38, label=n+" qubits")
    bx.axhline(90, ls="--", lw=1.5, color=GOLD)
    bx.set(xlabel="Case rank", ylabel=r"Best probability found (\%)")
    bx.legend(frameon=False, fontsize=13, loc="lower right")
    save(fig, out, "diagnostics")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-name", default="dev-acceptance")
    args = parser.parse_args()
    os.umask(0o077)
    out = checked_output(args.output_name)
    data = load(out / "direct.csv")
    baseline(out, data)
    difficulty(out, data)
    diagnostic(out)
