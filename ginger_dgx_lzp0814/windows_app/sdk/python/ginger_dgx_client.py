from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, Optional
from urllib import request


class GingerDGX:
    """Small teaching SDK for the Ginger + DGX classroom platform.

    Students should call these methods instead of composing raw robot URLs.
    The DGX server still performs runtime and safety arbitration.
    """

    def __init__(self, endpoint: str = "http://192.168.1.217:8877", timeout: float = 20.0):
        self.endpoint = endpoint.rstrip("/")
        self.timeout = timeout

    def _json(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            self.endpoint + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with request.urlopen(req, timeout=self.timeout) as resp:
            payload = resp.read()
        if not payload:
            return {"ok": True}
        return json.loads(payload.decode("utf-8", errors="replace"))

    def health(self) -> Dict[str, Any]:
        return self._json("GET", "/api/health")

    def snapshot(self, camera: str = "front", save_to: Optional[str] = None) -> Path | Dict[str, Any]:
        url = f"{self.endpoint}/api/camera/{camera}.jpg?t={int(time.time() * 1000)}"
        with request.urlopen(url, timeout=self.timeout) as resp:
            data = resp.read()
        if save_to is None:
            save_to = f"ginger_{camera}_{int(time.time())}.jpg"
        path = Path(save_to)
        path.write_bytes(data)
        return path

    def joints(self) -> Dict[str, Any]:
        return self._json("GET", "/api/snapshot").get("data", {}).get("bridge", {}).get("data", {}).get("joints", {})

    def say_and_plan(self, text: str) -> Dict[str, Any]:
        return self._json("POST", "/api/ai/text", {"text": text, "execute": False, "source": "student-sdk"})

    def submit_command(self, text: str, execute: bool = True, confirm: bool = True) -> Dict[str, Any]:
        body = {"text": text, "execute": execute, "source": "student-sdk"}
        if execute and confirm:
            body["confirmation"] = "确认执行任务"
        return self._json("POST", "/api/ai/text", body)

    def execute(self, text: str) -> Dict[str, Any]:
        """Execute one deterministic command through the DGX safety gate."""
        return self.submit_command(text, execute=True, confirm=True)

    def detect(self, camera: str = "sence") -> Dict[str, Any]:
        return self._json("POST", "/api/vision/config", {"camera_id": camera, "confidence": 0.45})

    def capture_photo(self, camera: str = "front") -> Dict[str, Any]:
        """Capture one frame through the DGX media chain."""
        return self._json("POST", "/api/media/photo", {"camera_id": camera})

    def start_recording(self, camera: str = "front") -> Dict[str, Any]:
        return self._json("POST", "/api/media/record/start", {"camera_id": camera})

    def stop_recording(self) -> Dict[str, Any]:
        return self._json("POST", "/api/media/record/stop", {})

    def lidar_diagnostics(self) -> Dict[str, Any]:
        return self._json("GET", "/api/lidar/diagnostics").get("data", {})

    def pointcloud(self) -> Dict[str, Any]:
        return self._json("GET", "/api/lidar/pointcloud").get("data", {})

    def vision_objects(self) -> list[Dict[str, Any]]:
        return self._json("GET", "/api/vision/objects").get("items", [])

    def media_status(self) -> Dict[str, Any]:
        return self._json("GET", "/api/media")

    def _action(self, text: str) -> Dict[str, Any]:
        return self.execute(text)

    def emergency_stop(self) -> Dict[str, Any]:
        return self._action("急停")

    def stop(self) -> Dict[str, Any]:
        return self._action("停止")

    def nod(self) -> Dict[str, Any]:
        return self._action("点头")

    def wave(self) -> Dict[str, Any]:
        return self._action("招手")

    def handshake(self) -> Dict[str, Any]:
        return self._action("握手")

    def move_forward(self, meters: float = 0.5) -> Dict[str, Any]:
        return self._action(f"前进{meters:g}米")

    def move_backward(self, meters: float = 0.5) -> Dict[str, Any]:
        return self._action(f"后退{meters:g}米")

    def strafe_left(self) -> Dict[str, Any]:
        return self._action("向左平移")

    def strafe_right(self) -> Dict[str, Any]:
        return self._action("向右平移")

    def turn_left(self, degrees: int = 15) -> Dict[str, Any]:
        return self._action(f"向左转 {degrees} 度")

    def turn_right(self, degrees: int = 15) -> Dict[str, Any]:
        return self._action(f"向右转 {degrees} 度")

    def head_yaw(self, degrees: int) -> Dict[str, Any]:
        return self._action(f"头部转到 {degrees} 度")

    def head_pitch(self, degrees: int) -> Dict[str, Any]:
        return self._action(f"头部俯仰 {degrees} 度")

    def hand_open(self, side: str = "right") -> Dict[str, Any]:
        return self._action("打开右手" if side == "right" else "打开左手")

    def hand_close(self, side: str = "right", ratio: float = 0.5) -> Dict[str, Any]:
        hand = "右手" if side == "right" else "左手"
        return self._action(f"{hand}半握，比例 {ratio:.1f}")

    def home(self) -> Dict[str, Any]:
        return self._action("恢复初始姿态")

    def start_mapping(self) -> Dict[str, Any]:
        return self._action("开始建图")

    def release_object(self) -> Dict[str, Any]:
        return self._action("放下物体")

    def map_status(self) -> Dict[str, Any]:
        return self._json("GET", "/api/snapshot").get("data", {}).get("map", {})

    def plan_path(self, waypoint: str = "A", preview_only: bool = True) -> Dict[str, Any]:
        return self._json("POST", "/api/navigation/plan", {"waypoint": waypoint, "preview_only": preview_only})

    def create_project_manifest(self, team: str) -> Dict[str, Any]:
        return {"ok": True, "team": team, "note": "Use the App submission tab to archive files with SHA256."}

    def archive_submission(self, path: str) -> Dict[str, Any]:
        p = Path(path)
        return {"ok": p.exists(), "path": str(p), "note": "Submit this file through the classroom App."}
