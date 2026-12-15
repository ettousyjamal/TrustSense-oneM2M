"""TrustSense-oneM2M core: data, gaps, SCR calibration and decision, baselines, metrics (numpy/pandas only).
Implements EXPERIMENT_PLAN.md exactly. Model calls live in ts_models.py."""
import gzip, io, zipfile, urllib.request
import numpy as np
try:
    import pandas as pd      # data loading and XGBoost lags only; the offline analysis does not need it
except ImportError:
    pd = None

L = 512                      # context length
HS = (1, 5, 10, 30)          # gap lengths = calibration regimes
ALPHA, N_MIN = 0.1, 50
DELTA, EPS = 0.25, 0.05
QL = (0.1, 0.5, 0.9)
SPLIT = (0.4, 0.2, 0.1, 0.3)  # train, calibration, validation, test
N_GAPS = {"cal": 100, "val": 50, "test": 200}
PHYS = {"temperature": (-40.0, 60.0), "humidity": (0.0, 100.0)}   # outdoor sensors (HTU21D range starts at -40 C)


# ---------------------------------------------------------------- data
MELB_URL = ("https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/microclimate-sensors-data/exports/csv"
            "?select=device_id,received_at,airtemperature,relativehumidity"
            "&where=received_at%3E%3D%222024-12-01%22%20and%20received_at%3C%222026-12-01%22&delimiter=%2C")
SCOM_MONTHS = ("2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06")
SCOM_URL = "https://archive.sensor.community/csv_per_month/{m}/{m}_htu21d.zip"
SCOM_MAX = 20                # sensors kept (highest joint coverage), conference-scale run


def quality(x, var):
    """Reason to drop a gridded series, or None: coverage < 50 % in any split, stuck (> 50 % of consecutive observed
    values identical) or saturated (> 10 % of observations at a physical limit)."""
    lo, hi = PHYS[var]
    b = split_bounds(len(x))
    if min(np.isfinite(x[a:z]).mean() for a, z in b.values()) < 0.5:
        return "coverage"
    v = x[np.isfinite(x)]
    if (np.diff(v) == 0).mean() > 0.5:
        return "stuck"
    if ((v <= lo + 0.01) | (v >= hi - 0.01)).mean() > 0.1:
        return "saturated"
    return None


DROPPED = {}


def _grid_series(df, key, cols, start, end, freq, period_s, prefix):
    """Per-device means on a regular grid; out-of-range values set to NaN; a device is kept only if all its
    variables pass quality(). Returns series and each kept device's minimum coverage."""
    grid = pd.date_range(start, end, freq=freq, inclusive="left")
    out, cov = {}, {}
    for dev, g in df.groupby(key):
        g = g.set_index("t").sort_index()
        ss = {}
        for col, var in cols:
            v = g[col].astype("float64"); lo, hi = PHYS[var]
            v[(v < lo) | (v > hi)] = np.nan
            ss[var] = v.resample(freq).mean().reindex(grid).values.astype("float64")
        why = [f"{var}:{r}" for var, x in ss.items() if (r := quality(x, var))]
        if why:
            DROPPED[f"{prefix}_{dev}"] = why
            continue
        cov[dev] = min(np.isfinite(x).mean() for x in ss.values())
        for var, x in ss.items():
            out[f"{prefix}_{var}_{dev}"] = (x, var, period_s)
    return out, cov


def load_melbourne(path_csv):
    d = pd.read_csv(path_csv, encoding="utf-8-sig")
    d["t"] = pd.to_datetime(d["received_at"], utc=True).dt.tz_localize(None)
    out, _ = _grid_series(d, "device_id", (("airtemperature", "temperature"), ("relativehumidity", "humidity")),
                          "2024-12-01", "2026-12-01", "15min", 900.0, "melb")
    return out


def load_scom(zip_paths):
    d = pd.concat([pd.read_csv(zipfile.ZipFile(p).open(zipfile.ZipFile(p).namelist()[0]), sep=";",
                               usecols=["sensor_id", "timestamp", "temperature", "humidity"]) for p in zip_paths])
    d["t"] = pd.to_datetime(d["timestamp"], errors="coerce"); d = d.dropna(subset=["t"])
    out, cov = _grid_series(d, "sensor_id", (("temperature", "temperature"), ("humidity", "humidity")),
                            SCOM_MONTHS[0] + "-01", "2026-07-01", "5min", 300.0, "scom")
    keep = {str(k) for k in sorted(cov, key=lambda k: (-cov[k], k))[:SCOM_MAX]}
    return {n: v for n, v in out.items() if n.split("_")[-1] in keep}


