"""Fig. 2: what happens to the hidden test readings under each method.
Each bar splits all hidden readings into filled-and-correct, filled-but-wrong and left unavailable;
the number at the right is the share of filled readings that are wrong (selective risk).
Values: seed means from results/res2_*.json (Chronos-2 unless stated; MSTL on Sensor.Community: seed 1).
Usage: python3 code/scripts/make_fig2.py tables/fig2.tex"""
import json, sys

ROWS = [  # (result key, label); first row is drawn at the top
    ("chronos2|no_abstain", "No abstention"),
    ("chronos2|global_raw", "Raw width, one threshold"),
    ("chronos2|raw_regime", "Raw width, per horizon"),
    ("chronos2|scr_v2", r"\textbf{SCR (ours)}"),
    ("chronos2|loso", "SCR, new sensor"),
    ("mstl|scr_v2", "MSTL with SCR rule"),
]
DS = (("melb", "Melbourne"), ("scom", "Sensor.Community"))
n = len(ROWS)


def shares(x):
    cov = 100 * x["coverage_rec"]["mean"]
    wrong = 100 * x["wrong_accepted"]["mean"] / x["n"]["mean"]
    return cov - wrong, wrong, 100 - cov, 100 * x["risk"]["mean"]


L = [r"\definecolor{fig2ok}{RGB}{52,101,164}\definecolor{fig2bad}{RGB}{204,51,17}", r"\begin{tikzpicture}",
     r"\begin{groupplot}[group style={group size=2 by 1, horizontal sep=3.7cm, y descriptions at=edge left},",
     r"  width=5.6cm, height=2.7cm, scale only axis, xbar stacked, /pgf/bar width=7pt, xmin=0, xmax=100,",
     r"  ymin=0.4, ymax=%d.6, ytick={1,...,%d}, yticklabels={%s}," % (n, n, ",".join("{%s}" % l for _, l in reversed(ROWS))),
     r"  xtick={0,20,40,60,80,100}, xticklabel={\pgfmathprintnumber{\tick}\%}, xlabel={share of hidden readings},",
     r"  tick label style={font=\footnotesize}, label style={font=\footnotesize}, title style={font=\footnotesize\bfseries},",
     r"  axis line style={gray!60}, tick style={gray!60}, ytick style={draw=none}, xmajorgrids, grid style={gray!20},",
     r"  clip=false, every axis plot/.append style={draw=white, line width=0.4pt}]"]
for gi, (ds, name) in enumerate(DS):
    r = {k.split("|", 1)[1]: v for k, v in json.load(open(f"results/res2_{ds}.json"))["results"].items()
         if k.startswith(ds + "|")}
    S = [shares(r[f"{k}|test"]) for k, _ in ROWS]
    leg = ", legend to name=fig2leg, legend columns=3, legend style={font=\\footnotesize, draw=none, column sep=8pt}" if gi == 0 else ""
    L.append(r"\nextgroupplot[title={%s}%s]" % (name, leg))
    for j, (col, lab) in enumerate((("fig2ok", "filled, correct"), ("fig2bad", "filled, wrong"),
                                     ("gray!25", "left unavailable"))):
        c = " ".join(f"({S[i][j]:.2f},{n-i})" for i in range(n))
        L.append(r"\addplot[fill=%s] coordinates {%s};" % (col, c))
        if gi == 0:
            L.append(r"\addlegendentry{%s}" % lab)
    L.append(r"\node[font=\footnotesize\itshape, anchor=south, align=center, inner sep=1pt] at (axis cs:116,%d.62) {filled};" % n)
    L.append(r"\node[font=\footnotesize\itshape, anchor=south, align=center, inner sep=1pt] at (axis cs:141,%d.62) {wrong among\\filled ($\le$5\%%)};" % n)
    for i in range(n):
        st = r"\bfseries" if ROWS[i][0] == "chronos2|scr_v2" else ""
        cov = S[i][0] + S[i][1]
        L.append(r"\node[font=\footnotesize%s, anchor=east] at (axis cs:124,%d) {%s\%%};" % (st, n - i, "100" if cov > 99.95 else "%.1f" % cov))
        L.append(r"\node[font=\footnotesize%s, anchor=east] at (axis cs:148,%d) {%.1f\%%};" % (st, n - i, S[i][3]))
L += [r"\end{groupplot}",
      r"\node[anchor=south] at ($(group c1r1.north)!0.5!(group c2r1.north)+(0,0.55cm)$) {\pgfplotslegendfromname{fig2leg}};",
      r"\end{tikzpicture}"]
open(sys.argv[1], "w").write("\n".join(L) + "\n")
print("wrote", sys.argv[1])
