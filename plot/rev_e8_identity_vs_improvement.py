#!/usr/bin/env python3
"""E8: does the FEP gain depend on how close a test nanobody is to 1MEL/4IDL?

Reviewer 1 (vi), discussion part: the auxiliary labels come from two scaffolds, so
why should they help across a panel of unrelated nanobodies? If the improvement is
flat in sequence identity, the shared VHH framework is doing the work. If only the
sequences near 1MEL or 4IDL improve, the effect is local and the discussion has to
be rewritten.

Full-length identity only. Framework-versus-CDR panels were dropped on 2026-11-07
(REVISE.md E8) so the result does not also rest on a region definition; the cost is
that this analysis cannot say whether a gain comes from the framework or the CDRs.

No training. Inputs are the per-sequence absolute test errors already stored in the
tracked results, and the two wild-type scaffolds:

  results/n24_tm_<reg>_shared/scaling.json    Tm-only, scaling[0].abs_errors   (396,)
  results/fig3_FEP_<reg>/scaling.json         FEP, scaling[n=320].abs_errors   (396,)
  data/nbbench/test.csv                       the 396 sequences, same row order
  data/md/study_qvalue_fep400k_{1mel,4idl}.csv  mutant sequences -> wild type

Improvement is defined as abs_err(Tm-only) - abs_err(FEP) per test sequence, so
POSITIVE means FEP reduced that sequence's error.

The wild types are not stored anywhere as such, so they are recovered by taking the
per-position majority residue over the single-mutant sequences and then checking
that every mutant differs from the result at exactly one position -- which it does
for all 431 (1MEL) and 406 (4IDL) rows, and for the 421/389 variants Fig. 3 trains
on. That check is the proof the reconstruction is right, so it is an assertion.

Identity uses a global Needleman-Wunsch alignment written out below rather than a
library, to avoid adding a dependency to pyproject.toml for one alignment. Scoring
is match +1, mismatch -1, linear gap -1. Two identities are reported because both
conventions are in use and the choice should be visible rather than buried:

  identity_alignment  identical columns / aligned columns, terminal gaps included
  identity_shorter    identical columns / length of the shorter sequence

The figure and the correlations use identity_alignment.

  uv run python plot/rev_e8_identity_vs_improvement.py
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from collections import Counter

import numpy as np
from scipy.stats import spearmanr
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
from make_outline_figures import configure_style, COL, polish, panel_label  # noqa: E402

OUT = os.path.join(REPO, "results", "rev_e8_identity_vs_improvement")

N_TEST = 396
REP_N = 320
N_BOOT = 10_000
PCT = (2.5, 97.5)
BOOT_SEED = 42
REGIMES = ("frozen", "hot")
REG_TITLE = {"frozen": "Frozen encoder", "hot": "Fine-tuned encoder"}
SCAFFOLDS = ("1mel", "4idl")

MATCH, MISMATCH, GAP = 1.0, -1.0, -1.0

# Sequences at or above this identity are reported separately: if only a handful
# sit there, the correlation cannot speak to the near-scaffold regime at all.
HIGH_IDENTITY = 0.80


# ------------------------------------------------------------ wild types ----
def wild_type(scaffold: str) -> tuple[str, int]:
    """Recover a scaffold's wild-type sequence from its single-mutant sequences."""
    path = os.path.join(REPO, "data", "md", f"study_qvalue_fep400k_{scaffold}.csv")
    with open(path, encoding="utf-8-sig") as fh:
        seqs = [r["seq"] for r in csv.DictReader(fh)]
    lengths = {len(s) for s in seqs}
    assert len(lengths) == 1, f"{scaffold}: mixed sequence lengths {sorted(lengths)}"
    n = lengths.pop()
    wt = "".join(Counter(s[i] for s in seqs).most_common(1)[0][0] for i in range(n))
    for s in seqs:
        d = sum(1 for a, b in zip(s, wt) if a != b)
        assert d == 1, f"{scaffold}: a sequence differs from the recovered WT at {d} positions"
    # The variants Fig. 3 actually trains on must sit on the same wild type.
    f3 = os.path.join(REPO, "data", "source_labels", "fig3_matched", f"FEP_{scaffold}.csv")
    with open(f3, encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            d = sum(1 for a, b in zip(r["seq"], wt) if a != b)
            assert len(r["seq"]) == n and d == 1, \
                f"{scaffold}: a Fig. 3 variant differs from the recovered WT at {d} positions"
    return wt, len(seqs)


# ------------------------------------------------------------- alignment ----
def align_identity(a: str, b: str) -> tuple[float, float, int, int]:
    """Global Needleman-Wunsch alignment; return the two identity conventions.

    Returns (identity_alignment, identity_shorter, n_identical, n_columns).
    """
    la, lb = len(a), len(b)
    score = np.empty((la + 1, lb + 1))
    # 0 = diagonal, 1 = up (gap in b), 2 = left (gap in a)
    ptr = np.zeros((la + 1, lb + 1), dtype=np.int8)
    score[0, :] = GAP * np.arange(lb + 1)
    score[:, 0] = GAP * np.arange(la + 1)
    ptr[0, 1:] = 2
    ptr[1:, 0] = 1

    av = np.frombuffer(a.encode(), dtype=np.uint8)
    bv = np.frombuffer(b.encode(), dtype=np.uint8)
    for i in range(1, la + 1):
        sub = np.where(av[i - 1] == bv, MATCH, MISMATCH)
        prev, cur = score[i - 1], score[i]
        for j in range(1, lb + 1):
            diag = prev[j - 1] + sub[j - 1]
            up = prev[j] + GAP
            left = cur[j - 1] + GAP
            best = diag
            k = 0
            if up > best:
                best, k = up, 1
            if left > best:
                best, k = left, 2
            cur[j] = best
            ptr[i, j] = k

    i, j, n_id, n_col = la, lb, 0, 0
    while i > 0 or j > 0:
        k = ptr[i, j]
        if k == 0:
            n_id += a[i - 1] == b[j - 1]
            i -= 1
            j -= 1
        elif k == 1:
            i -= 1
        else:
            j -= 1
        n_col += 1
    return n_id / n_col, n_id / min(la, lb), n_id, n_col


# ---------------------------------------------------------------- inputs ----
def split_sequences(split: str) -> list[str]:
    with open(os.path.join(REPO, "data", "nbbench", f"{split}.csv")) as fh:
        return [r["text"] for r in csv.DictReader(fh)]


def test_sequences() -> list[str]:
    seqs = split_sequences("test")
    assert len(seqs) == N_TEST, f"test.csv has {len(seqs)} rows, expected {N_TEST}"
    return seqs


def check_no_shared_sequences() -> dict[str, int]:
    """No test sequence may also be an auxiliary label or a training example.

    An identity analysis is only meaningful if the high-identity end is held by
    genuinely unseen sequences, so the stronger condition is checked outright
    rather than assumed.
    """
    aux: set[str] = set()
    for sc in SCAFFOLDS:
        path = os.path.join(REPO, "data", "source_labels", "fig3_matched", f"FEP_{sc}.csv")
        with open(path, encoding="utf-8-sig") as fh:
            aux |= {r["seq"] for r in csv.DictReader(fh)}
    test = set(test_sequences())
    train, val = set(split_sequences("train")), set(split_sequences("val"))
    overlaps = {"test_vs_aux": len(test & aux), "train_vs_aux": len(train & aux),
                "val_vs_aux": len(val & aux), "test_vs_train": len(test & train),
                "test_vs_val": len(test & val)}
    bad = {k: v for k, v in overlaps.items() if v}
    assert not bad, f"sequences appear in more than one role: {bad}"
    return {"n_aux_sequences": len(aux), **overlaps}


def abs_errors(exp: str, n: int | None) -> np.ndarray:
    d = json.load(open(os.path.join(REPO, "results", exp, "scaling.json")))
    if n is None:
        assert len(d["scaling"]) == 1, f"{exp}: expected one Tm-only point"
        p = d["scaling"][0]
    else:
        cand = [x for x in d["scaling"] if int(x["n"]) == n]
        assert len(cand) == 1, f"{exp}: expected exactly one n={n} point"
        p = cand[0]
    e = np.asarray(p["abs_errors"], float)
    assert e.shape == (N_TEST,), f"{exp}: {e.shape} errors (expect {N_TEST})"
    return e


# ------------------------------------------------------------- statistics ----
def spearman_ci(x: np.ndarray, y: np.ndarray, seed: int = BOOT_SEED):
    """Spearman rho, its p-value, and a bootstrap CI over test sequences."""
    rho, p = spearmanr(x, y)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), (N_BOOT, len(x)))
    boot = np.array([spearmanr(x[i], y[i]).statistic for i in idx])
    boot = boot[~np.isnan(boot)]
    return float(rho), float(p), float(np.percentile(boot, PCT[0])), float(np.percentile(boot, PCT[1]))


