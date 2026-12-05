#!/usr/bin/env python3
"""Build the derived FEP label tables for E2 (Gaussian noise) and E3 (shuffle).

E2 asks how label error propagates into Tm accuracy; E3 asks whether the gain is
the labels' content or just regularisation. Both are variants of the Fig. 3 FEP
condition, so both reuse its exact variant set and differ only in the label column.

Nothing existing is modified. New tables land in data/source_labels/rev_e2e3/ and
are registered in data/source_labels/MANIFEST_rev.tsv, a separate manifest that
prepare.py merges only when EXTRA_SOURCE_LABEL_MANIFEST points at it. The tracked
MANIFEST.tsv keeps its meaning: used_in_current_manuscript refers to the current
manuscript, and these revision labels are not part of it.

E2, noise
  Noise goes on the RAW ddG in kcal/mol, before the label transform, because the
  transform's whole point is to map physical units onto [0,1] and adding noise
  afterwards would have no physical reading. The chain is then re-fit:

      ddg_neg = -ddg  ->  RobustScaler  ->  PowerTransformer(yeo-johnson,
      standardize=True)  ->  MinMaxScaler(0,1)

  which is the recipe in data/convert_yj.ipynb that produced the tracked
  ddg_scaled01, reproduced here bit for bit (asserted at sigma = 0).

  The fit runs over the FULL 435 (1MEL) / 409 (4IDL) rows and is only then
  subsetted to the 421/389 variants Fig. 3 trains on, because that is how the
  tracked labels were made -- fig3_matched/FEP_*.csv holds a row subset of the
  full-table fit, not a refit on 421/389. Refitting on the subset instead would
  shift every label and break comparability with the sigma = 0 condition.

  sigma = 0 is NOT written: that condition is the tracked results/fig3_FEP_frozen.

E3, shuffle
  The sequence-to-label correspondence is permuted WITHIN each structure, so each
  structure's label distribution is preserved exactly and only the pairing is
  destroyed. Applied to the 421/389 set directly, since that is what is trained on.

  uv run python scripts/build_rev_e2e3_labels.py
  uv run python scripts/build_rev_e2e3_labels.py --check   # verify, write nothing
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os

import numpy as np
from sklearn.preprocessing import RobustScaler, PowerTransformer, MinMaxScaler
from sklearn.pipeline import make_pipeline

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO, "data", "source_labels", "rev_e2e3")
REV_MANIFEST = os.path.join(REPO, "data", "source_labels", "MANIFEST_rev.tsv")

# Full processed tables the transform is fit on, and the Fig. 3 variant subset.
FULL = {"1mel": "data/source_labels/fep/fep1mel_435_processed.csv",
        "4idl": "data/source_labels/fep/fep4idl_409_processed.csv"}
SUBSET = {"1mel": "data/source_labels/fig3_matched/FEP_1mel.csv",
          "4idl": "data/source_labels/fig3_matched/FEP_4idl.csv"}
STRUCT = {"1mel": "1MEL", "4idl": "4IDL"}

SIGMAS = (1.0, 2.0, 3.0, 5.0, 10.0)
N_SEEDS = 3
TOL = 1e-9


def read_csv(rel: str) -> list[dict]:
    with open(os.path.join(REPO, rel), encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def transform(ddg: np.ndarray) -> np.ndarray:
    """data/convert_yj.ipynb, cell 0: the recipe behind every tracked ddg_scaled01."""
    pipe = make_pipeline(
        RobustScaler(),
        PowerTransformer(method="yeo-johnson", standardize=True),
        MinMaxScaler(feature_range=(0, 1)),
    )
    return pipe.fit_transform((-ddg).reshape(-1, 1)).ravel()


def seed_for(scaffold: str, tag: str, k: int) -> int:
    """Deterministic per (structure, condition, replicate), independent of order."""
    h = hashlib.sha256(f"rev_e2e3|{scaffold}|{tag}|{k}".encode()).digest()
    return int.from_bytes(h[:4], "big")


def load(scaffold: str):
    full = read_csv(FULL[scaffold])
    ddg = np.array([float(r["ddg"]) for r in full])
    seqs = [r["seq"] for r in full]
    tracked = {r["seq"]: float(r["ddg_scaled01"]) for r in read_csv(SUBSET[scaffold])}
    assert set(tracked) <= set(seqs), f"{scaffold}: Fig. 3 variants not all in the full table"
    return seqs, ddg, tracked


def verify_baseline(scaffold: str) -> None:
    """sigma = 0 must reproduce the tracked labels, or the recipe is wrong."""
    seqs, ddg, tracked = load(scaffold)
    scaled = transform(ddg)
    worst = max(abs(scaled[i] - tracked[s]) for i, s in enumerate(seqs) if s in tracked)
    assert worst < TOL, (f"{scaffold}: reproducing the tracked labels at sigma=0 is off by "
                         f"{worst:.3e}; the transform recipe does not match")
    print(f"  {STRUCT[scaffold]}: sigma=0 reproduces the tracked labels "
          f"(max |diff| = {worst:.1e}, {len(tracked)} variants of {len(seqs)})")


def write_table(path: str, rows: list[tuple[str, float, float, float]]) -> str:
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["seq", "ddg", "ddg_neg", "ddg_scaled01"])
        for seq, d, dn, s in rows:
            w.writerow([seq, f"{d:.10f}", f"{dn:.10f}", f"{s:.10f}"])
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def build(check_only: bool) -> None:
    print("Verifying the transform against the tracked labels...")
    for sc in FULL:
        verify_baseline(sc)
    if check_only:
        print("--check: nothing written")
        return

    os.makedirs(OUT_DIR, exist_ok=True)
    manifest_rows: list[list[str]] = []

    for sc in FULL:
        seqs, ddg, tracked = load(sc)
        keep = [i for i, s in enumerate(seqs) if s in tracked]
        sd = float(ddg.std(ddof=1))

        # ---- E2: noise on the raw ddG, then re-fit, then subset ----
        for sigma in SIGMAS:
            for k in range(1, N_SEEDS + 1):
                rng = np.random.default_rng(seed_for(sc, f"noise{sigma:g}", k))
                noisy = ddg + rng.normal(0.0, sigma, size=ddg.shape)
                scaled = transform(noisy)
                rows = [(seqs[i], noisy[i], -noisy[i], scaled[i]) for i in keep]
                key = f"REV_FEP_SIG{sigma:g}_S{k}"
                name = f"{key}_{sc}.csv"
                digest = write_table(os.path.join(OUT_DIR, name), rows)
                manifest_rows.append([
                    key, "FEP ddG + Gaussian noise", STRUCT[sc],
                    "Fig. 3 variant set (421/389)", f"FEP, sigma={sigma:g} kcal/mol",
                    f"data/source_labels/rev_e2e3/{name}", FULL[sc], str(len(rows)),
                    f"--ddg-source {key}", "no", digest,
                    (f"E2 revision label. Noise N(0,{sigma:g}) added to the raw ddG "
                     f"({sigma / sd:.2f} SD of this structure's ddG, SD={sd:.3f}), "
                     f"transform re-fit on all {len(seqs)} rows, then subset to "
                     f"{len(rows)}. Replicate {k}/{N_SEEDS}, "
                     f"seed {seed_for(sc, f'noise{sigma:g}', k)}."),
                ])

        # ---- E3: permute the pairing within this structure ----
        sub_seqs = [seqs[i] for i in keep]
        sub_ddg = np.array([ddg[i] for i in keep])
        sub_scaled = np.array([tracked[s] for s in sub_seqs])
        for k in range(1, N_SEEDS + 1):
            rng = np.random.default_rng(seed_for(sc, "shuffle", k))
            perm = rng.permutation(len(sub_seqs))
            assert not np.array_equal(perm, np.arange(len(perm))), "identity permutation"
            rows = [(sub_seqs[i], sub_ddg[perm[i]], -sub_ddg[perm[i]], sub_scaled[perm[i]])
                    for i in range(len(sub_seqs))]
            after = np.sort([r[3] for r in rows])
            assert np.allclose(after, np.sort(sub_scaled)), "shuffle changed the label multiset"
            key = f"REV_FEP_SHUF_S{k}"
            name = f"{key}_{sc}.csv"
            digest = write_table(os.path.join(OUT_DIR, name), rows)
            moved = int(sum(1 for i in range(len(perm)) if perm[i] != i))
            manifest_rows.append([
                key, "FEP ddG, sequence-label pairing shuffled", STRUCT[sc],
                "Fig. 3 variant set (421/389)", "FEP, within-structure permutation",
                f"data/source_labels/rev_e2e3/{name}", SUBSET[sc], str(len(rows)),
                f"--ddg-source {key}", "no", digest,
                (f"E3 revision label. Pairing permuted within {STRUCT[sc]} only, so the "
                 f"label distribution is unchanged; {moved}/{len(perm)} sequences moved. "
                 f"Replicate {k}/{N_SEEDS}, seed {seed_for(sc, 'shuffle', k)}."),
            ])

    header = ["source_key", "label_family", "structure", "variant_set",
              "scorer_or_generator", "processed_csv", "parent_csv", "n_rows",
              "prepare_argument", "used_in_current_manuscript", "sha256_16", "notes"]
    manifest_rows.sort(key=lambda r: (r[0], r[2]))
    with open(REV_MANIFEST, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(header)
        w.writerows(manifest_rows)

    keys = sorted({r[0] for r in manifest_rows})
    print(f"\nWrote {len(manifest_rows)} tables to {os.path.relpath(OUT_DIR, REPO)}")
    print(f"Wrote {os.path.relpath(REV_MANIFEST, REPO)} with {len(keys)} source keys:")
    for k in keys:
        print(f"  {k}")
    print("\nEvery row is used_in_current_manuscript=no. prepare.py reads this file only\n"
          "when EXTRA_SOURCE_LABEL_MANIFEST points at it, so MANIFEST.tsv is untouched.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                    help="verify the transform reproduces the tracked labels, write nothing")
    build(ap.parse_args().check)
