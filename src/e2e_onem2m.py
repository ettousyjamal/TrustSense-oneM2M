"""End-to-end oneM2M test on ACME (run on the VM, CPU only).

Sensor AE   : replays one series at 1 reading per pei into a <timeSeries> with missing-data
              detection (mdd) on, skipping the injected gaps.
Recovery AE : subscribes to the <timeSeries> with event type 8 (missing data points, nct=5) and
              event type 3 (child created, to keep its context buffer), forecasts 30 steps once
              per gap with Chronos-2, applies the SCR decision and writes a provenance record to
              its <container> "estimates".

usage: python e2e_onem2m.py DATA.zip SERIES OUT.json [PARAMS.json]
PARAMS.json (from ts_analyze): {"q": {"1":..,"2":..,"3":..,"4":..}, "tau": ..} for this series/model.
Without it, q=0 and tau=inf (protocol and latency dry run; decisions not meaningful).
"""
import json, os, queue, resource, sys, threading, time, uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np, requests, torch
from ts_core import L, PHYS, DELTA, load_uci, load_melbourne, split_bounds, series_stats, drift_z, decide

CSE = "http://127.0.0.1:8080"
PEI, PEID, MDT = 1000, 250, 500          # ms
H_MAX, NPORT = 30, 9000
GAPS = [1] * 6 + [5] * 6 + [10] * 6 + [30] * 2
N_REPLAY = 600

torch.set_num_threads(2)
S_ = requests.Session()


def req(method, path, orig, ty=None, body=None, params=None):
    h = {"X-M2M-Origin": orig, "X-M2M-RI": uuid.uuid4().hex[:12], "X-M2M-RVI": "4", "Accept": "application/json"}
    if ty: h["Content-Type"] = f"application/json;ty={ty}"
    r = S_.request(method, CSE + path, headers=h, data=json.dumps(body) if body else None, params=params, timeout=10)
    if r.status_code >= 300: raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:300]}")
    return r.json() if r.text else {}


def iso(t): return datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%dT%H%M%S,%f")
def unix(s): return datetime.strptime(s, "%Y%m%dT%H%M%S,%f").replace(tzinfo=timezone.utc).timestamp()


def regime(k): return 1 if k == 1 else 2 if k <= 5 else 3 if k <= 10 else 4


def context_stats(ctx, m):
    """Same as ts_run.context_stats: recent-past drift z and stuck flag of a context (final SCR checks)."""
    d = ctx[m:] - ctx[:-m]
    a, b = d[-48:], d[:-48]
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    rz = float(a.mean() / (b.std() + 1e-9)) if a.size >= 12 and b.size >= 24 else 0.0
    f = ctx[np.isfinite(ctx)][-12:]
    return rz, bool(f.size == 12 and np.ptp(f) == 0)


def decide_final(lo, me, hi, q, S, var, rho, prev, rz, stuck, tau):
    """Final SCR rule (review round 2): calibrated width <= tau of the horizon regime, physical bounds, rate,
    recent-past drift |rz| <= 3 and not stuck. Returns (accept, reason, width)."""
    w = (hi - lo + 2 * q) / S
    lo_b, hi_b = PHYS[var]
    for ok, name in ((w <= tau, "width"), (lo_b <= me <= hi_b, "bounds"), (abs(me - prev) <= rho, "rate"),
                     (abs(rz) <= 3.0, "drift"), (not stuck, "stuck")):
        if not ok:
            return False, name, w
    return True, "", w


