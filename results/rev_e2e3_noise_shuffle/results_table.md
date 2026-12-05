# E2 / E3 results, frozen encoder, n = 320 per structure

Every condition is the Fig. 3 FEP run with only the label column changed:
same hyperparameters, same 24-model ensemble, same variant set. σ = 0 is the
tracked results/fig3_FEP_frozen. Noise and shuffle rows pool 3 seeds; the
individual seed MAEs are in the last column.

The control row is results/rev_e3_tmonly_fephp_frozen: Tm-only, no auxiliary task,
retrained under FEP's hyperparameters. It is a control for the settings
difference between the two arms, and does NOT replace the manuscript
baseline results/n24_tm_frozen_shared, which every ΔMAE column is still measured
against.

| condition | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | | per-seed MAE |
|---|---:|---|---:|---|---|---|
| Tm-only (baseline) | 7.272 | [6.744, 7.806] | — | — | reference | — |
| Tm-only at FEP's hyperparameters (control) | 7.280 | [6.750, 7.816] | +0.008 | [-0.015, +0.031] | ns | — |
| σ = 0 (FEP, tracked) | 7.027 | [6.508, 7.546] | -0.245 | [-0.450, -0.036] | helps | 7.027 |
| σ = 1 | 7.036 | [6.522, 7.551] | -0.237 | [-0.420, -0.048] | helps | 7.022; 7.019; 7.065 |
| σ = 2 | 7.010 | [6.500, 7.521] | -0.263 | [-0.446, -0.077] | helps | 6.980; 6.986; 7.063 |
| σ = 3 | 7.069 | [6.552, 7.588] | -0.204 | [-0.380, -0.025] | helps | 7.061; 7.103; 7.042 |
| σ = 5 | 7.076 | [6.565, 7.593] | -0.196 | [-0.328, -0.062] | helps | 7.027; 7.082; 7.119 |
| σ = 10 | 7.141 | [6.623, 7.668] | -0.132 | [-0.248, -0.015] | helps | 7.206; 7.091; 7.124 |
| shuffled | 7.228 | [6.708, 7.757] | -0.044 | [-0.119, +0.032] | ns | 7.209; 7.244; 7.231 |

## Decomposition of the FEP gain (paired, each step against the previous)

Settings, then the presence of any auxiliary task, then what the labels say.
The steps sum to the total by construction. This decomposition is a control:
no setting was reselected on the strength of it.

| step | ΔMAE (°C) | 95% CI | |
|---|---:|---|---|
| settings (Tm-only at FEP's hyperparameters − Tm-only) | +0.008 | [-0.015, +0.031] | ns |
| auxiliary task present (shuffled labels − Tm-only at FEP's HP) | -0.051 | [-0.112, +0.010] | ns |
| label content (FEP − shuffled labels) | -0.201 | [-0.421, +0.018] | ns |
| total (FEP − Tm-only) | -0.245 | [-0.450, -0.036] | helps |

## E3: FEP against its own shuffled labels (paired)

| shuffle seed | ΔMAE (FEP − shuffled) | 95% CI | |
|---|---:|---|---|
| 1 | -0.182 | [-0.381, +0.018] | ns |
| 2 | -0.217 | [-0.452, +0.018] | ns |
| 3 | -0.204 | [-0.430, +0.020] | ns |
| pooled | -0.201 | [-0.421, +0.018] | ns |

## Provenance

- **experiments**: E2 (reviewer 1 (iv) item 3) and E3 (reviewer 1 (vi), reviewer 2 item 3)
- **git_commit**: f6f2be6
- **encoder**: frozen
- **n_per_structure**: 320
- **ensemble**: 24 models
- **hyperparameters**: FEP selected values, fixed across every condition {"learning_rate": 0.001, "encoder_lr": 0.0001, "weight_decay": 0.02, "dropout_rate": 0.05, "model_arch": "shared", "ddg_head_mode": "separate", "num_train_epochs": 400, "batch_size": 16, "early_stopping_patience": 15, "mtl_weight_mode": "uncertainty"}
- **sigma_levels**: [1, 2, 3, 5, 10, '0 = tracked results/fig3_FEP_frozen']
- **settings_control**: results/rev_e3_tmonly_fephp_frozen: Tm-only, no auxiliary task, under FEP's hyperparameters; a control for the settings difference between the arms, not a replacement for results/n24_tm_frozen_shared
- **replicates**: 3 noise seeds per sigma, 3 shuffle seeds
- **noise_application**: N(0, sigma) on the raw ddG in kcal/mol, transform re-fit on the full 435/409 rows, then subset to the Fig. 3 421/389 variants
- **shuffle**: sequence-label pairing permuted within each structure; distribution preserved
- **bootstrap**: 10000 resamples, percentiles 2.5/97.5, seed 42, paired
- **evaluation_split**: data/nbbench/test.csv, 396 held-out examples
- **label_tables**: data/source_labels/rev_e2e3/, registered in MANIFEST_rev.tsv
