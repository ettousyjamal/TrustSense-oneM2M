# Stored forecasts (not in the repository)

The step-level forecasts of the paper's runs (about 156 MB) are distributed as a separate archive,
`trustsense-onem2m-forecasts.zip` ([download link to be added]). Unzip it in the repository root; it fills this folder:

```
results/forecasts/ts-rv2-melb/   meta_rvmelb.json, steps_rvmelb_s{1,2,3}.npz
results/forecasts/ts-rv2-scom1/  meta_rvscom1.json, steps_rvscom1_s1.npz
results/forecasts/ts-rv5-scom2/  meta_rvscom2.json, steps_rvscom2_s2.npz
results/forecasts/ts-rv4-scom3/  meta_rvscom3.json, steps_rvscom3_s3.npz
```

They are needed only to rerun the analysis (`src/ts_analyze2.py`) or the end-to-end parameters (`scripts/e2e_params.py`).
Checking the paper's tables and numbers (`scripts/check_numbers.sh`) uses `results/res2_*.json` and does not need them.
