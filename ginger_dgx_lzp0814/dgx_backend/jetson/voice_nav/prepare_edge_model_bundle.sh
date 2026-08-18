#!/usr/bin/env bash
set -euo pipefail

# Export metadata and small, portable artifacts from DGX. GPU engines are
# deliberately rebuilt on Jetson against its JetPack/L4T runtime.
OUT=${1:-"$(pwd)/edge-model-bundle-$(date +%Y%m%d_%H%M%S)"}
mkdir -p "$OUT"/{manifest,models,reports}
cp model_manifest.json "$OUT/manifest/"
cp runtime.env.example config.ginger01.jetson203.json "$OUT/manifest/"
if [[ -f ../../orchestrator/commands.json ]]; then
  cp ../../orchestrator/commands.json "$OUT/manifest/"
fi

for candidate in \
  "${DGX_ASR_MODEL:-/home/nvidia/ginger-dgx-data/models/asr/sensevoice-small-int8}" \
  "${DGX_VLM_MODEL:-/home/nvidia/ginger-dgx-data/models/vlm/smolvlm-256m-int4}" \
  "${DGX_INTENT_MODEL:-/home/nvidia/ginger-dgx-data/models/intent/ginger_command_int8.onnx}"; do
  if [[ -e "$candidate" ]]; then
    cp -a "$candidate" "$OUT/models/"
  else
    printf 'not_found\t%s\n' "$candidate" >> "$OUT/reports/model_sources.tsv"
  fi
done

printf '%s\n' \
  'DGX source export only; no credentials or GPU-specific engine copied.' \
  'Build TensorRT engines on the target Jetson after checking JetPack/L4T.' \
  'VLA is excluded. Keep slam_toolbox and deterministic command routing enabled.' \
  > "$OUT/TRANSFER_POLICY.txt"
find "$OUT" -type f -print0 | sort -z | xargs -0 sha256sum > "$OUT/SHA256SUMS.txt"
echo "$OUT"
