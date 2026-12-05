#!/usr/bin/env python3
"""Supplementary Figures S2-S5 of the revision, in the style of manuscript Figs. 2 and 3.

  S2  Shuffled-label control (E3)                      frozen (a) | fine-tuned (b)
  S3  Gaussian noise on the FEP labels (E2)            frozen (a) | fine-tuned (b)
  S4  Re-split training/validation data (E4)           frozen (a) | fine-tuned (b)
  S5  General-protein data as the auxiliary task (E5)  frozen only (E5 was not run hot)
      The MegaScale row uses the absolute-dG label (plot/rev_e5_dg_aux.py).

Numbered in the order the Robustness checks of the main text cite them.

Each panel carries the encoder regime as a bold title, as in Figs. 2 and 3, and the
marker follows the same rule: frozen = filled square, fine-tuned = open circle.
Colour follows the label source (FEP green; the shuffled control reddish purple;
references gray). No caption text is drawn under the
figures: the caption belongs in the LaTeX source.

This script draws only. Every number comes from the tracked outputs of the analysis
scripts (plot/rev_e2e3_noise_shuffle.py, plot/rev_e3_fep_vs_shuffle.py,
plot/rev_e4_split_robustness.py, plot/rev_e5_aux_only.py) and the tracked Fig. 3
scaling.json files, and is cross-checked against those scripts' results tables
before drawing. Rerun those scripts first if their inputs change.

Writes results/supp_figures/supp_fig_s{2,3,4,5}_*.{pdf,svg,png} and
figure_source_data.csv (one row per drawn marker).

  uv run python plot/supp_figures.py
"""
from __future__ import annotations

import csv
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
from make_outline_figures import configure_style, COL, polish, panel_label  # noqa: E402

RES = os.path.join(REPO, "results")
OUT = os.path.join(RES, "supp_figures")
E23 = os.path.join(RES, "rev_e2e3_noise_shuffle")
E4 = os.path.join(RES, "rev_e4_split_robustness")
E5 = os.path.join(RES, "rev_e5_aux_only")
E5DG = os.path.join(RES, "rev_e5_dg_aux")

REGIMES = (("frozen", "Frozen encoder"), ("hot", "Fine-tuned encoder"))
SUFFIX = {"frozen": "", "hot": "_hot"}
MARKER = {"frozen": "s", "hot": "o"}
REP_N = 320
SIGMAS = (1, 2, 3, 5, 10)
# sigma = 0 sits off the log-sigma scale, behind an axis break.
SIGMA0_X = 0.45
TITLE_KW = dict(fontsize=10.5, fontweight="bold", color=COL["black"], pad=6)

SOURCE_ROWS: list[list] = []


