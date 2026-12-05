#!/usr/bin/env python3
"""E3, reduced figure for the reply to Reviewer 2 (3): FEP against its shuffled labels.

The reviewer asks for a shuffled-label control to separate a regularization effect
from transferred sequence-stability information. This figure shows that contrast
and nothing else: the FEP condition and the same labels with the sequence-to-label
pairing permuted within each structure, in both encoder regimes, as a change in
test MAE against the Tm-only baseline of the same regime.

Everything else of E2/E3 -- the noise series, the other Fig. 3 label sources, the
per-seed detail, the three-step decomposition -- stays in
plot/rev_e2e3_noise_shuffle.py (Figs. R2a, R2b, R3a, R3b), which this script does
not touch. Numbers are recomputed through that script's own collect() and checked
against its tracked tables, so the two cannot drift apart.

Both regimes appear in one figure because CLAUDE.md requires frozen and fine-tuned
to be reported separately, and because the contrast differs between them: with a
frozen encoder shuffling removes almost the whole gain, while with a fine-tuned
encoder a substantial part survives it.

Writes results/rev_e2e3_noise_shuffle/rev_e3_fig_fep_vs_shuffle.{pdf,svg,png} and
figure_source_data_fep_vs_shuffle.csv.

  uv run python plot/rev_e3_fep_vs_shuffle.py
"""
from __future__ import annotations

import csv
import os
import subprocess
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "plot"))
import rev_e2e3_noise_shuffle as e3  # noqa: E402
from make_outline_figures import configure_style, COL, polish, panel_label  # noqa: E402

OUT = e3.OUT
STEM = "rev_e3_fig_fep_vs_shuffle"
REGIMES = (("frozen", "Frozen encoder"), ("hot", "Fine-tuned encoder"))
# The shuffled row is drawn in the MD panel's orange, as Fig. R3a already does:
# green stays FEP's throughout the manuscript, so a degraded-label condition must
# not wear it (REVISE.md colour rules).
STYLE = {"fep": dict(color=COL["fep"], marker="s"),
         "shuffle": dict(color=COL["mdq"], marker="D")}
DDG_TEX = "$\\Delta\\Delta G$"
ROWS = (("fep", f"FEP {DDG_TEX}"),
        ("shuffle", f"FEP {DDG_TEX}, pairing shuffled"))


def gather() -> dict:
    """One regime at a time, through the E2/E3 script's own loader and bootstrap."""
    out = {}
    for reg, _ in REGIMES:
        e3.set_regime(reg)
        e3.check_settings_match()
        data = e3.collect()
        out[reg] = {
            "baseline_mae": float(data["baseline"]["err"].mean()),
            "baseline_abs": data["baseline"]["abs"],
            "fep": data["conditions"]["sigma0"],
            "shuffle": data["conditions"]["shuffle"],
            "fep_vs_shuffle": data["fep_vs_shuffle"]["pooled"],
        }
    return out


def check_against_tracked(got: dict) -> None:
    """The reduced figure must show exactly the numbers of the full E2/E3 tables."""
    label = {"fep": "σ = 0 (FEP, tracked)", "shuffle": "shuffled"}
    for reg, _ in REGIMES:
        suffix = "" if reg == "frozen" else "_hot"
        path = os.path.join(OUT, f"results_table{suffix}.csv")
        table = {r["condition"]: r for r in csv.DictReader(open(path))}
        for key in ("fep", "shuffle"):
            ref = table[label[key]]
            for value, col in ((got[reg][key]["delta"], "delta_mae"),
                               (got[reg][key]["d_lo"], "delta_ci_lo"),
                               (got[reg][key]["d_hi"], "delta_ci_hi"),
                               (got[reg][key]["mae"], "mae")):
                assert f"{value:.4f}" == f"{float(ref[col]):.4f}", \
                    f"{reg} {key} {col}: {value:.4f} != {ref[col]}"
        ref_base = float(table["Tm-only (baseline)"]["mae"])
        assert abs(got[reg]["baseline_mae"] - ref_base) < 5e-5, \
            f"{reg} baseline: {got[reg]['baseline_mae']:.4f} != {ref_base}"


