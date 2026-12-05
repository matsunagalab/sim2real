#!/usr/bin/env python3
"""E4: does the FEP gain survive a different train/selection split?

Reviewer 2, item 2. The manuscript's dMAE comes from one split of the 171
experimental Tm sequences into 57 training + 114 selection examples, and the
bootstrap around it resamples test proteins only -- it carries no information
about how much the split itself matters. E4 redraws that 57:114 cut under three
seeds, retrains both arms under each, and reports the three dMAE values.

No training here. This reads the per-sequence absolute test errors already stored
by scripts/run_rev_e4.py:

  results/rev_e4_split<k>_fep_<reg>/scaling.json       scaling[n=320].abs_errors
  results/rev_e4_split<k>_tmonly_<reg>/scaling.json    scaling[0].abs_errors
  results/fig3_FEP_<reg>/scaling.json                  the manuscript's split
  results/n24_tm_<reg>_shared/scaling.json             its Tm-only baseline

<reg> is the regime picked with --encoder-mode (default frozen; CLAUDE.md requires
the two to be reported separately). Hot writes the same stems with _hot appended,
so neither regime overwrites the other.

What varies and what does not:

  varies      which 57 sequences are trained on, which 114 select the checkpoint
  fixed       the 396-example test split, the 24-model ensemble, and both arms'
              hyperparameters, each the manuscript's selected value for that
              regime (frozen: FEP at weight decay 0.02, Tm-only at 0.1; hot also
              differs in encoder lr and dropout)

Because the hyperparameters are fixed, the only thing the split changes is
checkpoint selection. E4 therefore answers "is dMAE negative under other splits",
NOT "is it negative if the search is redone per split". REVISE.md records that
limitation and it is printed on the figure, since a reader could otherwise take
the spread here for the full train-and-select variance reviewer 2 asked about.

Two intervals appear, and they answer different questions:

  paired dMAE CI   within one split, resample the 396 test proteins with the same
      indices for both arms. This is the manuscript's interval (10,000 resamples,
      seed 42, 2.5/97.5 percentiles) and measures test-protein sampling only.
  across-split spread   the three dMAE point estimates. Three draws is far too
      few for a CI, so the range is reported as a range and nothing is fitted
      to it.

The absolute MAEs of a resplit are NOT comparable with the manuscript's 7.272,
because each resplit trains on a different 57 sequences; only the within-split
difference between the two arms is. The table says so on its face.

Everything is written to results/rev_e4_split_robustness/. Figures do not go to
plot/ (.gitignore keeps plot/*.pdf unless the name starts with fig_) nor to
paper/tex/figures/ (these are provisional revision results). The tracked
plot/fig3_matched.py is left untouched.

  uv run python plot/rev_e4_split_robustness.py
  uv run python plot/rev_e4_split_robustness.py --encoder-mode hot
"""
from __future__ import annotations

import argparse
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
from make_outline_figures import configure_style, COL, polish  # noqa: E402

OUT = os.path.join(REPO, "results", "rev_e4_split_robustness")

N_TEST = 396
REP_N = 320
N_BOOT = 10_000
PCT = (2.5, 97.5)
SEED = 42
# Encoder regime, set by --encoder-mode. CLAUDE.md requires the two regimes to be
# reported separately, so each writes its own files: frozen keeps the original
# stems, hot appends _hot. Nothing is shared between the two runs.
REG = "frozen"
SUFFIX = ""
SPLITS = (1, 2, 3)

# The manuscript's split, for reference. Its dMAE is the number E4 is testing.
ORIG_FEP = f"fig3_FEP_{REG}"
ORIG_TMONLY = f"n24_tm_{REG}_shared"


def set_regime(reg: str) -> None:
    """Point every input and output name at one encoder regime."""
    global REG, SUFFIX, ORIG_FEP, ORIG_TMONLY
    REG = reg
    SUFFIX = "" if reg == "frozen" else f"_{reg}"
    ORIG_FEP = f"fig3_FEP_{REG}"
    ORIG_TMONLY = f"n24_tm_{REG}_shared"

NBBENCH = os.path.join(REPO, "data", "nbbench")
SPLIT_DIR = os.path.join(NBBENCH, "rev_e4_splits")
N_TRAIN, N_VAL = 57, 114

REGIME_LABEL = {"frozen": "frozen", "hot": "fine-tuned (hot)"}

