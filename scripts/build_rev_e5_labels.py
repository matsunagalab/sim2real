#!/usr/bin/env python3
"""Build the E5 label tables from the two external datasets.

E5 (reviewer 1 (v)) asks whether broader protein data would strengthen the
conclusion. Two sources, both frozen-encoder only:

  data (i)   Meltome Atlas Tm, data/external/meltome/mixed_split.csv
  data (ii)  Tsuboyama mega-scale ddG, data/external/megascale/, config dataset3

Both are written into the schema the training harnesses read, so neither needs a
special loader: `seq` plus a label column already scaled to [0,1]. Provenance
columns are kept beside it and are not read by training.

  data/source_labels/rev_e5/meltome_mixed_{train,test}.csv
      seq, tm_c, tm_scaled01, seq_len
  data/source_labels/rev_e5/megascale_single.csv
      seq, ddg, ddg_neg, ddg_scaled01, wt_name, wt_cluster, mut_type

Decisions already fixed in REVISE.md and applied here:

  * data (i) keeps mixed_split.csv (the cross-species split), not the human
    subsets. Sequences longer than 1022 aa are DROPPED, not truncated: the label
    is the whole protein's Tm, so a truncated input would carry a label for
    something the model never sees. The count dropped is recorded.
  * data (i)'s Tm scaler is fit on the data (i) training side ONLY. Pattern (1)
    predicts nanobody Tm zero-shot and must invert with this scaler, never the
    one fit on the 57 nanobody sequences.
  * data (ii) uses dataset3 (wild-type dG < 4.75 kcal/mol, the range where ddG is
    estimable) and keeps only single-point mutants, `^[A-Z][0-9]+[A-Z]$`. The
    ThermoMPNN-split configs are avoided: they repeat each mutation once per split
    label, which would silently weight it about five times over.
  * data (ii)'s SIGN IS FLIPPED relative to this repository. MegaScale's ddG_ML is
    positive for stabilizing; this repository's `ddg` is positive for
    destabilizing and it is `ddg_neg = -ddg` that feeds the transform. So
    ddg_neg = ddG_ML directly, and ddg = -ddG_ML. Getting this backwards would
    teach the auxiliary head the opposite relationship, which is why the sign is
    asserted against the Stabilizing_mut flag below.

The label transform is the repository's own chain (data/convert_yj.ipynb, and the
recipe recorded in REVISE.md): RobustScaler, then Yeo-Johnson with
standardisation, then min-max to [0,1], fit on ddg_neg. Tm uses the chain
get_tm_scaler() uses instead -- RobustScaler then min-max, no Yeo-Johnson -- so
that data (i) is scaled the same way the experimental Tm is.

  uv run python scripts/build_rev_e5_labels.py
  uv run python scripts/build_rev_e5_labels.py --verify   # check, write nothing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re

import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import MinMaxScaler, PowerTransformer, RobustScaler

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(REPO, "data", "external")
OUT_DIR = os.path.join(REPO, "data", "source_labels", "rev_e5")

# ESM-2's max_position_embeddings is 1026; two special tokens leave 1024, so a
# sequence must be 1022 aa or shorter to be encoded whole.
MAX_AA = 1022
SINGLE_MUT = re.compile(r"^[A-Z][0-9]+[A-Z]$")


def ddg_chain(values: np.ndarray) -> np.ndarray:
    """The repository's ddG label transform, fit on the values given."""
    pipe = make_pipeline(RobustScaler(),
                         PowerTransformer(method="yeo-johnson", standardize=True),
                         MinMaxScaler(feature_range=(0, 1)))
    return pipe.fit_transform(values.reshape(-1, 1)).flatten()


def tm_chain(fit_values: np.ndarray, apply_values: np.ndarray) -> np.ndarray:
    """get_tm_scaler()'s chain, fit on one set of Tm values and applied to another."""
    pipe = make_pipeline(RobustScaler(), MinMaxScaler(feature_range=(0, 1)))
    pipe.fit(fit_values.reshape(-1, 1))
    return pipe.transform(apply_values.reshape(-1, 1)).flatten()


def digest(df: pd.DataFrame) -> str:
    return hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()[:16]