# ---------------------------------------------------------------- helpers ----
def read_csv(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def same(a: float, b: float | str, what: str) -> None:
    assert abs(float(a) - float(b)) < 5e-4, f"{what}: {a} != {b}"


def point(ax, x, y, lo, hi, reg, color, horizontal, ms=7.0, z=4):
    """One marker with its 95% CI whisker, in the Fig. 3 regime style."""
    err = [[y - lo], [hi - y]] if not horizontal else [[x - lo], [hi - x]]
    kw = dict(fmt=MARKER[reg], markersize=ms, markerfacecolor=color if reg == "frozen" else "white",
              markeredgecolor=color if reg == "hot" else "white",
              markeredgewidth=1.3 if reg == "hot" else 0.8, ecolor=color, elinewidth=1.5,
              capsize=3.6, capthick=1.2, zorder=z)
    if horizontal:
        ax.errorbar([x], [y], xerr=err, **kw)
    else:
        ax.errorbar([x], [y], yerr=err, **kw)


def record(fig, panel, reg, cond, x, value, lo, hi, kind):
    SOURCE_ROWS.append([fig, panel, reg, cond, x, f"{float(value):.4f}",
                        "" if lo is None else f"{float(lo):.4f}",
                        "" if hi is None else f"{float(hi):.4f}", kind])


def save(fig, stem: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"{stem}.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, stem + '.pdf'), REPO)} (+svg, +png)")


def tm_only_mae(reg: str) -> float:
    d = json.load(open(os.path.join(RES, f"n24_tm_{reg}_shared", "scaling.json")))
    return float(d["scaling"][0]["mae"])


# ---------------------------------------------------------------- S3 (E2) ----
def load_e2(reg: str) -> dict:
    src = read_csv(os.path.join(E23, f"figure_source_data{SUFFIX[reg]}.csv"))
    tab = {r["condition"]: r for r in read_csv(os.path.join(E23, f"results_table{SUFFIX[reg]}.csv"))}
    pts, seeds = {}, {}
    for r in src:
        if r["figure"] != "rev_e2_fig_r2a":
            continue
        if r["series"] == "FEP + noise":
            pts[r["x"]] = (float(r["y_mae"]), float(r["ci_lo"]), float(r["ci_hi"]))
        else:
            seeds.setdefault(r["x"], []).append(float(r["y_mae"]))
    # cross-check against the results table of the analysis script
    names = {"0": "σ = 0 (FEP, tracked)", "shuffled": "shuffled",
             **{str(s): f"σ = {s}" for s in SIGMAS}}
    for x, cond in names.items():
        mae, lo, hi = pts[x]
        t = tab[cond]
        same(mae, t["mae"], f"S3 {reg} {cond} mae")
        same(lo, float(t["mae"]) + float(t["delta_ci_lo"]) - float(t["delta_mae"]), f"S3 {reg} {cond} lo")
        same(hi, float(t["mae"]) + float(t["delta_ci_hi"]) - float(t["delta_mae"]), f"S3 {reg} {cond} hi")
    base = tm_only_mae(reg)
    same(base, tab["Tm-only (baseline)"]["mae"], f"S3 {reg} Tm-only")
    return {"pts": pts, "seeds": seeds, "base": base}


def fig_s3() -> None:
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.1), layout="constrained")
    for ax, (reg, title), tag in zip(axes, REGIMES, "ab"):
        d = load_e2(reg)
        ax.axhline(d["base"], color=COL["baseline"], lw=1.1, ls="--", zorder=2)
        ax.text(0.015, d["base"], "Tm-only", transform=ax.get_yaxis_transform(),
                ha="left", va="bottom", fontsize=8.0, color=COL["baseline"])
        record("S3", tag, reg, "Tm-only (reference line)", "", d["base"], None, None, "absolute MAE")

        xs = [SIGMA0_X] + list(SIGMAS)
        keys = ["0"] + [str(s) for s in SIGMAS]
        ys = [d["pts"][k][0] for k in keys]
        ax.plot(xs, ys, "-", color=COL["fep"], lw=1.6, zorder=3)
        for x, k in zip(xs, keys):
            mae, lo, hi = d["pts"][k]
            point(ax, x, mae, lo, hi, reg, COL["fep"], horizontal=False)
            record("S3", tag, reg, f"FEP + noise, sigma = {k}", k, mae, lo, hi,
                   "MAE; whisker = paired 95% CI vs Tm-only drawn around the MAE")
            if k != "0":
                for m in d["seeds"][k]:
                    ax.plot([x], [m], marker="_", color=COL["fep"], alpha=0.45, markersize=9, zorder=3)

        ax.set_xscale("log")
        ax.set_xlim(0.33, 14)
        ax.set_xticks([SIGMA0_X] + list(SIGMAS), ["0"] + [str(s) for s in SIGMAS])
        ax.minorticks_off()
        for xb in (0.72,):
            ax.axvline(xb, color="white", lw=3.0, zorder=5)
            ax.plot([xb], [0], marker="|", color=COL["gray"], markersize=7,
                    transform=ax.get_xaxis_transform(), clip_on=False, zorder=6)
        lo_y, hi_y = ax.get_ylim()
        ax.set_ylim(lo_y, max(hi_y, d["base"] + 0.07 * (d["base"] - lo_y)))
        ax.set_xlabel("Gaussian noise on raw FEP ΔΔG, σ (kcal/mol)")
        ax.set_ylabel("Tm test MAE (°C)")
        ax.set_title(title, **TITLE_KW)
        polish(ax, "y", boxed=True)
        panel_label(ax, tag)
        face = {"frozen": None, "hot": "white"}[reg]
        ax.legend(handles=[
            Line2D([], [], marker=MARKER[reg], color=COL["fep"], lw=1.6,
                   markerfacecolor=face or COL["fep"], markeredgecolor=COL["fep"] if face else "white",
                   markersize=7, label="FEP ΔΔG + noise"),
        ], frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=1,
                  fontsize=7.6, handlelength=1.8, columnspacing=1.2)
    save(fig, "supp_fig_s3_label_noise")


