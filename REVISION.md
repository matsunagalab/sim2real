# Revision round: what was added and what it supports

This branch carries the revised manuscript and the analyses behind it. The
original study is unchanged: `prepare.py`, `train.py`, the label tables under
`data/source_labels/`, and the Fig. 2 and Fig. 3 results they produce are the
same as before. Everything named `rev_*` was added for this round.

Read `CLAUDE.md` first for the rules that hold across the whole repository,
in particular the experimental split and the reporting rules. This file covers
only what the revision round added. Comments in the `rev_*` scripts refer to a
"revision plan"; the decisions they cite are the ones summarized below.

The [round 1 source archive](round1/latex_source.zip) contains the files
needed to build the [manuscript](paper/tex/main.pdf) and [supplementary
materials](paper/tex/supplementary_main.pdf). Its `source/` directory matches
the corresponding files in `paper/tex/`.

## What backs which part of the manuscript

| Manuscript | Built from | Script |
|---|---|---|
| Fig. 1 | hand-drawn, not generated | — |
| Fig. 2 (paired intervals) | `results/rev_e1_baseline_uncertainty/`, `results/design_*/` | `plot/fig2_paired_ci.py` |
| Fig. 3 | unchanged from the previous round | `plot/fig3_matched.py` |
| Supplementary Fig. S2 (shuffled labels) | `results/rev_e2e3_noise_shuffle/` | `plot/supp_figures.py` |
| Supplementary Fig. S3 (label noise) | `results/rev_e2e3_noise_shuffle/` | `plot/supp_figures.py` |
| Supplementary Fig. S4 (re-splitting) | `results/rev_e4_split_robustness/` | `plot/supp_figures.py` |
| Supplementary Fig. S5 (general-protein data) | `results/rev_e5_aux_only/`, `results/rev_e5_dg_aux/` | `plot/supp_figures.py` |
| Results, "Label content against regularization" | `results/rev_e2e3_noise_shuffle/` | `plot/rev_e2e3_noise_shuffle.py` |
| Results, "Locality of the improvement" | `results/rev_e8_identity_vs_improvement/` | `plot/rev_e8_identity_vs_improvement.py` |
| Results, "Label accuracy" (noise) | `results/rev_e2e3_noise_shuffle/` | `plot/rev_e2e3_noise_shuffle.py` |
| Results, FEP forward and reverse estimates | `results/rev_e10_label_uncertainty/` | `scripts/rev_e10_ddg_uncertainty.py` |
| Results, sampling uncertainty in the 1,573 MD labels | [Per-label estimates](results/rev_q_training_uncertainty/q_errors.csv) | [Analysis script](scripts/rev_q_training_uncertainty.py) |
| Results, "Division of the experimental data" | `results/rev_e4_split_robustness/` | `plot/rev_e4_split_robustness.py` |
| Supplementary Methods, deduplication check | `results/rev_e5_dedup_sensitivity/` | `plot/rev_e5_dedup_sensitivity.py` |
| Limitations, effect size | ratios of the numbers in `results/fig3_FEP_*/` and `results/n24_tm_*_shared/` | — |

`plot/supp_figures.py` writes into `results/supp_figures/`; the copies under
`paper/tex/figures/` are what the manuscript includes.

The per-condition training outputs the analysis scripts read are
`results/rev_e2_*`, `results/rev_e3_*`, `results/rev_e4_split[123]_*`, and
`results/rev_e5_p*`. Their `scaling.json` and `design.json` hold the
per-sequence absolute errors, so every figure and number above can be rebuilt
without a GPU.

## How each addition was run

Derived labels and splits, all written as new files beside the originals,
which were not modified:

- `scripts/build_rev_e2e3_labels.py` → `data/source_labels/rev_e2e3/`.
  Gaussian noise is added to the raw ΔΔG before the label transform, and the
  transform is refit; shuffling permutes the sequence-to-label correspondence
  within a structure, which preserves the label distribution.
- `scripts/build_rev_e4_splits.py` → `data/nbbench/rev_e4_splits/`. The
  396-sequence test set is fixed; only the 57 training and 114 validation
  sequences are redrawn, at the same ratio, under three seeds.
