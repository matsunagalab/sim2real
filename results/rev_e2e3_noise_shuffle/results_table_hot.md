# E2 / E3 results, fine-tuned (hot) encoder, n = 320 per structure

Every condition is the Fig. 3 FEP run with only the label column changed:
same hyperparameters, same 24-model ensemble, same variant set. σ = 0 is the
tracked results/fig3_FEP_hot. Noise and shuffle rows pool 3 seeds; the
individual seed MAEs are in the last column.

The control row is results/rev_e3_tmonly_fephp_hot: Tm-only, no auxiliary task,
retrained under FEP's hyperparameters. It is a control for the settings
difference between the two arms, and does NOT replace the manuscript
baseline results/n24_tm_hot_shared, which every ΔMAE column is still measured
against.

| condition | MAE (°C) | 95% CI | ΔMAE vs Tm-only | 95% CI | | per-seed MAE |
|---|---:|---|---:|---|---|---|
| Tm-only (baseline) | 6.718 | [6.223, 7.227] | — | — | reference | — |
| Tm-only at FEP's hyperparameters (control) | 6.700 | [6.190, 7.214] | -0.018 | [-0.103, +0.065] | ns | — |
| σ = 0 (FEP, tracked) | 6.350 | [5.851, 6.861] | -0.368 | [-0.498, -0.235] | helps | 6.350 |
| σ = 1 | 6.271 | [5.784, 6.774] | -0.447 | [-0.581, -0.313] | helps | 6.247; 6.297; 6.270 |
| σ = 2 | 6.356 | [5.868, 6.861] | -0.362 | [-0.488, -0.235] | helps | 6.371; 6.360; 6.338 |
| σ = 3 | 6.421 | [5.927, 6.925] | -0.298 | [-0.412, -0.185] | helps | 6.458; 6.398; 6.407 |
| σ = 5 | 6.365 | [5.875, 6.866] | -0.354 | [-0.467, -0.240] | helps | 6.290; 6.355; 6.450 |
| σ = 10 | 6.495 | [5.995, 7.003] | -0.223 | [-0.331, -0.117] | helps | 6.469; 6.463; 6.553 |
| shuffled | 6.496 | [5.999, 6.999] | -0.222 | [-0.322, -0.122] | helps | 6.495; 6.542; 6.451 |

## Decomposition of the FEP gain (paired, each step against the previous)

Settings, then the presence of any auxiliary task, then what the labels say.
The steps sum to the total by construction. This decomposition is a control:
no setting was reselected on the strength of it.

| step | ΔMAE (°C) | 95% CI | |
|---|---:|---|---|
| settings (Tm-only at FEP's hyperparameters − Tm-only) | -0.018 | [-0.103, +0.065] | ns |
| auxiliary task present (shuffled labels − Tm-only at FEP's HP) | -0.204 | [-0.306, -0.103] | helps |
| label content (FEP − shuffled labels) | -0.146 | [-0.265, -0.026] | helps |
| total (FEP − Tm-only) | -0.368 | [-0.498, -0.235] | helps |

## E3: FEP against its own shuffled labels (paired)

| shuffle seed | ΔMAE (FEP − shuffled) | 95% CI | |
|---|---:|---|---|
| 1 | -0.145 | [-0.268, -0.023] | FEP better |
| 2 | -0.192 | [-0.322, -0.062] | FEP better |
| 3 | -0.101 | [-0.222, +0.019] | ns |
| pooled | -0.146 | [-0.265, -0.026] | FEP better |

## Provenance

- **experiments**: E2 (reviewer 1 (iv) item 3) and E3 (reviewer 1 (vi), reviewer 2 item 3)
- **git_commit**: f6f2be6
- **encoder**: hot
- **n_per_structure**: 320
- **ensemble**: 24 models
- **hyperparameters**: FEP selected values, fixed across every condition {"learning_rate": 0.0003, "encoder_lr": 3e-05, "weight_decay": 0.1, "dropout_rate": 0.15, "model_arch": "shared", "ddg_head_mode": "separate", "num_train_epochs": 400, "batch_size": 16, "early_stopping_patience": 15, "mtl_weight_mode": "uncertainty"}
- **sigma_levels**: [1, 2, 3, 5, 10, '0 = tracked results/fig3_FEP_hot']
- **settings_control**: results/rev_e3_tmonly_fephp_hot: Tm-only, no auxiliary task, under FEP's hyperparameters; a control for the settings difference between the arms, not a replacement for results/n24_tm_hot_shared
- **replicates**: 3 noise seeds per sigma, 3 shuffle seeds
- **noise_application**: N(0, sigma) on the raw ddG in kcal/mol, transform re-fit on the full 435/409 rows, then subset to the Fig. 3 421/389 variants
- **shuffle**: sequence-label pairing permuted within each structure; distribution preserved
- **bootstrap**: 10000 resamples, percentiles 2.5/97.5, seed 42, paired
- **evaluation_split**: data/nbbench/test.csv, 396 held-out examples
- **label_tables**: data/source_labels/rev_e2e3/, registered in MANIFEST_rev.tsv
