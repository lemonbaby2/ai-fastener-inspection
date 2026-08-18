#!/usr/bin/env bash
set -euo pipefail

docker rm -f ginger-command-api >/dev/null 2>&1 || true
docker run -d \
  --name ginger-command-api \
  --restart unless-stopped \
  --network host \
  --gpus all \
  -e GINGER_COMMAND_PORT=18081 \
  -e GINGER_GATE_THRESHOLD=0.90 \
  -v /home/nvidia/ai-server/models/yolov5:/models:ro \
  -v /home/nvidia/dgx_backend/model/ginger_command_service.py:/app/ginger_command_service.py:ro \
  local/yolov5-web:2026-07 \
  python3 /app/ginger_command_service.py
