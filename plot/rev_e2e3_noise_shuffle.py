#!/usr/bin/env python3
"""E2 (label noise) and E3 (label shuffle): how much of the FEP gain is the labels?

E2 answers reviewer 1 (iv), third item -- how calculation error propagates into Tm
accuracy -- by adding Gaussian noise of known size to the raw FEP ddG and watching
the Tm MAE. E3 answers reviewer 1 (vi) and reviewer 2's third point -- whether the
auxiliary task is just regularisation -- by destroying the sequence-to-label
pairing while keeping each structure's label distribution intact.

They share a figure (the forest plot) because they are the same axis: E3 is the
noise limit, where the labels retain their distribution but carry no information.

One encoder regime per run, chosen with --encoder-mode (default frozen; CLAUDE.md
requires the two to be reported separately). <reg> below is frozen or hot. All
conditions use n = 320 per structure, 24-model ensembles, and FEP's selected
hyperparameters for that regime:

  results/n24_tm_<reg>_shared/scaling.json          Tm-only reference
  results/fig3_FEP_<reg>/scaling.json               sigma = 0 (the tracked FEP run)
  results/rev_e2_fep_sigma<S>_s<k>_<reg>/           sigma in 1,2,3,5,10 x 3 seeds
  results/rev_e3_fep_shuffle_s<k>_<reg>/            3 shuffle seeds
  results/rev_e3_tmonly_fephp_<reg>/                Tm-only at FEP's settings (control)
  data/source_labels/rev_e2e3/                      the noisy/shuffled label tables
  data/source_labels/fep, fig3_matched              raw ddG for the label statistics

Outputs in results/rev_e2e3_noise_shuffle/, frozen under the stems below and hot
under the same stems with _hot appended, so neither regime overwrites the other:

  rev_e2_fig_r2a        MAE vs sigma, with the shuffle control as the noise limit
  rev_e2e3_fig_r2b      forest plot, dMAE vs Tm-only for every sigma and shuffle
  rev_e3_fig_r3b        bootstrap distribution of FEP minus shuffle, per seed
  table_r2.{csv,md}     label statistics: ddG SD, sigma in SD, correlations
  results_table.{csv,md}  MAE and both CIs for every condition, plus the
                        three-step decomposition (settings / auxiliary task
                        present / label content) built on the control run
  figure_source_data.csv, summary.json

Bootstrap: 10,000 resamples, 2.5/97.5 percentiles, over the 396 test proteins,
paired (same indices for both arms) wherever a difference is reported -- the E1
finding applies here too, the absolute interval is ~1.05 degrees C for everything
because the between-protein variance is shared.

Seed replicates are ensembled by pooling, not averaged away: each seed's own MAE
is plotted so the seed spread is visible.

  uv run python plot/rev_e2e3_noise_shuffle.py
  uv run python plot/rev_e2e3_noise_shuffle.py --encoder-mode hot
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys

import numpy as np
from scipy.stats import pearsonr, spearmanr
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
from make_outline_figures import configure_style, COL, polish, panel_label  # noqa: E402

OUT = os.path.join(REPO, "results", "rev_e2e3_noise_shuffle")

N_TEST = 396
REP_N = 320
N_BOOT = 10_000
PCT = (2.5, 97.5)
SEED = 42
SIGMAS = (1, 2, 3, 5, 10)
N_SEEDS = 3

# Encoder regime, set by --encoder-mode. CLAUDE.md requires the two regimes to be
# reported separately, so each writes its own files: frozen keeps the original
# stems, hot appends _hot.
REG = "frozen"
SUFFIX = ""
REGIME_LABEL = {"frozen": "frozen", "hot": "fine-tuned (hot)"}

BASELINE = f"n24_tm_{REG}_shared"
FEP0 = f"fig3_FEP_{REG}"
# Tm-only retrained under FEP's hyperparameters (REVISE.md option B, 2026-11-10).
# Needed because hot selects three settings differently between the two arms, so
# "shuffle vs Tm-only" would otherwise confound the auxiliary task with its
# regularisation. Added to frozen too, where only weight decay differs. This is a
# control, NOT a replacement for the manuscript baseline.
TMONLY_FEPHP = f"rev_e3_tmonly_fephp_{REG}"
SCAFFOLDS = {"1mel": "1MEL", "4idl": "4IDL"}


def set_regime(reg: str) -> None:
    """Point every input and output name at one encoder regime."""
    global REG, SUFFIX, BASELINE, FEP0, TMONLY_FEPHP
    REG = reg
    SUFFIX = "" if reg == "frozen" else f"_{reg}"
    BASELINE = f"n24_tm_{REG}_shared"
    FEP0 = f"fig3_FEP_{REG}"
    TMONLY_FEPHP = f"rev_e3_tmonly_fephp_{REG}"

# Where sigma = 0 sits on a log sigma axis. Drawn at this value and relabelled, with
# an axis break, because 0 has no place on a log scale and dropping it would remove
# the only condition the whole series is measured against.
SIGMA0_X = 0.45
SHUFFLE_X = 22.0


# ---------------------------------------------------------------- inputs ----
def abs_errors(exp: str, n: int | None = REP_N) -> np.ndarray:
    path = os.path.join(REPO, "results", exp, "scaling.json")
    if not os.path.exists(path):
        raise SystemExit(f"missing {os.path.relpath(path, REPO)} -- "
                         f"run scripts/run_rev_e2e3.py first")
    d = json.load(open(path))
    if n is None:
        assert len(d["scaling"]) == 1, f"{exp}: expected one Tm-only point"
        p = d["scaling"][0]
    else:
        cand = [x for x in d["scaling"] if int(x["n"]) == n]
        assert len(cand) == 1, f"{exp}: expected exactly one n={n} point"
        p = cand[0]
    e = np.asarray(p["abs_errors"], float)
    assert e.shape == (N_TEST,), f"{exp}: {e.shape} errors (expect {N_TEST})"
    assert d["resolved_encoder_mode"] == REG, f"{exp}: encoder is not {REG}"
    return e


def check_settings_match() -> dict:
    """Every condition must carry FEP's hyperparameters, or the series is not a
    noise series. Checked rather than trusted, since a stray override would look
    exactly like a label effect."""
    want_keys = ("learning_rate", "encoder_lr", "weight_decay", "dropout_rate", "model_arch",
                 "ddg_head_mode", "num_train_epochs", "batch_size",
                 "early_stopping_patience", "mtl_weight_mode")
    ref = json.load(open(os.path.join(REPO, "results", FEP0, "scaling.json")))
    want = {k: ref["hparams"][k] for k in want_keys}
    for exp in exp_names():
        h = json.load(open(os.path.join(REPO, "results", exp, "scaling.json")))
        got = {k: h["hparams"][k] for k in want_keys}
        assert got == want, (f"{exp} does not use FEP's settings:\n"
                             f"  expected {want}\n  got      {got}")
        assert int(h["args"]["n_runs"]) == int(ref["args"]["n_runs"]), \
            f"{exp}: ensemble size differs from {FEP0}"
    return want


def exp_names() -> list[str]:
    out = [f"rev_e2_fep_sigma{s}_s{k}_{REG}" for s in SIGMAS for k in range(1, N_SEEDS + 1)]
    out += [f"rev_e3_fep_shuffle_s{k}_{REG}" for k in range(1, N_SEEDS + 1)]
    out += [TMONLY_FEPHP]
    return out


# ------------------------------------------------------------ bootstraps ----
def boot_abs(err: np.ndarray, seed: int = SEED):
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(err), (N_BOOT, len(err)))
    b = err[idx].mean(1)
    return float(err.mean()), *(float(x) for x in np.percentile(b, PCT))


def boot_paired(cand: np.ndarray, ref: np.ndarray, seed: int = SEED):
    d = cand - ref
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), (N_BOOT, len(d)))
    b = d[idx].mean(1)
    return float(d.mean()), *(float(x) for x in np.percentile(b, PCT)), b


# ------------------------------------------------- label-side statistics ----
def read_labels(rel: str) -> dict[str, float]:
    with open(os.path.join(REPO, rel), encoding="utf-8-sig") as fh:
        return {r["seq"]: float(r["ddg_scaled01"]) for r in csv.DictReader(fh)}


def read_raw_ddg(rel: str) -> dict[str, float]:
    with open(os.path.join(REPO, rel), encoding="utf-8-sig") as fh:
        return {r["seq"]: float(r["ddg"]) for r in csv.DictReader(fh)}


def label_statistics() -> list[dict]:
    """Table R2: how big each sigma is in SD, and how far it degrades the labels.

    Correlations are computed on the trained label column (ddg_scaled01) over the
    Fig. 3 variant set, so they describe what the model actually saw. The
    FEP-vs-Rosetta and FEP-vs-FoldX rows use the same variant set, which is what
    makes 'the sigma at which FEP falls to Rosetta's correlation' a fair question.
    """
    rows = []
    for sc, name in SCAFFOLDS.items():
        full_raw = read_raw_ddg(f"data/source_labels/fep/"
                                f"{'fep1mel_435' if sc == '1mel' else 'fep4idl_409'}_processed.csv")
        clean = read_labels(f"data/source_labels/fig3_matched/FEP_{sc}.csv")
        seqs = list(clean)
        # SD over the FULL table: that is the population the noise was added to and
        # the transform was fit on, and the figure REVISE.md and MANIFEST_rev.tsv quote.
        sd = float(np.std(list(full_raw.values()), ddof=1))
        y0 = np.array([clean[s] for s in seqs])

        others = {}
        for key, label in (("ROS", "Rosetta"), ("FOLDX", "FoldX"), ("MD", "MD Q")):
            o = read_labels(f"data/source_labels/fig3_matched/{key}_{sc}.csv")
            v = np.array([o[s] for s in seqs])
            others[label] = (float(pearsonr(y0, v)[0]), float(spearmanr(y0, v).statistic))

        for sigma in SIGMAS:
            pe, sp = [], []
            for k in range(1, N_SEEDS + 1):
                noisy = read_labels(f"data/source_labels/rev_e2e3/"
                                    f"REV_FEP_SIG{sigma}_S{k}_{sc}.csv")
                v = np.array([noisy[s] for s in seqs])
                pe.append(float(pearsonr(y0, v)[0]))
                sp.append(float(spearmanr(y0, v).statistic))
            rows.append({"structure": name, "condition": f"sigma = {sigma} kcal/mol",
                         "ddg_sd": sd, "sigma_in_sd": sigma / sd,
                         "pearson_vs_clean_fep": float(np.mean(pe)),
                         "pearson_sd_over_seeds": float(np.std(pe, ddof=1)),
                         "spearman_vs_clean_fep": float(np.mean(sp)),
                         "n_variants": len(seqs)})
        for k in range(1, N_SEEDS + 1):
            shuf = read_labels(f"data/source_labels/rev_e2e3/REV_FEP_SHUF_S{k}_{sc}.csv")
            v = np.array([shuf[s] for s in seqs])
            rows.append({"structure": name, "condition": f"shuffled (seed {k})",
                         "ddg_sd": sd, "sigma_in_sd": float("nan"),
                         "pearson_vs_clean_fep": float(pearsonr(y0, v)[0]),
                         "pearson_sd_over_seeds": float("nan"),
                         "spearman_vs_clean_fep": float(spearmanr(y0, v).statistic),
                         "n_variants": len(seqs)})
        for label, (pe1, sp1) in others.items():
            rows.append({"structure": name, "condition": f"{label} ddG (reference)",
                         "ddg_sd": sd, "sigma_in_sd": float("nan"),
                         "pearson_vs_clean_fep": pe1, "pearson_sd_over_seeds": float("nan"),
                         "spearman_vs_clean_fep": sp1, "n_variants": len(seqs)})
    return rows


# ---------------------------------------------------------------- collect ----
def collect() -> dict:
    base = abs_errors(BASELINE, None)
    data = {"baseline": {"err": base, "abs": boot_abs(base)}}

    # Option-B control: Tm-only, no auxiliary task, trained under FEP's settings.
    tmfep = abs_errors(TMONLY_FEPHP, None)
    dm, lo, hi, _ = boot_paired(tmfep, base)
    data["tmonly_fephp"] = {"err": tmfep, "mae": float(tmfep.mean()),
                            "abs": boot_abs(tmfep), "delta": dm, "d_lo": lo, "d_hi": hi,
                            "verdict": "helps" if hi < 0 else "hurts" if lo > 0 else "ns"}

    conds = [("sigma0", 0, [FEP0])]
    conds += [(f"sigma{s}", s, [f"rev_e2_fep_sigma{s}_s{k}_{REG}" for k in range(1, N_SEEDS + 1)])
              for s in SIGMAS]
    conds += [("shuffle", None, [f"rev_e3_fep_shuffle_s{k}_{REG}" for k in range(1, N_SEEDS + 1)])]

    data["conditions"] = {}
    for name, sigma, exps in conds:
        per_seed = [abs_errors(e) for e in exps]
        pooled = np.mean(per_seed, axis=0)          # mean error across seed replicates
        dm, lo, hi, _ = boot_paired(pooled, base)
        entry = {"sigma": sigma, "exps": exps,
                 "per_seed_mae": [float(e.mean()) for e in per_seed],
                 "per_seed_err": per_seed,
                 "pooled_err": pooled,
                 "mae": float(pooled.mean()), "abs": boot_abs(pooled),
                 "delta": dm, "d_lo": lo, "d_hi": hi,
                 "verdict": "helps" if hi < 0 else "hurts" if lo > 0 else "ns"}
        data["conditions"][name] = entry

    # E3's decisive contrast: FEP's own labels against the same labels unpaired.
    fep0 = data["conditions"]["sigma0"]["pooled_err"]
    data["fep_vs_shuffle"] = {}
    for k in range(1, N_SEEDS + 1):
        sh = abs_errors(f"rev_e3_fep_shuffle_s{k}_{REG}")
        dm, lo, hi, boot = boot_paired(fep0, sh)
        data["fep_vs_shuffle"][k] = {"delta": dm, "lo": lo, "hi": hi, "boot": boot,
                                     "verdict": "FEP better" if hi < 0 else
                                                "shuffle better" if lo > 0 else "ns"}
    dm, lo, hi, boot = boot_paired(fep0, data["conditions"]["shuffle"]["pooled_err"])
    data["fep_vs_shuffle"]["pooled"] = {"delta": dm, "lo": lo, "hi": hi, "boot": boot,
                                        "verdict": "FEP better" if hi < 0 else
                                                   "shuffle better" if lo > 0 else "ns"}

    # Three-step decomposition of the whole FEP gain, each step a paired contrast
    # against the step before it: settings, then having any auxiliary task at all,
    # then what the labels actually say. The steps sum to the total by construction.
    shuf = data["conditions"]["shuffle"]["pooled_err"]
    steps = [("settings (Tm-only at FEP's hyperparameters − Tm-only)", tmfep, base),
             ("auxiliary task present (shuffled labels − Tm-only at FEP's HP)", shuf, tmfep),
             ("label content (FEP − shuffled labels)", fep0, shuf),
             ("total (FEP − Tm-only)", fep0, base)]
    data["decomposition"] = []
    for label, cand, ref in steps:
        dm, lo, hi, _ = boot_paired(cand, ref)
        data["decomposition"].append({"step": label, "delta": dm, "d_lo": lo, "d_hi": hi,
                                      "verdict": "helps" if hi < 0 else
                                                 "hurts" if lo > 0 else "ns"})
    return data


# ---------------------------------------------------------------- figures ----
def outpath(name: str) -> str:
    """results/rev_e2e3_noise_shuffle/<base><regime suffix><ext>."""
    base, ext = os.path.splitext(name)
    return os.path.join(OUT, f"{base}{SUFFIX}{ext}")


def save(fig, stem: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(outpath(f"{stem}.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(outpath(stem + '.pdf'), REPO)} (+svg, +png)")


def fig_r2a(data: dict, stats: list[dict]) -> None:
    """MAE against sigma, with sigma = 0 and the shuffle control at the two ends."""
    fig, ax = plt.subplots(figsize=(7.4, 4.3), layout="constrained")
    base = data["baseline"]
    ros = json.load(open(os.path.join(REPO, "results", f"fig3_ROS_{REG}", "scaling.json")))
    ros_mae = [p["mae"] for p in ros["scaling"] if int(p["n"]) == REP_N][0]
    ax.axhline(base["abs"][0], color=COL["baseline"], lw=1.1, ls="--", zorder=2)
    ax.axhline(ros_mae, color=COL["rosetta"], lw=1.1, ls=":", zorder=2)
    # The two reference lines are close together (frozen) or in the opposite order
    # (hot, where Rosetta is worse than Tm-only), so each label sits on the outside.
    base_va = "bottom" if base["abs"][0] >= ros_mae else "top"
    ax.text(0.015, base["abs"][0], "Tm-only", transform=ax.get_yaxis_transform(),
            ha="left", va=base_va, fontsize=8.2, color=COL["baseline"])
    ax.text(0.015, ros_mae, "Rosetta", transform=ax.get_yaxis_transform(),
            ha="left", va="top" if base_va == "bottom" else "bottom",
            fontsize=8.2, color=COL["rosetta"])

    xs = [SIGMA0_X] + list(SIGMAS)
    keys = ["sigma0"] + [f"sigma{s}" for s in SIGMAS]
    ys = [data["conditions"][k]["mae"] for k in keys]
    lo = [data["conditions"][k]["mae"] - (data["conditions"][k]["delta"] - data["conditions"][k]["d_lo"])
          for k in keys]
    hi = [data["conditions"][k]["mae"] + (data["conditions"][k]["d_hi"] - data["conditions"][k]["delta"])
          for k in keys]
    ax.plot(xs, ys, "-", color=COL["fep"], lw=1.6, zorder=3)
    ax.errorbar(xs, ys, yerr=[np.array(ys) - np.array(lo), np.array(hi) - np.array(ys)],
                fmt="s", color=COL["fep"], markersize=7, markeredgecolor="white",
                markeredgewidth=0.8, elinewidth=1.5, capsize=3.6, capthick=1.2, zorder=4)
    for x, k in zip(xs, keys):
        for m in data["conditions"][k]["per_seed_mae"]:
            ax.plot([x], [m], marker="_", color=COL["fep"], alpha=0.45, markersize=9, zorder=3)

    sh = data["conditions"]["shuffle"]
    sh_lo = sh["mae"] - (sh["delta"] - sh["d_lo"])
    sh_hi = sh["mae"] + (sh["d_hi"] - sh["delta"])
    ax.errorbar([SHUFFLE_X], [sh["mae"]], yerr=[[sh["mae"] - sh_lo], [sh_hi - sh["mae"]]],
                fmt="D", color=COL["mdq"], markersize=7, markeredgecolor="white",
                markeredgewidth=0.8, elinewidth=1.5, capsize=3.6, capthick=1.2, zorder=4)
    for m in sh["per_seed_mae"]:
        ax.plot([SHUFFLE_X], [m], marker="_", color=COL["mdq"], alpha=0.45, markersize=9, zorder=3)

    # The ddG SD is where noise starts to dominate the signal, so it is marked.
    for sc, name in SCAFFOLDS.items():
        sd = next(r["ddg_sd"] for r in stats if r["structure"] == name)
        ax.axvline(sd, color=COL["gray"], lw=0.8, ls="-.", alpha=0.6, zorder=1)
        ax.text(sd, 0.015, f" SD({name})", transform=ax.get_xaxis_transform(),
                ha="left", va="bottom", fontsize=7.4, color=COL["gray"], rotation=90)

    ax.set_xscale("log")
    ax.set_xlim(0.33, 32)
    ticks = [SIGMA0_X] + list(SIGMAS) + [SHUFFLE_X]
    ax.set_xticks(ticks, ["0"] + [str(s) for s in SIGMAS] + ["shuffled"])
    ax.tick_params(axis="x", labelsize=8.8)
    # Axis break: neither end is a point on the sigma scale.
    for xb in (0.72, 14.5):
        ax.axvline(xb, color="white", lw=3.0, zorder=5)
        ax.plot([xb], [0], marker="|", color=COL["gray"], markersize=7,
                transform=ax.get_xaxis_transform(), clip_on=False, zorder=6)
    ax.set_xlabel("Gaussian noise added to the raw FEP ΔΔG, σ (kcal/mol)")
    ax.set_ylabel("Tm test MAE (°C)")
    polish(ax, "y", boxed=True)
    ax.legend(handles=[
        Line2D([], [], marker="s", color=COL["fep"], lw=1.6, markeredgecolor="white",
               markersize=7, label="FEP labels + noise (3 seeds pooled)"),
        Line2D([], [], marker="D", color=COL["mdq"], lw=0, markeredgecolor="white",
               markersize=7, label="shuffled pairing (noise limit)"),
        Line2D([], [], marker="_", color=COL["gray"], lw=0, markersize=9,
               label="individual seed"),
    ], frameon=False, loc="lower right", fontsize=8.2, handlelength=1.8)
    fig.text(0.5, -0.04,
             "Whiskers are the 95% CI of the paired difference from Tm-only. "
             "σ = 0 and the shuffle control are off the σ scale (axis breaks).",
             ha="center", va="top", fontsize=7.8, color=COL["gray"])
    save(fig, "rev_e2_fig_r2a")


def fig_r3a(data: dict) -> None:
    """Fig. 3(a), frozen panel, with the shuffle control added as one row.

    Same layout as the tracked forest: marker at the absolute MAE, whiskers the
    paired CI against Tm-only, dashed Tm-only line. The shuffle row sits directly
    under FEP so the two read as a pair."""
    base = data["baseline"]["err"]
    rows = [("FEP ΔΔG", "FEP", COL["fep"]),
            ("FEP ΔΔG, pairing shuffled", None, COL["mdq"]),
            ("MD native-contact Q", "MD", COL["mdq"]),
            ("Rosetta ΔΔG", "ROS", COL["gray"]),
            ("FoldX ΔΔG", "FOLDX", COL["gray"]),
            ("Rosetta ΔΔG (ESM variants)", "ROSESM", COL["gray"]),
            ("Rosetta ΔΔG (random variants)", "ROSRND", COL["gray"])]
    fig, ax = plt.subplots(figsize=(6.4, 3.9), layout="constrained")
    bm = float(base.mean())
    ax.axvline(bm, color=COL["baseline"], lw=1.1, ls="--", zorder=1)
    ax.text(bm, 0.995, "Tm-only", transform=ax.get_xaxis_transform(),
            ha="center", va="bottom", fontsize=8.0, color=COL["baseline"])
    for y, (label, key, c) in enumerate(rows):
        if key is None:
            e = data["conditions"]["shuffle"]
            mae, dm, lo, hi, marker, face = e["mae"], e["delta"], e["d_lo"], e["d_hi"], "D", c
        else:
            err = abs_errors(f"fig3_{key}_{REG}")
            dm, lo, hi, _ = boot_paired(err, base)
            mae, marker, face = float(err.mean()), "s", c
        ax.errorbar(mae, y, xerr=np.array([[dm - lo], [hi - dm]]), fmt=marker,
                    markerfacecolor=face, markeredgecolor=c, markeredgewidth=1.3,
                    markersize=7.0, ecolor=c, elinewidth=1.5, capsize=3.8, capthick=1.2,
                    zorder=4)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in rows], fontsize=9.0)
    ax.set_ylim(len(rows) - 0.5, -1.0)
    ax.set_xlim(bm - 0.62, bm + 0.45)
    ax.set_xlabel("Tm test MAE (°C)")
    ax.set_title(f"{REGIME_LABEL[REG].capitalize()} encoder", fontsize=11,
                 fontweight="bold", color=COL["black"], pad=14)
    ax.text(0.97, 0.03, f"n = {REP_N}", transform=ax.transAxes, ha="right", va="bottom",
            fontsize=8.3, color=COL["gray"], style="italic")
    polish(ax, "x", boxed=True)
    fig.text(0.5, -0.04,
             "Whiskers: 95% CI of the paired difference from Tm-only. "
             "The shuffled row pools 3 shuffle seeds; the others are the tracked Fig. 3 runs.",
             ha="center", va="top", fontsize=7.6, color=COL["gray"])
    save(fig, "rev_e3_fig_r3a")


def fig_r2b(data: dict) -> None:
    """Forest plot shared by E2 and E3: every condition against Tm-only."""
    rows = [("Tm-only at FEP's settings (control)", "tmonly_fephp", COL["gray"])]
    rows += [("σ = 0 (FEP, tracked)", "sigma0", COL["fep"])]
    rows += [(f"σ = {s} kcal/mol", f"sigma{s}", COL["fep"]) for s in SIGMAS]
    rows += [("shuffled pairing", "shuffle", COL["mdq"])]

    fig, ax = plt.subplots(figsize=(7.2, 4.1), layout="constrained")
    ax.axvline(0.0, color=COL["baseline"], ls="--", lw=1.0, zorder=1)
    y = np.arange(len(rows), dtype=float)
    for yi, (label, key, c) in zip(y, rows):
        e = data["tmonly_fephp"] if key == "tmonly_fephp" else data["conditions"][key]
        ax.errorbar(e["delta"], yi,
                    xerr=np.array([[e["delta"] - e["d_lo"]], [e["d_hi"] - e["delta"]]]),
                    fmt="o" if key == "tmonly_fephp" else "s", color=c, markersize=7,
                    markeredgecolor="white",
                    markeredgewidth=0.8, elinewidth=1.5, capsize=3.6, capthick=1.2, zorder=3)
        ax.text(1.0, yi, f"  {e['verdict']}", transform=ax.get_yaxis_transform(),
                ha="left", va="center", fontsize=8.0,
                color=COL["black"] if e["verdict"] != "ns" else COL["gray"])
    # Separators: the control is not a noise level, and the shuffle is not a sigma.
    for yb in (0.5, len(SIGMAS) + 1.5):
        ax.axhline(yb, color="white", lw=2.0, zorder=1)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=9.0)
    ax.set_ylim(len(rows) - 0.4, -0.7)
    ax.set_xlabel(r"$\Delta$MAE vs Tm-only (°C)")
    polish(ax, "x", boxed=True)
    fig.text(0.5, -0.05,
             f"n = {REP_N} per structure, {REGIME_LABEL[REG]} encoder, 24 models. "
             "Noise and shuffle rows pool their 3 seeds.\n"
             "95% CI of the paired difference from the Tm-only model at its own "
             "selected settings.\nThe control row is Tm-only retrained under FEP's "
             "settings with no auxiliary task: it separates\nthe effect of those "
             "settings from the effect of the labels.",
             ha="center", va="top", fontsize=7.8, color=COL["gray"])
    save(fig, "rev_e2e3_fig_r2b")


def fig_r3b(data: dict) -> None:
    """E3 supplementary: the FEP-minus-shuffle bootstrap, one seed per panel."""
    fig, axes = plt.subplots(1, N_SEEDS + 1, figsize=(11.0, 2.9), sharey=True,
                             layout="constrained")
    keys = list(range(1, N_SEEDS + 1)) + ["pooled"]
    for ax, k, letter in zip(axes, keys, "ABCD"):
        e = data["fep_vs_shuffle"][k]
        ax.hist(e["boot"], bins=60, color=COL["fep"], alpha=0.75, edgecolor="none")
        ax.axvline(0.0, color=COL["baseline"], ls="--", lw=1.0)
        for v in (e["lo"], e["hi"]):
            ax.axvline(v, color=COL["black"], ls=":", lw=0.9)
        ax.set_title("3 seeds pooled" if k == "pooled" else f"shuffle seed {k}",
                     fontsize=9.6, fontweight="bold", color=COL["black"], pad=4)
        ax.text(0.03, 0.97, f"{e['delta']:+.3f}\n[{e['lo']:+.3f}, {e['hi']:+.3f}]",
                transform=ax.transAxes, ha="left", va="top", fontsize=8.0)
        ax.set_xlabel(r"$\Delta$MAE, FEP − shuffled (°C)")
        polish(ax, "y", boxed=True)
        panel_label(ax, letter)
    axes[0].set_ylabel("bootstrap draws")
    fig.text(0.5, -0.06,
             "Negative means the real FEP pairing beats the shuffled one. Dotted lines: 95% CI.",
             ha="center", va="top", fontsize=7.8, color=COL["gray"])
    save(fig, "rev_e3_fig_r3b")


# ----------------------------------------------------------------- tables ----
def write_tables(data: dict, stats: list[dict], provenance: dict) -> None:
    os.makedirs(OUT, exist_ok=True)

    with open(outpath("table_r2.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(stats[0]))
        w.writeheader()
        for r in stats:
            w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in r.items()})

    with open(outpath("table_r2.md"), "w") as fh:
        fh.write("# Table R2: what each noise level does to the labels\n\n")
        fh.write("Label-side statistics only: they describe the label tables, so they are the\n"
                 "same for both encoder regimes.\n\n")
        fh.write("Correlations are between the trained label column (ddg_scaled01) of the\n"
                 "condition and of the clean FEP labels, over the same Fig. 3 variant set\n"
                 "(421 for 1MEL, 389 for 4IDL), so the Rosetta/FoldX/MD rows are directly\n"
                 "comparable: they say how far a given sigma degrades FEP relative to how\n"
                 "far the other sources already sit from it.\n\n")
        for name in SCAFFOLDS.values():
            sub = [r for r in stats if r["structure"] == name]
            sd = sub[0]["ddg_sd"]
            fh.write(f"## {name} (raw ΔΔG SD = {sd:.3f} kcal/mol over the full table, "
                     f"{sub[0]['n_variants']} variants)\n\n")
            fh.write("| condition | σ in SD | Pearson vs clean FEP | Spearman vs clean FEP |\n")
            fh.write("|---|---:|---:|---:|\n")
            for r in sub:
                sig = "—" if np.isnan(r["sigma_in_sd"]) else f"{r['sigma_in_sd']:.2f}"
                sd_note = ("" if np.isnan(r["pearson_sd_over_seeds"])
                           else f" ± {r['pearson_sd_over_seeds']:.3f}")
                fh.write(f"| {r['condition']} | {sig} | "
                         f"{r['pearson_vs_clean_fep']:.3f}{sd_note} | "
                         f"{r['spearman_vs_clean_fep']:.3f} |\n")
            fh.write("\n")

    rows = []
    base = data["baseline"]
    rows.append({"condition": "Tm-only (baseline)", "sigma": "", "mae": base["abs"][0],
                 "abs_ci_lo": base["abs"][1], "abs_ci_hi": base["abs"][2],
                 "delta_mae": "", "delta_ci_lo": "", "delta_ci_hi": "", "verdict": "reference",
                 "per_seed_mae": ""})
    c = data["tmonly_fephp"]
    rows.append({"condition": "Tm-only at FEP's hyperparameters (control)", "sigma": "",
                 "mae": c["mae"], "abs_ci_lo": c["abs"][1], "abs_ci_hi": c["abs"][2],
                 "delta_mae": c["delta"], "delta_ci_lo": c["d_lo"], "delta_ci_hi": c["d_hi"],
                 "verdict": c["verdict"], "per_seed_mae": ""})
    order = [("σ = 0 (FEP, tracked)", "sigma0")] + \
            [(f"σ = {s}", f"sigma{s}") for s in SIGMAS] + [("shuffled", "shuffle")]
    for label, key in order:
        e = data["conditions"][key]
        rows.append({"condition": label, "sigma": "" if e["sigma"] is None else e["sigma"],
                     "mae": e["mae"], "abs_ci_lo": e["abs"][1], "abs_ci_hi": e["abs"][2],
                     "delta_mae": e["delta"], "delta_ci_lo": e["d_lo"],
                     "delta_ci_hi": e["d_hi"], "verdict": e["verdict"],
                     "per_seed_mae": "; ".join(f"{m:.3f}" for m in e["per_seed_mae"])})

    fields = ["condition", "sigma", "mae", "abs_ci_lo", "abs_ci_hi",
              "delta_mae", "delta_ci_lo", "delta_ci_hi", "verdict", "per_seed_mae"]
    with open(outpath("results_table.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{r[k]:.4f}" if isinstance(r[k], float) else r[k]) for k in fields})

    with open(outpath("results_table.md"), "w") as fh:
        fh.write(f"# E2 / E3 results, {REGIME_LABEL[REG]} encoder, "
                 f"n = {REP_N} per structure\n\n")
        fh.write("Every condition is the Fig. 3 FEP run with only the label column changed:\n"
                 "same hyperparameters, same 24-model ensemble, same variant set. σ = 0 is the\n"
                 f"tracked results/{FEP0}. Noise and shuffle rows pool 3 seeds; the\n"
                 "individual seed MAEs are in the last column.\n\n"
                 f"The control row is results/{TMONLY_FEPHP}: Tm-only, no auxiliary task,\n"
                 "retrained under FEP's hyperparameters. It is a control for the settings\n"
                 "difference between the two arms, and does NOT replace the manuscript\n"
                 f"baseline results/{BASELINE}, which every ΔMAE column is still measured\n"
                 "against.\n\n")
        fh.write("| condition | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | | per-seed MAE |\n")
        fh.write("|---|---:|---|---:|---|---|---|\n")
        for r in rows:
            dm = f"{r['delta_mae']:+.3f}" if isinstance(r["delta_mae"], float) else "—"
            dci = (f"[{r['delta_ci_lo']:+.3f}, {r['delta_ci_hi']:+.3f}]"
                   if isinstance(r["delta_ci_lo"], float) else "—")
            fh.write(f"| {r['condition']} | {r['mae']:.3f} | "
                     f"[{r['abs_ci_lo']:.3f}, {r['abs_ci_hi']:.3f}] | {dm} | {dci} | "
                     f"{r['verdict']} | {r['per_seed_mae'] or '—'} |\n")
        fh.write("\n## Decomposition of the FEP gain (paired, each step against the previous)\n\n")
        fh.write("Settings, then the presence of any auxiliary task, then what the labels say.\n"
                 "The steps sum to the total by construction. This decomposition is a control:\n"
                 "no setting was reselected on the strength of it.\n\n")
        fh.write("| step | ΔMAE (°C) | 95% CI | |\n|---|---:|---|---|\n")
        for st in data["decomposition"]:
            fh.write(f"| {st['step']} | {st['delta']:+.3f} | "
                     f"[{st['d_lo']:+.3f}, {st['d_hi']:+.3f}] | {st['verdict']} |\n")
        fh.write("\n## E3: FEP against its own shuffled labels (paired)\n\n")
        fh.write("| shuffle seed | ΔMAE (FEP − shuffled) | 95% CI | |\n|---|---:|---|---|\n")
        for k in list(range(1, N_SEEDS + 1)) + ["pooled"]:
            e = data["fep_vs_shuffle"][k]
            fh.write(f"| {k} | {e['delta']:+.3f} | [{e['lo']:+.3f}, {e['hi']:+.3f}] | "
                     f"{e['verdict']} |\n")
        fh.write("\n## Provenance\n\n")
        for k, v in provenance.items():
            fh.write(f"- **{k}**: {v}\n")

    with open(outpath("figure_source_data.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure", "series", "x", "y_mae", "ci_lo", "ci_hi", "interval_kind"])
        for label, key in order:
            e = data["conditions"][key]
            x = "shuffled" if e["sigma"] is None else e["sigma"]
            w.writerow(["rev_e2_fig_r2a", "FEP + noise", x, f"{e['mae']:.4f}",
                        f"{e['mae'] - (e['delta'] - e['d_lo']):.4f}",
                        f"{e['mae'] + (e['d_hi'] - e['delta']):.4f}",
                        "paired delta vs Tm-only, drawn around the absolute MAE"])
            for i, m in enumerate(e["per_seed_mae"], 1):
                w.writerow(["rev_e2_fig_r2a", f"seed {i}", x, f"{m:.4f}", "", "", "per-seed MAE"])
            w.writerow(["rev_e2e3_fig_r2b", label, x, f"{e['delta']:.4f}",
                        f"{e['d_lo']:.4f}", f"{e['d_hi']:.4f}", "paired delta vs Tm-only"])
        c = data["tmonly_fephp"]
        w.writerow(["rev_e2e3_fig_r2b", "Tm-only at FEP's settings (control)", "",
                    f"{c['delta']:.4f}", f"{c['d_lo']:.4f}", f"{c['d_hi']:.4f}",
                    "paired delta vs Tm-only"])
        for k in list(range(1, N_SEEDS + 1)) + ["pooled"]:
            e = data["fep_vs_shuffle"][k]
            w.writerow(["rev_e3_fig_r3b", f"shuffle {k}", "", f"{e['delta']:.4f}",
                        f"{e['lo']:.4f}", f"{e['hi']:.4f}", "paired delta, FEP - shuffled"])
        for st in data["decomposition"]:
            w.writerow(["results_table", st["step"], "", f"{st['delta']:.4f}",
                        f"{st['d_lo']:.4f}", f"{st['d_hi']:.4f}",
                        "paired delta, decomposition step"])
    for n in ("table_r2.csv", "table_r2.md", "results_table.csv", "results_table.md",
              "figure_source_data.csv"):
        print(f"  wrote {os.path.relpath(outpath(n), REPO)}")


# ------------------------------------------------------------------- main ----
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--encoder-mode", choices=("frozen", "hot"), default="frozen",
                    help="encoder regime to analyse; writes its own output files "
                         "(frozen keeps the original stems, hot appends _hot)")
    set_regime(ap.parse_args().encoder_mode)

    print(f"Encoder regime: {REGIME_LABEL[REG]} (baseline {BASELINE}, "
          f"sigma = 0 from {FEP0}, control {TMONLY_FEPHP})")
    print("Checking every condition carries FEP's settings...")
    hp = check_settings_match()
    print(f"  all {len(exp_names())} conditions match: {hp}")

    print("Collecting results...")
    data = collect()
    print("Computing label statistics...")
    stats = label_statistics()

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    provenance = {
        "experiments": "E2 (reviewer 1 (iv) item 3) and E3 (reviewer 1 (vi), reviewer 2 item 3)",
        "git_commit": commit,
        "encoder": REG, "n_per_structure": REP_N, "ensemble": "24 models",
        "hyperparameters": "FEP selected values, fixed across every condition " + json.dumps(hp),
        "sigma_levels": list(SIGMAS) + [f"0 = tracked results/{FEP0}"],
        "settings_control": (f"results/{TMONLY_FEPHP}: Tm-only, no auxiliary task, under FEP's "
                             f"hyperparameters; a control for the settings difference between "
                             f"the arms, not a replacement for results/{BASELINE}"),
        "replicates": f"{N_SEEDS} noise seeds per sigma, {N_SEEDS} shuffle seeds",
        "noise_application": ("N(0, sigma) on the raw ddG in kcal/mol, transform re-fit on the "
                              "full 435/409 rows, then subset to the Fig. 3 421/389 variants"),
        "shuffle": "sequence-label pairing permuted within each structure; distribution preserved",
        "bootstrap": f"{N_BOOT} resamples, percentiles {PCT[0]}/{PCT[1]}, seed {SEED}, paired",
        "evaluation_split": "data/nbbench/test.csv, 396 held-out examples",
        "label_tables": "data/source_labels/rev_e2e3/, registered in MANIFEST_rev.tsv",
    }

    print("Rendering...")
    configure_style()
    fig_r2a(data, stats)
    fig_r2b(data)
    fig_r3a(data)
    fig_r3b(data)
    write_tables(data, stats, provenance)

    summary = {**provenance,
               "baseline_mae": round(data["baseline"]["abs"][0], 4),
               "conditions": {k: {"sigma": v["sigma"], "mae": round(v["mae"], 4),
                                  "per_seed_mae": [round(m, 4) for m in v["per_seed_mae"]],
                                  "delta_mae": round(v["delta"], 4),
                                  "delta_ci": [round(v["d_lo"], 4), round(v["d_hi"], 4)],
                                  "verdict": v["verdict"]}
                              for k, v in data["conditions"].items()},
               "tmonly_fephp": {"mae": round(data["tmonly_fephp"]["mae"], 4),
                                "delta_mae": round(data["tmonly_fephp"]["delta"], 4),
                                "delta_ci": [round(data["tmonly_fephp"]["d_lo"], 4),
                                             round(data["tmonly_fephp"]["d_hi"], 4)],
                                "verdict": data["tmonly_fephp"]["verdict"]},
               "decomposition": [{"step": st["step"], "delta_mae": round(st["delta"], 4),
                                  "delta_ci": [round(st["d_lo"], 4), round(st["d_hi"], 4)],
                                  "verdict": st["verdict"]}
                                 for st in data["decomposition"]],
               "fep_vs_shuffle": {str(k): {"delta_mae": round(v["delta"], 4),
                                           "ci": [round(v["lo"], 4), round(v["hi"], 4)],
                                           "verdict": v["verdict"]}
                                  for k, v in data["fep_vs_shuffle"].items()}}
    json.dump(summary, open(outpath("summary.json"), "w"), indent=2)
    print(f"  wrote {os.path.relpath(outpath('summary.json'), REPO)}")

    print(f"\nTm-only baseline MAE {data['baseline']['abs'][0]:.3f}  "
          f"(at FEP's settings {data['tmonly_fephp']['mae']:.3f}, "
          f"ΔMAE {data['tmonly_fephp']['delta']:+.3f} "
          f"[{data['tmonly_fephp']['d_lo']:+.3f}, {data['tmonly_fephp']['d_hi']:+.3f}])")
    for label, key in [("σ = 0 (FEP)", "sigma0")] + \
                      [(f"σ = {s}", f"sigma{s}") for s in SIGMAS] + [("shuffled", "shuffle")]:
        e = data["conditions"][key]
        seeds = " ".join(f"{m:.3f}" for m in e["per_seed_mae"])
        print(f"  {label:18} MAE {e['mae']:.3f}  ΔMAE {e['delta']:+.3f} "
              f"[{e['d_lo']:+.3f}, {e['d_hi']:+.3f}]  {e['verdict']:5}  seeds: {seeds}")
    print("\nDecomposition of the FEP gain (paired, each step against the previous):")
    for st in data["decomposition"]:
        print(f"  {st['step']:62} {st['delta']:+.3f} "
              f"[{st['d_lo']:+.3f}, {st['d_hi']:+.3f}]  {st['verdict']}")
    print("\nE3, FEP vs its own shuffled labels (negative = real pairing wins):")
    for k in list(range(1, N_SEEDS + 1)) + ["pooled"]:
        e = data["fep_vs_shuffle"][k]
        print(f"  seed {str(k):6} ΔMAE {e['delta']:+.3f} [{e['lo']:+.3f}, {e['hi']:+.3f}]  "
              f"{e['verdict']}")


if __name__ == "__main__":
    main()
