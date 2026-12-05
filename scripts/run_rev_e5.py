#!/usr/bin/env python3
"""E5: does general-protein data help, at a label count matched to FEP's?

Reviewer 1 (v) asks whether broader protein Tm data would strengthen the
conclusion. Three conditions, all frozen encoder (REVISE.md: no fine-tuning in
this round):

  p1_meltome_zeroshot  Meltome Atlas Tm only, no nanobody label at all; the 396
                       nanobody test sequences are predicted zero-shot.
  p2_meltome_aux       multitask: Tm head on the 57 nanobodies, auxiliary head on
                       Meltome Atlas Tm.
  p3_megascale_aux     multitask: auxiliary head on Tsuboyama ddG (dataset3 single
                       mutants), which is not Tm so it cannot be used alone.
  p2dedup_meltome_aux  p2's sensitivity check: the same condition over the
                       deduplicated Meltome pool (18,199 distinct sequences,
                       repeats averaged, scripts/build_rev_e5_dedup_labels.py).

Protocol is Fig. 2's, not Fig. 3's (REVISE.md): one auxiliary head, fixed equal
weights, no auxiliary hold-out, 8 nested-prefix subsets x 3 model seeds = 24 fits
per n, the 3 seeds ensembled and the 8 subsets kept as replicates. The
hyperparameters come from run_design_comparison.SHARED_HP, imported rather than
copied so there is one source of truth; for frozen they coincide with the FEP
condition's selected values, but SHARED_HP is the justification.

The n axis matches Fig. 2's heterogeneous nanobody MD panel (labels per model), so
the curves can be drawn on one axis: 20, 80, 160, 320, 640, plus 2000 and 10000.
10000 is the agreed ceiling (2026-11-08): the full pools are 22,218 Meltome and
389,068 MegaScale sequences, which the measured estimate in
results/rev_e5_cost_estimate/ puts at 7-33 and 114-557 GPU-hours for 24 fits, so
neither is run. p1 uses 320 and 10000 only.

Meltome sequences run at MAX_LENGTH=1024 (median 377 aa); MegaScale fits in the
default 160 (max 72 aa). Raising the budget does not change any embedding -- CLS
pooling with an attention mask ignores padding -- so these curves stay comparable
with the tracked MAX_LENGTH=160 results; it only costs tokenisation and embedding
time. The resolved value is recorded in every output JSON.

  uv run python scripts/run_rev_e5.py --dry-run
  uv run python scripts/run_rev_e5.py --gpus 0,1,2,3,4,5,6
  uv run python scripts/run_rev_e5.py --gpus 0 --only rev_e5_p3_megascale_aux_n20_frozen \
      --n-subsets 2 --n-seeds 1 --epochs 3 --exp-suffix _smoke

One unit (pattern, n) runs per GPU at a time. Units are subprocesses because
MAX_LENGTH is read at import time, and finished units are skipped unless --force,
so an interrupted sweep can be rerun.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABELS_DIR = os.path.join(REPO, "data", "source_labels", "rev_e5")
LOG_DIR = os.path.join(REPO, "results", "rev_e5_logs")

# source file and label column per pattern, plus the token budget its sequences need.
PATTERNS = {
    "p1_meltome_zeroshot": {"source": "meltome", "mode": "zeroshot", "max_length": 1024},
    "p2_meltome_aux": {"source": "meltome", "mode": "aux", "max_length": 1024},
    "p3_megascale_aux": {"source": "megascale", "mode": "aux", "max_length": 160},
    # Sensitivity check on p2: the same condition over the deduplicated data (i)
    # pool (18,199 distinct sequences, duplicates averaged). Data (i) rows are
    # measurements, not sequences, so n counted labels rather than proteins and the
    # repeats carried conflicting Tm; that noise biases p2 towards "no effect",
    # which is the conclusion, so it needs checking. Identical in every other
    # respect, so the two runs differ only in the pool.
    "p2dedup_meltome_aux": {"source": "meltome_dedup", "mode": "aux", "max_length": 1024},
    # data (ii) as an ABSOLUTE per-sequence quantity. p3's ddG label is defined
    # against a parent, but subsets are drawn uniformly from 389,068 mutations
    # over 412 wild types, so at n = 320 a subset holds about 1.4 mutations per
    # parent: no within-parent contrast for a relative label to be read against.
    # dG_ML is the same measurement expressed absolutely -- one sequence, one
    # folding free energy -- which is the shape of the Tm task and is meaningful
    # under uniform sampling. Identical to p3 in every other respect, so the two
    # differ only in the label column.
    "p3dg_megascale_aux": {"source": "megascale_dg", "mode": "aux", "max_length": 160},
}
SOURCES = {
    "meltome": {"file": "meltome_mixed_train.csv", "label": "tm_scaled01"},
    "meltome_dedup": {"file": "meltome_mixed_train_dedup.csv", "label": "tm_scaled01"},
    "megascale": {"file": "megascale_single.csv", "label": "ddg_scaled01"},
    "megascale_dg": {"file": "megascale_single_dg.csv", "label": "dg_scaled01"},
}
# Fig. 2's n axis (20-320), FEP's two-structure total (640), one bridge point, and
# the agreed 10000 ceiling. p1 trains on general protein Tm alone, so only the two
# sizes REVISE.md asks for are run.
N_LIST = [20, 80, 160, 320, 640, 2000, 10000]
N_LIST_ZEROSHOT = [320, 10000]

MELTOME_HELDOUT = "meltome_mixed_test.csv"


def n_list(pattern: str) -> list[int]:
    return N_LIST_ZEROSHOT if PATTERNS[pattern]["mode"] == "zeroshot" else N_LIST


def units() -> list[tuple[str, int, str]]:
    """(pattern, n, exp_name), largest n first so the long units start early."""
    out = []
    for pattern in PATTERNS:
        for n in n_list(pattern):
            out.append((pattern, n, f"rev_e5_{pattern}_n{n}_frozen"))
    return sorted(out, key=lambda u: -u[1])


# ------------------------------------------------------------ label pools ----
def digest16(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def load_pool(source: str) -> dict:
    """The E5 label pool in the shape run_design_comparison.subset_rows expects.

    One stratum: unlike Fig. 2's scan pool there are no two scaffolds to balance,
    so a single deterministic permutation per subset seed gives the nested prefixes.
    """
    import pandas as pd

    spec = SOURCES[source]
    path = os.path.join(LABELS_DIR, spec["file"])
    if not os.path.exists(path):
        raise SystemExit(f"missing {os.path.relpath(path, REPO)} -- run "
                         "scripts/build_rev_e5_labels.py first")
    df = pd.read_csv(path, usecols=["seq", spec["label"]])
    labels = df[spec["label"]].to_numpy(dtype=float)
    # The scaling chain ends in MinMaxScaler((0,1)); anything outside means the
    # wrong column or a rebuilt pool, which would silently change the task.
    if labels.min() < -1e-9 or labels.max() > 1 + 1e-9:
        raise SystemExit(f"{spec['label']} outside [0,1] in {spec['file']}: "
                         f"[{labels.min()}, {labels.max()}]")
    rows = list(zip(df["seq"].tolist(), labels.tolist()))
    return {"strata": [rows],
            "files": [{"file": os.path.relpath(path, REPO), "n_rows": len(rows),
                       "label_column": spec["label"], "sha256_16": digest16(path)}]}


def meltome_inverse_c():
    """Affine inverse of data (i)'s own label scaler, recovered from the table.

    Pattern (1) predicts in data (i)'s scaled space and must report degrees, so the
    nanobody scaler (fit on 57 sequences) must not touch it. RobustScaler followed
    by MinMaxScaler is affine overall, so the tm_c/tm_scaled01 pair in the file
    determines it exactly; the fit is checked against every row rather than trusted.
    """
    import numpy as np
    import pandas as pd

    path = os.path.join(LABELS_DIR, SOURCES["meltome"]["file"])
    df = pd.read_csv(path, usecols=["tm_c", "tm_scaled01"])
    scaled = df["tm_scaled01"].to_numpy(dtype=float)
    celsius = df["tm_c"].to_numpy(dtype=float)
    slope, intercept = np.polyfit(scaled, celsius, 1)
    err = float(np.abs(slope * scaled + intercept - celsius).max())
    if err > 1e-6:
        raise SystemExit("data (i) label scaling is not affine to within 1e-6 C "
                         f"(max error {err:.2e}); inverse transform would be wrong")
    return (lambda s: slope * np.asarray(s, dtype=float) + intercept), \
        {"slope_c_per_unit": float(slope), "intercept_c": float(intercept),
         "max_reconstruction_error_c": err}


def meltome_selection_rows():
    """Half of data (i)'s own held-out split, for checkpoint selection in pattern (1).

    Pattern (1) is a zero-shot claim, so selecting on the nanobody validation set
    would put nanobody information into it. Selection therefore uses data (i)'s own
    held-out sequences, and the other half is kept untouched to report an in-domain
    MAE that selection has not seen. Neither half is the 396-sequence nanobody test
    split, which no E5 condition reads before its final evaluation.
    """
    import numpy as np
    import pandas as pd

    path = os.path.join(LABELS_DIR, MELTOME_HELDOUT)
    df = pd.read_csv(path, usecols=["seq", "tm_c", "tm_scaled01"])
    order = np.random.default_rng(42).permutation(len(df))
    half = len(df) // 2
    sel, rep = df.iloc[order[:half]], df.iloc[order[half:]]
    return sel, rep, {"file": os.path.relpath(path, REPO), "n_rows": len(df),
                      "n_selection": len(sel), "n_report": len(rep),
                      "split_seed": 42, "sha256_16": digest16(path)}


# -------------------------------------------------------------- one unit -----
def build_zeroshot_datasets(train_rows, sel_df, tokenizer, max_length):
    """Single-task Tm datasets in data (i)'s scaled space.

    task 0 throughout and multi_task=True at the call site, so the architecture and
    head are the same ones every other condition uses.
    """
    import pandas as pd
    from datasets import Dataset

    train_df = pd.DataFrame({"text": [s for s, _ in train_rows],
                             "label": [v for _, v in train_rows], "task": 0})
    eval_df = pd.DataFrame({"text": sel_df["seq"].tolist(),
                            "label": sel_df["tm_scaled01"].tolist(), "task": 0})

    def tok(ex):
        return tokenizer(ex["text"], padding="max_length", truncation=True,
                         max_length=max_length)

    cols = ["input_ids", "attention_mask", "label", "task_ids"]
    out = []
    for df in (train_df, eval_df):
        ds = Dataset.from_pandas(df).map(tok, batched=True, num_proc=4) \
            .rename_column("task", "task_ids")
        ds.set_format(type="torch", columns=cols)
        out.append(ds)
    return out[0], out[1]


def predict_scaled(model_dirs, seqs, device, tokenizer, model_name, max_length):
    """Ensemble mean prediction on the Tm head, left in the training label's scale."""
    import numpy as np
    import torch
    from safetensors.torch import load_file
    from train import MultiTaskModel, resolve_encoder_mode

    em = resolve_encoder_mode()

    def one(md):
        model = MultiTaskModel(model_name, encoder_mode=em).to(device)
        model.load_state_dict(load_file(os.path.join(md, "model.safetensors"),
                                        device="cpu"), strict=False)
        model.eval()
        preds = []
        with torch.no_grad():
            for j in range(0, len(seqs), 32):
                chunk = seqs[j:j + 32]
                enc = tokenizer(chunk, padding=True, truncation=True,
                                max_length=max_length, return_tensors="pt").to(device)
                tsk = torch.zeros(len(chunk), dtype=torch.long, device=device)
                out = model(enc["input_ids"], enc["attention_mask"], task_ids=tsk)
                logits = out.logits if hasattr(out, "logits") else out["tm"]
                preds.extend(logits.cpu().flatten().tolist())
        return np.array(preds)

    return np.stack([one(md) for md in model_dirs]).mean(0)


