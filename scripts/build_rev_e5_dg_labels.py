#!/usr/bin/env python3
"""Build the folding-free-energy (dG) variant of E5's data (ii) pool.

E5's data (ii) condition was built on MegaScale's ddG_ML, the change in folding
free energy a single mutation causes. That label is defined RELATIVE TO ITS
PARENT domain, and E5 draws its subsets uniformly from 389,068 mutations over 412
wild types, so at n = 320 a subset holds about 1.4 mutations per parent (218-229
distinct wild types, 71-80 of them with two or more). The auxiliary head
therefore sees one variant sequence and one relative number per parent, with no
second variant of the same parent to form the contrast the label encodes: the
same ddG means different stability depending on whose parent it is, and nothing
in the input says whose. The condition tests "scattered relative labels", not
"mutational stability data".

dG_ML is the SAME measurement expressed absolutely: the folding free energy of
that variant sequence itself. One sequence, one physical quantity, exactly the
shape of the nanobody Tm task, and meaningful under uniform sampling. This script
writes that pool. Nothing existing is touched:

  data/source_labels/rev_e5/megascale_single_dg.csv
      seq, dg, dg_scaled01, wt_name, wt_cluster, mut_type

Decisions:

  * The same 389,068 single mutants as megascale_single.csv, in the same row
    order, so the two conditions differ in the LABEL COLUMN ONLY. That is checked
    against the tracked file's digest and sequences below.
  * dG_ML, not deltaG. The two columns are identical in dataset3 (verified here),
    and dG_ML is the column ddG_ML is derived from: dG_ML(variant) -
    dG_ML(parent) = ddG_ML.
  * SIGN. For dG_ML, larger is MORE stable, which is the direction this
    repository calls ddg_neg. So dg_scaled01 = chain(dG_ML) directly, matching how
    the ddG pool mapped ddg_neg = ddG_ML. There is no `ddg` column here: negating
    an absolute free energy would not mean anything, and training reads only the
    scaled column.
  * Wild-type rows stay out, as in the ddG pool. Adding the 2,022 of them would
    change the pool's composition as well as its label, and a variant's dG is
    already absolute without them.
  * The label transform is the repository's own chain, refit on dG_ML: the
    distributions differ (dG_ML mean 2.12 SD 1.28 against ddG_ML mean -0.76 SD
    1.02), so reusing the ddG fit would push the labels off [0,1].

  uv run python scripts/build_rev_e5_dg_labels.py
  uv run python scripts/build_rev_e5_dg_labels.py --verify   # check, write nothing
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
LABELS_DIR = os.path.join(REPO, "data", "source_labels", "rev_e5")
SRC_PARQUET = os.path.join(EXT, "megascale", "dataset3_train_0000.parquet")
REF_NAME = "megascale_single.csv"
OUT_NAME = "megascale_single_dg.csv"
RECORD_NAME = "LABELS_DG.json"

# The tracked ddG pool this one must line up with, row for row.
REF_SHA16 = "f8b6d0d8e87ddb32"
REF_ROWS = 389068
SINGLE_MUT = re.compile(r"^[A-Z][0-9]+[A-Z]$")
# Only mutations this far above zero settle the sign; see build().
SIGN_CHECK_DDG = 0.2


def digest_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def digest_frame(df: pd.DataFrame) -> str:
    return hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()[:16]


def ddg_chain(values: np.ndarray) -> np.ndarray:
    """The repository's label transform (data/convert_yj.ipynb), fit on `values`."""
    pipe = make_pipeline(RobustScaler(),
                         PowerTransformer(method="yeo-johnson", standardize=True),
                         MinMaxScaler(feature_range=(0, 1)))
    return pipe.fit_transform(values.reshape(-1, 1)).flatten()