def figure(got: dict) -> None:
    configure_style()
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.5), sharex=True,
                             layout="constrained")
    for ax, (reg, title), tag in zip(axes, REGIMES, "ab"):
        d = got[reg]
        for y, (key, _) in enumerate(ROWS):
            e = d[key]
            ax.plot([e["d_lo"], e["d_hi"]], [-y, -y], lw=1.5,
                    color=STYLE[key]["color"], solid_capstyle="butt", zorder=3)
            ax.plot([e["delta"]], [-y], ms=6.5, mfc=STYLE[key]["color"], ls="none",
                    zorder=4, **STYLE[key])
            ax.text(e["delta"], -y + 0.26, f"{e['delta']:+.3f}", ha="center",
                    va="bottom", fontsize=6.6, color=STYLE[key]["color"])
        ax.axvline(0.0, color=COL["baseline"], lw=1.0, ls=(0, (4, 3)), zorder=1)
        ax.set_yticks([0, -1])
        ax.set_yticklabels([lab for _, lab in ROWS], fontsize=7.4)
        ax.set_ylim(-1.55, 0.7)
        ax.set_title(f"{title}\nT$_m$-only {d['baseline_mae']:.2f} °C",
                     fontsize=8.5)
        # The contrast the control exists for: the two rows against each other,
        # which is a paired difference in its own right and not the gap between
        # the two intervals drawn above.
        c = d["fep_vs_shuffle"]
        verdict = "excludes zero" if c["hi"] < 0 else "includes zero"
        ax.text(0.5, -0.30,
                f"FEP − shuffled: {c['delta']:+.3f} [{c['lo']:+.3f}, {c['hi']:+.3f}] °C\n"
                f"({verdict})",
                transform=ax.transAxes, ha="center", va="top", fontsize=6.8,
                color=COL["black"] if c["hi"] < 0 else COL["gray"])
        ax.set_xlabel("ΔMAE vs T$_m$-only (°C)")
        polish(ax, grid_axis="x")
        panel_label(ax, tag)
    axes[0].set_xlim(-0.52, 0.12)
    fig.text(0.5, -0.055,
             "Negative is lower Tm error. Shuffling permutes which computed label belongs to which "
             "sequence, within each structure,\nleaving the label distribution, the label count, the "
             "architecture and every hyperparameter unchanged (3 shuffling seeds,\npooled). Whiskers "
             "are 95% paired bootstrap intervals over the 396 test sequences; each row is paired "
             "against the Tm-only\nbaseline of its own regime, so the rows cannot be read against "
             "each other directly -- that contrast is the figure's annotation.",
             ha="center", va="top", fontsize=5.8, color=COL["gray"], linespacing=1.5)

    os.makedirs(OUT, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(os.path.join(OUT, f"{STEM}.{ext}"),
                    dpi=600 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)


def write_source_data(got: dict) -> None:
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                            capture_output=True, text=True).stdout.strip()
    path = os.path.join(OUT, "figure_source_data_fep_vs_shuffle.csv")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["figure_file", "panel", "encoder", "condition", "n", "mae_c",
                    "dmae_vs_tmonly_c", "ci_lo", "ci_hi", "verdict", "interval_kind",
                    "git_commit"])
        for (reg, _), panel in zip(REGIMES, "ab"):
            d = got[reg]
            w.writerow([STEM, panel, reg, "Tm-only (baseline)", "",
                        f"{d['baseline_mae']:.4f}", "", "", "", "reference",
                        "absolute, 396-sequence resample", commit])
            for key, lab in ROWS:
                e = d[key]
                w.writerow([STEM, panel, reg, lab.replace(DDG_TEX, "ddG"),
                            e3.REP_N, f"{e['mae']:.4f}", f"{e['delta']:+.4f}",
                            f"{e['d_lo']:+.4f}", f"{e['d_hi']:+.4f}", e["verdict"],
                            "paired bootstrap vs Tm-only (396 sequences)", commit])
            c = d["fep_vs_shuffle"]
            w.writerow([STEM, panel, reg, "FEP minus shuffled", e3.REP_N, "",
                        f"{c['delta']:+.4f}", f"{c['lo']:+.4f}", f"{c['hi']:+.4f}",
                        c["verdict"], "paired bootstrap, FEP vs shuffled (396 sequences)",
                        commit])
    print(f"  wrote {os.path.relpath(path, REPO)}")


def main() -> None:
    print("Collecting both encoder regimes through rev_e2e3_noise_shuffle...")
    got = gather()
    check_against_tracked(got)
    print("  numbers match the tracked results tables")
    figure(got)
    print(f"  wrote {os.path.relpath(os.path.join(OUT, STEM + '.pdf'), REPO)} (+svg, +png)")
    write_source_data(got)
    for reg, title in REGIMES:
        d = got[reg]
        c = d["fep_vs_shuffle"]
        print(f"\n{title} (Tm-only {d['baseline_mae']:.3f} °C)")
        for key, lab in ROWS:
            e = d[key]
            name = lab.replace(DDG_TEX, "ddG")
            print(f"  {name:38} MAE {e['mae']:.3f}  "
                  f"ΔMAE {e['delta']:+.3f} [{e['d_lo']:+.3f}, {e['d_hi']:+.3f}]  {e['verdict']}")
        print(f"  {'FEP − shuffled':38}            "
              f"ΔMAE {c['delta']:+.3f} [{c['lo']:+.3f}, {c['hi']:+.3f}]  {c['verdict']}")


if __name__ == "__main__":
    main()
