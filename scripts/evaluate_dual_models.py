#!/usr/bin/env python3
"""Evaluate both shipped weights on one group-disjoint YOLO dataset."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from models.runtime_modules import load_yolo


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, help="YOLO data.yaml; use a group-disjoint test split")
    parser.add_argument("--primary", default="weights/yolov8s_best.pt")
    parser.add_argument("--secondary", default="weights/fastener_yolo_best.pt")
    parser.add_argument("--device", default="0")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--output", default="reports/ningbo_2026-08-11/field_validation.json")
    return parser.parse_args()


def evaluate(role: str, weights: str, args) -> dict:
    model = load_yolo(weights)
    metrics = model.val(
        data=args.data,
        split="test",
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        plots=True,
        project="runs/ningbo_validation",
        name=role,
        exist_ok=True,
    )
    return {
        "role": role,
        "weights": weights,
        "mAP50": float(metrics.box.map50),
        "mAP50_95": float(metrics.box.map),
        "precision": float(metrics.box.mp),
        "recall": float(metrics.box.mr),
        "per_class_mAP50_95": {
            str(model.names[index]): float(value)
            for index, value in enumerate(metrics.box.maps.tolist())
        },
        "save_dir": str(metrics.save_dir),
    }


def main() -> int:
    args = parse_args()
    data = Path(args.data)
    if not data.exists():
        raise FileNotFoundError(f"Dataset configuration not found: {data}")
    result = {
        "dataset": str(data.resolve()),
        "warning": "These are per-model metrics. PASS-consensus performance requires a separately labelled station acceptance set.",
        "models": [
            evaluate("primary_yolov8s", args.primary, args),
            evaluate("secondary_fastener_yolo", args.secondary, args),
        ],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
