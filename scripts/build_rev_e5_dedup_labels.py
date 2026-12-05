#!/usr/bin/env python3
"""Build the deduplicated data (i) pool for E5's sensitivity check.

E5 reports that data (i) rows are measurements, not sequences: 22,218 Meltome
Atlas rows cover 18,199 distinct sequences, because the atlas measures the same
protein in several cell types and experiments. Repeated sequences therefore carry
conflicting Tm labels, so `n` counts labels rather than distinct proteins and the
auxiliary task is noisier than its row count suggests. That bias works towards
E5's own conclusion ("general-protein data does not help"), which is why
REVISE.md requires it to be stated -- and why it needs a sensitivity run before
the conclusion leans on it.

This script writes the deduplicated pool only. Nothing existing is touched:

  data/source_labels/rev_e5/meltome_mixed_train_dedup.csv
      seq, tm_c, tm_scaled01, seq_len, n_measurements, tm_c_sd

Decisions:

  * One row per distinct sequence, with tm_c the MEAN of that sequence's
    measurements. Averaging keeps every sequence in the pool, so the comparison
    against the original run changes the label multiset and nothing else. The
    alternative -- dropping repeated sequences outright -- would remove 2,403
    proteins and confound deduplication with a smaller, differently composed pool.
  * tm_scaled01 reuses data (i)'s ORIGINAL training-side affine scaler, recovered
    from the tracked table rather than refit. A refit would move every label a
    little, including the 15,796 sequences that were never duplicated, and the
    point of a sensitivity check is to isolate the duplication. The scaler is
    RobustScaler then MinMaxScaler, affine overall, so it is recoverable exactly;
    what a refit would have changed is recorded in the JSON for the record.
    A mean of in-range values stays in range, so the labels stay inside [0,1].
  * The held-out side (meltome_mixed_test.csv) is left alone. Pattern (2) selects
    checkpoints on the nanobody validation set, so it never reads that file; only
    pattern (1) does, and pattern (1) is not part of this check.

  uv run python scripts/build_rev_e5_dedup_labels.py
  uv run python scripts/build_rev_e5_dedup_labels.py --verify   # check, write nothing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABELS_DIR = os.path.join(REPO, "data", "source_labels", "rev_e5")
SRC_NAME = "meltome_mixed_train.csv"
OUT_NAME = "meltome_mixed_train_dedup.csv"
RECORD_NAME = "LABELS_DEDUP.json"

# The tracked pool E5's published numbers were produced from. Deduplicating a
# different file would compare against the wrong baseline, so the digest is a
# hard check rather than a note.
SRC_SHA16 = "bb5d51ae27e9830b"
SRC_ROWS = 22218
EXPECT_DISTINCT = 18199


def digest_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def digest_frame(df: pd.DataFrame) -> str:
    return hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()[:16]


def affine_from(df: pd.DataFrame) -> tuple[float, float, float]:
    """Recover the (slope, intercept) of tm_scaled01 -> tm_c, and the fit's error."""
    scaled = df["tm_scaled01"].to_numpy(dtype=float)
    celsius = df["tm_c"].to_numpy(dtype=float)
    slope, intercept = np.polyfit(scaled, celsius, 1)
    err = float(np.abs(slope * scaled + intercept - celsius).max())
    return float(slope), float(intercept), err


