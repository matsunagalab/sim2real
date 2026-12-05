#!/usr/bin/env python3
"""E10: computational error of the FEP ddG labels (hysteresis).

FEP (hysteresis, decided 2026-11-23)
    For every mutation, the folded-state transformation was run forward
    (WT -> mutant) and backward (mutant -> WT).  The label uses
    dG_fold = (dG_fwd - dG_bwd) / 2, and ddG = dG_fold - dG_unf(WT->mut), where
    dG_unf is a tripeptide reference shared by all mutations of the same
    residue pair.  We report
        h_fold = |dG_fwd + dG_bwd|            (0 for a converged pair)
        h_unf  = same for the tripeptide reference
        h_ddg  = sqrt(h_fold^2 + h_unf^2)      (approximate, not a strict error
                                               propagation; see REVISE.md E10)
    Tripeptide raw output exists only for the Ile and Asp references (and not
    for every WT residue).  Where it is missing, h_unf is imputed with the median
    of the available tripeptide hystereses and flagged ``h_unf_imputed``.

    Consistency checks (asserted):
      * PROVENANCE.tsv rows equal the processed label tables row by row;
      * for each (source, WT, mut) group, dG_fold - ddG_label (the implied
        unfolded reference) is nearly constant, i.e. the raw files are the ones
        behind the labels.

Rosetta: not computed here.  ddg_monomer was run with 50 iterations and the
    label is the min-based estimate, but the per-iteration output of the run behind
    the labels has not been located.  A later rerun with the same settings exists
    in the deposit but is NOT used as a substitute (2026-11-23 decision).

FoldX: BuildModel was run with one run per mutation (no replicates) and no
FoldX binary is available here, so no statistical error is computed.

All raw inputs live outside the repository and are only read.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AA3 = {"ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C", "GLN": "Q", "GLU": "E",
       "GLY": "G", "HIS": "H", "HSD": "H", "HSE": "H", "HSP": "H", "ILE": "I", "LEU": "L",
       "LYS": "K", "MET": "M", "PHE": "F", "PRO": "P", "SER": "S", "THR": "T", "TRP": "W",
       "TYR": "Y", "VAL": "V"}
# Roots of the raw NAMD FEP output. These runs are not distributed with this
# repository; set the three environment variables to point at them.
#   FEP_RAW_ALA_GLN_ASP : alanine/glutamine/aspartate scans and the unfolded references
#   FEP_RAW_ILE         : isoleucine scans and the tripeptide references
#   FEP_RAW_4IDL_ALA    : the 4IDL alanine scan
R_AGD = os.environ.get("FEP_RAW_ALA_GLN_ASP", "")
R_ILE = os.environ.get("FEP_RAW_ILE", "")
R_4IDL = os.environ.get("FEP_RAW_4IDL_ALA", "")
# folded-state FEP roots, keyed by the PROVENANCE ``source`` column
FEP_ROOTS = {
    "odas:1mel": f"{R_AGD}/1mel/ionized-FEP",
    "odas:1mel_glnscan_all": f"{R_AGD}/1mel_glnscan_all/ionized-FEP",
    "odas:1mel_aspscan": f"{R_AGD}/1mel_aspscan/ionized-FEP",
    "kazu:1mel_ile": f"{R_ILE}/1mel_ile/ionized-FEP",
    "yasu:4idl": f"{R_4IDL}/ionized-FEP",
    "odas:4idl_glnscan_all": f"{R_AGD}/4idl_glnscan_all/ionized-FEP",
    "odas:4idl_aspscan": f"{R_AGD}/4idl_aspscan/ionized-FEP",
    "kazu:4idl_ile": f"{R_ILE}/4idl_ile/ionized-FEP",
}
# directory residue number = PROVENANCE pos + offset
POS_OFFSET = {"1mel": 1, "4idl": 0}
UNF_ROOTS = {  # mutant residue -> glob of tripeptide reference runs
    "I": f"{R_ILE}/peptide/*/ionized-FEP/2-*2ILE",
    "D": f"{R_AGD}/unfolded/*2Asp/ionized-FEP/2-*2ASP",
}


def final_dg(fn: str) -> float | None:
    """Last 'net change until now' of a NAMD .fepout (reads only the file tail)."""
    try:
        size = os.path.getsize(fn)
    except OSError:
        return None
    with open(fn, "rb") as fh:
        fh.seek(max(0, size - 20000))
        tail = fh.read().decode(errors="ignore")
    val = None
    for line in tail.splitlines():
        if line.startswith("#Free energy change"):
            val = float(line.split("net change until now is")[1].split()[0])
    return val


def fwd_bwd(d: str) -> tuple[float | None, float | None]:
    return final_dg(f"{d}/forward.fepout"), final_dg(f"{d}/backward.fepout")


def fep_table() -> tuple[pd.DataFrame, dict]:
    prov = pd.read_csv(f"{REPO}/data/source_labels/fep/PROVENANCE.tsv", sep="\t")
    seqs = []
    for s, f in (("1mel", "fep1mel_435_processed.csv"), ("4idl", "fep4idl_409_processed.csv")):
        lab = pd.read_csv(f"{REPO}/data/source_labels/fep/{f}", encoding="utf-8-sig")
        q = prov[prov.system == s]
        assert len(lab) == len(q) and np.allclose(lab.ddg.values, q.ddg.values, atol=1e-9), s
        seqs.extend(lab.seq.tolist())
    prov["seq"] = seqs

    rows = []
    for r in prov.itertuples():
        root = FEP_ROOTS[r.source]
        pos = r.pos + POS_OFFSET[r.system]
        hits = [d for d in glob.glob(f"{root}/{pos}-*2*")
                if AA3.get(os.path.basename(d).split("-", 1)[1].split("2")[0]) == r.wt
                and AA3.get(os.path.basename(d).split("2")[-1]) == r.mut]
        f = b = None
        if hits:
            f, b = fwd_bwd(hits[0])
        rows.append({"fwd": f, "bwd": b, "fold_dir": os.path.basename(hits[0]) if hits else ""})
    df = pd.concat([prov, pd.DataFrame(rows)], axis=1)
    df["dg_fold"] = (df.fwd - df.bwd) / 2
    df["h_fold"] = (df.fwd + df.bwd).abs()

    # implied unfolded reference must be ~constant per (source, wt, mut)
    df["implied_ref"] = df.dg_fold - df.ddg
    dev = df.implied_ref - df.groupby(["source", "wt", "mut"]).implied_ref.transform("median")
    df["implied_ref_dev"] = dev

    # tripeptide references
    unf = {}
    for mut, pat in UNF_ROOTS.items():
        for d in glob.glob(pat):
            wt3 = os.path.basename(d).split("-", 1)[1].split("2")[0]
            f, b = fwd_bwd(d)
            if f is not None and b is not None:
                unf.setdefault((AA3[wt3], mut), []).append(abs(f + b))
    unf = {k: float(np.mean(v)) for k, v in unf.items()}
    h_unf_median = float(np.median(list(unf.values())))
    df["h_unf"] = [unf.get((w, m), np.nan) for w, m in zip(df.wt, df.mut)]
    df["h_unf_imputed"] = df.h_unf.isna()
    df.loc[df.h_unf_imputed, "h_unf"] = h_unf_median
    df["h_ddg"] = np.sqrt(df.h_fold ** 2 + df.h_unf ** 2)

    # Fig. 3 subset (421 / 389)
    in_fig3 = set()
    for s in ("1mel", "4idl"):
        in_fig3 |= set(pd.read_csv(f"{REPO}/data/source_labels/fig3_matched/FEP_{s}.csv").seq)
    df["in_fig3"] = df.seq.isin(in_fig3)

    ok = df.h_fold.notna()
    meta = {
        "n_mutations": int(len(df)), "n_with_raw_fold": int(ok.sum()),
        "missing_fold_by_source": df[~ok].source.value_counts().to_dict(),
        "implied_ref_dev_abs_median": float(df.implied_ref_dev.abs().median()),
        "implied_ref_dev_abs_p95": float(df.implied_ref_dev.abs().quantile(0.95)),
        "n_unf_refs_with_raw": len(unf), "h_unf_median_imputed_value": h_unf_median,
        "n_h_unf_imputed": int((df.h_unf_imputed & ok).sum()),
    }
    # the raw files must be the ones behind the labels
    assert meta["implied_ref_dev_abs_median"] < 0.5, meta
    return df.drop(columns=["implied_ref"]), meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=f"{REPO}/results/rev_e10_label_uncertainty")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    fep, fmeta = fep_table()
    fep.to_csv(f"{a.out_dir}/fep_hysteresis.csv", index=False)
    commit = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    with open(f"{a.out_dir}/ddg_uncertainty_meta.json", "w") as fh:
        json.dump({"git_commit": commit, "fep": fmeta,
                   "rosetta": "not computed: per-iteration output of the label run not located; "
                              "the deposited rerun is deliberately not used as a substitute",
                   "foldx": "BuildModel numberOfRuns=1 (Dif_*-all_Repair.fxout has one row per "
                            "mutation); no replicate output, no FoldX binary on this host"},
                  fh, indent=2, default=str)
    print(json.dumps({"fep": fmeta}, indent=2, default=str))


if __name__ == "__main__":
    main()
