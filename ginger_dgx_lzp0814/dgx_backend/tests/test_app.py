import json
import os
import sys
import threading
import time
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app


class FakeCamera:
    selected_id = "front"

    def frame(self, camera_id):
        return 7, b"\xff\xd8test-frame\xff\xd9"

    def camera_ids(self):
        return ["front"]

    def select(self, camera_id):
        if camera_id not in self.camera_ids():
            raise ValueError("unknown camera")
        self.selected_id = camera_id
        return {"camera_id": camera_id}


class FakeTransport:
    def __init__(self):
        self.calls = []

    def active(self):
        return "http://robot.test:8765"

    def request(self, path, method="GET", body=None, content_type=None, timeout=30, accept="application/json"):
        self.calls.append({"path": path, "method": method, "body": body})
        payload = {"ok": True, "data": {"executed": True}}
        return 200, app.json_bytes(payload), "application/json; charset=utf-8", 4.2, self.active()


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime_root = tempfile.TemporaryDirectory()
        cls.media_root = tempfile.TemporaryDirectory()
        runtime_root = Path(cls.runtime_root.name)
        cls.env_patcher = patch.dict(os.environ, {
            "GINGER_AUDIT_LOG": str(runtime_root / "events.jsonl"),
            "GINGER_TASK_AUDIT": str(runtime_root / "tasks.jsonl"),
            "GINGER_COURSE_IDEAS": str(runtime_root / "ideas.jsonl"),
            "GINGER_MEDIA_ROOT": cls.media_root.name,
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
        })
        cls.env_patcher.start()
        cfg = app.load_config()
        cls.server = app.DashboardServer(("127.0.0.1", 0), cfg)
        cls.server.camera = FakeCamera()
        cls.server.media = app.MediaManager({"storage_root": cls.media_root.name}, cls.server.camera)
        cls.course_root = tempfile.TemporaryDirectory()
        cls.server.course_ideas_path = Path(cls.course_root.name) / "ideas.jsonl"
        cls.transport = FakeTransport()
        cls.server.transport = cls.transport
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.media_root.cleanup()
        cls.course_root.cleanup()
        cls.runtime_root.cleanup()
        cls.env_patcher.stop()

    def setUp(self):
        self.transport.calls.clear()
        self.server.hardware_identity_for = lambda robot: app.hardware_identity(
            robot,
            "48:b0:2d:10:92:7e" if robot.get("robot_id") == "robot_01" else "48:b0:2d:10:85:91",
        )
        self.server.safety.disarm("test reset", "unit-test")
        self.set_bridge(nearest=1.2)

    def set_bridge(self, nearest=1.2, updated_at=None):
        self.server.store.update("bridge", {
            "ok": True,
            "updated_at": updated_at or app.utc_now(),
            "stale_after_s": 0.75,
            "data": {
                "revision": 12,
                "scan": {
                    "ok": True,
                    "age_s": 0.01,
                    "nearest_m": nearest,
                    "obstacle_stop_m": 0.6,
                    "hard_stop_m": 0.22,
                    "clear_for_forward": nearest >= 0.6,
                    "clear_for_backward": nearest >= 0.6,
                    "clear_for_left": nearest >= 0.6,
                    "clear_for_right": nearest >= 0.6,
                    "clear_for_rotate": nearest >= 0.22,
                },
                "joints": {"received_at": time.time(), "age_s": 0.01, "count": 31, "values": {}},
                "odom": {"ok": True, "x": 0.1, "y": 0.2, "yaw_rad": 0.0, "age_s": 0.01},
                "map_pose": {"ok": True, "x": 0.1, "y": 0.2, "yaw_rad": 0.0, "age_s": 0.01},
                "map": {"ok": True, "age_s": 0.01, "frame_id": "codex_map"},
                "navigation": {"frame_aligned": True, "slam_frame": "codex_map", "global_frame": "codex_map"},
                "safety": {"soft_estop": False, "soft_estop_valid": True, "age_s": 0.01},
            },
        })

    def request_json(self, path, method="GET", body=None, headers=None):
        raw = None if body is None else app.json_bytes(body)
        request = urllib.request.Request(self.base + path, data=raw, method=method)
        if raw is not None:
            request.add_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def test_health_reports_locked_safety_gated_control(self):
        status, payload = self.request_json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["mode"], "safety_gated_control")
        self.assertFalse(payload["runtime"]["armed"])

    def test_snapshot_is_fast_memory_read(self):
        started = time.monotonic()
        status, payload = self.request_json("/api/snapshot")
        self.assertLess(time.monotonic() - started, 0.2)
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["bridge"]["data"]["joints"]["count"], 31)
        self.assertIn("lidar_diagnostics", payload["data"])
        self.assertIn("school_integration", payload["data"])

    def test_lidar_diagnostics_flags_simulated_scan(self):
        bridge = self.server.store.get("bridge")
        bridge["data"]["scan"]["source_kind"] = "simulated"
        bridge["data"]["scan"]["points"] = [[0.0, 1.0]] * 80
        bridge["data"]["scan"]["frame_id"] = "laser"
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/api/lidar/diagnostics")
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["source_kind"], "simulated")
        self.assertFalse(payload["data"]["navigation_allowed"])

    def test_lidar_diagnostics_rejects_cached_scan_when_bridge_is_offline(self):
        bridge = self.server.store.get("bridge")
        bridge["ok"] = False
        bridge["stale"] = True
        bridge["data"]["scan"].update({
            "age_s": 0.01,
            "points": [[0.0, 1.0]] * 80,
            "frame_id": "laser",
        })
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/api/lidar/diagnostics")
        self.assertEqual(status, 200)
        self.assertFalse(payload["data"]["ok"])
        self.assertEqual(payload["data"]["source_kind"], "offline")
        self.assertFalse(payload["data"]["navigation_allowed"])

    def test_lidar_diagnostics_requires_points_and_frame_for_navigation(self):
        status, payload = self.request_json("/api/lidar/diagnostics")
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["source_kind"], "hardware_unverified")
        self.assertFalse(payload["data"]["ok"])
        self.assertFalse(payload["data"]["navigation_allowed"])

    def test_lidar_pointcloud_preserves_frame_topic_and_coordinates(self):
        bridge = self.server.store.get("bridge")
        bridge["data"]["scan"].update({
            "frame_id": "laser",
            "source_topic": "/scan",
            "points_count": 80,
            "points": [[0.0, 1.0]] * 80,
            "points_xy": [
                {"x": 1.0, "y": 0.0, "z": 0.0},
                {"x": 0.0, "y": 0.5, "z": 0.0},
            ],
        })
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/api/lidar/pointcloud")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["frame_id"], "laser")
        self.assertEqual(payload["data"]["source_topic"], "/scan")
        self.assertEqual(payload["data"]["points_count"], 80)
        self.assertEqual(payload["data"]["points"][1]["y"], 0.5)
        self.assertEqual(payload["data"]["source_kind"], "hardware_candidate")
        self.assertFalse(payload["data"]["verified"])

    def test_hardware_verified_requires_robot_serial_and_live_scan_proof(self):
        bridge = self.server.store.get("bridge")
        bridge["data"]["scan"].update({
            "frame_id": "laser",
            "source_topic": "/scan",
            "points_count": 80,
            "points": [[0.0, 1.0]] * 80,
        })
        bridge["data"]["lidar_local"] = {
            "serial_ready": True,
            "scan_topic_live": True,
            "scan_topics": ["/scan"],
            "use_sim_time": False,
            "permission_hint": "Stable RPLIDAR device is readable and writable",
        }
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/api/lidar/diagnostics")
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["source_kind"], "hardware_verified")
        self.assertTrue(payload["data"]["verified"])

    def test_offline_pointcloud_never_reports_cached_scan_as_trusted(self):
        bridge = self.server.store.get("bridge")
        bridge["ok"] = False
        bridge["stale"] = True
        bridge["data"]["scan"].update({
            "ok": True,
            "age_s": 0.01,
            "frame_id": "laser",
            "source_topic": "/scan",
            "points_count": 80,
            "points": [[0.0, 1.0]] * 80,
            "points_xy": [{"x": 1.0, "y": 0.0, "z": 0.0}],
        })
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/api/lidar/pointcloud")
        self.assertEqual(status, 200)
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["data"]["trusted"])
        self.assertEqual(payload["data"]["source_kind"], "offline")

    def test_navigation_rejects_unverified_lidar_even_when_scan_is_fresh(self):
        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
            "confirmation": "现场安全已确认", "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        status, payload = self.request_json(
            "/robot-api/navigation/goto", "POST", {"x": 1.0, "y": 1.0, "theta": 0.0}
        )
        self.assertEqual(status, 423)
        self.assertIn("雷达", payload["error"])
        self.assertEqual(len(self.transport.calls), 0)

    def test_motion_is_locked_before_arm(self):
        status, payload = self.request_json(
            "/robot-api/manual/pulse",
            "POST",
            {"linear_x": 0.1, "duration_sec": 0.2},
        )
        self.assertEqual(status, 423)
        self.assertFalse(payload["ok"])
        self.assertEqual(len(self.transport.calls), 0)

    def test_trunk_joint_is_motion_gated_and_forwarded_once(self):
        request = {
            "joint_key": "lumbar_yaw",
            "target_rad": 0.01,
            "duration_sec": 3.0,
            "confirm": "TRUNK_JOINT_OK",
        }
        status, payload = self.request_json("/robot-api/upper_body/trunk_joint", "POST", request)
        self.assertEqual(status, 423)
        self.assertFalse(payload["ok"])
        self.assertEqual(len(self.transport.calls), 0)

        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True,
            "area_clear": True,
            "operator_present": True,
            "confirmation": "现场安全已确认",
            "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        status, payload = self.request_json("/robot-api/upper_body/trunk_joint", "POST", request)
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(self.transport.calls), 1)
        self.assertEqual(self.transport.calls[0]["path"], "/api/upper_body/trunk_joint")
        forwarded = json.loads(self.transport.calls[0]["body"].decode("utf-8"))
        self.assertEqual(forwarded["joint_key"], "lumbar_yaw")

    def test_trunk_joint_rejects_unsupported_or_out_of_range_targets(self):
        for request in (
            {"joint_key": "neck_yaw", "target_rad": 0.01, "confirm": "TRUNK_JOINT_OK"},
            {"joint_key": "knee", "target_rad": 0.8, "confirm": "TRUNK_JOINT_OK"},
            {"joint_key": "knee", "target_rad": 0.01, "confirm": "wrong"},
        ):
            status, payload = self.request_json("/robot-api/upper_body/trunk_joint", "POST", request)
            self.assertEqual(status, 400)
            self.assertFalse(payload["ok"])
        self.assertEqual(len(self.transport.calls), 0)

    def test_stop_is_allowed_and_forwarded_once_while_locked(self):
        status, payload = self.request_json("/robot-api/safety/estop", "POST", {})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(self.transport.calls), 1)
        self.assertEqual(self.transport.calls[0]["path"], "/api/safety/estop")
        self.assertEqual(payload["data"]["_dgx"]["forward_attempts"], 1)

    def test_near_obstacle_rejects_arm(self):
        self.set_bridge(nearest=0.4)
        status, payload = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True,
            "area_clear": True,
            "operator_present": True,
            "confirmation": "现场安全已确认",
            "ttl_s": 120,
        })
        self.assertEqual(status, 423)
        self.assertIn("小于解锁距离", payload["message"])

    def test_unknown_estop_rejects_arm(self):
        bridge = self.server.store.get("bridge")
        bridge["data"]["safety"] = {"soft_estop": "unknown", "soft_estop_valid": False}
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True,
            "area_clear": True,
            "operator_present": True,
            "confirmation": "现场安全已确认",
            "ttl_s": 120,
        })
        self.assertEqual(status, 423)
        self.assertIn("急停状态", payload["message"])

    def test_arm_then_directional_motion(self):
        status, payload = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True,
            "area_clear": True,
            "operator_present": True,
            "confirmation": "现场安全已确认",
            "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["runtime"]["armed"])
        status, payload = self.request_json(
            "/robot-api/manual/pulse",
            "POST",
            {"linear_x": 0.08, "duration_sec": 0.1},
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(self.transport.calls), 1)

    def test_original_site_is_rewritten_through_dgx(self):
        with urllib.request.urlopen(self.base + "/original/", timeout=3) as response:
            html = response.read().decode("utf-8")
        self.assertIn("/original/static/app.js", html)
        self.assertIn("/robot-api/", html)
        self.assertIn(app.INTEGRATED_SITE_VERSION, html)
        self.assertNotIn("__SITE_VERSION__", html)

    def test_embedded_original_site_recommends_top_level_dgx_origin(self):
        with urllib.request.urlopen(self.base + "/original/static/app.js", timeout=3) as response:
            javascript = response.read().decode("utf-8")
        self.assertIn("window.top.location.origin", javascript)
        self.assertIn("const accessUrl = integratedOrigin ||", javascript)

    def test_photo_is_persisted_on_dgx_storage(self):
        status, payload = self.request_json("/api/media/photo", "POST", {"camera_id": "front"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["sequence"], 7)
        target = Path(self.media_root.name) / payload["data"]["relative_path"]
        self.assertEqual(target.read_bytes(), b"\xff\xd8test-frame\xff\xd9")

    def test_camera_selection_updates_wifi_priority(self):
        status, payload = self.request_json("/api/camera/select", "POST", {"camera_id": "front"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["camera_id"], "front")

    def test_camera_hub_does_not_advance_identical_cached_frames(self):
        store = app.SnapshotStore()
        hub = app.CameraHub({"default_camera": "front", "sources": [{
            "id": "front", "label": "front", "url": "http://camera/frame.jpg",
            "initial_delay_s": 0, "selected_interval_s": 0.01, "interval_s": 0.01,
            "timeout_s": 0.1, "unchanged_stale_s": 0.5,
        }]}, store)
        response = (200, b"\xff\xd8same-frame\xff\xd9", "image/jpeg", 1.0)
        with patch("app.http_request", return_value=response):
            hub.start()
            time.sleep(0.65)
            hub.stop()
        sequence, _ = hub.frame("front")
        status = store.get("cameras")["items"]["front"]
        self.assertEqual(sequence, 1)
        self.assertTrue(status["stale"])
        self.assertFalse(status["ok"])
        self.assertEqual(status["fps"], 0.0)

    def test_jpeg_dimensions_reads_sof_without_decoding(self):
        jpeg = (
            b"\xff\xd8"
            b"\xff\xe0\x00\x04AB"
            b"\xff\xc0\x00\x11\x08\x01\xe0\x02\x80\x03"
            b"\x01\x11\x00\x02\x11\x00\x03\x11\x00"
            b"\xff\xd9"
        )
        self.assertEqual(app.jpeg_dimensions(jpeg), (640, 480))
        self.assertEqual(app.jpeg_dimensions(b"not-a-jpeg"), (None, None))

    def test_vision_recall_profile_is_bounded_and_does_not_control_robot(self):
        status, payload = self.request_json("/api/vision/config", "POST", {"confidence": 0.01, "low_light": "auto"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["confidence"], 0.10)
        self.assertEqual(payload["data"]["low_light"], "auto")
        self.assertEqual(len(self.transport.calls), 0)

    def test_astar_routes_through_known_gap(self):
        blocked = np.zeros((12, 12), dtype=bool)
        blocked[6, :] = True
        blocked[6, 5] = False
        path = app.astar_grid_path(blocked, (1, 1), (10, 10))
        self.assertEqual(path[0], (1, 1))
        self.assertEqual(path[-1], (10, 10))
        self.assertIn((5, 6), path)

    def test_navigation_plan_preview_does_not_forward_motion(self):
        original = self.server.planner
        self.server.planner = type("FakePlanner", (), {"plan": lambda _, request: {"goal": {"x": request["x"], "y": request["y"]}, "execution": "preview_only_until_safety_arm"}})()
        try:
            status, payload = self.request_json("/api/navigation/plan", "POST", {"x": 1.0, "y": 2.0})
        finally:
            self.server.planner = original
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["execution"], "preview_only_until_safety_arm")
        self.assertEqual(len(self.transport.calls), 0)

    def test_command_library_has_24_complete_multilingual_commands(self):
        status, payload = self.request_json("/api/commands")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], len(payload["items"]))
        self.assertEqual(payload["count"], 24)
        required = {"command_id", "intent", "zh_examples", "yue_examples", "en_examples", "slots", "safety_rules", "robot_api_mapping"}
        self.assertTrue(all(required.issubset(item) for item in payload["items"]))
        command_ids = {item["command_id"] for item in payload["items"]}
        self.assertTrue({"move_forward_0_5m", "move_forward_1m", "move_backward_0_5m", "return_home"}.isdisjoint(command_ids))
        handshake = next(item for item in payload["items"] if item["command_id"] == "handshake")
        self.assertNotIn("person_confirmed", handshake["safety_rules"])

    def test_intent_route_recognizes_directional_command_variants(self):
        for text in ("向前走", "向左转", "向右转", "低速向前走", "向左平移"):
            with self.subTest(text=text):
                self.assertEqual(app.route_language_intent(text)["route"], "command")

    def test_non_robot_language_request_routes_to_chat_without_transport(self):
        with patch("app.post_json", return_value={"accepted": False, "reason": "not a robot command"}):
            status, payload = self.request_json("/api/ai/text", "POST", {"text": "打开淘宝", "execute": True})
        self.assertEqual(status, 200)
        self.assertEqual(payload["type"], "chat")
        self.assertEqual(payload["route"]["route"], "chat")
        self.assertIsNone(payload["task"])
        self.assertEqual(len(self.transport.calls), 0)

    def test_single_character_text_does_not_execute(self):
        with patch("app.post_json", return_value={"accepted": False}):
            status, payload = self.request_json("/api/ai/text", "POST", {"text": "1", "execute": False})
        self.assertEqual(status, 200)
        self.assertEqual(payload["type"], "chat")
        self.assertIsNone(payload["task"])
        self.assertEqual(len(self.transport.calls), 0)

    def test_language_motion_requires_unlock(self):
        with patch("app.post_json", return_value={"accepted": True}):
            status, payload = self.request_json("/api/ai/text", "POST", {"text": "向左转", "execute": True})
        self.assertEqual(status, 423)
        self.assertEqual(payload["task"]["state"], "rejected")
        self.assertEqual(len(self.transport.calls), 0)

    def test_language_motion_requires_second_confirmation(self):
        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
            "confirmation": "现场安全已确认", "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        with patch("app.post_json", return_value={"accepted": True}):
            status, payload = self.request_json("/api/ai/text", "POST", {"text": "向左转", "execute": True})
        self.assertEqual(status, 200)
        self.assertEqual(payload["task"]["state"], "awaiting_confirmation")
        self.assertEqual(len(self.transport.calls), 0)

    def test_explicit_confirmed_language_motion_executes_in_one_request(self):
        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
            "confirmation": "现场安全已确认", "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        with patch("app.post_json", return_value={"accepted": True}):
            status, payload = self.request_json("/api/ai/text", "POST", {
                "text": "向左转", "execute": True, "confirmation": "确认执行任务", "source": "desktop-app",
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["accepted"])
        self.assertTrue(payload["execution"]["executed"])
        self.assertEqual(payload["task"]["state"], "succeeded")
        self.assertEqual(self.transport.calls[0]["path"], "/api/manual/pulse")

    def test_stop_language_command_executes_while_locked(self):
        with patch("app.post_json", return_value={"accepted": True}):
            status, payload = self.request_json("/api/ai/text", "POST", {"text": "停止", "execute": True})
        self.assertEqual(status, 200)
        self.assertEqual(payload["task"]["state"], "succeeded")
        self.assertEqual(self.transport.calls[0]["path"], "/api/navigation/cmd")

    def test_calibrated_template_executes_after_unlock_and_confirmation(self):
        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
            "confirmation": "现场安全已确认", "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        parsed = {
            "accepted": True,
            "command": {
                "command_id": "bend", "requires_unlock": True,
                "robot_api_mapping": {"kind": "template", "template": "bend"},
            },
        }
        task = self.server.tasks.create("unit-test", "弯腰", parsed, True, robot_id="robot_01")
        with patch.object(self.server, "_execute_calibrated_csv_template", return_value=(200, {"ok": True})) as execute:
            status, task = self.server._execute_language_task(task, "unit-test", "robot_01")
        self.assertEqual(status, 200)
        self.assertEqual(task["state"], "succeeded")
        self.assertTrue(task["execution"]["executed"])
        execute.assert_called_once_with("bend", "robot_01")

    def test_uncalibrated_template_remains_blocked(self):
        with patch.object(self.server, "_calibrated_template", return_value=None):
            status, payload = self.server._execute_calibrated_csv_template("not_calibrated", "robot_01")
        self.assertEqual(status, 423)
        self.assertFalse(payload["ok"])

    def test_calibrated_template_accepts_verified_hardware_identity(self):
        calibration = {
            "calibrated": True,
            "candidate_payload": {
                "source_csv": "/vendor/ginger_robot/install/share/robot_animation/files/206.csv",
                "arm_scale": 0.6, "speed_scale": 1.0, "prep_sec": 1.0,
                "hold_sec": 0.0, "return_sec": 1.0, "duration_sec": 4.3,
            },
        }
        self.server.safety.arm({
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
        }, "unit-test")
        completed = type("Completed", (), {
            "returncode": 0, "stdout": '{"ok":true}', "stderr": "",
        })()
        with patch.object(self.server, "_calibrated_template", return_value=calibration), \
                patch.object(app.subprocess, "run", return_value=completed):
            status, payload = self.server._execute_calibrated_csv_template("nod_once", "robot_01")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])

    def test_stale_odom_rejects_motion_after_arm(self):
        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
            "confirmation": "现场安全已确认", "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        bridge = self.server.store.get("bridge")
        bridge["data"]["odom"]["age_s"] = 2.0
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/robot-api/manual/pulse", "POST", {"linear_x": 0.08, "duration_sec": 0.1})
        self.assertEqual(status, 423)
        self.assertIn("里程计", payload["error"])
        self.assertEqual(len(self.transport.calls), 0)

    def test_dataset_capture_writes_manifest_with_pose_context(self):
        status, payload = self.request_json("/api/media/dataset/capture", "POST", {
            "session_id": "unit_test",
            "camera_ids": ["front"],
        })
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["count"], 1)
        manifest = Path(self.media_root.name) / payload["data"]["manifest_path"]
        sample = json.loads(manifest.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(sample["odom"]["x"], 0.1)
        session = manifest.parent
        for name in ("odom.json", "scan_summary.json", "yolo_result.json", "timestamp.txt"):
            self.assertTrue((session / name).is_file())

    def test_fleet_has_six_isolated_robot_profiles(self):
        status, payload = self.request_json("/api/fleet")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["items"]), 6)
        self.assertEqual(len({item["robot_id"] for item in payload["items"]}), 6)
        self.assertEqual(len({item["data_root"] for item in payload["items"]}), 6)
        self.assertEqual(
            next(item for item in payload["items"] if item["robot_id"] == "robot_02")["state_bridge_port"],
            8767,
        )
        self.assertEqual(
            next(item for item in payload["items"] if item["robot_id"] == "robot_02")["gateway_state_bridge_url"],
            "http://192.168.1.203:8767",
        )
        by_id = {item["robot_id"]: item for item in payload["items"]}
        self.assertEqual(by_id["robot_01"]["platform_endpoint"], "http://192.168.1.217:8877")
        self.assertEqual(by_id["robot_02"]["platform_endpoint"], "http://192.168.1.203:8877")
        self.assertEqual(by_id["robot_02"]["expected_jetson_ip"], "192.168.1.203")
        self.assertEqual(
            [item["device_type"] for item in payload["items"]].count("ginger"), 3,
        )
        self.assertEqual(
            [item["device_type"] for item in payload["items"]].count("patrol"), 3,
        )
        enabled = {item["robot_id"] for item in payload["items"] if item["enabled"]}
        self.assertEqual(enabled, {"robot_01", "robot_02"})

    def test_command_catalog_excludes_removed_navigation_teaching_tasks(self):
        status, payload = self.request_json("/api/commands")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["items"]), 24)
        removed_intents = {"mapping", "patrol", "patrol_stop", "navigate"}
        self.assertFalse(removed_intents.intersection({item["intent"] for item in payload["items"]}))
        for text in ("开始建图", "保存地图", "导航到 x=1 y=2", "开始巡航", "start mapping"):
            parsed = self.server.commands.parse(text)
            self.assertFalse(parsed["accepted"])
            self.assertIn("不包含导航", parsed["clarification"])

    def test_robot02_snapshot_is_explicitly_unavailable_without_bridge(self):
        status, payload = self.request_json("/api/fleet/robot_02/snapshot")
        self.assertEqual(status, 503)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["robot_id"], "robot_02")

    def test_robot02_motion_is_blocked_until_commissioned(self):
        status, payload = self.request_json(
            "/robot-api/manual/pulse", "POST", {"linear_x": 0.05, "duration_sec": 0.1},
            {"X-Ginger-Robot-Id": "robot_02"},
        )
        self.assertEqual(status, 423)
        self.assertEqual(payload["robot_id"], "robot_02")
        self.assertEqual(len(self.transport.calls), 0)

    def test_robot02_runtime_arm_is_blocked_until_commissioned(self):
        robot = next(item for item in self.server.fleet_config["robots"] if item["robot_id"] == "robot_02")
        previous = robot["enabled"]
        robot["enabled"] = False
        try:
            status, payload = self.request_json(
                "/api/runtime/arm", "POST", {
                    "physical_estop_ready": True, "area_clear": True, "operator_present": True,
                    "confirmation": "现场安全已确认", "ttl_s": 120,
                },
                {"X-Ginger-Robot-Id": "robot_02"},
            )
        finally:
            robot["enabled"] = previous
        self.assertEqual(status, 423)
        self.assertEqual(payload["robot_id"], "robot_02")
        self.assertFalse(self.server.safety_for("robot_02").status()["armed"])

    def test_hardware_identity_can_be_augmented_by_jetson_ip(self):
        robot = {"expected_mac": "48:B0:2D:10:85:91", "hardware_ip": "192.168.1.200", "expected_jetson_ip": "192.168.1.87", "edge_management_ip": "192.168.1.87"}
        with patch("app.read_neighbor_mac", return_value="48:b0:2d:10:85:91"):
            identity = app.DashboardServer.hardware_identity_for(self.server, robot)
        self.assertTrue(identity["hardware_identity_verified"])
        self.assertTrue(identity["jetson_identity_verified"])
        self.assertTrue(identity["identity_verified"])
        robot["edge_management_ip"] = "192.168.1.99"
        with patch("app.read_neighbor_mac", return_value="48:b0:2d:10:85:91"):
            identity = app.DashboardServer.hardware_identity_for(self.server, robot)
        self.assertFalse(identity["identity_verified"])

    def test_fleet_dashboard_snapshot_reads_nested_bridge_state(self):
        robot = self.server.fleet_robot("robot_02")
        self.assertIsNotNone(robot)
        configured = next(item for item in self.server.fleet_config["robots"] if item["robot_id"] == "robot_02")
        previous_enabled = configured["enabled"]
        configured["enabled"] = True

        def dashboard_request(url, **_kwargs):
            if url.endswith("/api/health"):
                return 200, app.json_bytes({"ok": True}), "application/json", 1.0
            if url.endswith("/api/snapshot"):
                return 200, app.json_bytes({
                    "ok": True,
                    "data": {
                        "robot_id": "robot_02",
                        "hardware_mac": "48:b0:2d:10:85:91",
                        "bridge": {"ok": True},
                    },
                }), "application/json", 2.0
            raise AssertionError(f"unexpected fleet probe: {url}")

        try:
            with patch("app.http_request", side_effect=dashboard_request):
                items = self.server.fleet_status()
                snapshot = self.server.fleet_snapshot("robot_02")
        finally:
            configured["enabled"] = previous_enabled
        item = next(value for value in items if value["robot_id"] == "robot_02")
        self.assertTrue(item["state_bridge_online"])
        self.assertTrue(item["control_ready"])
        self.assertFalse(item["read_only"])
        self.assertFalse(snapshot["read_only"])

    def test_robot02_commission_persists_enabled_flag(self):
        configured = next(item for item in self.server.fleet_config["robots"] if item["robot_id"] == "robot_02")
        previous_enabled = configured["enabled"]
        fleet_yaml = Path(self.runtime_root.name) / "robots_commission_test.yaml"
        try:
            with patch.dict(os.environ, {"GINGER_FLEET_YAML": str(fleet_yaml)}):
                status, payload = self.request_json("/api/fleet/robot_02/commission", "POST", {"enabled": True})
            self.assertEqual(status, 200)
            self.assertTrue(payload["ok"])
            self.assertTrue(payload["enabled"])
            self.assertTrue(configured["enabled"])
            self.assertEqual(payload["persisted_to"], str(fleet_yaml))
            self.assertIn('"enabled": true', fleet_yaml.read_text(encoding="utf-8"))
            with patch.dict(os.environ, {"GINGER_FLEET_YAML": str(fleet_yaml)}):
                status, payload = self.request_json("/api/fleet/robot_02/commission", "POST", {"enabled": False})
            self.assertEqual(status, 200)
            self.assertFalse(configured["enabled"])
            self.assertIn('"enabled": false', fleet_yaml.read_text(encoding="utf-8"))
        finally:
            configured["enabled"] = previous_enabled
            if fleet_yaml.exists():
                fleet_yaml.unlink()

    def test_robot02_motion_blocked_when_commissioned_but_bridge_offline(self):
        configured = next(item for item in self.server.fleet_config["robots"] if item["robot_id"] == "robot_02")
        previous_enabled = configured["enabled"]
        configured["enabled"] = True
        try:
            self.server.store.update("bridge_robot_02", {
                "ok": False, "error": "offline", "identity_match": None,
                "reported_robot_id": None, "updated_at": app.utc_now(), "stale_after_s": 5.0,
            })
            status, payload = self.request_json(
                "/robot-api/manual/pulse", "POST", {"linear_x": 0.05, "duration_sec": 0.1},
                {"X-Ginger-Robot-Id": "robot_02"},
            )
            self.assertEqual(status, 423)
            self.assertIn("状态桥离线", payload["error"])
            self.assertEqual(len(self.transport.calls), 0)
        finally:
            configured["enabled"] = previous_enabled

    def test_robot02_motion_blocked_on_identity_mismatch(self):
        configured = next(item for item in self.server.fleet_config["robots"] if item["robot_id"] == "robot_02")
        previous_enabled = configured["enabled"]
        configured["enabled"] = True
        try:
            self.server.store.update("bridge_robot_02", {
             "ok": True, "identity_match": False, "reported_robot_id": "robot_99",
                "data": {"robot_id": "robot_99"}, "updated_at": app.utc_now(), "stale_after_s": 0.8,
            })
            status, payload = self.request_json(
                "/robot-api/manual/pulse", "POST", {"linear_x": 0.05, "duration_sec": 0.1},
                {"X-Ginger-Robot-Id": "robot_02"},
            )
            self.assertEqual(status, 423)
            self.assertIn("identity mismatch", payload["error"])
            self.assertEqual(len(self.transport.calls), 0)
        finally:
            configured["enabled"] = previous_enabled

    def test_robot02_motion_passes_commission_gate_when_identity_matches(self):
        configured = next(item for item in self.server.fleet_config["robots"] if item["robot_id"] == "robot_02")
        previous_enabled = configured["enabled"]
        configured["enabled"] = True
        forwarded = {}

        def fake_forward(path, payload, source, task_id=None, robot_id="robot_01"):
            forwarded["path"] = path
            forwarded["robot_id"] = robot_id
            return 200, {"ok": True, "robot_id": robot_id}

        try:
            self.server.store.update("bridge_robot_02", {
                 "ok": True, "identity_match": True, "reported_robot_id": "robot_02",
                "data": {"robot_id": "robot_02"}, "updated_at": app.utc_now(), "stale_after_s": 0.8,
            })
            with patch.object(self.server, "forward_action", side_effect=fake_forward):
                status, payload = self.request_json(
                    "/robot-api/manual/pulse", "POST", {"linear_x": 0.05, "duration_sec": 0.1},
                    {"X-Ginger-Robot-Id": "robot_02"},
                )
            self.assertEqual(status, 200)
            self.assertTrue(payload["ok"])
            self.assertEqual(forwarded["robot_id"], "robot_02")
            self.assertEqual(forwarded["path"], "/api/manual/pulse")
        finally:
            configured["enabled"] = previous_enabled

    def test_fleet_status_reports_robot_identity_fields(self):
        bridge = self.server.store.get("bridge")
        original_data = dict(bridge.get("data", {}))
        try:
            bridge["data"]["robot_id"] = "robot_01"
            bridge["data"]["machine_id"] = "machine-1"
            bridge["data"]["hostname"] = "cmros"
            items = self.server.fleet_status()
            item = next(value for value in items if value["robot_id"] == "robot_01")
            self.assertEqual(item["reported_robot_id"], "robot_01")
            self.assertEqual(item["reported_machine_id"], "machine-1")
            self.assertEqual(item["reported_hostname"], "cmros")
            self.assertTrue(item["identity_match"])
        finally:
            bridge["data"] = original_data

        def dashboard_request(url, **_kwargs):
            if url.endswith("/api/health"):
                return 200, app.json_bytes({"ok": True}), "application/json", 1.0
            if url.endswith("/api/snapshot"):
                return 200, app.json_bytes({
                    "ok": True,
                    "data": {"robot_id": "robot_02", "machine_id": "machine-2", "hostname": "cmros2"},
                }), "application/json", 2.0
            raise AssertionError(f"unexpected fleet probe: {url}")

        with patch("app.http_request", side_effect=dashboard_request):
            items = self.server.fleet_status()
        item = next(value for value in items if value["robot_id"] == "robot_02")
        self.assertEqual(item["reported_robot_id"], "robot_02")
        self.assertEqual(item["reported_machine_id"], "machine-2")
        self.assertEqual(item["reported_hostname"], "cmros2")

    def test_course_idea_requires_fields_and_persists(self):
        status, payload = self.request_json("/api/course/ideas", "POST", {"student_id": "group-1"})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        status, payload = self.request_json("/api/course/ideas", "POST", {
            "student_id": "group-1", "title": "弱网巡检", "problem": "链路切换时保持最新状态", "week": 19,
            "sensors": "LiDAR, odom", "safety": "断链拒绝运动", "milestone": "四周内完成回放测试",
        })
        self.assertEqual(status, 201)
        self.assertEqual(payload["data"]["week"], 19)
        saved = json.loads(self.server.course_ideas_path.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(saved["title"], "弱网巡检")
        status, payload = self.request_json("/api/course/ideas", "POST", {
            "student_id": "group-rl", "title": "SAC 影子控制", "problem": "比较连续控制策略",
            "track": "research52", "week": 52,
        })
        self.assertEqual(status, 201)
        self.assertEqual(payload["data"]["track"], "research52")
        self.assertEqual(payload["data"]["week"], 52)

    def test_confirming_one_task_does_not_execute_another(self):
        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
            "confirmation": "现场安全已确认", "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        with patch("app.post_json", return_value={"accepted": True}):
            _, first = self.request_json("/api/ai/text", "POST", {"text": "向左转", "execute": True})
            _, second = self.request_json("/api/ai/text", "POST", {"text": "向右转", "execute": True})
        first_id = first["task"]["task_id"]
        second_id = second["task"]["task_id"]
        status, confirmed = self.request_json(f"/api/tasks/{first_id}/confirm", "POST", {"confirmation": "确认执行任务"})
        self.assertEqual(status, 200)
        self.assertEqual(confirmed["task"]["state"], "succeeded")
        _, untouched = self.request_json(f"/api/tasks/{second_id}")
        self.assertEqual(untouched["task"]["state"], "awaiting_confirmation")
        self.assertEqual(len(self.transport.calls), 1)

    def test_stale_map_and_tf_block_navigation_execution(self):
        status, _ = self.request_json("/api/runtime/arm", "POST", {
            "physical_estop_ready": True, "area_clear": True, "operator_present": True,
            "confirmation": "现场安全已确认", "ttl_s": 120,
        })
        self.assertEqual(status, 200)
        bridge = self.server.store.get("bridge")
        bridge["data"]["map"]["age_s"] = 5.0
        bridge["data"]["navigation"]["frame_aligned"] = False
        self.server.store.update("bridge", bridge)
        status, payload = self.request_json("/robot-api/navigation/goto", "POST", {"x": 1.0, "y": 1.0, "theta": 0.0})
        self.assertEqual(status, 423)
        self.assertTrue("地图" in payload["error"] or "坐标系" in payload["error"])
        self.assertEqual(len(self.transport.calls), 0)


if __name__ == "__main__":
    unittest.main()
