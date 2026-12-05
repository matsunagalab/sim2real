#!/usr/bin/env python3
"""E5: general-protein data against computed nanobody data, at matched label counts.

Reviewer 1 (v) asks whether broader protein Tm data would strengthen the paper's
conclusion. The comparison that answers it has to hold the label count fixed:
pouring in 22,000 general sequences and beating 320 FEP labels would not say
whether the gain came from the amount of data or from its relevance. So every E5
condition is drawn on the same labels-per-model axis as Fig. 2's heterogeneous
nanobody MD panel, and the forest plot compares at equal n.

Reads (all frozen; REVISE.md: no fine-tuned conditions this round)

  results/rev_e5_{p1_meltome_zeroshot,p2_meltome_aux,p3_megascale_aux}_n*_frozen/design.json
  results/design_tmonly_frozen/design.json             Fig. 2 protocol baseline
  results/design_aligned_hetero_frozen/design.json     heterogeneous nanobody MD panel
  results/fig3_FEP_frozen/scaling.json                 FEP, Fig. 3 protocol
  results/n24_tm_frozen_shared/scaling.json            Fig. 3 protocol baseline

Writes results/rev_e5_general_protein/: Fig. R5a, Fig. R5b, the MAE/ΔMAE table as
CSV and Markdown, figure source data, and summary.json.

Two bootstrap structures appear here, and the figures say which is which. The
Fig. 2-protocol conditions have 8 subset replicates, so their intervals resample
subsets and test proteins (the two-way bootstrap of plot/fig2_data_design_aligned.py).
FEP is a single 24-model ensemble, so its interval resamples test proteins only,
paired against its own baseline (plot/fig3_matched.py). They are not interchangeable:
the two-way interval is the wider one because it also carries replicate variance.
Overlaying them is licensed only because the two protocols' Tm-only baselines
agree to within a hundredth of a degree, which main() checks and reports.

Pattern (1) is not multitask and never sees a nanobody label, so its checkpoints
are selected on data (i)'s own held-out half. Meltome Atlas sits about 17 °C below
the nanobodies, so its raw MAE is dominated by that offset; the curve shows the
mean-shift-corrected error, with the shift estimated from the 57 nanobody training
labels (never from the test split), and the table carries all three variants.

  uv run python plot/rev_e5_general_protein.py
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
sys.path.insert(0, os.path.join(REPO, "scripts"))
from make_outline_figures import configure_style, COL, polish, panel_label  # noqa: E402
from run_design_comparison import SHARED_HP  # noqa: E402

OUT = os.path.join(REPO, "results", "rev_e5_general_protein")
LABELS_DIR = os.path.join(REPO, "data", "source_labels", "rev_e5")

N_TEST = 396
N_BOOT = 10_000
PCT = (2.5, 97.5)
SEED = 42
REG = "frozen"

TMONLY_FIG2 = f"design_tmonly_{REG}"
HETERO = f"design_aligned_hetero_{REG}"
FEP = f"fig3_FEP_{REG}"
TMONLY_FIG3 = f"n24_tm_{REG}_shared"
HETERO_NS = (20, 80, 160, 320)
FEP_N_PER_STRUCTURE = 320
# FEP trains 320 labels on each of two structures, so its labels-per-model count is
# 640. That is what puts it on the same axis as a single-pool condition.
FEP_N_TOTAL = 2 * FEP_N_PER_STRUCTURE

# label, residual key, colour, marker, linestyle. Green is FEP's and orange is the
# MD panel's throughout the manuscript, so the new conditions stay grey and are
# told apart by marker and dash pattern (REVISE.md).
E5 = {
    "p1_meltome_zeroshot": {
        "label": "General-protein T$_m$ only (zero-shot)",
        "resid_key": "residuals_shift_train57", "colour": COL["gray"],
        "marker": "^", "ls": ":", "ns": (320, 10000)},
    "p2_meltome_aux": {
        "label": "General-protein T$_m$ as auxiliary",
        "resid_key": "residuals", "colour": COL["black"],
        "marker": "s", "ls": "-", "ns": (20, 80, 160, 320, 640, 2000, 10000)},
    "p3_megascale_aux": {
        "label": "MegaScale ΔG as auxiliary",
        "resid_key": "residuals", "colour": COL["gray"],
        "marker": "D", "ls": "--", "ns": (20, 80, 160, 320, 640, 2000, 10000)},
}
HP_REF = SHARED_HP[REG]


# ---------------------------------------------------------------- inputs ----
def _design(exp: str) -> dict:
    path = os.path.join(REPO, "results", exp, "design.json")
    if not os.path.exists(path):
        raise SystemExit(f"missing {os.path.relpath(path, REPO)} -- "
                         "run scripts/run_rev_e5.py first")
    return json.load(open(path))


def _scaling(exp: str) -> dict:
    path = os.path.join(REPO, "results", exp, "scaling.json")
    if not os.path.exists(path):
        raise SystemExit(f"missing {os.path.relpath(path, REPO)}")
    return json.load(open(path))


def design_resid(exp: str, n: int, key: str = "residuals") -> np.ndarray:
    """One design point's per-subset, per-protein absolute errors, shape (8, 396)."""
    d = _design(exp)
    per = d["per_n"][str(n)]["subsets"]
    r = np.array([s[key] for s in per], float)
    assert r.shape[1] == N_TEST, f"{exp}: {r.shape[1]} proteins (expect {N_TEST})"
    return r


