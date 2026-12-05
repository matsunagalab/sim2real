#!/usr/bin/env python3
"""Launch the E4 resplit-robustness runs: 3 resplits x (FEP, Tm-only).

Each resplit redraws 57 training + 114 selection sequences out of the same 171
(scripts/build_rev_e4_splits.py); the 396-example test split never moves. The FEP
and Tm-only runs of a resplit see exactly the same split, so their difference is
the label effect under that split.

Hyperparameters are fixed across the three resplits -- the FEP side keeps the Fig. 3
FEP selected values, the Tm-only side keeps the Fig. 3 baseline's (weight decay 0.1).
Nothing is re-searched per split, so the only thing that varies with the split is
checkpoint selection. That is a deliberate limitation of E4, recorded in REVISE.md:
it answers "is dMAE negative under other splits", not "is it negative if the search
is redone".

Results land in results/rev_e4_split<k>_{fep,tmonly}_<regime>/ as the usual
scaling.json, which also records the train/val csv that produced it. <regime> is
--encoder-mode (frozen or hot); each arm keeps its own Fig. 3 selected values for
that regime (hot: FEP lr 3e-4 / encoder lr 3e-5 / wd 0.1 / dropout 0.15, Tm-only
lr 3e-4 / encoder lr 5e-5 / wd 0.02 / dropout 0.3).

  uv run python scripts/run_rev_e4.py --dry-run
  uv run python scripts/run_rev_e4.py --gpus 0,1,2,3,4,5
  uv run python scripts/run_rev_e4.py --encoder-mode hot --gpus 1,5,6
  uv run python scripts/run_rev_e4.py --gpus 0 --only rev_e4_split1_fep_frozen \
      --n-runs 2 --exp-suffix _smoke        # smoke test

One condition runs per GPU at a time; finished conditions are skipped unless
--force is given, so an interrupted sweep can simply be rerun.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPLIT_DIR = os.path.join("data", "nbbench", "rev_e4_splits")
LOG_DIR = os.path.join(REPO, "results", "rev_e4_logs")

SPLITS = (1, 2, 3)

# Shared by both arms: the Fig. 3 protocol (24-model ensemble, Tm-scoped checkpoint
# selection on the 114 held-out sequences of that split, final evaluation on the
# fixed 396).
COMMON_ARGS = [
    "--train-mode", "mtl",
    "--selection-scope", "tm",
    "--final-eval-split", "test",
    "--model-arch", "shared",
    "--ddg-head-mode", "separate",
]

# The two arms' selected values, copied from reproduce/manuscript_results.yaml. The
# Tm-only baseline was selected at weight decay 0.1 and FEP at 0.02; E4 keeps each
# arm at its own published setting rather than equalising them, so that every
# resplit's dMAE is comparable with the manuscript's.
# n-ddg-list 20 is the baseline's dummy single point: with --ddg-source none no
# auxiliary labels are loaded at all.
_FEP = ["--ddg-source", "FIG3_FEP", "--n-ddg-list", "320"]
_TM = ["--ddg-source", "none", "--n-ddg-list", "20"]
ARMS_BY_REGIME = {
    "frozen": {  # fig3_FEP_frozen / n24_tm_frozen_shared
        "fep": [*_FEP, "--encoder-mode", "frozen", "--learning-rate", "0.001",
                "--dropout-rate", "0.05", "--weight-decay", "0.02"],
        "tmonly": [*_TM, "--encoder-mode", "frozen", "--learning-rate", "0.001",
                   "--dropout-rate", "0.05", "--weight-decay", "0.1"],
    },
    "hot": {  # fig3_FEP_hot / n24_tm_hot_shared
        "fep": [*_FEP, "--encoder-mode", "hot", "--learning-rate", "3e-4",
                "--encoder-lr", "3e-5", "--dropout-rate", "0.15",
                "--weight-decay", "0.1"],
        "tmonly": [*_TM, "--encoder-mode", "hot", "--learning-rate", "3e-4",
                   "--encoder-lr", "5e-5", "--dropout-rate", "0.30",
                   "--weight-decay", "0.02"],
    },
}
ARMS = ARMS_BY_REGIME["frozen"]  # kept for readers of the frozen sweep


def conditions(regime: str = "frozen") -> list[tuple[int, str, str]]:
    """(split, arm, exp_name) for every run, in the order they are launched."""
    return [(k, arm, f"rev_e4_split{k}_{arm}_{regime}")
            for k in SPLITS for arm in ("fep", "tmonly")]


def expected_n(arm: str) -> int:
    return 320 if arm == "fep" else 20


def done(exp_name: str, arm: str, n_runs: int) -> bool:
    path = os.path.join(REPO, "results", exp_name, "scaling.json")
    if not os.path.exists(path):
        return False
    try:
        d = json.load(open(path))
    except json.JSONDecodeError:
        return False
    pts = [p for p in d.get("scaling", []) if int(p["n"]) == expected_n(arm)]
    return bool(pts) and len(pts[0].get("abs_errors", [])) == 396 \
        and int(d.get("args", {}).get("n_runs", 0)) == n_runs


def interpreter() -> list[str]:
    """Prefer the synced venv directly: `uv run` re-checks the environment on every
    call, which is wasted work six times over and serialises the launches."""
    venv = os.path.join(REPO, ".venv", "bin", "python")
    return [venv] if os.path.exists(venv) else ["uv", "run", "python"]


def command(arm: str, exp_name: str, n_runs: int, regime: str) -> list[str]:
    return [*interpreter(), "prepare.py",
            *COMMON_ARGS, *ARMS_BY_REGIME[regime][arm],
            "--n-runs", str(n_runs),
            "--exp-name", exp_name]


def split_env(split: int) -> dict[str, str]:
    return {"NBBENCH_TRAIN_CSV": os.path.join(SPLIT_DIR, f"split{split}", "train.csv"),
            "NBBENCH_VAL_CSV": os.path.join(SPLIT_DIR, f"split{split}", "val.csv")}


def worker(gpu: str, jobs: queue.Queue, results: list, lock: threading.Lock,
           n_runs: int, dry_run: bool, regime: str) -> None:
    while True:
        try:
            split, arm, exp_name = jobs.get_nowait()
        except queue.Empty:
            return
        env = {**os.environ,
               "CUDA_VISIBLE_DEVICES": gpu,
               "DETACH_AUX_ENCODER": "true",
               "TOKENIZERS_PARALLELISM": "false",
               **split_env(split)}
        cmd = command(arm, exp_name, n_runs, regime)
        if dry_run:
            with lock:
                shown = " ".join(f"{k}={v}" for k, v in split_env(split).items())
                print(f"[gpu {gpu}] would run: CUDA_VISIBLE_DEVICES={gpu} {shown} "
                      + " ".join(cmd))
            jobs.task_done()
            continue

        os.makedirs(LOG_DIR, exist_ok=True)
        log_path = os.path.join(LOG_DIR, f"{exp_name}.log")
        start = time.time()
        with lock:
            print(f"[gpu {gpu}] start {exp_name}", flush=True)
        with open(log_path, "w") as log:
            proc = subprocess.run(cmd, cwd=REPO, env=env, stdout=log,
                                  stderr=subprocess.STDOUT)
        elapsed = time.time() - start
        ok = proc.returncode == 0 and done(exp_name, arm, n_runs)
        with lock:
            status = "ok" if ok else f"FAILED (rc={proc.returncode})"
            print(f"[gpu {gpu}] {status} {exp_name} in {elapsed / 60:.1f} min "
                  f"-> {os.path.relpath(log_path, REPO)}", flush=True)
            results.append((exp_name, ok, elapsed))
        jobs.task_done()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gpus", default="0", help="comma-separated GPU ids")
    ap.add_argument("--encoder-mode", choices=sorted(ARMS_BY_REGIME), default="frozen",
                    help="encoder regime; each arm uses its selected values for it")
    ap.add_argument("--n-runs", type=int, default=24, help="ensemble size")
    ap.add_argument("--only", action="append", default=None,
                    help="run just this exp-name; repeatable")
    ap.add_argument("--exp-suffix", default="", help="appended to every exp-name")
    ap.add_argument("--force", action="store_true", help="rerun finished conditions")
    ap.add_argument("--dry-run", action="store_true", help="print commands only")
    args = ap.parse_args()

    for split in SPLITS:
        for name in ("train.csv", "val.csv"):
            path = os.path.join(REPO, SPLIT_DIR, f"split{split}", name)
            if not os.path.exists(path):
                return print(f"missing {os.path.relpath(path, REPO)}; run "
                             "scripts/build_rev_e4_splits.py first") or 1

    todo = [(k, arm, name + args.exp_suffix)
            for k, arm, name in conditions(args.encoder_mode)]
    if args.only:
        wanted = set(args.only)
        todo = [t for t in todo if t[2] in wanted]
        if not todo:
            return print(f"--only matched nothing; names look like "
                         f"{conditions(args.encoder_mode)[0][2]}{args.exp_suffix}") or 1
    if not args.force:
        skipped = [n for _, arm, n in todo if done(n, arm, args.n_runs)]
        todo = [(k, arm, n) for k, arm, n in todo if not done(n, arm, args.n_runs)]
        if skipped:
            print(f"skipping {len(skipped)} finished condition(s): {', '.join(skipped)}")
    if not todo:
        print("nothing to do")
        return 0

    gpus = [g.strip() for g in args.gpus.split(",") if g.strip()]
    print(f"{len(todo)} condition(s), {args.n_runs} models each, on GPU(s) {', '.join(gpus)}")

    jobs: queue.Queue = queue.Queue()
    for item in todo:
        jobs.put(item)
    results: list = []
    lock = threading.Lock()
    threads = [threading.Thread(target=worker,
                                args=(g, jobs, results, lock, args.n_runs, args.dry_run,
                                      args.encoder_mode))
               for g in gpus]
    t0 = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    if args.dry_run:
        return 0
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} succeeded in "
          f"{(time.time() - t0) / 60:.1f} min wall clock")
    per = [e for _, ok, e in results if ok]
    if per:
        print(f"per-condition: {min(per)/60:.1f}-{max(per)/60:.1f} min "
              f"(median {sorted(per)[len(per)//2]/60:.1f})")
    if failed:
        print("FAILED: " + ", ".join(failed))
        print(f"logs in {os.path.relpath(LOG_DIR, REPO)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
