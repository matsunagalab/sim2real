#!/usr/bin/env python3
"""E5 sensitivity check: does deduplicating data (i) change pattern (2)?

E5 concluded that general-protein data does not move nanobody Tm prediction at
any label count, and recorded one caveat that pulls in the same direction as that
conclusion: data (i) rows are measurements, not sequences. Meltome Atlas measures
the same protein in several cell types and experiments, so 22,218 rows cover only
18,199 distinct sequences, and the 2,403 repeated sequences carry conflicting Tm
(within-sequence SD median 2.4 °C against a pool SD of 11.0 °C). Label noise of
that kind weakens an auxiliary task, so a conclusion of "no effect" must not rest
on it unchecked.

This script compares pattern (2) over the two pools, which differ in nothing else:

  rev_e5_p2_meltome_aux_n*_frozen       22,218 rows (measurements, as published)
  rev_e5_p2dedup_meltome_aux_n*_frozen  18,199 rows (one row per sequence, repeats
                                        averaged; scripts/build_rev_e5_dedup_labels.py)

Both runs use the Fig. 2 protocol at SHARED_HP[frozen], MAX_LENGTH 1024, 8 nested
subsets x 3 seeds, the auxiliary weight at 1.0, and the manuscript's own 57/114/396
nanobody splits. The label scaler is the original training-side one in both, so a
sequence measured once has a bit-identical label in the two pools and only the
collapsed duplicates differ.

Three quantities per n:

  * absolute MAE, two-way bootstrap, as in Fig. 2;
  * ΔMAE against the Fig. 2 Tm-only baseline, which is the quantity E5 reports;
  * ΔMAE of deduplicated against the published pool, which is the sensitivity
    answer. Its interval is two-way with the protein indices shared between the
    two arms, so it carries replicate variance but not between-protein variance.

Output: results/rev_e5_dedup_sensitivity/ (figure, tables, source data, summary).
The published E5 outputs are not touched; plot/rev_e5_general_protein.py owns those.

  uv run python plot/rev_e5_dedup_sensitivity.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
sys.path.insert(0, os.path.join(REPO, "scripts"))
from make_outline_figures import (COL, configure_style, horizontal_interval,  # noqa: E402
                                 panel_label, polish)
# The published E5 analysis owns the protocol checks, the bootstraps and the
# baselines; they are imported so both scripts cannot drift apart.
from rev_e5_general_protein import (HP_REF, LABELS_DIR, N_BOOT, N_TEST, PCT,  # noqa: E402
                                    REG, SEED, TMONLY_FIG2, TWOWAY,
                                    check_nanobody_splits, design_resid, fmt,
                                    twoway_abs, twoway_delta, verdict)

OUT = os.path.join(REPO, "results", "rev_e5_dedup_sensitivity")

NS = (20, 80, 160, 320, 640, 2000, 10000)
PUBLISHED = "p2_meltome_aux"
DEDUP = "p2dedup_meltome_aux"
POOL_PUBLISHED = "meltome_mixed_train.csv"
POOL_DEDUP = "meltome_mixed_train_dedup.csv"
MAX_LENGTH = 1024

ARMS = {
    PUBLISHED: {"label": "Published pool (22,218 measurements)", "pool": POOL_PUBLISHED,
                "colour": COL["black"], "marker": "s", "ls": "-"},
    DEDUP: {"label": "Deduplicated pool (18,199 sequences)", "pool": POOL_DEDUP,
            "colour": COL["gray"], "marker": "o", "ls": "--"},
}
# The two-arm difference shares the protein indices, so it is not the Fig. 2
# interval and is labelled separately wherever it appears.
TWOWAY_SHARED = "two-way bootstrap (8+8 subsets, 396 shared proteins)"


def exp_name(pattern: str, n: int) -> str:
    return f"rev_e5_{pattern}_n{n}_{REG}"


def digest_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def _design(exp: str) -> dict:
    path = os.path.join(REPO, "results", exp, "design.json")
    if not os.path.exists(path):
        raise SystemExit(f"missing {os.path.relpath(path, REPO)} -- run "
                         "scripts/run_rev_e5.py --only " + exp)
    return json.load(open(path))


# ------------------------------------------------------------- integrity ----
def check_pools() -> dict:
    """The deduplicated pool must be the published pool's own collapse, nothing else.

    If it held different sequences, a changed MAE could come from the composition of
    the pool rather than from the duplicates, which is the one thing this check is
    supposed to isolate. So: same sequence set, one row each, measurement counts
    adding back to the published row count, and singleton labels unmoved.
    """
    pub = pd.read_csv(os.path.join(LABELS_DIR, POOL_PUBLISHED))
    ded = pd.read_csv(os.path.join(LABELS_DIR, POOL_DEDUP))
    record = json.load(open(os.path.join(LABELS_DIR, "LABELS_DEDUP.json")))

    assert record["source_sha256_16"] == digest_file(
        os.path.join(LABELS_DIR, POOL_PUBLISHED)), \
        "LABELS_DEDUP.json was built from a different published pool"
    assert len(ded) == 18199, f"deduplicated pool has {len(ded)} rows"
    assert ded["seq"].is_unique, "a sequence appears twice in the deduplicated pool"
    assert set(ded["seq"]) == set(pub["seq"]), \
        "the two pools do not cover the same sequences"
    assert int(ded["n_measurements"].sum()) == len(pub), \
        "measurement counts do not add back to the published row count"

    # A sequence measured once must carry the identical label in both pools.
    once = ded[ded["n_measurements"] == 1][["seq", "tm_scaled01"]]
    merged = pub.merge(once, on="seq", suffixes=("_pub", "_ded"))
    assert len(merged) == len(once), "a singleton did not merge one-to-one"
    drift = float(np.abs(merged["tm_scaled01_pub"] - merged["tm_scaled01_ded"]).max())
    assert drift < 1e-9, f"singleton labels moved by {drift:.2e} between pools"

    dup = ded[ded["n_measurements"] > 1]
    return {
        "published": {"file": POOL_PUBLISHED, "n_rows": int(len(pub)),
                      "sha256_16": digest_file(os.path.join(LABELS_DIR, POOL_PUBLISHED))},
        "deduplicated": {"file": POOL_DEDUP, "n_rows": int(len(ded)),
                         "sha256_16": digest_file(os.path.join(LABELS_DIR, POOL_DEDUP))},
        "n_sequences_averaged": int(len(dup)),
        "n_rows_collapsed": int(dup["n_measurements"].sum()),
        "max_measurements_per_sequence": int(ded["n_measurements"].max()),
        "within_sequence_tm_sd_median_c": round(float(dup["tm_c_sd"].median()), 3),
        "pool_tm_sd_c": round(float(ded["tm_c"].std(ddof=0)), 3),
        "singleton_label_drift": drift,
        "scaler": record["scaler"]["note"],
    }


def check_runs(pools: dict) -> dict:
    """Both arms must carry the same protocol at every n, differing only in the pool.

    Anything else that differed -- hyperparameters, replicate structure, token
    budget, auxiliary weight -- would show up as a pool effect in the comparison.
    """
    expect_pool = {PUBLISHED: pools["published"], DEDUP: pools["deduplicated"]}
    report = {}
    for pattern in ARMS:
        for n in NS:
            exp = exp_name(pattern, n)
            d = _design(exp)
            assert d["hp"] == HP_REF, f"{exp}: hp {d['hp']} != SHARED_HP[{REG}]"
            assert d["encoder_mode"] == REG, f"{exp}: encoder {d['encoder_mode']}"
            assert d["protocol"] == "fig2", f"{exp}: protocol {d['protocol']}"
            assert d["mode"] == "aux", f"{exp}: mode {d['mode']}"
            assert d["n_subsets"] == 8 and d["n_seeds"] == 3, f"{exp}: replicates"
            assert d["md_weight"] == 1.0, f"{exp}: auxiliary weight {d['md_weight']}"
            assert d["max_length"] == MAX_LENGTH, f"{exp}: MAX_LENGTH {d['max_length']}"
            pool = d["pool_files"][0]
            want = expect_pool[pattern]
            assert os.path.basename(pool["file"]) == want["file"], \
                f"{exp}: trained on {pool['file']}, expected {want['file']}"
            assert pool["sha256_16"] == want["sha256_16"], \
                f"{exp}: pool digest {pool['sha256_16']} != {want['sha256_16']}"
            assert pool["n_rows"] == want["n_rows"], f"{exp}: pool rows {pool['n_rows']}"
            for s in d["per_n"][str(n)]["subsets"]:
                assert s["n_aux"] == min(n, want["n_rows"]), f"{exp}: n_aux {s['n_aux']}"
            report[exp] = {"pool": pool["file"], "pool_rows": pool["n_rows"],
                           "mae_mean": d["per_n"][str(n)]["mae_mean"]}
    return report


def check_pool_overlap() -> dict:
    """The deduplicated pool must not touch the nanobody splits either."""
    pool = set(pd.read_csv(os.path.join(LABELS_DIR, POOL_DEDUP), usecols=["seq"])["seq"])
    out = {"n_unique_sequences": len(pool)}
    for name in ("train", "val", "test"):
        seqs = set(pd.read_csv(os.path.join(REPO, "data", "nbbench",
                                            f"{name}.csv"))["text"])
        shared = len(pool & seqs)
        assert shared == 0, f"{POOL_DEDUP} shares {shared} sequences with nbbench {name}"
        out[f"overlap_with_{name}"] = 0
    return out


# -------------------------------------------------------------- collect -----
def collect() -> dict:
    tm2 = design_resid(TMONLY_FIG2, 0)
    base = twoway_abs(tm2, 7000)
    rows = []
    seed = 9000
    resid = {}
    for pattern in ARMS:
        for n in NS:
            D = design_resid(exp_name(pattern, n), n)
            resid[(pattern, n)] = D
            d, lo, hi = twoway_delta(D, tm2, seed := seed + 1)
            rows.append({"arm": pattern, "condition": ARMS[pattern]["label"], "n": n,
                         "abs": twoway_abs(D, seed + 500), "delta": (d, lo, hi),
                         "verdict": verdict(lo, hi), "interval": TWOWAY})

    # The sensitivity answer: deduplicated minus published, at each n.
    diffs = []
    for n in NS:
        A, B = resid[(DEDUP, n)], resid[(PUBLISHED, n)]
        d, lo, hi = twoway_delta(A, B, seed := seed + 1)
        diffs.append({"n": n, "delta": (d, lo, hi),
                      "verdict": ("deduplicated better" if hi < 0 else
                                  "published better" if lo > 0 else "ns"),
                      "interval": TWOWAY_SHARED})
    return {"rows": rows, "diffs": diffs, "tmonly": base}


# --------------------------------------------------------------- figure -----
def save(fig, stem: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"{stem}.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, stem + '.pdf'), REPO)} "
          "(+svg, +png)")


def figure(data: dict) -> None:
    """(a) both pools' MAE against n; (b) deduplicated minus published, per n."""
    configure_style()
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(9.6, 3.9))

    mae, lo, hi = data["tmonly"]
    for a in (ax,):
        a.axhspan(lo, hi, color=COL["light_gray"], alpha=0.45, zorder=0,
                  label="T$_m$-only 95% CI")
        a.axhline(mae, color=COL["baseline"], lw=1.1, ls=(0, (5, 3)), zorder=1,
                  label=f"T$_m$-only ({mae:.2f} °C)")

    for pattern, spec in ARMS.items():
        pts = [r for r in data["rows"] if r["arm"] == pattern]
        xs = [r["n"] for r in pts]
        ys = [r["abs"][0] for r in pts]
        err = np.array([[y - r["abs"][1] for y, r in zip(ys, pts)],
                        [r["abs"][2] - y for y, r in zip(ys, pts)]])
        ax.errorbar(xs, ys, yerr=err, color=spec["colour"], marker=spec["marker"],
                    ls=spec["ls"], ms=5, lw=1.3, capsize=2.5, elinewidth=0.9,
                    label=spec["label"], zorder=3)
    ax.set_xscale("log")
    ax.set_xticks(list(NS))
    ax.set_xticklabels([f"{n:,}" for n in NS], fontsize=7.5)
    ax.set_xlabel("Auxiliary labels per model, $n$")
    ax.set_ylabel("Nanobody T$_m$ test MAE (°C)")
    ax.set_title("Data (i) as auxiliary task, by pool", fontsize=9.5)
    ax.legend(frameon=False, fontsize=7.4, loc="upper left")
    polish(ax)
    panel_label(ax, "a")

    for i, row in enumerate(data["diffs"]):
        d, dlo, dhi = row["delta"]
        horizontal_interval(bx, len(data["diffs"]) - 1 - i, d, dlo, dhi,
                            COL["gray"] if row["verdict"] == "ns" else COL["black"],
                            marker="o")
    bx.axvline(0, color=COL["baseline"], lw=1.0, ls=(0, (5, 3)), zorder=1)
    bx.set_yticks(range(len(data["diffs"])))
    bx.set_yticklabels([f"n = {row['n']:,}" for row in reversed(data["diffs"])])
    bx.set_ylim(-0.6, len(data["diffs"]) - 0.4)
    bx.set_xlabel("ΔMAE, deduplicated − published pool (°C)")
    bx.set_title("Effect of deduplication", fontsize=9.5)
    polish(bx, grid_axis="x")
    panel_label(bx, "b")

    fig.text(0.5, -0.09,
             "Frozen encoder; Fig. 2 protocol (8 nested subsets × 3 seeds, "
             "SHARED_HP[frozen], auxiliary weight 1.0, MAX_LENGTH 1024).\n"
             "The two pools hold the same 18,199 sequences; the published pool "
             "repeats 2,403 of them as separate measurements\n(within-sequence Tm "
             "SD median 2.4 °C). Panel (a) intervals are Fig. 2's two-way bootstrap; "
             "panel (b) shares the\nprotein indices between arms, so it carries "
             "replicate but not between-protein variance.",
             ha="center", va="top", fontsize=7.2, color=COL["gray"])
    fig.tight_layout()
    save(fig, "rev_e5_fig_r5c")


