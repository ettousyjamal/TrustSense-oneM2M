"""Offline analysis of step-level arrays (EXPERIMENT_PLAN.md).
Usage: python ts_analyze.py OUT.json meta.json steps_s1.npz [steps_s2.npz ...]
Per seed: calibration margins per series and gap length, tau on validation (per dataset prefix and model),
decisions on test, metrics; then mean / std over seeds."""
import json, sys
import numpy as np
from ts_core import HS, DELTA, EPS, PHYS, margins, choose_tau, summarize, risk_coverage

REG = (1, 2, 3, 4)   # horizon regimes: step k+1 in {1}, {2..5}, {6..10}, {11..30}


def regime(k):
    s = k + 1
    return np.where(s == 1, 1, np.where(s <= 5, 2, np.where(s <= 10, 3, 4)))

MODELS = {"chronos2": "c", "timesfm25": "t"}


def gap_prev(me, last, gap, k):
    """Previous value for the rate check: last observation for k = 0, else the previous median of the same gap."""
    prev = np.empty_like(me); prev[k == 0] = last[k == 0]
    idx = np.where(k > 0)[0]; prev[idx] = me[idx - 1]     # rows of a gap are contiguous, k ascending
    return prev


def alarm(pred, y, thr, acc):
    """Threshold alarm on missing test steps. Released estimates (acc) raise an alarm when > thr; withheld ones raise
    none but are flagged as unknown. Counts per true event (y > thr) and per non-event."""
    ev = y > thr; fire = acc & (pred > thr)
    return {"alarm_events": int(ev.sum()), "false_alarm": int((fire & ~ev).sum()), "missed_event": int((ev & acc & ~fire).sum()),
            "unknown_event": int((ev & ~acc).sum()), "unknown_nonevent": int((~ev & ~acc).sum())}


