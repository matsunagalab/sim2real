#!/usr/bin/env python3
"""Derive the three E4 resplits of the 171 experimental Tm sequences.

E4 asks whether the FEP gain survives a different train/selection split. Only the
57 + 114 = 171 sequences of data/nbbench/train.csv and val.csv are redrawn, at the
same 57:114 ratio, under three seeds. The 396-example test split is untouched and
is not written here at all: holding it fixed is what makes the three resplits
comparable, and prepare.py has no way to move it.

The tracked csv files are never modified. Each resplit is written as a derived
train.csv / val.csv pair under data/nbbench/rev_e4_splits/split<k>/, which
scripts/run_rev_e4.py points prepare.py at through NBBENCH_TRAIN_CSV /
NBBENCH_VAL_CSV.

  uv run python scripts/build_rev_e4_splits.py
  uv run python scripts/build_rev_e4_splits.py --verify   # check, write nothing

Checks that run every time, before anything is written:
  * train.csv + val.csv is exactly the tracked train_171.csv (same 171 rows), so
    the pool is the documented one and not some stale file;
  * no sequence is duplicated inside the pool, and none of the 171 appears in the
    396-example test split;
  * each resplit is a partition: 57 + 114 rows, disjoint, union equal to the pool;
  * the three resplits differ from each other and from the original split.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NBBENCH = os.path.join(REPO, "data", "nbbench")
OUT_DIR = os.path.join(NBBENCH, "rev_e4_splits")

N_TRAIN = 57
N_VAL = 114
SEEDS = (1, 2, 3)


def rowset(df: pd.DataFrame) -> set[tuple[str, float]]:
    return set(zip(df["text"], df["label"]))


def digest(df: pd.DataFrame) -> str:
    """Order-sensitive fingerprint, so a rewritten file can be compared exactly."""
    payload = df[["text", "label"]].to_csv(index=False).encode()
    return hashlib.sha256(payload).hexdigest()[:16]


def load_pool() -> pd.DataFrame:
    """The 171 sequences, in train-then-val order, with the documented checks."""
    train = pd.read_csv(os.path.join(NBBENCH, "train.csv"))
    val = pd.read_csv(os.path.join(NBBENCH, "val.csv"))
    pool171 = pd.read_csv(os.path.join(NBBENCH, "train_171.csv"))
    test = pd.read_csv(os.path.join(NBBENCH, "test.csv"))

    if (len(train), len(val), len(test)) != (N_TRAIN, N_VAL, 396):
        raise SystemExit(f"unexpected split sizes: {len(train)}/{len(val)}/{len(test)}; "
                         "CLAUDE.md documents 57/114/396")
    pool = pd.concat([train, val], ignore_index=True)
    if rowset(pool) != rowset(pool171):
        raise SystemExit("train.csv + val.csv does not match data/nbbench/train_171.csv; "
                         "resolve that before deriving resplits")
    if pool["text"].duplicated().any():
        raise SystemExit("duplicate sequences inside the 171-sequence pool")
    overlap = set(pool["text"]) & set(test["text"])
    if overlap:
        raise SystemExit(f"{len(overlap)} pool sequence(s) also in the test split")
    return pool


def resplit(pool: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Permute the pool with this seed and cut it 57:114."""
    order = np.random.default_rng(seed).permutation(len(pool))
    train = pool.iloc[order[:N_TRAIN]].reset_index(drop=True)
    val = pool.iloc[order[N_TRAIN:]].reset_index(drop=True)
    if len(val) != N_VAL:
        raise SystemExit(f"seed {seed}: val has {len(val)} rows, expected {N_VAL}")
    if rowset(train) & rowset(val):
        raise SystemExit(f"seed {seed}: train and val overlap")
    if rowset(train) | rowset(val) != rowset(pool):
        raise SystemExit(f"seed {seed}: union is not the pool")
    return train, val


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verify", action="store_true",
                    help="run the checks and compare with files already on disk")
    args = ap.parse_args()

    pool = load_pool()
    orig_train = rowset(pd.read_csv(os.path.join(NBBENCH, "train.csv")))

    record: dict[str, dict] = {}
    seen: dict[frozenset, int] = {}
    for seed in SEEDS:
        train, val = resplit(pool, seed)
        key = frozenset(rowset(train))
        if key in seen:
            raise SystemExit(f"seed {seed} reproduces the training set of seed {seen[key]}")
        seen[key] = seed
        shared = len(key & orig_train)
        if key == frozenset(orig_train):
            raise SystemExit(f"seed {seed} reproduces the original training set")

        sub = os.path.join(OUT_DIR, f"split{seed}")
        info = {"seed": seed, "n_train": len(train), "n_val": len(val),
                "train_sha256_16": digest(train), "val_sha256_16": digest(val),
                "shared_with_original_train": shared,
                "train_label_mean": round(float(train["label"].mean()), 3),
                "val_label_mean": round(float(val["label"].mean()), 3)}
        record[f"split{seed}"] = info

        if args.verify:
            for name, df in (("train.csv", train), ("val.csv", val)):
                path = os.path.join(sub, name)
                if not os.path.exists(path):
                    print(f"split{seed}/{name}: MISSING")
                    continue
                on_disk = digest(pd.read_csv(path))
                want = digest(df)
                print(f"split{seed}/{name}: {'ok' if on_disk == want else 'DIFFERS'} ({want})")
        else:
            os.makedirs(sub, exist_ok=True)
            train.to_csv(os.path.join(sub, "train.csv"), index=False)
            val.to_csv(os.path.join(sub, "val.csv"), index=False)
            print(f"wrote split{seed}: {len(train)} train / {len(val)} val "
                  f"({shared}/{N_TRAIN} of the original training sequences, "
                  f"train mean Tm {info['train_label_mean']} °C)")

    if not args.verify:
        meta = {"pool": "data/nbbench/train.csv + data/nbbench/val.csv (171 sequences)",
                "ratio": f"{N_TRAIN}:{N_VAL}",
                "test_split": "data/nbbench/test.csv (396, fixed, not rewritten)",
                "generator": "numpy default_rng(seed).permutation",
                "splits": record}
        with open(os.path.join(OUT_DIR, "SPLITS.json"), "w") as f:
            json.dump(meta, f, indent=2)
        print(f"wrote {os.path.relpath(os.path.join(OUT_DIR, 'SPLITS.json'), REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