def scaling_abs(exp: str, n: int | None) -> np.ndarray:
    """A Fig. 3-protocol point's 396 stored absolute errors (Tm-only: the dummy point)."""
    d = _scaling(exp)
    if n is None:
        assert len(d["scaling"]) == 1, f"{exp}: expected one Tm-only point"
        p = d["scaling"][0]
    else:
        cand = [x for x in d["scaling"] if int(x["n"]) == n]
        assert len(cand) == 1, f"{exp}: expected exactly one n={n} point"
        p = cand[0]
    e = np.asarray(p["abs_errors"], float)
    assert e.shape == (N_TEST,), f"{exp}: {e.shape} errors"
    assert d["resolved_encoder_mode"] == REG, f"{exp}: encoder is not {REG}"
    assert d["args"]["final_eval_split"] == "test", f"{exp}: not evaluated on test"
    assert d["args"]["selection_scope"] == "tm", f"{exp}: checkpoint not Tm-selected"
    return e


def exp_name(pattern: str, n: int) -> str:
    return f"rev_e5_{pattern}_n{n}_{REG}"


# ------------------------------------------------------------- integrity ----
def check_e5_runs() -> dict:
    """Every E5 unit must carry the Fig. 2 protocol, unchanged, at the right budget.

    A condition that quietly ran at other hyperparameters, a different replicate
    structure or the wrong token budget would still produce a plottable MAE, and
    the curve would then mix those effects with the label effect.
    """
    expect_ml = {"p1_meltome_zeroshot": 1024, "p2_meltome_aux": 1024,
                 "p3_megascale_aux": 160}
    labels = json.load(open(os.path.join(LABELS_DIR, "LABELS.json")))
    report = {}
    for pattern, spec in E5.items():
        for n in spec["ns"]:
            exp = exp_name(pattern, n)
            d = _design(exp)
            assert d["hp"] == HP_REF, f"{exp}: hp {d['hp']} != SHARED_HP[{REG}] {HP_REF}"
            assert d["encoder_mode"] == REG, f"{exp}: encoder {d['encoder_mode']}"
            assert d["protocol"] == "fig2", f"{exp}: protocol {d['protocol']}"
            assert d["n_subsets"] == 8 and d["n_seeds"] == 3, f"{exp}: replicate structure"
            assert d["md_weight"] == 1.0, f"{exp}: auxiliary weight {d['md_weight']}"
            assert d["max_length"] == expect_ml[pattern], \
                f"{exp}: MAX_LENGTH {d['max_length']}, expected {expect_ml[pattern]}"
            # The pool must be the tracked build, not a rebuilt one: same digest as
            # LABELS.json recorded, and the sampled count must be n (or the whole pool).
            pool = d["pool_files"][0]
            built = labels["files"][os.path.basename(pool["file"])]
            assert pool["sha256_16"] == built["sha256_16"], \
                f"{exp}: pool digest {pool['sha256_16']} != built {built['sha256_16']}"
            for s in d["per_n"][str(n)]["subsets"]:
                assert s["n_aux"] == min(n, pool["n_rows"]), f"{exp}: n_aux {s['n_aux']}"
            report[exp] = {"max_length": d["max_length"], "pool": pool["file"],
                           "pool_rows": pool["n_rows"],
                           "mae_mean": d["per_n"][str(n)]["mae_mean"]}
    return report


def check_no_test_overlap() -> dict:
    """No E5 training sequence may be a nanobody split sequence, verbatim.

    E8 made the same check for the FEP labels. These pools are unrelated proteins,
    so the expected answer is zero; it is asserted rather than assumed because an
    overlap would turn the zero-shot condition into a trained one.
    """
    out = {}
    splits = {name: set(pd.read_csv(os.path.join(REPO, "data", "nbbench",
                                                 f"{name}.csv"))["text"])
              for name in ("train", "val", "test")}
    for fname in ("meltome_mixed_train.csv", "megascale_single.csv"):
        pool = set(pd.read_csv(os.path.join(LABELS_DIR, fname), usecols=["seq"])["seq"])
        for name, seqs in splits.items():
            shared = len(pool & seqs)
            assert shared == 0, f"{fname} shares {shared} sequences with nbbench {name}"
        out[fname] = {"n_unique_sequences": len(pool), "overlap_with_nbbench": 0}
    return out


