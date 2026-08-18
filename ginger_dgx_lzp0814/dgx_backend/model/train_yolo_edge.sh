#!/usr/bin/env bash
set -euo pipefail

DATA_YAML="${1:?usage: train_yolo_edge.sh DATA_YAML [OUTPUT_DIR]}"
OUTPUT_DIR="${2:-/data/ginger/models/yolo}"
ENGINE_DEVICE="${YOLO_DEVICE:-0}"
mkdir -p "$OUTPUT_DIR"

if command -v yolo >/dev/null 2>&1; then
  yolo detect train data="$DATA_YAML" model="${YOLO_BASE_MODEL:-yolo11n.pt}" imgsz=640 epochs="${YOLO_EPOCHS:-100}" batch=-1 device="$ENGINE_DEVICE" project="$OUTPUT_DIR" name=train
  yolo export model="$OUTPUT_DIR/train/weights/best.pt" format=onnx imgsz=640 simplify=True
  yolo export model="$OUTPUT_DIR/train/weights/best.pt" format=engine imgsz=640 half=True device="$ENGINE_DEVICE"
elif [[ -f /opt/yolov5/train.py ]]; then
  python3 /opt/yolov5/train.py --data "$DATA_YAML" --weights "${YOLO_BASE_MODEL:-yolov5s.pt}" --img 640 --epochs "${YOLO_EPOCHS:-100}" --project "$OUTPUT_DIR" --name train
  python3 /opt/yolov5/export.py --weights "$OUTPUT_DIR/train/weights/best.pt" --include onnx engine --img 640 --half --device "$ENGINE_DEVICE"
else
  echo "Neither Ultralytics CLI nor /opt/yolov5 is available" >&2
  exit 2
fi
