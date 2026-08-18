#!/usr/bin/env bash
set -euo pipefail

echo "timestamp=$(date -Iseconds)"
echo "hostname=$(hostname)"
echo "arch=$(uname -m)"
echo "kernel=$(uname -r)"
echo "os=$( . /etc/os-release; echo "${PRETTY_NAME}" )"
echo "memory_bytes=$(awk '/MemTotal/ {print $2 * 1024}' /proc/meminfo)"
echo "disk_root=$(df -B1 --output=size,used,avail / | tail -n1 | xargs)"
echo "usb_ip=$(ip -4 -o addr show | awk '$4 ~ /^192\.168\.55\./ {print $2 "=" $4}' | paste -sd, -)"
echo "wifi_ip=$(ip -4 -o addr show | awk '$2 ~ /^wl/ {print $2 "=" $4}' | paste -sd, -)"

if [[ -r /etc/nv_tegra_release ]]; then
  echo -n "l4t="
  head -n1 /etc/nv_tegra_release
else
  echo "l4t=not_detected"
fi

echo "jetpack=$(dpkg-query -W -f='${Version}\n' nvidia-jetpack 2>/dev/null || echo not_installed)"
echo "cuda=$(nvcc --version 2>/dev/null | tail -n1 || echo not_detected)"
echo "docker=$(docker version --format '{{.Server.Version}}/{{.Server.Arch}}' 2>/dev/null || echo not_available)"
echo "nvidia_runtime=$(docker info --format '{{json .Runtimes}}' 2>/dev/null || echo unavailable)"
echo "power_mode=$(nvpmodel -q 2>/dev/null | paste -sd';' - || echo unavailable)"
echo "clocks=$(jetson_clocks --show 2>/dev/null | paste -sd';' - || echo unavailable)"

for target in 192.168.1.217:8877 192.168.1.240:8765 192.168.1.240:8766 192.168.1.240:8767; do
  host=${target%:*}
  port=${target#*:}
  if timeout 2 bash -c "</dev/tcp/${host}/${port}" 2>/dev/null; then
    echo "tcp_${host}_${port}=ok"
  else
    echo "tcp_${host}_${port}=failed"
  fi
done