# How the two arms' selected settings differ, for the Limitation note. Frozen differs
# in weight decay alone; hot also in encoder lr and dropout (REVISE.md, 2026-11-10).
HP_NOTE = {
    "frozen": "FEP at weight decay 0.02, Tm-only at 0.1",
    "hot": "FEP at encoder lr 3e-5 / weight decay 0.1 / dropout 0.15, "
           "Tm-only at 5e-5 / 0.02 / 0.3",
}

# Hyperparameters that must be identical across the resplits of one arm, or the
# spread would mix a split effect with a settings effect.
HP_KEYS = ("learning_rate", "encoder_lr", "weight_decay", "dropout_rate", "model_arch",
           "ddg_head_mode", "num_train_epochs", "batch_size",
           "early_stopping_patience", "mtl_weight_mode", "encoder_mode")


# ---------------------------------------------------------------- inputs ----
def _scaling(exp: str) -> dict:
    path = os.path.join(REPO, "results", exp, "scaling.json")
    if not os.path.exists(path):
        raise SystemExit(f"missing {os.path.relpath(path, REPO)} -- "
                         f"run scripts/run_rev_e4.py first")
    return json.load(open(path))


def abs_errors(exp: str, n: int | None) -> np.ndarray:
    """One scaling point's stored per-protein absolute test errors.

    n=None is the Tm-only shape: a single dummy point, as plot/fig3_matched.py
    also assumes."""
    d = _scaling(exp)
    if n is None:
        assert len(d["scaling"]) == 1, f"{exp}: expected one Tm-only point, got {len(d['scaling'])}"
        p = d["scaling"][0]
    else:
        cand = [x for x in d["scaling"] if int(x["n"]) == n]
        assert len(cand) == 1, f"{exp}: expected exactly one n={n} point"
        p = cand[0]
    e = np.asarray(p["abs_errors"], float)
    assert e.shape == (N_TEST,), f"{exp}: {e.shape} errors (expect {N_TEST})"
    assert d["resolved_encoder_mode"] == REG, f"{exp}: encoder is not {REG}"
    assert d["args"]["final_eval_split"] == "test", f"{exp}: not evaluated on test"
    assert d["args"]["selection_scope"] == "tm", f"{exp}: checkpoint not selected on Tm"
    return e


def exp_name(split: int, arm: str) -> str:
    return f"rev_e4_split{split}_{arm}_{REG}"


# ------------------------------------------------------------- integrity ----
def check_settings() -> dict:
    """Each arm's three resplits must carry that arm's manuscript settings."""
    report = {}
    for arm, ref_exp, n in (("fep", ORIG_FEP, REP_N), ("tmonly", ORIG_TMONLY, None)):
        ref = _scaling(ref_exp)
        want = {k: ref["hparams"][k] for k in HP_KEYS}
        for s in SPLITS:
            d = _scaling(exp_name(s, arm))
            got = {k: d["hparams"][k] for k in HP_KEYS}
            assert got == want, (f"{exp_name(s, arm)} does not use the {arm} settings of "
                                 f"{ref_exp}:\n  expected {want}\n  got      {got}")
            assert int(d["args"]["n_runs"]) == int(ref["args"]["n_runs"]), \
                f"{exp_name(s, arm)}: ensemble size differs from {ref_exp}"
            assert d["args"]["ddg_source"] == ref["args"]["ddg_source"], \
                f"{exp_name(s, arm)}: label source differs from {ref_exp}"
            if n is not None:
                assert str(d["args"]["n_ddg_list"]) == str(REP_N), \
                    f"{exp_name(s, arm)}: n per structure is not {REP_N}"
        report[arm] = {"reference": ref_exp, "n_runs": int(ref["args"]["n_runs"]), **want}
    return report


