#!/usr/bin/env python3
"""E5 data (ii) as an ABSOLUTE quantity: folding free energy dG as the auxiliary task.

E5's published data (ii) condition (`p3_megascale_aux`) trains the auxiliary head
on MegaScale's ddG_ML, which is defined against the variant's PARENT domain. E5
draws its subsets uniformly from 389,068 mutations over 412 wild types, so at
n = 320 a subset holds about 1.4 mutations per parent: no second variant of the
same parent, and nothing in the input to say which parent a relative number is
relative to. That condition therefore tests scattered relative labels rather than
mutational stability data as such.

`p3dg_megascale_aux` is the same rows with the same measurement expressed
absolutely -- dG_ML, the folding free energy of the variant sequence itself --
which is the shape of the nanobody Tm task and is meaningful under uniform
sampling. The two conditions differ in the label column and nothing else
(scripts/build_rev_e5_dg_labels.py asserts same rows, same order).

This script analyses the dG condition only. The published ddG numbers and the
Fig. R5a/R5b figures stay exactly as they are: plot/rev_e5_general_protein.py is
imported for its loaders, bootstraps and integrity checks, and nothing it owns is
rewritten.

Reads  results/rev_e5_p3dg_megascale_aux_n*_frozen/design.json
       (baselines through rev_e5_general_protein: Tm-only, FEP, the MD panel)
Writes results/rev_e5_dg_aux/: rev_e5_fig_dg_aux.{pdf,svg,png},
       results_table.{csv,md}, figure_source_data.csv, summary.json

  uv run python plot/rev_e5_dg_aux.py
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
import rev_e5_general_protein as e5  # noqa: E402
from make_outline_figures import configure_style, COL, polish  # noqa: E402

OUT = os.path.join(REPO, "results", "rev_e5_dg_aux")
PATTERN = "p3dg_megascale_aux"
NS = (20, 80, 160, 320, 640, 2000, 10000)
POOL_FILE = "megascale_single_dg.csv"
LABELS_JSON = "LABELS_DG.json"
MAX_LENGTH = 160
# Seeds for this script's bootstraps, chosen clear of the ranges
# rev_e5_general_protein uses (7000-7100 and +500 offsets).
SEED0 = 9000

LABEL = "Folding ΔΔG of small domains"      # as drawn in the supplementary figure
PLAIN = "Folding dG of small domains (MegaScale)"
COLOUR = "#56B4E9"                          # sky blue, as in supplementary Fig. S3


# ------------------------------------------------------------- integrity ----
def check_dg_runs() -> dict:
    """Every dG unit must carry the Fig. 2 protocol at the same budget as p3.

    Same checks rev_e5_general_protein makes of its own units, against the dG
    pool's own build record. A unit that quietly ran at other hyperparameters or
    off a rebuilt pool would still produce a plottable MAE.
    """
    labels = json.load(open(os.path.join(e5.LABELS_DIR, LABELS_JSON)))
    assert labels["label_column"] == "dg_scaled01", "LABELS_DG.json is not the dG build"
    report = {}
    for n in NS:
        exp = f"rev_e5_{PATTERN}_n{n}_{e5.REG}"
        d = e5._design(exp)
        assert d["hp"] == e5.HP_REF, f"{exp}: hp {d['hp']} != SHARED_HP[{e5.REG}]"
        assert d["encoder_mode"] == e5.REG, f"{exp}: encoder {d['encoder_mode']}"
        assert d["protocol"] == "fig2", f"{exp}: protocol {d['protocol']}"
        assert d["n_subsets"] == 8 and d["n_seeds"] == 3, f"{exp}: replicate structure"
        assert d["md_weight"] == 1.0, f"{exp}: auxiliary weight {d['md_weight']}"
        assert d["max_length"] == MAX_LENGTH, f"{exp}: MAX_LENGTH {d['max_length']}"
        pool = d["pool_files"][0]
        assert os.path.basename(pool["file"]) == POOL_FILE, f"{exp}: pool {pool['file']}"
        assert pool["label_column"] == "dg_scaled01", f"{exp}: label {pool['label_column']}"
        assert pool["sha256_16"] == labels["sha256_16"], \
            f"{exp}: pool digest {pool['sha256_16']} != built {labels['sha256_16']}"
        for s in d["per_n"][str(n)]["subsets"]:
            assert s["n_aux"] == min(n, pool["n_rows"]), f"{exp}: n_aux {s['n_aux']}"
        report[exp] = {"max_length": d["max_length"], "pool_rows": pool["n_rows"],
                       "mae_mean": d["per_n"][str(n)]["mae_mean"]}
    return report


def check_same_rows_as_ddg() -> dict:
    """The dG pool must be the ddG pool's rows, so only the label differs.

    Asserted again here, not just at build time: the comparison in the text rests
    on it, and a pool rebuilt between the two runs would break it silently.
    """
    import pandas as pd

    a = pd.read_csv(os.path.join(e5.LABELS_DIR, "megascale_single.csv"),
                    usecols=["seq"], low_memory=False)["seq"].to_numpy()
    b = pd.read_csv(os.path.join(e5.LABELS_DIR, POOL_FILE),
                    usecols=["seq"], low_memory=False)["seq"].to_numpy()
    assert len(a) == len(b) and (a == b).all(), \
        "the dG pool is not the ddG pool's sequences in the same order"
    labels = json.load(open(os.path.join(e5.LABELS_DIR, LABELS_JSON)))
    return {"n_rows": int(len(b)),
            "spearman_dG_vs_ddG": labels["spearman_dG_vs_ddG"],
            "n_wt_domains": labels["n_wt_domains"]}


def parent_coverage() -> dict:
    """Mutations per parent domain in a drawn subset -- why dG is the better label.

    Reproduces run_design_comparison.subset_rows' permutation for one stratum, so
    these are the subsets the runs actually trained on, not an illustration.
    """
    import pandas as pd

    wt = pd.read_csv(os.path.join(e5.LABELS_DIR, POOL_FILE),
                     usecols=["wt_name"], low_memory=False)["wt_name"].to_numpy()
    out = {}
    for n in (320, 640, 10000):
        per_seed = []
        for s in (1, 2, 3):
            rng = np.random.default_rng(1000 * s + 0)
            take = wt[rng.permutation(len(wt))[:n]]
            counts = pd.Series(take).value_counts()
            per_seed.append({"distinct_parents": int(counts.size),
                             "mutations_per_parent": round(float(n / counts.size), 2),
                             "max_per_parent": int(counts.max())})
        out[str(n)] = per_seed
    return out


# --------------------------------------------------------------- collect ----
def collect() -> dict:
    tm2 = e5.design_resid(e5.TMONLY_FIG2, 0)
    rows = []
    seed = SEED0
    for n in NS:
        exp = f"rev_e5_{PATTERN}_n{n}_{e5.REG}"
        D = e5.design_resid(exp, n)
        d, lo, hi = e5.twoway_delta(D, tm2, seed := seed + 1)
        rows.append({"n": n, "abs": e5.twoway_abs(D, seed + 500),
                     "delta": (d, lo, hi), "verdict": e5.verdict(lo, hi)})
    return {"rows": rows, "tmonly_fig2": e5.twoway_abs(tm2, SEED0)}


def ddg_reference() -> dict:
    """The published ddG condition's numbers, read from its tracked table."""
    path = os.path.join(e5.OUT, "results_table.csv")
    if not os.path.exists(path):
        raise SystemExit(f"missing {os.path.relpath(path, REPO)} -- run "
                         "plot/rev_e5_general_protein.py first")
    out = {}
    for r in csv.DictReader(open(path)):
        if r["condition"].startswith("MegaScale"):
            out[int(r["n_labels_per_model"])] = {
                "mae_c": float(r["mae_c"]),
                "delta": (float(r["dmae_vs_tmonly_c"]), float(r["dmae_ci_lo"]),
                          float(r["dmae_ci_hi"]))}
    assert out, "no MegaScale rows in the E5 results table"
    return out