def run_unit(args) -> int:
    """Train and evaluate one (pattern, n), writing results/<exp_name>/design.json."""
    import numpy as np
    import pandas as pd

    spec = PATTERNS[args.pattern]
    os.environ["MAX_LENGTH"] = str(spec["max_length"])   # read at prepare.py import
    sys.path.insert(0, REPO)
    sys.path.insert(0, os.path.join(REPO, "scripts"))

    import run_design_comparison as rdc

    hp = rdc.SHARED_HP["frozen"]
    for k, v in hp.items():
        os.environ[k] = v
    os.environ["ENCODER_MODE"] = "frozen"
    os.environ["MTL_WEIGHT_MODE"] = "fixed"
    os.environ["MD_WEIGHT"] = str(args.md_weight)
    os.environ["DETACH_AUX_ENCODER"] = "true"
    if args.epochs:                      # smoke test only
        os.environ["NUM_TRAIN_EPOCHS"] = str(args.epochs)
    else:
        os.environ.pop("NUM_TRAIN_EPOCHS", None)

    import torch
    from transformers import AutoTokenizer
    from prepare import MAX_LENGTH, MODEL_NAME, get_tm_scaler, set_seed
    from train import train as train_fn

    if MAX_LENGTH != spec["max_length"]:
        raise SystemExit(f"MAX_LENGTH resolved to {MAX_LENGTH}, expected "
                         f"{spec['max_length']} for {args.pattern}")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    pool = load_pool(spec["source"])
    zeroshot = spec["mode"] == "zeroshot"
    out_root = os.path.join(REPO, "results", args.exp_name)

    result = {
        "experiment": "E5", "pattern": args.pattern, "mode": spec["mode"],
        "source": spec["source"], "encoder_mode": "frozen",
        "md_weight": args.md_weight, "hp": hp, "hp_source": "run_design_comparison.SHARED_HP",
        "protocol": "fig2", "n_subsets": args.n_subsets, "n_seeds": args.n_seeds,
        "max_length": MAX_LENGTH, "pool_dir": os.path.relpath(LABELS_DIR, REPO),
        "pool_files": pool["files"], "per_n": {},
    }

    test_df = pd.read_csv(os.path.join(REPO, "data/nbbench/test.csv"))
    if zeroshot:
        to_celsius, affine = meltome_inverse_c()
        sel_df, rep_df, heldout = meltome_selection_rows()
        train57 = pd.read_csv(os.path.join(REPO, "data/nbbench/train.csv"))
        result["label_scaler"] = {"fit_on": "data (i) training side", **affine}
        result["selection_set"] = heldout
        result["note"] = ("zero-shot: no nanobody label is trained on, and checkpoint "
                          "selection uses data (i)'s own held-out half, not the "
                          "nanobody validation set")

    print(f"[e5] {args.pattern} n={args.n}  MAX_LENGTH={MAX_LENGTH}  hp={hp}", flush=True)
    for f in pool["files"]:
        print(f"[e5]   pool {f['file']}  n_rows={f['n_rows']}  "
              f"sha256={f['sha256_16']}", flush=True)

    subsets = []
    for s in range(1, args.n_subsets + 1):
        rows = rdc.subset_rows(pool, args.n, subset_seed=s)
        if len(rows) != min(args.n, pool["files"][0]["n_rows"]):
            raise SystemExit(f"subset {s} has {len(rows)} rows, expected {args.n}")
        if zeroshot:
            tds, eds = build_zeroshot_datasets(rows, sel_df, tokenizer, MAX_LENGTH)
        else:
            tds, eds = rdc.build_datasets(rows, tokenizer, MAX_LENGTH, get_tm_scaler)
        model_dirs = []
        for m in range(1, args.n_seeds + 1):
            os.environ["TRAIN_SEED"] = str(m)
            os.environ["TRAIN_DATA_SEED"] = str(m)
            set_seed(m)
            point_dir = os.path.join(out_root, f"n{args.n}", f"subset{s}")
            run_id = f"m{m}"
            train_fn(tds, eds, device, run_id, point_dir, multi_task=True)
            model_dirs.append(os.path.join(point_dir, "supervised", f"mtl_run{run_id}"))

        entry = {"subset_seed": s, "n_aux": len(rows)}
        if zeroshot:
            y_test = test_df["label"].to_numpy(dtype=float)
            pred_test = to_celsius(predict_scaled(model_dirs, test_df["text"].tolist(),
                                                  device, tokenizer, MODEL_NAME, MAX_LENGTH))
            pred_train = to_celsius(predict_scaled(model_dirs, train57["text"].tolist(),
                                                   device, tokenizer, MODEL_NAME, MAX_LENGTH))
            # Meltome sits ~17 C below the nanobodies, so the raw transfer is
            # dominated by that offset. The honest correction estimates the shift
            # from the 57 nanobody training labels; the oracle one uses the test
            # mean and is reported only as an upper bound on what a shift can buy.
            shift_train = float(train57["label"].mean() - pred_train.mean())
            shift_oracle = float(y_test.mean() - pred_test.mean())
            resid = np.abs(pred_test - y_test)
            entry.update({
                "mae": float(resid.mean()), "residuals": resid.tolist(),
                "mae_shift_train57": float(np.abs(pred_test + shift_train - y_test).mean()),
                "residuals_shift_train57": np.abs(pred_test + shift_train - y_test).tolist(),
                "mae_shift_oracle": float(np.abs(pred_test + shift_oracle - y_test).mean()),
                "shift_train57_c": shift_train, "shift_oracle_c": shift_oracle,
                "pred_test_mean_c": float(pred_test.mean()),
                "pred_test_sd_c": float(pred_test.std()),
            })
            # In-domain check on the half of data (i)'s held-out split that
            # checkpoint selection never saw.
            pred_rep = to_celsius(predict_scaled(model_dirs, rep_df["seq"].tolist(),
                                                 device, tokenizer, MODEL_NAME, MAX_LENGTH))
            entry["mae_indomain_report_half"] = float(
                np.abs(pred_rep - rep_df["tm_c"].to_numpy(dtype=float)).mean())
            print(f"[e5] {args.pattern} n={args.n} subset={s}/{args.n_subsets} "
                  f"MAE={entry['mae']:.4f} (shift_train57 "
                  f"{entry['mae_shift_train57']:.4f}, in-domain "
                  f"{entry['mae_indomain_report_half']:.4f})", flush=True)
        else:
            resid, _ = rdc.predict_test(model_dirs, device, tokenizer, MODEL_NAME,
                                        MAX_LENGTH, get_tm_scaler)
            entry.update({"mae": float(resid.mean()), "residuals": resid.tolist()})
            print(f"[e5] {args.pattern} n={args.n} subset={s}/{args.n_subsets} "
                  f"MAE={entry['mae']:.4f}", flush=True)
        subsets.append(entry)

    maes = [x["mae"] for x in subsets]
    result["per_n"][str(args.n)] = {"subsets": subsets,
                                    "mae_mean": float(np.mean(maes)),
                                    "mae_std": float(np.std(maes))}
    os.makedirs(out_root, exist_ok=True)
    json.dump(result, open(os.path.join(out_root, "design.json"), "w"), indent=1)
    print(f"wrote {os.path.relpath(out_root, REPO)}/design.json  "
          f"mae_mean={np.mean(maes):.4f}", flush=True)
    return 0


