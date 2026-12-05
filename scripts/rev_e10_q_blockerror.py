#!/usr/bin/env python3
"""E10: statistical error of the MD native-contact Q labels (block averaging).

The Q labels of Fig. 3 are the mean of a per-frame Q over the first 4000 frames
(40 ns at dt = 10 ps) of each variant's 400 K trajectory.  The script that made
them (``scripts/recompute_study_qvalue_mdtraj.py`` in the MD working copy) keeps
only the mean, so the statistical error of that mean is not recoverable from the
label table.  This script recomputes the same per-frame series -- identical
constants, identical atom selection, identical window, same native reference
(frame 0 of the variant's own trajectory) -- and reports, per variant:

    q_value      mean over the window; must reproduce the published label
    q_std        standard deviation of the per-frame Q (a fluctuation, not an error)
    tau_int      integrated autocorrelation time, in frames
    n_eff        n / (2 tau_int), the number of independent samples
    se_block     blocked standard error of the mean (block size chosen by the
                 plateau of the blocking curve), the quantity to report
    se_naive     q_std / sqrt(n), shown only to make the correlation visible

Raw trajectories live outside this repository and are read, never written.

Usage (timing first, then the full run):
    uv run python scripts/rev_e10_q_blockerror.py --system 1mel --limit 2
    uv run python scripts/rev_e10_q_blockerror.py --system 1mel --nproc 12
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import time
import warnings
from multiprocessing import Pool

warnings.filterwarnings("ignore")
import numpy as np  # noqa: E402
import mdtraj as md  # noqa: E402

# identical to the label-producing script
BETA, LAMBDA, CUT_NM, GAP = 50.0, 1.8, 0.45, 3
N_WINDOW = 4000
# Backbone, not heavy atoms: verified here to reproduce the published Q label of
# data/md/study_qvalue_fep400k_1mel.csv to 4e-08, whereas the heavy-atom
# selection differs from it by about 0.02. Override with Q_SELECTION to compare.
SELECTION = os.environ.get("Q_SELECTION", "protein and name N CA C O")
# Root of the 400 K production runs that produced the Q labels. The trajectories
# are not distributed with this repository; set FEP_MD_STUDY_DIR to point at them.
STUDY = os.environ.get("FEP_MD_STUDY_DIR", "")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def variant_paths(vid: str) -> tuple[str, str]:
    base = f"{STUDY}/{vid}/jobs/main/nodes"
    dcd = f"{base}/prod_001/artifacts/trajectory.dcd"
    cands = [
        f"{base}/topo_001/artifacts/system.topology.pdb",
        f"{base}/prod_001/artifacts/final_structure.pdb",
        f"{base}/eq_002/artifacts/equilibrated.pdb",
        f"{base}/eq_001/artifacts/equilibrated.pdb",
    ]
    cands += sorted(glob.glob(f"{base}/eq_*/artifacts/equilibrated.pdb"))
    top = next((c for c in cands if os.path.exists(c)), cands[0])
    return top, dcd


def tau_integrated(x: np.ndarray) -> float:
    """Integrated autocorrelation time in frames (initial-positive truncation)."""
    x = x - x.mean()
    n = len(x)
    var = (x * x).mean()
    if var <= 0:
        return 0.5
    f = np.fft.rfft(x, 2 * n)
    ac = np.fft.irfft(f * np.conjugate(f))[:n].real
    ac /= ac[0]
    tau, s = 0.5, 0.0
    for k in range(1, n):
        if ac[k] <= 0:
            break
        s += ac[k]
        if k > 5 * (0.5 + s):
            break
    return 0.5 + s


def se_blocked(x: np.ndarray) -> tuple[float, int]:
    """Blocked SE of the mean; block size at the plateau of the blocking curve."""
    n = len(x)
    best_se, best_bs = x.std(ddof=1) / np.sqrt(n), 1
    bs = 2
    while n // bs >= 20:  # keep at least 20 blocks
        nb = n // bs
        m = x[: nb * bs].reshape(nb, bs).mean(axis=1)
        se = m.std(ddof=1) / np.sqrt(nb)
        if se > best_se:
            best_se, best_bs = se, bs
        bs *= 2
    return float(best_se), int(best_bs)


def compute_one(vid: str) -> dict:
    t0 = time.time()
    top, dcd = variant_paths(vid)
    if not (os.path.exists(top) and os.path.exists(dcd)):
        return {"vid": vid, "status": "skip", "reason": "missing top/dcd"}
    try:
        topo = md.load_topology(top)
        sel = topo.select(SELECTION)
        if len(sel) == 0:
            return {"vid": vid, "status": "skip", "reason": "no selected atoms"}
        res_idx = np.array([topo.atom(a).residue.index for a in sel])

        first = md.load_frame(dcd, 0, top=topo)
        x0 = first.xyz[0, sel, :]
        d0 = np.sqrt(((x0[:, None, :] - x0[None, :, :]) ** 2).sum(-1))
        mask = (d0 < CUT_NM) & (np.abs(res_idx[:, None] - res_idx[None, :]) > GAP) \
            & np.triu(np.ones_like(d0, bool), 1)
        ii, jj = np.where(mask)
        if len(ii) == 0:
            return {"vid": vid, "status": "skip", "reason": "no native contacts"}
        dN = d0[ii, jj]
        pairs = np.stack([sel[ii], sel[jj]], axis=1)

        series = []
        n = 0
        for chunk in md.iterload(dcd, top=topo, chunk=500):
            if n >= N_WINDOW:
                break
            take = min(len(chunk), N_WINDOW - n)
            d = md.compute_distances(chunk[:take], pairs)
            q = 1.0 / (1.0 + np.exp(BETA * (d - LAMBDA * dN[None, :])))
            series.append(q.mean(axis=1))
            n += take
        qs = np.concatenate(series)
        tau = tau_integrated(qs)
        se_b, bs = se_blocked(qs)
        system, _, mutation = vid.partition("_")
        return {
            "vid": vid, "system": system, "mutation": mutation,
            "q_value": float(qs.mean()), "q_std": float(qs.std(ddof=1)),
            "n_frames_used": int(n), "n_contacts": int(len(ii)),
            "tau_int_frames": float(tau),
            "n_eff": float(n / (2 * tau)) if tau > 0 else float(n),
            "se_block": se_b, "block_size": bs,
            "se_naive": float(qs.std(ddof=1) / np.sqrt(n)),
            "seconds": round(time.time() - t0, 1),
            "status": "ok", "reason": "",
        }
    except Exception as e:  # noqa: BLE001
        return {"vid": vid, "status": "error", "reason": f"{type(e).__name__}: {e}"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", default="1mel")
    ap.add_argument("--nproc", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out-dir", default=f"{REPO}/results/rev_e10_q_uncertainty")
    args = ap.parse_args()

    vids = sorted(os.path.basename(d.rstrip("/"))
                  for d in glob.glob(f"{STUDY}/{args.system}_*/"))
    vids = [v for v in vids if os.path.exists(variant_paths(v)[1])]
    if args.limit:
        vids = vids[: args.limit]
    print(f"variants with trajectory: {len(vids)} (system={args.system}) "
          f"nproc={args.nproc}", flush=True)

    t0 = time.time()
    rows = []
    with Pool(args.nproc) as pool:
        for i, r in enumerate(pool.imap_unordered(compute_one, vids), 1):
            rows.append(r)
            if r["status"] != "ok":
                print(f"  {r['status']}: {r['vid']} :: {r['reason']}", flush=True)
            elif i % 10 == 0 or i == len(vids):
                el = time.time() - t0
                print(f"[{i}/{len(vids)}] {el/60:.1f} min elapsed, "
                      f"{el/i*len(vids)/60:.1f} min projected", flush=True)

    ok = [r for r in rows if r["status"] == "ok"]
    os.makedirs(args.out_dir, exist_ok=True)
    out = f"{args.out_dir}/q_block_error_{args.system}.csv"
    cols = ["vid", "system", "mutation", "q_value", "q_std", "n_frames_used",
            "n_contacts", "tau_int_frames", "n_eff", "se_block", "block_size",
            "se_naive", "seconds"]
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in sorted(ok, key=lambda x: x["vid"]):
            w.writerow(r)
    print(f"wrote {out}: {len(ok)} ok / {len(rows)} total "
          f"in {(time.time()-t0)/60:.1f} min", flush=True)

    # agreement with the published labels
    lab = f"{REPO}/data/md/study_qvalue_fep400k_{args.system}.csv"
    if os.path.exists(lab) and ok:
        import pandas as pd
        pub = pd.read_csv(lab).set_index("vid").q_value
        new = {r["vid"]: r["q_value"] for r in ok}
        both = [(pub[v], new[v]) for v in new if v in pub.index]
        if both:
            d = np.array([a - b for a, b in both])
            print(f"label agreement over {len(d)} variants: "
                  f"max |diff| = {np.abs(d).max():.2e}", flush=True)
            with open(f"{args.out_dir}/meta_{args.system}.json", "w") as fh:
                json.dump({"n_compared": len(d),
                           "max_abs_diff_vs_published_label": float(np.abs(d).max()),
                           "window_frames": N_WINDOW, "selection": SELECTION,
                           "study_dir_env": "FEP_MD_STUDY_DIR"}, fh, indent=1)


if __name__ == "__main__":
    main()
