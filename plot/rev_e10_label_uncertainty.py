#!/usr/bin/env python3
"""E10 figure: computational error of the FEP ddG labels (Reviewer 1 (iv), item 1).

Input: results/rev_e10_label_uncertainty/fep_hysteresis.csv
       (scripts/rev_e10_ddg_uncertainty.py)

Restricted to the Fig. 3 subsets (1MEL 421, 4IDL 389), the variants the models
were trained on.

Panels
  (a) ECDF of the per-mutation folded-state hysteresis h_fold, with the E2
      noise levels sigma = 1, 2, 3, 5, 10 kcal/mol and the label SD marked.
      h_fold is a lower bound on the ddG error: the unfolded-reference leg is
      left out because its raw output exists for only 25 (WT, mutant) pairs,
      and imputing it for the rest was dropped (2026-12-05 decision).
      fep_hysteresis.csv still carries h_unf / h_ddg for reference.
  (b) Folded-state hysteresis vs |ddG|.

Status of the other labels (not plotted): Rosetta -- per-iteration output of
the label run not yet located (a rerun is deliberately not used); FoldX -- one
BuildModel run per mutation, no replicate statistics; MD Q -- block-averaged
SE, results/rev_e10_q_uncertainty/ (scripts/rev_e10_q_blockerror.py).

Outputs: rev_e10_fig_fep_uncertainty.{pdf,svg,png}, figure_source_data.csv,
summary_table.{csv,md}, summary.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
from make_outline_figures import configure_style, COL, polish, panel_label  # noqa: E402

OUT = os.path.join(REPO, "results", "rev_e10_label_uncertainty")
SIGMAS = [1, 2, 3, 5, 10]
STRUCT = {"1mel": (COL["fep"], "s"), "4idl": ("#7BC8A9", "o")}


def qstats(x):
    x = np.asarray(x, float)
    return {"n": int(len(x)), "median": float(np.median(x)), "q25": float(np.quantile(x, .25)),
            "q75": float(np.quantile(x, .75)), "p90": float(np.quantile(x, .9)),
            "max": float(x.max()), "frac_lt_1": float((x < 1).mean()),
            "frac_lt_2": float((x < 2).mean()), "frac_gt_5": float((x > 5).mean())}


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):
        out.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |")
    return "\n".join(out)


def main():
    configure_style()
    fep = pd.read_csv(f"{OUT}/fep_hysteresis.csv")
    n_all = int(fep.in_fig3.sum())
    assert fep[fep.in_fig3].groupby("system").size().to_dict() == {"1mel": 421, "4idl": 389}
    missing = fep[fep.in_fig3 & fep.h_fold.isna()][["system", "pos", "wt", "mut", "source"]]
    fep = fep[fep.in_fig3 & fep.h_fold.notna()].copy()
    src, rows = [], []

    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(10.0, 4.2))

    sds = fep.groupby("system").ddg.std()
    ax_a.axvspan(sds.min(), sds.max(), color=COL["soft_gray"], zorder=0)
    ax_a.text(sds.mean(), 0.04, "label SD", ha="center", va="bottom", fontsize=7.4,
              color=COL["gray"], rotation=90)
    for sig in SIGMAS:
        ax_a.axvline(sig, color=COL["gray"], lw=0.8, ls=":", zorder=1)
        ax_a.text(sig, 1.01, f"σ={sig}", ha="center", va="bottom", fontsize=7.4,
                  color=COL["gray"], transform=ax_a.get_xaxis_transform())
    for s, g in fep.groupby("system"):
        x = np.sort(g.h_fold.to_numpy())
        y = np.arange(1, len(x) + 1) / len(x)
        ax_a.step(x, y, where="post", color=STRUCT[s][0], lw=1.7,
                  label=f"{s.upper()} (n = {len(g)})")
        src += [("a", s, "h_fold", xi, yi) for xi, yi in zip(x, y)]
        rows.append({"structure": s.upper(), "quantity": "h_fold (kcal/mol)",
                     "label_sd": float(g.ddg.std()), **qstats(g.h_fold)})
        rows.append({"structure": s.upper(), "quantity": "h_fold / label SD",
                     "label_sd": float(g.ddg.std()), **qstats(g.h_fold / g.ddg.std())})
    ax_a.set_xscale("symlog", linthresh=1)
    ax_a.set_xlim(0, 30)
    ax_a.set_xticks([0, 0.5, 1, 2, 3, 5, 10, 20])
    ax_a.set_xticklabels(["0", "0.5", "1", "2", "3", "5", "10", "20"])
    ax_a.set_ylim(0, 1.0)
    ax_a.set_xlabel("FEP folded-state hysteresis (kcal/mol)")
    ax_a.set_ylabel("Cumulative fraction of mutations")
    ax_a.legend(frameon=False, fontsize=8, loc="upper left")
    polish(ax_a, grid_axis="y")
    panel_label(ax_a, "a")

    for s, g in fep.groupby("system"):
        ax_b.scatter(g.ddg.abs(), g.h_fold, s=10, color=STRUCT[s][0], marker=STRUCT[s][1],
                     alpha=0.6, lw=0, label=s.upper())
        src += [("b", s, "abs_ddg_vs_h_fold", a_, h_) for a_, h_ in zip(g.ddg.abs(), g.h_fold)]
    rho, p = spearmanr(fep.ddg.abs(), fep.h_fold)
    ax_b.text(0.03, 0.96, f"Spearman ρ = {rho:.2f}", transform=ax_b.transAxes, va="top",
              fontsize=8.2)
    ax_b.set_xlabel("|FEP ΔΔG| (kcal/mol)")
    ax_b.set_ylabel("Folded-state hysteresis (kcal/mol)")
    ax_b.legend(frameon=False, fontsize=8, loc="center right")
    polish(ax_b, grid_axis="both")
    panel_label(ax_b, "b")

    fig.tight_layout()
    stem = os.path.join(OUT, "rev_e10_fig_fep_uncertainty")
    for ext in ("pdf", "svg", "png"):
        fig.savefig(f"{stem}.{ext}", dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)

    pd.DataFrame(src, columns=["panel", "structure", "quantity", "x", "y"]).to_csv(
        f"{OUT}/figure_source_data.csv", index=False)
    tab = pd.DataFrame(rows)
    tab.to_csv(f"{OUT}/summary_table.csv", index=False)
    sd_mean = float(sds.mean())
    with open(f"{OUT}/summary_table.md", "w") as fh:
        fh.write("# E10 FEP ΔΔG computational error (provisional)\n\n"
                 "Fig. 3 subsets (1MEL 421, 4IDL 389). h_fold = |ΔG_fwd + ΔG_bwd| of the folded-"
                 "state transformation, a lower bound on the ΔΔG error: the unfolded tripeptide "
                 "reference leg is not included (its raw output exists for only 25 (WT, mutant) "
                 "pairs, and it is not imputed).\n\n")
        fh.write(md_table(tab.round(3)))
        fh.write(f"\n\nE2 noise levels in label-SD units: "
                 + ", ".join(f"σ={s} → {s / sd_mean:.2f}" for s in SIGMAS) + "\n\n"
                 f"Spearman(|ΔΔG|, h_fold) = {rho:.3f} (p = {p:.2g}).\n\n"
                 f"Fig. 3 mutations without raw FEP output (excluded): {len(missing)} — "
                 + "; ".join(f"{r.system.upper()} {r.wt}{r.pos}{r.mut} ({r.source})" for r in missing.itertuples())
                 + "\n\nNot included: Rosetta (per-iteration output of the label run not located; a "
                 "rerun is not used as a substitute), FoldX (one BuildModel run per mutation), "
                 "MD Q (block-averaged SE in results/rev_e10_q_uncertainty/).\n")
    commit = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True,
                            text=True).stdout.strip()
    with open(f"{OUT}/summary.json", "w") as fh:
        json.dump({"git_commit": commit, "n_fig3": n_all, "n_with_raw": int(len(fep)),
                   "fig3_missing_raw": missing.to_dict(orient="records"),
                   "spearman_absddg_vs_hfold": [float(rho), float(p)],
                   "sigma_in_sd_units": {str(s): s / sd_mean for s in SIGMAS}, "rows": rows},
                  fh, indent=2)
    print(tab.round(3).to_string())


if __name__ == "__main__":
    main()
