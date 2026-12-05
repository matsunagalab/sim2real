# E4: resplit robustness, frozen encoder, n = 320 per structure

Each resplit redraws 57 training + 114 selection sequences from the same 171
(`data/nbbench/train.csv` + `val.csv`); the 396-example test split is fixed.
Both arms of a resplit see exactly the same split, so only the within-split
ΔMAE is a label effect.

**The absolute MAEs of a resplit are not comparable with the manuscript's.**
Each resplit trains on a different 57 sequences, so its Tm-only MAE moves for
that reason alone. Only the ΔMAE column compares across rows.

| split | Tm-only MAE (°C) | 95% CI | FEP MAE (°C) | 95% CI | ΔMAE | 95% CI | |
|---|---:|---|---:|---|---:|---|---|
| original (manuscript) | 7.272 | [6.744, 7.806] | 7.027 | [6.508, 7.546] | -0.245 | [-0.450, -0.036] | FEP better |
| resplit 1 | 6.763 | [6.237, 7.287] | 6.726 | [6.207, 7.242] | -0.037 | [-0.167, +0.092] | ns |
| resplit 2 | 6.600 | [6.096, 7.126] | 6.363 | [5.878, 6.855] | -0.237 | [-0.405, -0.068] | FEP better |
| resplit 3 | 6.952 | [6.440, 7.479] | 6.638 | [6.153, 7.142] | -0.313 | [-0.453, -0.174] | FEP better |
| 3 resplits pooled | 6.772 | [6.296, 7.260] | 6.576 | [6.109, 7.053] | -0.196 | [-0.317, -0.075] | FEP better |

## Across the three resplits

- ΔMAE negative in all three: **True**
- point estimates: -0.037, -0.237, -0.313 °C
- mean -0.196 °C, range -0.313 to -0.037 °C
- manuscript split, for reference: -0.245 °C

Three draws is too few to put a confidence interval on the across-split
spread, so the range is reported as a range and nothing is fitted to it.

## Limitation

Hyperparameters are fixed across the resplits (FEP at weight decay 0.02, Tm-only at 0.1, each the
manuscript's selected value for this regime). The only thing a split
changes is which sequences train the model and which select the checkpoint.
E4 therefore answers whether ΔMAE stays negative under other splits, not
whether it stays negative if the hyperparameter search is redone per split.
Redoing the search per split would cost more than three times the GPU time and
would confound the split effect with the search effect.

## Provenance

- **experiment**: E4 (reviewer 2, item 2): robustness to the train/selection split
- **git_commit**: f6f2be6
- **encoder**: frozen
- **n_per_structure**: 320
- **ensemble**: 24 models per condition
- **label_source**: FIG3_FEP (data/source_labels/fig3_matched/FEP_{1mel,4idl}.csv)
- **hyperparameters**: fixed across splits; FEP arm = the Fig. 3 FEP selected values, Tm-only arm = the Fig. 3 baseline's, both for this regime: {"fep": {"learning_rate": 0.001, "encoder_lr": 0.0001, "weight_decay": 0.02, "dropout_rate": 0.05}, "tmonly": {"learning_rate": 0.001, "encoder_lr": 0.0001, "weight_decay": 0.1, "dropout_rate": 0.05}}
- **resplits**: 3 seeds, 57:114 redrawn from the 171 sequences of train.csv + val.csv
- **split_files**: data/nbbench/rev_e4_splits/split{1,2,3}/{train,val}.csv
- **split_generator**: numpy default_rng(seed).permutation, seeds 1-3 (scripts/build_rev_e4_splits.py)
- **test_split**: data/nbbench/test.csv, 396 examples, fixed and not overridable (prepare.py exposes NBBENCH_TRAIN_CSV / NBBENCH_VAL_CSV only)
- **checkpoint_selection**: the 114 selection sequences of that split, Tm task only (--selection-scope tm); no auxiliary holdout is consulted
- **bootstrap**: 10000 resamples, percentiles 2.5/97.5, seed 42, paired
- **harness_note**: the split override applies to prepare.py (Fig. 3 protocol) only; scripts/run_design_comparison.py reads data/nbbench/*.csv directly
- **split_detail**: {"split1": {"shared_with_original_train": 22, "train_label_mean": 66.797, "val_label_mean": 67.259}, "split2": {"shared_with_original_train": 19, "train_label_mean": 67.894, "val_label_mean": 66.711}, "split3": {"shared_with_original_train": 18, "train_label_mean": 67.946, "val_label_mean": 66.685}}
