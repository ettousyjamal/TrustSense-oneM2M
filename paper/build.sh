#!/usr/bin/env bash
# Build main.pdf, then delete every LaTeX log and auxiliary file.
set -e
cd "$(dirname "$0")"
pdflatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
bibtex main >/dev/null || true
pdflatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
pdflatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
rm -f main.aux main.log main.out main.bbl main.blg main.toc main.lof main.lot main.synctex.gz main.fls main.fdb_latexmk
echo "Built main.pdf"
