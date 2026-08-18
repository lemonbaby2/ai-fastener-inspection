#!/usr/bin/env python3
"""Mock six per-device Jetson endpoints for windows_app direct-connect联调.

每个 Jetson 模拟一台独立设备（robot_01/02/03 + patrol_01/02/03），只暴露自己的 fleet 单条记录，
与后端“单 Jetson 单设备”部署形态一致。App 直连这三个端口即可联调设备列表、
切换、快照、运行时授权（一键解锁/租约）、全局急停与动作路由，无需真机。

用法：
    python tools/mock_three_jetsons.py [--ports 18901,18902,18903,18904,18905,18906]

随后在 App 设置页把设备端点配为：
    robot_01 | ginger-01 | http://127.0.0.1:18901
    robot_02 | ginger-02 | http://127.0.0.1:18902
    robot_03 | ginger-03 | http://127.0.0.1:18903
    patrol_01 | patrol-01 | http://127.0.0.1:18904
    patrol_02 | patrol-02 | http://127.0.0.1:18905
    patrol_03 | patrol-03 | http://127.0.0.1:18906
"""

import argparse
import base64
import io
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image


_CAMERA_JPEG_CACHE = {}
_STATE = {}
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _state(port):
    return _STATE.setdefault(port, {"armed": False, "remaining_s": 0.0})


def camera_jpeg(port):
    if port not in _CAMERA_JPEG_CACHE:
        colors = [(70, 130, 180), (60, 179, 113), (220, 120, 80)]
        color = colors[port % len(colors)]
        buffer = io.BytesIO()
        Image.new("RGB", (640, 480), color).save(buffer, "JPEG", quality=85)
        _CAMERA_JPEG_CACHE[port] = buffer.getvalue()
    return _CAMERA_JPEG_CACHE[port]


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z"


def build_snapshot(robot_id, name, port):
    return {
        "ok": True,
        "robot_id": robot_id,
        "reported_robot_id": robot_id,
        "identity_match": True,
        "machine_id": f"mock-{robot_id}",
        "hostname": "mock-" + robot_id.replace("_", "-"),
        "read_only": False,
        "runtime": {
            "armed": _state(port)["armed"],
            "remaining_s": _state(port)["remaining_s"],
            "armed_by": "",
            "owner": "",
        },
        "data": {
            "bridge": {
                "ok": True,
                "stale": False,
                "age_s": 0.01,
                "data": {
                    "robot_id": robot_id,
                    "machine_id": f"mock-{robot_id}",
                    "hostname": "mock-" + robot_id.replace("_", "-"),
                    "revision": 1,
                    "joints": {"received_at": time.time(), "age_s": 0.01, "count": 31, "values": {}},
                    "scan": {
                        "ok": True,
                        "age_s": 0.01,
                        "nearest_m": 1.2,
                        "points": [],
                        "obstacle_stop_m": 0.6,
                        "hard_stop_m": 0.22,
                        "clear_for_forward": True,
                        "clear_for_backward": True,
                        "clear_for_left": True,
                        "clear_for_right": True,
                        "clear_for_rotate": True,
                    },
                    "safety": {"obstacle_stop": False},
                    "odom": {"ok": True, "x": 0.1, "y": 0.2, "yaw_rad": 0.0, "age_s": 0.01},
                },
            },
            "link": {"ok": True, "source": f"mock://{robot_id}", "latency_ms": 3.0},
            "cameras": {
                "ok": True,
                "items": {
                    "front": {
                        "ok": True,
                        "has_cached_frame": True,
                        "width": 640,
                        "height": 480,
                        "sequence": 1,
                        "latency_ms": 12.0,
                        "fps": 7.5,
                        "stale": False,
                        "transport": "http",
                        "source": f"http://127.0.0.1:{port}/api/camera/front.jpg",
                    },
                },
            },
            "vision": {"ok": True, "items": {}},
            "dgx_services": {
                "ok": True,
                "items": [
                    {"name": "Ginger 状态桥", "online": True, "latency_ms": 3.0, "url": "mock://state-bridge"},
                    {"name": "相机 JPEG", "online": True, "latency_ms": 12.0, "url": "mock://camera"},
                ],
            },
            "lidar_diagnostics": {
                "ok": True,
                "source_kind": "mock",
                "reason": "mock 雷达数据",
                "navigation_allowed": True,
                "data": {"scan": {"ok": True, "source_topic": "/scan_mock", "points_count": 0}},
            },
            "school_integration": {
                "ok": True,
                "recommended_flow": "Qt App -> DGX API -> School Adapter -> School Server",
            },
        },
    }