def check_nanobody_splits() -> dict:
    """E5 trains on the manuscript's own Tm splits, not on any E4 resplit.

    E4 redrew the 57:114 partition and reached its runs through prepare.py's
    NBBENCH_TRAIN_CSV / NBBENCH_VAL_CSV. E5 goes through the Fig. 2 harness, which
    reads data/nbbench/{train,val,test}.csv directly, so those overrides cannot
    reach it -- and run_rev_e5.py never sets them. The 8 subsets of each E5 point
    are draws from the auxiliary label pool, not partitions of the nanobody
    training set, which stays the same 57 sequences for every subset and seed.
    Recorded and checked here so the claim can be verified from the outputs alone.
    """
    import hashlib

    expect = {"train": 57, "val": 114, "test": N_TEST}
    for var in ("NBBENCH_TRAIN_CSV", "NBBENCH_VAL_CSV"):
        assert var not in os.environ, \
            f"{var} is set; E5 must be read against the tracked splits"
    out = {}
    for name, n_rows in expect.items():
        path = os.path.join(REPO, "data", "nbbench", f"{name}.csv")
        df = pd.read_csv(path)
        assert len(df) == n_rows, f"{name}.csv has {len(df)} rows, expected {n_rows}"
        with open(path, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()[:16]
        out[name] = {"file": os.path.relpath(path, REPO), "n_rows": len(df),
                     "sha256_16": digest}
    # Unmodified relative to the commit, so these are the manuscript's splits and
    # not a working-tree edit that happens to have the right row counts.
    clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--",
                            "data/nbbench/train.csv", "data/nbbench/val.csv",
                            "data/nbbench/test.csv"], cwd=REPO)
    out["tracked_unmodified"] = clean.returncode == 0
    assert out["tracked_unmodified"], \
        "data/nbbench/{train,val,test}.csv differ from HEAD; E5 did not train on the " \
        "manuscript's splits"
    return out


def check_pool_duplicates() -> dict:
    """Account for sequences that appear more than once in a pool.

    Meltome Atlas measures the same protein in several experiments, so the upstream
    rows are measurements, not sequences: about a fifth of data (i)'s rows are
    repeats of a sequence already present, carrying a different Tm. That is real
    label noise in the auxiliary task and it makes "n labels" slightly larger than
    "n distinct sequences", so the numbers are recorded with the results rather than
    left for a reader to discover. Nothing is dropped here -- the pools are used as
    built, which is what the tracked digests refer to.
    """
    out = {}
    for fname, col in (("meltome_mixed_train.csv", "tm_c"),
                       ("megascale_single.csv", "ddg")):
        df = pd.read_csv(os.path.join(LABELS_DIR, fname), usecols=["seq", col])
        g = df.groupby("seq")[col]
        sizes = g.size()
        rep = sizes[sizes > 1]
        sd = g.std()[sizes > 1]
        out[fname] = {
            "n_rows": int(len(df)), "n_distinct_sequences": int(sizes.size),
            "n_sequences_repeated": int(rep.size),
            "n_duplicate_rows": int(len(df) - sizes.size),
            "frac_duplicate_rows": round(float(1 - sizes.size / len(df)), 4),
            "max_copies": int(sizes.max()),
            "within_sequence_label_sd_median": round(float(sd.median()), 3) if sd.size else None,
            "overall_label_sd": round(float(df[col].std()), 3),
        }
    return out


def check_baselines() -> dict:
    """The two protocols' Tm-only baselines, and how far apart they are.

    REVISE.md treats them as the same number, which is what lets one figure carry
    both protocols. That is checked here instead of trusted: if they ever diverge,
    the overlay has to be split into two panels.
    """
    t2 = design_resid(TMONLY_FIG2, 0).mean()
    t3 = scaling_abs(TMONLY_FIG3, None).mean()
    gap = abs(float(t2) - float(t3))
    assert gap < 0.05, (f"Fig. 2 and Fig. 3 Tm-only baselines differ by {gap:.3f} °C; "
                        "they can no longer share a figure")
    return {"tmonly_fig2_mae": float(t2), "tmonly_fig3_mae": float(t3),
            "gap_c": gap}


# ------------------------------------------------------------ bootstraps ----
def twoway_abs(D: np.ndarray, seed: int):
    """Absolute MAE with the Fig. 2 two-way (subset × protein) bootstrap."""
    rng = np.random.default_rng(seed)
    boot = np.empty(N_BOOT)
    for k in range(N_BOOT):
        si = rng.integers(0, D.shape[0], D.shape[0])
        pj = rng.integers(0, D.shape[1], D.shape[1])
        boot[k] = D[np.ix_(si, pj)].mean()
    return float(D.mean()), *(float(x) for x in np.percentile(boot, PCT))


def twoway_delta(A: np.ndarray, B: np.ndarray, seed: int):
    """ΔMAE = mean(A) − mean(B), two-way bootstrap; the protein indices are shared."""
    rng = np.random.default_rng(seed)
    boot = np.empty(N_BOOT)
    for k in range(N_BOOT):
        ai = rng.integers(0, A.shape[0], A.shape[0])
        bi = rng.integers(0, B.shape[0], B.shape[0])
        pj = rng.integers(0, A.shape[1], A.shape[1])
        boot[k] = A[np.ix_(ai, pj)].mean() - B[np.ix_(bi, pj)].mean()
    return float(A.mean() - B.mean()), *(float(x) for x in np.percentile(boot, PCT))


def boot_abs(err: np.ndarray, seed: int = SEED):
    rng = np.random.default_rng(seed)
    b = err[rng.integers(0, len(err), (N_BOOT, len(err)))].mean(1)
    return float(err.mean()), *(float(x) for x in np.percentile(b, PCT))


def boot_paired(cand: np.ndarray, ref: np.ndarray, seed: int = SEED):
    d = cand - ref
    rng = np.random.default_rng(seed)
    b = d[rng.integers(0, len(d), (N_BOOT, len(d)))].mean(1)
    return float(d.mean()), *(float(x) for x in np.percentile(b, PCT))