def analyze_seed(meta, d):
    S = {v["sid"]: v for v in meta["series"].values()}
    has_thr = all("alarm_thr" in v for v in S.values())
    sid, part, h, k = d["sid"], d["part"], d["h"], d["k"]
    y, last, cmean, gap = d["y"].astype(float), d["last_obs"].astype(float), d["cmean"].astype(float), d["gap"]
    rg = regime(k)
    thr = np.array([S[s]["alarm_thr"] for s in sid]) if has_thr else None
    Sv = np.array([S[s]["S"] for s in sid]); rho = np.array([S[s]["rho"] for s in sid])
    var = np.array([S[s]["var"] for s in sid])
    lob = np.array([PHYS[v][0] for v in var]); hib = np.array([PHYS[v][1] for v in var])
    dsn = np.array([n.split("_")[0] for n in sorted(meta["series"], key=lambda n: meta["series"][n]["sid"])])[sid]
    # drift z: context mean vs calibration context means of the series (one value per calibration gap)
    z = np.zeros_like(y)
    for s in np.unique(sid):
        m = (sid == s) & (part == "cal") & (k == 0)
        mu, sd = cmean[m].mean(), cmean[m].std() + 1e-9
        z[sid == s] = (cmean[sid == s] - mu) / sd
    res = {}
    for mname, p in MODELS.items():
        lo, me, hi = d[f"{p}_lo"].astype(float), d[f"{p}_me"].astype(float), d[f"{p}_hi"].astype(float)
        sc = np.maximum(np.maximum(lo - y, y - hi), 0.0)
        q = np.full_like(y, np.nan); qp = np.full_like(y, np.nan)
        for s in np.unique(sid):
            cal = (sid == s) & (part == "cal")
            qh, pooled = margins({r: sc[cal & (rg == r)] for r in REG})
            for r in REG:
                q[(sid == s) & (rg == r)] = qh[r]
            qp[sid == s] = pooled
        wrong = np.abs(me - y) > DELTA * Sv
        prev = gap_prev(me, last, gap, k)
        checks = (me >= lob) & (me <= hib) & (np.abs(me - prev) <= rho) & (np.abs(z) <= 3.0)
        w = (hi - lo + 2 * q) / Sv; wpool = (hi - lo + 2 * qp) / Sv; wraw = (hi - lo) / Sv
        variants = {"scr": (w, checks, q), "scr_nochecks": (w, np.ones_like(checks), q),
                    "scr_pooled": (wpool, checks, qp), "global_raw": (wraw, np.ones_like(checks), np.zeros_like(q))}
        for ds in np.unique(dsn):
            for vname, (ww, ck, qq) in variants.items():
                val = (dsn == ds) & (part == "val")
                eff = np.where(ck, ww, np.inf)
                tau = choose_tau(eff[val & np.isfinite(eff)], wrong[val & np.isfinite(eff)]) if np.isfinite(eff[val]).any() else 0.0
                for sub, msk in (("test", part == "test"),) + tuple(((f"test_h{hh}", (part == "test") & (h == hh)) for hh in HS)) \
                        + tuple(((f"rob_p{int(pp*100)}", (part == "rob") & np.isclose(d["p"], pp)) for pp in (0.05, 0.15, 0.30))):
                    m = (dsn == ds) & msk
                    if not m.any():
                        continue
                    acc = eff[m] <= tau
                    r = summarize(me[m] - y[m], wrong[m], acc, lo[m], hi[m], y[m], qq[m])
                    r["tau"] = tau
                    if sub == "test":
                        r["rc"] = risk_coverage(eff[m], wrong[m])
                        r["viol_bounds"] = float((~((me[m] >= lob[m]) & (me[m] <= hib[m])))[acc].mean()) if acc.any() else 0.0
                        if has_thr: r.update(alarm(me[m], y[m], thr[m], acc))
                    res[f"{ds}|{mname}|{vname}|{sub}"] = r
            # no abstention: every estimate released
            for sub, msk in (("test", part == "test"),) + tuple(((f"test_h{hh}", (part == "test") & (h == hh)) for hh in HS)) \
                    + tuple(((f"rob_p{int(pp*100)}", (part == "rob") & np.isclose(d["p"], pp)) for pp in (0.05, 0.15, 0.30))):
                m = (dsn == ds) & msk
                if m.any():
                    res[f"{ds}|{mname}|no_abstain|{sub}"] = summarize(me[m] - y[m], wrong[m], np.ones(m.sum(), bool),
                                                                       lo[m], hi[m], y[m], np.zeros(m.sum()))
                    if has_thr and sub == "test": res[f"{ds}|{mname}|no_abstain|{sub}"].update(alarm(me[m], y[m], thr[m], np.ones(m.sum(), bool)))
    # causal and offline baselines (always release)
    wrong_of = lambda pred: np.abs(pred - y) > DELTA * Sv
    for b in ("locf", "ses", "xgb", "lin"):
        pr = d[b].astype(float)
        for ds in np.unique(dsn):
            for sub, msk in (("test", part == "test"),) + tuple(((f"test_h{hh}", (part == "test") & (h == hh)) for hh in HS)) \
                    + tuple(((f"rob_p{int(pp*100)}", (part == "rob") & np.isclose(d["p"], pp)) for pp in (0.05, 0.15, 0.30))):
                m = (dsn == ds) & msk & np.isfinite(pr)
                if m.any():
                    res[f"{ds}|{b}|-|{sub}"] = summarize(pr[m] - y[m], wrong_of(pr)[m], np.ones(m.sum(), bool))
                    if has_thr and sub == "test": res[f"{ds}|{b}|-|{sub}"].update(alarm(pr[m], y[m], thr[m], np.ones(m.sum(), bool)))
    return res


def main():
    out, meta = sys.argv[1], json.load(open(sys.argv[2]))
    per = [analyze_seed(meta, np.load(f)) for f in sys.argv[3:]]
    agg = {}
    for key in per[0]:
        agg[key] = {}
        for metric, v in per[0][key].items():
            if metric == "rc":
                agg[key]["rc"] = [p[key]["rc"] for p in per if key in p]
                continue
            vals = np.array([p[key][metric] for p in per if key in p], float)
            agg[key][metric] = {"mean": float(np.nanmean(vals)), "std": float(np.nanstd(vals)), "seeds": vals.tolist()}
    json.dump({"meta": {k: meta[k] for k in meta if k != "series"}, "n_series": len(meta["series"]), "results": agg},
              open(out, "w"), indent=1)
    print("wrote", out, len(agg), "keys")


if __name__ == "__main__":
    main()