def mean_ci(v: np.ndarray, seed: int = BOOT_SEED):
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(v), (N_BOOT, len(v)))
    b = v[idx].mean(1)
    return float(v.mean()), float(np.percentile(b, PCT[0])), float(np.percentile(b, PCT[1]))


# ---------------------------------------------------------------- figure ----
def render(data: dict, ident: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.0), sharex=True, sharey=True,
                             layout="constrained")
    x = ident["max"] * 100.0
    for ax, reg, letter in zip(axes, REGIMES, "AB"):
        y = data[reg]["improvement"]
        s = data[reg]["stats"]
        ax.axhline(0.0, color=COL["baseline"], lw=1.0, ls="--", zorder=1)
        ax.scatter(x, y, s=16, alpha=0.55, color=COL["fep"],
                   edgecolors="white", linewidths=0.4, zorder=3)
        m = s["mean"]
        ax.axhline(m, color=COL["fep"], lw=1.1, ls="-", alpha=0.8, zorder=2)
        ax.text(0.015, 0.975,
                f"Spearman ρ = {s['rho']:+.3f}\n95% CI [{s['rho_lo']:+.3f}, {s['rho_hi']:+.3f}]\n"
                f"p = {s['p']:.2f}",
                transform=ax.transAxes, ha="left", va="top", fontsize=8.6, color=COL["black"])
        ax.text(0.985, 0.025,
                f"mean improvement {m:+.3f} °C\n95% CI [{s['mean_lo']:+.3f}, {s['mean_hi']:+.3f}]",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=8.2, color=COL["fep"])
        for i in np.flatnonzero(ident["max"] >= HIGH_IDENTITY):
            ax.annotate(f"{x[i]:.0f}%", xy=(x[i], y[i]), xytext=(-6, 6),
                        textcoords="offset points", ha="right", va="bottom",
                        fontsize=7.6, color=COL["gray"])
        ax.set_xlabel("Max full-length identity to 1MEL or 4IDL (%)")
        ax.set_title(REG_TITLE[reg], fontsize=10.5, fontweight="bold",
                     color=COL["black"], pad=6)
        polish(ax, "both", boxed=True)
        panel_label(ax, letter)
    axes[0].set_ylabel("Improvement from FEP labels (°C)\nabs. error Tm-only − FEP")
    n_high = int((ident["max"] >= HIGH_IDENTITY).sum())
    p5, p95 = (float(np.percentile(ident["max"] * 100, q)) for q in (5, 95))
    fig.text(0.5, -0.035,
             "Positive = FEP reduced that sequence's error. Solid line: mean improvement. "
             "Identity is from a global alignment, terminal gaps included.\n"
             f"90% of the test set falls in {p5:.0f}-{p95:.0f}% identity and only {n_high} "
             f"sequence(s) exceed {HIGH_IDENTITY*100:.0f}%, so the flat trend constrains that "
             "band rather than the near-scaffold regime.",
             ha="center", va="top", fontsize=7.8, color=COL["gray"])

    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"rev_e8_fig_r8.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'rev_e8_fig_r8.pdf'), REPO)} (+svg, +png)")


