# %% [markdown]
# TrustSense-oneM2M runner: gaps -> forecasts (Chronos-2, TimesFM-2.5) + causal baselines -> step-level arrays.
# Config via the CONFIG cell. Analysis (calibration, tau, decisions, metrics) is done offline in ts_analyze.py.

# %% CONFIG
DATASETS = __DATASETS__
SEEDS = __SEEDS__
TAG = "__TAG__"
RUN_MSTL = __RUN_MSTL__   # the paper: True for Melbourne and Sensor.Community seed 1, False for Sensor.Community seeds 2-3

# %%
import json, os, subprocess, time, urllib.request
subprocess.run("pip install -q 'chronos-forecasting==3.0.0' 'timesfm[torch]==3.0.2' 'statsforecast==2.1.1'", shell=True)
import numpy as np, pandas as pd, torch, xgboost as xgb
OUT = "/kaggle/working"

# %% core (inlined from ts_core.py at build time)
__CORE__

# %% data
os.makedirs("/kaggle/temp", exist_ok=True)
def fetch(url, p, tries=6):
    """Download with curl (retries, resume); accept only a complete file (size = Content-Length, valid zip)."""
    import zipfile
    for i in range(tries):
        subprocess.run(["curl", "-sSL", "--retry", "5", "--retry-all-errors", "--retry-delay", "5", "-C", "-", "-o", p, url])
        n = subprocess.run(["curl", "-sIL", url], capture_output=True, text=True).stdout.lower()
        n = [int(l.split(":")[1]) for l in n.splitlines() if l.startswith("content-length:")]
        if os.path.exists(p) and (not n or os.path.getsize(p) == n[-1]) and (not p.endswith(".zip") or zipfile.is_zipfile(p)):
            return p
        time.sleep(10 * (i + 1))
    raise RuntimeError(f"download failed: {url}")
series = {}
for d in DATASETS:
    if d == "melb":
        series.update(load_melbourne(fetch(MELB_URL, "/kaggle/temp/melb.csv")))
    elif d == "scom":
        series.update(load_scom([fetch(SCOM_URL.format(m=m), f"/kaggle/temp/scom_{m}.zip") for m in SCOM_MONTHS]))
names = sorted(series)
print(len(names), "series")

# %% models
from chronos import Chronos2Pipeline
import timesfm
chr_p = Chronos2Pipeline.from_pretrained("amazon/chronos-2", device_map="cuda")
tfm = timesfm.TimesFM_2p5_200M_torch.from_pretrained("google/timesfm-2.5-200m-pytorch")
tfm.compile(timesfm.ForecastConfig(max_context=L, max_horizon=64, normalize_inputs=True, per_core_batch_size=128,
                                   use_continuous_quantile_head=True, fix_quantile_crossing=True))


QL5 = (0.05, 0.1, 0.5, 0.9, 0.95)                # Chronos-2 also gives the 5-95 % interval (review M1)


def run_chronos(ctxs, h):
    lo, me, hi, l5, h95 = [], [], [], [], []
    for i in range(0, len(ctxs), 256):
        q, _ = chr_p.predict_quantiles([torch.tensor(c, dtype=torch.float32)[None, :] for c in ctxs[i:i + 256]],
                                       prediction_length=h, quantile_levels=list(QL5))
        for a in q:
            a = a[0].float().cpu().numpy()
            l5.append(a[:, 0]); lo.append(a[:, 1]); me.append(a[:, 2]); hi.append(a[:, 3]); h95.append(a[:, 4])
    return np.array(lo), np.array(me), np.array(hi), np.array(l5), np.array(h95)


def mstl_one(x, h, m):
    """Seasonal statistical baseline: MSTL (daily season) with an AutoETS trend, 80 % interval (review M3)."""
    import warnings; warnings.filterwarnings("ignore")
    from statsforecast.models import MSTL, AutoETS
    x = pd.Series(x).interpolate(limit_direction="both").values
    if not np.isfinite(x).all():
        return np.full((3, h), np.nan)
    f = MSTL(season_length=m, trend_forecaster=AutoETS(model="ZZN")).forecast(y=x, h=h, level=[80])
    return np.stack([f["lo-80"], f["mean"], f["hi-80"]])


