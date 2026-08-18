#!/usr/bin/env bash
set -euo pipefail

root="${1:-/home/nvidia}"
find "${root}" -type f \
  \( -name '*.engine' -o -name '*.onnx' -o -name '*.pt' -o -name '*.torchscript' -o -name '*.gguf' -o -name '*.safetensors' \) \
  -printf '%s\t%p\n' 2>/dev/null \
  | sort -nr
