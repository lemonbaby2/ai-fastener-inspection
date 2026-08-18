#!/usr/bin/env bash
set -euo pipefail
OUT=${1:-jetson_usb_audio_report_$(date +%Y%m%d_%H%M%S).txt}
{
  echo "# USB headset report $(date -Is)"
  echo "## host"; hostname; uname -a
  echo "## capture devices"; arecord -l || true
  echo "## playback devices"; aplay -l || true
  echo "## usb"; lsusb || true
  echo "## pipewire/pulse sources"; pactl list short sources 2>/dev/null || true
  CARD=$(arecord -l 2>/dev/null | awk -F'[][]' 'NR==1 {print $2}')
  if [[ -n "${CARD}" ]]; then
    echo "## 5 second capture: card=${CARD}"
    arecord -D "plughw:${CARD},0" -f S16_LE -r 16000 -c 1 -d 5 /tmp/ginger_usb_headset_test.wav || true
    stat -c 'audio_bytes=%s' /tmp/ginger_usb_headset_test.wav 2>/dev/null || true
  else echo "No capture device detected"; fi
} | tee "${OUT}"
echo "Report written to ${OUT}"
