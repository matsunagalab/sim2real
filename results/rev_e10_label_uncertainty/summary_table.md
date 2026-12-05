# E10 FEP ΔΔG computational error (provisional)

Fig. 3 subsets (1MEL 421, 4IDL 389). h_fold = |ΔG_fwd + ΔG_bwd| of the folded-state transformation, a lower bound on the ΔΔG error: the unfolded tripeptide reference leg is not included (its raw output exists for only 25 (WT, mutant) pairs, and it is not imputed).

| structure | quantity | label_sd | n | median | q25 | q75 | p90 | max | frac_lt_1 | frac_lt_2 | frac_gt_5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1MEL | h_fold (kcal/mol) | 4.423 | 419 | 1.01 | 0.355 | 2.325 | 5.131 | 13.994 | 0.496 | 0.704 | 0.11 |
| 1MEL | h_fold / label SD | 4.423 | 419 | 0.228 | 0.08 | 0.526 | 1.16 | 3.164 | 0.874 | 0.955 | 0.0 |
| 4IDL | h_fold (kcal/mol) | 4.431 | 387 | 0.978 | 0.396 | 2.505 | 5.797 | 27.682 | 0.514 | 0.687 | 0.119 |
| 4IDL | h_fold / label SD | 4.431 | 387 | 0.221 | 0.089 | 0.565 | 1.308 | 6.247 | 0.866 | 0.951 | 0.003 |

E2 noise levels in label-SD units: σ=1 → 0.23, σ=2 → 0.45, σ=3 → 0.68, σ=5 → 1.13, σ=10 → 2.26

Spearman(|ΔΔG|, h_fold) = 0.389 (p = 1.5e-30).

Fig. 3 mutations without raw FEP output (excluded): 4 — 1MEL F36A (odas:1mel); 1MEL S99I (kazu:1mel_ile); 4IDL L4A (yasu:4idl); 4IDL T52I (kazu:4idl_ile)

Not included: Rosetta (per-iteration output of the label run not located; a rerun is not used as a substitute), FoldX (one BuildModel run per mutation), MD Q (block-averaged SE in results/rev_e10_q_uncertainty/).