# ---------------------------------------------------------------- figure ----
def figure(data: dict, ddg: dict) -> None:
    tm_mae = data["tmonly_fig2"][0]
    fig, ax = plt.subplots(figsize=(6.0, 3.4), layout="constrained")
    ns = [r["n"] for r in data["rows"]]
    for key, rows, colour, marker, ls, lab in (
            ("dg", [(r["n"], r["delta"]) for r in data["rows"]], COLOUR, "s", "-",
             "dG (absolute, this run)"),
            ("ddg", [(n, ddg[n]["delta"]) for n in ns if n in ddg], COL["gray"], "D", "--",
             "ddG (parent-relative, published)")):
        xs = [n for n, _ in rows]
        ys = [d[0] for _, d in rows]
        ax.plot(xs, ys, ls, color=colour, lw=1.5, zorder=3)
        for x, (d, lo, hi) in rows:
            ax.errorbar([x], [d], yerr=[[d - lo], [hi - d]], fmt=marker, markersize=6,
                        markerfacecolor=colour, markeredgecolor="white",
                        markeredgewidth=0.8, ecolor=colour, elinewidth=1.3,
                        capsize=3.0, capthick=1.1, zorder=4, label=None)
        ax.plot([], [], ls, color=colour, marker=marker, markersize=6,
                markerfacecolor=colour, markeredgecolor="white", lw=1.5, label=lab)
    ax.axhline(0.0, color=COL["baseline"], lw=1.1, ls="--", zorder=1)
    ax.text(0.01, 0.0, f"T$_m$-only ({tm_mae:.2f} °C)", transform=ax.get_yaxis_transform(),
            ha="left", va="bottom", fontsize=8.0, color=COL["baseline"])
    ax.set_xscale("log")
    ax.set_xticks(ns, [f"{n:,}".replace(",", " ") for n in ns])
    ax.minorticks_off()
    ax.set_xlabel("Auxiliary labels per model, n")
    ax.set_ylabel("ΔMAE vs T$_m$-only (°C)")
    ax.set_title("Frozen encoder", fontsize=10.5, fontweight="bold",
                 color=COL["black"], pad=6)
    ax.legend(frameon=False, fontsize=7.8, loc="upper left", handlelength=2.2)
    polish(ax, "y", boxed=True)
    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"rev_e5_fig_dg_aux.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'rev_e5_fig_dg_aux.pdf'), REPO)}"
          " (+svg, +png)")


