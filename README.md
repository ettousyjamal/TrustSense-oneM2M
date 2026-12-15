# TrustSense-oneM2M

Code, forecasts, results and LaTeX source for the paper
*TrustSense-oneM2M: Uncertainty-Aware Time-Series Foundation Models for Reliable Zero-Shot IoT Data Recovery*
(AICII-27).

A oneM2M CSE detects a missing reading in a `<timeSeries>` and notifies a recovery AE. The AE forecasts the gap with a
frozen time-series foundation model (Chronos-2 or TimesFM-2.5) and applies **Selective Contextual Recovery (SCR)**:
it releases an estimate only when its conformally calibrated interval is narrow enough for the horizon and the recent
context passes simple checks (bounds, rate, drift, stuck sensor). Otherwise the reading stays marked unavailable.
Every released estimate is stored with status `estimated` and a provenance record.

## Main results (Chronos-2, mean ± std over three seeds)

| | Melbourne (12 series) | Sensor.Community (40 series) |
|---|---|---|
| Wrong estimates without abstention | 22.2 ± 0.4 % | 13.4 ± 0.2 % |
| Readings filled by SCR | 42.5 ± 0.4 % | 73.3 ± 1.7 % |
| Wrong among filled (target 5 %) | 4.5 ± 0.2 % | 5.9 ± 0.6 % |
| Fewer wrong estimates per seed | 91.4 ± 0.3 % | 67.5 ± 3.6 % |

On Sensor.Community SCR stays about one point above the target; the paper discusses why. All numbers in the
paper are produced from the files in `results/` by the scripts below. None is typed by hand.

## Repository layout

```
src/
  ts_core.py          data loading, gap placement, conformal margins, threshold choice, SCR decision, baselines, metrics
  ts_run.py           GPU runner: places gaps, runs Chronos-2, TimesFM-2.5, MSTL and the causal baselines,
                      writes step-level arrays (one .npz per seed) and a meta .json
  ts_analyze.py       calibration, threshold and decision per seed (base analysis)
  ts_analyze2.py      full analysis used in the paper: all SCR variants and ablations, new-sensor setting,
                      Learn-then-Test, sensitivity grid, two-level block bootstrap
  e2e_onem2m.py       end-to-end test on an ACME CSE: sensor AE, recovery AE, notifications, provenance records
scripts/
  check_numbers.sh    regenerate every table, figure and number of the paper from results/ and compare (seconds)
  make_tables_v2.py   Table II and Table III rows
  make_results_text.py  every number quoted in the text, as LaTeX macros
  make_fig2.py        Fig. 2
  make_figure01.py    Fig. 1 (architecture) as draw.io XML;  render_drawio.sh renders it to PDF
  e2e_params.py       calibrated parameters of the replayed series for the end-to-end test
  build_run.py        build the GPU notebook from src/ts_run.py;  py2ipynb.py, kwait.sh are helpers
  make_docx.py        Word version of the paper on the URUAE Word template (run from paper/; standard library only)
  make_single_tex.py  the paper as one self-contained .tex (numbers, tables, Fig. 2 and bibliography inlined; run from paper/)
config/acme.ini       ACME CSE configuration used in the end-to-end test
results/
  forecasts/          step-level forecasts of the paper's runs: separate download (156 MB), see results/forecasts/README.md
  res2_melb.json, res2_scom.json      analysis output (ts_analyze2.py)
  e2e_melb08_final.json, params_melb08_final.json   end-to-end test output and its parameters
paper/                main.tex, references.bib, uruae.sty, figure01, tables/ (generated), build.sh, main.pdf, main.docx
```

## Reproduce

Three levels, from seconds to hours.

### 1. Tables, figure and text numbers from the stored results (seconds, Python 3.9+, standard library only)

```bash
bash scripts/check_numbers.sh
```

It rebuilds `paper/tables/*.tex` into a temporary folder and compares them with the committed files.
Expected output: `ALL OK`. Then build the paper:

```bash
cd paper && bash build.sh        # needs pdflatex, bibtex, pgfplots
```

### 2. Analysis from the stored forecasts (minutes, numpy)

Download `trustsense-onem2m-forecasts.zip` (156 MB, see `results/forecasts/README.md`) and unzip it in the repository root. Then:

```bash
pip install -r requirements.txt
python3 src/ts_analyze2.py results/res2_melb.json results/forecasts/ts-rv2-melb/meta_rvmelb.json \
    results/forecasts/ts-rv2-melb/steps_rvmelb_s{1,2,3}.npz
python3 src/ts_analyze2.py results/res2_scom.json results/forecasts/ts-rv2-scom1/meta_rvscom1.json \
    results/forecasts/ts-rv2-scom1/steps_rvscom1_s1.npz \
    results/forecasts/ts-rv5-scom2/steps_rvscom2_s2.npz \
    results/forecasts/ts-rv4-scom3/steps_rvscom3_s3.npz
bash scripts/check_numbers.sh
```

The gaps and the bootstrap use fixed seeds; `check_numbers.sh` confirms that the regenerated tables match the paper.

### 3. Forecasts (GPU, about 1 h for Melbourne and 1 to 3 h per Sensor.Community seed on one T4)

`src/ts_run.py` downloads the public data itself, places the gaps from fixed seeds and runs the models.
`scripts/build_run.py` turns it into a notebook for a GPU server. The runs in the paper were:

| Run | Dataset | Seeds | MSTL |
|---|---|---|---|
| `ts-rv2-melb`  | Melbourne        | 1, 2, 3 | yes |
| `ts-rv2-scom1` | Sensor.Community | 1       | yes |
| `ts-rv5-scom2` | Sensor.Community | 2       | no  |
| `ts-rv4-scom3` | Sensor.Community | 3       | no  |

```bash
python3 scripts/build_run.py ts-rv2-melb rvmelb '["melb"]' '[1, 2, 3]' True
```

Model versions: `chronos-forecasting==3.0.0` (amazon/chronos-2), `timesfm[torch]==3.0.2`
(google/timesfm-2.5-200m-pytorch), `statsforecast==2.1.1`; see `requirements-gpu.txt`.

### End-to-end oneM2M test (CPU, about 11 min)

```bash
pip install -r requirements-e2e.txt
acmecse --config config/acme.ini --headless --http --no-mqtt --no-coap --no-ws &
python3 scripts/e2e_params.py results/forecasts/ts-rv2-melb/meta_rvmelb.json \
    results/forecasts/ts-rv2-melb/steps_rvmelb_s1.npz results/res2_melb.json \
    melb_temperature_ICTMicroclimate-08 results/params_melb08_final.json
python3 src/e2e_onem2m.py melbourne.csv melb_temperature_ICTMicroclimate-08 \
    results/e2e_melb08_final.json results/params_melb08_final.json
```

`melbourne.csv` is the CSV export of the City of Melbourne microclimate dataset (link below). Run both scripts
with `src/` on `PYTHONPATH`.

## Data

Both datasets are public and are not redistributed here.

- City of Melbourne, *Microclimate sensors data*, CC BY:
  https://data.melbourne.vic.gov.au/explore/dataset/microclimate-sensors-data/
- Sensor.Community data archive, Database Contents License v1.0: https://archive.sensor.community/

## Citation

See `CITATION.cff`. The paper is under review; the entry will be updated after publication.

## License

MIT, see `LICENSE`. The datasets keep their own licenses.