class Recovery:
    def __init__(self, hist, t0, stats, params, var, pipe):
        self.v = {i - len(hist): float(x) for i, x in enumerate(hist)}   # index -> value (NaN if missing)
        self.t0, self.st, self.p, self.var, self.pipe = t0, stats, params, var, pipe
        self.cache, self.q, self.log, self.lock = {}, queue.Queue(), [], threading.Lock()

    def idx(self, t): return int(round((t - self.t0) * 1000 / PEI))

    def on_notify(self, body, t_rx):
        sgn = body.get("m2m:sgn", {})
        if sgn.get("vrq"): return
        net, rep = sgn.get("nev", {}).get("net"), sgn.get("nev", {}).get("rep", {})
        if net == 3 and "m2m:tsi" in rep:
            tsi = rep["m2m:tsi"]
            with self.lock: self.v[self.idx(unix(tsi["dgt"]))] = float(tsi["con"])
        elif net == 8:
            for d in rep.get("m2m:tsn", {}).get("mdlt", []):
                self.q.put((self.idx(unix(d)), unix(d), t_rx))

    def worker(self):
        while True:
            it = self.q.get()
            if it is None: return
            i, t_exp, t_rx = it
            t1, c1 = time.perf_counter(), time.process_time()
            with self.lock:
                self.v[i] = np.nan
                j = max(k for k, x in self.v.items() if k < i and np.isfinite(x))   # last observation
                ctx = np.array([self.v.get(k, np.nan) for k in range(j - L + 1, j + 1)])
            k = i - j
            if k > H_MAX:
                rec = {"status": "abstain", "reason": "horizon", "h": k}
            else:
                if j not in self.cache:
                    tm = time.perf_counter()
                    qs, _ = self.pipe.predict_quantiles([torch.tensor(ctx, dtype=torch.float32)[None, :]],
                                                        prediction_length=H_MAX, quantile_levels=[0.1, 0.5, 0.9])
                    a = qs[0][0].float().numpy()
                    z = context_stats(ctx, self.p["m"]) if self.p.get("rule") == "final" else drift_z(ctx, self.st["cal_means"])
                    self.cache[j] = (a, time.perf_counter() - tm, z)
                a, t_model, z = self.cache[j]
                lo, me, hi = a[k - 1]
                qr = float(self.p["q"][str(regime(k))])
                prev = ctx[-1] if k == 1 else a[k - 2, 1]
                if self.p.get("rule") == "final":
                    tau = self.p["tau"][str(regime(k))] if isinstance(self.p["tau"], dict) else self.p["tau"]
                    ok, why1, w1 = decide_final(lo, me, hi, qr, self.st["S"], self.var, self.st["rho"], prev, z[0], z[1], tau)
                    acc, why, w = np.array([ok]), np.array([why1]), np.array([w1])
                else:
                    acc, why, w = decide(np.array([lo]), np.array([me]), np.array([hi]), qr, self.st["S"], self.var,
                                         self.st["rho"], prev, z, self.p["tau"])
                rec = {"status": "accept" if acc[0] else "abstain", "reason": str(why[0]) or None, "h": k,
                       "est": float(me) if acc[0] else None, "lo": float(lo - qr), "hi": float(hi + qr),
                       "w": float(w[0]), "med": float(me), "model": "chronos-2", "ctx_end": iso(self.t0 + j * PEI / 1000)}
            rec["dgt"] = iso(t_exp)
            tc = time.perf_counter()
            req("POST", "/cse-in/recoveryAE/estimates", "CrecoveryAE", 4, {"m2m:cin": {"cnf": "application/json:0", "con": json.dumps(rec)}})
            t_done = time.time()
            self.log.append({"i": i, "h": k, "status": rec["status"], "reason": rec.get("reason"),
                             "detect_s": t_rx - t_exp, "proc_s": time.perf_counter() - t1,
                             "cpu_s": time.process_time() - c1, "create_s": time.perf_counter() - tc,
                             "e2e_s": t_done - t_exp, "model_s": self.cache[j][1] if k <= H_MAX else None,
                             "first_in_gap": k == 1, "est": rec.get("est"), "med": rec.get("med")})


