#!/usr/bin/env bash
set -euo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
OUT="$ROOT/sim/_generated/verilog"

mkdir -p "$OUT"

echo "Running PolyWave digital Verilog suite"
echo "Repository: $ROOT"
echo "Output: $OUT"

iverilog -g2012 -Wall \
  -o "$OUT/tb_polywave_modes.vvp" \
  "$ROOT/sim/verilog/tb_polywave_modes.v" \
  "$ROOT/src/project.v"

(
  cd "$ROOT"
  vvp "$OUT/tb_polywave_modes.vvp"
)

echo "CSV: $OUT/polywave_modes.csv"
echo "Metrics: $OUT/digital_metrics.csv"
