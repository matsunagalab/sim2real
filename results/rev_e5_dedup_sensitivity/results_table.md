# E5 sensitivity check: deduplicated data (i) (frozen encoder)

Pattern (2), general-protein Tm as an auxiliary task, run over the published
pool (22,218 measurements) and over the deduplicated pool (18,199 distinct
sequences, repeats averaged). Everything else is identical. Nanobody Tm test MAE
on the 396-sequence evaluation split; ΔMAE is against the Fig. 2 Tm-only
baseline of 7.274 °C. Negative is better.

| pool | n per model | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | |
|---|---:|---:|---|---:|---|---|
| Published pool (22,218 measurements) | 20 | 7.366 | [6.832, 7.900] | +0.092 | [-0.012, +0.200] | ns |
| Published pool (22,218 measurements) | 80 | 7.308 | [6.776, 7.841] | +0.034 | [-0.049, +0.112] | ns |
| Published pool (22,218 measurements) | 160 | 7.289 | [6.755, 7.814] | +0.015 | [-0.065, +0.095] | ns |
| Published pool (22,218 measurements) | 320 | 7.310 | [6.787, 7.852] | +0.036 | [-0.073, +0.178] | ns |
| Published pool (22,218 measurements) | 640 | 7.248 | [6.728, 7.782] | -0.026 | [-0.121, +0.068] | ns |
| Published pool (22,218 measurements) | 2,000 | 7.274 | [6.756, 7.806] | -0.001 | [-0.123, +0.127] | ns |
| Published pool (22,218 measurements) | 10,000 | 7.326 | [6.780, 7.876] | +0.052 | [-0.131, +0.237] | ns |
| Deduplicated pool (18,199 sequences) | 20 | 7.340 | [6.806, 7.886] | +0.066 | [-0.028, +0.165] | ns |
| Deduplicated pool (18,199 sequences) | 80 | 7.343 | [6.825, 7.875] | +0.069 | [-0.011, +0.139] | ns |
| Deduplicated pool (18,199 sequences) | 160 | 7.284 | [6.759, 7.824] | +0.010 | [-0.070, +0.088] | ns |
| Deduplicated pool (18,199 sequences) | 320 | 7.276 | [6.739, 7.815] | +0.002 | [-0.096, +0.108] | ns |
| Deduplicated pool (18,199 sequences) | 640 | 7.252 | [6.729, 7.792] | -0.022 | [-0.117, +0.077] | ns |
| Deduplicated pool (18,199 sequences) | 2,000 | 7.254 | [6.722, 7.794] | -0.020 | [-0.136, +0.101] | ns |
| Deduplicated pool (18,199 sequences) | 10,000 | 7.385 | [6.851, 7.946] | +0.111 | [-0.101, +0.331] | ns |

## Deduplicated minus published, at each label count

The sensitivity answer. The protein indices are shared between the two arms,
so this interval carries replicate variance but not between-protein variance.

| n per model | ΔMAE (°C) | 95% CI | |
|---:|---:|---|---|
| 20 | -0.026 | [-0.086, +0.035] | ns |
| 80 | +0.035 | [-0.023, +0.102] | ns |
| 160 | -0.005 | [-0.064, +0.053] | ns |
| 320 | -0.033 | [-0.143, +0.057] | ns |
| 640 | +0.004 | [-0.041, +0.053] | ns |
| 2,000 | -0.020 | [-0.066, +0.026] | ns |
| 10,000 | +0.059 | [-0.041, +0.158] | ns |

## What this settles

- **Deduplication changes nothing that matters.** No label count separates the
  two pools (every interval in the second table includes zero), and the
  deduplicated arm stays indistinguishable from Tm-only at every n, exactly as
  the published pool did. The largest shift is +0.059 °C at n = 10,000.
- E5's caveat can therefore be stated as checked: the repeated measurements are
  real label noise, but removing them does not recover an effect, so the
  conclusion that general-protein data does not move nanobody Tm prediction does
  not rest on that noise.
- This is a check on data (i)'s duplicates only. Pattern (1) (zero-shot) and
  pattern (3) (MegaScale ΔG) are unchanged and were not rerun; MegaScale's pool
  has its own duplicate accounting in results/rev_e5_general_protein/summary.json.

## Limitations

- Duplicates are collapsed by averaging, which is the mean of the measurements
  rather than a purified-protein Tm; the atlas disagreements themselves are not
  resolved, only pooled.
- The ceiling stays n = 10,000 (decision of 2026-11-08). The deduplicated pool
  holds 18,199 sequences, so the full pool was not run here either.
- Hyperparameters are SHARED_HP[frozen] for both arms, not re-searched.
- Frozen encoder only (REVISE.md).

## Provenance

- **git_commit**: f6f2be6
- **encoder_mode**: frozen
- **protocol**: Fig. 2 data-design protocol, both arms; hp from run_design_comparison.SHARED_HP
- **hyperparameters**: MODEL_ARCH=shared, DDG_HEAD_MODE=separate, LEARNING_RATE=0.001, WEIGHT_DECAY=0.02, DROPOUT_RATE=0.05
- **replicates**: 8 nested-prefix subsets × 3 model seeds = 24 fits per point
- **bootstrap**: 10,000 resamples, seeded, percentile CI (2.5, 97.5)
- **evaluation_split**: data/nbbench/test.csv, 396 sequences
- **tm_splits**: the manuscript's tracked splits, unmodified: train 57 (sha256 89bee7aa23e8dce5), val 114 (sha256 94898ee2c88da220), test 396 (sha256 7cdf6ef0bb12b05d)
- **max_length**: 1024 for both arms
- **label_scaler**: the original training-side scaler is reused, not refit, so singleton sequences keep bit-identical labels and the only change in the run is the collapsed duplicates
- **published_run**: results/rev_e5_general_protein/ (plot/rev_e5_general_protein.py)
- **builder**: scripts/build_rev_e5_dedup_labels.py
- **pools**: meltome_mixed_train.csv (22,218 rows, sha256 bb5d51ae27e9830b) vs meltome_mixed_train_dedup.csv (18,199 rows, sha256 6d70201d32f4a8bc)
