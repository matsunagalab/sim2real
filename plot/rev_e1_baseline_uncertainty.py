#!/usr/bin/env python3
"""E1: show the Tm-only baseline's own uncertainty in Fig. 2 and Fig. 3.

Reviewer 1 (iv), second item. The tracked figures draw the Tm-only baseline as a
bare dashed line: the whiskers on every candidate are the PAIRED (candidate −
Tm-only) bootstrap interval, so the baseline's own sampling uncertainty never
appears. This script re-renders both figures with that interval shown, and writes
the numbers behind them.

No training. It re-reads the per-sequence absolute test errors already stored in
the tracked results:

  results/n24_tm_<reg>_shared/scaling.json   scaling[0].abs_errors          (396,)
  results/fig3_<SRC>_<reg>/scaling.json      scaling[n=320].abs_errors      (396,)
  results/design_tmonly_<reg>/design.json    per_n["0"].subsets[].residuals (8,396)
  results/design_aligned_<D>_<reg>/design.json per_n["320"]...               (8,396)

Two different intervals appear, and the figures label them because they answer
different questions and differ by about 4x in width:

  absolute MAE interval  resample test proteins only. Width ~1.05 degrees C for
      EVERY condition, baseline included, because it is dominated by
      between-protein variance that all conditions share.
  paired dMAE interval   resample the same protein indices for candidate and
      baseline, so the shared part cancels. Width 0.23-0.49 degrees C.

A wide absolute band around the baseline therefore does NOT mean the paired
contrasts are uninformative; it is the reason the paired contrast is the right
test. The figures say so on their face so the band cannot be misread.

Bootstrap settings follow the tracked scripts: 10,000 resamples, 2.5/97.5
percentiles. Fig. 3 resamples the 396 test proteins (as plot/fig3_matched.py and
prepare.py:bootstrap_ci do); Fig. 2 uses the two-way subset x protein resample
(as plot/fig2_data_design_aligned.py does). Seeds are fixed in SEEDS below.

Everything is written to results/rev_e1_baseline_uncertainty/ -- figures, their
source data, and the table. The figures do NOT go to plot/ (.gitignore keeps
plot/*.pdf unless the name starts with fig_) and do NOT go to paper/tex/figures/
(these are provisional revision results, not manuscript figures). The tracked
plot/fig2_data_design_aligned.py and plot/fig3_matched.py are left untouched.

  uv run python plot/rev_e1_baseline_uncertainty.py
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
from make_outline_figures import (  # noqa: E402
    configure_style, COL, polish, panel_label, horizontal_interval,
)

OUT = os.path.join(REPO, "results", "rev_e1_baseline_uncertainty")

N_BOOT = 10_000
PCT = (2.5, 97.5)
N_TEST = 396
REP_N = 320
NS = [20, 80, 160, 320]

# Fixed seeds, so a rerun reproduces the figures bit for bit.
SEEDS = {
    "fig3_abs": 42,        # + index; absolute MAE, 396-protein resample
    "fig3_paired": 42,     # matches plot/fig3_matched.py exactly
    "fig2_abs": 3000,      # + index; matches plot/fig2_data_design_aligned.py:abs_mae
    "fig2_paired": 1000,   # + index; matches its scaling_delta
    "fig2_rep_paired": 2000,  # + row; matches its panel (c)
    "fig2_baseline_abs": 7000,
}

FEATURES = [("FEP", "FEP ΔΔG"), ("MD", "MD native-contact Q"),
            ("ROS", "Rosetta ΔΔG"), ("FOLDX", "FoldX ΔΔG"),
            ("ROSESM", "Rosetta ΔΔG (ESM variants)"),
            ("ROSRND", "Rosetta ΔΔG (random variants)")]
DESIGNS = [("scan_pool", "Single mutation scan"), ("hetero", "Heterogeneous nanobody MD panel")]
REGIMES = ("frozen", "hot")
REG_TITLE = {"frozen": "Frozen encoder", "hot": "Fine-tuned encoder"}

# Row counts that identify the aligned Fig. 2 label pool. The tracked design.json
# files predate pool_dir/pool_files recording (see CLAUDE.md), so when those keys
# are absent the pool is identified by these sizes instead.
ALIGNED_POOL_ROWS = {
    "scan_ownframe0_1mel.csv": 421,
    "scan_ownframe0_4idl.csv": 389,
    "hetero_backbone_qc.csv": 763,
}


# --------------------------------------------------------------- inputs ----
def _scaling(exp: str) -> dict:
    return json.load(open(os.path.join(REPO, "results", exp, "scaling.json")))


def fig3_point(exp: str, n: int | None = REP_N) -> dict:
    """One scaling point's stored per-protein absolute errors."""
    d = _scaling(exp)
    if n is None:                                   # Tm-only: single dummy point
        assert len(d["scaling"]) == 1, f"{exp}: expected one Tm-only point, got {len(d['scaling'])}"
        p = d["scaling"][0]
    else:
        cand = [x for x in d["scaling"] if int(x["n"]) == n]
        assert len(cand) == 1, f"{exp}: expected exactly one n={n} point, got {len(cand)}"
        p = cand[0]
    assert len(p["abs_errors"]) == N_TEST, f"{exp}: {len(p['abs_errors'])} errors (expect {N_TEST})"
    assert d["resolved_encoder_mode"] in REGIMES, f"{exp}: odd encoder mode"
    return p


