# E5 (auxiliary-task conditions only, n = 320 and 10,000; frozen)

Tm-only (Fig. 2 protocol): 7.274 °C [6.742, 7.805]

| n | auxiliary data | MAE (°C) | ΔMAE vs Tm-only [95% CI] | |
|---:|---|---:|---|---|
| 320 | General-protein Tm (Meltome Atlas) | 7.310 | +0.036 [-0.070, +0.181] | ns |
| 320 | Mutational dG (MegaScale) | 7.277 | +0.003 [-0.088, +0.106] | ns |
| 10,000 | General-protein Tm (Meltome Atlas) | 7.326 | +0.052 [-0.132, +0.236] | ns |
| 10,000 | Mutational dG (MegaScale) | 7.349 | +0.074 [-0.128, +0.290] | ns |

Same numbers as results/rev_e5_general_protein/results_table.csv (asserted). Two-way bootstrap, 10,000 resamples. git 9a826b3.
