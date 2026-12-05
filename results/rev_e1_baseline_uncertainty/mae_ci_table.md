# E1: Tm-only baseline uncertainty, all conditions

Absolute MAE with its own 95% CI, and the paired ΔMAE vs the Tm-only
baseline of the same encoder regime. Both intervals are 10,000-resample
bootstraps at the 2.5/97.5 percentiles. The absolute interval resamples
test proteins (and, for Fig. 2, subset draws as well); the paired interval
applies the same protein indices to both arms, so the between-protein
variance the two conditions share cancels. The absolute interval is about
1.05 °C wide for every condition including the baseline, which is why the
paired contrast is the test the comparison rests on.

No training was run: these are the per-sequence absolute errors already
stored in the tracked result files.

## Fig. 3

| encoder | condition | n | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | |
|---|---|---:|---:|---|---:|---|---|
| frozen | Tm-only (baseline) |  | 7.272 | [6.744, 7.806] | — | — | reference |
| frozen | FEP ΔΔG | 320 | 7.027 | [6.519, 7.551] | -0.245 | [-0.450, -0.036] | helps |
| frozen | MD native-contact Q | 320 | 7.161 | [6.649, 7.683] | -0.111 | [-0.259, +0.036] | ns |
| frozen | Rosetta ΔΔG | 320 | 7.226 | [6.701, 7.763] | -0.046 | [-0.199, +0.109] | ns |
| frozen | FoldX ΔΔG | 320 | 7.091 | [6.580, 7.618] | -0.181 | [-0.298, -0.065] | helps |
| frozen | Rosetta ΔΔG (ESM variants) | 320 | 7.328 | [6.798, 7.866] | +0.056 | [-0.113, +0.227] | ns |
| frozen | Rosetta ΔΔG (random variants) | 320 | 7.246 | [6.733, 7.786] | -0.026 | [-0.175, +0.127] | ns |
| hot | Tm-only (baseline) |  | 6.718 | [6.223, 7.227] | — | — | reference |
| hot | FEP ΔΔG | 320 | 6.350 | [5.851, 6.868] | -0.368 | [-0.498, -0.235] | helps |
| hot | MD native-contact Q | 320 | 6.728 | [6.218, 7.259] | +0.010 | [-0.124, +0.147] | ns |
| hot | Rosetta ΔΔG | 320 | 6.756 | [6.243, 7.283] | +0.037 | [-0.148, +0.227] | ns |
| hot | FoldX ΔΔG | 320 | 6.598 | [6.096, 7.130] | -0.120 | [-0.356, +0.130] | ns |
| hot | Rosetta ΔΔG (ESM variants) | 320 | 6.603 | [6.070, 7.131] | -0.116 | [-0.347, +0.128] | ns |
| hot | Rosetta ΔΔG (random variants) | 320 | 6.557 | [6.039, 7.081] | -0.162 | [-0.291, -0.033] | helps |

## Fig. 2