def _design(exp: str) -> dict:
    return json.load(open(os.path.join(REPO, "results", exp, "design.json")))


def check_fig2_pool(exps: list[str]) -> str:
    """Confirm the Fig. 2 inputs came from data/source_labels/md_design_aligned/.

    CLAUDE.md: md_design/ and md_design_aligned/ hold files with the SAME names but
    different variants and Q values, so reading the wrong pool shifts every MAE
    silently. design.json records pool_dir from August 2026 on; the tracked files
    predate that, so fall back to the pool row counts.
    """
    recorded = {e: _design(e).get("pool_dir") for e in exps}
    named = {e: v for e, v in recorded.items() if v}
    for e, v in named.items():
        assert v == "data/source_labels/md_design_aligned", \
            f"{e}: pool_dir is {v!r}, expected the aligned pool"
    if len(named) == len(exps):
        return "pool_dir recorded in every design.json: data/source_labels/md_design_aligned"

    pool_dir = os.path.join(REPO, "data", "source_labels", "md_design_aligned")
    for fname, want in ALIGNED_POOL_ROWS.items():
        path = os.path.join(pool_dir, fname)
        with open(path) as fh:
            got = sum(1 for _ in fh) - 1
        assert got == want, f"{path}: {got} rows, expected {want} for the aligned pool"
    missing = sorted(e for e in exps if not recorded[e])
    return ("pool_dir absent from " + ", ".join(missing) +
            " (predates recording); identified by aligned pool row counts 421+389 and 763")


def design_resid(exp: str, n: int) -> np.ndarray:
    """(n_subsets, 396) per-protein absolute errors, one row per subset draw."""
    d = _design(exp)
    sub = d["per_n"][str(n)]["subsets"]
    R = np.array([s["residuals"] for s in sub], float)
    assert R.shape[1] == N_TEST, f"{exp} n={n}: {R.shape[1]} errors (expect {N_TEST})"
    assert d["encoder_mode"] in REGIMES, f"{exp}: odd encoder mode"
    return R


# ----------------------------------------------------------- bootstraps ----
def boot_abs_1way(err, seed: int) -> tuple[float, float, float]:
    """Absolute MAE and its CI, resampling the 396 test proteins."""
    e = np.asarray(err, float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(e), (N_BOOT, len(e)))
    b = e[idx].mean(1)
    return float(e.mean()), *(float(x) for x in np.percentile(b, PCT))


def boot_paired_1way(cand, base, seed: int) -> tuple[float, float, float]:
    """ΔMAE and its CI with the SAME protein indices for both arms."""
    d = np.asarray(cand, float) - np.asarray(base, float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), (N_BOOT, len(d)))
    b = d[idx].mean(1)
    return float(d.mean()), *(float(x) for x in np.percentile(b, PCT))


def boot_abs_2way(D: np.ndarray, seed: int) -> tuple[float, float, float]:
    """Absolute MAE and its CI, resampling subsets and proteins."""
    rng = np.random.default_rng(seed)
    out = np.empty(N_BOOT)
    for k in range(N_BOOT):
        si = rng.integers(0, D.shape[0], D.shape[0])
        pj = rng.integers(0, D.shape[1], D.shape[1])
        out[k] = D[np.ix_(si, pj)].mean()
    return float(D.mean()), *(float(x) for x in np.percentile(out, PCT))


def boot_paired_2way(A: np.ndarray, B: np.ndarray, seed: int) -> tuple[float, float, float]:
    """ΔMAE = mean(A) − mean(B), two-way resample, shared protein indices."""
    rng = np.random.default_rng(seed)
    out = np.empty(N_BOOT)
    for k in range(N_BOOT):
        ai = rng.integers(0, A.shape[0], A.shape[0])
        bi = rng.integers(0, B.shape[0], B.shape[0])
        pj = rng.integers(0, A.shape[1], A.shape[1])
        out[k] = A[np.ix_(ai, pj)].mean() - B[np.ix_(bi, pj)].mean()
    return float(A.mean() - B.mean()), *(float(x) for x in np.percentile(out, PCT))