# ----------------------------------------------------------------- tables ----
def write_tables(data: dict, ddg: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    fields = ["condition", "protocol", "n_labels_per_model", "mae_c", "mae_ci_lo",
              "mae_ci_hi", "dmae_vs_tmonly_c", "dmae_ci_lo", "dmae_ci_hi", "verdict",
              "interval_kind"]
    with open(os.path.join(OUT, "results_table.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        tm, tlo, thi = data["tmonly_fig2"]
        w.writerow({"condition": "Tm-only (Fig. 2 protocol)", "protocol": "fig2",
                    "n_labels_per_model": "", "mae_c": f"{tm:.3f}",
                    "mae_ci_lo": f"{tlo:.3f}", "mae_ci_hi": f"{thi:.3f}",
                    "dmae_vs_tmonly_c": "", "dmae_ci_lo": "", "dmae_ci_hi": "",
                    "verdict": "", "interval_kind": e5.TWOWAY})
        for r in data["rows"]:
            mae, lo, hi = r["abs"]
            d, dlo, dhi = r["delta"]
            w.writerow({"condition": PLAIN, "protocol": "fig2",
                        "n_labels_per_model": r["n"], "mae_c": f"{mae:.3f}",
                        "mae_ci_lo": f"{lo:.3f}", "mae_ci_hi": f"{hi:.3f}",
                        "dmae_vs_tmonly_c": f"{d:.3f}", "dmae_ci_lo": f"{dlo:.3f}",
                        "dmae_ci_hi": f"{dhi:.3f}", "verdict": r["verdict"],
                        "interval_kind": e5.TWOWAY})
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'results_table.csv'), REPO)}")

    with open(os.path.join(OUT, "figure_source_data.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure", "panel", "encoder", "condition", "n", "value",
                    "ci_lo", "ci_hi", "interval_kind"])
        for r in data["rows"]:
            d, lo, hi = r["delta"]
            w.writerow(["rev_e5_fig_dg_aux", "", e5.REG, PLAIN, r["n"],
                        f"{d:.4f}", f"{lo:.4f}", f"{hi:.4f}", e5.TWOWAY])
        for n, ref in sorted(ddg.items()):
            d, lo, hi = ref["delta"]
            w.writerow(["rev_e5_fig_dg_aux", "", e5.REG,
                        "Mutational dG (MegaScale), published ddG label", n,
                        f"{d:.4f}", f"{lo:.4f}", f"{hi:.4f}", e5.TWOWAY])
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'figure_source_data.csv'), REPO)}")

    with open(os.path.join(OUT, "results_table.md"), "w") as fh:
        fh.write("# E5 data (ii): absolute folding free energy (dG) as the auxiliary task\n\n")
        fh.write("Frozen encoder, Fig. 2 protocol (8 subsets x 3 seeds, `SHARED_HP`, "
                 "MAX_LENGTH 160). ΔMAE is against the Fig. 2-protocol Tm-only "
                 f"baseline ({data['tmonly_fig2'][0]:.3f} °C); intervals are the "
                 "Fig. 2 two-way bootstrap.\n\n")
        fh.write("| n per model | MAE (°C) | ΔMAE vs Tm-only [95% CI] | verdict | "
                 "published ddG label, ΔMAE [95% CI] |\n")
        fh.write("|---:|---:|---|---|---|\n")
        for r in data["rows"]:
            mae = r["abs"][0]
            d, lo, hi = r["delta"]
            ref = ddg.get(r["n"])
            rd = (f"{ref['delta'][0]:+.3f} [{ref['delta'][1]:+.3f}, "
                  f"{ref['delta'][2]:+.3f}]") if ref else "-"
            fh.write(f"| {r['n']:,} | {mae:.3f} | {d:+.3f} [{lo:+.3f}, {hi:+.3f}] | "
                     f"{r['verdict']} | {rd} |\n")
        fh.write("\n## Why this condition exists\n\n")
        fh.write("The published data (ii) condition labels each variant with `ddG_ML`, "
                 "the stability change relative to its PARENT domain. Subsets are drawn "
                 "uniformly from 389,068 mutations over 412 wild types, so a subset of "
                 "320 covers about 220 parents at roughly 1.4 mutations each: the "
                 "within-parent contrast a relative label encodes is absent, and the "
                 "input does not identify the parent. `dG_ML` is the same measurement "
                 "stated absolutely -- the variant's own folding free energy -- which is "
                 "well posed under uniform sampling and matches the shape of the Tm "
                 "task. The two pools are the same rows in the same order; only the "
                 "label column differs.\n")
        fh.write("\n## Limitations\n\n")
        fh.write("- Frozen encoder only, as for every other E5 condition.\n")
        fh.write("- Hyperparameters are `SHARED_HP`, not re-searched for this label.\n")
        fh.write("- dG_ML is bounded by the assay at -1 and 5 kcal/mol; fewer than "
                 "0.002% of rows sit at either bound.\n")
        fh.write("- This does not test concentrating mutations on a few parents, which "
                 "is how the FEP condition is built; it changes the label, not the "
                 "sampling.\n")
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'results_table.md'), REPO)}")