# ------------------------------------------------------------- data (i) ----
def build_meltome() -> tuple[dict[str, pd.DataFrame], dict]:
    src = os.path.join(EXT, "meltome", "mixed_split.csv")
    df = pd.read_csv(src)
    assert list(df.columns) == ["seqid", "label", "sequence", "split", "validation"], \
        f"unexpected meltome columns: {list(df.columns)}"
    n_all = len(df)
    assert n_all == 27951, f"meltome mixed_split.csv has {n_all} rows, expected 27951"

    df["seq_len"] = df["sequence"].str.len()
    kept = df[df["seq_len"] <= MAX_AA].copy()
    dropped = n_all - len(kept)

    # The upstream split is by MMseqs2 cluster, so it is kept as given rather than
    # redrawn: redrawing would put near-identical sequences on both sides.
    train = kept[kept["split"] == "train"].reset_index(drop=True)
    test = kept[kept["split"] == "test"].reset_index(drop=True)
    assert len(train) + len(test) == len(kept), "a kept row is in neither split"

    out = {}
    for name, part in (("train", train), ("test", test)):
        out[name] = pd.DataFrame({
            "seq": part["sequence"],
            "tm_c": part["label"],
            # Fit on the training side only, for both files.
            "tm_scaled01": tm_chain(train["label"].to_numpy(), part["label"].to_numpy()),
            "seq_len": part["seq_len"],
        })

    stats = {
        "source_file": "data/external/meltome/mixed_split.csv",
        "n_rows_upstream": int(n_all),
        "max_aa_kept": MAX_AA,
        "n_dropped_too_long": int(dropped),
        "frac_dropped": round(dropped / n_all, 4),
        "n_train": int(len(train)), "n_test": int(len(test)),
        "tm_c_train_median": round(float(train["label"].median()), 3),
        "tm_c_train_min": round(float(train["label"].min()), 3),
        "tm_c_train_max": round(float(train["label"].max()), 3),
        "seq_len_median": int(kept["seq_len"].median()),
        "seq_len_max": int(kept["seq_len"].max()),
        "seq_len_mean": round(float(kept["seq_len"].mean()), 1),
        "scaler": "RobustScaler + MinMaxScaler, fit on the data (i) training side only",
        "note": ("sequences longer than 1022 aa are dropped, not truncated; the label is "
                 "the whole protein's Tm. Measured in lysates and cells, not on purified "
                 "protein, and the Tm distribution sits about 17 C below the nanobodies'."),
    }
    return out, stats


# ------------------------------------------------------------ data (ii) ----
def build_megascale() -> tuple[pd.DataFrame, dict]:
    src = os.path.join(EXT, "megascale", "dataset3_train_0000.parquet")
    df = pd.read_parquet(src, columns=["aa_seq", "mut_type", "ddG_ML", "WT_name",
                                       "WT_cluster", "Stabilizing_mut"])
    n_all = len(df)
    assert n_all == 607839, f"megascale dataset3 has {n_all} rows, expected 607839"

    single = df[df["mut_type"].astype(str).str.fullmatch(SINGLE_MUT)].copy()
    assert len(single) == 389068, f"{len(single)} single mutants, expected 389068"
    single["ddG_ML"] = pd.to_numeric(single["ddG_ML"], errors="coerce")
    assert single["ddG_ML"].notna().all(), "a single mutant has a null ddG_ML"

    # Sign check, before anything is transformed. MegaScale marks stabilizing
    # mutations with a flag; every flagged row must have ddG_ML > 0, which is the
    # opposite of this repository's ddg and the reason for the flip below.
    flagged = single[single["Stabilizing_mut"].astype(str) == "True"]
    assert len(flagged) > 0, "no Stabilizing_mut=True rows to check the sign against"
    assert (flagged["ddG_ML"] > 0).all(), \
        "a Stabilizing_mut=True row has ddG_ML <= 0; the sign convention is not what E5 assumed"

    lengths = single["aa_seq"].str.len()
    assert lengths.max() <= 160, f"a MegaScale sequence is {lengths.max()} aa, over MAX_LENGTH=160"

    ddg_neg = single["ddG_ML"].to_numpy(float)          # positive = stabilizing
    out = pd.DataFrame({
        "seq": single["aa_seq"].to_numpy(),
        "ddg": -ddg_neg,                                 # repository convention
        "ddg_neg": ddg_neg,
        "ddg_scaled01": ddg_chain(ddg_neg),
        "wt_name": single["WT_name"].to_numpy(),
        "wt_cluster": single["WT_cluster"].to_numpy(),
        "mut_type": single["mut_type"].to_numpy(),
    })

    # The transform must be monotone in ddg_neg, or the auxiliary head would be
    # taught a scrambled ordering. Yeo-Johnson is monotone, so this is a guard
    # against a mis-ordered fit rather than against the method.
    order = np.argsort(ddg_neg)
    assert np.all(np.diff(out["ddg_scaled01"].to_numpy()[order]) >= -1e-9), \
        "ddg_scaled01 is not monotone in ddg_neg"

    stats = {
        "source_file": "data/external/megascale/dataset3_train_0000.parquet",
        "config": "dataset3 (wild-type dG < 4.75 kcal/mol)",
        "n_rows_upstream": int(n_all),
        "n_single_mutants": int(len(single)),
        "n_wt_domains": int(single["WT_name"].nunique()),
        "n_wt_clusters": int(single["WT_cluster"].nunique()),
        "ddG_ML_mean": round(float(ddg_neg.mean()), 4),
        "ddG_ML_sd": round(float(ddg_neg.std(ddof=0)), 4),
        "ddG_ML_min": round(float(ddg_neg.min()), 4),
        "ddG_ML_max": round(float(ddg_neg.max()), 4),
        "seq_len_min": int(lengths.min()), "seq_len_max": int(lengths.max()),
        "seq_len_median": int(lengths.median()),
        "sign_convention": ("ddG_ML > 0 is stabilizing upstream, verified against "
                            f"{len(flagged)} Stabilizing_mut=True rows; mapped to ddg_neg, "
                            "so ddg = -ddG_ML matches this repository's destabilizing-positive ddg"),
        "scaler": "RobustScaler + Yeo-Johnson (standardised) + MinMaxScaler, fit on ddg_neg",
    }
    return out, stats