# ------------------------------------------------------------------ main ----
def main() -> None:
    print("Recovering wild-type scaffolds...")
    wt = {}
    for sc in SCAFFOLDS:
        seq, n_mut = wild_type(sc)
        wt[sc] = seq
        print(f"  {sc.upper()}: {len(seq)} aa, confirmed against {n_mut} single mutants")

    overlaps = check_no_shared_sequences()
    print(f"Sequence-overlap check: none, across {overlaps['n_aux_sequences']} auxiliary "
          f"sequences and all three Tm splits")

    seqs = test_sequences()
    lens = [len(s) for s in seqs]
    print(f"Aligning {len(seqs)} test sequences ({min(lens)}-{max(lens)} aa) "
          f"to both scaffolds...")
    ident = {sc: np.empty(N_TEST) for sc in SCAFFOLDS}
    ident_short = {sc: np.empty(N_TEST) for sc in SCAFFOLDS}
    for i, s in enumerate(seqs):
        for sc in SCAFFOLDS:
            ident[sc][i], ident_short[sc][i], _, _ = align_identity(s, wt[sc])
    ident["max"] = np.maximum(ident["1mel"], ident["4idl"])
    ident_short["max"] = np.maximum(ident_short["1mel"], ident_short["4idl"])
    print(f"  identity to 1MEL: {ident['1mel'].min()*100:.1f}-{ident['1mel'].max()*100:.1f}%, "
          f"median {np.median(ident['1mel'])*100:.1f}%")
    print(f"  identity to 4IDL: {ident['4idl'].min()*100:.1f}-{ident['4idl'].max()*100:.1f}%, "
          f"median {np.median(ident['4idl'])*100:.1f}%")
    print(f"  max of the two:   {ident['max'].min()*100:.1f}-{ident['max'].max()*100:.1f}%, "
          f"median {np.median(ident['max'])*100:.1f}%")

    # How much of the identity axis actually carries data decides what the
    # correlation can and cannot rule out, so it is measured, not eyeballed.
    pcts = {q: float(np.percentile(ident["max"] * 100, q)) for q in (5, 25, 50, 75, 95)}
    outliers = np.flatnonzero(ident["max"] >= HIGH_IDENTITY)
    print(f"  5th-95th percentile band: {pcts[5]:.1f}-{pcts[95]:.1f}% "
          f"-- {len(outliers)} sequence(s) at or above {HIGH_IDENTITY*100:.0f}%")
    if len(outliers) < 5:
        print(f"  NOTE: the high-identity end is held by {len(outliers)} sequence(s) "
              f"(index {list(outliers)}), so a flat correlation constrains the "
              f"{pcts[5]:.0f}-{pcts[95]:.0f}% band and little beyond it")

    data = {}
    for reg in REGIMES:
        base = abs_errors(f"n24_tm_{reg}_shared", None)
        fep = abs_errors(f"fig3_FEP_{reg}", REP_N)
        imp = base - fep                       # positive = FEP helped this sequence
        rho, p, rlo, rhi = spearman_ci(ident["max"] * 100.0, imp)
        mean, mlo, mhi = mean_ci(imp)
        per_scaffold = {sc: spearman_ci(ident[sc] * 100.0, imp) for sc in SCAFFOLDS}
        # Drop the high-identity tail: a correlation that rests on one point is
        # not a correlation, so the bulk-only value is reported alongside.
        keep = ident["max"] < HIGH_IDENTITY
        rho_b, p_b, rlo_b, rhi_b = spearman_ci(ident["max"][keep] * 100.0, imp[keep])
        data[reg] = {"improvement": imp,
                     "stats": {"rho": rho, "p": p, "rho_lo": rlo, "rho_hi": rhi,
                               "mean": mean, "mean_lo": mlo, "mean_hi": mhi},
                     "bulk": {"rho": rho_b, "p": p_b, "rho_lo": rlo_b, "rho_hi": rhi_b,
                              "n": int(keep.sum())},
                     "per_scaffold": per_scaffold}
        print(f"\n{REG_TITLE[reg]}:")
        print(f"  mean improvement {mean:+.3f} °C  95% CI [{mlo:+.3f}, {mhi:+.3f}]  "
              f"({(imp > 0).sum()}/{N_TEST} sequences improved)")
        print(f"  Spearman rho vs max identity {rho:+.3f}  95% CI [{rlo:+.3f}, {rhi:+.3f}]  p={p:.3f}")
        for sc in SCAFFOLDS:
            r, pp, lo, hi = per_scaffold[sc]
            print(f"    vs {sc.upper()} identity        {r:+.3f}  95% CI [{lo:+.3f}, {hi:+.3f}]  p={pp:.3f}")
        print(f"    below {HIGH_IDENTITY*100:.0f}% identity only (n={int(keep.sum())}) "
              f"{rho_b:+.3f}  95% CI [{rlo_b:+.3f}, {rhi_b:+.3f}]  p={p_b:.3f}")

    print("\nRendering...")
    configure_style()
    render(data, ident)

    os.makedirs(OUT, exist_ok=True)
    csv_path = os.path.join(OUT, "identity_vs_improvement.csv")
    with open(csv_path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["test_index", "sequence_length",
                    "identity_alignment_1mel", "identity_alignment_4idl", "identity_alignment_max",
                    "identity_shorter_1mel", "identity_shorter_4idl", "identity_shorter_max",
                    "abs_error_tmonly_frozen", "abs_error_fep_frozen", "improvement_frozen",
                    "abs_error_tmonly_hot", "abs_error_fep_hot", "improvement_hot"])
        bf, ff = abs_errors("n24_tm_frozen_shared", None), abs_errors("fig3_FEP_frozen", REP_N)
        bh, fh_ = abs_errors("n24_tm_hot_shared", None), abs_errors("fig3_FEP_hot", REP_N)
        for i in range(N_TEST):
            w.writerow([i, len(seqs[i])] +
                       [f"{ident[k][i]:.6f}" for k in ("1mel", "4idl", "max")] +
                       [f"{ident_short[k][i]:.6f}" for k in ("1mel", "4idl", "max")] +
                       [f"{bf[i]:.6f}", f"{ff[i]:.6f}", f"{bf[i] - ff[i]:.6f}",
                        f"{bh[i]:.6f}", f"{fh_[i]:.6f}", f"{bh[i] - fh_[i]:.6f}"])
    print(f"  wrote {os.path.relpath(csv_path, REPO)}")

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    summary = {
        "experiment": "E8 (reviewer 1 (vi), discussion): improvement vs sequence identity",
        "git_commit": commit,
        "training_run": "none; re-reads tracked per-sequence absolute errors",
        "scope": "full-length identity only; framework/CDR split dropped 2026-11-07",
        "improvement_definition": "abs_err(Tm-only) - abs_err(FEP) at n=320; positive = FEP helped",
        "identity_definition": ("global Needleman-Wunsch, match +1 / mismatch -1 / linear gap -1; "
                                "identity_alignment = identical / aligned columns incl. terminal "
                                "gaps (used in the figure); identity_shorter = identical / shorter "
                                "sequence length (also in the CSV)"),
        "wild_type_source": ("per-position majority over data/md/study_qvalue_fep400k_<sc>.csv, "
                             "verified: every mutant and every Fig. 3 variant differs at exactly "
                             "one position"),
        "wild_type_1mel": wt["1mel"],
        "wild_type_4idl": wt["4idl"],
        "bootstrap": f"{N_BOOT} resamples over test sequences, percentiles {PCT[0]}/{PCT[1]}, seed {BOOT_SEED}",
        "evaluation_split": "data/nbbench/test.csv, 396 held-out examples",
        "sequence_overlap_check": overlaps,
        "identity_range_percent": {
            k: [round(float(ident[k].min() * 100), 2), round(float(ident[k].max() * 100), 2),
                round(float(np.median(ident[k]) * 100), 2)] for k in ("1mel", "4idl", "max")},
        "identity_percentiles_max": {str(q): round(float(np.percentile(ident["max"] * 100, q)), 2)
                                     for q in (5, 25, 50, 75, 95)},
        "n_above_high_identity": int((ident["max"] >= HIGH_IDENTITY).sum()),
        "limitation": (
            f"90% of the test set lies between "
            f"{np.percentile(ident['max'] * 100, 5):.1f}% and "
            f"{np.percentile(ident['max'] * 100, 95):.1f}% identity, and only "
            f"{int((ident['max'] >= HIGH_IDENTITY).sum())} sequence(s) exceed "
            f"{HIGH_IDENTITY * 100:.0f}%. A flat correlation therefore shows the gain does not "
            "depend on identity within that band; it cannot test whether sequences very close "
            "to 1MEL or 4IDL behave differently, because the test set contains almost none."),
        "results": {reg: {**{k: round(v, 5) for k, v in data[reg]["stats"].items()},
                          "n_improved": int((data[reg]["improvement"] > 0).sum()),
                          "rho_vs_1mel": round(data[reg]["per_scaffold"]["1mel"][0], 5),
                          "rho_vs_4idl": round(data[reg]["per_scaffold"]["4idl"][0], 5),
                          "rho_below_high_identity": {
                              k: (round(v, 5) if isinstance(v, float) else v)
                              for k, v in data[reg]["bulk"].items()}}
                    for reg in REGIMES},
    }
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=2)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'summary.json'), REPO)}")


if __name__ == "__main__":
    main()