| encoder | condition | n | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | |
|---|---|---:|---:|---|---:|---|---|
| frozen | Tm-only (baseline) |  | 7.274 | [6.742, 7.805] | — | — | reference |
| frozen | Single mutation scan | 20 | 7.325 | [6.811, 7.867] | +0.051 | [-0.094, +0.209] | ns |
| frozen | Single mutation scan | 80 | 7.237 | [6.715, 7.765] | -0.037 | [-0.105, +0.034] | ns |
| frozen | Single mutation scan | 160 | 7.222 | [6.703, 7.746] | -0.052 | [-0.122, +0.023] | ns |
| frozen | Single mutation scan | 320 | 7.283 | [6.767, 7.810] | +0.009 | [-0.113, +0.138] | ns |
| frozen | Heterogeneous nanobody MD panel | 20 | 7.343 | [6.824, 7.886] | +0.069 | [-0.063, +0.206] | ns |
| frozen | Heterogeneous nanobody MD panel | 80 | 7.243 | [6.711, 7.774] | -0.031 | [-0.104, +0.048] | ns |
| frozen | Heterogeneous nanobody MD panel | 160 | 7.215 | [6.695, 7.733] | -0.059 | [-0.136, +0.016] | ns |
| frozen | Heterogeneous nanobody MD panel | 320 | 7.184 | [6.669, 7.704] | -0.090 | [-0.182, +0.015] | ns |
| hot | Tm-only (baseline) |  | 7.066 | [6.548, 7.594] | — | — | reference |
| hot | Single mutation scan | 20 | 7.152 | [6.640, 7.686] | +0.085 | [-0.092, +0.284] | ns |
| hot | Single mutation scan | 80 | 7.051 | [6.533, 7.556] | -0.016 | [-0.187, +0.175] | ns |
| hot | Single mutation scan | 160 | 6.919 | [6.404, 7.437] | -0.147 | [-0.321, +0.040] | ns |
| hot | Single mutation scan | 320 | 7.075 | [6.562, 7.593] | +0.009 | [-0.206, +0.232] | ns |
| hot | Heterogeneous nanobody MD panel | 20 | 7.155 | [6.641, 7.696] | +0.089 | [-0.095, +0.282] | ns |
| hot | Heterogeneous nanobody MD panel | 80 | 7.087 | [6.568, 7.599] | +0.021 | [-0.158, +0.213] | ns |
| hot | Heterogeneous nanobody MD panel | 160 | 6.946 | [6.424, 7.468] | -0.121 | [-0.337, +0.090] | ns |
| hot | Heterogeneous nanobody MD panel | 320 | 6.763 | [6.262, 7.284] | -0.303 | [-0.560, -0.066] | helps |

## Provenance

- **experiment**: E1 (reviewer 1 (iv), second item): baseline uncertainty
- **git_commit**: f6f2be6
- **training_run**: none; re-reads tracked per-sequence absolute errors
- **bootstrap**: 10000 resamples, percentiles 2.5/97.5
- **seeds**: {'fig3_abs': 42, 'fig3_paired': 42, 'fig2_abs': 3000, 'fig2_paired': 1000, 'fig2_rep_paired': 2000, 'fig2_baseline_abs': 7000}
- **fig3_inputs**: ['results/n24_tm_frozen_shared/scaling.json', 'results/n24_tm_hot_shared/scaling.json', 'results/fig3_FEP_frozen/scaling.json', 'results/fig3_FEP_hot/scaling.json', 'results/fig3_MD_frozen/scaling.json', 'results/fig3_MD_hot/scaling.json', 'results/fig3_ROS_frozen/scaling.json', 'results/fig3_ROS_hot/scaling.json', 'results/fig3_FOLDX_frozen/scaling.json', 'results/fig3_FOLDX_hot/scaling.json', 'results/fig3_ROSESM_frozen/scaling.json', 'results/fig3_ROSESM_hot/scaling.json', 'results/fig3_ROSRND_frozen/scaling.json', 'results/fig3_ROSRND_hot/scaling.json']
- **fig2_inputs**: ['results/design_tmonly_frozen/design.json', 'results/design_tmonly_hot/design.json', 'results/design_aligned_scan_pool_frozen/design.json', 'results/design_aligned_scan_pool_hot/design.json', 'results/design_aligned_hetero_frozen/design.json', 'results/design_aligned_hetero_hot/design.json']
- **fig2_pool_check**: pool_dir absent from design_aligned_hetero_frozen, design_aligned_hetero_hot, design_aligned_scan_pool_frozen, design_aligned_scan_pool_hot, design_tmonly_frozen, design_tmonly_hot (predates recording); identified by aligned pool row counts 421+389 and 763
- **evaluation_split**: data/nbbench/test.csv, 396 held-out examples
- **encoder_regimes**: frozen and fine-tuned reported separately
