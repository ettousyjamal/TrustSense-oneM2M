"""Calibrated parameters for one series (seed 1, Chronos-2, SCR) for the oneM2M run."""
import json, sys, numpy as np
from ts_analyze import regime, REG
from ts_core import margins
meta, npz, res, name, out = sys.argv[1:6]
meta = json.load(open(meta)); d = np.load(npz); r = json.load(open(res))["results"]
s = meta["series"][name]["sid"]; ds = name.split("_")[0]
m = (d["sid"] == s) & (d["part"] == "cal")
y, lo, hi = d["y"][m].astype(float), d["c_lo"][m].astype(float), d["c_hi"][m].astype(float)
sc = np.maximum(np.maximum(lo - y, y - hi), 0.0); rg = regime(d["k"][m])
qh, pooled = margins({k: sc[rg == k] for k in REG})
cm = d["cmean"][m & (d["k"] == 0)] if False else d["cmean"][(d["sid"] == s) & (d["part"] == "cal") & (d["k"] == 0)]
tau = r[f"{ds}|chronos2|scr_v2|test"]["tau"]["seeds"][0]   # final SCR rule (single tau, recent-past checks)
p = {"series": name, "q": {str(k): float(qh[k]) for k in REG}, "tau": float(tau), "cal_means": cm.astype(float).tolist(),
     "S": meta["series"][name]["S"], "rho": meta["series"][name]["rho"], "seed": 1, "model": "chronos2",
     "rule": "final", "m": meta["series"][name]["m"]}
json.dump(p, open(out, "w"), indent=1); print({k: v for k, v in p.items() if k != "cal_means"}, len(p["cal_means"]))
