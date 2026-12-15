#!/usr/bin/env python3
"""Check the actual Fig. 2/3 training pools and estimate within-trajectory Q uncertainty.

Input: the extracted MD components and bundle_metadata.zip of Zenodo 21637705.
Run from the repository root, e.g.
  python scripts/rev_q_training_uncertainty.py /path/to/sim2real_deposit --workers 6
The earlier rev_e10_q_blockerror.py evaluates a different observable.
"""

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import MDAnalysis as mda
import numpy as np
from recompute_aligned_hphil_q import BETA, LAMBDA, CUT_NM, GAP, SEL, HPHIL, seq_of

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
POOLS = ("1mel", "4idl", "hetero")
BLOCKS = (1, 2, 3, 5, 10, 15, 20, 30, 50, 60, 75, 100)
PRIMARY = 30  # 3 ns, leaving ten equal blocks. Report the length dependence too.


def read_csv(path, sep=","):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=sep))


def write_table(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jobs_for(deposit):
    manifest = {
        r["path"]: r["sha256"] for r in read_csv(deposit / "MANIFEST.tsv", "\t")
    }
    jobs = []
    for pool, count in zip(POOLS, (421, 389, 763)):
        scan = pool != "hetero"
        name = f"scan_{pool}" if scan else pool
        targets = defaultdict(list)
        for r in read_csv(DATA / f"md/aligned_hphil_q/{name}.csv"):
            if r["status"] == "ok":
                targets[r["seq"]].append(r)
        fname = f"scan_ownframe0_{pool}" if scan else "hetero_backbone_qc"
        fig2 = read_csv(DATA / f"source_labels/md_design_aligned/{fname}.csv")
        if len(fig2) != count or len({r["seq"] for r in fig2}) != count:
            raise ValueError(f"{pool}: unexpected Fig. 2 pool")
        labels = np.array([float(r["ddg_scaled01"]) for r in fig2])
        span = float(np.ptp(labels))
        if scan:
            f3 = read_csv(DATA / f"source_labels/fig3_matched/MD_{pool}.csv")
            f3map = {r["seq"]: float(r["ddg_scaled01"]) for r in f3}
            if len(f3) != count or set(f3map) != {r["seq"] for r in fig2}:
                raise ValueError(f"{pool}: Fig. 3 membership mismatch")
        subdir = f"mutation_scan_400K/{pool}" if scan else "heterogeneous_400K"
        for i, (r, q) in enumerate(zip(fig2, labels)):
            candidates = targets[r["seq"]]
            match = [t for t in candidates if abs(float(t["q_value"]) - q) < 1e-12]
            if len(match) != 1:
                raise ValueError(f"{pool} row {i}: expected one sequence + Q match")
            raw = match[0]
            if scan and abs((q - labels.min()) / span - f3map[r["seq"]]) > 1e-12:
                raise ValueError(f"{pool} row {i}: unexpected Fig. 3 scale")
            stem = f"md/{subdir}/trajectories/{raw['id']}_400K_backbone"
            files = [
                (str(deposit / (stem + ext)), manifest[stem + ext])
                for ext in (".pdb", ".dcd")
            ]
            jobs.append(
                (
                    pool,
                    i,
                    raw,
                    len(candidates),
                    files,
                    f3map[r["seq"]] if scan else None,
                    float(labels.min()),
                    span,
                )
            )
    if len({x[2]["id"] for x in jobs}) != len(jobs):
        raise ValueError("Nonunique trajectory IDs")
    return jobs


def recompute(job):
    pool, i, raw, nmatch, files, scaled, qmin, span = job
    for path, expected in files:
        if sha(Path(path)) != expected:
            raise ValueError(f"SHA-256 mismatch: {path}")
    pdb, dcd = [p for p, _ in files]
    # Parent equilibrium reference, not the first sampled frame at 10 ns.
    ref = mda.Universe(pdb).select_atoms(SEL)
    u = mda.Universe(pdb, dcd)
    atoms = u.select_atoms(SEL)
    rid = raw["id"]
    if seq_of(ref) != raw["seq"] or len(ref) != len(atoms):
        raise ValueError(f"{rid}: topology mismatch")
    native = ref.positions / 10.0
    ri = ref.resindices
    hp = np.array([name.upper() in HPHIL for name in ref.resnames])
    d0 = np.sqrt(((native[:, None] - native[None]) ** 2).sum(-1))
    mask = (
        (d0 < CUT_NM)
        & (np.abs(ri[:, None] - ri[None]) > GAP)
        & (hp[:, None] | hp[None])
    )
    a, b = np.where(np.triu(mask, 1))
    if not len(a) or len(a) != int(raw["n_contacts"]):
        raise ValueError(f"{rid}: {len(a)} contacts vs {raw['n_contacts']}")
    if (
        len(u.trajectory) != 300
        or int(raw["n_frames_used"]) != 300
        or abs(u.trajectory.dt - 100) > 0.01
    ):
        raise ValueError(f"{rid}: unexpected sampling")
    # DCD already contains exactly [10,40) ns. Do not filter rounded timestamps again.
    with np.errstate(over="ignore"):
        x = np.stack([atoms.positions for ts in u.trajectory]) / 10.0
        dist = np.sqrt(((x[:, a] - x[:, b]) ** 2).sum(-1))
        # Reduce along a contiguous contact axis as in the per-frame reference code.
        values = (
            np.ascontiguousarray(
                1.0 / (1.0 + np.exp(BETA * (dist - LAMBDA * d0[a, b])))
            )
            .mean(axis=1)
            .astype(float)
        )
    u.trajectory.close()
    q = float(values.mean())
    diff = abs(q - float(raw["q_value"]))
    if not np.isfinite(q) or diff > 1e-7:
        raise ValueError(f"{rid}: Q {q} vs {raw['q_value']} (diff {diff})")
    row = dict(
        pool=pool,
        id=rid,
        fig2_row_0based=i,
        source_rows_same_seq=nmatch,
        n_frames=len(values),
        n_contacts=len(a),
        label_q=float(raw["q_value"]),
        recalculated_q=q,
        abs_diff=diff,
        fig3_label=scaled,
        fig3_abs_diff=abs((q - qmin) / span - scaled) if scaled is not None else None,
        fig3_scale_range=span if scaled is not None else None,
    )
    return row, values


def block_se(x, block):
    if len(x) % block:
        raise ValueError("Block length must divide the window exactly")
    means = x.reshape(-1, block).mean(axis=1)
    return float(means.std(ddof=1) / np.sqrt(len(means)))


def estimate(row, x):
    se = {n: block_se(x, n) for n in BLOCKS}
    row.update(
        se_q_3ns=se[PRIMARY],
        se_fig3_3ns=se[PRIMARY] / row["fig3_scale_range"]
        if row["fig3_scale_range"] is not None
        else None,
        mean_10_25ns=float(x[:150].mean()),
        mean_25_40ns=float(x[150:].mean()),
        half_shift=float(x[150:].mean() - x[:150].mean()),
        sd_frame=float(x.std(ddof=1)),
    )
    row.update({f"se_{n}_frames": s for n, s in se.items()})
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deposit", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--out", type=Path, default=ROOT / "results/rev_q_training_uncertainty"
    )
    args = parser.parse_args()
    if (
        sha(args.deposit / "MANIFEST.tsv")
        != "5d40e471214284ebaef9bf89e0ba47176fd5dace09c3b448d324149c85c08285"
    ):
        raise ValueError("Expected the original Zenodo 21637705 bundle MANIFEST.tsv")
    jobs = jobs_for(args.deposit)
    dest = args.out
    dest.mkdir(parents=True, exist_ok=True)
    rows, times = [], []
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for row, x in ex.map(recompute, jobs, chunksize=4):
            rows.append(estimate(row, x))
            times.append(x)
            if len(rows) % 200 == 0:
                print(f"Verified {len(rows)}/{len(jobs)}", flush=True)
    write_table(dest / "per_label.csv", rows)
    np.savez_compressed(
        dest / "q_timeseries.npz",
        ids=np.array([r["id"] for r in rows]),
        Q=np.array(times, dtype=np.float32),
        time_ns=10 + np.arange(300) / 10,
    )
    summarize(rows, dest)
    write_table(
        dest / "q_errors.csv",
        [
            dict(
                pool=r["pool"],
                id=r["id"],
                Q=r["label_q"],
                SE_3ns=r["se_q_3ns"],
                SE_5ns=r["se_50_frames"],
                SE_10ns=r["se_100_frames"],
                Q_last15_minus_first15=r["half_shift"],
                Fig3_label=r["fig3_label"],
                Fig3_SE_3ns=r["se_fig3_3ns"],
            )
            for r in rows
        ],
    )
    meta = dict(
        zenodo="10.5281/zenodo.21637705",
        manifest_sha256=sha(args.deposit / "MANIFEST.tsv"),
        n_labels=len(rows),
        n_files_checked=2 * len(rows),
        max_abs_diff=max(r["abs_diff"] for r in rows),
        max_abs_diff_fig3=max(
            r["fig3_abs_diff"] for r in rows if r["fig3_abs_diff"] is not None
        ),
        numpy=np.__version__,
        MDAnalysis=mda.__version__,
        python=sys.version.split()[0],
        block_lengths_frames=BLOCKS,
        primary_block_frames=PRIMARY,
        dt_ps=100,
        window_ns="[10,40)",
    )
    (dest / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(meta)


def summarize(rows, dest):
    summary, curves = [], []
    for pool in POOLS:
        selected = [r for r in rows if r["pool"] == pool]

        def column(key):
            return np.array([r[key] for r in selected])

        q = column("label_q")
        s = column("se_q_3ns")
        shift = column("half_shift")
        sigma = float(q.std(ddof=1))
        summary.append(
            dict(
                pool=pool,
                n=len(q),
                q_sd_between=sigma,
                median_se=np.median(s),
                p25_se=np.percentile(s, 25),
                p75_se=np.percentile(s, 75),
                p90_se=np.percentile(s, 90),
                p95_se=np.percentile(s, 95),
                max_se=s.max(),
                median_se_over_sd=np.median(s) / sigma,
                n_se_gt_20pct_sd=int(sum(s > sigma * 0.2)),
                median_fig3_se=np.median(column("se_fig3_3ns"))
                if pool != "hetero"
                else None,
                median_half_shift=np.median(shift),
                median_abs_half_shift=np.median(abs(shift)),
                n_decreasing=int(sum(shift < 0)),
                max_abs_diff=column("abs_diff").max(),
            )
        )
        for k in BLOCKS:
            e = column(f"se_{k}_frames")
            curves.append(
                dict(
                    pool=pool,
                    ns=k / 10,
                    blocks=300 // k,
                    median_se=np.median(e),
                    p25_se=np.percentile(e, 25),
                    p75_se=np.percentile(e, 75),
                    p90_se=np.percentile(e, 90),
                )
            )
    write_table(dest / "summary.csv", summary)
    write_table(dest / "block_sensitivity.csv", curves)


if __name__ == "__main__":
    main()
