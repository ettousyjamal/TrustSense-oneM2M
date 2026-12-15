#!/usr/bin/env bash
# Regenerate every table, the Fig. 2 data and every number quoted in the paper from results/,
# and compare with the files in paper/tables/. Standard library only. Run from the repository root.
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
python3 scripts/make_tables_v2.py "$T/table2_rows.tex" "$T/table3_rows.tex" >/dev/null
python3 scripts/make_results_text.py "$T/results_macros.tex" >/dev/null
python3 scripts/make_fig2.py "$T/fig2.tex" >/dev/null
ok=1
for f in table2_rows.tex table3_rows.tex results_macros.tex fig2.tex; do
  if cmp -s "$T/$f" "paper/tables/$f"; then echo "identical  $f"; else echo "DIFFERENT  $f"; ok=0; fi
done
[ $ok = 1 ] && echo "ALL OK" || { echo "MISMATCH"; exit 1; }