def context_stats(ctx, m):
    """Recent-past drift z (mean day-over-day change of the last 48 values against its spread earlier in the same
    context) and a stuck flag (last 12 observed values identical). Both need no calibration history (review M4)."""
    d = ctx[m:] - ctx[:-m]
    a, b = d[-48:], d[:-48]
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    rz = float(a.mean() / (b.std() + 1e-9)) if a.size >= 12 and b.size >= 24 else 0.0
    f = ctx[np.isfinite(ctx)][-12:]
    return rz, float(f.size == 12 and np.ptp(f) == 0)


def run_timesfm(ctxs, h):
    lo, me, hi = [], [], []
    for i in range(0, len(ctxs), 256):
        _, q = tfm.forecast(horizon=h, inputs=[c.astype("float32") for c in ctxs[i:i + 256]])
        q = np.asarray(q)                         # [..., 10]: mean, q0.1 ... q0.9
        lo.append(q[:, :h, 1]); me.append(q[:, :h, 5]); hi.append(q[:, :h, 9])
    return np.concatenate(lo), np.concatenate(me), np.concatenate(hi)


def xgb_model(y, b):
    seg = y[b["train"][0]:b["train"][1]]
    f = pd.Series(seg).ffill().values                 # lags carried forward, as at prediction time
    X = np.lib.stride_tricks.sliding_window_view(f[:-1], 48); t = seg[48:]
    ok = np.isfinite(t) & np.isfinite(X).all(1); X, t = X[ok], t[ok]     # only observed targets
    t = t - X[:, -1]; X = X - X[:, -1:]          # change from the last value: trees cannot extrapolate levels
    m = xgb.XGBRegressor(n_estimators=200, max_depth=6, learning_rate=0.1, subsample=0.8, random_state=0,
                         tree_method="hist", device="cuda")
    m.fit(X, t); return m


def xgb_batch(m, ctxs, h, lags=48):
    C = np.array([pd.Series(c).ffill().bfill().values[-lags:] for c in ctxs], dtype="float64")
    out = []
    for _ in range(h):
        p = C[:, -1] + m.predict(C - C[:, -1:]); out.append(p); C = np.concatenate([C[:, 1:], p[:, None]], axis=1)
    return np.stack(out, 1)


# %% run
meta = {"tag": TAG, "datasets": DATASETS, "seeds": SEEDS, "series": {}, "versions": {
    "torch": torch.__version__, "xgboost": xgb.__version__, "numpy": np.__version__, "pandas": pd.__version__,
    "gpu": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]}}