def constant_predictor() -> dict:
    """What you get by ignoring the sequence and returning the training mean.

    The zero-shot condition is mean-shift corrected, so this is the line it has to
    clear to have learned anything transferable about an individual nanobody. It
    needs no model and uses no test label: the constant is the mean of the 57
    training Tm values.
    """
    y_train = pd.read_csv(os.path.join(REPO, "data/nbbench/train.csv"))["label"].to_numpy(float)
    y_test = pd.read_csv(os.path.join(REPO, "data/nbbench/test.csv"))["label"].to_numpy(float)
    err = np.abs(y_test - y_train.mean())
    mae, lo, hi = boot_abs(err)
    return {"constant_c": float(y_train.mean()), "mae": mae, "ci": [lo, hi],
            "test_sd_c": float(y_test.std())}


def verdict(lo: float, hi: float) -> str:
    return "better than Tm-only" if hi < 0 else "worse than Tm-only" if lo > 0 else "ns"


# --------------------------------------------------------------- collect ----
TWOWAY = "two-way bootstrap (8 subsets × 396 proteins)"
PAIRED = "paired bootstrap (396 proteins)"


def collect() -> dict:
    tm2 = design_resid(TMONLY_FIG2, 0)
    tm3 = scaling_abs(TMONLY_FIG3, None)
    rows = []
    seed = 7000

    rows.append({"condition": "T$_m$-only (Fig. 2 protocol)", "key": "tmonly",
                 "n": None, "protocol": "fig2", "abs": twoway_abs(tm2, seed),
                 "delta": None, "interval": TWOWAY})
    seed += 1
    for n in HETERO_NS:
        D = design_resid(HETERO, n)
        d, lo, hi = twoway_delta(D, tm2, seed := seed + 1)
        rows.append({"condition": "Heterogeneous nanobody MD panel", "key": "hetero",
                     "n": n, "protocol": "fig2", "abs": twoway_abs(D, seed + 500),
                     "delta": (d, lo, hi), "verdict": verdict(lo, hi),
                     "interval": TWOWAY})
    fep = scaling_abs(FEP, FEP_N_PER_STRUCTURE)
    d, lo, hi = boot_paired(fep, tm3)
    rows.append({"condition": "FEP (Fig. 3 protocol)", "key": "fep", "n": FEP_N_TOTAL,
                 "protocol": "fig3", "abs": boot_abs(fep), "delta": (d, lo, hi),
                 "verdict": verdict(lo, hi), "interval": PAIRED,
                 "note": "320 labels on each of two structures"})
    rows.append({"condition": "T$_m$-only (Fig. 3 protocol)", "key": "tmonly_fig3",
                 "n": None, "protocol": "fig3", "abs": boot_abs(tm3),
                 "delta": None, "interval": "absolute, 396-protein resample"})

    extras = {}
    for pattern, spec in E5.items():
        for n in spec["ns"]:
            exp = exp_name(pattern, n)
            D = design_resid(exp, n, spec["resid_key"])
            d, lo, hi = twoway_delta(D, tm2, seed := seed + 1)
            row = {"condition": spec["label"], "key": pattern, "n": n,
                   "protocol": "fig2", "abs": twoway_abs(D, seed + 500),
                   "delta": (d, lo, hi), "verdict": verdict(lo, hi),
                   "interval": TWOWAY}
            if pattern == "p1_meltome_zeroshot":
                raw = design_resid(exp, n, "residuals")
                sub = _design(exp)["per_n"][str(n)]["subsets"]
                row["zeroshot"] = {
                    "mae_raw": float(raw.mean()),
                    "mae_shift_train57": float(D.mean()),
                    "mae_shift_oracle": float(np.mean([s["mae_shift_oracle"] for s in sub])),
                    "shift_train57_c": float(np.mean([s["shift_train57_c"] for s in sub])),
                    "mae_indomain": float(np.mean([s["mae_indomain_report_half"] for s in sub])),
                    "pred_sd_c": float(np.mean([s["pred_test_sd_c"] for s in sub])),
                }
                extras[exp] = row["zeroshot"]
            rows.append(row)
    return {"rows": rows, "zeroshot": extras, "constant": constant_predictor(),
            "tmonly_fig2": twoway_abs(tm2, 7000), "tmonly_fig3": boot_abs(tm3)}


def row_for(rows, key, n):
    for r in rows:
        if r["key"] == key and r["n"] == n:
            return r
    return None


# ---------------------------------------------------------------- figures ----
def save(fig, stem: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"{stem}.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, stem + '.pdf'), REPO)} (+svg, +png)")


