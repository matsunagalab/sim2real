# E5: general-protein data at matched label counts (frozen encoder)

Nanobody Tm test MAE on the 396-sequence evaluation split. ΔMAE is against the
Tm-only baseline of the same protocol. Negative is better.

| condition | protocol | n per model | MAE (°C) | 95% CI | ΔMAE (°C) | 95% CI | |
|---|---|---:|---:|---|---:|---|---|
| Tm-only (Fig. 2 protocol) | fig2 | — | 7.274 | [6.742, 7.805] | — | — | baseline |
| Heterogeneous nanobody MD panel | fig2 | 20 | 7.343 | [6.817, 7.880] | +0.069 | [-0.062, +0.206] | ns |
| Heterogeneous nanobody MD panel | fig2 | 80 | 7.243 | [6.719, 7.781] | -0.031 | [-0.102, +0.048] | ns |
| Heterogeneous nanobody MD panel | fig2 | 160 | 7.215 | [6.693, 7.742] | -0.059 | [-0.135, +0.017] | ns |
| Heterogeneous nanobody MD panel | fig2 | 320 | 7.184 | [6.667, 7.711] | -0.090 | [-0.179, +0.012] | ns |
| FEP (Fig. 3 protocol) | fig3 | 640 | 7.027 | [6.508, 7.546] | -0.245 | [-0.450, -0.036] | better than Tm-only |
| Tm-only (Fig. 3 protocol) | fig3 | — | 7.272 | [6.744, 7.806] | — | — | baseline |
| General-protein Tm only (zero-shot) | fig2 | 320 | 8.243 | [7.678, 8.818] | +0.969 | [+0.520, +1.418] | worse than Tm-only |
| General-protein Tm only (zero-shot) | fig2 | 10,000 | 8.311 | [7.755, 8.883] | +1.037 | [+0.568, +1.490] | worse than Tm-only |
| General-protein Tm as auxiliary | fig2 | 20 | 7.366 | [6.835, 7.897] | +0.092 | [-0.013, +0.202] | ns |
| General-protein Tm as auxiliary | fig2 | 80 | 7.308 | [6.778, 7.850] | +0.034 | [-0.050, +0.116] | ns |
| General-protein Tm as auxiliary | fig2 | 160 | 7.289 | [6.767, 7.832] | +0.015 | [-0.067, +0.093] | ns |
| General-protein Tm as auxiliary | fig2 | 320 | 7.310 | [6.791, 7.845] | +0.036 | [-0.070, +0.181] | ns |
| General-protein Tm as auxiliary | fig2 | 640 | 7.248 | [6.728, 7.769] | -0.026 | [-0.120, +0.069] | ns |
| General-protein Tm as auxiliary | fig2 | 2,000 | 7.274 | [6.741, 7.816] | -0.001 | [-0.130, +0.129] | ns |
| General-protein Tm as auxiliary | fig2 | 10,000 | 7.326 | [6.797, 7.865] | +0.052 | [-0.132, +0.236] | ns |
| MegaScale ΔG as auxiliary | fig2 | 20 | 7.312 | [6.785, 7.848] | +0.038 | [-0.058, +0.143] | ns |
| MegaScale ΔG as auxiliary | fig2 | 80 | 7.241 | [6.715, 7.770] | -0.034 | [-0.125, +0.042] | ns |
| MegaScale ΔG as auxiliary | fig2 | 160 | 7.262 | [6.732, 7.799] | -0.012 | [-0.074, +0.051] | ns |
| MegaScale ΔG as auxiliary | fig2 | 320 | 7.277 | [6.759, 7.812] | +0.003 | [-0.088, +0.106] | ns |
| MegaScale ΔG as auxiliary | fig2 | 640 | 7.251 | [6.717, 7.783] | -0.023 | [-0.107, +0.058] | ns |
| MegaScale ΔG as auxiliary | fig2 | 2,000 | 7.213 | [6.704, 7.744] | -0.061 | [-0.162, +0.045] | ns |
| MegaScale ΔG as auxiliary | fig2 | 10,000 | 7.349 | [6.833, 7.876] | +0.074 | [-0.128, +0.290] | ns |

