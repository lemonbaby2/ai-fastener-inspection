#!/usr/bin/env python3
"""Ordered fastener SOP inspection for Jetson IMX219 and Fastener-YOLO."""

from __future__ import annotations

import argparse
import json
import threading
import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

import cv2

from deployment.jetson_camera import open_imx219
from models.runtime_modules import load_yolo
from sop.core import SOPDefinition, SOPEvent, SOPStateMachine
from sop.reporting import EventReporter
from sop.torque_udp import TorqueUDPReceiver


COLORS = {
    "pending": (120, 120, 120),
    "current": (0, 215, 255),
    "complete": (0, 190, 0),
    "alarm": (0, 0, 230),
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", default="weights/fastener_yolo_best.pt")
    parser.add_argument("--config", default="configs/sop_station.json")
    parser.add_argument("--source", default="imx219", help="imx219, camera index, or video path")
    parser.add_argument("--sensor", type=int, default=0)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--imgsz", type=int, default=320)
    parser.add_argument("--conf", type=float, default=0.30)
    parser.add_argument("--iou", type=float, default=0.45)
    parser.add_argument("--device", default="0")
    parser.add_argument("--mode", choices=("mouse", "tool"), default="mouse")
    parser.add_argument("--dwell-frames", type=int, default=5)
    parser.add_argument("--torque-udp-port", type=int, default=0)
    parser.add_argument("--serial", default="DEMO-WORKPIECE")
    parser.add_argument("--mes-url")
    parser.add_argument("--journal", default="logs/sop_events.jsonl")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--max-frames", type=int, default=0)
    return parser.parse_args()


def open_source(args):
    if args.source.lower() == "imx219":
        return open_imx219(args.sensor, args.width, args.height, args.fps)
    source = int(args.source) if args.source.isdigit() else args.source
    capture = cv2.VideoCapture(source)
    if not capture.isOpened():
        raise RuntimeError(f"Cannot open video source: {args.source}")
    return capture, str(source)


def calibrate(capture, config_path: Path, definition: SOPDefinition) -> int:
    ok, frame = capture.read()
    if not ok:
        raise RuntimeError("Cannot capture a frame for ROI calibration")
    print(f"Select {len(definition.steps)} ROIs in SOP order, then press Enter.")
    boxes = cv2.selectROIs("SOP ROI calibration", frame, showCrosshair=True)
    cv2.destroyWindow("SOP ROI calibration")
    if len(boxes) != len(definition.steps):
        print(f"Calibration cancelled: selected {len(boxes)} ROIs")
        return 2
    height, width = frame.shape[:2]
    config = json.loads(config_path.read_text(encoding="utf-8"))
    for item, (x, y, w, h) in zip(config["steps"], boxes):
        item["rect"] = [x / width, y / height, (x + w) / width, (y + h) / height]
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(f"Saved calibrated ROIs to {config_path}")
    return 0


def detection_data(result, tool_classes: set[str]):
    class_counts = Counter()
    tool_candidates = []
    if result.boxes is None:
        return class_counts, None
    names = result.names
    for box in result.boxes:
        class_id = int(box.cls[0])
        class_name = str(names[class_id])
        class_counts[class_name] += 1
        if class_name.casefold() in tool_classes:
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            tool_candidates.append((float(box.conf[0]), ((x1 + x2) / 2.0, y2)))
    if not tool_candidates:
        return class_counts, None
    return class_counts, max(tool_candidates, key=lambda item: item[0])[1]


def final_qc(definition: SOPDefinition, counts: Counter) -> tuple[str, str]:
    defects = sum(counts[name] for name in definition.defect_classes)
    normal = sum(counts[name] for name in definition.normal_fastener_classes)
    if defects:
        return "FAIL", f"Detected {defects} wrong/inverted fastener(s)"
    if definition.expected_fasteners and normal < definition.expected_fasteners:
        return "FAIL", f"Expected {definition.expected_fasteners}, detected {normal} normal fastener(s)"
    return "PASS", f"Detected {normal} normal fastener(s), no configured defects"


def draw_overlay(frame, definition, fsm, status, alarm_step, fps, mode):
    height, width = frame.shape[:2]
    completed = set(fsm.completed_ids)
    expected = fsm.expected_step.step_id if fsm.expected_step else None
    for step in definition.steps:
        x1, y1, x2, y2 = step.pixels(width, height)
        if step.step_id == alarm_step:
            color = COLORS["alarm"]
        elif step.step_id in completed:
            color = COLORS["complete"]
        elif step.step_id == expected:
            color = COLORS["current"]
        else:
            color = COLORS["pending"]
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3)
        cv2.putText(
            frame, step.step_id, (x1 + 6, y1 + 28), cv2.FONT_HERSHEY_SIMPLEX,
            0.8, color, 2, cv2.LINE_AA,
        )
    cv2.rectangle(frame, (0, 0), (width, 72), (25, 25, 25), -1)
    cv2.putText(
        frame, status, (18, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.75,
        COLORS["alarm"] if alarm_step else (240, 240, 240), 2, cv2.LINE_AA,
    )
    cv2.putText(
        frame, f"Mode {mode} | FPS {fps:.1f}", (18, 61),
        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (190, 190, 190), 1, cv2.LINE_AA,
    )


def main() -> int:
    args = parse_args()
    config_path = Path(args.config)
    definition = SOPDefinition.load(config_path)
    capture, source_description = open_source(args)
    print(f"Video source: {source_description}")
    if args.calibrate:
        try:
            return calibrate(capture, config_path, definition)
        finally:
            capture.release()

    model = load_yolo(args.weights)
    known_classes = {str(name).casefold() for name in model.names.values()}
    tool_classes = {name.casefold() for name in definition.tool_classes}
    if args.mode == "tool" and not known_classes.intersection(tool_classes):
        capture.release()
        raise RuntimeError(
            "The selected model has no configured tool class. Train/export a model with one of: "
            + ", ".join(definition.tool_classes)
            + ". Use --mode mouse only for SOP workflow commissioning."
        )

    fsm = SOPStateMachine(definition.steps, dwell_frames=args.dwell_frames)
    reporter = EventReporter(args.journal, args.mes_url)
    torque = TorqueUDPReceiver(args.torque_udp_port) if args.torque_udp_port else None
    clicks = deque()
    window = "Fastener SOP"
    if not args.headless:
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)

        def on_mouse(event, x, y, _flags, _param):
            if event == cv2.EVENT_LBUTTONDOWN:
                clicks.append((x, y))

        cv2.setMouseCallback(window, on_mouse)

    status = f"READY: perform {fsm.expected_step.step_id}"
    alarm_step = None
    alarm_until = 0
    result_status = None
    fps_value = 0.0
    frame_count = 0
    failed_reads = 0

    def report_event(event: SOPEvent, extra=None):
        payload = {
            "station_id": definition.station_id,
            "operation_id": definition.operation_id,
            "serial": args.serial,
            "event": event.kind,
            "step_id": event.step_id,
            "expected_step": event.expected_step,
            "message": event.message,
            **(extra or {}),
        }
        threading.Thread(target=reporter.report, args=(payload,), daemon=True).start()

    try:
        while args.max_frames <= 0 or frame_count < args.max_frames:
            started = time.perf_counter()
            ok, frame = capture.read()
            if not ok:
                failed_reads += 1
                if failed_reads >= 30:
                    raise RuntimeError("Video source returned 30 consecutive empty frames")
                continue
            failed_reads = 0
            result = model.predict(
                frame, imgsz=args.imgsz, conf=args.conf, iou=args.iou,
                device=args.device, verbose=False,
            )[0]
            annotated = result.plot()
            counts, tool_point_px = detection_data(result, tool_classes)
            height, width = frame.shape[:2]
            tool_point = (
                (tool_point_px[0] / width, tool_point_px[1] / height)
                if tool_point_px else None
            )
            event = None
            event_extra = None

            if args.mode == "mouse" and clicks:
                x, y = clicks.popleft()
                event = fsm.trigger((x / width, y / height), tightening_ok=True)
            elif args.mode == "tool":
                event = fsm.update(tool_point, tightening_ok=None if torque else True)
                if tool_point_px:
                    cv2.circle(annotated, tuple(round(v) for v in tool_point_px), 8, (255, 0, 255), -1)

            if torque:
                for packet in torque.poll():
                    packet_step = str(packet.get("step", ""))
                    roi = fsm.roi_at(tool_point)
                    if roi is None or roi.step_id != packet_step:
                        event = SOPEvent(
                            "torque_position_mismatch", packet_step,
                            fsm.expected_step.step_id if fsm.expected_step else None,
                            f"Torque result for {packet_step} without tool in that ROI",
                        )
                    else:
                        event = fsm.trigger(tool_point, tightening_ok=bool(packet.get("ok", False)))
                    event_extra = {"torque": packet}

            if event and event.kind != "awaiting_tightening":
                status = event.message
                if event.kind in {"wrong_order", "tightening_failed", "torque_position_mismatch"}:
                    alarm_step = event.step_id
                    alarm_until = frame_count + args.fps * 2
                    report_event(event, event_extra)
                elif event.kind == "sop_complete":
                    result_status, reason = final_qc(definition, counts)
                    status = f"{result_status}: {reason}"
                    report_event(event, {
                        **(event_extra or {}),
                        "result": result_status,
                        "qc_reason": reason,
                        "counts": dict(counts),
                    })
                elif fsm.expected_step:
                    status = f"OK: {event.step_id}; perform {fsm.expected_step.step_id}"
                    report_event(event, event_extra)
                else:
                    report_event(event, event_extra)

            if frame_count >= alarm_until:
                alarm_step = None
            elapsed = time.perf_counter() - started
            instant = 1.0 / max(elapsed, 1e-6)
            fps_value = instant if fps_value == 0 else 0.9 * fps_value + 0.1 * instant
            draw_overlay(annotated, definition, fsm, status, alarm_step, fps_value, args.mode)

            if not args.headless:
                cv2.imshow(window, annotated)
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                if key == ord("r"):
                    event = fsm.reset()
                    result_status = None
                    status = f"RESET: perform {fsm.expected_step.step_id}"
                    report_event(event)
            frame_count += 1
    finally:
        capture.release()
        if torque:
            torque.close()
        cv2.destroyAllWindows()

    print(f"Stopped after {frame_count} frames at {fps_value:.1f} FPS; status: {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