def fig_r5a(data: dict) -> None:
    """Absolute MAE against labels per model, every condition on one axis."""
    configure_style()
    fig, ax = plt.subplots(figsize=(5.6, 4.0), layout="constrained")
    rows = data["rows"]

    tm, tlo, thi = data["tmonly_fig2"]
    ax.axhspan(tlo, thi, color=COL["soft_gray"], zorder=0)
    ax.axhline(tm, color=COL["baseline"], lw=1.1, ls=(0, (4, 3)), zorder=1)

    for key, colour, marker, ls, label in (
            ("hetero", COL["mdq"], "s", "-", "Heterogeneous nanobody MD panel"),
            *[(p, s["colour"], s["marker"], s["ls"], s["label"]) for p, s in E5.items()]):
        pts = [(r["n"], r["abs"]) for r in rows if r["key"] == key]
        if not pts:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1][0] for p in pts]
        err = np.array([[y - p[1][1] for y, p in zip(ys, pts)],
                        [p[1][2] - y for y, p in zip(ys, pts)]])
        # Thin, pale whiskers on purpose: these absolute two-way intervals are ~1 °C
        # wide and common to every condition, so at full weight they bury the curves
        # they belong to. The contrast between conditions is Fig. R5b's job.
        # Thin, pale whiskers on purpose: these absolute two-way intervals are ~1 °C
        # wide and common to every condition, so at full weight they bury the curves
        # they belong to. The contrast between conditions is Fig. R5b's job.
        container = ax.errorbar(xs, ys, yerr=err, color=colour, marker=marker, ls=ls,
                                lw=1.3, ms=5, mfc=colour, capsize=2.0,
                                elinewidth=0.6, ecolor=colour, label=label, zorder=3)
        for artist in (*container[1], *container[2]):
            artist.set_alpha(0.3)

    f = row_for(rows, "fep", FEP_N_TOTAL)
    fep_bar = ax.errorbar([f["n"]], [f["abs"][0]],
                          yerr=[[f["abs"][0] - f["abs"][1]], [f["abs"][2] - f["abs"][0]]],
                          color=COL["fep"], marker="s", ms=6.5, mfc=COL["fep"],
                          capsize=2.0, elinewidth=0.6, ls="none",
                          label="FEP (320 per structure)", zorder=4)
    for artist in (*fep_bar[1], *fep_bar[2]):
        artist.set_alpha(0.3)

    # What a model that ignores the sequence scores. The zero-shot curve sits on
    # it, which is the whole finding: the transfer carries no nanobody-specific
    # information, only the population mean.
    const = data["constant"]
    ax.axhline(const["mae"], color=COL["gray"], lw=0.9, ls=(0, (1, 2)), zorder=1)
    ax.text(0.985, const["mae"] + 0.03, "constant predictor (training mean)",
            transform=ax.get_yaxis_transform(), fontsize=5.8, ha="right",
            va="bottom", color=COL["gray"])

    ax.set_xscale("log")
    ax.set_xlabel("Auxiliary labels per model")
    ax.set_ylabel("Nanobody T$_m$ test MAE (°C)")
    ax.set_title("Frozen encoder", fontsize=9)
    polish(ax, grid_axis="both")
    handles, labels = ax.get_legend_handles_labels()
    handles.append(Line2D([], [], color=COL["baseline"], ls=(0, (4, 3)), lw=1.1))
    labels.append("T$_m$-only (band: 95% CI)")
    ax.legend(handles, labels, fontsize=6.4, frameon=False, loc="upper left",
              handlelength=2.2)
    z = data["zeroshot"]
    raw = ", ".join(f"n={n.split('_n')[-1].split('_')[0]}: {v['mae_raw']:.1f}"
                    for n, v in z.items())
    ax.text(0.0, -0.155,
            "Zero-shot curve is mean-shift corrected (shift estimated from the 57 training labels, "
            f"never the test split).\nUncorrected MAE — {raw} °C — is off scale: Meltome Atlas Tm "
            "sits ≈17 °C below the nanobodies.\nWhiskers are 95% two-way bootstrap intervals "
            "(subsets × proteins), drawn pale because they are ≈1 °C wide and\ncommon to every "
            "condition; the between-condition contrast is in Fig. R5b. FEP's is paired over "
            "proteins only.",
            transform=ax.transAxes, fontsize=5.8, va="top", ha="left",
            color=COL["gray"], linespacing=1.5)
    save(fig, "rev_e5_fig_r5a")


