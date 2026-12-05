#!/usr/bin/env python3
"""E5, reduced figure for the reply to Reviewer 1 (v): auxiliary-task conditions only.

Shows patterns (2) and (3) of E5 -- general-protein data given to the model as an
auxiliary task -- at n = 320 and n = 10,000 labels per model, as ΔMAE against the
Fig. 2-protocol Tm-only baseline. The zero-shot pattern (1), the heterogeneous MD
panel, FEP and the intermediate n are left out on purpose; the full comparison
stays in plot/rev_e5_general_protein.py (Fig. R5a/R5b), which this script does not
touch.

The numbers come from rev_e5_general_protein.collect(), so they are identical to
results/rev_e5_general_protein/results_table.csv (asserted below).

Writes results/rev_e5_aux_only/: rev_e5_fig_aux_only.{pdf,svg,png},
figure_source_data.csv, results_table.md.

  uv run python plot/rev_e5_aux_only.py
"""
from __future__ import annotations

import csv
import os
import subprocess
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
import rev_e5_general_protein as e5  # noqa: E402
from make_outline_figures import configure_style, COL, polish  # noqa: E402

OUT = os.path.join(REPO, "results", "rev_e5_aux_only")
NS = (320, 10000)
PATTERNS = ("p2_meltome_aux", "p3_megascale_aux")
LABEL = {"p2_meltome_aux": "General-protein T$_m$ (Meltome Atlas)",
         "p3_megascale_aux": "Mutational ΔG (MegaScale)"}
PLAIN = {"p2_meltome_aux": "General-protein Tm (Meltome Atlas)",
         "p3_megascale_aux": "Mutational dG (MegaScale)"}


def check_against_full_table(rows) -> None:
    """The reduced figure must show exactly the numbers of the full E5 table."""
    path = os.path.join(e5.OUT, "results_table.csv")
    full = {(r["condition"], r["n_labels_per_model"]): r for r in csv.DictReader(open(path))}
    for r in rows:
        ref = full[(r["condition"].replace("$_m$", "m"), str(r["n"]))]
        for got, col in zip(r["delta"], ("dmae_vs_tmonly_c", "dmae_ci_lo", "dmae_ci_hi")):
            assert f"{got:.3f}" == ref[col], f"{r['condition']} n={r['n']} {col}: " \
                                             f"{got:.3f} != {ref[col]}"


def main() -> None:
    e5.check_e5_runs()
    e5.check_nanobody_splits()
    e5.check_baselines()
    data = e5.collect()
    rows = [e5.row_for(data["rows"], p, n) for n in NS for p in PATTERNS]
    check_against_full_table(rows)
    tm = data["tmonly_fig2"]

    configure_style()
    fig = plt.figure(figsize=(6.4, 3.0))
    # Fixed axes rectangle: constrained layout collapses the axes once the
    # right-hand value column and the footnote are added.
    ax = fig.add_axes([0.36, 0.32, 0.38, 0.52])
    style = {"p2_meltome_aux": dict(color=COL["black"], marker="s"),
             "p3_megascale_aux": dict(color=COL["gray"], marker="D")}
    ticks, labels = [], []
    y = 0.0
    for n in NS:
        ticks.append(y)
        labels.append("$\\bf{n\\ =\\ " + f"{n:,}".replace(",", "\\,") + "}$")
        y -= 1
        for p in PATTERNS:
            r = e5.row_for(data["rows"], p, n)
            d, lo, hi = r["delta"]
            ax.plot([lo, hi], [y, y], color=style[p]["color"], lw=1.4,
                    solid_capstyle="butt", zorder=3)
            ax.plot([d], [y], ms=6, mfc=style[p]["color"], ls="none", zorder=4, **style[p])
            ax.text(1.02, y, f"{d:+.3f} [{lo:+.3f}, {hi:+.3f}]", transform=ax.get_yaxis_transform(),
                    va="center", ha="left", fontsize=6.6, color=COL["black"])
            ticks.append(y)
            labels.append(LABEL[p])
            y -= 1
        y -= 0.4
    ax.axvline(0.0, color=COL["baseline"], lw=1.0, ls=(0, (4, 3)), zorder=1)
    ax.set_yticks(ticks)
    ax.set_yticklabels(labels, fontsize=7)
    ax.set_ylim(y + 0.6, 0.6)
    ax.set_xlim(-0.35, 0.35)
    ax.set_xticks([-0.3, -0.15, 0.0, 0.15, 0.3])
    ax.set_xlabel("ΔMAE vs T$_m$-only (°C)\n← better    worse →")
    ax.set_title(f"Frozen encoder · general-protein data as auxiliary task\n"
                 f"T$_m$-only MAE {tm[0]:.2f} °C (dashed line = 0)", fontsize=8.5)
    ax.text(1.02, 1.0, "ΔMAE [95% CI]", transform=ax.transAxes, fontsize=6.6,
            ha="left", va="bottom", color=COL["gray"])
    polish(ax, grid_axis="x")
    fig.text(0.02, -0.02,
            "n = auxiliary labels per model. Whiskers: 95% two-way bootstrap over 8 subset "
            "replicates × 396 test proteins\n(Fig. 2 protocol, SHARED_HP, 3 seeds per subset).",
            fontsize=5.8, va="bottom", ha="left", color=COL["gray"],
            linespacing=1.5)

    os.makedirs(OUT, exist_ok=True)
    stem = "rev_e5_fig_aux_only"
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"{stem}.{ext}"), dpi=600 if ext == "png" else None,
                    bbox_inches="tight")
    plt.close(fig)

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    with open(os.path.join(OUT, "figure_source_data.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure_file", "panel", "encoder", "condition", "n", "mae_c",
                    "mae_ci_lo", "mae_ci_hi", "dmae_vs_tmonly_c", "dmae_ci_lo",
                    "dmae_ci_hi", "verdict", "interval_kind"])
        for r in rows:
            w.writerow([stem, "a", e5.REG, PLAIN[r["key"]], r["n"],
                        *(f"{v:.4f}" for v in r["abs"]), *(f"{v:.4f}" for v in r["delta"]),
                        r["verdict"], r["interval"]])
    with open(os.path.join(OUT, "results_table.md"), "w") as fh:
        fh.write("# E5 (auxiliary-task conditions only, n = 320 and 10,000; frozen)\n\n")
        fh.write(f"Tm-only (Fig. 2 protocol): {tm[0]:.3f} °C [{tm[1]:.3f}, {tm[2]:.3f}]\n\n")
        fh.write("| n | auxiliary data | MAE (°C) | ΔMAE vs Tm-only [95% CI] | |\n"
                 "|---:|---|---:|---|---|\n")
        for r in rows:
            d = r["delta"]
            fh.write(f"| {r['n']:,} | {PLAIN[r['key']]} | {r['abs'][0]:.3f} | "
                     f"{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}] | {r['verdict']} |\n")
        fh.write(f"\nSame numbers as results/rev_e5_general_protein/results_table.csv "
                 f"(asserted). Two-way bootstrap, 10,000 resamples. git {commit}.\n")
    print(f"wrote {os.path.relpath(OUT, REPO)}/{stem}.{{pdf,svg,png}}, "
          "figure_source_data.csv, results_table.md")
    print(open(os.path.join(OUT, "results_table.md")).read())


if __name__ == "__main__":
    main()
