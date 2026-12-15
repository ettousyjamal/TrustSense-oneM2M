"""Review-round analysis of the step-level arrays written by ts_run.py (revision run ts-rv-*).
Usage: python ts_analyze2.py OUT.json meta.json steps_s1.npz [steps_s2.npz ...]

Everything in ts_analyze.py, plus (review item in brackets):
  - raw 5-95% Chronos-2 interval and an SCR built on it (M1)
  - raw width with one threshold per horizon regime; risk at matched coverage 40% / 60% (M2)
  - seasonal-naive and MSTL baselines; MSTL with the same conformal margin + abstention rule (M3)
  - per-estimate rejection reasons; checks v2 = bounds, rate, recent-past drift, stuck sensor (M4)
  - leave-one-sensor-out calibration with 7 days of history for the held-out sensor (M5)
  - two-level block bootstrap over series and time blocks; gaps after natural dropouts (M6)
  - Learn-then-Test threshold; delta / epsilon grid (M7)
  - MAE / S (minor 1)
Per-seed metrics are aggregated as mean and population std over seeds; the bootstrap pools the seeds."""
import json, sys
import numpy as np
from math import lgamma, log, exp
from ts_core import HS, DELTA, EPS, PHYS, conformal_q, margins, choose_tau, risk_coverage, N_MIN

REG = (1, 2, 3, 4)
MODELS = {"chronos2": ("c_lo", "c_me", "c_hi"), "timesfm25": ("t_lo", "t_me", "t_hi"),
          "chronos2_90": ("c_l5", "c_me", "c_h95"), "mstl": ("ms_lo", "ms_me", "ms_hi")}
NOMINAL = {"chronos2": 0.8, "timesfm25": 0.8, "chronos2_90": 0.9, "mstl": 0.8}
GRID = [(d, e) for d in (0.15, 0.25, 0.5) for e in (0.05, 0.10)]
BOOT_VARIANTS = ("scr", "scr_v2", "scr_v2_regime", "global_raw", "raw_regime", "no_abstain")
N_BLOCKS, B = 10, 2000


def regime(k):
    s = k + 1
    return np.where(s == 1, 1, np.where(s <= 5, 2, np.where(s <= 10, 3, 4)))


def gap_prev(me, last, k):
    prev = np.empty_like(me); prev[k == 0] = last[k == 0]
    idx = np.where(k > 0)[0]; prev[idx] = me[idx - 1]
    return prev


def summ(err, wrong, acc, S, lo=None, hi=None, y=None, q=None):
    a = acc
    r = {"n": int(err.size), "coverage_rec": float(a.mean()), "risk": float(wrong[a].mean()) if a.any() else float("nan"),
         "mae_all": float(np.abs(err).mean()), "mae_acc": float(np.abs(err[a]).mean()) if a.any() else float("nan"),
         "maeS_all": float((np.abs(err) / S).mean()), "maeS_acc": float((np.abs(err[a]) / S[a]).mean()) if a.any() else float("nan"),
         "wrong_accepted": int((wrong & a).sum()), "wrong_all": int(wrong.sum())}
    if lo is not None:
        ins = (y >= lo - q) & (y <= hi + q)
        r["int_cov_all"] = float(ins.mean()); r["int_cov_acc"] = float(ins[a].mean()) if a.any() else float("nan")
    return r


def risk_at(eff, wrong, c):
    o = np.argsort(eff, kind="stable"); n = max(1, int(round(c * len(eff))))
    return float(wrong[o[:n]].mean())


def binom_cdf(k, n, p):
    """P(Bin(n, p) <= k), summed in log space (replaces scipy.stats.binom.cdf)."""
    i = np.arange(k + 1)
    lg = np.array([lgamma(n + 1) - lgamma(j + 1) - lgamma(n - j + 1) for j in i])
    lp = lg + i * log(p) + (n - i) * log(1 - p)
    mx = lp.max()
    return float(min(1.0, exp(mx) * np.exp(lp - mx).sum()))


