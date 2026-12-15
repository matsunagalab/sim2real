# Sampling uncertainty of the MD contact fractions used as auxiliary labels

The [per-label table](q_errors.csv) covers all 1,573 distinct entries in the MD pools of Fig. 2, including the 810 single mutants also used in Fig. 3. Individual models used subsets of these pools. Q is dimensionless.

## Results

| Pool | Labels | SD across labels | Median block SE (3 ns) | Interquartile range of SE | Median SE / SD |
|---|---:|---:|---:|---:|---:|
| 1MEL | 421 | 0.02878 | 0.00595 | 0.00445–0.00772 | 20.7% |
| 4IDL | 389 | 0.02780 | 0.00617 | 0.00438–0.00883 | 22.2% |
| Heterogeneous | 763 | 0.05549 | 0.00387 | 0.00214–0.00669 | 7.0% |

The ratios compare a median standard error with the sample SD of the observed label values across each pool. They are neither relative errors in individual Q values nor fractions of the variance explained by noise.

### Sensitivity to block duration

| Duration | Blocks per trajectory | 1MEL median SE | 4IDL median SE | Heterogeneous median SE |
|---|---:|---:|---:|---:|
| 1 ns | 30 | 0.00405 | 0.00396 | 0.00266 |
| 3 ns | 10 | 0.00595 | 0.00617 | 0.00387 |
| 5 ns | 6 | 0.00685 | 0.00752 | 0.00448 |
| 10 ns | 3 | 0.00728 | 0.00888 | 0.00504 |

For each trajectory we used all 300 frames, grouped into consecutive, equal, non-overlapping blocks. For B blocks, the diagnostic SE is the sample SD of the B block means (denominator B−1) divided by √B. We used 3 ns (30 frames) as a common reporting duration to retain ten blocks per trajectory. We varied duration from 0.1 to 10 ns using exact divisors of 300 frames. The 0.1 ns estimate treats frames as independent. All estimates for individual labels are in [per_label.csv](per_label.csv). The pool summaries are in [summary.csv](summary.csv) and [block_sensitivity.csv](block_sensitivity.csv).

The medians rose with block duration, particularly for 4IDL. For 4IDL, the last 15 ns had a lower mean Q than the first 15 ns of the analyzed window in 280/389 trajectories. The median paired shift was −0.01230. Such time dependence is possible during high-temperature dynamics. At the longest duration only three blocks remain. A common plateau and independent block means have not been established. These estimates describe fluctuations and drift within one finite trajectory per label. They cannot establish precision across independent simulations, bias relative to experiment, or the effect of MD label noise on transfer. See [Grossfield et al., §7.3.2](https://pmc.ncbi.nlm.nih.gov/articles/PMC6286151/) for the block-length diagnostic.

## Label and trajectory checks

The source is the [Zenodo deposit](https://doi.org/10.5281/zenodo.21637705). We verified SHA-256 for every PDB and DCD used against the deposited MANIFEST.tsv. We matched the Fig. 2 pools by sequence and stored raw Q (absolute tolerance 1e−12) to the aligned hydrophilic-contact tables. For 88 of the 763 heterogeneous labels the sequence alone matched multiple structures. Adding the stored Q identified a unique record for every label. Only that record contributes to each estimate.

We used the parent equilibration coordinates from the companion PDB as the native reference. The analyzed window is [10, 40) ns, sampled every 0.1 ns. The DCD already contains exactly those frames. We used the same backbone selection, residue exclusion, hydrophilic residue set and smooth contact function as the label-generation code. The maximum absolute difference between recalculated and stored Q was 1.20 × 10⁻⁹ or less. We also verified that the Fig. 3 labels equal the corresponding Q values min–max scaled within each scaffold. The maximum absolute discrepancy after applying this scale to the recalculated values was below 6.8 × 10⁻⁹.

## File guide

- q_errors.csv gives the deposited record ID, raw Q (the Fig. 2 label), block estimates at 3, 5 and 10 ns, and the signed difference between the means over [25, 40) and [10, 25) ns. For the scans, Fig3_label and Fig3_SE_3ns use the original scaffold-specific min–max scale, dividing the raw SE by the fixed observed range. These columns are empty for the heterogeneous pool.
- per_label.csv adds the Fig. 2 pool row (zero-based), counts, original and recalculated values, fixed scale range, absolute discrepancies, within-window means, frame SD and the block estimates for each duration. The suffix of se_N_frames is the number of frames in one block.
- q_timeseries.npz contains ids, Q (1,573 rows × 300 frames, in table order), and time_ns (300 nominal times). metadata.json records versions and integrity checks.

## Reproduction

Extract bundle_metadata.zip and the three MD archives md_mutation_scan_400K_1mel.zip, md_mutation_scan_400K_4idl.zip and md_heterogeneous_400K.zip into one directory. From the repository root, run the following command with that directory as the argument.

```sh
python scripts/rev_q_training_uncertainty.py /path/to/sim2real_deposit --workers 6
```

The script uses the definitions in scripts/recompute_aligned_hphil_q.py. The older results/rev_e10_q_uncertainty tables used a different contact set and window and should not be used for these labels.