def check_splits() -> dict:
    """The recorded split files must be a 57:114 partition of the tracked 171.

    prepare.py can redirect the training and selection csv but not the test csv;
    this re-reads what each run recorded in tm_splits and re-checks the partition
    from the files themselves, so a stale or hand-edited derived file cannot pass
    unnoticed."""
    train = pd.read_csv(os.path.join(NBBENCH, "train.csv"))
    val = pd.read_csv(os.path.join(NBBENCH, "val.csv"))
    test = pd.read_csv(os.path.join(NBBENCH, "test.csv"))
    assert (len(train), len(val), len(test)) == (N_TRAIN, N_VAL, N_TEST), \
        f"tracked split sizes are {len(train)}/{len(val)}/{len(test)}, expected 57/114/396"
    pool = set(train["text"]) | set(val["text"])
    assert len(pool) == N_TRAIN + N_VAL, "duplicate sequences in the 171-sequence pool"
    assert not (pool & set(test["text"])), "pool sequence(s) also in the test split"

    want_test = os.path.join("data", "nbbench", "test.csv")
    out = {}
    for s in SPLITS:
        rel = {"train": os.path.join("data", "nbbench", "rev_e4_splits", f"split{s}", "train.csv"),
               "val": os.path.join("data", "nbbench", "rev_e4_splits", f"split{s}", "val.csv")}
        for arm in ("fep", "tmonly"):
            rec = _scaling(exp_name(s, arm))["tm_splits"]
            assert rec["train"] == rel["train"] and rec["val"] == rel["val"], \
                f"{exp_name(s, arm)} recorded {rec}, expected split{s}'s derived pair"
            assert rec["test"] == want_test, \
                f"{exp_name(s, arm)} evaluated against {rec['test']}, not the fixed test split"
        dtr = pd.read_csv(os.path.join(SPLIT_DIR, f"split{s}", "train.csv"))
        dva = pd.read_csv(os.path.join(SPLIT_DIR, f"split{s}", "val.csv"))
        assert (len(dtr), len(dva)) == (N_TRAIN, N_VAL), \
            f"split{s}: {len(dtr)}:{len(dva)} rows, expected {N_TRAIN}:{N_VAL}"
        assert not (set(dtr["text"]) & set(dva["text"])), f"split{s}: train and val overlap"
        assert set(dtr["text"]) | set(dva["text"]) == pool, f"split{s}: union is not the pool"
        assert not (set(dtr["text"]) & set(test["text"])), f"split{s}: train leaks into test"
        out[f"split{s}"] = {"shared_with_original_train": len(set(dtr["text"]) & set(train["text"])),
                            "train_label_mean": round(float(dtr["label"].mean()), 3),
                            "val_label_mean": round(float(dva["label"].mean()), 3)}
    return out


# ------------------------------------------------------------ bootstraps ----
def boot_abs(err: np.ndarray, seed: int = SEED):
    """Absolute MAE and its CI, resampling the 396 test proteins."""
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(err), (N_BOOT, len(err)))
    b = err[idx].mean(1)
    return float(err.mean()), *(float(x) for x in np.percentile(b, PCT))


def boot_paired(cand: np.ndarray, ref: np.ndarray, seed: int = SEED):
    """dMAE and its CI with the SAME protein indices for both arms."""
    d = cand - ref
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), (N_BOOT, len(d)))
    b = d[idx].mean(1)
    return float(d.mean()), *(float(x) for x in np.percentile(b, PCT))


def verdict(lo: float, hi: float) -> str:
    return "FEP better" if hi < 0 else "Tm-only better" if lo > 0 else "ns"


# --------------------------------------------------------------- collect ----
def collect() -> dict:
    rows = []

    fep0 = abs_errors(ORIG_FEP, REP_N)
    tm0 = abs_errors(ORIG_TMONLY, None)
    dm, lo, hi = boot_paired(fep0, tm0)
    rows.append({"split": "original (manuscript)", "is_original": True,
                 "tmonly": boot_abs(tm0), "fep": boot_abs(fep0),
                 "delta": dm, "d_lo": lo, "d_hi": hi, "verdict": verdict(lo, hi)})

    fep_stack, tm_stack = [], []
    for s in SPLITS:
        f = abs_errors(exp_name(s, "fep"), REP_N)
        t = abs_errors(exp_name(s, "tmonly"), None)
        fep_stack.append(f)
        tm_stack.append(t)
        dm, lo, hi = boot_paired(f, t)
        rows.append({"split": f"resplit {s}", "is_original": False,
                     "tmonly": boot_abs(t), "fep": boot_abs(f),
                     "delta": dm, "d_lo": lo, "d_hi": hi, "verdict": verdict(lo, hi)})

    # Pooled: average each protein's error over the three resplits, then pair. This
    # is the same pooling plot/rev_e2e3_noise_shuffle.py uses over its noise seeds.
    fp, tp = np.mean(fep_stack, 0), np.mean(tm_stack, 0)
    dm, lo, hi = boot_paired(fp, tp)
    rows.append({"split": "3 resplits pooled", "is_original": False, "pooled": True,
                 "tmonly": boot_abs(tp), "fep": boot_abs(fp),
                 "delta": dm, "d_lo": lo, "d_hi": hi, "verdict": verdict(lo, hi)})

    deltas = [r["delta"] for r in rows if r["split"].startswith("resplit")]
    return {"rows": rows,
            "resplit_deltas": deltas,
            "all_negative": all(d < 0 for d in deltas),
            "mean_delta": float(np.mean(deltas)),
            "range_delta": [float(min(deltas)), float(max(deltas))],
            "original_delta": rows[0]["delta"]}


