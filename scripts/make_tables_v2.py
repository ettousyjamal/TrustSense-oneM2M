"""Review round 2: Table II rows and Table III (matched coverage) from results/res2_{melb,scom}.json
(written by code/src/ts_analyze2.py). Usage (from the paper root):
  python3 code/scripts/make_tables_v2.py tables/table2_rows.tex tables/table3_rows.tex"""
import json, sys
R = {ds: json.load(open(f"results/res2_{ds}.json"))["results"] for ds in ("melb", "scom")}
rows = [("LOCF", "locf|-"), ("Exp.\\ smoothing", "ses|-"), ("XGBoost", "xgb|-"), ("Seasonal naive (24 h)", "snaive|-"),
        ("MSTL, no abstention$^a$", "mstl|no_abstain"), ("MSTL, SCR$^a$", "mstl|scr_v2")]
for m, mn, extra in (("chronos2", "Chronos-2", True), ("timesfm25", "TimesFM-2.5", False)):
    rows += [("\\midrule " + mn + ", no abstention", f"{m}|no_abstain"), (mn + ", raw width, one threshold", f"{m}|global_raw"),
             (mn + ", raw width, per-regime thr.", f"{m}|raw_regime")]
    if extra:
        rows += [(mn + ", SCR w/o checks", f"{m}|scr_nochecks"), (mn + ", SCR pooled margin", f"{m}|scr_pooled"),
                 (mn + ", SCR, calibration drift check", f"{m}|scr")]
    rows += [("\\textbf{" + mn + ", SCR}", f"{m}|scr_v2"), (mn + ", SCR, per-regime thr.", f"{m}|scr_v2_regime"),
             (mn + ", SCR, new sensor$^b$", f"{m}|loso")]


def pm(v, n, f=1, d=1):
    if len(v[n]["seeds"]) == 1:                      # single seed (MSTL on Sensor.Community): no spread shown
        return f"${f * v[n]['mean']:.{d}f}$"
    return f"${f * v[n]['mean']:.{d}f}\\pm{f * v[n]['std']:.{d}f}$"


def cell(ds, key):
    v = R[ds][f"{ds}|{key}|test"]
    ic = pm(v, "int_cov_acc", 1, 3) if "int_cov_acc" in v else "--"
    cov = pm(v, "coverage_rec", 100, 1) if v["coverage_rec"]["mean"] < 1 else "100"
    mae = pm(v, "maeS_acc", 1, 3)
    return [cov, pm(v, "risk", 100, 1), mae, ic]


out = [" & ".join([name] + cell("melb", key) + cell("scom", key)) + " \\\\" for name, key in rows]
open(sys.argv[1], "w").write("\n".join(out) + "\n")
print("\n".join(out))

# Table III: selective risk (%) at matched recovery coverage, and AURC
t3 = [("MSTL, SCR", "mstl|scr_v2"), ("Chronos-2, raw", "chronos2|global_raw"),
      ("Chronos-2, raw/regime", "chronos2|raw_regime"), ("Chronos-2, SCR", "chronos2|scr_v2"),
      ("Chronos-2, SCR/regime", "chronos2|scr_v2_regime"),
      ("TimesFM-2.5, raw", "timesfm25|global_raw"), ("TimesFM-2.5, SCR", "timesfm25|scr_v2")]
o3 = []
for name, key in t3:
    c = []
    for ds in ("melb", "scom"):
        v = R[ds][f"{ds}|{key}|test"]
        c += [pm(v, "risk_at40", 100, 1), pm(v, "risk_at60", 100, 1)]
    o3.append(" & ".join([name] + c) + " \\\\")
open(sys.argv[2], "w").write("\n".join(o3) + "\n")
print("\n".join(o3))