def build() -> tuple[pd.DataFrame, dict]:
    ref_path = os.path.join(LABELS_DIR, REF_NAME)
    if not os.path.exists(ref_path):
        raise SystemExit(f"missing {os.path.relpath(ref_path, REPO)} -- run "
                         "scripts/build_rev_e5_labels.py first")
    ref_sha = digest_file(ref_path)
    if ref_sha != REF_SHA16:
        raise SystemExit(f"{REF_NAME} has sha256 {ref_sha}, expected {REF_SHA16}; "
                         "the tracked ddG pool changed, so a dG pool built here "
                         "would not be the same-rows comparison it claims to be")
    ref = pd.read_csv(ref_path, usecols=["seq", "ddg_neg", "wt_name", "mut_type"],
                      low_memory=False)
    assert len(ref) == REF_ROWS, f"{len(ref)} reference rows, expected {REF_ROWS}"

    if not os.path.exists(SRC_PARQUET):
        raise SystemExit(f"missing {os.path.relpath(SRC_PARQUET, REPO)} -- run "
                         "scripts/fetch_external_data.py first")
    df = pd.read_parquet(SRC_PARQUET, columns=["aa_seq", "mut_type", "dG_ML", "ddG_ML",
                                               "deltaG", "WT_name", "WT_cluster"])
    assert len(df) == 607839, f"megascale dataset3 has {len(df)} rows, expected 607839"
    wt = df[df["mut_type"].astype(str) == "wt"].copy()
    single = df[df["mut_type"].astype(str).str.fullmatch(SINGLE_MUT)].copy()
    assert len(single) == REF_ROWS, f"{len(single)} single mutants, expected {REF_ROWS}"
    for col in ("dG_ML", "ddG_ML", "deltaG"):
        single[col] = pd.to_numeric(single[col], errors="coerce")
    assert single["dG_ML"].notna().all(), "a single mutant has a null dG_ML"

    # Same rows, same order as the tracked ddG pool: only the label may differ.
    assert (single["aa_seq"].to_numpy() == ref["seq"].to_numpy()).all(), \
        "the dG rows are not the ddG pool's rows in the same order"
    assert (single["mut_type"].astype(str).to_numpy() == ref["mut_type"].to_numpy()).all(), \
        "mut_type disagrees with the tracked ddG pool"

    # dG_ML and deltaG are the same quantity in dataset3; fail rather than guess
    # if that stops being true upstream.
    gap = float(np.abs(single["dG_ML"] - single["deltaG"]).max())
    if gap > 1e-6:
        raise SystemExit(f"dG_ML and deltaG differ by up to {gap:.2e} kcal/mol; "
                         "dataset3 changed and the column choice needs revisiting")

    # dG is the quantity ddG is a difference of. Checking it here is what
    # establishes that this pool carries the same measurement, absolutely.
    wt["dG_ML"] = pd.to_numeric(wt["dG_ML"], errors="coerce")
    wt_dg = wt.groupby(wt["WT_name"].astype(str), observed=True)["dG_ML"].mean()
    parent = single["WT_name"].astype(str).map(wt_dg)
    assert parent.notna().all(), "a single mutant's wild type has no dG_ML"
    residual = np.abs(single["dG_ML"] - parent - single["ddG_ML"])
    assert float(residual.median()) < 0.05, \
        f"dG - dG(parent) does not reproduce ddG (median residual {residual.median():.3f})"

    # The repository's ddg_neg direction is "larger = more stable". dG_ML already
    # points that way, so no flip. Confirm it against the parent comparison: a
    # stabilizing mutation must raise dG above its parent's. The cut at 0.2
    # kcal/mol is there because the parent dG used here is the mean of that wild
    # type's replicate measurements, which carries about 0.014 kcal/mol of noise;
    # below the cut that noise, not the sign, decides the comparison (every one of
    # the rows failing it at ddG_ML > 0 has ddG_ML < 0.17).
    stab = single["ddG_ML"] > SIGN_CHECK_DDG
    assert stab.sum() > 1000, "too few clearly stabilizing mutations to check the sign"
    frac_up = float((single.loc[stab, "dG_ML"] > parent[stab]).mean())
    assert frac_up > 0.999, \
        f"only {frac_up:.4f} of mutations with ddG_ML > {SIGN_CHECK_DDG} have dG above " \
        "their parent's; the dG sign convention is not what this script assumes"

    dg = single["dG_ML"].to_numpy(float)            # positive, larger = more stable
    out = pd.DataFrame({
        "seq": single["aa_seq"].to_numpy(),
        "dg": dg,
        "dg_scaled01": ddg_chain(dg),
        "wt_name": single["WT_name"].to_numpy(),
        "wt_cluster": single["WT_cluster"].to_numpy(),
        "mut_type": single["mut_type"].to_numpy(),
    })

    order = np.argsort(dg)
    assert np.all(np.diff(out["dg_scaled01"].to_numpy()[order]) >= -1e-9), \
        "dg_scaled01 is not monotone in dG_ML"
    lab = out["dg_scaled01"].to_numpy()
    if lab.min() < -1e-9 or lab.max() > 1 + 1e-9:
        raise SystemExit(f"dg_scaled01 outside [0,1]: [{lab.min()}, {lab.max()}]")

    lengths = out["seq"].str.len()
    assert lengths.max() <= 160, f"a sequence is {lengths.max()} aa, over MAX_LENGTH=160"

    # How different a task this is from the ddG pool, for the record.
    rho = float(pd.Series(dg).corr(ref["ddg_neg"], method="spearman"))
    clipped_lo = float((dg <= -0.999).mean())
    clipped_hi = float((dg >= 4.999).mean())

    record = {
        "purpose": ("E5 data (ii) expressed as an absolute per-sequence quantity: "
                    "folding free energy dG_ML of the variant itself, replacing the "
                    "parent-relative ddG_ML. Uniform subset sampling gives about 1.4 "
                    "mutations per parent at n = 320, so a relative label has no "
                    "within-parent contrast to be read against; an absolute one does."),
        "source_file": os.path.relpath(SRC_PARQUET, REPO),
        "config": "dataset3 (wild-type dG < 4.75 kcal/mol)",
        "reference_pool": os.path.join("data/source_labels/rev_e5", REF_NAME),
        "reference_sha256_16": ref_sha,
        "label_column": "dg_scaled01",
        "n_rows": int(len(out)),
        "n_wt_domains": int(out["wt_name"].nunique()),
        "n_wt_clusters": int(out["wt_cluster"].nunique()),
        "dG_ML_mean": round(float(dg.mean()), 4),
        "dG_ML_sd": round(float(dg.std(ddof=0)), 4),
        "dG_ML_min": round(float(dg.min()), 4),
        "dG_ML_max": round(float(dg.max()), 4),
        "frac_at_assay_floor_-1": round(clipped_lo, 8),
        "frac_at_assay_ceiling_5": round(clipped_hi, 8),
        "spearman_dG_vs_ddG": round(rho, 4),
        "ddG_reconstruction_residual_kcal": {
            "median": round(float(residual.median()), 4),
            "max": round(float(residual.max()), 4),
            "note": "dG_ML(variant) - dG_ML(parent) against ddG_ML, over all 389,068 rows",
        },
        "seq_len_min": int(lengths.min()), "seq_len_max": int(lengths.max()),
        "seq_len_median": int(lengths.median()),
        "sign_convention": ("dG_ML larger = more stable, the same direction as this "
                            f"repository's ddg_neg, so no flip; {frac_up:.4f} of the "
                            f"{int(stab.sum())} mutations with ddG_ML > {SIGN_CHECK_DDG} "
                            "kcal/mol sit above their parent's dG"),
        "scaler": ("RobustScaler + Yeo-Johnson (standardised) + MinMaxScaler, refit on "
                   "dG_ML; the ddG fit cannot be reused because the distributions differ"),
        "unchanged": ["megascale_single.csv", "meltome_mixed_train.csv",
                      "meltome_mixed_test.csv", "meltome_mixed_train_dedup.csv"],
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
    print(f"data (ii) as absolute dG: {record['n_rows']} single mutants over "
          f"{record['n_wt_domains']} domains / {record['n_wt_clusters']} clusters")
    print(f"  dG_ML mean {record['dG_ML_mean']} SD {record['dG_ML_sd']} kcal/mol, "
          f"range {record['dG_ML_min']} to {record['dG_ML_max']}")
    print(f"  Spearman vs the ddG pool's label: {record['spearman_dG_vs_ddG']}; "
          f"dG - dG(parent) reproduces ddG to "
          f"{record['ddG_reconstruction_residual_kcal']['median']} kcal/mol (median)")

    path = os.path.join(LABELS_DIR, OUT_NAME)
    if args.verify:
        if not os.path.exists(path):
            print(f"  {OUT_NAME}: MISSING")
            return 1
        disk = pd.read_csv(path, low_memory=False)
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
                    ok &= disk[col].astype(str).equals(out[col].astype(str))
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