def build_fleet(robot_id, name, port):
    return {
        "ok": True,
        "items": [
            {
                "robot_id": robot_id,
                "name": name,
                "model_profile": "ginger_melodic",
                "enabled": True,
                "online": True,
                "read_only": False,
                "control_ready": True,
                "native_port": 8765,
                "state_bridge_port": 8767,
                "reported_robot_id": robot_id,
                "identity_match": True,
                "machine_id": f"mock-{robot_id}",
                "hostname": "mock-" + robot_id.replace("_", "-"),
            }
        ],
        "source_port": port,
    }


class MockHandler(BaseHTTPRequestHandler):
    robot_id = "robot_01"
    robot_name = "ginger-01"
    port = 18901

    def log_message(self, fmt, *args):
        print(f"[{self.server.server_address[1]}] {self.command} {self.path}")

    def _send_json(self, value, status=200):
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_bytes(self, payload, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/api/health":
            self._send_json({
                "ok": True,
                "mode": "safety_gated_control",
                "bridge_online": True,
                "active_robot": self.robot_id,
                "runtime": {"armed": False, "remaining_s": 0.0},
                "time": utc_now(),
            })
            return
        if self.path == "/api/snapshot":
            self._send_json(build_snapshot(self.robot_id, self.robot_name, self.port))
            return
        if self.path == "/api/fleet":
            self._send_json(build_fleet(self.robot_id, self.robot_name, self.port))
            return
        if self.path == f"/api/fleet/{self.robot_id}/snapshot":
            self._send_json(build_snapshot(self.robot_id, self.robot_name, self.port))
            return
        if self.path == f"/api/fleet/{self.robot_id}/lidar":
            self._send_json({"ok": True, "robot_id": self.robot_id, "data": {"scan": {"ok": True, "points": []}}})
            return
        camera_match = re.fullmatch(r"/api/camera/([a-z0-9_]+)\.jpg", self.path)
        fleet_camera_match = re.fullmatch(rf"/api/fleet/{self.robot_id}/camera/([a-z0-9_]+)\.jpg", self.path)
        if camera_match or fleet_camera_match:
            self._send_bytes(camera_jpeg(self.port), "image/jpeg")
            return
        if self.path == f"/api/fleet/{self.robot_id}/map.png":
            self._send_bytes(_TINY_PNG, "image/png")
            return
        self._send_json({"ok": False, "error": f"mock 未实现 {self.path}"}, 404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        if self.path == "/api/runtime/arm":
            st = _state(self.port)
            st["armed"] = True
            st["remaining_s"] = 120.0
            print(f"[{self.port}] {self.robot_id} 运行时授权 arm")
            self._send_json({"ok": True, "robot_id": self.robot_id, "armed": True, "ttl_s": 120})
            return
        if self.path == "/api/runtime/disarm":
            st = _state(self.port)
            st["armed"] = False
            st["remaining_s"] = 0.0
            print(f"[{self.port}] {self.robot_id} 运行时授权 disarm")
            self._send_json({"ok": True, "robot_id": self.robot_id, "armed": False})
            return
        if self.path == "/api/safety/estop":
            print(f"[{self.port}] {self.robot_id} 收到全局急停")
            self._send_json({"ok": True, "robot_id": self.robot_id, "estop": True})
            return
        if self.path.startswith("/robot-api/"):
            robot_header = self.headers.get("X-Ginger-Robot-Id", self.robot_id)
            print(f"[{self.port}] {robot_header} 动作: {self.path} {body.decode('utf-8', 'replace')}")
            self._send_json({"ok": True, "robot_id": self.robot_id, "dry_run": True, "executed": False})
            return
        self._send_json({"ok": False, "error": f"mock 未实现 POST {self.path}"}, 404)


def main():
    parser = argparse.ArgumentParser(description="Mock three Jetson endpoints")
    parser.add_argument("--ports", default="18901,18902,18903,18904,18905,18906", help="逗号分隔的设备端口")
    args = parser.parse_args()
    ports = [int(p) for p in args.ports.split(",") if p.strip()]
    robots = [
        ("robot_01", "ginger-01"),
        ("robot_02", "ginger-02"),
        ("robot_03", "ginger-03"),
        ("patrol_01", "patrol-01"),
        ("patrol_02", "patrol-02"),
        ("patrol_03", "patrol-03"),
    ]
    servers = []
    for index, port in enumerate(ports):
        robot_id, robot_name = robots[index % len(robots)]
        handler = type(
            f"MockHandler{port}",
            (MockHandler,),
            {"robot_id": robot_id, "robot_name": robot_name, "port": port},
        )
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
        print(f"mock {robot_id} {robot_name} -> http://127.0.0.1:{port}")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        for server in servers:
            server.shutdown()


if __name__ == "__main__":
    main()