def fig_r5b(data: dict) -> None:
    """ΔMAE vs Tm-only at matched label counts, grouped by n."""
    configure_style()
    rows = data["rows"]
    groups = [(320, ["hetero", "p1_meltome_zeroshot", "p2_meltome_aux",
                     "p3_megascale_aux"]),
              (640, ["fep", "p2_meltome_aux", "p3_megascale_aux"]),
              (10000, ["p1_meltome_zeroshot", "p2_meltome_aux", "p3_megascale_aux"])]
    entries = []
    for n, keys in groups:
        entries.append(("header", f"n = {n:,}".replace(",", " "), None))
        for k in keys:
            r = row_for(rows, k, n)
            if r is not None:
                entries.append(("row", k, r))

    # Clipped to the range the informative rows live in; anything beyond is drawn
    # as an annotated arrow at the edge.
    XMIN, XMAX = -0.55, 0.40
    fig, ax = plt.subplots(figsize=(7.0, 0.36 * len(entries) + 1.6),
                           layout="constrained")
    colour = {"hetero": COL["mdq"], "fep": COL["fep"],
              **{p: s["colour"] for p, s in E5.items()}}
    marker = {"hetero": "s", "fep": "s", **{p: s["marker"] for p, s in E5.items()}}
    ticks, ticklabels = [], []
    y = len(entries)
    for kind, name, r in entries:
        y -= 1
        ticks.append(y)
        if kind == "header":
            # mathtext bold needs its spaces escaped; built outside the f-string
            # because Python 3.11 forbids a backslash inside one.
            spaced = name.replace(" ", "\\ ")
            ticklabels.append("$\\bf{" + spaced + "}$")
            continue
        d, lo, hi = r["delta"]
        suffix = "  (paired CI)" if r["protocol"] == "fig3" else ""
        if d > XMAX:
            # The zero-shot rows land near +1 °C and would squash every other row
            # into the middle of the axis. They are drawn as an arrow at the edge
            # with the value spelled out, so the rows that need resolving keep it.
            ax.annotate("", xy=(XMAX - 0.004, y), xytext=(XMAX - 0.13, y),
                        arrowprops=dict(arrowstyle="-|>", color=colour[name], lw=1.3,
                                        shrinkA=0, shrinkB=0), zorder=3)
            # The value goes in the row label, not the plot area: at this axis width
            # the text would run across every other row's interval.
            ticklabels.append(f"{r['condition']}{suffix}\n"
                              f"off scale: {d:+.2f} [{lo:+.2f}, {hi:+.2f}]")
            continue
        ax.plot([lo, hi], [y, y], color=colour[name], lw=1.3, solid_capstyle="butt",
                zorder=3)
        ax.plot([d], [y], marker=marker[name], ms=5.5, color=colour[name],
                mfc=colour[name], zorder=4)
        ticklabels.append(r["condition"] + suffix)
    ax.axvline(0.0, color=COL["baseline"], lw=1.0, ls=(0, (4, 3)), zorder=1)
    ax.set_xlim(XMIN, XMAX)
    ax.set_yticks(ticks)
    ax.set_yticklabels(ticklabels, fontsize=7)
    ax.set_ylim(-0.7, len(entries) - 0.3)
    ax.set_xlabel("ΔMAE vs T$_m$-only (°C)   ← better          worse →")
    ax.set_title("Frozen encoder, matched auxiliary label counts", fontsize=9)
    polish(ax, grid_axis="x")
    ax.text(0.0, -0.085,
            "FEP's row is its 2 × 320 labels and uses the paired protein-only bootstrap of "
            "Fig. 3;\nevery other row uses the two-way bootstrap over 8 subset replicates and "
            "396 proteins,\nwhich is wider because it also carries replicate variance. The "
            "zero-shot rows are\nmean-shift corrected. The heterogeneous MD panel has no "
            "n > 320 point in Fig. 2.\nRows marked off scale are drawn as an arrow at the "
            "edge with their value, so the axis can resolve the rest.",
            transform=ax.transAxes, fontsize=5.8, va="top", ha="left",
            color=COL["gray"], linespacing=1.5)
    save(fig, "rev_e5_fig_r5b")


# ----------------------------------------------------------------- tables ----
def fmt(v, nd=3):
    return "" if v is None else f"{v:.{nd}f}"