def main():
    zp, sid, out = sys.argv[1:4]
    params = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else {"q": {str(r): 0.0 for r in (1, 2, 3, 4)}, "tau": float("inf"), "dry": True}
    y, var, _ = (load_melbourne(zp) if sid.startswith("melb") else load_uci(zp))[sid]
    b = split_bounds(len(y)); st = series_stats(y, b)
    if "cal_means" in params:                     # calibrated run: same statistics as the offline analysis
        st.update(S=params["S"], rho=params["rho"], cal_means=params["cal_means"])
    else:
        cal = y[b["cal"][0]:b["cal"][1]]
        st["cal_means"] = [float(np.nanmean(cal[s - 48:s])) for s in range(48, len(cal), 24)]
    a0 = b["test"][0] + L
    hist, stream = y[a0 - L:a0], y[a0:a0 + N_REPLAY]
    nat = {i for i in range(N_REPLAY) if not np.isfinite(stream[i])}      # real sensor dropouts, also replayed

    rng = np.random.default_rng(1)
    miss, pos = set(), 20
    for h in rng.permutation(GAPS):
        while not np.isfinite(stream[pos:pos + h]).all() or any(j in nat for j in range(pos - 1, pos + h + 1)):
            pos += 1
        miss.update(range(pos, pos + h)); pos += h + int(rng.integers(8, 15))
    assert pos < N_REPLAY, pos

    from chronos import Chronos2Pipeline
    tl = time.perf_counter(); pipe = Chronos2Pipeline.from_pretrained("amazon/chronos-2", device_map="cpu")
    t_load = time.perf_counter() - tl
    # check: step k of a 30-step forecast equals step k of a k-step forecast
    c = torch.tensor(hist, dtype=torch.float32)[None, :]
    q30 = pipe.predict_quantiles([c], prediction_length=30, quantile_levels=[0.1, 0.5, 0.9])[0][0][0].numpy()
    q10 = pipe.predict_quantiles([c], prediction_length=10, quantile_levels=[0.1, 0.5, 0.9])[0][0][0].numpy()
    horizon_check = float(np.abs(q30[:10] - q10).max())

    for ae in ("recoveryAE", "sensorAE"):
        try: req("DELETE", f"/cse-in/{ae}", "CAdmin")
        except RuntimeError: pass
    t0 = np.ceil(time.time()) + 5.0
    rec = Recovery(hist, t0, st, params, var, pipe)

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            t_rx = time.time(); body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
            self.send_response(200); self.send_header("X-M2M-RSC", "2000"); self.send_header("X-M2M-RI", self.headers.get("X-M2M-RI", "")); self.send_header("Content-Length", "0"); self.end_headers()
            rec.on_notify(body, t_rx)
        def log_message(self, *a): pass

    srv = ThreadingHTTPServer(("127.0.0.1", NPORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    wk = threading.Thread(target=rec.worker, daemon=True); wk.start()

    req("POST", "/cse-in", "CsensorAE", 2, {"m2m:ae": {"rn": "sensorAE", "api": "Nsensor", "rr": False, "srv": ["4"]}})
    req("POST", "/cse-in/sensorAE", "CsensorAE", 29, {"m2m:ts": {"rn": "measured", "pei": PEI, "peid": PEID, "mdt": MDT, "mdd": True, "mdn": 1000, "mni": 5000}})
    req("POST", "/cse-in", "CrecoveryAE", 2, {"m2m:ae": {"rn": "recoveryAE", "api": "Ntrustsense", "rr": True, "srv": ["4"], "poa": [f"http://127.0.0.1:{NPORT}"]}})
    req("POST", "/cse-in/recoveryAE", "CrecoveryAE", 3, {"m2m:cnt": {"rn": "estimates", "mni": 5000}})
    req("POST", "/cse-in/sensorAE/measured", "CrecoveryAE", 23, {"m2m:sub": {"rn": "missing", "nu": ["/id-in/CrecoveryAE"], "nct": 5, "enc": {"net": [8], "md": {"num": 1, "dur": "PT60S"}}}})
    req("POST", "/cse-in/sensorAE/measured", "CrecoveryAE", 23, {"m2m:sub": {"rn": "arrivals", "nu": ["/id-in/CrecoveryAE"], "nct": 1, "enc": {"net": [3]}}})

    late = 0
    for i, x in enumerate(stream):
        t = t0 + i * PEI / 1000
        time.sleep(max(0.0, t - time.time()))
        if i in miss or i in nat: continue
        if time.time() - t > PEID / 1000: late += 1
        req("POST", "/cse-in/sensorAE/measured", "CsensorAE", 30, {"m2m:tsi": {"dgt": iso(t), "con": f"{x:.4f}"}})
    time.sleep(5)
    while not rec.q.empty(): time.sleep(1)
    time.sleep(2); rec.q.put(None); wk.join()

    got = {r["i"] for r in rec.log if r["i"] < N_REPLAY}   # later ones: stream ended, not a gap
    allm = miss | nat
    est = req("GET", "/cse-in/recoveryAE/estimates", "CrecoveryAE", params={"rcn": 4})
    n_cin = len(est.get("m2m:cnt", {}).get("m2m:cin", []))
    ts = req("GET", "/cse-in/sensorAE/measured", "CsensorAE")["m2m:ts"]
    for ae in ("recoveryAE", "sensorAE"): req("DELETE", f"/cse-in/{ae}", "CAdmin")
    srv.shutdown()

    lg = rec.log
    def pct(key, sel=lambda r: True):
        v = np.array([r[key] for r in lg if sel(r) and r[key] is not None]);
        return {"n": int(v.size), "median": float(np.median(v)), "p95": float(np.percentile(v, 95)), "max": float(v.max())} if v.size else None
    res = {"series": sid, "dry_run": bool(params.get("dry")), "n_replay": N_REPLAY, "gaps": GAPS, "n_missing_injected": len(miss),
           "n_natural_missing": len(nat), "n_notified": len(got), "n_after_stream_end": sum(r["i"] >= N_REPLAY for r in rec.log),
           "true_pos": len(got & allm), "false_pos": len(got - allm), "missed": len(allm - got),
           "ts_mdc": ts.get("mdc"), "n_estimates_stored": n_cin, "late_writes": late,
           "accepted": sum(r["status"] == "accept" for r in lg), "abstained": sum(r["status"] == "abstain" for r in lg),
           "injected_accepted": sum(r["status"] == "accept" for r in lg if r["i"] in miss),
           "injected_wrong_accepted": sum(r["status"] == "accept" and abs(r["est"] - stream[r["i"]]) > DELTA * st["S"] for r in lg if r["i"] in miss),
           "injected_wrong_if_all_released": sum(r["med"] is not None and abs(r["med"] - stream[r["i"]]) > DELTA * st["S"] for r in lg if r["i"] in miss),
           "detect_s": pct("detect_s"), "e2e_s": pct("e2e_s"), "proc_first_in_gap_s": pct("proc_s", lambda r: r["first_in_gap"]),
           "proc_cached_s": pct("proc_s", lambda r: not r["first_in_gap"]), "cpu_first_in_gap_s": pct("cpu_s", lambda r: r["first_in_gap"]),
           "model_s": pct("model_s", lambda r: r["first_in_gap"]), "create_s": pct("create_s"),
           "model_load_s": t_load, "horizon_check_maxabs": horizon_check, "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
           "pei_ms": PEI, "peid_ms": PEID, "mdt_ms": MDT, "torch": torch.__version__, "log": lg}
    conv = lambda o: o.item() if hasattr(o, "item") else str(o)       # numpy scalars
    print(json.dumps({k: v for k, v in res.items() if k != "log"}, indent=1, default=conv), flush=True)
    json.dump(res, open(out, "w"), indent=1, default=conv)


if __name__ == "__main__":
    main()
