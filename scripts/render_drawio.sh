#!/usr/bin/env bash
# Render a local .drawio file to vector PDF (+600-dpi PNG) using the draw.io engine bundled
# in the local VS Code extension (hediet.vscode-drawio) and headless Chrome. Fully offline.
# Usage: render_drawio.sh input.drawio output_basename
set -euo pipefail
IN=$(realpath "$1"); OUT=$(realpath -m "$2")
WEB=$(ls -d ~/.vscode/extensions/hediet.vscode-drawio-*/drawio/src/main/webapp | tail -1)
TMP=$(mktemp -d)
python3 -I - "$IN" "$WEB" "$TMP/page.html" <<'PY'
import sys, json, html
xml=open(sys.argv[1]).read(); web=sys.argv[2]
page=f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<style>@page {{ margin:0; size: 1600px 1600px }} html,body {{ margin:0; padding:0; background:#fff }}</style>
<script src="file://{web}/js/export-init.js"></script>
<script src="file://{web}/js/app.min.js"></script>
<script src="file://{web}/js/stencils.min.js"></script>
<script src="file://{web}/js/shapes-14-6-5.min.js"></script>
<script src="file://{web}/js/export.js"></script>
</head><body><script>
window.addEventListener('load', function(){{ render({{xml: {json.dumps(xml)}, format:'pdf', border:6, scale:1, bg:'#ffffff', theme:'light'}}); }});
</script></body></html>"""
open(sys.argv[3],'w').write(page)
PY
google-chrome --headless=new --disable-gpu --no-sandbox --allow-file-access-from-files \
  --virtual-time-budget=20000 --no-pdf-header-footer --print-to-pdf="$TMP/raw.pdf" "file://$TMP/page.html" 2>/dev/null
# Chrome sometimes emits blank pages before the drawing: keep the page with the most text
N=$(pdfinfo "$TMP/raw.pdf" | awk '/^Pages:/{print $2}'); BEST=1; BL=-1
for p in $(seq 1 "$N"); do L=$(pdftotext -f $p -l $p "$TMP/raw.pdf" - | wc -c); [ "$L" -gt "$BL" ] && { BL=$L; BEST=$p; }; done
pdfseparate -f $BEST -l $BEST "$TMP/raw.pdf" "$TMP/one.pdf"
pdfcrop --margins 2 "$TMP/one.pdf" "$OUT.pdf" >/dev/null
# PNG preview only on request (folder keeps .drawio + .pdf)
if [ "${PNG:-0}" = 1 ]; then pdftoppm -r 600 -png -singlefile "$OUT.pdf" "$OUT"; fi
rm -rf "$TMP"
echo "wrote $OUT.pdf"
