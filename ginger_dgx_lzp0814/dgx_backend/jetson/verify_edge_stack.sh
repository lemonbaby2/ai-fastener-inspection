#!/usr/bin/env bash
set -euo pipefail

JETSON_API=${JETSON_API:-http://127.0.0.1:8877}
DGX_API=${DGX_API:-http://192.168.1.217:8877}
GINGER_API=${GINGER_API:-http://192.168.1.240:8765}

check() {
  local name=$1
  local url=$2
  if curl -fsS --max-time 5 "${url}" >/dev/null; then
    printf '%-24s PASS %s\n' "${name}" "${url}"
  else
    printf '%-24s FAIL %s\n' "${name}" "${url}"
    return 1
  fi
}

failed=0
check "Jetson health" "${JETSON_API}/api/health" || failed=1
check "Jetson snapshot" "${JETSON_API}/api/snapshot" || failed=1
check "Jetson VLA gateway" "http://127.0.0.1:18082/health" || failed=1
check "DGX fallback" "${DGX_API}/api/health" || failed=1
check "Ginger health" "${GINGER_API}/api/health" || failed=1

docker compose --env-file jetson/.env.jetson -f jetson/docker-compose.jetson.yaml ps
free -h
exit "${failed}"