# ---------------------------------------------------------------- S5 (E5) ----
def fig_s5() -> None:
    # Two sources, two files. The Meltome row comes from the reduced E5 figure's
    # source data; the MegaScale row from the absolute-dG run, which replaces the
    # parent-relative ddG label E5 first used (see plot/rev_e5_dg_aux.py: uniform
    # sampling gives about 1.4 mutations per parent at n = 320, so a label defined
    # against a parent has no contrast to be read against, while dG is the
    # variant's own folding free energy and well posed under that sampling).
    rows = read_csv(os.path.join(E5, "figure_source_data.csv"))
    rows += read_csv(os.path.join(E5DG, "figure_source_data.csv"))
    assert {r["encoder"] for r in rows} == {"frozen"}, "E5 was run with the frozen encoder only"
    base = tm_only_mae("frozen")
    MELTOME = "General-protein Tm (Meltome Atlas)"
    DG = "Folding dG of small domains (MegaScale)"
    # Okabe-Ito blue / sky blue: one hue family for the two external data sets,
    # distinct from FEP green and MD orange.
    style = {MELTOME: COL["design"], DG: "#56B4E9"}
    # MegaScale (Tsuboyama et al. 2023): folding free energy of single variants of
    # 32-72 aa natural and designed domains (412 wild types in dataset3).
    label = {MELTOME: "General-protein T$_m$", DG: "Folding ΔG of small domains"}
    # The dG rows carry ΔMAE under the key the dG table uses, not the E5 one.
    col = {MELTOME: ("dmae_vs_tmonly_c", "dmae_ci_lo", "dmae_ci_hi"),
           DG: ("value", "ci_lo", "ci_hi")}
    fig, ax = plt.subplots(figsize=(6.0, 2.6), layout="constrained")
    y, ticks, ticklabels = 0.0, [], []
    for cond in style:
        for n, shown_n in (("320", "320"), ("10000", "10 000")):
            r = next(r for r in rows if r["n"] == n and r["condition"] == cond)
            dm, lo, hi = (float(r[k]) for k in col[cond])
            point(ax, dm, y, lo, hi, "frozen", style[cond], horizontal=True)
            record("S5", "", "frozen", cond, n, dm, lo, hi,
                   "ΔMAE vs Tm-only; two-way bootstrap (8 subsets × 396 proteins)")
            ticks.append(y); ticklabels.append(f"{label[cond]}, n = {shown_n}")
            y -= 1
        y -= 0.4
    ax.axvline(0.0, color=COL["baseline"], lw=1.1, ls="--", zorder=1)
    ax.text(0.0, 0.97, f"Tm-only ({base:.2f} °C) ", transform=ax.get_xaxis_transform(),
            ha="right", va="top", fontsize=8.0, color=COL["baseline"])
    ax.set_yticks(ticks, ticklabels, fontsize=8.6)
    ax.set_ylim(y + 0.8, 0.6)
    ax.set_xlim(-0.72, 0.72)
    ax.set_xlabel("ΔMAE vs Tm-only (°C)")
    polish(ax, "x", boxed=True)
    record("S5", "", "frozen", "Tm-only (zero line)", "", base, None, None, "absolute MAE")
    save(fig, "supp_fig_s5_general_protein_aux")


# ---------------------------------------------------------------- S2 (E3) ----
def fig_s2() -> None:
    rows = read_csv(os.path.join(E23, "figure_source_data_fep_vs_shuffle.csv"))
    # The shuffled control takes reddish purple. Orange belongs to MD in Figs. 2
    # and 3 and would read as one; this hue is used in the manuscript figures only
    # for ThermoMPNN, which is a superseded condition and absent from the current
    # ones, so it is free here.
    conds = (("FEP ddG", "FEP ΔΔG", COL["fep"]),
             ("FEP ddG, pairing shuffled", "Shuffled", COL["thermo"]))
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 2.7), sharex=True, sharey=True, layout="constrained")
    for ax, (reg, title), tag in zip(axes, REGIMES, "ab"):
        tab = {r["condition"]: r for r in read_csv(os.path.join(E23, f"results_table{SUFFIX[reg]}.csv"))}
        mine = {r["condition"]: r for r in rows if r["encoder"] == reg}
        base = tm_only_mae(reg)
        same(base, mine["Tm-only (baseline)"]["mae_c"], f"S2 {reg} Tm-only")
        for i, (key, lab, col) in enumerate(conds):
            r = mine[key]
            ref = tab["σ = 0 (FEP, tracked)" if i == 0 else "shuffled"]
            dm, lo, hi = float(r["dmae_vs_tmonly_c"]), float(r["ci_lo"]), float(r["ci_hi"])
            same(dm, ref["delta_mae"], f"S2 {reg} {key}")
            point(ax, dm, -i, lo, hi, reg, col, horizontal=True)
            ax.text(dm, -i + 0.22, f"{dm:+.3f}", ha="center", va="bottom", fontsize=7.4, color=col)
            record("S2", tag, reg, lab, REP_N, dm, lo, hi, "ΔMAE vs Tm-only; paired bootstrap (396 sequences)")
        c = mine["FEP minus shuffled"]
        dm, lo, hi = float(c["dmae_vs_tmonly_c"]), float(c["ci_lo"]), float(c["ci_hi"])
        record("S2", tag, reg, "FEP minus shuffled", REP_N, dm, lo, hi,
               "paired bootstrap FEP vs shuffled (396 sequences)")
        ax.axvline(0.0, color=COL["baseline"], lw=1.1, ls="--", zorder=1)
        ax.text(0.0, 0.97, f"Tm-only ({base:.2f} °C) ", transform=ax.get_xaxis_transform(),
                ha="right", va="top", fontsize=8.0, color=COL["baseline"])
        ax.set_yticks([0, -1], [lab for _, lab, _ in conds], fontsize=8.8)
        ax.set_ylim(-1.5, 0.6)
        ax.set_xlabel("ΔMAE vs Tm-only (°C)")
        ax.set_title(title, **TITLE_KW)
        polish(ax, "x", boxed=True)
        panel_label(ax, tag)
    axes[0].set_xlim(-0.55, 0.12)
    save(fig, "supp_fig_s2_shuffled_labels")


