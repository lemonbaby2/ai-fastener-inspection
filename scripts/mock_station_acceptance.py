#!/usr/bin/env python3
"""Run an offline acceptance smoke test for order, tightening, QC and MES retry."""

from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from models.dual_inspector import DetectionSnapshot, DualModelQCGate
from sop.core import SOPDefinition, SOPStateMachine
from sop.reporting import EventReporter
from sop.tightening import validate_tightening


class MockMES(BaseHTTPRequestHandler):
    requests = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.__class__.requests.append({
            "idempotency_key": self.headers.get("Idempotency-Key"),
            "payload": json.loads(self.rfile.read(length)),
        })
        self.send_response(503 if len(self.__class__.requests) == 1 else 201)
        self.end_headers()

    def log_message(self, _format, *_args):
        return


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/ningbo_station.example.json")
    parser.add_argument("--output-dir", default="logs/mock_acceptance")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    definition = SOPDefinition.load(args.config)
    fsm = SOPStateMachine(definition.steps, dwell_frames=1)
    gate = DualModelQCGate(window_frames=5, min_frames=5)

    MockMES.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockMES)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    reporter = EventReporter(
        output / "audit.jsonl",
        f"http://127.0.0.1:{server.server_port}/mes",
        outbox=output / "outbox.sqlite3",
        retry_base_s=0.0,
        auto_start=False,
    )

    events = []
    wrong = fsm.trigger_step(definition.steps[1].step_id, True)
    events.append(wrong.kind)
    reporter.report({"event": wrong.kind, "expected_step": wrong.expected_step})
    for step in definition.steps:
        packet = {
            "step": step.step_id,
            "ok": True,
            "pset_id": step.pset_id,
            "torque_nm": (step.torque_min_nm + step.torque_max_nm) / 2,
            "angle_deg": (step.angle_min_deg + step.angle_max_deg) / 2,
        }
        validation = validate_tightening(step, packet)
        event = fsm.trigger_step(step.step_id, validation.ok)
        events.append(event.kind)
        reporter.report({"event": event.kind, "step_id": step.step_id, "tightening": packet})

    for _ in range(5):
        gate.observe(DetectionSnapshot({"Nut": definition.expected_fasteners}), DetectionSnapshot({"Nut": definition.expected_fasteners}))
    decision = gate.decide(
        definition.expected_fasteners,
        definition.normal_fastener_classes,
        definition.defect_classes,
    )
    reporter.report({"event": "final_qc", "result": decision.status, "qc": decision.as_dict()})
    first_sent = reporter.flush_once(limit=100)
    second_sent = reporter.flush_once(limit=100)
    pending = reporter.pending_count()
    reporter.close(flush_timeout_s=0)
    server.shutdown()
    server.server_close()

    result = {
        "ordered_events": events,
        "wrong_order_blocked": events[0] == "wrong_order",
        "sop_complete": fsm.complete,
        "dual_model_result": decision.status,
        "mes_first_flush_sent": first_sent,
        "mes_retry_flush_sent": second_sent,
        "mes_pending": pending,
        "mes_requests": len(MockMES.requests),
        "pass": events[0] == "wrong_order" and fsm.complete and decision.status == "PASS" and pending == 0,
    }
    result_path = output / "result.json"
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
