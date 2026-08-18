#!/usr/bin/env bash
set -euo pipefail

DATASET_DIR="${1:?usage: preflight.sh DATASET_DIR}"
test -f "$DATASET_DIR/manifest.jsonl" || { echo "missing manifest.jsonl" >&2; exit 2; }
frames="$(find "$DATASET_DIR/images" -maxdepth 1 -type f -iname '*.jpg' | wc -l)"
(( frames >= 30 )) || { echo "only $frames images; at least 30 are required" >&2; exit 3; }
command -v nvidia-smi >/dev/null || { echo "NVIDIA runtime unavailable" >&2; exit 4; }
command -v ns-process-data >/dev/null || { echo "Nerfstudio tools unavailable" >&2; exit 5; }
command -v ns-train >/dev/null || { echo "Nerfstudio training unavailable" >&2; exit 6; }
echo "3DGS preflight passed with $frames images"