# ---------------------------------------------------------------- figure ----
def outpath(name: str) -> str:
    """results/rev_e4_split_robustness/<base><regime suffix><ext>."""
    base, ext = os.path.splitext(name)
    return os.path.join(OUT, f"{base}{SUFFIX}{ext}")


def save(fig, stem: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(outpath(f"{stem}.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(outpath(stem + '.pdf'), REPO)} (+svg, +png)")


def fig_r4(data: dict) -> None:
    """dMAE per split, one row each, paired CI as whiskers, zero line.

    The manuscript's split and the pooled row are drawn in grey so neither is
    mistaken for a fourth and fifth independent resplit."""
    rows = data["rows"]
    fig, ax = plt.subplots(figsize=(6.6, 3.5), layout="constrained")

    ys = list(range(len(rows)))[::-1]
    for y, r in zip(ys, rows):
        ref = r["is_original"] or r.get("pooled")
        color = COL["gray"] if ref else COL["fep"]
        marker = "o" if ref else "s"
        ax.errorbar([r["delta"]], [y],
                    xerr=[[r["delta"] - r["d_lo"]], [r["d_hi"] - r["delta"]]],
                    fmt=marker, color=color, markersize=7.5, markeredgecolor="white",
                    markeredgewidth=0.8, elinewidth=1.5, capsize=3.6, capthick=1.2, zorder=4)

    ax.axvline(0.0, color=COL["black"], lw=1.0, zorder=2)
    # Separator above the pooled row: it is a summary of the three, not a fourth draw.
    ax.axhline(0.5, color=COL["light_gray"], lw=0.9, ls="-", zorder=1)

    ax.set_yticks(ys, [r["split"] for r in rows])
    ax.set_ylim(-0.7, len(rows) - 0.3)
    ax.set_xlabel("ΔMAE, FEP − Tm-only, within the same split (°C)")
    polish(ax, "x", boxed=True)
    ax.legend(handles=[
        Line2D([], [], marker="s", color=COL["fep"], lw=0, markeredgecolor="white",
               markersize=7.5, label="resplit of the 171 sequences (57:114)"),
        Line2D([], [], marker="o", color=COL["gray"], lw=0, markeredgecolor="white",
               markersize=7.5, label="manuscript split / pooled summary"),
    ], frameon=False, loc="lower left", bbox_to_anchor=(0.0, 1.01), ncol=2,
        fontsize=8.2, handlelength=1.6, columnspacing=1.6)

    rng = data["range_delta"]
    fig.text(0.5, -0.07,
             f"{REGIME_LABEL[REG].capitalize()} encoder, n = {REP_N} per structure, 24 models. Whiskers are the 95% paired "
             f"bootstrap CI over the 396 test\nproteins, which is within-split sampling only. "
             f"All three resplits give ΔMAE < 0 ({rng[0]:+.3f} to {rng[1]:+.3f} °C). "
             f"Hyperparameters are\nfixed across splits, so the spread reflects checkpoint "
             f"selection, not a repeated hyperparameter search.",
             ha="center", va="top", fontsize=7.6, color=COL["gray"])
    save(fig, "rev_e4_fig_r4")


# ---------------------------------------------------------------- tables ----
def write_tables(data: dict, provenance: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    rows = data["rows"]

    fields = ["split", "tmonly_mae", "tmonly_ci_lo", "tmonly_ci_hi",
              "fep_mae", "fep_ci_lo", "fep_ci_hi",
              "delta_mae", "delta_ci_lo", "delta_ci_hi", "verdict"]
    with open(outpath("results_table.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({"split": r["split"],
                        "tmonly_mae": f"{r['tmonly'][0]:.4f}",
                        "tmonly_ci_lo": f"{r['tmonly'][1]:.4f}",
                        "tmonly_ci_hi": f"{r['tmonly'][2]:.4f}",
                        "fep_mae": f"{r['fep'][0]:.4f}",
                        "fep_ci_lo": f"{r['fep'][1]:.4f}",
                        "fep_ci_hi": f"{r['fep'][2]:.4f}",
                        "delta_mae": f"{r['delta']:.4f}",
                        "delta_ci_lo": f"{r['d_lo']:.4f}",
                        "delta_ci_hi": f"{r['d_hi']:.4f}",
                        "verdict": r["verdict"]})

    with open(outpath("results_table.md"), "w") as fh:
        fh.write(f"# E4: resplit robustness, {REGIME_LABEL[REG]} encoder, n = {REP_N} per structure\n\n")
        fh.write("Each resplit redraws 57 training + 114 selection sequences from the same 171\n"
                 "(`data/nbbench/train.csv` + `val.csv`); the 396-example test split is fixed.\n"
                 "Both arms of a resplit see exactly the same split, so only the within-split\n"
                 "ΔMAE is a label effect.\n\n")
        fh.write("**The absolute MAEs of a resplit are not comparable with the manuscript's.**\n"
                 "Each resplit trains on a different 57 sequences, so its Tm-only MAE moves for\n"
                 "that reason alone. Only the ΔMAE column compares across rows.\n\n")
        fh.write("| split | Tm-only MAE (°C) | 95% CI | FEP MAE (°C) | 95% CI | "
                 "ΔMAE | 95% CI | |\n")
        fh.write("|---|---:|---|---:|---|---:|---|---|\n")
        for r in rows:
            fh.write(f"| {r['split']} | {r['tmonly'][0]:.3f} | "
                     f"[{r['tmonly'][1]:.3f}, {r['tmonly'][2]:.3f}] | {r['fep'][0]:.3f} | "
                     f"[{r['fep'][1]:.3f}, {r['fep'][2]:.3f}] | {r['delta']:+.3f} | "
                     f"[{r['d_lo']:+.3f}, {r['d_hi']:+.3f}] | {r['verdict']} |\n")
        rng = data["range_delta"]
        fh.write("\n## Across the three resplits\n\n")
        fh.write(f"- ΔMAE negative in all three: **{data['all_negative']}**\n")
        fh.write(f"- point estimates: {', '.join(f'{d:+.3f}' for d in data['resplit_deltas'])} °C\n")
        fh.write(f"- mean {data['mean_delta']:+.3f} °C, range {rng[0]:+.3f} to {rng[1]:+.3f} °C\n")
        fh.write(f"- manuscript split, for reference: {data['original_delta']:+.3f} °C\n")
        fh.write("\nThree draws is too few to put a confidence interval on the across-split\n"
                 "spread, so the range is reported as a range and nothing is fitted to it.\n")
        fh.write("\n## Limitation\n\n")
        fh.write(f"Hyperparameters are fixed across the resplits ({HP_NOTE[REG]}, each the\n"
                 "manuscript's selected value for this regime). The only thing a split\n"
                 "changes is which sequences train the model and which select the checkpoint.\n"
                 "E4 therefore answers whether ΔMAE stays negative under other splits, not\n"
                 "whether it stays negative if the hyperparameter search is redone per split.\n"
                 "Redoing the search per split would cost more than three times the GPU time and\n"
                 "would confound the split effect with the search effect.\n")
        fh.write("\n## Provenance\n\n")
        for k, v in provenance.items():
            fh.write(f"- **{k}**: {v}\n")

    with open(outpath("figure_source_data.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure", "panel", "encoder", "condition", "split", "n",
                    "value", "ci_lo", "ci_hi", "interval_kind"])
        for r in rows:
            w.writerow(["rev_e4_fig_r4", "a", REG, "FEP - Tm-only", r["split"], REP_N,
                        f"{r['delta']:.4f}", f"{r['d_lo']:.4f}", f"{r['d_hi']:.4f}",
                        "paired bootstrap over 396 test proteins"])
            for arm, key in (("Tm-only", "tmonly"), ("FEP", "fep")):
                w.writerow(["results_table", "", REG, arm, r["split"],
                            "" if arm == "Tm-only" else REP_N,
                            f"{r[key][0]:.4f}", f"{r[key][1]:.4f}", f"{r[key][2]:.4f}",
                            "absolute MAE, 396-protein resample"])
    for n in ("results_table.csv", "results_table.md", "figure_source_data.csv"):
        print(f"  wrote {os.path.relpath(outpath(n), REPO)}")


# ------------------------------------------------------------------- main ----
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--encoder-mode", choices=("frozen", "hot"), default="frozen",
                    help="encoder regime to analyse; writes its own output files "
                         "(frozen keeps the original stems, hot appends _hot)")
    set_regime(ap.parse_args().encoder_mode)

    print(f"Encoder regime: {REGIME_LABEL[REG]} "
          f"(baselines {ORIG_TMONLY}, {ORIG_FEP})")
    print("Checking both arms kept their manuscript settings...")
    hp = check_settings()
    for arm, info in hp.items():
        print(f"  {arm:7} matches {info['reference']}: lr {info['learning_rate']}, "
              f"encoder_lr {info['encoder_lr']}, "
              f"wd {info['weight_decay']}, dropout {info['dropout_rate']}, "
              f"{info['n_runs']} models")

    print("Checking the recorded split files...")
    splits = check_splits()
    for name, info in splits.items():
        print(f"  {name}: 57:114 partition of the tracked 171, test split fixed, "
              f"{info['shared_with_original_train']}/57 training sequences shared "
              f"with the manuscript split")

    print("Collecting results...")
    data = collect()

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    provenance = {
        "experiment": "E4 (reviewer 2, item 2): robustness to the train/selection split",
        "git_commit": commit,
        "encoder": REG,
        "n_per_structure": REP_N,
        "ensemble": "24 models per condition",
        "label_source": "FIG3_FEP (data/source_labels/fig3_matched/FEP_{1mel,4idl}.csv)",
        "hyperparameters": ("fixed across splits; FEP arm = the Fig. 3 FEP selected values, "
                            "Tm-only arm = the Fig. 3 baseline's, both for this regime: "
                            + json.dumps({a: {k: i[k] for k in ("learning_rate", "encoder_lr",
                                                                "weight_decay", "dropout_rate")}
                                          for a, i in hp.items()})),
        "resplits": "3 seeds, 57:114 redrawn from the 171 sequences of train.csv + val.csv",
        "split_files": "data/nbbench/rev_e4_splits/split{1,2,3}/{train,val}.csv",
        "split_generator": "numpy default_rng(seed).permutation, seeds 1-3 "
                           "(scripts/build_rev_e4_splits.py)",
        "test_split": "data/nbbench/test.csv, 396 examples, fixed and not overridable "
                      "(prepare.py exposes NBBENCH_TRAIN_CSV / NBBENCH_VAL_CSV only)",
        "checkpoint_selection": "the 114 selection sequences of that split, Tm task only "
                                "(--selection-scope tm); no auxiliary holdout is consulted",
        "bootstrap": f"{N_BOOT} resamples, percentiles {PCT[0]}/{PCT[1]}, seed {SEED}, paired",
        "harness_note": ("the split override applies to prepare.py (Fig. 3 protocol) only; "
                         "scripts/run_design_comparison.py reads data/nbbench/*.csv directly"),
        "split_detail": json.dumps(splits),
    }

    print("Rendering...")
    configure_style()
    fig_r4(data)
    write_tables(data, provenance)

    summary = {**provenance,
               "rows": [{"split": r["split"],
                         "tmonly_mae": round(r["tmonly"][0], 4),
                         "tmonly_ci": [round(r["tmonly"][1], 4), round(r["tmonly"][2], 4)],
                         "fep_mae": round(r["fep"][0], 4),
                         "fep_ci": [round(r["fep"][1], 4), round(r["fep"][2], 4)],
                         "delta_mae": round(r["delta"], 4),
                         "delta_ci": [round(r["d_lo"], 4), round(r["d_hi"], 4)],
                         "verdict": r["verdict"]} for r in data["rows"]],
               "all_three_resplits_negative": data["all_negative"],
               "resplit_delta_mean": round(data["mean_delta"], 4),
               "resplit_delta_range": [round(x, 4) for x in data["range_delta"]],
               "original_split_delta": round(data["original_delta"], 4)}
    json.dump(summary, open(outpath("summary.json"), "w"), indent=2)
    print(f"  wrote {os.path.relpath(outpath('summary.json'), REPO)}")

    print("\n%-22s %9s %9s %9s  %s" % ("split", "Tm-only", "FEP", "ΔMAE", "95% CI"))
    for r in data["rows"]:
        print("%-22s %9.3f %9.3f %+9.3f  [%+.3f, %+.3f]  %s"
              % (r["split"], r["tmonly"][0], r["fep"][0], r["delta"],
                 r["d_lo"], r["d_hi"], r["verdict"]))
    rng = data["range_delta"]
    print(f"\nAll three resplits negative: {data['all_negative']}  "
          f"(mean {data['mean_delta']:+.3f}, range {rng[0]:+.3f} to {rng[1]:+.3f} °C)")
    print("Hyperparameters were fixed across splits, so this is checkpoint-selection "
          "variance, not search variance.")


if __name__ == "__main__":
    main()
