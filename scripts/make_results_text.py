"""Review round 2: every number of the Results paragraphs, read from results/res2_{melb,scom}.json and
results/e2e_melb08.json, written as LaTeX macros to tables/results_macros.tex (\\newcommand{\\rM...}).
Usage (from the paper root): python3 code/scripts/make_results_text.py tables/results_macros.tex"""
import json, sys
J = {ds: json.load(open(f"results/res2_{ds}.json")) for ds in ("melb", "scom")}
R = {ds: J[ds]["results"] for ds in J}
B = {ds: J[ds]["bootstrap"] for ds in J}
macros = {}


def g(ds, key, m, f=100, d=1, sd=True):
    v = R[ds][key][m]
    if sd and len(v["seeds"]) > 1:
        return f"{f * v['mean']:.{d}f}\\pm{f * v['std']:.{d}f}"
    return f"{f * v['mean']:.{d}f}"


def put(name, val):
    macros[name] = val


for ds, D in (("melb", "M"), ("scom", "S")):
    for mo, Mo in (("chronos2", "C"), ("timesfm25", "T"), ("mstl", "X")):
        for v, V in (("scr_v2", "scr"), ("scr", "old"), ("no_abstain", "all"), ("global_raw", "raw"), ("raw_regime", "rreg"),
                     ("loso", "loso"), ("scr_v2_ltt", "ltt"), ("scr_nochecks", "noch"), ("scr_pooled", "pool"), ("scr_v2_regime", "sreg")):
            k = f"{ds}|{mo}|{v}|test"
            if k not in R[ds]:
                continue
            p = f"{D}{Mo}{V}"
            put(p + "cov", g(ds, k, "coverage_rec")); put(p + "risk", g(ds, k, "risk"))
            put(p + "wrong", g(ds, k, "wrong_accepted", 1, 0)); put(p + "ic", g(ds, k, "int_cov_acc", 1, 3))
            if "int_cov_all" in R[ds][k]:
                put(p + "icall", g(ds, k, "int_cov_all", 1, 3))
            if "raw90_cov_acc" in R[ds][k]:
                put(p + "rawninety", g(ds, k, "raw90_cov_acc", 1, 3))
            if "risk_at40" in R[ds][k]:
                put(p + "rA", g(ds, k, "risk_at40")); put(p + "rB", g(ds, k, "risk_at60")); put(p + "aurc", g(ds, k, "aurc", 1, 3))
            for a in ("alarm_events", "false_alarm", "missed_event", "unknown_event", "unknown_nonevent"):
                if a in R[ds][k]:
                    put(p + a.replace("_", ""), g(ds, k, a, 1, 0))
            for sub in ("test_h1", "test_h30", "adj", "rob_p5", "rob_p15", "rob_p30"):
                ks = f"{ds}|{mo}|{v}|{sub}"
                if ks in R[ds]:
                    s = sub.replace("test_", "").replace("_", "").replace("1", "one").replace("30", "thirty").replace("5", "five").replace("rob", "rob")
                    put(p + s + "cov", g(ds, ks, "coverage_rec")); put(p + s + "risk", g(ds, ks, "risk")); put(p + s + "ic", g(ds, ks, "int_cov_acc", 1, 3))
        # wrong-estimate reduction against releasing everything, per seed then mean/std
        import numpy as np
        for v, V in (("scr_v2", "scr"), ("global_raw", "raw"), ("raw_regime", "rreg")):
            k, k0 = f"{ds}|{mo}|{v}|test", f"{ds}|{mo}|no_abstain|test"
            if k in R[ds] and k0 in R[ds]:
                a = np.array(R[ds][k]["wrong_accepted"]["seeds"]); b = np.array(R[ds][k0]["wrong_accepted"]["seeds"][:len(a)])
                red = 100 * (1 - a / b)
                put(f"{D}{Mo}{V}red", f"{red.mean():.1f}\\pm{red.std():.1f}" if len(red) > 1 else f"{red.mean():.1f}")
        # raw 5-95 % interval of Chronos-2 on all test estimates
    k = f"{ds}|chronos2_90|no_abstain|test"; put(f"{D}Cninety", g(ds, k, "int_cov_acc", 1, 3))
    for bk, BK in (("chronos2|scr_v2", "Cscr"), ("chronos2|global_raw", "Craw"), ("timesfm25|scr_v2", "Tscr"),
                   ("chronos2|raw_regime", "Crreg"), ("chronos2|scr_v2_regime", "Csreg")):
        b = B[ds][f"{ds}|{bk}"]
        put(f"{D}{BK}ciRisk", f"{100 * b['risk'][1]:.1f}--{100 * b['risk'][2]:.1f}")
        put(f"{D}{BK}ciCov", f"{100 * b['coverage'][1]:.1f}--{100 * b['coverage'][2]:.1f}")
        put(f"{D}{BK}ciRed", f"{100 * b['wrong_reduction'][1]:.1f}--{100 * b['wrong_reduction'][2]:.1f}")
    # rejection breakdown (Chronos-2, SCR and the calibration-period check)
    for v, V in (("scr_v2", "scr"), ("scr", "old")):
        br = R[ds][f"{ds}|chronos2|{v}|breakdown"]
        n = br["pass_width"]["mean"]
        put(f"{D}br{V}failshare", f"{100 * br['fail_any']['mean'] / n:.1f}")
        put(f"{D}br{V}riskrej", f"{100 * br['risk_rejected_by_checks']['mean']:.1f}")
        put(f"{D}br{V}riskrel", f"{100 * br['risk_released']['mean']:.1f}")
        for c in ("bounds", "rate", "drift_cal", "drift_recent", "stuck"):
            put(f"{D}br{V}{c.replace('_', '')}", f"{br['fail_' + c]['mean']:.0f}")
    # delta / epsilon grid (Chronos-2, SCR)
    for dl in (15, 25, 50):
        for ep in (5, 10):
            k = f"{ds}|chronos2|scr_v2_d{dl}_e{ep}|test"
            put(f"{D}grid{chr(96 + dl // 5)}{chr(96 + ep)}cov", g(ds, k, "coverage_rec"))
            put(f"{D}grid{chr(96 + dl // 5)}{chr(96 + ep)}risk", g(ds, k, "risk"))
    for x in ("chronos2", "timesfm25", "chronos2_90", "mstl"):
        e = [p[f"{ds}|{x}|raw_int_cov_minus_nominal"] for p in J[ds]["extra"] if f"{ds}|{x}|raw_int_cov_minus_nominal" in p]
        put(f"{D}{x.replace('2', 'two').replace('5', 'five').replace('_90', 'ninety')}dnom", f"{sum(e) / len(e):+.3f}")