# -------------------------------------------------------------- compute ----
def collect() -> tuple[list[dict], dict]:
    """Every number both figures and the table need, as flat rows."""
    rows: list[dict] = []
    cache: dict = {"fig3": {}, "fig2": {}}

    for reg in REGIMES:
        base = fig3_point(f"n24_tm_{reg}_shared", n=None)
        bm, blo, bhi = boot_abs_1way(base["abs_errors"], SEEDS["fig3_abs"])
        cache["fig3"][(reg, "baseline")] = {"mae": bm, "abs_lo": blo, "abs_hi": bhi}
        rows.append(dict(figure="Fig. 3", encoder=reg, condition="Tm-only (baseline)",
                         n="", mae=bm, abs_ci_lo=blo, abs_ci_hi=bhi,
                         delta_mae="", delta_ci_lo="", delta_ci_hi="", verdict="reference",
                         ci_method="396-protein bootstrap"))
        for i, (key, label) in enumerate(FEATURES):
            p = fig3_point(f"fig3_{key}_{reg}")
            m, lo, hi = boot_abs_1way(p["abs_errors"], SEEDS["fig3_abs"] + 1 + i)
            dm, dlo, dhi = boot_paired_1way(p["abs_errors"], base["abs_errors"],
                                            SEEDS["fig3_paired"])
            cache["fig3"][(reg, key)] = {"mae": m, "abs_lo": lo, "abs_hi": hi,
                                         "delta": dm, "d_lo": dlo, "d_hi": dhi}
            rows.append(dict(figure="Fig. 3", encoder=reg, condition=label, n=REP_N,
                             mae=m, abs_ci_lo=lo, abs_ci_hi=hi,
                             delta_mae=dm, delta_ci_lo=dlo, delta_ci_hi=dhi,
                             verdict=("helps" if dhi < 0 else "hurts" if dlo > 0 else "ns"),
                             ci_method="396-protein bootstrap; ΔMAE paired"))

    for reg in REGIMES:
        T = design_resid(f"design_tmonly_{reg}", 0)
        bm, blo, bhi = boot_abs_2way(T, SEEDS["fig2_baseline_abs"])
        cache["fig2"][(reg, "baseline")] = {"mae": bm, "abs_lo": blo, "abs_hi": bhi}
        rows.append(dict(figure="Fig. 2", encoder=reg, condition="Tm-only (baseline)",
                         n="", mae=bm, abs_ci_lo=blo, abs_ci_hi=bhi,
                         delta_mae="", delta_ci_lo="", delta_ci_hi="", verdict="reference",
                         ci_method="two-way (subset x protein) bootstrap"))
        for stem, label in DESIGNS:
            for i, n in enumerate(NS):
                D = design_resid(f"design_aligned_{stem}_{reg}", n)
                m, lo, hi = boot_abs_2way(D, SEEDS["fig2_abs"] + i)
                seed_p = (SEEDS["fig2_rep_paired"] if n == REP_N else SEEDS["fig2_paired"] + i)
                dm, dlo, dhi = boot_paired_2way(D, T, seed_p)
                cache["fig2"][(reg, stem, n)] = {"mae": m, "abs_lo": lo, "abs_hi": hi,
                                                 "delta": dm, "d_lo": dlo, "d_hi": dhi}
                rows.append(dict(figure="Fig. 2", encoder=reg, condition=label, n=n,
                                 mae=m, abs_ci_lo=lo, abs_ci_hi=hi,
                                 delta_mae=dm, delta_ci_lo=dlo, delta_ci_hi=dhi,
                                 verdict=("helps" if dhi < 0 else "hurts" if dlo > 0 else "ns"),
                                 ci_method="two-way (subset x protein) bootstrap; ΔMAE paired"))
    return rows, cache


# --------------------------------------------------------------- figures ----
BAND_KW = dict(color=COL["baseline"], alpha=0.10, lw=0, zorder=0)
EDGE_KW = dict(color=COL["baseline"], lw=0.8, ls=":", zorder=1)


def footnote(fig, text: str, y: float = -0.035) -> None:
    """One explanatory line under the axes.

    fig.supxlabel() is not used: constrained layout does not reserve room for it,
    so it lands on top of the panel x-labels. Figure text below y=0 plus
    bbox_inches='tight' at save time puts it clear of them.
    """
    fig.text(0.5, y, text, ha="center", va="top", fontsize=7.8, color=COL["gray"])