def build() -> tuple[pd.DataFrame, dict]:
    src = os.path.join(LABELS_DIR, SRC_NAME)
    if not os.path.exists(src):
        raise SystemExit(f"missing {os.path.relpath(src, REPO)} -- run "
                         "scripts/build_rev_e5_labels.py first")
    src_sha = digest_file(src)
    if src_sha != SRC_SHA16:
        raise SystemExit(f"{SRC_NAME} has sha256 {src_sha}, expected {SRC_SHA16}; "
                         "the tracked E5 pool changed, so this check would not be "
                         "comparable with the published E5 numbers")
    df = pd.read_csv(src)
    assert list(df.columns) == ["seq", "tm_c", "tm_scaled01", "seq_len"], \
        f"unexpected columns: {list(df.columns)}"
    assert len(df) == SRC_ROWS, f"{len(df)} rows, expected {SRC_ROWS}"

    # The scaler to reuse, taken from the tracked table itself. If this is not
    # affine the recovered map would be wrong for the averaged labels.
    slope, intercept, fit_err = affine_from(df)
    if fit_err > 1e-6:
        raise SystemExit("data (i) label scaling is not affine to within 1e-6 C "
                         f"(max error {fit_err:.2e}); reusing it would be wrong")
    # Forward direction, as a function of tm_c.
    fwd_slope = 1.0 / slope
    fwd_intercept = -intercept / slope
    round_trip = float(np.abs(
        fwd_slope * df["tm_c"].to_numpy(dtype=float) + fwd_intercept
        - df["tm_scaled01"].to_numpy(dtype=float)).max())
    if round_trip > 1e-9:
        raise SystemExit(f"forward scaler disagrees with the table by {round_trip:.2e}")

    grp = df.groupby("seq", sort=False)
    tm_mean = grp["tm_c"].mean()
    counts = grp["tm_c"].size()
    sd = grp["tm_c"].std(ddof=1)            # NaN where a sequence appears once
    lengths = grp["seq_len"].agg(["min", "max"])
    assert (lengths["min"] == lengths["max"]).all(), \
        "the same sequence is recorded with two different lengths"

    assert len(tm_mean) == EXPECT_DISTINCT, \
        f"{len(tm_mean)} distinct sequences, expected {EXPECT_DISTINCT}"

    out = pd.DataFrame({
        "seq": tm_mean.index.to_numpy(),
        "tm_c": tm_mean.to_numpy(dtype=float),
        "tm_scaled01": fwd_slope * tm_mean.to_numpy(dtype=float) + fwd_intercept,
        "seq_len": lengths["min"].to_numpy(dtype=int),
        "n_measurements": counts.to_numpy(dtype=int),
        "tm_c_sd": sd.fillna(0.0).to_numpy(dtype=float),
    }).reset_index(drop=True)

    # Every sequence survives, exactly once.
    assert out["seq"].is_unique, "a sequence survived deduplication twice"
    assert int(out["n_measurements"].sum()) == SRC_ROWS, \
        "the measurement counts do not add back up to the original row count"

    # Sequences measured once must be bit-identical to the original pool, so any
    # change in the run can only come from the averaged ones.
    once = out[out["n_measurements"] == 1]
    orig_once = df[df["seq"].isin(set(once["seq"]))]
    merged = orig_once.merge(once, on="seq", suffixes=("_orig", "_dedup"))
    assert len(merged) == len(once), "a singleton sequence did not merge one-to-one"
    drift_c = float(np.abs(merged["tm_c_orig"] - merged["tm_c_dedup"]).max())
    drift_scaled = float(np.abs(merged["tm_scaled01_orig"]
                                - merged["tm_scaled01_dedup"]).max())
    assert drift_c == 0.0, f"a singleton's Tm moved by {drift_c} C"
    if drift_scaled > 1e-9:
        raise SystemExit(f"a singleton's scaled label moved by {drift_scaled:.2e}")

    lab = out["tm_scaled01"].to_numpy(dtype=float)
    if lab.min() < -1e-9 or lab.max() > 1 + 1e-9:
        raise SystemExit(f"tm_scaled01 outside [0,1]: [{lab.min()}, {lab.max()}]")

    # What a refit would have cost, for the record only (not applied).
    refit_slope, refit_intercept, _ = affine_from(out)
    refit_fwd = 1.0 / refit_slope
    refit_delta = float(np.abs(
        refit_fwd * out["tm_c"].to_numpy(dtype=float)
        - refit_intercept / refit_slope - lab).max())

    dup = out[out["n_measurements"] > 1]
    record = {
        "purpose": ("E5 sensitivity check: deduplicated data (i) pool, one row per "
                    "distinct sequence with the mean of its measurements"),
        "source_file": os.path.join("data/source_labels/rev_e5", SRC_NAME),
        "source_sha256_16": src_sha,
        "source_rows": SRC_ROWS,
        "n_rows": int(len(out)),
        "n_sequences_measured_once": int((out["n_measurements"] == 1).sum()),
        "n_sequences_averaged": int(len(dup)),
        "n_rows_collapsed": int(dup["n_measurements"].sum()),
        "measurements_per_sequence_max": int(out["n_measurements"].max()),
        "within_sequence_tm_sd_c": {
            "median": round(float(dup["tm_c_sd"].median()), 3),
            "mean": round(float(dup["tm_c_sd"].mean()), 3),
            "max": round(float(dup["tm_c_sd"].max()), 3),
            "ddof": 1,
            "over": "the 2,403 averaged sequences only",
        },
        "tm_c_sd_overall_c": round(float(out["tm_c"].std(ddof=0)), 3),
        "tm_c_median": round(float(out["tm_c"].median()), 3),
        "scaler": {
            "reused_from": os.path.join("data/source_labels/rev_e5", SRC_NAME),
            "slope_unit_per_c": fwd_slope,
            "intercept": fwd_intercept,
            "max_round_trip_error": round_trip,
            "refit_would_move_labels_by": refit_delta,
            "note": ("the original training-side scaler is reused, not refit, so "
                     "singleton sequences keep bit-identical labels and the only "
                     "change in the run is the collapsed duplicates"),
        },
        "unchanged": ["meltome_mixed_train.csv", "meltome_mixed_test.csv",
                      "megascale_single.csv"],
    }
    return out, record


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verify", action="store_true",
                    help="rebuild in memory and compare with the file on disk")
    args = ap.parse_args()

    out, record = build()
    record["sha256_16"] = digest_frame(out)
    print(f"data (i) deduplicated: {record['source_rows']} rows -> "
          f"{record['n_rows']} sequences")
    print(f"  {record['n_sequences_averaged']} sequences averaged over "
          f"{record['n_rows_collapsed']} rows "
          f"(up to {record['measurements_per_sequence_max']} measurements each)")
    print(f"  within-sequence Tm SD median "
          f"{record['within_sequence_tm_sd_c']['median']} C; pool Tm SD "
          f"{record['tm_c_sd_overall_c']} C, median {record['tm_c_median']} C")
    print(f"  scaler reused from the tracked pool "
          f"(a refit would have moved labels by {record['scaler']['refit_would_move_labels_by']:.2e})")

    path = os.path.join(LABELS_DIR, OUT_NAME)
    if args.verify:
        if not os.path.exists(path):
            print(f"  {OUT_NAME}: MISSING")
            return 1
        # Float columns are compared with a tolerance, not by digest: averaging
        # produces values whose decimal form does not survive a CSV round trip
        # bit-for-bit, and 1e-12 is far below any effect on a label in [0,1].
        disk = pd.read_csv(path)
        ok = list(disk.columns) == list(out.columns) and len(disk) == len(out)
        worst = 0.0
        if ok:
            for col in out.columns:
                if out[col].dtype.kind == "f":
                    gap = float(np.abs(disk[col].to_numpy(dtype=float)
                                       - out[col].to_numpy(dtype=float)).max())
                    worst = max(worst, gap)
                    ok &= gap <= 1e-12
                else:
                    ok &= disk[col].equals(out[col])
        print(f"  {OUT_NAME}: {'ok' if ok else 'DIFFERS'} "
              f"({record['n_rows']} rows, max float gap {worst:.1e})")
        return 0 if ok else 1

    out.to_csv(path, index=False)
    print(f"  wrote {os.path.relpath(path, REPO)} "
          f"({len(out)} rows, sha256 {record['sha256_16']})")
    rec_path = os.path.join(LABELS_DIR, RECORD_NAME)
    json.dump(record, open(rec_path, "w"), indent=2)
    print(f"  wrote {os.path.relpath(rec_path, REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
