#!/usr/bin/env bash
# Block (quietly) until a Kaggle kernel finishes, download its outputs, print ONE summary line.
# Usage: kwait.sh owner/kernel   (run in the background)
K=$1; N=${K#*/}; POLL=${POLL:-60}
until s=$(timeout 60 kaggle kernels status "$K" 2>&1); echo "$s" | grep -qE "KernelWorkerStatus\.(COMPLETE|ERROR|CANCEL)"; do sleep "$POLL"; done
D=$(dirname "$0")/../results/forecasts/$N; rm -rf "$D"; mkdir -p "$D"
timeout 300 kaggle kernels output "$K" -p "$D" >/dev/null 2>&1
echo "$N: $(echo "$s" | grep -oE 'COMPLETE|ERROR|CANCEL[A-Z_]*') | files: $(ls "$D" | wc -l)"