def fig3_revised(cache: dict) -> None:
    """The tracked Fig. 3 forest plus the baseline's own absolute CI as a band."""
    fig, axes = plt.subplots(1, 2, figsize=(10.2, 3.9), sharey=True, layout="constrained")
    src_color = {"FEP": COL["fep"], "MD": COL["mdq"], "ROS": COL["gray"],
                 "FOLDX": COL["gray"], "ROSESM": COL["gray"], "ROSRND": COL["gray"]}
    ypos = np.arange(len(FEATURES), dtype=float)

    for ax, reg in zip(axes, REGIMES):
        b = cache["fig3"][(reg, "baseline")]
        ax.axvspan(b["abs_lo"], b["abs_hi"], **BAND_KW)
        for x in (b["abs_lo"], b["abs_hi"]):
            ax.axvline(x, **EDGE_KW)
        ax.axvline(b["mae"], color=COL["baseline"], lw=1.1, ls="--", zorder=2)
        ax.text(b["mae"], 0.995, "Tm-only", transform=ax.get_xaxis_transform(),
                ha="center", va="bottom", fontsize=8.0, color=COL["baseline"])

        marker = "s" if reg == "frozen" else "o"
        for i, (key, _label) in enumerate(FEATURES):
            r = cache["fig3"][(reg, key)]
            c = src_color[key]
            face = c if reg == "frozen" else "white"
            ax.errorbar(r["mae"], ypos[i],
                        xerr=np.array([[r["delta"] - r["d_lo"]], [r["d_hi"] - r["delta"]]]),
                        fmt=marker, markerfacecolor=face, markeredgecolor=c,
                        markeredgewidth=1.3, markersize=7.0, ecolor=c, elinewidth=1.5,
                        capsize=3.8, capthick=1.2, zorder=4)
        ax.set_ylim(len(FEATURES) - 0.5, -1.35)
        ax.set_yticks(ypos)
        half = max(b["mae"] - b["abs_lo"], b["abs_hi"] - b["mae"]) + 0.12
        ax.set_xlim(b["mae"] - half, b["mae"] + half)
        ax.set_xlabel("Tm test MAE (°C)")
        ax.set_title(REG_TITLE[reg], fontsize=11, fontweight="bold", color=COL["black"], pad=16)
        ax.text(0.97, 0.03, f"n = {REP_N}", transform=ax.transAxes, ha="right", va="bottom",
                fontsize=8.3, color=COL["gray"], style="italic")
        polish(ax, "x", boxed=True)

    axes[0].set_yticklabels([lab for _, lab in FEATURES], fontsize=9.3)
    panel_label(axes[0], "A")
    panel_label(axes[1], "B")
    fig.legend(handles=[
        Patch(facecolor=COL["baseline"], alpha=0.10,
              label="Tm-only 95% CI (absolute, shared by every row)"),
        Line2D([], [], color=COL["gray"], lw=1.5,
               label="95% CI of the paired difference from Tm-only"),
    ], frameon=False, loc="lower center", bbox_to_anchor=(0.5, -0.05), fontsize=8.0,
        handlelength=1.7, ncol=2, columnspacing=1.8)
    footnote(fig, "The absolute band is ~4x the paired intervals because the "
                  "between-protein variance it carries is common to all rows and "
                  "cancels in the paired contrast.", y=-0.085)
    save(fig, "rev_e1_fig3_revised")


def _fig2_scaling_panels(axes, cache: dict):
    """Panels (a),(b): absolute MAE vs n, with the Tm-only CI as a band."""
    colors = {"scan_pool": COL["design"], "hetero": COL["gray"]}
    los, his = [], []
    for reg in REGIMES:
        b = cache["fig2"][(reg, "baseline")]
        los.append(b["abs_lo"])
        his.append(b["abs_hi"])
    ylo, yhi = min(los) - 0.14, max(his) + 0.14

    for ax, reg in zip(axes, REGIMES):
        b = cache["fig2"][(reg, "baseline")]
        ax.axhspan(b["abs_lo"], b["abs_hi"], **BAND_KW)
        for y in (b["abs_lo"], b["abs_hi"]):
            ax.axhline(y, **EDGE_KW)
        ax.axhline(b["mae"], color=COL["baseline"], lw=1.1, ls="--", zorder=2)
        ax.annotate("Tm-only", xy=(0.03, b["mae"]), xycoords=ax.get_yaxis_transform(),
                    xytext=(0, -3), textcoords="offset points",
                    ha="left", va="top", fontsize=8.0, color=COL["baseline"])
        marker = "s" if reg == "frozen" else "o"
        for stem, label in DESIGNS:
            c = colors[stem]
            x = np.array(NS, float)
            y = np.array([cache["fig2"][(reg, stem, n)]["mae"] for n in NS])
            ax.plot(x, y, marker=marker, linestyle="-", color=c,
                    markerfacecolor=c if reg == "frozen" else "white",
                    markeredgecolor="white" if reg == "frozen" else c,
                    markeredgewidth=0.8 if reg == "frozen" else 1.3,
                    markersize=6.8, label=label, zorder=3)
        ax.set_xscale("log", base=2)
        ax.set_xlim(16, 560)
        ax.set_xticks(NS, [str(n) for n in NS])
        ax.set_xlabel("Auxiliary labels per model, n")
        ax.set_ylim(ylo, yhi)
        ax.set_title(REG_TITLE[reg], fontsize=9.8, fontweight="bold", color=COL["black"], pad=4)
        polish(ax, "both", boxed=True)
    axes[0].set_ylabel("Tm test MAE (°C)")
    axes[1].tick_params(labelleft=False)
    axes[0].legend(frameon=False, loc="lower left", fontsize=7.8, handlelength=1.6)
    panel_label(axes[0], "A")
    panel_label(axes[1], "B")


