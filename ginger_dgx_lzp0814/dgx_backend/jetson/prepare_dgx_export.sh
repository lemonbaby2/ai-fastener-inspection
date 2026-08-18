#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
OUT=${1:-"${ROOT}/release/ginger-jetson-edge-transfer-$(date +%Y%m%d_%H%M%S)"}
mkdir -p "${OUT}/project" "${OUT}/models" "${OUT}/reports"

rsync -a --delete \
  --exclude ".git" --exclude "__pycache__" --exclude "release" --exclude "data" \
  --exclude "datasets" --exclude ".env" --exclude "*.key" --exclude "*.pem" \
  "${ROOT}/" "${OUT}/project/"

docker version >"${OUT}/reports/dgx_docker_version.txt" 2>&1 || true
docker ps --format '{{.Names}}|{{.Image}}|{{.Status}}|{{.Ports}}' >"${OUT}/reports/dgx_containers.txt" 2>&1 || true
docker images --format '{{.Repository}}:{{.Tag}}|{{.ID}}|{{.Size}}' >"${OUT}/reports/dgx_images.txt" 2>&1 || true
nvidia-smi >"${OUT}/reports/dgx_nvidia_smi.txt" 2>&1 || true

for model in \
  /data/fleet/shared-models/yolo/best.engine \
  /home/nvidia/ginger-dgx-data/models/yolo/best.engine \
  /home/nvidia/ginger-dgx-data/models/intent/ginger_command_int8.onnx; do
  if [[ -f "${model}" ]]; then
    cp -a "${model}" "${OUT}/models/"
  fi
done

cat >"${OUT}/TRANSFER_POLICY.txt" <<'EOF'
GPU images from DGX are inventory-only. Rebuild them on Jetson against its exact JetPack/L4T base.
No secrets, tokens, SSH material, raw rosbags, or student submissions are included.
EOF

find "${OUT}" -type f -print0 | sort -z | xargs -0 sha256sum >"${OUT}/SHA256SUMS.txt"
tar -C "$(dirname "${OUT}")" -czf "${OUT}.tar.gz" "$(basename "${OUT}")"
sha256sum "${OUT}.tar.gz" >"${OUT}.tar.gz.sha256"
printf '%s\n' "${OUT}.tar.gz" "${OUT}.tar.gz.sha256"