# ---------------------------------------------------------- orchestration ----
def done(exp_name: str, n: int, n_subsets: int, n_seeds: int) -> bool:
    path = os.path.join(REPO, "results", exp_name, "design.json")
    if not os.path.exists(path):
        return False
    try:
        d = json.load(open(path))
    except json.JSONDecodeError:
        return False
    per = d.get("per_n", {}).get(str(n))
    if not per or len(per.get("subsets", [])) != n_subsets:
        return False
    if d.get("n_seeds") != n_seeds:
        return False
    return all(len(x.get("residuals", [])) == 396 for x in per["subsets"])


def interpreter() -> list[str]:
    venv = os.path.join(REPO, ".venv", "bin", "python")
    return [venv] if os.path.exists(venv) else ["uv", "run", "python"]


def command(pattern: str, n: int, exp_name: str, args) -> list[str]:
    cmd = [*interpreter(), os.path.join("scripts", "run_rev_e5.py"),
           "--unit", "--pattern", pattern, "--n", str(n), "--exp-name", exp_name,
           "--n-subsets", str(args.n_subsets), "--n-seeds", str(args.n_seeds),
           "--md-weight", str(args.md_weight)]
    if args.epochs:
        cmd += ["--epochs", str(args.epochs)]
    return cmd


def worker(gpu, jobs, results, lock, args) -> None:
    while True:
        try:
            pattern, n, exp_name = jobs.get_nowait()
        except queue.Empty:
            return
        cmd = command(pattern, n, exp_name, args)
        if args.dry_run:
            with lock:
                print(f"[gpu {gpu}] would run: CUDA_VISIBLE_DEVICES={gpu} "
                      + " ".join(cmd))
            jobs.task_done()
            continue
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": gpu,
               "TOKENIZERS_PARALLELISM": "false"}
        os.makedirs(LOG_DIR, exist_ok=True)
        log_path = os.path.join(LOG_DIR, f"{exp_name}.log")
        with lock:
            print(f"[gpu {gpu}] start {exp_name}", flush=True)
        start = time.time()
        with open(log_path, "w") as log:
            proc = subprocess.run(cmd, cwd=REPO, env=env, stdout=log,
                                  stderr=subprocess.STDOUT)
        elapsed = time.time() - start
        ok = proc.returncode == 0 and done(exp_name, n, args.n_subsets, args.n_seeds)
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
    ap.add_argument("--n-subsets", type=int, default=8)
    ap.add_argument("--n-seeds", type=int, default=3)
    ap.add_argument("--md-weight", type=float, default=1.0,
                    help="auxiliary loss weight; 1.0 is Fig. 2's equal weighting")
    ap.add_argument("--epochs", type=int, default=0, help="override epochs (smoke test)")
    ap.add_argument("--only", action="append", default=None, help="run just this exp-name")
    ap.add_argument("--exp-suffix", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    # One unit, in-process. The orchestrator re-invokes this script with --unit
    # because MAX_LENGTH has to be set before prepare.py is imported.
    ap.add_argument("--unit", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--pattern", choices=sorted(PATTERNS), help=argparse.SUPPRESS)
    ap.add_argument("--n", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--exp-name", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.unit:
        if not (args.pattern and args.n and args.exp_name):
            return print("--unit needs --pattern, --n and --exp-name") or 1
        return run_unit(args)

    todo = [(p, n, name + args.exp_suffix) for p, n, name in units()]
    if args.only:
        wanted = set(args.only)
        todo = [t for t in todo if t[2] in wanted]
        if not todo:
            return print(f"--only matched nothing; names look like "
                         f"{units()[0][2]}{args.exp_suffix}") or 1
    if not args.force:
        skipped = [t for t in todo if done(t[2], t[1], args.n_subsets, args.n_seeds)]
        todo = [t for t in todo if t not in skipped]
        if skipped:
            print(f"skipping {len(skipped)} finished unit(s): "
                  f"{', '.join(t[2] for t in skipped)}")
    if not todo:
        print("nothing to do")
        return 0

    gpus = [g.strip() for g in args.gpus.split(",") if g.strip()]
    print(f"{len(todo)} unit(s), {args.n_subsets}x{args.n_seeds} fits each, "
          f"on GPU(s) {', '.join(gpus)}")
    jobs: queue.Queue = queue.Queue()
    for item in todo:
        jobs.put(item)
    results: list = []
    lock = threading.Lock()
    threads = [threading.Thread(target=worker, args=(g, jobs, results, lock, args))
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
    if failed:
        print("FAILED: " + ", ".join(failed))
        print(f"logs in {os.path.relpath(LOG_DIR, REPO)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