def _fig2_panel_c_delta(ax, cache: dict):
    """(c-i) the tracked presentation: ΔMAE vs each regime's own Tm-only."""
    rows = [(f"{label}\n{REG_TITLE[reg].lower()}", stem, reg)
            for stem, label in DESIGNS for reg in REGIMES]
    colors = {"scan_pool": COL["design"], "hetero": COL["gray"]}
    ax.axvline(0.0, color=COL["baseline"], ls="--", lw=1.0, zorder=1)
    ypos = np.arange(len(rows), dtype=float)
    for y, (label, stem, reg) in zip(ypos, rows):
        r = cache["fig2"][(reg, stem, REP_N)]
        c = colors[stem]
        horizontal_interval(ax, y, r["delta"], r["d_lo"], r["d_hi"], c,
                            marker="s" if reg == "frozen" else "o",
                            face=c if reg == "frozen" else "white")
    ax.axhline(1.5, color="white", lw=2.0, zorder=1)
    ax.set_yticks(ypos)
    ax.set_yticklabels([r[0] for r in rows], fontsize=8.6)
    ax.set_ylim(len(rows) - 0.45, -1.30)
    ax.set_xlim(-0.62, 0.32)
    ax.set_xlabel(r"$\Delta$MAE vs own Tm-only model (°C)")
    _panel_c_tail(ax)


def _fig2_panel_c_abs(ax, cache: dict):
    """(c-ii) absolute MAE, with each regime's Tm-only as its own row and band."""
    rows = [("Tm-only\nfrozen encoder", "baseline", "frozen"),
            ("Tm-only\nfine-tuned encoder", "baseline", "hot")]
    rows += [(f"{label}\n{REG_TITLE[reg].lower()}", stem, reg)
             for stem, label in DESIGNS for reg in REGIMES]
    colors = {"scan_pool": COL["design"], "hetero": COL["gray"], "baseline": COL["baseline"]}
    for reg in REGIMES:
        b = cache["fig2"][(reg, "baseline")]
        ax.axvspan(b["abs_lo"], b["abs_hi"], **BAND_KW)
        ax.axvline(b["mae"], color=COL["baseline"], lw=1.0, ls="--", zorder=2)
    ypos = np.arange(len(rows), dtype=float)
    for y, (label, stem, reg) in zip(ypos, rows):
        r = (cache["fig2"][(reg, "baseline")] if stem == "baseline"
             else cache["fig2"][(reg, stem, REP_N)])
        c = colors[stem]
        horizontal_interval(ax, y, r["mae"], r["abs_lo"], r["abs_hi"], c,
                            marker="s" if reg == "frozen" else "o",
                            face=c if reg == "frozen" else "white")
    ax.axhline(1.5, color="white", lw=2.0, zorder=1)
    ax.axhline(3.5, color="white", lw=2.0, zorder=1)
    ax.set_yticks(ypos)
    ax.set_yticklabels([r[0] for r in rows], fontsize=8.6)
    ax.set_ylim(len(rows) - 0.45, -1.30)
    ax.set_xlabel("Tm test MAE (°C)")
    _panel_c_tail(ax)


def _panel_c_tail(ax):
    ax.text(0.97, 0.03, f"n = {REP_N}", transform=ax.transAxes, ha="right", va="bottom",
            fontsize=8.4, color=COL["gray"], style="italic")
    ax.legend(handles=[
        Line2D([], [], marker="s", linestyle="none", markerfacecolor=COL["black"],
               markeredgecolor=COL["black"], markersize=7, label="frozen encoder"),
        Line2D([], [], marker="o", linestyle="none", markerfacecolor="white",
               markeredgecolor=COL["black"], markeredgewidth=1.3, markersize=7,
               label="fine-tuned encoder"),
    ], frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.52, 0.92),
        borderaxespad=0.2, handlelength=1.3, columnspacing=1.2, fontsize=8.0)
    polish(ax, "x", boxed=True)
    panel_label(ax, "C")


def fig2_revised(cache: dict, variant: str) -> None:
    """variant 'c-i' keeps panel (c) as ΔMAE; 'c-ii' shows absolute MAE."""
    fig, axes = plt.subplots(1, 3, figsize=(11.0, 3.8),
                             gridspec_kw={"width_ratios": [1.0, 1.0, 1.5]},
                             layout="constrained")
    _fig2_scaling_panels(axes[:2], cache)
    if variant == "c-i":
        _fig2_panel_c_delta(axes[2], cache)
    else:
        _fig2_panel_c_abs(axes[2], cache)
    if variant == "c-i":
        note = ("Shaded band in (a),(b): the Tm-only 95% CI (absolute). Whiskers in (c): "
                "95% CI of the paired difference from each regime's own Tm-only model.")
    else:
        note = ("Shaded bands: the Tm-only 95% CI (absolute). Whiskers in (c) are absolute "
                "95% CIs, so every row carries the same between-protein variance and they "
                "overlap; the contrast between conditions is in (c-i).")
    footnote(fig, note)
    save(fig, f"rev_e1_fig2_revised_{variant}")


# ------------------------------------------------- all-paired variants ----
# Every interval below is the paired ΔMAE interval vs the same regime's Tm-only
# model. The baseline has no interval of its own in this view: paired against
# itself it is identically 0, so it appears only as the zero line.
PAIRED_NOTE = ("All whiskers: 95% CI of the paired difference from the same regime's "
               "Tm-only model (same test-protein indices for both arms). "
               "Tm-only is the zero line by construction.")