## Zero-shot detail (pattern 1)

| n | raw MAE | shift from 57 train labels | oracle shift | shift (°C) | in-domain Meltome MAE | SD of predictions |
|---:|---:|---:|---:|---:|---:|---:|
| 320 | 15.108 | 8.243 | 8.245 | +14.21 | 6.698 | 0.854 |
| 10,000 | 12.093 | 8.311 | 8.313 | +10.55 | 5.420 | 0.767 |

The oracle column shifts by the test mean and is an upper bound on what any
mean correction could buy; it is not a usable predictor. The in-domain column is
measured on the half of data (i)'s held-out split that checkpoint selection never saw.

Reference: returning the constant 66.93 °C (the mean of the 57 training
labels) for every sequence scores MAE 8.253 °C [7.702, 8.822]. Both zero-shot rows sit on
that line, and their predictions vary by under 0.9 °C across the 396 test sequences
(test Tm SD is 10.01 °C). The transfer therefore carries the population mean and
nothing sequence-specific: more general-protein data lowered the in-domain error
(6.70 to 5.42 °C) without improving the nanobody prediction at all.

## How to read the intervals

Fig. 2-protocol conditions have 8 subset replicates, so their intervals resample
subsets and test proteins. FEP is one 24-model ensemble, so its interval resamples
test proteins only, paired against its own baseline. The two-way interval is wider
because it also carries replicate variance; the two are not interchangeable. Both
baselines agree to 0.0019 °C, which is what lets one figure carry both.

## Limitations

- Multitask conditions stop at n = 10,000 (decision of 2026-11-08). The full pools
  are 22,218 Meltome and 389,068 MegaScale sequences; the measured estimate in
  results/rev_e5_cost_estimate/ puts 24 fits at those sizes at 7–33 and 114–557
  GPU-hours, so neither was run. Nothing here says what the full pools would give.
- Hyperparameters are SHARED_HP[frozen] for every E5 condition, not re-searched
  per condition, so a condition that would profit from different regularisation is
  not shown at its best.
- Meltome Atlas Tm comes from thermal proteome profiling in lysates and cells, not
  from purified protein, and its distribution sits ≈17 °C below the nanobodies'.
- Data (i) rows are measurements, not sequences: 22,218 rows cover 18,199 distinct sequences (18.1% repeats, within-sequence Tm SD median 2.401 °C). The repeats carry
  conflicting labels, so the auxiliary task is noisier than its row count suggests,
  and n counts labels rather than distinct sequences. The pools are used as built;
  a deduplicated sensitivity run has not been done.
- Frozen encoder only (REVISE.md). A fine-tuned encoder might transfer differently.

## Provenance

- **git_commit**: d45c086
- **encoder_mode**: frozen
- **protocol**: Fig. 2 data-design protocol; hp from run_design_comparison.SHARED_HP
- **hyperparameters**: MODEL_ARCH=shared, DDG_HEAD_MODE=separate, LEARNING_RATE=0.001, WEIGHT_DECAY=0.02, DROPOUT_RATE=0.05
- **replicates**: 8 nested-prefix subsets × 3 model seeds = 24 fits per point
- **bootstrap**: 10,000 resamples, seeded, percentile CI (2.5, 97.5)
- **evaluation_split**: data/nbbench/test.csv, 396 sequences
- **tm_splits**: the manuscript's tracked splits, unmodified: train 57 (sha256 89bee7aa23e8dce5), val 114 (sha256 94898ee2c88da220), test 396 (sha256 7cdf6ef0bb12b05d); no E4 resplit is used, and the 8 subsets per point are auxiliary-label draws, not nanobody splits
- **tmonly_gap_c**: 0.0019
- **label_pools**: data/source_labels/rev_e5/megascale_single.csv (389,068 rows), data/source_labels/rev_e5/meltome_mixed_train.csv (22,218 rows)
- **max_length**: 1024 for Meltome conditions, 160 for MegaScale and all tracked results
- **cost_estimate**: results/rev_e5_cost_estimate/
- **meltome_repeated_sequences**: 22,218 rows cover 18,199 distinct sequences (18.1% repeats, within-sequence Tm SD median 2.401 °C)