t0 = time.time(); timing = {"chronos": 0.0, "timesfm": 0.0, "n_chronos": 0, "n_timesfm": 0}
for seed in SEEDS:
    cols = {k: [] for k in ("sid", "part", "h", "p", "gap", "k", "t1", "y", "last_obs", "cmean", "rz", "stuck",
                            "c_lo", "c_me", "c_hi", "c_l5", "c_h95", "t_lo", "t_me", "t_hi", "locf", "ses", "xgb", "lin",
                            "snaive", "ms_lo", "ms_me", "ms_hi")}
    gid = 0
    for sid, name in enumerate(names):
        y, var, period = series[name]
        b = split_bounds(len(y)); st = series_stats(y, b)
        m = int(round(86400 / period))               # samples per day
        wk = y[b["test"][0] - 7 * m:b["test"][0]]     # 7 days before the test part (cold-start scale, review M5)
        q75, q25 = np.nanpercentile(wk, [75, 25]); dw = np.abs(np.diff(wk)); dw = dw[np.isfinite(dw)]
        meta["series"][name] = {"sid": sid, "var": var, "period_s": period, "n": len(y), **st, "m": m,
                                "S7": float(max(q75 - q25, 1e-6)), "rho7": float(np.percentile(dw, 99.9)),
                                "test_start": b["test"][0], "test_end": b["test"][1],
                                "alarm_thr": float(np.nanpercentile(y[b["train"][0]:b["train"][1]], 95))}
        rng = np.random.default_rng(1000 * seed + sid)
        mdl = xgb_model(y, b)
        jobs = []   # (part, h, p, t1, ctx)
        for part in ("cal", "val", "test"):
            for h in HS:
                for t1 in sample_gaps(y, part, b, h, N_GAPS[part], rng):
                    jobs.append((part, h, 0.0, t1, y[t1 - L:t1].copy()))
        test10 = [j for j in jobs if j[0] == "test" and j[1] == 10]
        for p in (0.05, 0.15, 0.30):
            for (_, h, _, t1, ctx) in test10:
                jobs.append(("rob", h, p, t1, mask_context(ctx, p, rng)))
        # review M6c: test gaps that start right after a natural dropout (separate random stream; the gaps above
        # are drawn exactly as in the first run)
        rng2 = np.random.default_rng(7_000_000 + 1000 * seed + sid)
        a0, z0 = b["test"]
        for h in HS:
            cand = [t for t in range(max(a0, L + 1), z0 - h) if not np.isfinite(y[t - 1]) and np.isfinite(y[t:t + h]).all()]
            for t1 in sorted(rng2.choice(cand, size=min(N_GAPS["test"], len(cand)), replace=False).tolist()) if cand else []:
                jobs.append(("adj", h, 0.0, t1, y[t1 - L:t1].copy()))
        # MSTL on every job except the context-loss ones (CPU, 4 processes)
        from joblib import Parallel, delayed
        ms_idx = [i for i, j in enumerate(jobs) if j[0] != "rob"] if RUN_MSTL else []
        tm0 = time.time()
        ms_out = Parallel(n_jobs=4, backend="loky")(delayed(mstl_one)(y[jobs[i][3] - 4 * m:jobs[i][3]], jobs[i][1], m) for i in ms_idx)
        ms = {i: o for i, o in zip(ms_idx, ms_out)}
        timing["mstl"] = timing.get("mstl", 0.0) + time.time() - tm0; timing["n_mstl"] = timing.get("n_mstl", 0) + len(ms_idx)
        for h in HS:
            Ji = [i for i, j in enumerate(jobs) if j[1] == h]
            J = [jobs[i] for i in Ji]
            if not J:
                continue
            ctxs = [j[4] for j in J]
            ta = time.time(); clo, cme, chi, cl5, ch95 = run_chronos(ctxs, h); timing["chronos"] += time.time() - ta; timing["n_chronos"] += len(J)
            ta = time.time(); tlo, tme, thi = run_timesfm(ctxs, h); timing["timesfm"] += time.time() - ta; timing["n_timesfm"] += len(J)
            xp = xgb_batch(mdl, ctxs, h)
            for i, (part, _, p, t1, ctx) in enumerate(J):
                fin = ctx[np.isfinite(ctx)]
                lo_, se_ = locf(ctx, h), ses(ctx, h)
                li = linear_offline(y, t1, h)
                sn = np.array([ctx[-m + k] for k in range(h)]); sn = np.where(np.isfinite(sn), sn, lo_)   # 24 h lag
                mo = ms.get(Ji[i], np.full((3, h), np.nan))
                rz, stk = context_stats(ctx, m)
                for k in range(h):
                    for c, v in (("sid", sid), ("part", part), ("h", h), ("p", p), ("gap", gid), ("k", k), ("t1", t1),
                                 ("y", y[t1 + k]), ("last_obs", fin[-1] if fin.size else np.nan),
                                 ("cmean", np.nanmean(ctx[-48:])), ("rz", rz), ("stuck", stk),
                                 ("c_lo", clo[i, k]), ("c_me", cme[i, k]), ("c_hi", chi[i, k]),
                                 ("c_l5", cl5[i, k]), ("c_h95", ch95[i, k]),
                                 ("t_lo", tlo[i, k]), ("t_me", tme[i, k]), ("t_hi", thi[i, k]),
                                 ("locf", lo_[k]), ("ses", se_[k]), ("xgb", xp[i, k]), ("lin", li[k]),
                                 ("snaive", sn[k]), ("ms_lo", mo[0, k]), ("ms_me", mo[1, k]), ("ms_hi", mo[2, k])):
                        cols[c].append(v)
                gid += 1
        print(seed, name, len(jobs), "gaps", round(time.time() - t0), "s", flush=True)
    arr = {k: (np.array(v, dtype="U4") if k == "part" else np.array(v, dtype="float32" if k not in ("sid", "h", "gap", "k", "t1") else "int32"))
           for k, v in cols.items()}
    np.savez_compressed(f"{OUT}/steps_{TAG}_s{seed}.npz", **arr)
meta["timing"] = timing; meta["wall_s"] = round(time.time() - t0)
json.dump(meta, open(f"{OUT}/meta_{TAG}.json", "w"), indent=1)
print("done", meta["wall_s"], "s")