def fig3_paired(cache: dict) -> None:
    """Fig. 3 on a ΔMAE axis, paired intervals only."""
    fig, axes = plt.subplots(1, 2, figsize=(10.2, 3.9), sharey=True, layout="constrained")
    src_color = {"FEP": COL["fep"], "MD": COL["mdq"], "ROS": COL["gray"],
                 "FOLDX": COL["gray"], "ROSESM": COL["gray"], "ROSRND": COL["gray"]}
    ypos = np.arange(len(FEATURES), dtype=float)
    lo_all = min(cache["fig3"][(r, k)]["d_lo"] for r in REGIMES for k, _ in FEATURES)
    hi_all = max(cache["fig3"][(r, k)]["d_hi"] for r in REGIMES for k, _ in FEATURES)
    xlim = (lo_all - 0.08, max(hi_all, 0.0) + 0.08)

    for ax, reg in zip(axes, REGIMES):
        b = cache["fig3"][(reg, "baseline")]
        ax.axvline(0.0, color=COL["baseline"], lw=1.1, ls="--", zorder=2)
        ax.text(0.0, -0.85, f" Tm-only = 0\n (MAE {b['mae']:.2f} °C)", ha="left", va="center",
                fontsize=8.0, color=COL["baseline"])
        marker = "s" if reg == "frozen" else "o"
        for i, (key, _label) in enumerate(FEATURES):
            r = cache["fig3"][(reg, key)]
            c = src_color[key]
            ax.errorbar(r["delta"], ypos[i],
                        xerr=np.array([[r["delta"] - r["d_lo"]], [r["d_hi"] - r["delta"]]]),
                        fmt=marker, markerfacecolor=c if reg == "frozen" else "white",
                        markeredgecolor=c, markeredgewidth=1.3, markersize=7.0, ecolor=c,
                        elinewidth=1.5, capsize=3.8, capthick=1.2, zorder=4)
        ax.set_ylim(len(FEATURES) - 0.5, -1.35)
        ax.set_yticks(ypos)
        ax.set_xlim(*xlim)
        ax.set_xlabel(r"$\Delta$MAE vs own Tm-only model (°C)")
        ax.set_title(REG_TITLE[reg], fontsize=11, fontweight="bold", color=COL["black"], pad=16)
        ax.text(0.97, 0.03, f"n = {REP_N}", transform=ax.transAxes, ha="right", va="bottom",
                fontsize=8.3, color=COL["gray"], style="italic")
        polish(ax, "x", boxed=True)

    axes[0].set_yticklabels([lab for _, lab in FEATURES], fontsize=9.3)
    panel_label(axes[0], "A")
    panel_label(axes[1], "B")
    footnote(fig, PAIRED_NOTE + " 396-protein bootstrap, 10,000 resamples.")
    save(fig, "rev_e1_fig3_paired")


def fig2_paired(cache: dict) -> None:
    """Fig. 2 with (a),(b) as ΔMAE vs n and (c) as ΔMAE at n = 320, all paired."""
    fig, axes = plt.subplots(1, 3, figsize=(11.0, 3.8),
                             gridspec_kw={"width_ratios": [1.0, 1.0, 1.5]},
                             layout="constrained")
    colors = {"scan_pool": COL["design"], "hetero": COL["gray"]}
    nudge = {"scan_pool": 0.955, "hetero": 1.047}     # keep the two designs' whiskers apart
    keys = [(r, s, n) for r in REGIMES for s, _ in DESIGNS for n in NS]
    ylo = min(cache["fig2"][k]["d_lo"] for k in keys) - 0.06
    yhi = max(max(cache["fig2"][k]["d_hi"] for k in keys), 0.0) + 0.06

    for ax, reg in zip(axes[:2], REGIMES):
        b = cache["fig2"][(reg, "baseline")]
        ax.axhline(0.0, color=COL["baseline"], lw=1.1, ls="--", zorder=2)
        ax.text(0.97, 0.97, f"Tm-only = 0 (MAE {b['mae']:.2f} °C)", transform=ax.transAxes,
                ha="right", va="top", fontsize=7.8, color=COL["baseline"])
        marker = "s" if reg == "frozen" else "o"
        for stem, label in DESIGNS:
            c = colors[stem]
            x = np.array(NS, float) * nudge[stem]
            pts = [cache["fig2"][(reg, stem, n)] for n in NS]
            y = np.array([p["delta"] for p in pts])
            err = np.array([[p["delta"] - p["d_lo"] for p in pts],
                            [p["d_hi"] - p["delta"] for p in pts]])
            ax.errorbar(x, y, yerr=err, marker=marker, linestyle="-", color=c,
                        markerfacecolor=c if reg == "frozen" else "white",
                        markeredgecolor="white" if reg == "frozen" else c,
                        markeredgewidth=0.8 if reg == "frozen" else 1.3,
                        markersize=6.8, elinewidth=1.2, capsize=2.8, capthick=1.0,
                        label=label, zorder=3)
        ax.set_xscale("log", base=2)
        ax.set_xlim(16, 560)
        ax.set_xticks(NS, [str(n) for n in NS])
        ax.minorticks_off()
        ax.set_xlabel("Auxiliary labels per model, n")
        ax.set_ylim(ylo, yhi)
        ax.set_title(REG_TITLE[reg], fontsize=9.8, fontweight="bold", color=COL["black"], pad=4)
        polish(ax, "both", boxed=True)
    axes[0].set_ylabel(r"$\Delta$MAE vs own Tm-only model (°C)")
    axes[1].tick_params(labelleft=False)
    axes[0].legend(frameon=False, loc="lower left", fontsize=7.8, handlelength=1.6)
    panel_label(axes[0], "A")
    panel_label(axes[1], "B")
    _fig2_panel_c_delta(axes[2], cache)
    footnote(fig, PAIRED_NOTE + " Two-way (subset × protein) bootstrap, 10,000 resamples.")
    save(fig, "rev_e1_fig2_paired")


