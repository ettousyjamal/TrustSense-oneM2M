"""One self-contained .tex for submission: numbers written in (macros from tables/results_macros.tex expanded),
Fig. 2 pgfplots code and the bibliography (main.bbl from a LaTeX build) included. Needs only uruae.sty and
figure01.pdf to compile with pdflatex (no bibtex).
Usage (paper root, after a full build that left main.bbl): python3 code/scripts/make_single_tex.py main.bbl OUT.tex"""
import re, sys

bbl, out = sys.argv[1:3]
s = open("main.tex").read()
mac = dict(re.findall(r"\\newcommand\{\\(r[A-Za-z]+)\}\{(.*)\}", open("tables/results_macros.tex").read()))

s = s.replace("\\input{tables/results_macros.tex}\n", "")
s = s.replace("\\bstctlcite{bstctl}\n", "")
s = s.replace("\\input{tables/fig2.tex}", "%\n" + open("tables/fig2.tex").read().strip() + "%\n")
s = re.sub(r"(?m)^%TABLE[23](BEGIN|END)\n", "", s)
missing = set()


def rep(m):
    k = m.group(1)
    if k not in mac:
        missing.add(k); return m.group(0)
    return mac[k]


s = re.sub(r"\\(r[A-Z][A-Za-z]*)(?![A-Za-z])", rep, s)
b = open(bbl).read()
s = re.sub(r"\\bibliographystyle\{IEEEtran\}\s*\\bibliography\{references\}", lambda m: b.strip(), s)
assert "\\bibliography{" not in s and "\\input{" not in s, "unresolved input"
if missing:
    sys.exit("unknown macros: " + ", ".join(sorted(missing)))
open(out, "w").write(s)
print("wrote", out, len(s.splitlines()), "lines")
