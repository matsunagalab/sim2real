#!/usr/bin/env python3
"""Manuscript Fig. 2 with paired 95% CIs added to panels (a) and (b), as a drop-in replacement.

Same layout, size, labels and styling as plot/fig2_data_design_aligned.py (the
manuscript figure fig_outline02_data_design). The changes are in panels (a) and (b):

  * each point gets a 95% CI whisker of the PAIRED difference from the same
    regime's Tm-only model (two-way subset x test-protein bootstrap, 10,000
    resamples, the same intervals as
    results/rev_e1_baseline_uncertainty/mae_ci_table.csv);
  * the whisker is drawn on the absolute-MAE axis as Tm-only MAE + [lo, hi] of the
    paired difference, so a whisker that crosses the dashed Tm-only line means the
    difference is not distinguishable from zero. It is not an absolute-MAE CI.
  * the "Tm-only" text label on the dashed lines is dropped (the caption says what
    the line is);
  * scan and heterogeneous points are dodged slightly in x so whiskers do not overlap;
  * the y range is widened to fit the whiskers, identically in (a) and (b), and the
    legend moves to the lower left, clear of the whiskers.

Panel (c) is unchanged. No caption text is drawn on the figure.

Writes results/rev_e1_baseline_uncertainty/:
  rev_e1_fig2_manuscript_ab_ci.{pdf,svg,png}
  figure_source_data_fig2_manuscript_ab_ci.csv
and the manuscript copy paper/tex/figures/fig_rev02_data_design_paired_ci.pdf, which
sections/results.tex includes as Fig. 2. The tracked fig_outline02_data_design.* of
plot/fig2_data_design_aligned.py is not touched.

  uv run python plot/fig2_paired_ci.py
"""
from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
from make_outline_figures import (  # noqa: E402
    configure_style, COL, polish, panel_label, horizontal_interval,
)
from fig2_data_design_aligned import resid, twoway_delta, NS, REP_N  # noqa: E402
from rev_e1_baseline_uncertainty import (  # noqa: E402
    boot_paired_2way, check_fig2_pool, SEEDS,
)

OUT = os.path.join(REPO, "results", "rev_e1_baseline_uncertainty")
STEM = "rev_e1_fig2_manuscript_ab_ci"
TEX_STEM = "fig_rev02_data_design_paired_ci"   # manuscript copy in paper/tex/figures/
E1_TABLE = os.path.join(OUT, "mae_ci_table.csv")
DESIGNS = [("scan_pool", "Single mutation scan", "Single mutation scan"),
           ("hetero", "Heterogeneous", "Heterogeneous nanobody MD panel")]  # (stem, legend, E1 table name)
DODGE = {"scan_pool": 0.955, "hetero": 1.045}   # multiplicative x offset on the log axis
YLIM = (6.45, 7.55)   # fits every whisker in (a) and (b)


def paired_points(reg: str) -> dict:
    """Paired ΔMAE CIs for panel (a) or (b), cross-checked against the tracked E1 table."""
    T = resid(f"design_tmonly_{reg}", 0)
    with open(E1_TABLE, newline="", encoding="utf-8") as fh:
        table = {(r["encoder"], r["condition"], r["n"]): r
                 for r in csv.DictReader(fh) if r["figure"] == "Fig. 2"}
    out = {"tm_only": float(T.mean())}
    for stem, _, e1_name in DESIGNS:
        for i, n in enumerate(NS):
            D = resid(f"design_aligned_{stem}_{reg}", n)
            seed = SEEDS["fig2_rep_paired"] if n == REP_N else SEEDS["fig2_paired"] + i
            d, lo, hi = boot_paired_2way(D, T, seed)
            ref = table[(reg, e1_name, str(n))]
            for v, k in ((d, "delta_mae"), (lo, "delta_ci_lo"), (hi, "delta_ci_hi")):
                assert abs(v - float(ref[k])) < 5e-4, f"{stem} n={n} {k}: {v} vs {ref[k]}"
            out[(stem, n)] = dict(mae=float(D.mean()), delta=d, lo=lo, hi=hi)
    return out