def ltt_tau(w, wrong, eps, delta_ltt=0.1):
    """Learn then Test, fixed-sequence testing from the smallest threshold upward: H_t: risk(t) > eps rejected when the
    binomial p-value P(Bin(n_t, eps) <= wrong_t) <= delta_ltt; return the largest t of the rejected prefix."""
    grid = np.unique(np.quantile(w, np.linspace(0.01, 1, 200)))
    best = None
    for t in grid:
        a = w <= t; n = int(a.sum())
        if n == 0:
            continue
        if binom_cdf(int(wrong[a].sum()), n, eps) <= delta_ltt:
            best = t
        else:
            break
    return float(best) if best is not None else float(grid[0] * 0.999)


def analyze_seed(meta, d, seed, boot):
    S_ = {v["sid"]: v for v in meta["series"].values()}
    names = sorted(meta["series"], key=lambda n: meta["series"][n]["sid"])
    sid, part, h, k = d["sid"], d["part"], d["h"], d["k"]
    y, last, cmean = d["y"].astype(float), d["last_obs"].astype(float), d["cmean"].astype(float)
    rz, stuck, t1 = d["rz"].astype(float), d["stuck"] > 0.5, d["t1"]
    rg = regime(k)
    get = lambda key: np.array([S_[s][key] for s in range(len(names))])[sid]
    Sv, rho, S7, rho7, thr = get("S"), get("rho"), get("S7"), get("rho7"), get("alarm_thr")
    var = np.array([S_[s]["var"] for s in range(len(names))])[sid]
    lob = np.array([PHYS[v][0] for v in var]); hib = np.array([PHYS[v][1] for v in var])
    dsn = np.array([n.split("_")[0] for n in names])[sid]
    devs = sorted({n.split("_", 2)[2] for n in names})
    dev = np.array([devs.index(n.split("_", 2)[2]) for n in names])[sid]   # station / node of each row
    # time block of each test row (for the bootstrap)
    ts, te = get("test_start"), get("test_end")
    blk = np.clip(((t1 - ts) * N_BLOCKS // np.maximum(te - ts, 1)), 0, N_BLOCKS - 1)
    z = np.zeros_like(y)
    for s in np.unique(sid):
        m = (sid == s) & (part == "cal") & (k == 0)
        mu, sd = cmean[m].mean(), cmean[m].std() + 1e-9
        z[sid == s] = (cmean[sid == s] - mu) / sd
    subsets = [("test", part == "test")] + [(f"test_h{x}", (part == "test") & (h == x)) for x in HS] \
        + [(f"rob_p{int(p * 100)}", (part == "rob") & np.isclose(d["p"], p)) for p in (0.05, 0.15, 0.30)] \
        + [("adj", part == "adj")] + [(f"adj_h{x}", (part == "adj") & (h == x)) for x in HS]
    res, extra = {}, {}

    def wrong_of(pred, dl=DELTA):
        return np.abs(pred - y) > dl * Sv

    def emit(ds, mname, vname, me, wrong, eff, tau, lo=None, hi=None, q=None, store_boot=False, mc=True):
        for sub, msk in subsets:
            m = (dsn == ds) & msk & np.isfinite(me)
            if not m.any():
                continue
            acc = eff[m] <= tau
            r = summ(me[m] - y[m], wrong[m], acc, Sv[m], *((lo[m], hi[m], y[m], q[m]) if lo is not None else ()))
            r["tau"] = float(tau)
            if sub == "test":
                ev = y[m] > thr[m]; fire = acc & (me[m] > thr[m])
                r.update({"alarm_events": int(ev.sum()), "false_alarm": int((fire & ~ev).sum()),
                          "missed_event": int((ev & acc & ~fire).sum()), "unknown_event": int((ev & ~acc).sum()),
                          "unknown_nonevent": int((~ev & ~acc).sum())})
                if mc and np.isfinite(tau):
                    r["risk_at40"] = risk_at(eff[m], wrong[m], 0.4); r["risk_at60"] = risk_at(eff[m], wrong[m], 0.6)
                    r["aurc"] = risk_coverage(eff[m], wrong[m])["aurc"]
                if store_boot:
                    boot.setdefault((ds, mname, vname), []).append(
                        np.stack([np.full(m.sum(), seed), dev[m], blk[m], acc, wrong[m]], 1).astype(np.int32))
            res[f"{ds}|{mname}|{vname}|{sub}"] = r

    for mname, (kl, km, kh) in MODELS.items():
        lo, me, hi = d[kl].astype(float), d[km].astype(float), d[kh].astype(float)
        if mname == "mstl" and not np.isfinite(me).any():   # MSTL not run for this seed (seeds 2-3 of scom)
            continue
        if mname == "mstl":                      # failed fit (rare): no estimate -> LOCF value, infinite width
            bad = ~np.isfinite(me) & (part != "rob")
            extra[f"mstl_failed_rows"] = int(bad.sum())
            me = np.where(bad, last, me); lo = np.where(bad, -np.inf, lo); hi = np.where(bad, np.inf, hi)
        sc = np.maximum(np.maximum(lo - y, y - hi), 0.0)
        q = np.full_like(y, np.nan); qp = np.full_like(y, np.nan)
        for s in np.unique(sid):
            cal = (sid == s) & (part == "cal")
            qh, pooled = margins({r: sc[cal & (rg == r)] for r in REG})
            for r in REG:
                q[(sid == s) & (rg == r)] = qh[r]
            qp[sid == s] = pooled
        wrong = wrong_of(me)
        prev = gap_prev(me, last, k)
        c_b = (me >= lob) & (me <= hib); c_r = np.abs(me - prev) <= rho; c_d = np.abs(z) <= 3.0
        c_rz = np.abs(rz) <= 3.0; c_st = ~stuck
        checks = c_b & c_r & c_d
        checks2 = c_b & c_r & c_rz & c_st
        w = (hi - lo + 2 * q) / Sv; wpool = (hi - lo + 2 * qp) / Sv; wraw = (hi - lo) / Sv
        ones = np.ones_like(checks)
        variants = {"scr": (w, checks, q), "scr_nochecks": (w, ones, q), "scr_pooled": (wpool, checks2, qp),
                    "global_raw": (wraw, ones, np.zeros_like(q)), "scr_v2": (w, checks2, q)}
        if mname not in ("chronos2", "timesfm25"):
            variants = {k_: variants[k_] for k_ in ("scr", "scr_nochecks", "global_raw", "scr_v2")}
        for ds in np.unique(dsn):
            val = (dsn == ds) & (part == "val")
            for vname, (ww, ck, qq) in variants.items():
                eff = np.where(ck, ww, np.inf)
                f = val & np.isfinite(eff)
                tau = choose_tau(eff[f], wrong[f]) if f.any() else 0.0
                emit(ds, mname, vname, me, wrong, eff, tau, lo, hi, qq, store_boot=vname in BOOT_VARIANTS and mname in ("chronos2", "timesfm25"))
                if vname in ("scr", "scr_v2") and mname in ("chronos2", "timesfm25", "mstl"):
                    t = (dsn == ds) & (part == "test")
                    wp = t & (ww <= tau)                  # passes the width rule
                    br = {"n_test": int(t.sum()), "rej_width": int((t & (ww > tau)).sum()), "pass_width": int(wp.sum())}
                    for cn, cv in (("bounds", c_b), ("rate", c_r), ("drift_cal", c_d), ("drift_recent", c_rz), ("stuck", c_st)):
                        br[f"fail_{cn}"] = int((wp & ~cv).sum())
                        br[f"wrong_if_released_{cn}"] = float(wrong[wp & ~cv].mean()) if (wp & ~cv).any() else float("nan")
                    br["fail_any"] = int((wp & ~ck).sum())
                    br["risk_rejected_by_checks"] = float(wrong[wp & ~ck].mean()) if (wp & ~ck).any() else float("nan")
                    br["risk_released"] = float(wrong[wp & ck].mean()) if (wp & ck).any() else float("nan")
                    res[f"{ds}|{mname}|{vname}|breakdown"] = br
            if mname in ("chronos2", "timesfm25"):
                # raw width with one threshold per horizon regime (M2)
                acc_eff = np.full_like(y, np.inf); taus = {}
                for r in REG:
                    f = val & (rg == r)
                    taus[r] = choose_tau(wraw[f], wrong[f]) if f.any() else 0.0
                    acc_eff = np.where(rg == r, wraw / taus[r], acc_eff)     # released iff wraw <= tau_r
                emit(ds, mname, "raw_regime", me, wrong, acc_eff, 1.0, lo, hi, np.zeros_like(q),
                     store_boot=True)
                # SCR with one threshold per horizon regime (review round 2, R1): calibrated width, checks v2
                effc = np.where(checks2, w, np.inf); reg_eff = np.full_like(y, np.inf)
                for r in REG:
                    f = val & (rg == r) & np.isfinite(effc)
                    t_r = choose_tau(effc[f], wrong[f]) if f.any() else 0.0
                    reg_eff = np.where(rg == r, effc / t_r, reg_eff)
                emit(ds, mname, "scr_v2_regime", me, wrong, reg_eff, 1.0, lo, hi, q, store_boot=True)
                # R3: Chronos-2 raw 5-95 % interval on exactly the estimates each SCR rule releases
                if mname == "chronos2":
                    l5, h95 = d["c_l5"].astype(float), d["c_h95"].astype(float)
                    t = (dsn == ds) & (part == "test")
                    tau1 = res[f"{ds}|{mname}|scr_v2|test"]["tau"]
                    for vn, rel in (("scr_v2", effc <= tau1), ("scr_v2_regime", reg_eff <= 1.0)):
                        a = t & rel
                        res[f"{ds}|{mname}|{vn}|test"]["raw90_cov_acc"] = float(((y[a] >= l5[a]) & (y[a] <= h95[a])).mean())
                        res[f"{ds}|{mname}|{vn}|test"]["raw80_cov_acc"] = float(((y[a] >= lo[a]) & (y[a] <= hi[a])).mean())
                # Learn then Test threshold (M7a)
                eff = np.where(checks, w, np.inf); f = val & np.isfinite(eff)
                emit(ds, mname, "scr_ltt", me, wrong, eff, ltt_tau(eff[f], wrong[f], EPS), lo, hi, q)
                eff2 = np.where(checks2, w, np.inf); f2 = val & np.isfinite(eff2)
                emit(ds, mname, "scr_v2_ltt", me, wrong, eff2, ltt_tau(eff2[f2], wrong[f2], EPS), lo, hi, q)
                # delta / epsilon grid (M7b)
                for dl, ep in GRID:
                    wr = wrong_of(me, dl)
                    for vn, ck in (("scr", checks), ("scr_v2", checks2)):
                        eff = np.where(ck, w, np.inf); f = val & np.isfinite(eff)
                        tau = choose_tau(eff[f], wr[f], eps=ep)
                        emit(ds, mname, f"{vn}_d{int(dl * 100)}_e{int(ep * 100)}", me, wr, eff, tau, mc=False)
                    emit(ds, mname, f"no_abstain_d{int(dl * 100)}", me, wr, np.zeros_like(y), 1.0, mc=False)
                # leave-one-sensor-out (M5): margins and threshold from the other sensors (scores / S), held-out
                # sensor normalised with S7 and checked with rho7, recent drift and stuck flag only
                ids = np.unique(sid[dsn == ds])
                scn = sc / Sv
                eff_lo = np.full_like(y, np.inf); taus_lo = np.zeros_like(y); q_lo = np.full_like(y, np.nan)
                for s in ids:
                    oth = (dsn == ds) & (sid != s)
                    qn = {r: conformal_q(scn[oth & (part == "cal") & (rg == r)]) for r in REG}
                    qv = np.zeros_like(y)
                    for r in REG:
                        qv[rg == r] = qn[r]
                    wo = (hi - lo) / Sv + 2 * qv
                    cko = c_b & c_r & c_rz & c_st
                    fo = oth & (part == "val") & cko
                    tau_s = choose_tau(wo[fo], wrong[fo])
                    me_s = sid == s
                    ws = (hi - lo) / S7 + 2 * qv
                    cks = c_b & (np.abs(me - prev) <= rho7) & c_rz & c_st
                    eff_lo[me_s] = np.where(cks[me_s], ws[me_s], np.inf); taus_lo[me_s] = tau_s
                    q_lo[me_s] = qv[me_s] * S7[me_s]
                ok = np.isfinite(taus_lo)
                emit(ds, mname, "loso", me, wrong, np.where(ok, eff_lo / np.maximum(taus_lo, 1e-12), np.inf), 1.0,
                     lo, hi, q_lo, mc=False)
            # no abstention
            emit(ds, mname, "no_abstain", me, wrong, np.zeros_like(y), 1.0, lo, hi, np.zeros_like(q),
                 store_boot=mname in ("chronos2", "timesfm25"), mc=False)
            # raw interval coverage minus nominal (M1)
            t = (dsn == ds) & (part == "test")
            ins = (y[t] >= lo[t]) & (y[t] <= hi[t])
            extra[f"{ds}|{mname}|raw_int_cov_minus_nominal"] = float(ins.mean() - NOMINAL[mname])
    for b in ("locf", "ses", "xgb", "lin", "snaive"):
        pr = d[b].astype(float)
        for ds in np.unique(dsn):
            emit(ds, b, "-", pr, wrong_of(pr), np.zeros_like(y), 1.0, mc=False)
    res["_extra"] = extra
    return res


def bootstrap(rows_list, rng):
    """Two-level block bootstrap: resample devices (stations / nodes, both variables together), then (seed, time block)
    cells within each device."""
    R = np.concatenate(rows_list)
    seeds, sids, blks = R[:, 0], R[:, 1], R[:, 2]
    cell = {}
    for s in np.unique(sids):
        ms = sids == s
        cells = []
        for se in np.unique(seeds[ms]):
            for b in range(N_BLOCKS):
                m = ms & (seeds == se) & (blks == b)
                if m.any():
                    cells.append((m.sum(), R[m, 3].sum(), (R[m, 3] & R[m, 4]).sum(), R[m, 4].sum()))
        cell[s] = np.array(cells, float)
    ser = list(cell)
    out = []
    for _ in range(B):
        tot = np.zeros(4)
        for s in rng.choice(ser, len(ser), replace=True):
            c = cell[s]; tot += c[rng.integers(0, len(c), len(c))].sum(0)
        out.append(tot)
    out = np.array(out)
    cov = out[:, 1] / out[:, 0]; risk = out[:, 2] / np.maximum(out[:, 1], 1); red = 1 - out[:, 2] / np.maximum(out[:, 3], 1)
    pt = R[:, 3].mean(), (R[:, 3] & R[:, 4]).sum() / max(R[:, 3].sum(), 1), 1 - (R[:, 3] & R[:, 4]).sum() / max(R[:, 4].sum(), 1)
    ci = lambda a: [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))]
    return {"coverage": [float(pt[0])] + ci(cov), "risk": [float(pt[1])] + ci(risk), "wrong_reduction": [float(pt[2])] + ci(red)}


def main():
    out, meta = sys.argv[1], json.load(open(sys.argv[2]))
    boot = {}
    per = [analyze_seed(meta, np.load(f), i + 1, boot) for i, f in enumerate(sys.argv[3:])]
    agg = {}
    for key in per[0]:
        if key == "_extra":
            continue
        agg[key] = {}
        for metric in per[0][key]:
            vals = np.array([p[key][metric] for p in per if key in p], float)
            agg[key][metric] = {"mean": float(np.nanmean(vals)), "std": float(np.nanstd(vals)), "seeds": vals.tolist()}
    rng = np.random.default_rng(0)
    bo = {"|".join(k): bootstrap(v, rng) for k, v in boot.items()}
    json.dump({"meta": {k: meta[k] for k in meta if k != "series"}, "n_series": len(meta["series"]), "results": agg,
               "extra": [p["_extra"] for p in per], "bootstrap": bo}, open(out, "w"), indent=1)
    print("wrote", out, len(agg), "keys", len(bo), "bootstrap sets")


if __name__ == "__main__":
    main()