def save(fig, stem: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"{stem}.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, stem + '.pdf'), REPO)} (+svg, +png)")


# ---------------------------------------------------------------- tables ----
FIELDS = ["figure", "encoder", "condition", "n", "mae", "abs_ci_lo", "abs_ci_hi",
          "delta_mae", "delta_ci_lo", "delta_ci_hi", "verdict", "ci_method"]


def fmt(v, nd=3) -> str:
    return f"{v:.{nd}f}" if isinstance(v, float) else str(v)


def write_tables(rows: list[dict], provenance: dict) -> None:
    os.makedirs(OUT, exist_ok=True)

    csv_path = os.path.join(OUT, "mae_ci_table.csv")
    with open(csv_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: fmt(r[k], 4) if isinstance(r[k], float) else r[k] for k in FIELDS})

    md_path = os.path.join(OUT, "mae_ci_table.md")
    with open(md_path, "w") as fh:
        fh.write("# E1: Tm-only baseline uncertainty, all conditions\n\n")
        fh.write("Absolute MAE with its own 95% CI, and the paired ΔMAE vs the Tm-only\n"
                 "baseline of the same encoder regime. Both intervals are 10,000-resample\n"
                 "bootstraps at the 2.5/97.5 percentiles. The absolute interval resamples\n"
                 "test proteins (and, for Fig. 2, subset draws as well); the paired interval\n"
                 "applies the same protein indices to both arms, so the between-protein\n"
                 "variance the two conditions share cancels. The absolute interval is about\n"
                 "1.05 °C wide for every condition including the baseline, which is why the\n"
                 "paired contrast is the test the comparison rests on.\n\n")
        fh.write("No training was run: these are the per-sequence absolute errors already\n"
                 "stored in the tracked result files.\n\n")
        for fig_name in ("Fig. 3", "Fig. 2"):
            fh.write(f"## {fig_name}\n\n")
            fh.write("| encoder | condition | n | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | |\n")
            fh.write("|---|---|---:|---:|---|---:|---|---|\n")
            for r in rows:
                if r["figure"] != fig_name:
                    continue
                dm = f"{r['delta_mae']:+.3f}" if isinstance(r["delta_mae"], float) else "—"
                dci = (f"[{r['delta_ci_lo']:+.3f}, {r['delta_ci_hi']:+.3f}]"
                       if isinstance(r["delta_ci_lo"], float) else "—")
                fh.write(f"| {r['encoder']} | {r['condition']} | {r['n']} | "
                         f"{r['mae']:.3f} | [{r['abs_ci_lo']:.3f}, {r['abs_ci_hi']:.3f}] | "
                         f"{dm} | {dci} | {r['verdict']} |\n")
            fh.write("\n")
        fh.write("## Provenance\n\n")
        for k, v in provenance.items():
            fh.write(f"- **{k}**: {v}\n")

    print(f"  wrote {os.path.relpath(csv_path, REPO)}")
    print(f"  wrote {os.path.relpath(md_path, REPO)}")