# ------------------------------------------------------------------ main ----
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verify", action="store_true",
                    help="rebuild in memory and compare with the files on disk")
    args = ap.parse_args()

    print("Building data (i), Meltome Atlas Tm...")
    meltome, m_stats = build_meltome()
    print(f"  kept {m_stats['n_train']} train + {m_stats['n_test']} test, "
          f"dropped {m_stats['n_dropped_too_long']} over {MAX_AA} aa "
          f"({100 * m_stats['frac_dropped']:.1f}%)")
    print(f"  Tm median {m_stats['tm_c_train_median']} C, "
          f"length median {m_stats['seq_len_median']} aa, max {m_stats['seq_len_max']} aa")

    print("Building data (ii), MegaScale ddG...")
    mega, g_stats = build_megascale()
    print(f"  {g_stats['n_single_mutants']} single mutants over "
          f"{g_stats['n_wt_domains']} domains / {g_stats['n_wt_clusters']} clusters")
    print(f"  ddG_ML mean {g_stats['ddG_ML_mean']} SD {g_stats['ddG_ML_sd']} kcal/mol, "
          f"sign verified; length {g_stats['seq_len_min']}-{g_stats['seq_len_max']} aa")

    files = {"meltome_mixed_train.csv": meltome["train"],
             "meltome_mixed_test.csv": meltome["test"],
             "megascale_single.csv": mega}
    record = {"data_i": m_stats, "data_ii": g_stats, "files": {}}
    for name, df in files.items():
        record["files"][name] = {"n_rows": int(len(df)), "sha256_16": digest(df),
                                 "columns": list(df.columns)}

    if args.verify:
        rc = 0
        for name, df in files.items():
            path = os.path.join(OUT_DIR, name)
            if not os.path.exists(path):
                print(f"  {name}: MISSING")
                rc = 1
                continue
            on_disk = digest(pd.read_csv(path))
            ok = on_disk == digest(df)
            print(f"  {name}: {'ok' if ok else 'DIFFERS'} ({digest(df)}, {len(df)} rows)")
            rc |= 0 if ok else 1
        return rc

    os.makedirs(OUT_DIR, exist_ok=True)
    for name, df in files.items():
        path = os.path.join(OUT_DIR, name)
        df.to_csv(path, index=False)
        print(f"  wrote {os.path.relpath(path, REPO)} "
              f"({len(df)} rows, sha256 {record['files'][name]['sha256_16']})")
    json.dump(record, open(os.path.join(OUT_DIR, "LABELS.json"), "w"), indent=2)
    print(f"  wrote {os.path.relpath(os.path.join(OUT_DIR, 'LABELS.json'), REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
