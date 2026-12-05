# Table R2: what each noise level does to the labels

Label-side statistics only: they describe the label tables, so they are the
same for both encoder regimes.

Correlations are between the trained label column (ddg_scaled01) of the
condition and of the clean FEP labels, over the same Fig. 3 variant set
(421 for 1MEL, 389 for 4IDL), so the Rosetta/FoldX/MD rows are directly
comparable: they say how far a given sigma degrades FEP relative to how
far the other sources already sit from it.

## 1MEL (raw ΔΔG SD = 4.685 kcal/mol over the full table, 421 variants)

| condition | σ in SD | Pearson vs clean FEP | Spearman vs clean FEP |
|---|---:|---:|---:|
| sigma = 1 kcal/mol | 0.21 | 0.948 ± 0.010 | 0.901 |
| sigma = 2 kcal/mol | 0.43 | 0.834 ± 0.024 | 0.767 |
| sigma = 3 kcal/mol | 0.64 | 0.719 ± 0.045 | 0.642 |
| sigma = 5 kcal/mol | 1.07 | 0.551 ± 0.017 | 0.454 |
| sigma = 10 kcal/mol | 2.13 | 0.353 ± 0.025 | 0.304 |
| shuffled (seed 1) | — | 0.014 | 0.037 |
| shuffled (seed 2) | — | 0.025 | 0.022 |
| shuffled (seed 3) | — | 0.057 | 0.072 |
| Rosetta ddG (reference) | — | 0.476 | 0.584 |
| FoldX ddG (reference) | — | 0.482 | 0.556 |
| MD Q ddG (reference) | — | 0.125 | 0.102 |

## 4IDL (raw ΔΔG SD = 4.371 kcal/mol over the full table, 389 variants)

| condition | σ in SD | Pearson vs clean FEP | Spearman vs clean FEP |
|---|---:|---:|---:|
| sigma = 1 kcal/mol | 0.23 | 0.964 ± 0.003 | 0.897 |
| sigma = 2 kcal/mol | 0.46 | 0.877 ± 0.022 | 0.758 |
| sigma = 3 kcal/mol | 0.69 | 0.795 ± 0.018 | 0.649 |
| sigma = 5 kcal/mol | 1.14 | 0.617 ± 0.040 | 0.438 |
| sigma = 10 kcal/mol | 2.29 | 0.359 ± 0.052 | 0.249 |
| shuffled (seed 1) | — | 0.107 | -0.001 |
| shuffled (seed 2) | — | -0.027 | -0.005 |
| shuffled (seed 3) | — | 0.075 | 0.111 |
| Rosetta ddG (reference) | — | 0.449 | 0.557 |
| FoldX ddG (reference) | — | 0.524 | 0.658 |
| MD Q ddG (reference) | — | 0.153 | 0.175 |