for b in ("locf", "ses", "xgb", "lin", "snaive"):
    for ds, D in (("melb", "M"), ("scom", "S")):
        put(f"{D}{b}risk", g(ds, f"{ds}|{b}|-|test", "risk"))
        put(f"{D}{b}maeS", g(ds, f"{ds}|{b}|-|test", "maeS_all", 1, 3))
# ratio of readings filled by Chronos-2 SCR and MSTL SCR
for ds, D in (("melb", "M"), ("scom", "S")):
    put(f"{D}ratioCX", f"{R[ds][f'{ds}|chronos2|scr_v2|test']['coverage_rec']['mean'] / R[ds][f'{ds}|mstl|scr_v2|test']['coverage_rec']['mean']:.1f}")
# end-to-end oneM2M run with the final SCR rule (results/e2e_melb08_final.json, from code/src/e2e_onem2m.py)
import os
if os.path.exists("results/e2e_melb08_final.json"):
    E = json.load(open("results/e2e_melb08_final.json"))
    fg = [r for r in E["log"] if r["first_in_gap"]]
    put("Emdt", str(E["mdt_ms"])); put("Ereplay", str(E["n_replay"])); put("Egaps", str(len(E["gaps"]))); put("Einj", str(E["n_missing_injected"]))
    put("Enat", str(E["n_natural_missing"])); put("Enotified", str(E["n_notified"])); put("Efp", str(E["false_pos"]))
    put("Emissed", str(E["missed"])); put("Eafter", str(E["n_after_stream_end"])); put("Enfirst", str(len(fg)))
    put("Enfirstin", str(sum(r["i"] < E["n_replay"] for r in fg)))
    put("Eemed", f"{E['e2e_s']['median']:.2f}"); put("Eepn", f"{E['e2e_s']['p95']:.2f}")
    put("Edet", f"{E['detect_s']['median']:.2f}"); put("Emodel", f"{E['model_s']['median']:.2f}")
    put("Ecpu", f"{E['cpu_first_in_gap_s']['median']:.2f}"); put("Ecached", f"{1000 * E['proc_cached_s']['median']:.0f}")
    put("Ecreate", f"{1000 * E['create_s']['median']:.0f}"); put("Erss", f"{E['peak_rss_mb'] / 1000:.2f}")
    put("Eacc", str(E["injected_accepted"])); put("Ewrong", str(E["injected_wrong_accepted"]))
    put("Ewrongall", str(E["injected_wrong_if_all_released"])); put("Ehmax", f"{E['horizon_check_maxabs']:.2f}")
    P = json.load(open("results/params_melb08_final.json"))      # S of the replayed series (e2e_params.py)
    put("Ehpct", f"{100 * E['horizon_check_maxabs'] / P['S']:.0f}")
with open(sys.argv[1], "w") as f:
    for k, v in sorted(macros.items()):
        assert k.isalpha(), k
        f.write(f"\\newcommand{{\\r{k}}}{{{v}}}\n")
        f.write(f"\\newcommand{{\\r{k}m}}{{{v.split(chr(92) + 'pm')[0]}}}\n")   # mean only (abstract, conclusion)
print(len(macros), "macros written to", sys.argv[1])
