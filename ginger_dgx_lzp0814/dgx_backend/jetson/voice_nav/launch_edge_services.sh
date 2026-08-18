#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
export GINGER_DGX_CONFIG=${GINGER_DGX_CONFIG:-"${ROOT}/config.ginger01.jetson203.json"}
export EDGE_DATA_ROOT=${EDGE_DATA_ROOT:-"${HOME}/ginger-edge-data"}
mkdir -p "${EDGE_DATA_ROOT}"/{logs,maps,course,media,models,rosbags}

echo "Starting deterministic command router..."
docker compose --env-file "${ROOT}/runtime.env" -f "${ROOT}/docker-compose.voice-nav.yaml" up -d --build command-router
curl -fsS http://127.0.0.1:${GINGER_VOICE_PORT:-18091}/health
echo
echo "Dashboard configuration: ${GINGER_DGX_CONFIG}"
echo "Start the dashboard using the repository Jetson installer with this config."
echo "Start native mapping only after live scan verification: ${ROOT}/start_mapping_edge.sh"
