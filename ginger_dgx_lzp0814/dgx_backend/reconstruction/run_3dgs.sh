#!/usr/bin/env bash
set -euo pipefail

DATASET_DIR="${1:?usage: run_3dgs.sh DATASET_DIR [OUTPUT_DIR]}"
OUTPUT_DIR="${2:-$DATASET_DIR/reconstruction}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREPARED_DIR="$OUTPUT_DIR/prepared"
IMAGE_DIR="$PREPARED_DIR/images"

if [[ ! -f "$DATASET_DIR/manifest.jsonl" ]]; then
  echo "missing dataset manifest: $DATASET_DIR/manifest.jsonl" >&2
  exit 2
fi
if ! command -v ns-process-data >/dev/null || ! command -v ns-train >/dev/null; then
  echo "Nerfstudio is not installed. Install a DGX-compatible Nerfstudio build before running 3DGS." >&2
  exit 3
fi

mkdir -p "$OUTPUT_DIR"
python3 "$ROOT/prepare_keyframes.py" "$DATASET_DIR" "$PREPARED_DIR" \
  --camera "${GS_CAMERA:-rgb}" \
  --min-translation "${GS_KEYFRAME_TRANSLATION_M:-0.12}" \
  --min-rotation-deg "${GS_KEYFRAME_ROTATION_DEG:-7}"

printf '{"state":"processing","pipeline":"nerfstudio-splatfacto"}\n' > "$OUTPUT_DIR/status.json"
ns-process-data images \
  --data "$IMAGE_DIR" \
  --output-dir "$OUTPUT_DIR/processed" \
  --matching-method exhaustive

ns-train splatfacto \
  --data "$OUTPUT_DIR/processed" \
  --output-dir "$OUTPUT_DIR/output" \
  --max-num-iterations "${GS_ITERATIONS:-30000}"

printf '{"state":"trained","pipeline":"nerfstudio-splatfacto","note":"export the validated checkpoint before publishing"}\n' > "$OUTPUT_DIR/status.json"
