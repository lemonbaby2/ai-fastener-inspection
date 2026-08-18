#!/usr/bin/env bash
set -euo pipefail
URL=${GINGER_VOICE_URL:-http://127.0.0.1:18091}
curl -fsS "${URL}/health"
for item in '停止' '向左转' '直行半米' '开始建图' '识别人' 'stop' 'turn right'; do
  printf '\n%s -> ' "$item"
  curl -fsS -X POST "${URL}/api/command/parse" -H 'Content-Type: application/json' --data "{\"transcript\":\"${item}\",\"language\":\"auto\"}"
done
printf '\nVoice loop parser checks complete. No robot action was sent.\n'
