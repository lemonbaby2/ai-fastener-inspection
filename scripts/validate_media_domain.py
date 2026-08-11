#!/usr/bin/env python3
"""Sample a video/image and expose model disagreement without saving customer frames."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from models.dual_inspector import DualModelInspector, snapshot_from_result


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--primary", default="weights/yolov8s_best.pt")
    parser.add_argument("--secondary", default="weights/fastener_yolo_best.pt")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--output", default="reports/ningbo_2026-08-11/site_media_validation.json")
    return parser.parse_args()


def infer(model, frame, args):
    started = time.perf_counter()
    result = model.predict(frame, imgsz=args.imgsz, conf=args.conf, device=args.device, verbose=False)[0]
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    snapshot = snapshot_from_result(result)
    return {"counts": dict(snapshot.counts), "max_confidence": dict(snapshot.max_confidence), "latency_ms": elapsed_ms}


def main() -> int:
    args = parse_args()
    source = Path(args.source)
    if not source.exists():
        raise FileNotFoundError(source)
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        raise RuntimeError(f"Cannot open {source}")
    frame_total = max(1, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)))
    positions = [round(i * (frame_total - 1) / max(1, args.samples - 1)) for i in range(args.samples)]
    inspector = DualModelInspector(args.primary, args.secondary)
    samples = []
    for frame_index in positions:
        capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
        ok, frame = capture.read()
        if not ok:
            continue
        primary = infer(inspector.primary, frame, args)
        secondary = infer(inspector.secondary, frame, args)
        samples.append({"frame_index": frame_index, "primary": primary, "secondary": secondary})
    capture.release()
    payload = {
        "source_name": source.name,
        "source_path_omitted_for_privacy": True,
        "frame_total": frame_total,
        "samples": samples,
        "interpretation": "This is an unlabeled domain-shift smoke test, not an accuracy measurement.",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
