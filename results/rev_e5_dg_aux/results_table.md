# E5 data (ii): absolute folding free energy (dG) as the auxiliary task

Frozen encoder, Fig. 2 protocol (8 subsets x 3 seeds, `SHARED_HP`, MAX_LENGTH 160). ΔMAE is against the Fig. 2-protocol Tm-only baseline (7.274 °C); intervals are the Fig. 2 two-way bootstrap.

| n per model | MAE (°C) | ΔMAE vs Tm-only [95% CI] | verdict | published ddG label, ΔMAE [95% CI] |
|---:|---:|---|---|---|
| 20 | 7.344 | +0.070 [-0.090, +0.233] | ns | +0.038 [-0.058, +0.143] |
| 80 | 7.294 | +0.020 [-0.076, +0.116] | ns | -0.034 [-0.125, +0.042] |
| 160 | 7.304 | +0.030 [-0.068, +0.132] | ns | -0.012 [-0.074, +0.051] |
| 320 | 7.231 | -0.043 [-0.153, +0.070] | ns | +0.003 [-0.088, +0.106] |
| 640 | 7.176 | -0.099 [-0.213, +0.016] | ns | -0.023 [-0.107, +0.058] |
| 2,000 | 7.159 | -0.116 [-0.287, +0.050] | ns | -0.061 [-0.162, +0.045] |
| 10,000 | 7.592 | +0.318 [+0.009, +0.656] | worse than Tm-only | +0.074 [-0.128, +0.290] |

## Why this condition exists

The published data (ii) condition labels each variant with `ddG_ML`, the stability change relative to its PARENT domain. Subsets are drawn uniformly from 389,068 mutations over 412 wild types, so a subset of 320 covers about 220 parents at roughly 1.4 mutations each: the within-parent contrast a relative label encodes is absent, and the input does not identify the parent. `dG_ML` is the same measurement stated absolutely -- the variant's own folding free energy -- which is well posed under uniform sampling and matches the shape of the Tm task. The two pools are the same rows in the same order; only the label column differs.

## Limitations

- Frozen encoder only, as for every other E5 condition.
- Hyperparameters are `SHARED_HP`, not re-searched for this label.
- dG_ML is bounded by the assay at -1 and 5 kcal/mol; fewer than 0.002% of rows sit at either bound.
- This does not test concentrating mutations on a few parents, which is how the FEP condition is built; it changes the label, not the sampling.