def write_tables(data: dict, provenance: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    rows = data["rows"]
    fields = ["condition", "protocol", "n_labels_per_model", "mae_c", "mae_ci_lo",
              "mae_ci_hi", "dmae_vs_tmonly_c", "dmae_ci_lo", "dmae_ci_hi",
              "verdict", "interval_kind"]
    with open(os.path.join(OUT, "results_table.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            d = r.get("delta")
            w.writerow({"condition": r["condition"].replace("$_m$", "m"),
                        "protocol": r["protocol"],
                        "n_labels_per_model": "" if r["n"] is None else r["n"],
                        "mae_c": fmt(r["abs"][0]), "mae_ci_lo": fmt(r["abs"][1]),
                        "mae_ci_hi": fmt(r["abs"][2]),
                        "dmae_vs_tmonly_c": fmt(d[0]) if d else "",
                        "dmae_ci_lo": fmt(d[1]) if d else "",
                        "dmae_ci_hi": fmt(d[2]) if d else "",
                        "verdict": r.get("verdict", ""),
                        "interval_kind": r["interval"]})

    with open(os.path.join(OUT, "zeroshot_detail.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["experiment", "mae_raw_c", "mae_shift_train57_c",
                    "mae_shift_oracle_c", "shift_train57_c",
                    "mae_indomain_meltome_c", "pred_sd_over_test_c"])
        for exp, z in data["zeroshot"].items():
            w.writerow([exp, fmt(z["mae_raw"]), fmt(z["mae_shift_train57"]),
                        fmt(z["mae_shift_oracle"]), fmt(z["shift_train57_c"]),
                        fmt(z["mae_indomain"]), fmt(z["pred_sd_c"])])

    with open(os.path.join(OUT, "results_table.md"), "w") as fh:
        fh.write("# E5: general-protein data at matched label counts (frozen encoder)\n\n")
        fh.write("Nanobody Tm test MAE on the 396-sequence evaluation split. ΔMAE is "
                 "against the\nTm-only baseline of the same protocol. Negative is better.\n\n")
        fh.write("| condition | protocol | n per model | MAE (°C) | 95% CI | ΔMAE (°C) | "
                 "95% CI | |\n|---|---|---:|---:|---|---:|---|---|\n")
        for r in rows:
            d = r.get("delta")
            n = "—" if r["n"] is None else f"{r['n']:,}"
            fh.write(f"| {r['condition'].replace('$_m$','m')} | {r['protocol']} | {n} | "
                     f"{r['abs'][0]:.3f} | [{r['abs'][1]:.3f}, {r['abs'][2]:.3f}] | "
                     + (f"{d[0]:+.3f} | [{d[1]:+.3f}, {d[2]:+.3f}] | {r.get('verdict','')} |\n"
                        if d else "— | — | baseline |\n"))
        fh.write("\n## Zero-shot detail (pattern 1)\n\n")
        fh.write("| n | raw MAE | shift from 57 train labels | oracle shift | shift (°C) | "
                 "in-domain Meltome MAE | SD of predictions |\n"
                 "|---:|---:|---:|---:|---:|---:|---:|\n")
        for exp, z in data["zeroshot"].items():
            n = exp.split("_n")[-1].split("_")[0]
            fh.write(f"| {int(n):,} | {z['mae_raw']:.3f} | {z['mae_shift_train57']:.3f} | "
                     f"{z['mae_shift_oracle']:.3f} | {z['shift_train57_c']:+.2f} | "
                     f"{z['mae_indomain']:.3f} | {z['pred_sd_c']:.3f} |\n")
        fh.write("\nThe oracle column shifts by the test mean and is an upper bound on what "
                 "any\nmean correction could buy; it is not a usable predictor. The in-domain "
                 "column is\nmeasured on the half of data (i)'s held-out split that checkpoint "
                 "selection never saw.\n")
        c = data["constant"]
        fh.write(f"\nReference: returning the constant {c['constant_c']:.2f} °C (the mean of the "
                 f"57 training\nlabels) for every sequence scores MAE {c['mae']:.3f} °C "
                 f"[{c['ci'][0]:.3f}, {c['ci'][1]:.3f}]. Both zero-shot rows sit on\nthat line, "
                 "and their predictions vary by under 0.9 °C across the 396 test sequences\n"
                 f"(test Tm SD is {c['test_sd_c']:.2f} °C). The transfer therefore carries the "
                 "population mean and\nnothing sequence-specific: more general-protein data "
                 "lowered the in-domain error\n(6.70 to 5.42 °C) without improving the nanobody "
                 "prediction at all.\n")
        fh.write("\n## How to read the intervals\n\n")
        fh.write("Fig. 2-protocol conditions have 8 subset replicates, so their intervals "
                 "resample\nsubsets and test proteins. FEP is one 24-model ensemble, so its "
                 "interval resamples\ntest proteins only, paired against its own baseline. The "
                 "two-way interval is wider\nbecause it also carries replicate variance; the two "
                 "are not interchangeable. Both\nbaselines agree to "
                 f"{provenance['tmonly_gap_c']} °C, which is what lets one figure carry both.\n")
        fh.write("\n## Limitations\n\n")
        fh.write("- Multitask conditions stop at n = 10,000 (decision of 2026-11-08). The full "
                 "pools\n  are 22,218 Meltome and 389,068 MegaScale sequences; the measured "
                 "estimate in\n  results/rev_e5_cost_estimate/ puts 24 fits at those sizes at "
                 "7–33 and 114–557\n  GPU-hours, so neither was run. Nothing here says what the "
                 "full pools would give.\n")
        fh.write("- Hyperparameters are SHARED_HP[frozen] for every E5 condition, not "
                 "re-searched\n  per condition, so a condition that would profit from different "
                 "regularisation is\n  not shown at its best.\n")
        fh.write("- Meltome Atlas Tm comes from thermal proteome profiling in lysates and "
                 "cells, not\n  from purified protein, and its distribution sits ≈17 °C below "
                 "the nanobodies'.\n")
        md = provenance["meltome_repeated_sequences"]
        fh.write(f"- Data (i) rows are measurements, not sequences: {md}. The repeats carry\n"
                 "  conflicting labels, so the auxiliary task is noisier than its row count "
                 "suggests,\n  and n counts labels rather than distinct sequences. The pools "
                 "are used as built;\n  a deduplicated sensitivity run has not been done.\n")
        fh.write("- Frozen encoder only (REVISE.md). A fine-tuned encoder might transfer "
                 "differently.\n")
        fh.write("\n## Provenance\n\n")
        for k, v in provenance.items():
            fh.write(f"- **{k}**: {v}\n")

    with open(os.path.join(OUT, "figure_source_data.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure", "panel", "encoder", "condition", "n", "value",
                    "ci_lo", "ci_hi", "quantity", "interval_kind"])
        for r in rows:
            n = "" if r["n"] is None else r["n"]
            w.writerow(["rev_e5_fig_r5a", "a", REG, r["condition"].replace("$_m$", "m"),
                        n, fmt(r["abs"][0], 4), fmt(r["abs"][1], 4), fmt(r["abs"][2], 4),
                        "absolute MAE (°C)", r["interval"]])
            if r.get("delta"):
                d = r["delta"]
                w.writerow(["rev_e5_fig_r5b", "a", REG,
                            r["condition"].replace("$_m$", "m"), n, fmt(d[0], 4),
                            fmt(d[1], 4), fmt(d[2], 4), "ΔMAE vs Tm-only (°C)",
                            r["interval"]])
    for name in ("results_table.csv", "results_table.md", "zeroshot_detail.csv",
                 "figure_source_data.csv"):
        print(f"  wrote {os.path.relpath(os.path.join(OUT, name), REPO)}")


# ------------------------------------------------------------------- main ----
def main() -> None:
    print("Checking every E5 unit kept the Fig. 2 protocol...")
    runs = check_e5_runs()
    print(f"  {len(runs)} units, hp == SHARED_HP[{REG}] = {HP_REF}")
    for exp, info in sorted(runs.items()):
        print(f"  {exp:48} MAX_LENGTH {info['max_length']:>4}  "
              f"MAE {info['mae_mean']:.3f}")

    print("Checking the external pools do not touch the nanobody splits...")
    overlap = check_no_test_overlap()
    for fname, info in overlap.items():
        print(f"  {fname}: {info['n_unique_sequences']:,} unique sequences, "
              f"0 shared with train/val/test")

    print("Checking E5 used the manuscript's Tm splits, not an E4 resplit...")
    splits = check_nanobody_splits()
    for name in ("train", "val", "test"):
        print(f"  {splits[name]['file']}: {splits[name]['n_rows']} rows, "
              f"sha256 {splits[name]['sha256_16']}")
    print("  unmodified relative to HEAD; the 8 subsets per point are auxiliary-label "
          "draws, not nanobody splits")

    print("Accounting for repeated sequences in the pools...")
    dups = check_pool_duplicates()
    for fname, info in dups.items():
        print(f"  {fname}: {info['n_rows']:,} rows, "
              f"{info['n_distinct_sequences']:,} distinct; "
              f"{info['n_sequences_repeated']:,} sequences repeated "
              f"({info['frac_duplicate_rows']:.1%} of rows), within-sequence label SD "
              f"median {info['within_sequence_label_sd_median']}")

    print("Checking the two protocols' Tm-only baselines agree...")
    base = check_baselines()
    print(f"  Fig. 2 {base['tmonly_fig2_mae']:.3f} °C vs Fig. 3 "
          f"{base['tmonly_fig3_mae']:.3f} °C (gap {base['gap_c']:.4f})")

    print("Bootstrapping...")
    data = collect()

    print("Figures:")
    fig_r5a(data)
    fig_r5b(data)

    rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                         capture_output=True, text=True).stdout.strip()
    provenance = {
        "git_commit": rev,
        "encoder_mode": REG,
        "protocol": "Fig. 2 data-design protocol; hp from run_design_comparison.SHARED_HP",
        "hyperparameters": ", ".join(f"{k}={v}" for k, v in HP_REF.items()),
        "replicates": "8 nested-prefix subsets × 3 model seeds = 24 fits per point",
        "bootstrap": f"{N_BOOT:,} resamples, seeded, percentile CI {PCT}",
        "evaluation_split": "data/nbbench/test.csv, 396 sequences",
        "tm_splits": ("the manuscript's tracked splits, unmodified: "
                      + ", ".join(f"{k} {splits[k]['n_rows']} "
                                  f"(sha256 {splits[k]['sha256_16']})"
                                  for k in ("train", "val", "test"))
                      + "; no E4 resplit is used, and the 8 subsets per point are "
                        "auxiliary-label draws, not nanobody splits"),
        "tmonly_gap_c": f"{base['gap_c']:.4f}",
        "label_pools": ", ".join(f"{pool} ({rows:,} rows)" for pool, rows in
                                 sorted({(p["pool"], p["pool_rows"])
                                         for p in runs.values()})),
        "max_length": "1024 for Meltome conditions, 160 for MegaScale and all tracked results",
        "cost_estimate": "results/rev_e5_cost_estimate/",
        "meltome_repeated_sequences": (
            f"{dups['meltome_mixed_train.csv']['n_rows']:,} rows cover "
            f"{dups['meltome_mixed_train.csv']['n_distinct_sequences']:,} distinct "
            f"sequences ({dups['meltome_mixed_train.csv']['frac_duplicate_rows']:.1%} "
            "repeats, within-sequence Tm SD median "
            f"{dups['meltome_mixed_train.csv']['within_sequence_label_sd_median']} °C)"),
    }
    write_tables(data, provenance)

    summary = {
        "experiment": "E5", "encoder_mode": REG, "provenance": provenance,
        "baselines": base, "runs": runs, "pool_overlap": overlap,
        "pool_duplicates": dups,
        "zeroshot": data["zeroshot"], "constant_predictor": data["constant"],
        "table": [{"condition": r["condition"].replace("$_m$", "m"),
                   "protocol": r["protocol"], "n": r["n"],
                   "mae": r["abs"][0], "mae_ci": [r["abs"][1], r["abs"][2]],
                   "dmae": r["delta"][0] if r.get("delta") else None,
                   "dmae_ci": list(r["delta"][1:]) if r.get("delta") else None,
                   "verdict": r.get("verdict"), "interval": r["interval"]}
                  for r in data["rows"]],
    }
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=2)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'summary.json'), REPO)}")

    print("\nΔMAE vs Tm-only at matched label counts:")
    for n in (320, 640, 10000):
        for r in data["rows"]:
            if r["n"] == n and r.get("delta"):
                d = r["delta"]
                print(f"  n={n:>6}  {r['condition'].replace('$_m$','m'):42} "
                      f"{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]  {r['verdict']}")


if __name__ == "__main__":
    main()