def load_intel(path_gz):
    df = pd.read_csv(path_gz, sep=r"\s+", header=None,
                     names=["date", "time", "epoch", "moteid", "temperature", "humidity", "light", "voltage"])
    df = df.dropna(subset=["moteid"])
    df["ts"] = pd.to_datetime(df["date"] + " " + df["time"], errors="coerce", format="mixed")
    df = df.dropna(subset=["ts"])
    out = {}
    grid = pd.date_range(df.ts.min().floor("5min"), df.ts.max().ceil("5min"), freq="5min")
    for var in ("temperature", "humidity"):
        lo, hi = PHYS[var]
        d = df[["ts", "moteid", var]].copy()
        d.loc[(d[var] < lo) | (d[var] > hi), var] = np.nan
        for mote, g in d.groupby("moteid"):
            s = g.set_index("ts")[var].resample("5min").mean().reindex(grid)
            if s.notna().mean() >= 0.5:
                out[f"intel_{var}_m{int(mote)}"] = (s.values.astype("float64"), var, 300.0)
    return out


def load_uci(path_zip):
    z = zipfile.ZipFile(path_zip)
    u = pd.read_csv(z.open([n for n in z.namelist() if n.endswith(".csv")][0]))
    out = {}
    for i in range(1, 10):
        out[f"uci_temperature_T{i}"] = (u[f"T{i}"].values.astype("float64"), "temperature", 600.0)
        out[f"uci_humidity_RH{i}"] = (u[f"RH_{i}"].values.astype("float64"), "humidity", 600.0)
    return out


def split_bounds(n):
    c = np.cumsum((0,) + SPLIT)
    return {k: (int(c[i] * n), int(c[i + 1] * n)) for i, k in enumerate(("train", "cal", "val", "test"))}


def series_stats(y, b):
    a, z = b["train"][0], b["cal"][1]
    seg = y[a:z]
    q75, q25 = np.nanpercentile(seg, [75, 25])
    tr = y[b["train"][0]:b["train"][1]]
    d = np.abs(np.diff(tr)); d = d[np.isfinite(d)]
    return {"S": float(max(q75 - q25, 1e-6)), "rho": float(np.percentile(d, 99.9)) if d.size else np.inf}


# ---------------------------------------------------------------- gaps
def sample_gaps(y, part, b, h, n, rng):
    """Gap starts t1 inside the part, all h targets observed, t1 >= L (context fits)."""
    a, z = b[part]
    a = max(a, L)
    cand = [t for t in range(a, z - h) if np.isfinite(y[t:t + h]).all()]
    if not cand:
        return []
    return sorted(rng.choice(cand, size=min(n, len(cand)), replace=False).tolist())