# --------------------------------------------------------------- tables -----
def write_tables(data: dict, provenance: dict, pools: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    rows, diffs = data["rows"], data["diffs"]

    fields = ["pool", "n_labels_per_model", "mae_c", "mae_ci_lo", "mae_ci_hi",
              "dmae_vs_tmonly_c", "dmae_ci_lo", "dmae_ci_hi", "verdict",
              "interval_kind"]
    with open(os.path.join(OUT, "results_table.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            d = r["delta"]
            w.writerow({"pool": r["condition"], "n_labels_per_model": r["n"],
                        "mae_c": fmt(r["abs"][0]), "mae_ci_lo": fmt(r["abs"][1]),
                        "mae_ci_hi": fmt(r["abs"][2]), "dmae_vs_tmonly_c": fmt(d[0]),
                        "dmae_ci_lo": fmt(d[1]), "dmae_ci_hi": fmt(d[2]),
                        "verdict": r["verdict"], "interval_kind": r["interval"]})

    with open(os.path.join(OUT, "dedup_vs_published.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["n_labels_per_model", "dmae_dedup_minus_published_c", "ci_lo",
                    "ci_hi", "verdict", "interval_kind"])
        for row in diffs:
            d = row["delta"]
            w.writerow([row["n"], fmt(d[0]), fmt(d[1]), fmt(d[2]), row["verdict"],
                        row["interval"]])

    with open(os.path.join(OUT, "figure_source_data.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure", "panel", "encoder", "condition", "n", "value",
                    "ci_lo", "ci_hi", "quantity", "interval_kind"])
        mae, lo, hi = data["tmonly"]
        w.writerow(["rev_e5_fig_r5c", "a", REG, "Tm-only (Fig. 2 protocol)", "",
                    fmt(mae, 4), fmt(lo, 4), fmt(hi, 4), "absolute MAE (°C)", TWOWAY])
        for r in rows:
            w.writerow(["rev_e5_fig_r5c", "a", REG, r["condition"], r["n"],
                        fmt(r["abs"][0], 4), fmt(r["abs"][1], 4), fmt(r["abs"][2], 4),
                        "absolute MAE (°C)", r["interval"]])
        for row in diffs:
            d = row["delta"]
            w.writerow(["rev_e5_fig_r5c", "b", REG,
                        "Deduplicated − published pool", row["n"], fmt(d[0], 4),
                        fmt(d[1], 4), fmt(d[2], 4),
                        "ΔMAE, deduplicated − published (°C)", row["interval"]])

    biggest = max(diffs, key=lambda r: abs(r["delta"][0]))
    any_sig = [r for r in diffs if r["verdict"] != "ns"]
    sig_tm = [r for r in rows if r["verdict"] != "ns"]
    with open(os.path.join(OUT, "results_table.md"), "w") as fh:
        fh.write("# E5 sensitivity check: deduplicated data (i) (frozen encoder)\n\n")
        fh.write("Pattern (2), general-protein Tm as an auxiliary task, run over the "
                 "published\npool (22,218 measurements) and over the deduplicated pool "
                 "(18,199 distinct\nsequences, repeats averaged). Everything else is "
                 "identical. Nanobody Tm test MAE\non the 396-sequence evaluation "
                 "split; ΔMAE is against the Fig. 2 Tm-only\nbaseline of "
                 f"{data['tmonly'][0]:.3f} °C. Negative is better.\n\n")
        fh.write("| pool | n per model | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | |\n")
        fh.write("|---|---:|---:|---|---:|---|---|\n")
        for r in rows:
            d = r["delta"]
            fh.write(f"| {r['condition']} | {r['n']:,} | {r['abs'][0]:.3f} | "
                     f"[{r['abs'][1]:.3f}, {r['abs'][2]:.3f}] | {d[0]:+.3f} | "
                     f"[{d[1]:+.3f}, {d[2]:+.3f}] | {r['verdict']} |\n")

        fh.write("\n## Deduplicated minus published, at each label count\n\n")
        fh.write("The sensitivity answer. The protein indices are shared between the "
                 "two arms,\nso this interval carries replicate variance but not "
                 "between-protein variance.\n\n")
        fh.write("| n per model | ΔMAE (°C) | 95% CI | |\n|---:|---:|---|---|\n")
        for row in diffs:
            d = row["delta"]
            fh.write(f"| {row['n']:,} | {d[0]:+.3f} | [{d[1]:+.3f}, {d[2]:+.3f}] | "
                     f"{row['verdict']} |\n")

        fh.write("\n## What this settles\n\n")
        if not any_sig and not sig_tm:
            fh.write("- **Deduplication changes nothing that matters.** No label count "
                     "separates the\n  two pools (every interval in the second table "
                     "includes zero), and the\n  deduplicated arm stays "
                     "indistinguishable from Tm-only at every n, exactly as\n  the "
                     "published pool did. The largest shift is "
                     f"{biggest['delta'][0]:+.3f} °C at n = {biggest['n']:,}.\n")
            fh.write("- E5's caveat can therefore be stated as checked: the repeated "
                     "measurements are\n  real label noise, but removing them does not "
                     "recover an effect, so the\n  conclusion that general-protein data "
                     "does not move nanobody Tm prediction does\n  not rest on that "
                     "noise.\n")
        else:
            fh.write("- **Deduplication changes the result at some label count**, so "
                     "the published\n  pattern (2) curve cannot be read on its own. "
                     "Affected: "
                     + ", ".join(f"n = {r['n']:,}" for r in any_sig + sig_tm) + ".\n")
            fh.write("- The text must report the deduplicated curve alongside the "
                     "published one.\n")
        fh.write("- This is a check on data (i)'s duplicates only. Pattern (1) "
                 "(zero-shot) and\n  pattern (3) (MegaScale ΔG) are unchanged and were "
                 "not rerun; MegaScale's pool\n  has its own duplicate accounting in "
                 "results/rev_e5_general_protein/summary.json.\n")

        fh.write("\n## Limitations\n\n")
        fh.write("- Duplicates are collapsed by averaging, which is the mean of the "
                 "measurements\n  rather than a purified-protein Tm; the atlas "
                 "disagreements themselves are not\n  resolved, only pooled.\n")
        fh.write("- The ceiling stays n = 10,000 (decision of 2026-11-08). The "
                 "deduplicated pool\n  holds 18,199 sequences, so the full pool was "
                 "not run here either.\n")
        fh.write("- Hyperparameters are SHARED_HP[frozen] for both arms, not "
                 "re-searched.\n")
        fh.write("- Frozen encoder only (REVISE.md).\n")

        fh.write("\n## Provenance\n\n")
        for k, v in provenance.items():
            fh.write(f"- **{k}**: {v}\n")
        fh.write(f"- **pools**: {pools['published']['file']} "
                 f"({pools['published']['n_rows']:,} rows, sha256 "
                 f"{pools['published']['sha256_16']}) vs "
                 f"{pools['deduplicated']['file']} "
                 f"({pools['deduplicated']['n_rows']:,} rows, sha256 "
                 f"{pools['deduplicated']['sha256_16']})\n")

    for name in ("results_table.csv", "results_table.md", "dedup_vs_published.csv",
                 "figure_source_data.csv"):
        print(f"  wrote {os.path.relpath(os.path.join(OUT, name), REPO)}")


# ----------------------------------------------------------------- main -----
def main() -> None:
    print("Checking the deduplicated pool is the published pool's own collapse...")
    pools = check_pools()
    print(f"  {pools['published']['n_rows']:,} rows -> "
          f"{pools['deduplicated']['n_rows']:,} sequences; "
          f"{pools['n_sequences_averaged']:,} averaged over "
          f"{pools['n_rows_collapsed']:,} rows")
    print(f"  same sequence set, singleton labels unmoved "
          f"(max drift {pools['singleton_label_drift']:.1e})")

    print("Checking both arms kept the same protocol at every n...")
    runs = check_runs(pools)
    print(f"  {len(runs)} units, hp == SHARED_HP[{REG}] = {HP_REF}")
    for exp, info in sorted(runs.items()):
        print(f"  {exp:52} {info['pool_rows']:>6,} rows  MAE {info['mae_mean']:.3f}")

    print("Checking the deduplicated pool does not touch the nanobody splits...")
    overlap = check_pool_overlap()
    print(f"  {overlap['n_unique_sequences']:,} unique sequences, 0 shared with "
          "train/val/test")

    print("Checking the nanobody splits are the manuscript's...")
    splits = check_nanobody_splits()
    print("  train 57 / val 114 / test 396, unmodified relative to HEAD")

    print("Bootstrapping...")
    data = collect()

    print("Figure:")
    figure(data)

    rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                         capture_output=True, text=True).stdout.strip()
    provenance = {
        "git_commit": rev,
        "encoder_mode": REG,
        "protocol": ("Fig. 2 data-design protocol, both arms; hp from "
                     "run_design_comparison.SHARED_HP"),
        "hyperparameters": ", ".join(f"{k}={v}" for k, v in HP_REF.items()),
        "replicates": "8 nested-prefix subsets × 3 model seeds = 24 fits per point",
        "bootstrap": f"{N_BOOT:,} resamples, seeded, percentile CI {PCT}",
        "evaluation_split": f"data/nbbench/test.csv, {N_TEST} sequences",
        "tm_splits": ("the manuscript's tracked splits, unmodified: "
                      + ", ".join(f"{k} {splits[k]['n_rows']} "
                                  f"(sha256 {splits[k]['sha256_16']})"
                                  for k in ("train", "val", "test"))),
        "max_length": f"{MAX_LENGTH} for both arms",
        "label_scaler": pools["scaler"],
        "published_run": "results/rev_e5_general_protein/ (plot/rev_e5_general_protein.py)",
        "builder": "scripts/build_rev_e5_dedup_labels.py",
    }
    write_tables(data, provenance, pools)

    summary = {
        "experiment": "E5 sensitivity check (deduplicated data (i))",
        "encoder_mode": REG, "provenance": provenance, "pools": pools,
        "runs": runs, "pool_overlap": overlap,
        "tmonly_fig2": {"mae": data["tmonly"][0],
                        "ci": [data["tmonly"][1], data["tmonly"][2]]},
        "by_pool": [{"pool": r["condition"], "arm": r["arm"], "n": r["n"],
                     "mae": r["abs"][0], "mae_ci": [r["abs"][1], r["abs"][2]],
                     "dmae_vs_tmonly": r["delta"][0],
                     "dmae_ci": [r["delta"][1], r["delta"][2]],
                     "verdict": r["verdict"], "interval": r["interval"]}
                    for r in data["rows"]],
        "dedup_minus_published": [{"n": r["n"], "dmae": r["delta"][0],
                                   "ci": [r["delta"][1], r["delta"][2]],
                                   "verdict": r["verdict"], "interval": r["interval"]}
                                  for r in data["diffs"]],
    }
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=2)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'summary.json'), REPO)}")

    print("\nΔMAE vs Tm-only, by pool:")
    for n in NS:
        pub = next(r for r in data["rows"] if r["arm"] == PUBLISHED and r["n"] == n)
        ded = next(r for r in data["rows"] if r["arm"] == DEDUP and r["n"] == n)
        print(f"  n={n:>6}  published {pub['delta'][0]:+.3f} "
              f"[{pub['delta'][1]:+.3f}, {pub['delta'][2]:+.3f}] {pub['verdict']:>4}"
              f"   dedup {ded['delta'][0]:+.3f} "
              f"[{ded['delta'][1]:+.3f}, {ded['delta'][2]:+.3f}] {ded['verdict']:>4}")
    print("\nDeduplicated − published:")
    for row in data["diffs"]:
        d = row["delta"]
        print(f"  n={row['n']:>6}  {d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]  "
              f"{row['verdict']}")


if __name__ == "__main__":
    main()
