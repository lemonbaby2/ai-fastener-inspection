#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
MEM_KB=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
[[ $(uname -m) == aarch64 ]] || { echo "Jetson installer requires aarch64"; exit 2; }
(( MEM_KB >= 7000000 )) || { echo "At least 7 GB physical memory is required"; exit 2; }
command -v docker >/dev/null || { echo "Docker is missing. Install the JetPack-matched NVIDIA container runtime first."; exit 3; }
docker compose version >/dev/null || { echo "Docker Compose v2 is required"; exit 3; }

if [[ ! -f "${ROOT}/jetson/.env.jetson" ]]; then
  cp "${ROOT}/jetson/.env.jetson.example" "${ROOT}/jetson/.env.jetson"
fi

python3 "${ROOT}/jetson/make_jetson_config.py"
DATA_ROOT=${EDGE_DATA_ROOT:-"${HOME}/ginger-edge-data"}
mkdir -p "${DATA_ROOT}"/{logs,course,media,models,rosbags}

if (( MEM_KB < 14000000 )); then
  echo "Detected an 8 GB memory profile. AI services are installed but remain profile-gated."
  echo "Run only one heavy service at a time; keep the DGX fallback enabled."
else
  echo "Detected a 16 GB memory profile. YOLO and one language service may run together."
fi

cd "${ROOT}"
docker compose --env-file jetson/.env.jetson -f jetson/docker-compose.jetson.yaml build dashboard vla-gateway
docker compose --env-file jetson/.env.jetson -f jetson/docker-compose.jetson.yaml up -d dashboard vla-gateway

for attempt in $(seq 1 30); do
  if curl -fsS --max-time 3 http://127.0.0.1:8877/api/health >/dev/null; then
    WIFI_IP=$(ip -4 -o addr show | awk '$2 ~ /^wl/ {sub(/\/.*/, "", $4); print $4; exit}')
    echo "Jetson dashboard ready: http://${WIFI_IP:-127.0.0.1}:8877/"
    exit 0
  fi
  sleep 2
done
docker compose --env-file jetson/.env.jetson -f jetson/docker-compose.jetson.yaml ps
docker logs --tail 120 ginger-edge-dashboard || true
exit 4