def mask_context(ctx, p, rng):
    """Extra missingness at rate p: half isolated values, half blocks of 5."""
    c = ctx.copy()
    if p <= 0:
        return c
    n = len(c); k = int(round(p * n))
    iso = rng.choice(n, size=k // 2, replace=False); c[iso] = np.nan
    nb = (k - k // 2) // 5
    for s in rng.choice(max(n - 5, 1), size=nb, replace=False):
        c[s:s + 5] = np.nan
    return c


# ---------------------------------------------------------------- SCR
def scores(lo, hi, y):
    return np.maximum(np.maximum(lo - y, y - hi), 0.0)


def conformal_q(s, alpha=ALPHA):
    s = np.sort(np.asarray(s)); n = s.size
    k = int(np.ceil((n + 1) * (1 - alpha)))
    return float(s[min(k, n) - 1]) if n else np.inf


def margins(cal_scores_by_h):
    """cal_scores_by_h: {h: array of step scores}. Returns {h: q_h}, pooled fallback below N_MIN."""
    pooled = conformal_q(np.concatenate([np.asarray(v) for v in cal_scores_by_h.values()]))
    return {h: (conformal_q(v) if len(v) >= N_MIN else pooled) for h, v in cal_scores_by_h.items()}, pooled


def drift_z(ctx, cal_means):
    m = np.nanmean(ctx[-48:]); mu, sd = np.mean(cal_means), np.std(cal_means) + 1e-9
    return (m - mu) / sd


def decide(lo, med, hi, q, S, var, rho, last_obs, z, tau, checks=True):
    """Per-step accept flags and reasons for one gap. Returns (accept bool[h], reason str[h], width[h])."""
    w = (hi - lo + 2 * q) / S
    acc = w <= tau
    reason = np.where(acc, "", "width")
    if checks:
        lo_b, hi_b = PHYS[var]
        prev = np.concatenate([[last_obs], med[:-1]])
        rate_ok = np.abs(med - prev) <= rho if np.isfinite(last_obs) else np.ones_like(med, bool)
        bound_ok = (med >= lo_b) & (med <= hi_b)
        drift_ok = abs(z) <= 3.0
        for ok, name in ((bound_ok, "bounds"), (rate_ok, "rate"), (np.full(med.shape, drift_ok), "drift")):
            reason = np.where(acc & ~ok, name, reason); acc = acc & ok
    return acc, reason, w


def choose_tau(w, wrong, grid=None, eps=EPS):
    """Largest tau whose selective risk (wrong among accepted) <= eps on validation."""
    w, wrong = np.asarray(w), np.asarray(wrong, bool)
    grid = np.unique(np.quantile(w, np.linspace(0.01, 1, 200))) if grid is None else grid
    best = None
    for t in grid:
        a = w <= t
        if a.sum() and wrong[a].mean() <= eps:
            best = t
    return float(best) if best is not None else float(grid[0] * 0.999)


# ---------------------------------------------------------------- baselines (causal)
def locf(ctx, h):
    f = ctx[np.isfinite(ctx)]
    return np.full(h, f[-1] if f.size else np.nan)


def ses(ctx, h):
    """Causal simple exponential smoothing; level fitted on the context (one-step SSE over a grid)."""
    x = ctx[np.isfinite(ctx)]
    if x.size < 3:
        return locf(ctx, h)
    a = np.linspace(0.05, 0.95, 19)
    l = np.full(a.shape, x[0]); sse = np.zeros_like(a)
    for v in x[1:]:
        sse += (v - l) ** 2; l = a * v + (1 - a) * l
    return np.full(h, l[np.argmin(sse)])


def lag_matrix(y, lags=48):
    X, t = [], []
    for i in range(lags, len(y)):
        w = y[i - lags:i + 1]
        if np.isfinite(w).all():
            X.append(w[:-1]); t.append(w[-1])
    return np.asarray(X), np.asarray(t)


def recursive_predict(model, ctx, h, lags=48):
    c = ctx.copy()
    f = c[np.isfinite(c)]
    c = pd.Series(c).ffill().bfill().values if f.size else c
    out = []
    for _ in range(h):
        p = float(model.predict(c[-lags:][None, :])[0]); out.append(p); c = np.append(c, p)
    return np.asarray(out)


def linear_offline(y, t1, h):
    """Offline: uses the first observed value after the gap (not available online)."""
    a = t1 - 1
    while a >= 0 and not np.isfinite(y[a]):
        a -= 1
    z = t1 + h
    while z < len(y) and not np.isfinite(y[z]):
        z += 1
    if a < 0 or z >= len(y):
        return np.full(h, np.nan)
    return np.interp(np.arange(t1, t1 + h), [a, z], [y[a], y[z]])


# ---------------------------------------------------------------- metrics
def summarize(err, wrong, acc, lo=None, hi=None, y=None, q=None):
    err, wrong, acc = map(np.asarray, (err, wrong, acc))
    r = {"n": int(err.size), "coverage_rec": float(acc.mean()),
         "risk": float(wrong[acc].mean()) if acc.any() else float("nan"),
         "mae_all": float(np.abs(err).mean()), "rmse_all": float(np.sqrt((err ** 2).mean())),
         "mae_acc": float(np.abs(err[acc]).mean()) if acc.any() else float("nan"),
         "wrong_accepted": int((wrong & acc).sum())}
    if lo is not None:
        lo, hi, y, q = map(np.asarray, (lo, hi, y, q))
        ins = (y >= lo - q) & (y <= hi + q)
        r["int_cov_all"] = float(ins.mean()); r["int_cov_acc"] = float(ins[acc].mean()) if acc.any() else float("nan")
    return r


def risk_coverage(w, wrong, n=101):
    o = np.argsort(w); wr = np.asarray(wrong, float)[o]
    k = np.arange(1, len(w) + 1)
    risk = np.cumsum(wr) / k; cov = k / len(w)
    idx = np.unique(np.linspace(0, len(w) - 1, n).astype(int))
    return {"coverage": cov[idx].tolist(), "risk": risk[idx].tolist(), "aurc": float(np.mean(risk))}