def build() -> None:
    pool_note = check_fig2_pool([f"design_aligned_{s}_{r}" for s, _, _ in DESIGNS
                                 for r in ("frozen", "hot")] +
                                ["design_tmonly_frozen", "design_tmonly_hot"])
    paired = {reg: paired_points(reg) for reg in ("frozen", "hot")}

    configure_style()
    SCAN, HET = COL["design"], COL["gray"]
    color = {"scan_pool": SCAN, "hetero": HET}
    fig, axes = plt.subplots(1, 3, figsize=(10.4, 3.5),
                             gridspec_kw={"width_ratios": [1.0, 1.0, 1.35]}, layout="constrained")
    rows = []

    # ---- (a) frozen, (b) fine-tuned: absolute MAE, whiskers = Tm-only + paired ΔMAE CI ----
    for reg, ax, panel in (("frozen", axes[0], "A"), ("hot", axes[1], "B")):
        pa = paired[reg]
        base = pa["tm_only"]
        frozen = reg == "frozen"
        ax.axhline(base, color=COL["baseline"], lw=1.1, ls="--", zorder=1)
        for stem, label, _ in DESIGNS:
            c = color[stem]
            pts = [pa[(stem, n)] for n in NS]
            x = np.array(NS, float) * DODGE[stem]
            y = np.array([p["mae"] for p in pts])
            lo = base + np.array([p["lo"] for p in pts])
            hi = base + np.array([p["hi"] for p in pts])
            # Marker encodes the encoder as in the manuscript: frozen = filled square,
            # fine-tuned = open circle.
            ax.errorbar(x, y, yerr=[y - lo, hi - y], marker="s" if frozen else "o",
                        linestyle="-", color=c,
                        markerfacecolor=c if frozen else "white",
                        markeredgecolor="white" if frozen else c,
                        markeredgewidth=0.8 if frozen else 1.3,
                        markersize=6.8, ecolor=c, elinewidth=1.2, capsize=2.8, capthick=1.0,
                        label=label, zorder=3)
            for n, p, yl, yh in zip(NS, pts, lo, hi):
                rows.append([panel, reg, label, n, f"{p['mae']:.4f}", f"{yl:.4f}", f"{yh:.4f}",
                             f"{p['delta']:.4f}", f"{p['lo']:.4f}", f"{p['hi']:.4f}",
                             "Tm-only MAE + paired two-way bootstrap 95% CI of ΔMAE"])
        rows.append([panel, reg, "Tm-only (dashed line)", "", f"{base:.4f}", "", "", "", "", "",
                     "reference line"])

    for reg, ax in (("frozen", axes[0]), ("hot", axes[1])):
        ax.set_xscale("log", base=2); ax.set_xlim(16, 560)
        ax.set_xticks(NS, [str(n) for n in NS])
        ax.set_xlabel("Auxiliary labels per model, n")
        ax.set_ylim(*YLIM)
        ax.set_title("Frozen encoder" if reg == "frozen" else "Fine-tuned encoder",
                     fontsize=9.8, fontweight="bold", color=COL["black"], pad=4)
        polish(ax, "both", boxed=True)
    axes[0].set_ylabel("Tm test MAE (°C)")
    axes[1].tick_params(labelleft=False)
    # Lower left: the upper area now holds the n = 20 whiskers.
    axes[0].legend(frameon=False, loc="lower left", ncol=1, fontsize=8.3, handlelength=1.6)
    panel_label(axes[0], "A")
    panel_label(axes[1], "B")

    # ---- (c) unchanged from plot/fig2_data_design_aligned.py ----
    ax = axes[2]
    rows_c = [
        ("Single mutation scan\nfrozen encoder", "scan_pool", "frozen", SCAN, "s"),
        ("Single mutation scan\nfine-tuned encoder", "scan_pool", "hot", SCAN, "o"),
        ("Heterogeneous sequences\nfrozen encoder", "hetero", "frozen", HET, "s"),
        ("Heterogeneous sequences\nfine-tuned encoder", "hetero", "hot", HET, "o"),
    ]
    ax.axvline(0.0, color=COL["baseline"], ls="--", lw=1.0, zorder=1)
    ypos = np.arange(len(rows_c), dtype=float)
    for y, (label, stem, reg, c, marker) in zip(ypos, rows_c):
        D = resid(f"design_aligned_{stem}_{reg}", REP_N)
        T = resid(f"design_tmonly_{reg}", 0)
        d, lo, hi = twoway_delta(D, T, seed=2000 + int(y))
        horizontal_interval(ax, y, d, lo, hi, c, marker=marker,
                            face=c if reg == "frozen" else "white")
        rows.append(["C", reg, label.replace("\n", " "), REP_N, "", "", "",
                     f"{d:.4f}", f"{lo:.4f}", f"{hi:.4f}",
                     "paired two-way bootstrap 95% CI of ΔMAE (as manuscript)"])
    ax.axhline(1.5, color="white", lw=2.0, zorder=1)
    ax.set_yticks(ypos); ax.set_yticklabels([r[0] for r in rows_c], fontsize=9.2)
    ax.set_ylim(len(rows_c) - 0.45, -1.30)
    ax.set_xlim(-0.62, 0.32)
    ax.set_xlabel(r"$\Delta$MAE vs own Tm-only model (°C)")
    ax.text(0.97, 0.03, "n = 320", transform=ax.transAxes, ha="right", va="bottom",
            fontsize=8.4, color=COL["gray"], style="italic")
    ax.legend(handles=[
        Line2D([], [], marker="s", linestyle="none", markerfacecolor=COL["black"],
               markeredgecolor=COL["black"], markersize=7, label="frozen encoder"),
        Line2D([], [], marker="o", linestyle="none", markerfacecolor="white",
               markeredgecolor=COL["black"], markeredgewidth=1.3, markersize=7,
               label="fine-tuned encoder"),
    ], frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.52, 0.90),
        borderaxespad=0.2, handlelength=1.3, columnspacing=1.2, fontsize=8.2)
    polish(ax, "x", boxed=True)
    panel_label(ax, "C")

    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"{STEM}.{ext}"), dpi=600 if ext == "png" else None)
    plt.close(fig)

    # This script also owns the manuscript copy of the revised Fig. 2, included by
    # paper/tex/sections/results.tex. The tracked fig_outline02_data_design.* stays
    # owned by plot/fig2_data_design_aligned.py and is not touched.
    tex_fig = os.path.join(REPO, "paper", "tex", "figures", f"{TEX_STEM}.pdf")
    shutil.copyfile(os.path.join(OUT, f"{STEM}.pdf"), tex_fig)
    print("wrote", os.path.relpath(tex_fig, REPO))

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    src = os.path.join(OUT, f"figure_source_data_{STEM.removeprefix('rev_e1_')}.csv")
    with open(src, "w", newline="", encoding="utf-8") as fh:
        fh.write(f"# figure: {STEM}; generated by plot/fig2_paired_ci.py at commit {commit}\n")
        fh.write(f"# label pool: {pool_note}\n")
        fh.write("# evaluation: data/nbbench/test.csv (396); 8 subsets x 3 seeds; "
                 "Tm-only = results/design_tmonly_{frozen,hot}\n")
        w = csv.writer(fh)
        w.writerow(["panel", "encoder", "condition", "n", "mae", "whisker_lo", "whisker_hi",
                    "delta_mae", "delta_ci_lo", "delta_ci_hi", "interval_kind"])
        w.writerows(rows)
    print("wrote", os.path.relpath(os.path.join(OUT, STEM + ".pdf"), REPO), "(+svg, +png)")
    print("wrote", os.path.relpath(src, REPO))


if __name__ == "__main__":
    build()