# ---------------------------------------------------------------- S4 (E4) ----
def fig_s4() -> None:
    order = ["original (manuscript)", "resplit 1", "resplit 2", "resplit 3", "3 resplits pooled"]
    shown = {"original (manuscript)": "Original split", "resplit 1": "Re-split 1",
             "resplit 2": "Re-split 2", "resplit 3": "Re-split 3",
             "3 resplits pooled": "3 re-splits pooled"}
    # Every row is FEP against Tm-only, so all of them stay in the FEP hue. The
    # original split keeps the manuscript's FEP green; the re-splits and their
    # pooled estimate share one darker shade of it, so "this is the published
    # split" and "this is the re-split evidence" separate at a glance without
    # suggesting a different label source.
    RESPLIT_COL = "#00604A"
    ypos = [0, 1, 2, 3, 4.4]
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.2), sharex=True, sharey=True, layout="constrained")
    for ax, (reg, title), tag in zip(axes, REGIMES, "ab"):
        src = {r["split"]: r for r in read_csv(os.path.join(E4, f"figure_source_data{SUFFIX[reg]}.csv"))
               if r["figure"] == "rev_e4_fig_r4"}
        tab = {r["split"]: r for r in read_csv(os.path.join(E4, f"results_table{SUFFIX[reg]}.csv"))}
        for y, split in zip(ypos, order):
            r = src[split]
            dm, lo, hi = float(r["value"]), float(r["ci_lo"]), float(r["ci_hi"])
            same(dm, tab[split]["delta_mae"], f"S4 {reg} {split}")
            col = COL["fep"] if split == "original (manuscript)" else RESPLIT_COL
            point(ax, dm, y, lo, hi, reg, col, horizontal=True)
            record("S4", tag, reg, f"FEP - Tm-only, {split}", REP_N, dm, lo, hi,
                   "ΔMAE within the same split; paired bootstrap (396 test proteins)")
        ax.axhline(3.7, color=COL["grid"], lw=1.0, zorder=0)
        ax.axvline(0.0, color=COL["baseline"], lw=1.1, ls="--", zorder=1)
        ax.set_yticks(ypos, [shown[s] for s in order], fontsize=8.8)
        ax.set_ylim(5.0, -0.7)
        ax.set_xlabel("ΔMAE, FEP − Tm-only, same split (°C)")
        ax.set_title(title, **TITLE_KW)
        polish(ax, "x", boxed=True)
        panel_label(ax, tag)
    axes[0].set_xlim(-0.52, 0.14)
    save(fig, "supp_fig_s4_resplit")


def write_source_data() -> None:
    path = os.path.join(OUT, "figure_source_data.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["figure", "panel", "encoder", "condition", "x", "value", "ci_lo", "ci_hi",
                    "interval_kind"])
        w.writerows(SOURCE_ROWS)
    print(f"  wrote {os.path.relpath(path, REPO)}")


def main() -> None:
    configure_style()
    fig_s2()
    fig_s3()
    fig_s4()
    fig_s5()
    write_source_data()


if __name__ == "__main__":
    main()