- `scripts/build_rev_e5_labels.py`, `build_rev_e5_dedup_labels.py`,
  `build_rev_e5_dg_labels.py` → `data/source_labels/rev_e5/`. These tables are
  large and are not tracked; `LABELS*.json` records the row counts and digests,
  and the pools are refetched with `scripts/fetch_external_data.py`.

Training: `scripts/run_rev_e2e3.py`, `run_rev_e4.py`, `run_rev_e5.py`. The
first two take `--encoder-mode {frozen,hot}`.

`prepare.py` gained three environment variables for this round, all inert when
unset: `EXTRA_SOURCE_LABEL_MANIFEST` (merge an additional label manifest),
`NBBENCH_TRAIN_CSV` / `NBBENCH_VAL_CSV` (substitute the training and validation
splits; the test split is deliberately not overridable), and `MAX_LENGTH`.

## Constraints on what the results support

These follow from the data and should survive any further editing.

- **Report frozen and fine-tuned separately.** The two regimes give opposite
  answers in places. Shuffled labels are indistinguishable from Tm-only with a
  frozen encoder but significantly better with a fine-tuned one, and FEP beats
  its own shuffled labels only with a fine-tuned encoder. A statement that
  holds for one regime usually does not hold for both.
- **Do not rank the label sources by accuracy.** No experimental ΔΔG exists for
  these mutations, so this study does not measure the accuracy of any of them.
  Rosetta and FoldX sit at a similar distance from the FEP values yet behave
  differently, so closeness to FEP does not explain the ordering either.
- **Hyperparameters were not re-searched per condition.** New auxiliary-label
  conditions use the values selected for FEP; conditions that follow the Fig. 2
  protocol use its shared setting. Baselines are the existing results, not
  retrained. This is what keeps a change in MAE attributable to the factor being
  varied.
- **Do not compare absolute MAE across the re-splits.** Different training
  sequences move the absolute error; only the ΔMAE column is comparable across
  splits. The re-splits vary checkpoint selection only, not the hyperparameter
  search.
- **The locality check speaks only for the identity band the test set covers.**
  90% of the test sequences lie between 58% and 72% identity to the nearer
  structure, and one exceeds 80%.
- **Uncertainty in the computed labels.** The forward and reverse FEP
  estimates cover only the folded state and cannot bound the error in ΔΔG.
  Block standard errors for Q describe sampling variability within each
  trajectory. The estimates use the same hydrophilic contacts and 10–40 ns
  window as the training labels.
- **The general-protein auxiliary task is reported with absolute ΔG.** The
  parent-relative ΔΔG version lives in `results/rev_e5_general_protein/` and in
  `results/rev_e5_p3_megascale_aux_*`, but uniform sampling draws too few
  variants per parent for a parent-relative label, and it is not presented.
  `results/rev_e5_dg_aux/` and `results/rev_e5_p3dg_*` are the reported version.

## Data that is not in this repository

The [Q analysis guide](results/rev_q_training_uncertainty/README.md) lists
the trajectory archives to extract from [Zenodo](https://doi.org/10.5281/zenodo.21637705).
The older `scripts/rev_e10_q_blockerror.py` and `results/rev_e10_q_uncertainty/`
use a different contact set and time window. Use the training-label analysis
linked above to reproduce the reported Q uncertainties.

The raw FEP files are available from the corresponding author on request.
Set `FEP_RAW_ALA_GLN_ASP`, `FEP_RAW_ILE` and `FEP_RAW_4IDL_ALA` to their
locations for `scripts/rev_e10_ddg_uncertainty.py`.

The external Tm and ΔG
datasets are likewise untracked; `data/external/MANIFEST.tsv` holds their
provenance and checksums, and `scripts/fetch_external_data.py --verify` checks
a local copy against them.

## Still open

- The revision analyses are not registered in
  `reproduce/manuscript_results.yaml`, so `--check-only` does not cover them.
- Supplementary figure and table numbering, and the page and line numbers of
  the changes, are not settled.
- The abstract and the significance statement have not been re-read against the
  limitation that separates statistical significance from practical usefulness.
