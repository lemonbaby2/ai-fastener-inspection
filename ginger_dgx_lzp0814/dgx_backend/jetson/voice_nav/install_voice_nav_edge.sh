#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DATA_ROOT=${EDGE_DATA_ROOT:-"${HOME}/ginger-edge-data"}
mkdir -p "${DATA_ROOT}"/{logs,models,rosbags}

command -v docker >/dev/null || { echo "Docker is required; install the JetPack-matched NVIDIA runtime first." >&2; exit 2; }
docker compose version >/dev/null || { echo "Docker Compose v2 is required." >&2; exit 2; }
chmod +x "${ROOT}"/verify_*.sh
if [[ ! -f "${ROOT}/runtime.env" ]]; then
  cp "${ROOT}/runtime.env.example" "${ROOT}/runtime.env"
  echo "Created ${ROOT}/runtime.env; fill the actual Ginger bridge URL locally before enabling motion."
fi
docker compose --env-file "${ROOT}/runtime.env" -f "${ROOT}/docker-compose.voice-nav.yaml" up -d --build
curl -fsS --max-time 5 http://127.0.0.1:${GINGER_VOICE_PORT:-18091}/health
echo
echo "Deterministic voice router is ready. ASR and ROS/LiDAR still require separate JetPack-matched services."