def main() -> None:
    runs = check_dg_runs()
    same = check_same_rows_as_ddg()
    e5.check_nanobody_splits()
    cover = parent_coverage()
    data = collect()
    ddg = ddg_reference()

    tm = data["tmonly_fig2"][0]
    print(f"Tm-only (Fig. 2 protocol): {tm:.3f} °C")
    for r in data["rows"]:
        d, lo, hi = r["delta"]
        ref = ddg.get(r["n"])
        extra = f"   (published ddG {ref['delta'][0]:+.3f})" if ref else ""
        print(f"  n = {r['n']:>6,}: MAE {r['abs'][0]:.3f}  ΔMAE {d:+.3f} "
              f"[{lo:+.3f}, {hi:+.3f}]  {r['verdict']}{extra}")

    configure_style()
    figure(data, ddg)
    write_tables(data, ddg)

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    json.dump({
        "experiment": "E5 data (ii), absolute dG label",
        "git_commit": commit,
        "encoder_mode": e5.REG,
        "protocol": "fig2 (8 subsets x 3 seeds, SHARED_HP, MAX_LENGTH 160)",
        "pool": {"file": f"data/source_labels/rev_e5/{POOL_FILE}", **same},
        "parent_coverage_in_drawn_subsets": cover,
        "runs": runs,
        "tmonly_fig2_mae_c": tm,
        "rows": [{"n": r["n"], "mae_c": r["abs"][0], "mae_ci": r["abs"][1:],
                  "dmae_c": r["delta"][0], "dmae_ci": r["delta"][1:],
                  "verdict": r["verdict"]} for r in data["rows"]],
        "published_ddg_label": {str(n): v for n, v in sorted(ddg.items())},
        "bootstrap": f"{e5.N_BOOT:,} resamples, seeded, percentile CI {e5.PCT}",
    }, open(os.path.join(OUT, "summary.json"), "w"), indent=2)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, 'summary.json'), REPO)}")


if __name__ == "__main__":
    main()