def write_source_data(rows: list[dict], provenance: dict) -> None:
    """The plotted values, one row per marker, paired with the figures."""
    path = os.path.join(OUT, "figure_source_data.csv")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure_file", "panel", "encoder", "condition", "n",
                    "x_or_y_value", "ci_lo", "ci_hi", "interval_kind"])
        for r in rows:                       # all-paired variants: ΔMAE markers only
            if not isinstance(r["delta_mae"], float):
                continue
            panel_ab = "A" if r["encoder"] == "frozen" else "B"
            if r["figure"] == "Fig. 3":
                targets = [("rev_e1_fig3_paired", panel_ab)]
            else:
                targets = [("rev_e1_fig2_paired", panel_ab)]
                if r["n"] == REP_N:
                    targets.append(("rev_e1_fig2_paired", "C"))
            for files, panel in targets:
                w.writerow([files, panel, r["encoder"], r["condition"], r["n"],
                            fmt(r["delta_mae"], 4), fmt(r["delta_ci_lo"], 4),
                            fmt(r["delta_ci_hi"], 4), "paired delta"])
        for r in rows:
            if r["figure"] == "Fig. 3":
                files, panel = "rev_e1_fig3_revised", "A" if r["encoder"] == "frozen" else "B"
                if r["verdict"] == "reference":
                    w.writerow([files, panel, r["encoder"], r["condition"], r["n"],
                                fmt(r["mae"], 4), fmt(r["abs_ci_lo"], 4),
                                fmt(r["abs_ci_hi"], 4), "absolute (band)"])
                else:
                    w.writerow([files, panel, r["encoder"], r["condition"], r["n"],
                                fmt(r["mae"], 4), fmt(r["mae"] + r["delta_ci_lo"] - r["delta_mae"], 4),
                                fmt(r["mae"] + r["delta_ci_hi"] - r["delta_mae"], 4),
                                "paired delta, drawn around the absolute MAE"])
            else:
                for files, panel, kind in (
                        ("rev_e1_fig2_revised_c-i", "A" if r["encoder"] == "frozen" else "B", "absolute"),
                        ("rev_e1_fig2_revised_c-ii", "A" if r["encoder"] == "frozen" else "B", "absolute")):
                    w.writerow([files, panel, r["encoder"], r["condition"], r["n"],
                                fmt(r["mae"], 4), fmt(r["abs_ci_lo"], 4),
                                fmt(r["abs_ci_hi"], 4), kind])
                if r["n"] == REP_N or r["verdict"] == "reference":
                    if isinstance(r["delta_mae"], float):
                        w.writerow(["rev_e1_fig2_revised_c-i", "C", r["encoder"], r["condition"],
                                    r["n"], fmt(r["delta_mae"], 4), fmt(r["delta_ci_lo"], 4),
                                    fmt(r["delta_ci_hi"], 4), "paired delta"])
                    w.writerow(["rev_e1_fig2_revised_c-ii", "C", r["encoder"], r["condition"],
                                r["n"], fmt(r["mae"], 4), fmt(r["abs_ci_lo"], 4),
                                fmt(r["abs_ci_hi"], 4), "absolute"])
    print(f"  wrote {os.path.relpath(path, REPO)}")

    meta = os.path.join(OUT, "summary.json")
    json.dump(provenance, open(meta, "w"), indent=2)
    print(f"  wrote {os.path.relpath(meta, REPO)}")


# ------------------------------------------------------------------ main ----
def main() -> None:
    fig2_exps = [f"design_tmonly_{r}" for r in REGIMES]
    fig2_exps += [f"design_aligned_{s}_{r}" for s, _ in DESIGNS for r in REGIMES]
    pool_note = check_fig2_pool(fig2_exps)
    print(f"Fig. 2 label pool: {pool_note}")

    print("Bootstrapping (10,000 resamples per interval; this takes a minute)...")
    rows, cache = collect()

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    provenance = {
        "experiment": "E1 (reviewer 1 (iv), second item): baseline uncertainty",
        "git_commit": commit,
        "training_run": "none; re-reads tracked per-sequence absolute errors",
        "bootstrap": f"{N_BOOT} resamples, percentiles {PCT[0]}/{PCT[1]}",
        "seeds": SEEDS,
        "fig3_inputs": [f"results/n24_tm_{r}_shared/scaling.json" for r in REGIMES] +
                       [f"results/fig3_{k}_{r}/scaling.json" for k, _ in FEATURES for r in REGIMES],
        "fig2_inputs": [f"results/{e}/design.json" for e in fig2_exps],
        "fig2_pool_check": pool_note,
        "evaluation_split": "data/nbbench/test.csv, 396 held-out examples",
        "encoder_regimes": "frozen and fine-tuned reported separately",
    }

    print("Rendering...")
    configure_style()
    fig3_revised(cache)
    fig2_revised(cache, "c-i")
    fig2_revised(cache, "c-ii")
    fig3_paired(cache)
    fig2_paired(cache)
    write_tables(rows, provenance)
    write_source_data(rows, provenance)

    print("\nBaseline absolute MAE and its 95% CI:")
    for fig_name, key in (("Fig. 3", "fig3"), ("Fig. 2", "fig2")):
        for reg in REGIMES:
            b = cache[key][(reg, "baseline")]
            print(f"  {fig_name} {reg:6} Tm-only  MAE {b['mae']:.3f}  "
                  f"95% CI [{b['abs_lo']:.3f}, {b['abs_hi']:.3f}]  "
                  f"width {b['abs_hi'] - b['abs_lo']:.3f}")
    widths = [r["delta_ci_hi"] - r["delta_ci_lo"] for r in rows
              if isinstance(r["delta_ci_lo"], float)]
    print(f"  paired ΔMAE CI widths: {min(widths):.3f}–{max(widths):.3f} °C "
          f"(vs ~1.05 °C absolute) — the shared between-protein variance cancels")


if __name__ == "__main__":
    main()
