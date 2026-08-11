#!/usr/bin/env python3
"""Ningbo production entry point: ordered tightening, dual vision and MES outbox."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import deque
from pathlib import Path

import cv2

from deployment.jetson_camera import open_imx219
from models.dual_inspector import DualModelInspector, DualModelQCGate, snapshot_from_result
from sop.core import SOPDefinition, SOPEvent, SOPStateMachine
from sop.interlock import QualityInterlockUDP
from sop.reporting import EventReporter
from sop.tightening import validate_tightening
from sop.torque_udp import TorqueUDPReceiver


COLORS = {
    "pending": (120, 120, 120),
    "current": (0, 215, 255),
    "complete": (0, 190, 0),
    "alarm": (0, 0, 230),
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary-weights", default="weights/yolov8s_best.pt")
    parser.add_argument("--secondary-weights", default="weights/fastener_yolo_best.pt")
    parser.add_argument("--config", default="configs/ningbo_station.example.json")
    parser.add_argument("--source", default="imx219", help="imx219, camera index, or video path")
    parser.add_argument("--sensor", type=int, default=0)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--primary-conf", type=float, default=0.35)
    parser.add_argument("--secondary-conf", type=float, default=0.45)
    parser.add_argument("--iou", type=float, default=0.45)
    parser.add_argument("--device", default="0")
    parser.add_argument("--secondary-stride", type=int, default=2)
    parser.add_argument("--qc-window", type=int, default=7)
    parser.add_argument("--qc-min-frames", type=int, default=5)
    parser.add_argument("--mode", choices=("mouse", "tool", "controller"), default="controller")
    parser.add_argument("--dwell-frames", type=int, default=5)
    parser.add_argument("--torque-udp-port", type=int, default=9901)
    parser.add_argument("--serial", default="DEMO-WORKPIECE")
    parser.add_argument("--work-order", default="DEMO-WO")
    parser.add_argument("--operator-id", default="")
    parser.add_argument("--mes-url")
    parser.add_argument("--mes-token-env", default="MES_API_TOKEN")
    parser.add_argument("--journal", default="logs/ningbo_sop_events.jsonl")
    parser.add_argument("--outbox", default="logs/mes_outbox.sqlite3")
    parser.add_argument("--plc-udp-host")
    parser.add_argument("--plc-udp-port", type=int, default=0)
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


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def tool_point_from_result(result, tool_classes: set[str]):
    candidates = []
    if result.boxes is None:
        return None
    for box in result.boxes:
        name = str(result.names[int(box.cls[0])]).casefold()
        if name in tool_classes:
            x1, _y1, x2, y2 = box.xyxy[0].tolist()
            candidates.append((float(box.conf[0]), ((x1 + x2) / 2.0, y2)))
    return max(candidates, default=(0.0, None), key=lambda item: item[0])[1]


def draw_overlay(frame, definition, fsm, status, alarm_step, fps_value, mode, pending_mes):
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
        cv2.putText(frame, step.step_id, (x1 + 6, y1 + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
    cv2.rectangle(frame, (0, 0), (width, 78), (25, 25, 25), -1)
    color = COLORS["alarm"] if alarm_step or status.startswith(("FAIL", "HOLD")) else (240, 240, 240)
    cv2.putText(frame, status, (18, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.68, color, 2)
    cv2.putText(
        frame,
        f"Mode {mode} | FPS {fps_value:.1f} | MES pending {pending_mes}",
        (18, 62),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        (190, 190, 190),
        1,
    )


def main() -> int:
    args = parse_args()
    if args.secondary_stride < 1:
        raise ValueError("--secondary-stride must be at least 1")
    if args.mode == "controller" and args.torque_udp_port <= 0:
        raise ValueError("controller mode requires --torque-udp-port")

    definition = SOPDefinition.load(args.config)
    inspector = DualModelInspector(args.primary_weights, args.secondary_weights)
    primary_classes = {str(name).casefold() for name in inspector.primary.names.values()}
    tool_classes = {name.casefold() for name in definition.tool_classes}
    if args.mode == "tool" and not primary_classes.intersection(tool_classes):
        raise RuntimeError(
            "Primary model has no configured tool-tip class. Use controller mode for production "
            "or train a Ningbo position model before enabling tool mode."
        )

    model_trace = {
        "primary": {
            "path": args.primary_weights,
            "sha256": sha256_file(args.primary_weights),
            "role": "high_accuracy",
        },
        "secondary": {
            "path": args.secondary_weights,
            "sha256": sha256_file(args.secondary_weights),
            "role": "independent_qc",
        },
    }
    capture, source_description = open_source(args)
    print(f"Video source: {source_description}")
    fsm = SOPStateMachine(definition.steps, dwell_frames=args.dwell_frames)
    gate = DualModelQCGate(args.qc_window, args.qc_min_frames)
    reporter = EventReporter(
        args.journal,
        args.mes_url,
        outbox=args.outbox,
        token_env=args.mes_token_env,
    )
    interlock = (
        QualityInterlockUDP(args.plc_udp_host, args.plc_udp_port)
        if args.plc_udp_host and args.plc_udp_port
        else None
    )
    torque = TorqueUDPReceiver(args.torque_udp_port) if args.torque_udp_port else None
    clicks = deque()
    window = "Ningbo dual-model inspection"
    if not args.headless:
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)

        def on_mouse(event, x, y, _flags, _param):
            if event == cv2.EVENT_LBUTTONDOWN:
                clicks.append((x, y))

        cv2.setMouseCallback(window, on_mouse)

    status = f"READY: perform {fsm.expected_step.step_id}"
    alarm_step = None
    alarm_until = 0
    fps_value = 0.0
    frame_count = 0
    failed_reads = 0
    finite_media = Path(args.source).is_file()

    trace_context = {
        "station_id": definition.station_id,
        "line_id": definition.line_id,
        "operation_id": definition.operation_id,
        "product_model": definition.product_model,
        "recipe_id": definition.recipe_id,
        "sop_version": definition.sop_version,
        "serial": args.serial,
        "work_order": args.work_order,
        "operator_id": args.operator_id,
    }

    def report_event(event: SOPEvent, extra=None):
        payload = {
            **trace_context,
            "event": event.kind,
            "step_id": event.step_id,
            "expected_step": event.expected_step,
            "message": event.message,
            **(extra or {}),
        }
        persisted = reporter.report(payload)
        if interlock:
            result = str((extra or {}).get("result", ""))
            release = event.kind == "sop_complete" and result == "PASS" and persisted[0]
            alarm = event.kind in {
                "wrong_order",
                "tightening_failed",
                "torque_position_mismatch",
                "unknown_step",
            } or result in {"FAIL", "HOLD"}
            interlock.publish(
                station_id=definition.station_id,
                serial=args.serial,
                state=result or event.kind,
                expected_step=fsm.expected_step.step_id if fsm.expected_step else None,
                release_part=release,
                alarm=alarm,
                reason=str((extra or {}).get("qc", {}).get("reason", event.message)),
            )
        return persisted

    def handle_event(event: SOPEvent | None, extra=None):
        nonlocal status, alarm_step, alarm_until
        if event is None or event.kind == "awaiting_tightening":
            return
        status = event.message
        if event.kind in {
            "wrong_order",
            "tightening_failed",
            "torque_position_mismatch",
            "unknown_step",
        }:
            alarm_step = event.step_id
            alarm_until = frame_count + args.fps * 2
            report_event(event, extra)
            return
        if event.kind == "sop_complete":
            decision = gate.decide(
                definition.expected_fasteners,
                definition.normal_fastener_classes,
                definition.defect_classes,
            )
            status = f"{decision.status}: {decision.reason}"
            report_event(event, {**(extra or {}), "result": decision.status, "qc": decision.as_dict(), "models": model_trace})
            return
        if fsm.expected_step:
            status = f"OK: {event.step_id}; perform {fsm.expected_step.step_id}"
        report_event(event, extra)

    try:
        while args.max_frames <= 0 or frame_count < args.max_frames:
            started = time.perf_counter()
            ok, frame = capture.read()
            if not ok:
                if finite_media:
                    break
                failed_reads += 1
                if failed_reads >= 30:
                    raise RuntimeError("Video source returned 30 consecutive empty frames")
                continue
            failed_reads = 0
            predict_args = {"imgsz": args.imgsz, "iou": args.iou, "device": args.device}
            primary_result = inspector.predict_primary(frame, conf=args.primary_conf, **predict_args)
            secondary_result = None
            if frame_count % args.secondary_stride == 0:
                secondary_result = inspector.predict_secondary(frame, conf=args.secondary_conf, **predict_args)
            gate.observe(
                snapshot_from_result(primary_result),
                snapshot_from_result(secondary_result) if secondary_result is not None else None,
            )
            annotated = primary_result.plot()
            height, width = frame.shape[:2]
            tool_point_px = tool_point_from_result(primary_result, tool_classes)
            tool_point = (
                (tool_point_px[0] / width, tool_point_px[1] / height)
                if tool_point_px else None
            )

            if args.mode == "mouse" and clicks:
                x, y = clicks.popleft()
                handle_event(fsm.trigger((x / width, y / height), tightening_ok=True), {"source": "commissioning_mouse"})
            elif args.mode == "tool":
                handle_event(fsm.update(tool_point, tightening_ok=None if torque else True))
                if tool_point_px:
                    cv2.circle(annotated, tuple(round(v) for v in tool_point_px), 8, (255, 0, 255), -1)

            if torque:
                for packet in torque.poll():
                    packet_step = str(packet.get("step", ""))
                    configured_step = next((step for step in definition.steps if step.step_id == packet_step), None)
                    validation = validate_tightening(configured_step, packet) if configured_step else None
                    tightening_ok = bool(validation and validation.ok)
                    packet_extra = {
                        "source": "tightening_controller",
                        "tightening": packet,
                        "tightening_validation": validation.as_dict() if validation else {
                            "ok": False,
                            "errors": [f"unknown step {packet_step!r}"],
                        },
                    }
                    if args.mode == "controller":
                        event = fsm.trigger_step(packet_step, tightening_ok)
                    else:
                        roi = fsm.roi_at(tool_point)
                        if roi is None or roi.step_id != packet_step:
                            event = SOPEvent(
                                "torque_position_mismatch",
                                packet_step or None,
                                fsm.expected_step.step_id if fsm.expected_step else None,
                                f"Torque result for {packet_step!r} without tool in that ROI",
                            )
                        else:
                            event = fsm.trigger_step(packet_step, tightening_ok)
                    handle_event(event, packet_extra)

            if frame_count >= alarm_until:
                alarm_step = None
            elapsed = time.perf_counter() - started
            instant = 1.0 / max(elapsed, 1e-6)
            fps_value = instant if fps_value == 0 else 0.9 * fps_value + 0.1 * instant
            pending_mes = reporter.pending_count() if args.mes_url else 0
            draw_overlay(annotated, definition, fsm, status, alarm_step, fps_value, args.mode, pending_mes)

            if not args.headless:
                cv2.imshow(window, annotated)
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                if key == ord("r"):
                    handle_event(fsm.reset(), {"source": "operator_reset"})
                    gate.reset()
                    status = f"RESET: perform {fsm.expected_step.step_id}"
            frame_count += 1
    finally:
        capture.release()
        if torque:
            torque.close()
        reporter.close()
        if interlock:
            interlock.close()
        cv2.destroyAllWindows()

    print(
        json.dumps(
            {"frames": frame_count, "fps": round(fps_value, 2), "status": status, "mes_pending": reporter.pending_count()},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
