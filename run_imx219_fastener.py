#!/usr/bin/env python3
"""Run Fastener-YOLO on a Jetson IMX219 CSI camera."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2

from deployment.jetson_camera import open_imx219, opencv_has_gstreamer
from models.runtime_modules import load_yolo


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", default="weights/fastener_yolo_best.pt")
    parser.add_argument("--sensor", type=int, default=0)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--flip-method", type=int, default=0)
    parser.add_argument("--imgsz", type=int, default=320)
    parser.add_argument("--conf", type=float, default=0.30)
    parser.add_argument("--iou", type=float, default=0.45)
    parser.add_argument("--device", default="0")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument(
        "--max-frames", type=int, default=0, help="Stop after N frames; 0 runs forever"
    )
    parser.add_argument("--output", help="Optional annotated MP4 output path")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    weights = Path(args.weights)
    if not weights.is_file():
        raise FileNotFoundError(f"Weights not found: {weights}")
    if not opencv_has_gstreamer():
        raise RuntimeError("OpenCV GStreamer support is required for IMX219")

    print("=" * 60)
    print("Jetson Orin Nano Fastener Detection")
    print("=" * 60)
    print(f"Weights : {weights}")
    print(f"Sensor  : {args.sensor}")
    print(f"Input   : {args.width}x{args.height}@{args.fps}")
    print(f"Infer   : imgsz={args.imgsz}, conf={args.conf}, device={args.device}")

    print("Loading model...")
    model = load_yolo(str(weights))
    print(f"Classes : {model.names}")

    capture, pipeline = open_imx219(
        sensor_id=args.sensor,
        width=args.width,
        height=args.height,
        framerate=args.fps,
        flip_method=args.flip_method,
    )
    print(f"Camera opened with pipeline:\n{pipeline}")

    writer = None
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        writer = cv2.VideoWriter(
            str(output),
            cv2.VideoWriter_fourcc(*"mp4v"),
            args.fps,
            (args.width, args.height),
        )
        if not writer.isOpened():
            capture.release()
            raise RuntimeError(f"Cannot create video output: {output}")

    smoothed_fps = 0.0
    frame_count = 0
    failed_reads = 0
    try:
        while args.max_frames <= 0 or frame_count < args.max_frames:
            started = time.perf_counter()
            ok, frame = capture.read()
            if not ok:
                failed_reads += 1
                if failed_reads >= 30:
                    raise RuntimeError("Camera returned 30 consecutive empty frames")
                continue
            failed_reads = 0

            result = model.predict(
                source=frame,
                imgsz=args.imgsz,
                conf=args.conf,
                iou=args.iou,
                device=args.device,
                verbose=False,
            )[0]
            annotated = result.plot()
            instant_fps = 1.0 / max(time.perf_counter() - started, 1e-6)
            smoothed_fps = (
                instant_fps
                if smoothed_fps == 0.0
                else 0.9 * smoothed_fps + 0.1 * instant_fps
            )
            cv2.putText(
                annotated,
                f"FPS {smoothed_fps:.1f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                1.0,
                (0, 255, 0),
                2,
                cv2.LINE_AA,
            )
            if writer is not None:
                writer.write(annotated)
            if not args.headless:
                cv2.imshow("Fastener-YOLO | q: quit", annotated)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            frame_count += 1
    finally:
        capture.release()
        if writer is not None:
            writer.release()
        cv2.destroyAllWindows()

    print(f"Completed {frame_count} frames, average FPS {smoothed_fps:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
