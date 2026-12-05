#!/usr/bin/env python3
"""Launch the E2 (noise) and E3 (shuffle) training runs across the local GPUs.

18 conditions: 5 sigmas x 3 noise seeds, plus 3 shuffle seeds. Every one is the
Fig. 3 FEP condition with only the label column changed, so they all use the FEP
selected hyperparameters (frozen: lr 1e-3, weight decay 0.02, dropout 0.05, shared
arch, separate ddG head), 24-model ensembles and n = 320 per structure, with no
per-condition search. sigma = 0 is not run: that is the tracked
results/fig3_FEP_frozen.

Results land in results/rev_e2_fep_sigma<S>_s<k>_<regime>/ and
results/rev_e3_fep_shuffle_s<k>_<regime>/ as the usual scaling.json, where
<regime> is --encoder-mode (frozen or hot). hot uses the Fig. 3 FEP hot selected
values instead (lr 3e-4, encoder lr 3e-5, weight decay 0.1, dropout 0.15); sigma = 0
is then results/fig3_FEP_hot.

One extra Tm-only run per regime, results/rev_e3_tmonly_fephp_<regime>/, trains
with no auxiliary labels at the FEP hyperparameters (2026-11-10 decision, option B
in REVISE.md). It does not replace the manuscript baseline n24_tm_<regime>_shared,
which was selected at its own values; it separates the hyperparameter difference
from the effect of adding (shuffled or real) labels.

  uv run python scripts/run_rev_e2e3.py --dry-run
  uv run python scripts/run_rev_e2e3.py --gpus 0,1,2,3,4,5,6
  uv run python scripts/run_rev_e2e3.py --encoder-mode hot --gpus 1,5,6
  uv run python scripts/run_rev_e2e3.py --gpus 0 --only rev_e2_fep_sigma1_s1_frozen \
      --n-runs 2 --exp-suffix _smoke        # timing probe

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
REV_MANIFEST = "data/source_labels/MANIFEST_rev.tsv"
LOG_DIR = os.path.join(REPO, "results", "rev_e2e3_logs")

SIGMAS = (1, 2, 3, 5, 10)
N_SEEDS = 3

# The Fig. 3 FEP selected settings per encoder regime, copied from
# reproduce/manuscript_results.yaml (fig3_FEP_frozen / fig3_FEP_hot). Held fixed
# across every condition: re-searching per sigma would confound label noise with
# search effort, which is the whole point of the experiment.
_COMMON = ["--train-mode", "mtl", "--selection-scope", "tm",
           "--final-eval-split", "test",
           "--model-arch", "shared", "--ddg-head-mode", "separate"]
FEP_ARGS = {
    "frozen": [*_COMMON, "--encoder-mode", "frozen",
               "--learning-rate", "0.001", "--dropout-rate", "0.05",
               "--weight-decay", "0.02"],
    "hot": [*_COMMON, "--encoder-mode", "hot",
            "--learning-rate", "3e-4", "--encoder-lr", "3e-5",
            "--dropout-rate", "0.15", "--weight-decay", "0.1"],
}
FEP_FROZEN_ARGS = FEP_ARGS["frozen"]  # kept for readers of the frozen sweep

# source_key "none" means Tm-only: no auxiliary labels, the baseline's dummy n = 20.
TMONLY = "none"


def conditions(regime: str = "frozen") -> list[tuple[str, str]]:
    """(source_key, exp_name) for every run, in the order they are launched.

    The hyperparameter-matched Tm-only and the shuffles go first: they are E3,
    the comparison the hot runs were added for."""
    out = [(TMONLY, f"rev_e3_tmonly_fephp_{regime}")]
    out += [(f"REV_FEP_SHUF_S{k}", f"rev_e3_fep_shuffle_s{k}_{regime}")
            for k in range(1, N_SEEDS + 1)]
    out += [(f"REV_FEP_SIG{s}_S{k}", f"rev_e2_fep_sigma{s}_s{k}_{regime}")
            for s in SIGMAS for k in range(1, N_SEEDS + 1)]
    return out


def expected_n(exp_name: str) -> int:
    return 20 if "_tmonly_" in exp_name else 320


def done(exp_name: str, n_runs: int) -> bool:
    path = os.path.join(REPO, "results", exp_name, "scaling.json")
    if not os.path.exists(path):
        return False
    try:
        d = json.load(open(path))
    except json.JSONDecodeError:
        return False
    pts = [p for p in d.get("scaling", []) if int(p["n"]) == expected_n(exp_name)]
    return bool(pts) and len(pts[0].get("abs_errors", [])) == 396 \
        and int(d.get("args", {}).get("n_runs", 0)) == n_runs


def interpreter() -> list[str]:
    """Prefer the synced venv directly: `uv run` re-checks the environment on every
    call, which is wasted work 18 times over and serialises the launches."""
    venv = os.path.join(REPO, ".venv", "bin", "python")
    return [venv] if os.path.exists(venv) else ["uv", "run", "python"]


def command(source_key: str, exp_name: str, n_runs: int, regime: str) -> list[str]:
    return [*interpreter(), "prepare.py",
            "--ddg-source", source_key,
            "--n-ddg-list", str(expected_n(exp_name)),
            "--n-runs", str(n_runs),
            *FEP_ARGS[regime],
            "--exp-name", exp_name]


def worker(gpu: str, jobs: queue.Queue, results: list, lock: threading.Lock,
           n_runs: int, dry_run: bool, regime: str) -> None:
    env = {**os.environ,
           "CUDA_VISIBLE_DEVICES": gpu,
           "EXTRA_SOURCE_LABEL_MANIFEST": REV_MANIFEST,
           "DETACH_AUX_ENCODER": "true",
           "TOKENIZERS_PARALLELISM": "false"}
    while True:
        try:
            source_key, exp_name = jobs.get_nowait()
        except queue.Empty:
            return
        cmd = command(source_key, exp_name, n_runs, regime)
        if dry_run:
            with lock:
                print(f"[gpu {gpu}] would run: CUDA_VISIBLE_DEVICES={gpu} "
                      f"EXTRA_SOURCE_LABEL_MANIFEST={REV_MANIFEST} " + " ".join(cmd))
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
        ok = proc.returncode == 0 and done(exp_name, n_runs)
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
    ap.add_argument("--encoder-mode", choices=sorted(FEP_ARGS), default="frozen",
                    help="encoder regime; picks the matching FEP selected values")
    ap.add_argument("--n-runs", type=int, default=24, help="ensemble size")
    ap.add_argument("--only", action="append", default=None,
                    help="run just this exp-name; repeatable")
    ap.add_argument("--exp-suffix", default="", help="appended to every exp-name")
    ap.add_argument("--force", action="store_true", help="rerun finished conditions")
    ap.add_argument("--dry-run", action="store_true", help="print commands only")
    args = ap.parse_args()

    if not os.path.exists(os.path.join(REPO, REV_MANIFEST)):
        return print(f"missing {REV_MANIFEST}; run scripts/build_rev_e2e3_labels.py first") or 1

    todo = [(k, name + args.exp_suffix) for k, name in conditions(args.encoder_mode)]
    if args.only:
        wanted = set(args.only)
        todo = [(k, n) for k, n in todo if n in wanted]
        if not todo:
            return print(f"--only matched nothing; names look like "
                         f"{conditions(args.encoder_mode)[1][1]}{args.exp_suffix}") or 1
    if not args.force:
        skipped = [n for _, n in todo if done(n, args.n_runs)]
        todo = [(k, n) for k, n in todo if not done(n, args.n_runs)]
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
    if results:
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
