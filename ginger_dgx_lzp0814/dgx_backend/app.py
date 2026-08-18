#!/usr/bin/env python3
"""DGX-hosted Ginger control, telemetry, AI and original-site gateway."""

from __future__ import annotations

import argparse
import heapq
import json
import math
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlparse, urlsplit, urlunsplit

from orchestrator import CommandLibrary, TaskRegistry


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
ORIGINAL_ROOT = ROOT / "original_v32"
CONFIG_PATH = Path(os.environ.get("GINGER_DGX_CONFIG", ROOT / "config.json"))
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
MAX_BODY_BYTES = 24 * 1024 * 1024
INTEGRATED_SITE_VERSION = "20260807-v9-r2"
COMMAND_LIBRARY_PATH = ROOT / "orchestrator" / "commands.json"
JETSON_EDGE_MANIFEST = ROOT / "jetson" / "voice_nav" / "model_manifest.json"

MOTION_PATHS = {
    "/api/manual/pulse",
    "/api/teleop/local",
    "/api/navigation/velocity",
    "/api/navigation/set_pose",
    "/api/navigation/goto",
    "/api/navigation/cmd",
    "/api/upper_body/minimal_motion",
    "/api/upper_body/head_yaw",
    "/api/upper_body/head_joint",
    "/api/upper_body/trunk_joint",
    "/api/upper_body/left_hand",
    "/api/upper_body/right_hand",
    "/api/upper_body/hand_finger",
    "/api/upper_body/arm",
    "/api/upper_body/arm_joint",
    "/api/upper_body/reset_home",
    "/api/upper_body/home/capture",
    "/api/slam/stationary_build",
    "/api/slam/standard/start",
    "/api/slam/standard/stop",
}
UNLOCKED_POST_PATHS = {
    "/api/safety/estop",
    "/api/vision/yolo/smoke",
    "/api/slam/snapshot",
    "/api/slam/standard/export",
}
KNOWN_POST_PATHS = MOTION_PATHS | UNLOCKED_POST_PATHS
STOP_COMMANDS = {"stop", "cancel", "pause", "emergency_stop", "estop"}
TRUNK_JOINT_LIMITS_RAD = {
    "knee": 0.45,
    "lumbar_pitch": 0.52,
    "lumbar_roll": 0.45,
    "lumbar_yaw": 0.70,
}


def validated_trunk_joint_payload(payload: dict[str, Any]) -> dict[str, Any]:
    joint_key = str(payload.get("joint_key", "")).strip().lower()
    if joint_key not in TRUNK_JOINT_LIMITS_RAD:
        raise ValueError(f"unsupported trunk joint key: {joint_key or 'missing'}")
    try:
        target_rad = float(payload.get("target_rad"))
        duration_sec = float(payload.get("duration_sec", 3.0))
    except (TypeError, ValueError) as exc:
        raise ValueError("target_rad and duration_sec must be numeric") from exc
    if not math.isfinite(target_rad) or abs(target_rad) > TRUNK_JOINT_LIMITS_RAD[joint_key]:
        raise ValueError(f"target_rad exceeds {joint_key} limit")
    if not math.isfinite(duration_sec) or not 2.0 <= duration_sec <= 6.0:
        raise ValueError("duration_sec must be between 2.0 and 6.0")
    if str(payload.get("confirm", "")) != "TRUNK_JOINT_OK":
        raise ValueError("missing or invalid trunk confirmation phrase")
    return {
        "joint_key": joint_key,
        "target_rad": target_rad,
        "duration_sec": duration_sec,
        "confirm": "TRUNK_JOINT_OK",
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def normalize_mac(value: Any) -> str | None:
    """Normalize MAC values before comparing hardware identity across Linux tools."""
    text = re.sub(r"[^0-9a-f]", "", str(value or "").lower())
    if len(text) != 12 or not re.fullmatch(r"[0-9a-f]{12}", text):
        return None
    return ":".join(text[index:index + 2] for index in range(0, 12, 2))


def read_neighbor_mac(ip_address: str | None) -> str | None:
    """Read the DGX neighbor table without probing or changing the network."""
    ip_address = str(ip_address or "").strip()
    if not ip_address:
        return None
    try:
        proc = subprocess.run(
            ["ip", "neigh", "show", ip_address],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        for token in proc.stdout.split():
            mac = normalize_mac(token)
            if mac:
                return mac
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        arp_path = Path("/proc/net/arp")
        if arp_path.is_file():
            for line in arp_path.read_text(encoding="utf-8", errors="replace").splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 4 and parts[0] == ip_address:
                    return normalize_mac(parts[3])
    except OSError:
        pass
    return None


def hardware_identity(robot: dict[str, Any], neighbor_mac: str | None = None) -> dict[str, Any]:
    expected = normalize_mac(robot.get("expected_mac"))
    observed = normalize_mac(neighbor_mac)
    if expected is None:
        state = "not_configured"
        verified = False
    elif observed is None:
        state = "unknown"
        verified = False
    elif observed == expected:
        state = "verified"
        verified = True
    else:
        state = "mismatch"
        verified = False
    return {
        "expected_mac": expected,
        "neighbor_mac": observed,
        "hardware_identity": state,
        "hardware_identity_verified": verified,
        "identity_verified": verified,
    }


def identity_gate_passed(identity: dict[str, Any]) -> bool:
    """Use the combined identity when configured, with hardware-only compatibility."""
    return bool(identity.get("identity_verified", identity.get("hardware_identity_verified")))


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def jpeg_dimensions(payload: bytes) -> tuple[int | None, int | None]:
    """Read JPEG dimensions without decoding the frame on the dashboard CPU."""
    if len(payload) < 4 or payload[:2] != b"\xff\xd8":
        return None, None
    offset = 2
    sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while offset + 4 <= len(payload):
        if payload[offset] != 0xFF:
            offset += 1
            continue
        marker = payload[offset + 1]
        offset += 2
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            continue
        if offset + 2 > len(payload):
            break
        length = int.from_bytes(payload[offset:offset + 2], "big")
        if length < 2 or offset + length > len(payload):
            break
        if marker in sof_markers and length >= 7:
            height = int.from_bytes(payload[offset + 3:offset + 5], "big")
            width = int.from_bytes(payload[offset + 5:offset + 7], "big")
            return width, height
        offset += length
    return None, None


def http_request(
    url: str,
    method: str = "GET",
    body: bytes | None = None,
    content_type: str | None = None,
    timeout: float = 10.0,
    accept: str = "application/json",
) -> tuple[int, bytes, str, float]:
    headers = {"Accept": accept, "Connection": "close"}
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    started = time.monotonic()
    try:
        with NO_PROXY.open(request, timeout=timeout) as response:
            payload = response.read()
            return (
                int(response.status),
                payload,
                response.headers.get("Content-Type", "application/octet-stream"),
                (time.monotonic() - started) * 1000,
            )
    except urllib.error.HTTPError as exc:
        return (
            int(exc.code),
            exc.read(),
            exc.headers.get("Content-Type", "application/json; charset=utf-8"),
            (time.monotonic() - started) * 1000,
        )


def post_json(url: str, value: Any, timeout: float = 15.0) -> dict[str, Any]:
    status, payload, _, _ = http_request(
        url,
        method="POST",
        body=json_bytes(value),
        content_type="application/json; charset=utf-8",
        timeout=timeout,
    )
    decoded = json.loads(payload.decode("utf-8", errors="replace"))
    if status >= 400:
        raise RuntimeError(decoded.get("error", f"HTTP {status}"))
    return decoded


def robot_host_from_cfg(cfg: dict[str, Any], active_url: str | None = None) -> str:
    candidates = []
    if active_url:
        candidates.append(active_url)
    candidates.extend(str(item) for item in cfg.get("robot", {}).get("base_urls", []))
    for item in candidates:
        host = urlparse(item).hostname
        if host:
            return host
    return os.environ.get("GINGER_DEFAULT_ROBOT_HOST", "192.168.1.200")


def capture_robot_rgb_frame(robot_host: str, timeout_s: float = 12.0) -> tuple[bytes, dict[str, Any]]:
    """Capture one RGB frame from the robot ROS camera without issuing motion commands."""
    try:
        import paramiko  # type: ignore
    except Exception as exc:
        raise RuntimeError(f"paramiko unavailable for robot SSH capture: {exc}") from exc

    robot_user = os.environ.get("GINGER_ROBOT_SSH_USER", "ginger")
    robot_password = os.environ.get("GINGER_ROBOT_SSH_PASSWORD", "")
    if not robot_password:
        raise RuntimeError("GINGER_ROBOT_SSH_PASSWORD is required for robot SSH capture")
    token = uuid.uuid4().hex
    remote_script = f"/tmp/capture_grasp_cup_rgb_{token}.py"
    remote_image = f"/tmp/grasp_cup_rgb_{token}.jpg"
    remote_meta = f"/tmp/grasp_cup_rgb_{token}.json"
    robot_py = f'''
from __future__ import print_function
import json
import cv2
import rospy
from sensor_msgs.msg import Image, CameraInfo
from cv_bridge import CvBridge

rospy.init_node('grasp_cup_rgb_capture_once', anonymous=True)
bridge = CvBridge()
info = rospy.wait_for_message('/camera/rgb/camera_info', CameraInfo, timeout=8.0)
rgb_msg = rospy.wait_for_message('/camera/rgb/image_raw', Image, timeout=8.0)
rgb = bridge.imgmsg_to_cv2(rgb_msg, desired_encoding='bgr8')
cv2.imwrite({remote_image!r}, rgb)
meta = {{
    'rgb_topic': '/camera/rgb/image_raw',
    'rgb_frame': rgb_msg.header.frame_id,
    'rgb_shape': list(rgb.shape),
    'K': list(info.K),
    'stamp': {{'secs': rgb_msg.header.stamp.secs, 'nsecs': rgb_msg.header.stamp.nsecs}},
}}
open({remote_meta!r}, 'w').write(json.dumps(meta))
print(json.dumps(meta))
'''

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            robot_host,
            username=robot_user,
            password=robot_password,
            timeout=timeout_s,
            banner_timeout=timeout_s,
            auth_timeout=timeout_s,
        )
        sftp = client.open_sftp()
        with sftp.file(remote_script, "w") as handle:
            handle.write(robot_py)
        cmd = (
            "bash -lc 'source /opt/ros/melodic/setup.bash >/dev/null 2>&1; "
            "source /vendor/ginger_robot/install/setup.bash >/dev/null 2>&1; "
            f"python {remote_script}'"
        )
        stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout_s + 10.0)
        out = stdout.read().decode("utf-8", errors="replace").strip()
        err = stderr.read().decode("utf-8", errors="replace").strip()
        if err:
            raise RuntimeError(err.splitlines()[-1])
        image = sftp.file(remote_image, "rb").read()
        meta_raw = sftp.file(remote_meta, "r").read().decode("utf-8", errors="replace")
        meta = json.loads(meta_raw)
        if out:
            meta["capture_stdout"] = out
        return image, meta
    finally:
        try:
            client.close()
        except Exception:
            pass



TRADITIONAL_TO_SIMPLIFIED = str.maketrans({
    "後": "后", "退": "退", "進": "进", "轉": "转", "錄": "录", "語": "语", "聲": "声",
    "開": "开", "關": "关", "閉": "闭", "啟": "启", "動": "动", "機": "机", "器": "器",
    "認": "认", "識": "识", "檢": "检", "測": "测", "圖": "图", "導": "导", "航": "航",
    "徑": "径", "劃": "划", "規": "规", "劃": "划", "揮": "挥", "續": "续", "線": "线",
    "實": "实", "態": "态", "狀": "状", "態": "态", "顯": "显", "離": "离", "邊": "边",
    "雲": "云", "節": "节", "點": "点", "發": "发", "佈": "布", "數": "数", "據": "据",
    "庫": "库", "紅": "红", "藍": "蓝", "黃": "黄", "綠": "绿", "顏": "颜", "色": "色",
    "體": "体", "給": "给", "將": "将", "會": "会", "這": "这", "個": "个", "邊": "边",
    "裡": "里", "裏": "里", "從": "从", "當": "当", "為": "为", "與": "与", "於": "于",
    "請": "请", "讓": "让", "對": "对", "應": "应", "處": "处", "理": "理", "暫": "暂",
    "優": "优", "級": "级", "險": "险", "驗": "验", "證": "证", "錯": "错", "誤": "误",
    "幫": "帮", "來": "来", "尋": "寻", "嗎": "吗", "麼": "么", "麼": "么", "氣": "气",
})


def simplify_chinese_text(text: str) -> str:
    return str(text or "").translate(TRADITIONAL_TO_SIMPLIFIED)

def dgx_robot_link_diagnostics(values: dict[str, dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    robot_cfg = cfg.get("robot", {})
    interface = str(robot_cfg.get("wired_interface", "enP7s7"))
    sysfs = Path("/sys/class/net") / interface

    def read_sysfs(name: str) -> str | None:
        try:
            return (sysfs / name).read_text(encoding="utf-8").strip()
        except OSError:
            return None

    carrier_text = read_sysfs("carrier")
    carrier = int(carrier_text) if carrier_text in {"0", "1"} else None
    operstate = read_sysfs("operstate")
    link = values.get("link", {})
    bridge = values.get("bridge", {})
    robot_reachable = bool(link.get("ok"))
    bridge_reachable = bool(bridge.get("ok")) and not bool(bridge.get("stale"))
    if carrier == 0 and not robot_reachable and not bridge_reachable:
        state = "wired_carrier_down"
        reason = f"DGX {interface} has no physical carrier and all Ginger endpoints are unreachable."
    elif carrier == 1 and not robot_reachable and not bridge_reachable:
        state = "robot_host_unreachable"
        reason = "RJ45 carrier is present, but Ginger control/state ports are unreachable; check robot power, IP and routing."
    elif bridge_reachable:
        state = "state_bridge_online"
        reason = "Ginger state bridge is reachable."
    elif robot_reachable:
        state = "control_only"
        reason = "Ginger control endpoint is reachable, but the ROS state bridge is offline."
    else:
        state = "endpoint_offline"
        reason = "Ginger endpoints are unreachable and DGX carrier state is unavailable."
    return {
        "state": state,
        "reason": reason,
        "wired_interface": interface,
        "carrier": carrier,
        "operstate": operstate,
        "robot_endpoint_reachable": robot_reachable,
        "state_bridge_reachable": bridge_reachable,
        "configured_control_urls": list(robot_cfg.get("base_urls", [])),
        "configured_bridge_urls": list(robot_cfg.get("state_bridge_urls", [])),
        "endpoint_probes": list(link.get("links", [])) if isinstance(link, dict) else [],
    }


def lidar_diagnostics_from_values(values: dict[str, dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    bridge_entry = values.get("bridge", {})
    bridge_data = bridge_entry.get("data", {}) if isinstance(bridge_entry, dict) else {}
    scan = bridge_data.get("scan", {}) if isinstance(bridge_data, dict) else {}
    slam_entry = values.get("slam", {})
    slam_data = slam_entry.get("data", {}) if isinstance(slam_entry, dict) else {}
    map_state = bridge_data.get("map", {}) if isinstance(bridge_data, dict) else {}
    navigation = bridge_data.get("navigation", {}) if isinstance(bridge_data, dict) else {}
    lidar_local = bridge_data.get("lidar_local", {}) if isinstance(bridge_data, dict) else {}
    transport = dgx_robot_link_diagnostics(values, cfg)

    lidar_cfg = cfg.get("lidar", {})
    max_age_s = float(lidar_cfg.get("max_scan_age_s", cfg.get("safety", {}).get("state_ttl_s", 0.8)))
    min_points = int(lidar_cfg.get("min_points", 30))
    points = scan.get("points", []) if isinstance(scan, dict) else []
    points_count = int(scan.get("points_count", scan.get("valid_count", len(points))) or 0) if isinstance(scan, dict) else 0
    age_s = float(scan.get("age_s", 999.0) if isinstance(scan, dict) else 999.0)
    frame_id = str(scan.get("frame_id", "") if isinstance(scan, dict) else "")
    nearest_m = scan.get("nearest_m") if isinstance(scan, dict) else None
    topics = list(slam_data.get("matched_topics", []) or [])
    nodes = list(slam_data.get("matched_nodes", []) or [])
    text_probe = " ".join([frame_id, json.dumps(topics, ensure_ascii=False), json.dumps(nodes, ensure_ascii=False)]).lower()

    scan_ok = bool(isinstance(scan, dict) and scan.get("ok"))
    bridge_ok = bool(bridge_entry.get("ok")) and not bool(bridge_entry.get("stale"))
    fresh = bridge_ok and scan_ok and age_s <= max_age_s
    has_points = points_count >= min_points
    has_frame = bool(frame_id)
    map_fresh = bool(map_state.get("ok")) and float(map_state.get("age_s", 999.0)) <= float(cfg.get("safety", {}).get("map_ttl_s", 120.0))
    tf_aligned = navigation.get("frame_aligned") is True

    if not bridge_ok and transport["state"] in {"wired_carrier_down", "robot_host_unreachable"}:
        source_kind = "offline"
        reason = transport["reason"]
    elif not bridge_ok:
        source_kind = "offline"
        reason = "State bridge is offline or stale; cached scan timestamps are not trusted."
    elif not scan_ok:
        source_kind = "offline"
        reason = "No valid scan in state bridge snapshot."
    elif not fresh:
        source_kind = "stale"
        reason = f"Scan age {age_s:.2f}s exceeds {max_age_s:.2f}s."
    elif scan.get("source_kind") in {"hardware", "hardware_verified", "rosbag", "simulated", "cached"}:
        source_kind = str(scan.get("source_kind"))
        reason = f"Robot bridge reported source_kind={source_kind}."
    elif scan.get("simulated") or scan.get("use_sim_time") or any(token in text_probe for token in ("gazebo", "stage", "fake", "sim_time", "/clock")):
        source_kind = "simulated"
        reason = "Simulation markers were found in scan/topic metadata."
    elif scan.get("rosbag") or any(token in text_probe for token in ("rosbag", "bag play", "playback")):
        source_kind = "rosbag"
        reason = "Rosbag playback markers were found in scan/topic metadata."
    elif not has_points:
        source_kind = "hardware_unverified"
        reason = f"Fresh scan exists but only {points_count} points were reported."
    elif (
        lidar_local.get("serial_ready") is True
        and lidar_local.get("scan_topic_live") is True
        and lidar_local.get("use_sim_time") is False
    ):
        source_kind = "hardware_verified"
        reason = "Fresh scan, serial permission, ROS scan topic and hardware clock are verified on Ginger."
    else:
        source_kind = "hardware_candidate"
        reason = "Fresh scan with points is present; serial driver still needs USB/udev proof on Ginger."

    navigation_sources = {"hardware_candidate", "hardware_verified"}
    navigation_allowed = (
        fresh
        and has_points
        and has_frame
        and source_kind in navigation_sources
        and map_fresh
        and tf_aligned
    )
    checks = [
        {"name": "bridge_online", "ok": bridge_ok, "detail": bridge_entry.get("source", "")},
        {"name": "robot_transport", "ok": transport["state"] in {"state_bridge_online", "control_only"}, "detail": f"{transport['state']}: {transport['reason']}"},
        {"name": "scan_fresh", "ok": fresh, "detail": f"{age_s:.3f}s / limit {max_age_s:.3f}s"},
        {"name": "scan_points", "ok": has_points, "detail": str(points_count)},
        {"name": "frame_id", "ok": has_frame, "detail": frame_id or "missing"},
        {"name": "not_simulated", "ok": source_kind not in {"simulated", "rosbag"}, "detail": source_kind},
        {"name": "map_fresh", "ok": map_fresh, "detail": str(map_state.get("age_s", "unknown"))},
        {"name": "tf_aligned", "ok": tf_aligned, "detail": json.dumps(navigation, ensure_ascii=False, separators=(",", ":"))[:240]},
        {"name": "serial_permission", "ok": lidar_local.get("serial_ready") is True, "detail": lidar_local.get("permission_hint", "Ginger bridge has not reported local serial diagnostics")},
        {"name": "ros_scan_topic", "ok": lidar_local.get("scan_topic_live") is True, "detail": json.dumps(lidar_local.get("scan_topics", []), ensure_ascii=False)},
        {"name": "hardware_clock", "ok": lidar_local.get("use_sim_time") is False if lidar_local else False, "detail": f"use_sim_time={lidar_local.get('use_sim_time', 'unknown')}"},
    ]
    return {
        "ok": fresh and has_points and has_frame and source_kind in navigation_sources,
        "verified": source_kind == "hardware_verified",
        "source_kind": source_kind,
        "reason": reason,
        "model_hint": lidar_cfg.get("model_hint", "RPLIDAR A2-family serial/USB 2D LiDAR"),
        "navigation_allowed": navigation_allowed,
        "slam_source": "hardware_allowed" if navigation_allowed else "blocked_until_verified",
        "scan": {
            "age_s": age_s,
            "points_count": points_count,
            "frame_id": frame_id,
            "nearest_m": nearest_m,
            "range_max": scan.get("range_max") if isinstance(scan, dict) else None,
            "topic": scan.get("topic", "/scan") if isinstance(scan, dict) else "/scan",
            "source_topic": scan.get("source_topic") if isinstance(scan, dict) else None,
            "source_url": bridge_entry.get("source"),
        },
        "robot_local": lidar_local,
        "transport": transport,
        "checks": checks,
        "school_note": "Windows App should call DGX Platform API; school DB credentials stay on the school-side adapter.",
        "ginger_probe_commands": [
            "lsusb",
            "dmesg | tail -n 80",
            "ls -l /dev/ttyUSB* /dev/serial/by-id/* 2>/dev/null",
            "groups $USER",
            "rosnode list | egrep 'rplidar|scan|slam|cartographer|gmapping|hector'",
            "rostopic hz /scan",
            "rostopic echo -n1 /scan/header",
            "rosparam get /use_sim_time",
        ],
        "acceptance": [
            "RPLIDAR motor rotates and appears as a stable /dev/serial/by-id path.",
            "/scan publishes fresh hardware timestamps without rosbag or simulation markers.",
            "map->odom->base_link->laser TF is connected and changes only with real motion.",
            "Web/App source badge shows hardware_candidate or hardware_verified before navigation.",
        ],
    }


def perception_objects_from_values(values: dict[str, dict[str, Any]], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a stable object-coordinate schema without inventing depth.

    YOLO supplies image boxes. A metric position is reported only when the
    vision service supplied depth/distance and calibration, or an explicit
    bearing. This keeps the UI honest while allowing a depth-enabled service
    to populate coordinates without changing the dashboard API.
    """
    vision = values.get("vision", {})
    items = vision.get("items", {}) if isinstance(vision, dict) else {}
    calibration = cfg.get("camera", {}).get("calibration", {})
    output: list[dict[str, Any]] = []
    for camera_id, result in items.items() if isinstance(items, dict) else []:
        detections = result.get("detections", result.get("objects", [])) if isinstance(result, dict) else []
        for index, detection in enumerate(detections if isinstance(detections, list) else []):
            if not isinstance(detection, dict):
                continue
            bbox = detection.get("bbox", detection.get("box", []))
            bbox = [float(v) for v in bbox[:4]] if isinstance(bbox, list) and len(bbox) >= 4 else []
            center = detection.get("center")
            if not isinstance(center, list) or len(center) < 2:
                center = [round((bbox[0] + bbox[2]) / 2.0, 2), round((bbox[1] + bbox[3]) / 2.0, 2)] if bbox else [None, None]
            depth_m = detection.get("depth_m", detection.get("distance_m"))
            camera_xyz = detection.get("camera_xyz")
            coordinate_status = "provided" if isinstance(camera_xyz, dict) else "unavailable"
            if camera_xyz is None and depth_m is not None and isinstance(calibration, dict):
                try:
                    fx, fy = float(calibration["fx"]), float(calibration["fy"])
                    cx, cy = float(calibration["cx"]), float(calibration["cy"])
                    z = float(depth_m)
                    camera_xyz = {"x": round((float(center[0]) - cx) * z / fx, 4), "y": round((float(center[1]) - cy) * z / fy, 4), "z": round(z, 4)}
                    coordinate_status = "depth_calibrated"
                except (KeyError, TypeError, ValueError, ZeroDivisionError):
                    camera_xyz = None
            robot_xy = detection.get("robot_xy")
            if robot_xy is None and depth_m is not None and detection.get("bearing_rad") is not None:
                try:
                    distance = float(depth_m)
                    bearing = float(detection["bearing_rad"])
                    robot_xy = {"x": round(distance * math.cos(bearing), 4), "y": round(distance * math.sin(bearing), 4), "frame_id": "base_link"}
                    coordinate_status = "bearing_projected"
                except (TypeError, ValueError):
                    robot_xy = None
            output.append({
                "object_id": f"{camera_id}:{index}",
                "camera_id": camera_id,
                "label": detection.get("label", detection.get("class_en", "unknown")),
                "label_zh": detection.get("label_zh", detection.get("class_zh", "未知")),
                "confidence": detection.get("confidence"),
                "bbox": bbox,
                "center_px": center,
                "depth_m": depth_m,
                "camera_xyz": camera_xyz,
                "robot_xy": robot_xy,
                "coordinate_status": coordinate_status,
                "source": detection.get("source", "yolo"),
                "updated_at": result.get("updated_at") if isinstance(result, dict) else None,
            })
    return output


def school_integration_status(cfg: dict[str, Any]) -> dict[str, Any]:
    school = cfg.get("school_integration", {})
    endpoint = str(school.get("adapter_url", "")).strip()
    return {
        "ok": bool(endpoint),
        "mode": school.get("mode", "adapter_pending"),
        "adapter_url": endpoint,
        "client_policy": "Qt/Windows clients never connect directly to the school database.",
        "recommended_flow": "Qt App -> DGX Platform API -> School Integration Adapter -> School Server",
        "supported_auth": school.get("supported_auth", ["OIDC", "LDAP", "REST token"]),
        "required_endpoints": [
            "POST /api/school/login",
            "GET /api/school/courses",
            "POST /api/school/materials",
            "POST /api/school/submissions",
            "POST /api/school/grades",
            "POST /api/school/audit",
        ],
        "secret_policy": "Use .env, OS secret store or server-side token vault. Do not place DB passwords in the installer.",
    }


class SnapshotStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[str, dict[str, Any]] = {}
        self._revision = 0

    def update(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            self._values[key] = value
            self._revision += 1

    def snapshot(self) -> tuple[int, dict[str, dict[str, Any]]]:
        with self._lock:
            return self._revision, dict(self._values)

    def get(self, key: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._values.get(key, {}))


class RoleSessionStore:
    """Local teaching role context; it is not a robot safety credential."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}

    def login(self, role: str, display_name: str) -> dict[str, Any]:
        role = str(role or "student").lower().strip()
        if role not in {"teacher", "student", "developer"}:
            raise ValueError("role must be teacher, student or developer")
        token = secrets.token_urlsafe(24)
        session = {"token": token, "role": role, "display_name": str(display_name or role)[:80], "created_at": utc_now()}
        with self._lock:
            self._sessions[token] = session
        return session

    def get(self, token: str | None) -> dict[str, Any]:
        with self._lock:
            return dict(self._sessions.get(str(token or ""), {"role": "guest", "display_name": "访客"}))

    def logout(self, token: str | None) -> None:
        with self._lock:
            self._sessions.pop(str(token or ""), None)


class RobotTransport:
    """Selects a reachable robot link; POST is never retried."""

    def __init__(self, base_urls: list[str]) -> None:
        self.base_urls = [item.rstrip("/") for item in base_urls]
        self._lock = threading.Lock()
        self._active: str | None = None

    def set_active(self, value: str | None) -> None:
        with self._lock:
            self._active = value

    def active(self) -> str | None:
        with self._lock:
            return self._active

    def ordered(self) -> list[str]:
        active = self.active()
        return ([active] if active else []) + [item for item in self.base_urls if item != active]

    def request(
        self,
        path: str,
        method: str = "GET",
        body: bytes | None = None,
        content_type: str | None = None,
        timeout: float = 30.0,
        accept: str = "application/json",
    ) -> tuple[int, bytes, str, float, str]:
        candidates = self.ordered()
        if method != "GET":
            candidates = candidates[:1]
        last_error: Exception | None = None
        for base in candidates:
            try:
                status, payload, response_type, elapsed = http_request(
                    base + path,
                    method=method,
                    body=body,
                    content_type=content_type,
                    timeout=timeout,
                    accept=accept,
                )
                if method == "GET" and status < 500:
                    self.set_active(base)
                return status, payload, response_type, elapsed, base
            except (OSError, TimeoutError, urllib.error.URLError) as exc:
                last_error = exc
                if method != "GET":
                    break
        raise RuntimeError(f"robot link unavailable: {last_error}")


class StateBridgePoller(threading.Thread):
    def __init__(
        self, urls: list[str], store: SnapshotStore, interval_s: float,
        primary_timeout_s: float = 0.8, fallback_timeout_s: float = 3.0,
    ) -> None:
        super().__init__(name="state-bridge-poller", daemon=True)
        self.urls = [url.rstrip("/") for url in urls]
        self.store = store
        self.interval_s = max(0.05, interval_s)
        self.primary_timeout_s = max(0.2, primary_timeout_s)
        self.fallback_timeout_s = max(self.primary_timeout_s, fallback_timeout_s)
        self.stop_event = threading.Event()
        self.active_url: str | None = None
        self.failures = 0
        self.samples: deque[float] = deque(maxlen=80)

    def ordered(self) -> list[str]:
        return ([self.active_url] if self.active_url else []) + [item for item in self.urls if item != self.active_url]

    def run(self) -> None:
        while not self.stop_event.is_set():
            error: Exception | None = None
            for base in self.ordered():
                try:
                    is_primary = bool(self.urls) and base == self.urls[0]
                    timeout = self.primary_timeout_s if is_primary else self.fallback_timeout_s
                    status, payload, _, elapsed = http_request(base + "/api/snapshot", timeout=timeout)
                    decoded = json.loads(payload.decode("utf-8", errors="replace"))
                    if status != 200 or not decoded.get("ok"):
                        raise RuntimeError(decoded.get("error", f"HTTP {status}"))
                    self.active_url = base
                    self.failures = 0
                    self.samples.append(time.monotonic())
                    periods = [b - a for a, b in zip(self.samples, list(self.samples)[1:]) if b > a]
                    measured_hz = (1.0 / (sum(periods) / len(periods))) if periods else 0.0
                    self.store.update("bridge", {
                        "ok": True,
                        "data": decoded.get("data", {}),
                        "source": base,
                        "latency_ms": round(elapsed, 2),
                        "poll_hz": round(measured_hz, 1),
                        "updated_at": utc_now(),
                        "stale_after_s": 0.75 if is_primary else max(3.0, self.fallback_timeout_s),
                    })
                    error = None
                    break
                except Exception as exc:
                    error = exc
            if error is not None:
                self.failures += 1
                previous = self.store.get("bridge")
                self.store.update("bridge", {
                    **previous,
                    "ok": False,
                    "error": f"{type(error).__name__}: {error}",
                    "failures": self.failures,
                    "last_attempt_at": utc_now(),
                    "stale_after_s": 0.75,
                })
            self.stop_event.wait(self.interval_s if error is None else min(2.0, self.interval_s * 4))


class FleetBridgePoller(threading.Thread):
    """多机：为 robot_02..robot_06 各自轮询状态桥，写入 store 键 'bridge_{robot_id}'，
    并附带 identity_match，供 commissioning 门与按 robot 的安全运行时使用。
    robot_01 不在此轮询（其状态桥由 StateBridgePoller 写入固定的 'bridge' 键）。"""

    def __init__(self, robots: list[dict[str, Any]], store: SnapshotStore, interval_s: float = 0.2) -> None:
        super().__init__(name="fleet-bridge-poller", daemon=True)
        self.robots = [r for r in robots if r.get("robot_id") != "robot_01"]
        self.store = store
        self.interval_s = max(0.1, interval_s)
        self.stop_event = threading.Event()

    @staticmethod
    def _source_url(robot: dict[str, Any]) -> str | None:
        url = robot.get("gateway_state_bridge_url") or robot.get("gateway_dashboard_url")
        if url:
            return str(url).rstrip("/")
        ip = robot.get("wired_ip") or robot.get("wifi_ip")
        if ip:
            return f"http://{ip}:{int(robot.get('state_bridge_port', 8767))}"
        return None

    def _poll_one(self, robot: dict[str, Any]) -> None:
        rid = robot["robot_id"]
        url = self._source_url(robot)
        base = {"robot_id": rid, "enabled": bool(robot.get("enabled")), "reported_robot_id": None, "identity_match": None}
        if not url:
            self.store.update(f"bridge_{rid}", {
                **base, "ok": False,
                "error": "未配置状态桥地址（请设置 gateway_state_bridge_url 或 wired_ip）",
                "updated_at": utc_now(), "stale_after_s": 5.0,
            })
            return
        try:
            status, payload, _, elapsed = http_request(url + "/api/snapshot", timeout=1.0)
            decoded = json.loads(payload.decode("utf-8", errors="replace"))
            if status != 200 or not decoded.get("ok"):
                raise RuntimeError(decoded.get("error", f"HTTP {status}"))
            data = decoded.get("data", {}) or {}
            reported = data.get("robot_id") or decoded.get("robot_id")
            match = (reported == rid) if reported else None
            self.store.update(f"bridge_{rid}", {
                **base, "ok": True, "data": data, "source": url,
                "latency_ms": round(elapsed, 2), "updated_at": utc_now(), "stale_after_s": 0.8,
                "reported_robot_id": reported, "identity_match": match,
            })
        except Exception as exc:
            self.store.update(f"bridge_{rid}", {
                **base, "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "updated_at": utc_now(), "stale_after_s": 5.0,
            })

    def run(self) -> None:
        while not self.stop_event.is_set():
            for robot in self.robots:
                if self.stop_event.is_set():
                    break
                # Disabled robots remain observable in read-only mode. Motion
                # endpoints enforce commissioning separately via the identity
                # and safety gates.
                self._poll_one(robot)
            self.stop_event.wait(self.interval_s)


class RobotPoller(threading.Thread):
    def __init__(self, transport: RobotTransport, store: SnapshotStore, endpoints: list[dict[str, Any]]) -> None:
        super().__init__(name="robot-fallback-poller", daemon=True)
        self.transport = transport
        self.store = store
        self.endpoints = endpoints
        self.next_due = {item["name"]: 0.0 for item in endpoints}
        self.failures = {item["name"]: 0 for item in endpoints}
        self.stop_event = threading.Event()

    def run(self) -> None:
        while not self.stop_event.is_set():
            now = time.monotonic()
            due = [item for item in self.endpoints if self.next_due[item["name"]] <= now]
            if not due:
                self.stop_event.wait(0.2)
                continue
            item = min(due, key=lambda candidate: self.next_due[candidate["name"]])
            name = item["name"]
            interval = float(item.get("interval_s", 15))
            try:
                status, raw, _, elapsed, source = self.transport.request(
                    item["path"], timeout=float(item.get("timeout_s", 15))
                )
                payload = json.loads(raw.decode("utf-8", errors="replace"))
                if status != 200 or not payload.get("ok"):
                    raise RuntimeError(payload.get("error", f"HTTP {status}"))
                self.failures[name] = 0
                self.store.update(name, {
                    "ok": True,
                    "data": payload.get("data", {}),
                    "source": source,
                    "path": item["path"],
                    "latency_ms": round(elapsed, 1),
                    "updated_at": utc_now(),
                    "stale_after_s": float(item.get("stale_after_s", interval * 3)),
                })
                delay = interval
            except Exception as exc:
                self.failures[name] += 1
                previous = self.store.get(name)
                self.store.update(name, {
                    **previous,
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "failures": self.failures[name],
                    "last_attempt_at": utc_now(),
                    "stale_after_s": float(item.get("stale_after_s", interval * 3)),
                })
                delay = min(60.0, interval * (2 ** min(3, self.failures[name])))
            self.next_due[name] = time.monotonic() + delay


class LinkMonitor(threading.Thread):
    def __init__(self, transport: RobotTransport, store: SnapshotStore) -> None:
        super().__init__(name="link-monitor", daemon=True)
        self.transport = transport
        self.store = store
        self.stop_event = threading.Event()
        self.history: deque[dict[str, Any]] = deque(maxlen=120)

    def run(self) -> None:
        while not self.stop_event.is_set():
            links = []
            active = None
            for base in self.transport.base_urls:
                parsed = urlparse(base)
                started = time.monotonic()
                try:
                    with socket.create_connection((parsed.hostname or "127.0.0.1", parsed.port or 80), timeout=0.8):
                        reachable, error = True, None
                except OSError as exc:
                    reachable, error = False, str(exc)
                elapsed = round((time.monotonic() - started) * 1000, 2)
                item = {"base_url": base, "reachable": reachable, "latency_ms": elapsed}
                if error:
                    item["error"] = error
                links.append(item)
                if reachable and active is None:
                    active = base
            self.transport.set_active(active)
            sample = {"at": utc_now(), "reachable": active is not None, "active": active}
            if active:
                sample["latency_ms"] = next(item["latency_ms"] for item in links if item["base_url"] == active)
            self.history.append(sample)
            valid = [item.get("latency_ms") for item in self.history if item.get("reachable")]
            valid = [float(item) for item in valid if item is not None]
            self.store.update("link", {
                "ok": active is not None,
                "active_base_url": active,
                "links": links,
                "latency_ms": sample.get("latency_ms"),
                "p95_ms": sorted(valid)[min(len(valid) - 1, int(len(valid) * 0.95))] if valid else None,
                "success_rate": round(sum(1 for item in self.history if item.get("reachable")) / len(self.history) * 100, 1),
                "history": list(self.history),
                "updated_at": utc_now(),
            })
            self.stop_event.wait(2.0)


class ServiceMonitor(threading.Thread):
    def __init__(self, services: list[dict[str, Any]], store: SnapshotStore) -> None:
        super().__init__(name="service-monitor", daemon=True)
        self.services = services
        self.store = store
        self.stop_event = threading.Event()

    def run(self) -> None:
        while not self.stop_event.is_set():
            values = []
            for service in self.services:
                parsed = urlparse(service["url"])
                started = time.monotonic()
                try:
                    with socket.create_connection((parsed.hostname or "127.0.0.1", parsed.port or 80), timeout=0.8):
                        online, error = True, None
                except OSError as exc:
                    online, error = False, str(exc)
                item = {**service, "online": online, "latency_ms": round((time.monotonic() - started) * 1000, 1)}
                if error:
                    item["error"] = error
                values.append(item)
            self.store.update("dgx_services", {"ok": True, "items": values, "updated_at": utc_now()})
            self.stop_event.wait(5.0)


class CameraHub:
    def __init__(self, cfg: dict[str, Any], store: SnapshotStore) -> None:
        self.cfg = cfg
        self.store = store
        self.stop_event = threading.Event()
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._frames: dict[str, bytes] = {}
        self._sequences: dict[str, int] = {}
        self._status: dict[str, dict[str, Any]] = {}
        self._frame_times: dict[str, deque[float]] = {}
        self._digests: dict[str, int] = {}
        self._last_changed: dict[str, float] = {}
        self._selected = str(cfg.get("default_camera", "front"))
        self.threads: list[threading.Thread] = []

    def start(self) -> None:
        for source in self.cfg.get("sources", []):
            thread = threading.Thread(target=self._run_source, args=(source,), name=f"camera-{source['id']}", daemon=True)
            thread.start()
            self.threads.append(thread)

    def stop(self) -> None:
        self.stop_event.set()
        for thread in self.threads:
            thread.join(timeout=2)

    def frame(self, camera_id: str) -> tuple[int, bytes | None]:
        with self._lock:
            return self._sequences.get(camera_id, 0), self._frames.get(camera_id)

    def wait_frame(self, camera_id: str, after_sequence: int, timeout: float = 2.0) -> tuple[int, bytes | None]:
        deadline = time.monotonic() + timeout
        with self._condition:
            while self._sequences.get(camera_id, 0) <= after_sequence and not self.stop_event.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(remaining)
            return self._sequences.get(camera_id, 0), self._frames.get(camera_id)

    def camera_ids(self) -> list[str]:
        return [str(item["id"]) for item in self.cfg.get("sources", [])]

    def select(self, camera_id: str) -> dict[str, Any]:
        if camera_id not in self.camera_ids():
            raise ValueError(f"unknown camera: {camera_id}")
        with self._lock:
            self._selected = camera_id
        return {"camera_id": camera_id, "selected_at": utc_now()}

    def selected(self) -> str:
        with self._lock:
            return self._selected

    def full_frame(self, camera_id: str) -> tuple[int, bytes]:
        source = next((item for item in self.cfg.get("sources", []) if item["id"] == camera_id), None)
        if source is None:
            raise ValueError(f"unknown camera: {camera_id}")
        with self._lock:
            active_url = self._status.get(camera_id, {}).get("source")
            sequence = self._sequences.get(camera_id, 0)
        urls = [source["url"]] + list(source.get("fallback_urls", []))
        if active_url:
            urls = [active_url] + [url for url in urls if url != active_url]
        last_error: Exception | None = None
        full_urls: list[str] = []
        for url in urls:
            parts = urlsplit(url)
            params = [(key, "capture" if key == "profile" and value == "wifi" else value) for key, value in parse_qsl(parts.query)]
            query = urlencode(params)
            full_url = urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))
            if full_url not in full_urls:
                full_urls.append(full_url)
        for full_url in full_urls:
            try:
                status, payload, content_type, _ = http_request(
                    full_url,
                    timeout=float(source.get("full_timeout_s", 12)),
                    accept="image/jpeg",
                )
                if status != 200 or "image/jpeg" not in content_type or not payload.startswith(b"\xff\xd8"):
                    raise ValueError(f"unexpected full-resolution response: HTTP {status} {content_type}")
                return sequence, payload
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"full-resolution camera frame unavailable: {last_error}")

    def _publish_status(self) -> None:
        with self._lock:
            items = dict(self._status)
        self.store.update("cameras", {
            "ok": any(item.get("ok") for item in items.values()),
            "has_cached_frames": any(item.get("has_cached_frame") for item in items.values()),
            "items": items,
            "updated_at": utc_now(),
        })

    def _run_source(self, source: dict[str, Any]) -> None:
        failures = 0
        urls = [source["url"]] + list(source.get("fallback_urls", []))
        active_url: str | None = None
        successes = 0
        if self.stop_event.wait(float(source.get("initial_delay_s", 0))):
            return
        while not self.stop_event.is_set():
            started = time.monotonic()
            error: Exception | None = None
            payload: bytes | None = None
            used_url = None
            probe_primary = active_url is None or successes % 50 == 0
            candidates = urls if probe_primary else [active_url] + [url for url in urls if url != active_url]
            for url in candidates:
                try:
                    timeout_key = "timeout_s" if url == urls[0] else "fallback_timeout_s"
                    status, candidate, content_type, _, = http_request(
                        url,
                        timeout=float(source.get(timeout_key, source.get("timeout_s", 4))),
                        accept="image/jpeg",
                    )
                    if status != 200 or "image/jpeg" not in content_type or not candidate.startswith(b"\xff\xd8"):
                        raise ValueError(f"unexpected camera response: HTTP {status} {content_type}")
                    if len(candidate) > int(source.get("max_bytes", 6_000_000)):
                        raise ValueError("camera frame exceeds configured limit")
                    payload, used_url, error = candidate, url, None
                    active_url = url
                    successes += 1
                    break
                except Exception as exc:
                    error = exc
            camera_id = source["id"]
            payload_digest = zlib.crc32(payload) if payload is not None else None
            with self._lock:
                if payload is not None:
                    now = time.monotonic()
                    changed = payload_digest != self._digests.get(camera_id)
                    width, height = jpeg_dimensions(payload)
                    if changed:
                        self._frames[camera_id] = payload
                        self._digests[camera_id] = int(payload_digest)
                        self._last_changed[camera_id] = now
                        self._sequences[camera_id] = self._sequences.get(camera_id, 0) + 1
                        frame_times = self._frame_times.setdefault(camera_id, deque(maxlen=40))
                        frame_times.append(now)
                        self._condition.notify_all()
                    frame_times = self._frame_times.setdefault(camera_id, deque(maxlen=40))
                    periods = [b - a for a, b in zip(frame_times, list(frame_times)[1:]) if b > a]
                    measured_fps = (1.0 / (sum(periods) / len(periods))) if periods else 0.0
                    unchanged_for = max(0.0, now - self._last_changed.get(camera_id, now))
                    is_fallback = used_url is not None and used_url != urls[0]
                    stale_key = "fallback_unchanged_stale_s" if is_fallback else "unchanged_stale_s"
                    stale_after = max(0.5, float(source.get(stale_key, 8.0 if is_fallback else 2.5)))
                    stale = unchanged_for > stale_after
                    failures = 0
                    self._status[camera_id] = {
                        "id": camera_id,
                        "label": source["label"],
                        "ok": not stale,
                        "has_cached_frame": camera_id in self._frames,
                        "stale": stale,
                        "frame_changed": changed,
                        "unchanged_for_s": round(unchanged_for, 2),
                        "fingerprint": f"{int(payload_digest):08x}",
                        "bytes": len(payload),
                        "width": width,
                        "height": height,
                        "sequence": self._sequences[camera_id],
                        "source": used_url,
                        "transport": "wifi" if used_url and used_url != urls[0] else "wired",
                        "latency_ms": round((time.monotonic() - started) * 1000, 1),
                        "fps": round(measured_fps, 1) if not stale else 0.0,
                        "updated_at": utc_now(),
                    }
                else:
                    failures += 1
                    now = time.monotonic()
                    unchanged_for = max(0.0, now - self._last_changed.get(camera_id, now))
                    previous_source = self._status.get(camera_id, {}).get("source")
                    was_fallback = previous_source is not None and previous_source != urls[0]
                    stale_key = "fallback_unchanged_stale_s" if was_fallback else "unchanged_stale_s"
                    stale_after = max(0.5, float(source.get(stale_key, 8.0 if was_fallback else 2.5)))
                    self._status[camera_id] = {
                        **self._status.get(camera_id, {"id": camera_id, "label": source["label"]}),
                        "ok": False,
                        "has_cached_frame": camera_id in self._frames,
                        "stale": unchanged_for > stale_after,
                        "unchanged_for_s": round(unchanged_for, 2),
                        "fps": 0.0,
                        "failures": failures,
                        "error": f"{type(error).__name__}: {error}" if error else "camera unavailable",
                        "last_attempt_at": utc_now(),
                    }
            self._publish_status()
            if payload:
                is_fallback = used_url is not None and used_url != urls[0]
                is_selected = camera_id == self.selected()
                if is_fallback and is_selected:
                    delay = float(source.get("selected_fallback_interval_s", 0.25))
                elif is_fallback:
                    delay = float(source.get("fallback_interval_s", 3.0))
                elif is_selected:
                    delay = float(source.get("selected_interval_s", source.get("interval_s", 0.1)))
                else:
                    delay = float(source.get("interval_s", 0.5))
            else:
                delay = min(10.0, 1.0 + failures)
            self.stop_event.wait(delay)


def astar_grid_path(blocked: Any, start: tuple[int, int], goal: tuple[int, int]) -> list[tuple[int, int]]:
    height, width = blocked.shape

    def valid(point: tuple[int, int]) -> bool:
        x, y = point
        return 0 <= x < width and 0 <= y < height and not bool(blocked[y, x])

    def nearest_free(point: tuple[int, int], radius: int) -> tuple[int, int] | None:
        if valid(point):
            return point
        px, py = point
        best = None
        best_distance = float("inf")
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                candidate = (px + dx, py + dy)
                distance = dx * dx + dy * dy
                if distance < best_distance and valid(candidate):
                    best, best_distance = candidate, distance
        return best

    start = nearest_free(start, 16)
    goal = nearest_free(goal, 16)
    if start is None or goal is None:
        raise ValueError("start or goal is outside known free space")

    def heuristic(point: tuple[int, int]) -> float:
        dx, dy = abs(point[0] - goal[0]), abs(point[1] - goal[1])
        return max(dx, dy) + (math.sqrt(2.0) - 1.0) * min(dx, dy)

    neighbors = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                 (1, 1, math.sqrt(2.0)), (1, -1, math.sqrt(2.0)),
                 (-1, 1, math.sqrt(2.0)), (-1, -1, math.sqrt(2.0)))
    queue = [(heuristic(start), 0.0, start)]
    costs = {start: 0.0}
    parents: dict[tuple[int, int], tuple[int, int]] = {}
    closed: set[tuple[int, int]] = set()
    while queue:
        _, cost, current = heapq.heappop(queue)
        if current in closed:
            continue
        if current == goal:
            path = [current]
            while current in parents:
                current = parents[current]
                path.append(current)
            path.reverse()
            return path
        closed.add(current)
        cx, cy = current
        for dx, dy, step in neighbors:
            candidate = (cx + dx, cy + dy)
            if not valid(candidate):
                continue
            if dx and dy and (bool(blocked[cy, cx + dx]) or bool(blocked[cy + dy, cx])):
                continue
            new_cost = cost + step
            if new_cost >= costs.get(candidate, float("inf")):
                continue
            costs[candidate] = new_cost
            parents[candidate] = current
            heapq.heappush(queue, (new_cost + heuristic(candidate), new_cost, candidate))
    raise ValueError("no collision-free path in the known map")


def line_is_clear(blocked: Any, start: tuple[int, int], goal: tuple[int, int]) -> bool:
    x0, y0 = start
    x1, y1 = goal
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    error = dx - dy
    while True:
        if bool(blocked[y0, x0]):
            return False
        if x0 == x1 and y0 == y1:
            return True
        twice = 2 * error
        if twice > -dy:
            error -= dy
            x0 += sx
        if twice < dx:
            error += dx
            y0 += sy


def smooth_grid_path(blocked: Any, path: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if len(path) < 3:
        return path
    result = [path[0]]
    anchor = 0
    while anchor < len(path) - 1:
        target = len(path) - 1
        while target > anchor + 1 and not line_is_clear(blocked, path[anchor], path[target]):
            target -= 1
        result.append(path[target])
        anchor = target
    return result


class MapPlanner:
    def __init__(self, store: SnapshotStore, bridge: StateBridgePoller) -> None:
        self.store = store
        self.bridge = bridge
        self._lock = threading.Lock()
        self._cache_key: tuple[Any, ...] | None = None
        self._cache_grid: Any = None
        self._blocked_cache_key: tuple[Any, ...] | None = None
        self._blocked_cache: Any = None

    def _load_grid(self, bridge_key: str = "bridge") -> tuple[Any, dict[str, Any]]:
        bridge_entry = self.store.get(bridge_key)
        bridge = bridge_entry.get("data", {})
        meta = dict(bridge.get("map", {}))
        if not meta.get("ok") or float(meta.get("age_s", 999)) > 120.0:
            raise RuntimeError("fresh occupancy map unavailable")
        source = bridge_entry.get("source") or (self.bridge.active_url if bridge_key == "bridge" else None)
        if not source:
            raise RuntimeError("state bridge unavailable")
        key = (bridge_key, source, meta.get("received_at"), meta.get("width"), meta.get("height"))
        with self._lock:
            if self._cache_key == key and self._cache_grid is not None:
                return self._cache_grid, meta
        status, payload, _, _ = http_request(source + "/api/map/grid.bin", timeout=3, accept="application/octet-stream")
        if status != 200:
            raise RuntimeError(f"map grid HTTP {status}")
        import numpy as np

        raw = zlib.decompress(payload)
        width, height = int(meta["width"]), int(meta["height"])
        if len(raw) != width * height:
            raise RuntimeError("map grid size mismatch")
        grid = np.frombuffer(raw, dtype=np.int8).reshape((height, width)).copy()
        with self._lock:
            self._cache_key, self._cache_grid = key, grid
            self._blocked_cache_key, self._blocked_cache = None, None
        return grid, meta

    def plan(self, request: dict[str, Any], bridge_key: str = "bridge") -> dict[str, Any]:
        started = time.monotonic()
        grid, meta = self._load_grid(bridge_key)
        bridge = self.store.get(bridge_key).get("data", {})
        pose = bridge.get("map_pose") if bridge.get("map_pose", {}).get("ok") else bridge.get("odom", {})
        start_x = float(request.get("start_x", pose.get("x")))
        start_y = float(request.get("start_y", pose.get("y")))
        goal_x = float(request["x"])
        goal_y = float(request["y"])
        resolution = float(meta["resolution"])
        origin_x, origin_y = float(meta["origin_x"]), float(meta["origin_y"])
        width, height = int(meta["width"]), int(meta["height"])

        def cell(x: float, y: float) -> tuple[int, int]:
            return int(math.floor((x - origin_x) / resolution)), int(math.floor((y - origin_y) / resolution))

        start_cell, goal_cell = cell(start_x, start_y), cell(goal_x, goal_y)
        if not (0 <= start_cell[0] < width and 0 <= start_cell[1] < height):
            raise ValueError("current pose is outside the map")
        if not (0 <= goal_cell[0] < width and 0 <= goal_cell[1] < height):
            raise ValueError("goal is outside the map")

        import cv2
        import numpy as np

        inflation_m = max(0.25, min(0.80, float(request.get("inflation_m", 0.42))))
        inflation_cells = max(1, int(math.ceil(inflation_m / resolution)))
        blocked_key = (self._cache_key, inflation_cells)
        with self._lock:
            blocked = self._blocked_cache if self._blocked_cache_key == blocked_key else None
        if blocked is None:
            obstacles = np.logical_or(grid < 0, grid >= 50).astype(np.uint8)
            kernel_size = inflation_cells * 2 + 1
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
            blocked = cv2.dilate(obstacles, kernel, iterations=1).astype(bool)
            with self._lock:
                self._blocked_cache_key, self._blocked_cache = blocked_key, blocked
        raw_path = astar_grid_path(blocked, start_cell, goal_cell)
        path = smooth_grid_path(blocked, raw_path)
        world_path = [
            {"x": round(origin_x + (x + 0.5) * resolution, 4), "y": round(origin_y + (y + 0.5) * resolution, 4)}
            for x, y in path
        ]
        distance = sum(
            math.hypot(b["x"] - a["x"], b["y"] - a["y"])
            for a, b in zip(world_path, world_path[1:])
        )
        return {
            "algorithm": "A* 8-connected + line-of-sight smoothing",
            "frame_id": meta.get("frame_id"),
            "map_source": meta.get("source_topic"),
            "map": {key: meta.get(key) for key in ("width", "height", "resolution", "origin_x", "origin_y", "known_cells", "occupied_cells")},
            "start": world_path[0],
            "goal": world_path[-1],
            "path": world_path,
            "raw_nodes": len(raw_path),
            "smoothed_nodes": len(world_path),
            "distance_m": round(distance, 3),
            "inflation_m": inflation_m,
            "planning_ms": round((time.monotonic() - started) * 1000, 2),
            "execution": "preview_only_until_safety_arm",
            "execution_ready": bridge.get("navigation", {}).get("frame_aligned") is not False,
            "navigation_frames": bridge.get("navigation", {}),
        }


class MediaManager:
    def __init__(self, cfg: dict[str, Any], camera: CameraHub) -> None:
        self.camera = camera
        configured_root = Path(os.environ.get("GINGER_MEDIA_ROOT", cfg.get("storage_root", ROOT / "data")))
        if os.name == "nt" and configured_root.anchor == "\\":
            configured_root = ROOT / "data"
        elif not configured_root.is_absolute():
            configured_root = ROOT / configured_root
        self.root = configured_root.resolve()
        self.record_fps = max(1.0, min(30.0, float(cfg.get("record_fps", 10))))
        self.max_duration_s = max(10.0, float(cfg.get("max_record_duration_s", 1800)))
        self._lock = threading.Lock()
        self._dataset_lock = threading.Lock()
        self._session: dict[str, Any] | None = None
        self.root.mkdir(parents=True, exist_ok=True)

    def _camera_id(self, value: str) -> str:
        aliases = {"scene": "sence", "rear": "back", "rgbd_rgb": "rgb"}
        camera_id = aliases.get(re.sub(r"[^a-zA-Z0-9_-]", "", value), re.sub(r"[^a-zA-Z0-9_-]", "", value))
        if camera_id not in self.camera.camera_ids():
            raise ValueError(f"unknown camera: {value}")
        return camera_id

    def _target(self, category: str, camera_id: str, suffix: str) -> Path:
        now = datetime.now()
        folder = self.root / category / now.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        token = secrets.token_hex(3)
        return folder / f"{now.strftime('%Y%m%d_%H%M%S_%f')}_{camera_id}_{token}{suffix}"

    def relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def capture_photo(self, camera_id: str) -> dict[str, Any]:
        camera_id = self._camera_id(camera_id)
        full_frame = getattr(self.camera, "full_frame", None)
        sequence, payload = full_frame(camera_id) if callable(full_frame) else self.camera.frame(camera_id)
        if payload is None:
            raise RuntimeError("camera frame unavailable")
        target = self._target("photos", camera_id, ".jpg")
        target.write_bytes(payload)
        return {
            "camera_id": camera_id,
            "sequence": sequence,
            "bytes": len(payload),
            "relative_path": self.relative(target),
            "download_url": f"/api/media/file?path={self.relative(target)}",
            "saved_at": utc_now(),
        }

    def capture_all(self, camera_ids: list[str] | None = None) -> dict[str, Any]:
        requested = camera_ids or self.camera.camera_ids()
        items, errors = [], []
        for camera_id in requested:
            try:
                items.append(self.capture_photo(str(camera_id)))
            except Exception as exc:
                errors.append({"camera_id": str(camera_id), "error": str(exc)})
        return {"items": items, "errors": errors, "count": len(items)}

    def capture_dataset(
        self,
        session_id: str,
        camera_ids: list[str],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        session = re.sub(r"[^a-zA-Z0-9_-]", "", session_id)[:80] or datetime.now().strftime("dataset_%Y%m%d_%H%M%S")
        folder = self.root / "datasets" / session
        images = folder / "images"
        images.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        canonical_names = {"front": "front", "sence": "scene", "back": "rear", "rgb": "rgbd_rgb", "depth": "depth", "ir": "ir"}
        items, errors = [], []
        def load_frame(raw_id: str) -> tuple[str, int, bytes]:
            camera_id = self._camera_id(str(raw_id))
            full_frame = getattr(self.camera, "full_frame", None)
            sequence, payload = full_frame(camera_id) if callable(full_frame) else self.camera.frame(camera_id)
            if payload is None:
                raise RuntimeError("camera frame unavailable")
            return camera_id, sequence, payload

        workers = max(1, min(4, len(camera_ids)))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="dataset-camera") as pool:
            futures = [(raw_id, pool.submit(load_frame, str(raw_id))) for raw_id in camera_ids]
        for raw_id, future in futures:
            try:
                camera_id, sequence, payload = future.result()
                canonical = canonical_names.get(camera_id, camera_id)
                target = images / f"{canonical}.jpg"
                target.write_bytes(payload)
                items.append({
                    "camera_id": camera_id,
                    "camera": canonical,
                    "sequence": sequence,
                    "bytes": len(payload),
                    "relative_path": self.relative(target),
                    "download_url": f"/api/media/file?path={self.relative(target)}",
                })
            except Exception as exc:
                errors.append({"camera_id": str(raw_id), "error": str(exc)})
        sample = {
            "captured_at": utc_now(),
            "session_id": session,
            "sample_id": timestamp,
            "images": items,
            "errors": errors,
            "context": context,
        }
        manifest = folder / "manifest.jsonl"
        odom = context.get("odom", {})
        scan = context.get("scan", {})
        detections = context.get("detections", {})
        safety_state = context.get("safety_state", {})
        with self._dataset_lock:
            with manifest.open("a", encoding="utf-8") as handle:
                for item in items:
                    record = {
                        "timestamp": sample["captured_at"],
                        "robot_id": context.get("robot_id", "robot01"),
                        "session_id": session,
                        "sample_id": timestamp,
                        "camera": item["camera"],
                        "camera_id": item["camera_id"],
                        "image_path": item["relative_path"],
                        "images": [item],
                        "odom": odom,
                        "nearest_lidar_distance": scan.get("nearest_m"),
                        "active_link": context.get("active_link"),
                        "yolo_objects": detections.get(item["camera_id"], []),
                        "safety_state": safety_state,
                        "context": context,
                    }
                    handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            (folder / "odom.json").write_text(json.dumps(odom, ensure_ascii=False, indent=2), encoding="utf-8")
            (folder / "scan_summary.json").write_text(json.dumps(scan, ensure_ascii=False, indent=2), encoding="utf-8")
            (folder / "yolo_result.json").write_text(json.dumps(detections, ensure_ascii=False, indent=2), encoding="utf-8")
            (folder / "timestamp.txt").write_text(sample["captured_at"] + "\n", encoding="utf-8")
        sample["manifest_path"] = self.relative(manifest)
        sample["session_path"] = self.relative(folder)
        sample["metadata_files"] = {
            "odom": self.relative(folder / "odom.json"),
            "scan": self.relative(folder / "scan_summary.json"),
            "yolo": self.relative(folder / "yolo_result.json"),
            "timestamp": self.relative(folder / "timestamp.txt"),
        }
        sample["count"] = len(items)
        return sample

    def save_audio(self, filename: str, payload: bytes, mime_type: str) -> dict[str, Any]:
        suffix = Path(filename).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix or ""):
            suffix = ".webm"
        target = self._target("voice", "operator", suffix)
        target.write_bytes(payload)
        return {
            "bytes": len(payload),
            "mime_type": mime_type,
            "relative_path": self.relative(target),
            "download_url": f"/api/media/file?path={self.relative(target)}",
            "saved_at": utc_now(),
        }

    def start_recording(self, camera_id: str) -> dict[str, Any]:
        camera_id = self._camera_id(camera_id)
        with self._lock:
            if self._session and self._session.get("active"):
                raise RuntimeError("a camera recording is already active")
        sequence, payload = self.camera.frame(camera_id)
        if payload is None:
            raise RuntimeError("camera frame unavailable")
        try:
            import cv2
            import numpy as np
            image = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR)
        except Exception as exc:
            raise RuntimeError(f"OpenCV recording unavailable: {exc}") from exc
        if image is None:
            raise RuntimeError("cannot decode camera frame")
        height, width = image.shape[:2]
        target = self._target("videos", camera_id, ".mp4")
        writer = cv2.VideoWriter(
            str(target), cv2.VideoWriter_fourcc(*"mp4v"), self.record_fps, (width, height)
        )
        if not writer.isOpened():
            target = target.with_suffix(".avi")
            writer = cv2.VideoWriter(
                str(target), cv2.VideoWriter_fourcc(*"MJPG"), self.record_fps, (width, height)
            )
        if not writer.isOpened():
            raise RuntimeError("no MP4/AVI encoder is available")
        stop_event = threading.Event()
        session: dict[str, Any] = {
            "active": True,
            "camera_id": camera_id,
            "started_at": utc_now(),
            "started_monotonic": time.monotonic(),
            "frames": 0,
            "width": width,
            "height": height,
            "fps": self.record_fps,
            "relative_path": self.relative(target),
            "download_url": f"/api/media/file?path={self.relative(target)}",
            "stop_event": stop_event,
        }
        thread = threading.Thread(
            target=self._record_loop,
            args=(session, writer),
            name="camera-recorder",
            daemon=True,
        )
        session["thread"] = thread
        with self._lock:
            self._session = session
        thread.start()
        return self.status()

    def _record_loop(self, session: dict[str, Any], writer: Any) -> None:
        import cv2
        import numpy as np

        period = 1.0 / self.record_fps
        deadline = time.monotonic()
        try:
            while not session["stop_event"].is_set():
                if time.monotonic() - session["started_monotonic"] >= self.max_duration_s:
                    break
                _, payload = self.camera.frame(session["camera_id"])
                if payload:
                    image = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR)
                    if image is not None:
                        if image.shape[1] != session["width"] or image.shape[0] != session["height"]:
                            image = cv2.resize(image, (session["width"], session["height"]))
                        writer.write(image)
                        with self._lock:
                            session["frames"] += 1
                deadline += period
                session["stop_event"].wait(max(0.0, deadline - time.monotonic()))
        except Exception as exc:
            with self._lock:
                session["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            writer.release()
            with self._lock:
                session["active"] = False
                session["stopped_at"] = utc_now()

    def stop_recording(self) -> dict[str, Any]:
        with self._lock:
            session = self._session
            if not session or not session.get("active"):
                raise RuntimeError("no camera recording is active")
            session["stop_event"].set()
            thread = session["thread"]
        thread.join(timeout=5)
        return self.status()

    def status(self) -> dict[str, Any]:
        with self._lock:
            if not self._session:
                return {"active": False}
            session = {
                key: value for key, value in self._session.items()
                if key not in ("thread", "stop_event", "started_monotonic")
            }
            session["duration_s"] = round(
                max(0.0, time.monotonic() - self._session["started_monotonic"]), 1
            )
            return session

    def list_files(self, limit: int = 80) -> list[dict[str, Any]]:
        values = []
        for path in self.root.rglob("*"):
            if not path.is_file():
                continue
            stat = path.stat()
            relative = self.relative(path)
            values.append({
                "relative_path": relative,
                "download_url": f"/api/media/file?path={relative}",
                "bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            })
        return sorted(values, key=lambda item: item["modified_at"], reverse=True)[:limit]

    def resolve_download(self, relative: str) -> Path:
        target = (self.root / relative).resolve()
        if self.root not in target.parents or not target.is_file():
            raise ValueError("media file not found")
        return target


class VisionHub(threading.Thread):
    def __init__(self, cfg: dict[str, Any], camera: CameraHub, store: SnapshotStore) -> None:
        super().__init__(name="vision-inference", daemon=True)
        self.url = str(cfg.get("vision_url", "")).rstrip("/")
        self.camera = camera
        self.store = store
        self.camera_ids = [str(value) for value in cfg.get("vision_cameras", ["front", "sence", "back", "rgb"])]
        self.interval_s = max(0.01, float(cfg.get("vision_interval_s", 0.05)))
        self.timeout_s = max(0.2, float(cfg.get("vision_timeout_s", 3.0)))
        self.confidence = max(0.10, min(0.60, float(cfg.get("vision_confidence", 0.20))))
        self.low_light = str(cfg.get("vision_low_light", "auto"))
        if self.low_light not in {"auto", "off", "on"}:
            self.low_light = "auto"
        self.stop_event = threading.Event()
        self.last_sequences: dict[str, int] = {}
        self.items: dict[str, dict[str, Any]] = {}

    def _publish(self) -> None:
        self.store.update("vision", {
            "ok": any(item.get("ok") for item in self.items.values()),
            "items": dict(self.items),
            "settings": self.settings(),
            "updated_at": utc_now(),
        })

    def settings(self) -> dict[str, Any]:
        return {"confidence": self.confidence, "low_light": self.low_light}

    def configure(self, request: dict[str, Any]) -> dict[str, Any]:
        if "confidence" in request:
            self.confidence = max(0.10, min(0.60, float(request["confidence"])))
        if "low_light" in request:
            mode = str(request["low_light"]).lower()
            if mode not in {"auto", "off", "on"}:
                raise ValueError("low_light must be auto, off or on")
            self.low_light = mode
        self.last_sequences.clear()
        return self.settings()

    def run(self) -> None:
        if not self.url:
            self.store.update("vision", {"ok": False, "error": "vision_url is not configured", "items": {}})
            return
        while not self.stop_event.is_set():
            processed = False
            for camera_id in self.camera_ids:
                if self.stop_event.is_set():
                    break
                sequence, payload = self.camera.frame(camera_id)
                if payload is None or sequence <= self.last_sequences.get(camera_id, 0):
                    continue
                self.last_sequences[camera_id] = sequence
                started = time.monotonic()
                try:
                    status, raw, _, service_ms = http_request(
                        self.url + "/api/detect?" + urlencode({
                            "confidence": f"{self.confidence:.3f}", "enhance": self.low_light,
                        }),
                        method="POST",
                        body=payload,
                        content_type="image/jpeg",
                        timeout=self.timeout_s,
                    )
                    result = json.loads(raw.decode("utf-8", errors="replace"))
                    if status != 200 or not result.get("ok"):
                        raise RuntimeError(result.get("detail") or result.get("error") or f"HTTP {status}")
                    self.items[camera_id] = {
                        **result,
                        "camera_id": camera_id,
                        "camera_sequence": sequence,
                        "service_ms": round(service_ms, 1),
                        "total_ms": round((time.monotonic() - started) * 1000, 1),
                        "updated_at": utc_now(),
                    }
                except Exception as exc:
                    previous = self.items.get(camera_id, {"camera_id": camera_id})
                    self.items[camera_id] = {
                        **previous,
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                        "last_attempt_at": utc_now(),
                    }
                self._publish()
                processed = True
            self.stop_event.wait(self.interval_s if processed else min(0.2, self.interval_s * 2))


class SafetyRuntime:
    def __init__(self, store: SnapshotStore, cfg: dict[str, Any], bridge_key: str | None = None, robot_id: str | None = None) -> None:
        self.store = store
        self.cfg = cfg
        # 多机：每个 robot 读取各自的状态桥数据。robot_01 默认 "bridge"，行为完全不变。
        self.bridge_key = bridge_key or "bridge"
        self.robot_id = robot_id
        self._lock = threading.Lock()
        self.armed_until = 0.0
        self.armed_by = ""
        self.audit: deque[dict[str, Any]] = deque(maxlen=200)
        self.audit_path = Path(os.environ.get("GINGER_AUDIT_LOG", cfg.get("audit", {}).get("event_log", "/data/ginger/logs/events.jsonl")))
        if os.name == "nt" and self.audit_path.anchor == "\\":
            self.audit_path = ROOT / "data" / "logs" / "events.jsonl"
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)

    def status(self) -> dict[str, Any]:
        with self._lock:
            remaining = max(0.0, self.armed_until - time.monotonic())
            armed = remaining > 0
            if not armed:
                self.armed_until = 0.0
            return {
                "robot_id": self.robot_id or "robot_01",
                "armed": armed,
                "remaining_s": round(remaining, 1),
                "armed_by": self.armed_by if armed else "",
                "requires_fresh_bridge": True,
                "confirmation_phrase": "",
            }

    def bridge_state(self) -> tuple[dict[str, Any], str | None]:
        entry = self.store.get(self.bridge_key)
        if not entry.get("ok"):
            return {}, "低延迟状态桥离线"
        updated = entry.get("updated_at")
        if not updated:
            return {}, "状态桥没有时间戳"
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(updated)).total_seconds()
        except ValueError:
            return {}, "状态桥时间戳无效"
        max_age = float(self.cfg.get("safety", {}).get("state_ttl_s", 0.8))
        if age > max_age:
            return {}, f"状态桥数据已过期 ({age:.2f}s)"
        data = entry.get("data", {})
        scan = data.get("scan", {})
        if not scan.get("ok") or float(scan.get("age_s", 99)) > max_age:
            return {}, "激光雷达数据不新鲜"
        diagnostics = lidar_diagnostics_from_values({"bridge": entry}, self.cfg)
        if diagnostics.get("source_kind") in {"simulated", "rosbag", "cached", "stale", "offline"}:
            return {}, f"LiDAR source rejected: {diagnostics.get('source_kind')} ({diagnostics.get('reason')})"
        return data, None

    def arm(self, request: dict[str, Any], client: str) -> tuple[bool, str, dict[str, Any]]:
        required = True  # 现场安全已确认 短语要求已移除，仅需三项现场确认
        checks = all(bool(request.get(key)) for key in ("physical_estop_ready", "area_clear", "operator_present"))
        if not required or not checks:
            return False, "必须完成现场、急停、人员三项确认", self.status()
        bridge, error = self.bridge_state()
        if error:
            return False, error, self.status()
        safety = bridge.get("safety", {})
        if safety.get("soft_estop") is not False or not safety.get("soft_estop_valid", False):
            return False, "机器人急停状态未知或已触发，无法解锁", self.status()
        scan = bridge.get("scan", {})
        stop_m = float(scan.get("obstacle_stop_m", 0.6))
        nearest = scan.get("nearest_m")
        if nearest is None or float(nearest) < stop_m:
            return False, f"最近障碍物 {nearest}m，小于解锁距离 {stop_m:.2f}m", self.status()
        ttl = min(600.0, max(30.0, float(request.get("ttl_s", 300))))
        with self._lock:
            self.armed_until = time.monotonic() + ttl
            self.armed_by = client
        self.record("runtime_arm", {"client": client, "ttl_s": ttl, "nearest_m": nearest})
        return True, "控制已解锁", self.status()

    def disarm(self, reason: str, client: str) -> dict[str, Any]:
        with self._lock:
            self.armed_until = 0.0
            self.armed_by = ""
        self.record("runtime_disarm", {"client": client, "reason": reason})
        return self.status()

    def record(self, event: str, detail: dict[str, Any]) -> None:
        entry = {"at": utc_now(), "event": event, **detail}
        with self._lock:
            self.audit.appendleft(entry)
            with self.audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")

    @staticmethod
    def is_stop(path: str, payload: dict[str, Any]) -> bool:
        if path == "/api/safety/estop":
            return True
        return path == "/api/navigation/cmd" and str(payload.get("command", "")).lower() in STOP_COMMANDS

    @staticmethod
    def direction(path: str, payload: dict[str, Any]) -> str:
        if path != "/api/manual/pulse":
            return "rotate" if path == "/api/navigation/goto" else "stationary"
        x = float(payload.get("linear_x", 0) or 0)
        y = float(payload.get("linear_y", 0) or 0)
        z = float(payload.get("angular_z", 0) or 0)
        if x > 0:
            return "forward"
        if x < 0:
            return "backward"
        if y > 0:
            return "left"
        if y < 0:
            return "right"
        if z:
            return "rotate"
        return "stationary"

    def guard(self, path: str, payload: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
        if path not in KNOWN_POST_PATHS:
            return False, "动作接口不在 DGX 白名单", {}
        if self.is_stop(path, payload) or path in UNLOCKED_POST_PATHS:
            return True, "安全动作允许", {}
        if not self.status()["armed"]:
            return False, "控制未解锁或解锁已过期", {}
        bridge, error = self.bridge_state()
        if error:
            self.disarm(error, "safety-gate")
            return False, error, {}
        scan = bridge.get("scan", {})
        nearest = scan.get("nearest_m")
        hard_stop = float(scan.get("hard_stop_m", 0.22))
        if nearest is not None and float(nearest) < hard_stop:
            self.disarm("硬停止距离触发", "safety-gate")
            return False, f"最近障碍物 {float(nearest):.3f}m，触发硬停止", {"scan": scan}
        direction = self.direction(path, payload)
        key = f"clear_for_{direction}"
        if direction != "stationary" and not bool(scan.get(key, False)):
            return False, f"{direction} 方向被雷达/超声安全门阻断", {"scan": scan}
        if direction != "stationary" or path.startswith("/api/navigation/"):
            odom = bridge.get("odom", {})
            if not odom.get("ok") or float(odom.get("age_s", 99)) > float(self.cfg.get("safety", {}).get("odom_ttl_s", 0.8)):
                return False, "里程计数据不新鲜，移动/导航被阻断", {"odom": odom}
        if path.startswith("/api/navigation/") and path != "/api/navigation/goto":
            diagnostics = lidar_diagnostics_from_values(self.store.snapshot()[1], self.cfg)
            if not diagnostics.get("navigation_allowed"):
                return False, f"雷达未达到导航可信条件：{diagnostics.get('reason')}", {"lidar": diagnostics}
        if path == "/api/navigation/goto":
            map_state = bridge.get("map", {})
            map_ttl = float(self.cfg.get("safety", {}).get("map_ttl_s", 120.0))
            if not map_state.get("ok") or float(map_state.get("age_s", 999)) > map_ttl:
                return False, "地图不可用或已过期，导航被阻断", {"map": map_state}
            map_pose = bridge.get("map_pose", {})
            if not map_pose.get("ok") or float(map_pose.get("age_s", 99)) > float(self.cfg.get("safety", {}).get("odom_ttl_s", 0.8)):
                return False, "地图位姿/TF 不新鲜，导航被阻断", {"map_pose": map_pose}
            navigation = bridge.get("navigation", {})
            if navigation.get("frame_aligned") is not True:
                return False, "SLAM 与 move_base 坐标系未对齐，导航被阻断", {"navigation": navigation}
            diagnostics = lidar_diagnostics_from_values(self.store.snapshot()[1], self.cfg)
            if not diagnostics.get("navigation_allowed"):
                return False, f"雷达未达到导航可信条件：{diagnostics.get('reason')}", {"lidar": diagnostics}
        if path.startswith("/api/upper_body/"):
            joints = bridge.get("joints", {})
            if not joints.get("received_at") or float(joints.get("age_s", 99)) > float(self.cfg.get("safety", {}).get("joint_ttl_s", 0.8)):
                return False, "关节回读不新鲜，上半身动作被阻断", {"joints": joints}
        return True, "安全门通过", {"direction": direction, "scan": scan}


def enrich_snapshot(revision: int, values: dict[str, dict[str, Any]], runtime: SafetyRuntime) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    enriched: dict[str, dict[str, Any]] = {}
    for key, value in values.items():
        copy = dict(value)
        updated = copy.get("updated_at")
        if updated:
            try:
                age = (now - datetime.fromisoformat(updated)).total_seconds()
                copy["age_s"] = round(max(0.0, age), 3)
                copy["stale"] = age > float(copy.get("stale_after_s", 30))
            except ValueError:
                pass
        enriched[key] = copy
    enriched["lidar_diagnostics"] = {
        "ok": True,
        "data": lidar_diagnostics_from_values(values, runtime.cfg),
        "updated_at": utc_now(),
        "stale": False,
        "stale_after_s": 0.75,
    }
    enriched["school_integration"] = {
        "ok": True,
        "data": school_integration_status(runtime.cfg),
        "updated_at": utc_now(),
        "stale": False,
        "stale_after_s": 60.0,
    }
    return {
        "ok": True,
        "revision": revision,
        "server_time": utc_now(),
        "mode": "safety_gated_control",
        "runtime": runtime.status(),
        "data": enriched,
    }


def feedback_snapshot(store: SnapshotStore, bridge_key: str = "bridge") -> dict[str, Any]:
    bridge = store.get(bridge_key).get("data", {})
    odom = bridge.get("odom", {})
    joints = bridge.get("joints", {})
    return {
        "captured_at": utc_now(),
        "bridge_revision": bridge.get("revision"),
        "odom": {key: odom.get(key) for key in ("x", "y", "yaw_rad", "linear_x", "linear_y", "angular_z")},
        "joint_count": joints.get("count", len(joints.get("values", {}))),
        "joint_received_at": joints.get("received_at"),
    }


def snapshot_bridge_value(snapshot: dict[str, Any]) -> dict[str, Any]:
    data = snapshot.get("data")
    if isinstance(data, dict) and isinstance(data.get("bridge"), dict):
        return data["bridge"]
    bridge = snapshot.get("bridge")
    return bridge if isinstance(bridge, dict) else {}


def rewrite_original(payload: bytes, content_type: str) -> bytes:
    if not any(kind in content_type for kind in ("text/html", "javascript", "json")):
        return payload
    legacy_url = os.environ.get("GINGER_ORIGINAL_LEGACY_URL", "http://192.168.1.240:8877").encode("utf-8")
    public_url = os.environ.get("GINGER_PUBLIC_DASHBOARD_URL", "").encode("utf-8")
    rewritten = (
        payload
        .replace(b"/static/", b"/original/static/")
        .replace(b"/api/", b"/robot-api/")
        .replace(b"__SITE_VERSION__", INTEGRATED_SITE_VERSION.encode("ascii"))
    )
    if public_url:
        rewritten = rewritten.replace(legacy_url, public_url)
    return rewritten


def multipart_file(content_type: str, payload: bytes, field_name: str) -> tuple[str, str, bytes]:
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii", errors="ignore") + b"\r\nMIME-Version: 1.0\r\n\r\n" + payload
    )
    if not message.is_multipart():
        raise ValueError("multipart/form-data required")
    for part in message.iter_parts():
        if part.get_param("name", header="content-disposition") == field_name:
            filename = part.get_filename() or "recording.webm"
            mime = part.get_content_type() or "application/octet-stream"
            return filename, mime, part.get_payload(decode=True) or b""
    raise ValueError(f"missing multipart field: {field_name}")


def encode_upload(field: str, filename: str, mime: str, payload: bytes) -> tuple[str, bytes]:
    boundary = "----ginger-dgx-" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {mime}\r\n\r\n"
    ).encode("utf-8") + payload + f"\r\n--{boundary}--\r\n".encode("ascii")
    return f"multipart/form-data; boundary={boundary}", body


def compact_intent_text(text: str) -> str:
    text = simplify_chinese_text(str(text or "")).strip().lower()
    return re.sub(r"[\s,，。!！?？:：;；、()（）\"'“”‘’…\-_~]+", "", text)


def is_cup_reference(compact: str) -> bool:
    return any(token in compact for token in ["杯子", "水杯", "杯", "cup"])


def is_cup_grasp_command(text: str) -> bool:
    compact = compact_intent_text(text)
    if not is_cup_reference(compact):
        return False
    action_markers = ["抓", "拿", "取", "捡", "夹", "拾", "端", "递给我", "拿起", "拿起来", "抓起来"]
    query_only = any(token in compact for token in ["有没有", "看到", "看见", "在哪", "哪里", "位置", "多远", "能不能看到"])
    return any(marker in compact for marker in action_markers) and not query_only


def is_cup_perception_question(text: str) -> bool:
    compact = compact_intent_text(text)
    if not is_cup_reference(compact):
        return False
    perception_markers = [
        "有没有", "看到", "看见", "在哪", "哪里", "位置", "识别", "检测", "找",
        "能不能看到", "能看到", "看一下", "看下", "前面有", "眼前有", "多远", "距离",
        "能不能抓", "可不可以抓", "适合抓",
    ]
    return any(marker in compact for marker in perception_markers)


def is_vision_question(text: str) -> bool:
    compact = compact_intent_text(text)
    if not compact:
        return False
    has_look = any(token in compact for token in ["看", "看到", "看见", "眼前", "前面", "摄像头", "相机", "画面"])
    asks_scene = any(token in compact for token in ["什么", "有什么", "是谁", "在哪", "哪里", "描述", "说说"])
    return has_look and asks_scene


def is_motion_command_text(text: str) -> bool:
    compact = compact_intent_text(text)
    motion_markers = [
        "点头", "摇头", "招手", "挥手", "握手", "前进", "后退", "停止", "急停",
        "向前", "向后", "向左", "向右", "左转", "右转", "平移",
        "过来", "导航", "巡航", "建图", "拍照", "打招呼", "去厨房", "去客厅",
        "去卧室", "去门口", "去那里", "去这边", "去那边", "去充电", "导航到",
        "走到", "移动到", "张开手", "松开", "放下", "握拳",
    ]
    return any(marker in compact for marker in motion_markers)


def route_language_intent(text: str) -> dict[str, Any]:
    compact = compact_intent_text(text)
    if not compact:
        return {"route": "empty", "reason": "empty_text", "confidence": 0.0}
    if is_cup_grasp_command(compact):
        return {"route": "command", "subtype": "grasp_cup", "reason": "cup_grasp_keyword", "confidence": 0.98}
    if is_cup_perception_question(compact):
        return {"route": "perception", "subtype": "cup", "reason": "cup_perception_keyword", "confidence": 0.96}
    if is_vision_question(compact):
        return {"route": "vision", "subtype": "scene", "reason": "scene_vision_question", "confidence": 0.92}
    if is_motion_command_text(compact):
        return {"route": "command", "subtype": "robot", "reason": "motion_keyword", "confidence": 0.72}
    return {"route": "chat", "reason": "default_chat", "confidence": 0.50}


def vlm_speak_answer(text: str) -> dict[str, Any]:
    question = str(text or "").strip() or "你前面看到了什么？"
    prompt = (
        "你正在直接观看机器人前方的实时画面。"
        "请不要说这是照片、图片、摄像头或机器人。"
        "只描述画面里具体可见的人和物，回答必须以“我看到”开头，30字以内。"
        "示例：我看到一个人坐在桌前，旁边有电脑、椅子和窗户。"
        "用户问题：" + question
    )
    status, raw, _, elapsed = http_request(
        "http://127.0.0.1:18086/api/vlm_speak",
        method="POST",
        body=json.dumps({"instruction": prompt}, ensure_ascii=False).encode("utf-8"),
        content_type="application/json; charset=utf-8",
        timeout=240,
    )
    payload = json.loads(raw.decode("utf-8", errors="replace") or "{}")
    if status != 200 or not payload.get("ok"):
        raise RuntimeError(payload.get("error", f"VLM speak HTTP {status}"))
    return {
        "ok": True,
        "type": "vision",
        "confidence": 0.0,
        "command_id": None,
        "reply": str(payload.get("text", "")).strip(),
        "requires_confirm": False,
        "requires_unlock": False,
        "task_id": None,
        "task": None,
        "route": route_language_intent(question),
        "vision": {"source": "front", "latency_ms": payload.get("latency_ms", round(elapsed * 1000, 1))},
    }


def speak_reply(text: str) -> dict[str, Any]:
    reply = str(text or "").strip()
    if not reply:
        return {"ok": False, "error": "empty reply"}
    status, raw, _, elapsed = http_request(
        "http://127.0.0.1:18086/api/speak",
        method="POST",
        body=json.dumps({"text": reply}, ensure_ascii=False).encode("utf-8"),
        content_type="application/json; charset=utf-8",
        timeout=180,
    )
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace") or "{}")
    except json.JSONDecodeError:
        payload = {"raw": raw.decode("utf-8", errors="replace")[:200]}
    payload.setdefault("status", status)
    payload.setdefault("latency_ms", round(elapsed * 1000, 1))
    if status >= 400:
        payload["ok"] = False
        payload.setdefault("error", f"speak HTTP {status}")
    return payload




def sensevoice_transcribe(base_url: str, filename: str, mime: str, audio: bytes) -> str:
    """Transcribe audio via the SenseVoice ASR server at base_url (port 7863).

    The SenseVoice server is Gradio-API compatible for upload but also exposes a
    dedicated ``/transcribe`` JSON endpoint that returns ``{"text": ...}`` directly
    (no SSE event polling). We upload via the Gradio multipart endpoint and then call
    ``/transcribe`` with the resulting server-side path.
    """
    base = base_url.rstrip("/")
    upload_type, upload_body = encode_upload("files", filename, mime, audio)
    status, raw, _, _ = http_request(
        base + "/gradio_api/upload",
        method="POST",
        body=upload_body,
        content_type=upload_type,
        timeout=30,
    )
    if status >= 400:
        raise RuntimeError(f"SenseVoice upload failed: HTTP {status}")
    uploaded = json.loads(raw.decode("utf-8", errors="replace"))
    path = uploaded[0] if isinstance(uploaded, list) else uploaded.get("path")
    if isinstance(path, dict):
        path = path.get("path")
    if not path:
        raise RuntimeError("SenseVoice upload returned no path")
    status, raw, _, _ = http_request(
        base + "/transcribe",
        method="POST",
        body=json.dumps({"path": path}, ensure_ascii=False).encode("utf-8"),
        content_type="application/json; charset=utf-8",
        timeout=120,
    )
    if status >= 400:
        raise RuntimeError(f"SenseVoice transcription failed: HTTP {status}")
    data = json.loads(raw.decode("utf-8", errors="replace"))
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("SenseVoice returned no text")
    return text.strip()

def gradio_transcribe(base_url: str, filename: str, mime: str, audio: bytes) -> str:
    base = base_url.rstrip("/")
    upload_type, upload_body = encode_upload("files", filename, mime, audio)
    status, raw, _, _ = http_request(
        base + "/gradio_api/upload",
        method="POST",
        body=upload_body,
        content_type=upload_type,
        timeout=30,
    )
    if status >= 400:
        raise RuntimeError(f"Whisper upload failed: HTTP {status}")
    uploaded = json.loads(raw.decode("utf-8", errors="replace"))
    path = uploaded[0] if isinstance(uploaded, list) else uploaded.get("path")
    if isinstance(path, dict):
        path = path.get("path")
    if not path:
        raise RuntimeError("Whisper upload returned no path")
    call = post_json(base + "/gradio_api/call/transcribe", {
        "data": [{
            "path": path,
            "orig_name": filename,
            "mime_type": mime,
            "meta": {"_type": "gradio.FileData"},
        }]
    }, timeout=15)
    event_id = call.get("event_id")
    if not event_id:
        raise RuntimeError("Whisper returned no event id")
    status, events, _, _ = http_request(
        base + f"/gradio_api/call/transcribe/{event_id}",
        timeout=120,
        accept="text/event-stream",
    )
    if status >= 400:
        raise RuntimeError(f"Whisper transcription failed: HTTP {status}")
    result: Any = None
    for line in events.decode("utf-8", errors="replace").splitlines():
        if line.startswith("data:"):
            try:
                result = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                continue
    if isinstance(result, list) and result:
        result = result[0]
    if not isinstance(result, str) or not result.strip():
        raise RuntimeError("Whisper returned empty text")
    return result.strip()


def deterministic_plan(text: str, model_result: dict[str, Any]) -> dict[str, Any]:
    compact = re.sub(r"\s+", "", text.lower())
    speed = 0.16
    if any(word in compact for word in ("快速", "快点", "高速")):
        speed = 0.28
    elif any(word in compact for word in ("慢速", "慢点", "低速")):
        speed = 0.09
    if re.search(r"停止|停下|不要动|急停|stop", compact, re.I):
        return {"kind": "robot", "label": "紧急停止", "path": "/api/safety/estop", "body": {}, "rule": "stop"}
    directions = [
        (r"向前|前进", "向前脉冲", {"linear_x": speed, "linear_y": 0, "angular_z": 0}),
        (r"后退|向后", "后退脉冲", {"linear_x": -speed, "linear_y": 0, "angular_z": 0}),
        (r"左移", "左移脉冲", {"linear_x": 0, "linear_y": speed, "angular_z": 0}),
        (r"右移", "右移脉冲", {"linear_x": 0, "linear_y": -speed, "angular_z": 0}),
        (r"左转", "左转脉冲", {"linear_x": 0, "linear_y": 0, "angular_z": 0.35}),
        (r"右转", "右转脉冲", {"linear_x": 0, "linear_y": 0, "angular_z": -0.35}),
    ]
    for pattern, label, body in directions:
        if re.search(pattern, compact):
            return {"kind": "robot", "label": label, "path": "/api/manual/pulse", "body": {**body, "duration_sec": 0.35, "auto_enable": True}, "rule": "direction"}
    if "巡航" in compact:
        if any(word in compact for word in ("停止", "取消", "结束")):
            return {"kind": "client", "label": "停止地图巡航", "client_action": "patrol_stop", "rule": "patrol"}
        return {"kind": "client", "label": "开始地图巡航", "client_action": "patrol_start", "rule": "patrol"}
    if "建图" in compact:
        if any(word in compact for word in ("停止", "结束")):
            return {"kind": "robot", "label": "停止建图", "path": "/api/slam/standard/stop", "body": {}, "rule": "mapping"}
        if any(word in compact for word in ("导出", "保存")):
            return {"kind": "robot", "label": "导出地图", "path": "/api/slam/standard/export", "body": {"map_name": "dgx_voice_map"}, "rule": "mapping"}
        return {"kind": "robot", "label": "开始建图", "path": "/api/slam/standard/start", "body": {"confirm": "STANDARD_SLAM_OK", "area_m": 20}, "rule": "mapping"}
    if re.search(r"张开.*手|松开|放下", compact):
        return {"kind": "robot", "label": "张开右手", "path": "/api/upper_body/right_hand", "body": {"pose": "restore", "confirm": "RIGHT_HAND_OK", "duration_sec": 2}, "rule": "hand"}
    if re.search(r"抓取|握拳|握住", compact):
        return {"kind": "robot", "label": "右手抓握", "path": "/api/upper_body/right_hand", "body": {"pose": "close", "confirm": "RIGHT_HAND_OK", "duration_sec": 2}, "rule": "hand"}
    if "挥手" in compact:
        return {"kind": "robot", "label": "右腕挥手姿态", "path": "/api/upper_body/arm_joint", "body": {"side": "right", "joint_key": "wrist_yaw", "pose": "bend", "delta_rad": 0.18, "duration_sec": 2, "confirm": "ARM_JOINT_OK"}, "rule": "gesture"}
    command = model_result.get("command") or {}
    if model_result.get("accepted") and command.get("intent") == "pick":
        return {"kind": "robot", "label": "模型解析：右手抓握", "path": "/api/upper_body/right_hand", "body": {"pose": "close", "confirm": "RIGHT_HAND_OK", "duration_sec": 2}, "rule": "model"}
    return {"kind": "none", "label": "未生成可执行动作", "rule": "model"}


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], cfg: dict[str, Any]) -> None:
        super().__init__(address, DashboardHandler)
        self.cfg = cfg
        self.store = SnapshotStore()
        self.auth = RoleSessionStore()
        self.transport = RobotTransport(list(cfg["robot"]["base_urls"]))
        self.safety = SafetyRuntime(self.store, cfg, robot_id="robot_01")
        self.bridge = StateBridgePoller(
            list(cfg["robot"]["state_bridge_urls"]),
            self.store,
            float(cfg["robot"].get("bridge_poll_interval_s", 0.1)),
            float(cfg["robot"].get("bridge_primary_timeout_s", 0.8)),
            float(cfg["robot"].get("bridge_fallback_timeout_s", 3.0)),
        )
        self.planner = MapPlanner(self.store, self.bridge)
        self.fallback = RobotPoller(self.transport, self.store, list(cfg["robot"].get("poll_endpoints", [])))
        self.link = LinkMonitor(self.transport, self.store)
        self.services = ServiceMonitor(list(cfg.get("dgx_services", [])), self.store)
        self.camera = CameraHub(cfg.get("camera", {}), self.store)
        self.media = MediaManager(cfg.get("media", {}), self.camera)
        self.vision = VisionHub(cfg.get("ai", {}), self.camera, self.store)
        audit_path = Path(os.environ.get("GINGER_TASK_AUDIT", cfg.get("audit", {}).get("task_log", "/data/ginger/logs/tasks.jsonl")))
        if os.name == "nt" and audit_path.anchor == "\\":
            audit_path = ROOT / "data" / "logs" / "tasks.jsonl"
        self.commands = CommandLibrary(COMMAND_LIBRARY_PATH)
        self.tasks = TaskRegistry(audit_path=audit_path)
        self.fleet_config = json.loads((ROOT / "fleet" / "robots.yaml").read_text(encoding="utf-8"))
        self._fleet_frame_lock = threading.Lock()
        self._fleet_frame_seq: dict[tuple[str, str], tuple[int, bytes]] = {}
        # 多机：按 robot_id 的传输/安全运行时注册表 + 非 robot_01 状态桥轮询（bridge_{rid} + identity_match）
        self.transport_registry = self._build_transport_registry()
        self.safety_by_robot = self._build_safety_registry()
        self.fleet_bridge_poller = FleetBridgePoller(self.fleet_config.get("robots", []), self.store)
        course_default = cfg.get("course", {}).get(
            "ideas_log", str(Path(cfg.get("media", {}).get("storage_root", "/data/ginger")) / "course" / "ideas.jsonl")
        )
        self.course_ideas_path = Path(os.environ.get("GINGER_COURSE_IDEAS", course_default))
        if os.name == "nt" and self.course_ideas_path.anchor == "\\":
            self.course_ideas_path = ROOT / "data" / "course" / "ideas.jsonl"
        self.course_ideas_path.parent.mkdir(parents=True, exist_ok=True)
        self._course_lock = threading.Lock()
        self.workers = [self.bridge, self.fallback, self.link, self.services, self.vision, self.fleet_bridge_poller]
        self.map_cache: tuple[float, bytes] | None = None
        self.store.update("media", {"ok": True, "recording": self.media.status(), "updated_at": utc_now()})

    def start_workers(self) -> None:
        for worker in self.workers:
            worker.start()
        self.camera.start()

    def _social_template_calibration(self) -> dict[str, Any]:
        path = ROOT / "config" / "social_template_calibration.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _calibrated_template(self, template_name: str) -> dict[str, Any] | None:
        for item in self._social_template_calibration().get("templates", []):
            if isinstance(item, dict) and item.get("template") == template_name and item.get("calibrated") is True:
                return item
        return None

    def _execute_calibrated_csv_template(self, template_name: str, robot_id: str) -> tuple[int, dict[str, Any]]:
        item = self._calibrated_template(template_name)
        if item is None:
            return HTTPStatus.LOCKED, {"ok": False, "error": f"动作模板 {template_name} 未标定或不存在"}
        candidate = dict(item.get("candidate_payload") or {})
        csv_path = str(candidate.get("source_csv") or "")
        scale = float(candidate.get("arm_scale", 1.0))
        speed_scale = float(candidate.get("speed_scale", 1.0))
        prep_sec = float(candidate.get("prep_sec", 1.5))
        hold_sec = float(candidate.get("hold_sec", 0.0))
        return_sec = float(candidate.get("return_sec", 1.5))
        duration_hint = float(candidate.get("duration_sec", prep_sec + 2.0 + hold_sec + return_sec))
        vendor_root = "/vendor/ginger_robot/install/share/robot_animation/files/"
        if not (csv_path.startswith(vendor_root) and csv_path.endswith(".csv")
                and 0.0 < scale <= 1.0 and 0.2 <= speed_scale <= 2.0
                and 0.5 <= prep_sec <= 4.0 and 0.0 <= hold_sec <= 8.0
                and 0.5 <= return_sec <= 4.0 and 1.0 <= duration_hint <= 30.0):
            return HTTPStatus.LOCKED, {"ok": False, "error": f"动作模板 {template_name} 的标定参数超出安全范围"}
        robot = self.fleet_robot(robot_id)
        if robot is None:
            return HTTPStatus.NOT_FOUND, {"ok": False, "error": f"机器人 {robot_id} 不存在"}
        identity = self.hardware_identity_for(robot)
        if not identity_gate_passed(identity):
            return HTTPStatus.LOCKED, {
                "ok": False,
                "error": "机器人硬件身份不匹配",
                "identity": identity,
            }
        allowed, reason, gate = self.safety_for(robot_id).guard("/api/upper_body/minimal_motion", {})
        if not allowed:
            return HTTPStatus.LOCKED, {"ok": False, "error": reason, "safety_gate": gate}
        robot_host = str(robot.get("wired_ip") or robot.get("wifi_ip") or "")
        script_path = ROOT / "robot_side" / "ginger_csv_gesture.py"
        try:
            script = script_path.read_text(encoding="utf-8")
        except OSError as exc:
            return HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": f"模板执行脚本不可用: {exc}"}
        command = (
            "cat > /tmp/ginger_csv_gesture.py && "
            "bash -lc 'source /opt/ros/melodic/setup.bash >/dev/null 2>&1; "
            "source /vendor/ginger_robot/install/setup.bash >/dev/null 2>&1; "
            f"python /tmp/ginger_csv_gesture.py {csv_path} {template_name} "
            f"{scale} {speed_scale} {prep_sec} {hold_sec} {return_sec}'"
        )
        started = time.monotonic()
        try:
            process = subprocess.run([
                "ssh", "-i", "/home/nvidia/.ssh/codex_robot_ed25519",
                "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                "-o", "StrictHostKeyChecking=accept-new", f"ginger@{robot_host}", command,
            ], input=script, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                # CSV files often contain inactive columns for several body groups.
                # Controller handoff and the calibrated return trajectory can therefore
                # outlast the visual motion duration; the desktop client waits 90 s.
                timeout=max(60.0, duration_hint + 30.0))
        except Exception as exc:
            return HTTPStatus.BAD_GATEWAY, {"ok": False, "error": f"模板 {template_name} 传输执行失败: {exc}"}
        stdout = process.stdout.strip()
        try:
            decoded = json.loads(stdout.splitlines()[-1]) if stdout else {}
        except (json.JSONDecodeError, IndexError):
            decoded = {"ok": False, "raw_stdout": stdout[-2000:]}
        decoded["_dgx_template"] = {
            "template": template_name, "robot_id": robot_id, "robot_host": robot_host,
            "elapsed_ms": round((time.monotonic() - started) * 1000.0, 1),
            "returncode": process.returncode, "stderr": process.stderr.strip()[-1000:],
        }
        ok = process.returncode == 0 and decoded.get("ok") is True
        if not ok:
            decoded.setdefault("error", f"动作模板 {template_name} 执行失败")
        return (HTTPStatus.OK if ok else HTTPStatus.BAD_GATEWAY), decoded

    def stop_workers(self) -> None:
        for worker in self.workers:
            worker.stop_event.set()
        try:
            if self.media.status().get("active"):
                self.media.stop_recording()
        except Exception:
            pass
        self.camera.stop()
        for worker in self.workers:
            worker.join(timeout=3)

    # --- 多机传输注册表：按 robot_id 解析目标机链路 ---
    def _build_transport_registry(self) -> dict[str, "RobotTransport"]:
        registry: dict[str, RobotTransport] = {}
        for robot in self.fleet_config.get("robots", []):
            rid = robot.get("robot_id")
            if not rid:
                continue
            urls: list[str] = []
            if robot.get("gateway_native_url"):
                urls.append(str(robot["gateway_native_url"]).rstrip("/"))
            native_port = robot.get("native_port", 8765)
            if robot.get("wifi_ip"):
                urls.append(f"http://{robot['wifi_ip']}:{native_port}")
            if robot.get("wired_ip"):
                urls.append(f"http://{robot['wired_ip']}:{native_port}")
            registry[rid] = RobotTransport(urls)
        # robot_01 复用既有的单全局 transport，保证其行为完全不变
        if "robot_01" in registry:
            registry["robot_01"] = self.transport
        return registry

    def _build_safety_registry(self) -> dict[str, "SafetyRuntime"]:
        """多机：按 robot_id 构建安全运行时。robot_01 复用全局 self.safety（读 'bridge'）；
        其余 robot 各自读 'bridge_{robot_id}'（由 FleetBridgePoller 写入）。"""
        registry: dict[str, SafetyRuntime] = {}
        for robot in self.fleet_config.get("robots", []):
            rid = robot.get("robot_id")
            if not rid:
                continue
            if rid == "robot_01":
                registry[rid] = self.safety
            else:
                registry[rid] = SafetyRuntime(self.store, self.cfg, bridge_key=f"bridge_{rid}", robot_id=rid)
        return registry

    def transport_for(self, robot_id: str) -> "RobotTransport":
        """按 robot_id 解析目标机传输；未知/空 → 退回 robot_01 全局 transport（向后兼容）。"""
        robot_id = (robot_id or "robot_01").strip()
        if robot_id == "ginger_01":
            robot_id = "robot_01"
        if robot_id == "robot_01":
            return self.transport
        return self.transport_registry.get(robot_id) or self.transport

    def safety_for(self, robot_id: str) -> "SafetyRuntime":
        """按 robot_id 解析安全运行时；未知/空 → 退回 robot_01 全局 self.safety（向后兼容）。"""
        robot_id = (robot_id or "robot_01").strip()
        if robot_id == "ginger_01":
            robot_id = "robot_01"
        return self.safety_by_robot.get(robot_id) or self.safety

    def commission_robot(self, robot_id: str, enabled: bool) -> dict[str, Any]:
        """多机：热启用或停用一台 robot，并持久化到 fleet/robots.yaml。"""
        target = None
        for item in self.fleet_config.get("robots", []):
            if item.get("robot_id") == robot_id:
                target = item
                break
        if target is None:
            raise ValueError("unknown robot_id")
        target["enabled"] = bool(enabled)
        fleet_path = Path(os.environ.get("GINGER_FLEET_YAML") or (ROOT / "fleet" / "robots.yaml"))
        fleet_path.write_text(json.dumps(self.fleet_config, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"robot_id": robot_id, "enabled": bool(enabled), "persisted_to": str(fleet_path)}

    def hardware_identity_for(self, robot: dict[str, Any]) -> dict[str, Any]:
        address = robot.get("hardware_ip") or robot.get("wired_ip")
        identity = hardware_identity(robot, read_neighbor_mac(address))
        jetson_ip = str(robot.get("edge_management_ip") or robot.get("jetson_ip") or "").strip() or None
        expected_jetson_ip = str(robot.get("expected_jetson_ip") or "").strip() or None
        jetson_status = "not_configured"
        jetson_verified = True
        if expected_jetson_ip:
            jetson_verified = jetson_ip == expected_jetson_ip
            jetson_status = "verified" if jetson_verified else "mismatch"
        elif jetson_ip:
            jetson_status = "configured"
        identity.update({
            "jetson_ip": jetson_ip,
            "expected_jetson_ip": expected_jetson_ip,
            "jetson_identity": jetson_status,
            "jetson_identity_verified": jetson_verified,
        })
        identity["identity_verified"] = bool(identity["hardware_identity_verified"] and jetson_verified)
        return identity

    def snapshot(self) -> dict[str, Any]:
        revision, values = self.store.snapshot()
        enriched = enrich_snapshot(revision, values, self.safety)
        # 多机：附带每台 robot 的安全运行时状态，供前端多面板使用
        enriched["runtime_by_robot"] = {rid: rt.status() for rid, rt in self.safety_by_robot.items()}
        return enriched

    def fleet_status(self) -> list[dict[str, Any]]:
        link = self.store.get("link")
        items = []
        for robot in self.fleet_config.get("robots", []):
            current = dict(robot)
            current.update(self.hardware_identity_for(robot))
            root = Path(str(robot.get("data_root", "")))
            current["storage_ready"] = root.is_dir() if os.name != "nt" else robot["robot_id"] == "robot_01"
            current["same_console"] = True
            current["wired_online"] = False
            current["wifi_online"] = False
            current["native_online"] = False
            current["state_bridge_online"] = False
            current["control_ready"] = False
            dashboard_url = str(robot.get("gateway_dashboard_url") or "").rstrip("/")
            if dashboard_url:
                health_ok = False
                bridge_ok = False
                snapshot_error = ""
                try:
                    status, _, _, _ = http_request(dashboard_url + "/api/health", timeout=0.6)
                    health_ok = status < 500
                except Exception as exc:
                    snapshot_error = str(exc)
                try:
                    status, raw, _, _ = http_request(dashboard_url + "/api/snapshot", timeout=1.0)
                    decoded = json.loads(raw.decode("utf-8", errors="replace"))
                    bridge = snapshot_bridge_value(decoded)
                    bridge_ok = status == 200 and bool(bridge.get("ok"))
                    if not bridge_ok and not snapshot_error:
                        snapshot_error = str(bridge.get("error", "edge bridge offline"))
                    _rdata = decoded.get("data", {}) or {}
                    current["reported_robot_id"] = _rdata.get("robot_id") or decoded.get("robot_id")
                    current["reported_machine_id"] = _rdata.get("machine_id") or decoded.get("machine_id")
                    current["reported_hostname"] = _rdata.get("hostname") or decoded.get("hostname")
                    current["reported_mac"] = normalize_mac(_rdata.get("mac") or _rdata.get("hardware_mac") or _rdata.get("mac_address"))
                    remote_identity = hardware_identity(robot, current["reported_mac"])
                    current.update(remote_identity)
                    current["identity_verified"] = bool(
                        remote_identity["hardware_identity_verified"]
                        and current.get("jetson_identity_verified", True)
                    )
                    current["identity_match"] = (
                        current["reported_robot_id"] == robot["robot_id"]
                        if current["reported_robot_id"] else None
                    )
                except Exception as exc:
                    snapshot_error = str(exc)
                    current["reported_robot_id"] = None
                    current["reported_machine_id"] = None
                    current["reported_hostname"] = None
                    current["reported_mac"] = None
                    current["identity_match"] = None
                identity_ready = identity_gate_passed(current) and current.get("identity_match") is True
                current.update({
                    "online": health_ok,
                    "active_base_url": dashboard_url,
                    "native_online": health_ok,
                    "state_bridge_online": bridge_ok,
                    "control_ready": bool(robot.get("enabled")) and bridge_ok and identity_ready,
                    "read_only": not (bool(robot.get("enabled")) and bridge_ok and identity_ready),
                    "expected_topology": str(robot.get("expected_topology") or ""),
                    "container_state": "jetson-gateway",
                    "probe": {"dashboard": health_ok, "state_bridge": bridge_ok, "error": snapshot_error},
                })
                items.append(current)
                continue
            if robot["robot_id"] == "robot_01":
                current.update({
                    "online": bool(link.get("ok")),
                    "active_base_url": self.transport.active(),
                    "state_bridge_online": bool(self.store.get("bridge").get("ok")),
                    "read_only": not bool(self.store.get("bridge").get("ok")),
                    "expected_topology": str(robot.get("expected_topology") or ""),
                    "container_state": "host-sidecar+dgx-services",
                    "wired_online": self.transport.active() == f"http://{robot.get('wired_ip')}:{robot.get('native_port')}" if robot.get("wired_ip") else False,
                    "wifi_online": self.transport.active() == f"http://{robot.get('wifi_ip')}:{robot.get('native_port')}" if robot.get("wifi_ip") else False,
                    "native_online": bool(link.get("ok")),
                    "control_ready": bool(link.get("ok")) and bool(self.store.get("bridge").get("ok")) and identity_gate_passed(current),
                    "read_only": not (bool(link.get("ok")) and bool(self.store.get("bridge").get("ok")) and identity_gate_passed(current)),
                })
                _ldata = (self.store.get("bridge") or {}).get("data", {}) or {}
                current["reported_robot_id"] = _ldata.get("robot_id")
                current["reported_machine_id"] = _ldata.get("machine_id")
                current["reported_hostname"] = _ldata.get("hostname")
                current["reported_mac"] = normalize_mac(_ldata.get("mac") or _ldata.get("hardware_mac") or _ldata.get("mac_address"))
                current["identity_match"] = (current["reported_robot_id"] == robot["robot_id"]) if current.get("reported_robot_id") else None
            else:
                robot_port = int(robot.get("robot_native_port", robot.get("native_port", 8765)))
                native_urls: list[tuple[str, str]] = []
                bridge_urls: list[tuple[str, str]] = []
                if robot.get("gateway_native_url"):
                    native_urls.append(("relay", str(robot["gateway_native_url"]).rstrip("/")))
                if robot.get("gateway_state_bridge_url"):
                    bridge_urls.append(("relay", str(robot["gateway_state_bridge_url"]).rstrip("/")))
                if robot.get("wifi_ip"):
                    native_urls.append(("wifi", f"http://{robot['wifi_ip']}:{robot_port}"))
                    bridge_urls.append(("wifi", f"http://{robot['wifi_ip']}:8767"))
                native_ok = {}
                bridge_ok = {}
                for label, url in native_urls:
                    try:
                        status, _, _, _ = http_request(url + "/api/health", timeout=0.35)
                        native_ok[label] = status < 500
                    except Exception:
                        native_ok[label] = False
                _bridge_raw = {}
                for label, url in bridge_urls:
                    try:
                        status, raw, _, _ = http_request(url + "/api/snapshot", timeout=0.35)
                        bridge_ok[label] = status < 500
                        if status == 200 and raw:
                            try:
                                _bridge_raw[label] = json.loads(raw.decode("utf-8", errors="replace"))
                            except Exception:
                                _bridge_raw[label] = None
                    except Exception:
                        bridge_ok[label] = False
                        _bridge_raw[label] = None
                _reported = next((_bridge_raw[lbl] for lbl in _bridge_raw if isinstance(_bridge_raw.get(lbl), dict)), None)
                if _reported:
                    _rdata = _reported.get("data", {}) or {}
                    _rep_rid = _rdata.get("robot_id") or _reported.get("robot_id")
                    current["reported_robot_id"] = _rep_rid
                    current["reported_machine_id"] = _rdata.get("machine_id") or _reported.get("machine_id")
                    current["reported_hostname"] = _rdata.get("hostname") or _reported.get("hostname")
                    current["reported_mac"] = normalize_mac(_rdata.get("mac") or _rdata.get("hardware_mac") or _rdata.get("mac_address"))
                    current["identity_match"] = (_rep_rid == robot["robot_id"]) if _rep_rid else None
                else:
                    current["reported_robot_id"] = None
                    current["reported_machine_id"] = None
                    current["reported_hostname"] = None
                    current["reported_mac"] = None
                    current["identity_match"] = None
                current.update({
                    "online": any(native_ok.values()),
                    "active_base_url": next((url for label, url in native_urls if native_ok.get(label)), None),
                    "wired_online": bool(native_ok.get("relay")),
                    "wifi_online": bool(native_ok.get("wifi")),
                    "native_online": any(native_ok.values()),
                    "state_bridge_online": any(bridge_ok.values()),
                    "read_only": not (any(native_ok.values()) and any(bridge_ok.values()) and identity_gate_passed(current)),
                    "expected_topology": str(robot.get("expected_topology") or ""),
                    "container_state": "disabled" if not robot.get("enabled") else f"{robot.get('device_type', 'robot')}-sidecar",
                    "control_ready": bool(robot.get("enabled")) and any(native_ok.values()) and any(bridge_ok.values()) and identity_gate_passed(current),
                    "probe": {"native": native_ok, "state_bridge": bridge_ok},
                })
            items.append(current)
        return items

    def fleet_robot(self, robot_id: str) -> dict[str, Any] | None:
        for robot in self.fleet_config.get("robots", []):
            if robot.get("robot_id") == robot_id:
                return dict(robot)
        return None

    def fleet_snapshot(self, robot_id: str) -> dict[str, Any]:
        robot = self.fleet_robot(robot_id)
        if not robot:
            raise ValueError("unknown robot_id")
        if robot_id == "robot_01":
            result = self.snapshot()
            result["robot_id"] = robot_id
            result.update(self.hardware_identity_for(robot))
            bridge = self.store.get("bridge")
            result["reported_robot_id"] = (bridge.get("data") or {}).get("robot_id")
            result["reported_machine_id"] = (bridge.get("data") or {}).get("machine_id")
            result["reported_hostname"] = (bridge.get("data") or {}).get("hostname")
            result["reported_mac"] = normalize_mac(
                (bridge.get("data") or {}).get("mac")
                or (bridge.get("data") or {}).get("hardware_mac")
                or (bridge.get("data") or {}).get("mac_address")
            )
            result["identity_match"] = (
                result["reported_robot_id"] == robot_id if result["reported_robot_id"] else None
            )
            result["read_only"] = not (
                bool(robot.get("enabled"))
                and bool(bridge.get("ok"))
                and identity_gate_passed(result)
            )
            return result
        dashboard_url = str(robot.get("gateway_dashboard_url") or "").rstrip("/")
        if dashboard_url:
            status, raw, _, elapsed = http_request(dashboard_url + "/api/snapshot", timeout=1.5)
            decoded = json.loads(raw.decode("utf-8", errors="replace"))
            if status != 200 or not decoded.get("ok"):
                raise RuntimeError(decoded.get("error", f"edge dashboard HTTP {status}"))
            decoded["robot_id"] = robot_id
            _rd = decoded.get("data", {}) or {}
            decoded["reported_robot_id"] = _rd.get("robot_id") or decoded.get("robot_id")
            decoded["reported_machine_id"] = _rd.get("machine_id") or decoded.get("machine_id")
            decoded["reported_hostname"] = _rd.get("hostname") or decoded.get("hostname")
            decoded["reported_mac"] = normalize_mac(_rd.get("mac") or _rd.get("hardware_mac") or _rd.get("mac_address"))
            decoded.update(self.hardware_identity_for(robot))
            decoded["identity_match"] = (decoded["reported_robot_id"] == robot_id) if decoded.get("reported_robot_id") else None
            decoded["read_only"] = not (bool(robot.get("enabled")) and bool(snapshot_bridge_value(decoded).get("ok")) and identity_gate_passed(decoded))
            decoded["runtime"] = self.safety_for(robot_id).status()
            decoded["runtime_by_robot"] = {rid: rt.status() for rid, rt in self.safety_by_robot.items()}
            decoded.setdefault("link", {})["source"] = dashboard_url
            decoded["link"]["latency_ms"] = round(elapsed, 2)
            return decoded
        bridge_url = str(robot.get("gateway_state_bridge_url") or "").rstrip("/")
        if not bridge_url:
            raise RuntimeError("state bridge URL is not configured")
        status, raw, _, elapsed = http_request(bridge_url + "/api/snapshot", timeout=1.2)
        decoded = json.loads(raw.decode("utf-8", errors="replace"))
        if status != 200 or not decoded.get("ok") or not isinstance(decoded.get("data"), dict):
            raise RuntimeError(decoded.get("error", f"state bridge HTTP {status}"))
        _rd = decoded.get("data", {}) or {}
        decoded["reported_robot_id"] = _rd.get("robot_id")
        decoded["reported_machine_id"] = _rd.get("machine_id")
        decoded["reported_hostname"] = _rd.get("hostname")
        decoded["reported_mac"] = normalize_mac(_rd.get("mac") or _rd.get("hardware_mac") or _rd.get("mac_address"))
        decoded.update(self.hardware_identity_for(robot))
        decoded["identity_match"] = (_rd.get("robot_id") == robot_id) if _rd.get("robot_id") else None
        revision, values = self.store.snapshot()
        values = dict(values)
        values["bridge"] = {
            "ok": True, "data": decoded["data"], "source": bridge_url,
            "latency_ms": round(elapsed, 2), "updated_at": utc_now(), "stale_after_s": 0.8,
        }
        values["link"] = {
            "ok": True, "active_base_url": robot.get("gateway_native_url"),
            "latency_ms": round(elapsed, 2), "updated_at": utc_now(), "robot_id": robot_id,
        }
        camera_url = str(robot.get("gateway_camera_url") or "").rstrip("/")
        if camera_url:
            try:
                camera_status, camera_raw, _, camera_elapsed = http_request(camera_url + "/health", timeout=1.0)
                camera_decoded = json.loads(camera_raw.decode("utf-8", errors="replace"))
                streams = camera_decoded.get("streams", {}) if camera_status == 200 else {}
                stream_aliases = {
                    "2d:front": "front", "2d:sence": "sence", "2d:back": "back",
                    "3d:rgb": "rgb", "3d:depth": "depth", "3d:ir": "ir",
                }
                labels = {"front": "前置 2D", "sence": "场景 2D", "back": "后置 2D", "rgb": "3D RGB", "depth": "3D 深度", "ir": "3D IR"}
                items = {}
                for stream_key, stream in streams.items():
                    stream_id = stream_aliases.get(stream_key, stream_key)
                    item = dict(stream)
                    item["id"] = stream_id
                    item["stream_key"] = stream_key
                    item["label"] = labels.get(stream_id, stream_id)
                    item["latency_ms"] = round(camera_elapsed, 2)
                    item["stale"] = not bool(item.get("ok"))
                    item["has_cached_frame"] = False
                    items[stream_id] = item
                values["cameras"] = {
                    "ok": any(bool(item.get("ok")) for item in items.values()),
                    "items": items,
                    "source": camera_url,
                    "updated_at": utc_now(),
                }
            except Exception as exc:
                values["cameras"] = {"ok": False, "items": {}, "source": camera_url, "error": str(exc), "updated_at": utc_now()}
        result = enrich_snapshot(revision, values, self.safety_for(robot_id))
        result["robot_id"] = robot_id
        result.update({
            "expected_mac": decoded.get("expected_mac"),
            "neighbor_mac": decoded.get("neighbor_mac"),
            "hardware_identity": decoded.get("hardware_identity"),
            "hardware_identity_verified": decoded.get("hardware_identity_verified"),
            "identity_verified": decoded.get("identity_verified"),
        })
        result["runtime_by_robot"] = {rid: rt.status() for rid, rt in self.safety_by_robot.items()}
        result["read_only"] = not (bool(robot.get("enabled")) and identity_gate_passed(decoded))
        return result

    def fleet_camera(self, robot_id: str, camera_id: str) -> tuple[int, bytes, str, int]:
        robot = self.fleet_robot(robot_id)
        if not robot:
            raise ValueError("unknown robot_id")
        if robot_id == "robot_01":
            sequence, payload = self.camera.frame(camera_id)
            return 200, payload, "image/jpeg", sequence
        dashboard_url = str(robot.get("gateway_dashboard_url") or "").rstrip("/")
        camera_url = dashboard_url or str(robot.get("gateway_camera_url") or "").rstrip("/")
        if not camera_url:
            raise RuntimeError("camera bridge URL is not configured")
        if dashboard_url:
            camera_path = f"/api/camera/{camera_id}.jpg"
            status, payload, content_type, _ = http_request(camera_url + camera_path, timeout=2.0, accept="image/jpeg")
        else:
            if camera_id in {"rgb", "depth", "ir"}:
                camera_path = f"/api/stream/3d/{camera_id}.jpg"
            elif camera_id in {"front", "sence", "back"}:
                camera_path = f"/api/stream/2d/{camera_id}.jpg"
            else:
                raise ValueError("unknown camera_id")
            status, payload, content_type, _ = http_request(camera_url + camera_path, timeout=2.0, accept="image/jpeg")
        # Per-robot per-camera monotonic sequence, keyed by frame digest, so the web
        # client never renders a stale frame from the previously selected robot.
        sequence = 0
        if status == 200 and payload:
            key = (robot_id, camera_id)
            with self._fleet_frame_lock:
                last_sequence, last_payload = self._fleet_frame_seq.get(key, (0, b""))
                if payload != last_payload:
                    sequence = last_sequence + 1
                    self._fleet_frame_seq[key] = (sequence, payload)
                else:
                    sequence = last_sequence
        return status, payload, content_type, sequence

    def fleet_lidar(self, robot_id: str) -> dict[str, Any]:
        robot = self.fleet_robot(robot_id)
        if not robot:
            raise ValueError("unknown robot_id")
        if robot_id == "robot_01":
            snapshot = self.snapshot()
            diagnostics = snapshot.get("data", {}).get("lidar_diagnostics", {})
            return {"ok": True, "robot_id": robot_id, "data": diagnostics.get("data", diagnostics)}
        dashboard_url = str(robot.get("gateway_dashboard_url") or "").rstrip("/")
        bridge_url = dashboard_url or str(robot.get("gateway_state_bridge_url") or "").rstrip("/")
        lidar_path = "/api/lidar/pointcloud" if dashboard_url else "/api/lidar/local"
        status, raw, _, _ = http_request(bridge_url + lidar_path, timeout=1.2)
        decoded = json.loads(raw.decode("utf-8", errors="replace"))
        if status != 200 or not decoded.get("ok"):
            raise RuntimeError(decoded.get("error", f"lidar bridge HTTP {status}"))
        return {"ok": True, "robot_id": robot_id, "data": decoded.get("data", decoded)}

    def fleet_map(self, robot_id: str) -> tuple[int, bytes, str]:
        robot = self.fleet_robot(robot_id)
        if not robot:
            raise ValueError("unknown robot_id")
        dashboard_url = str(robot.get("gateway_dashboard_url") or "").rstrip("/")
        bridge_url = dashboard_url or str(robot.get("gateway_state_bridge_url") or "").rstrip("/")
        if not bridge_url:
            raise RuntimeError("map bridge URL is not configured")
        status, payload, content_type, _ = http_request(
            bridge_url + "/api/map.png", timeout=2.0, accept="image/png"
        )
        return status, payload, content_type

    def save_course_idea(self, request: dict[str, Any], source: str) -> dict[str, Any]:
        fields = {}
        for key, limit in (("student_id", 80), ("title", 160), ("problem", 1200), ("sensors", 500), ("safety", 1000), ("milestone", 1000)):
            fields[key] = str(request.get(key, "")).strip()[:limit]
        if not fields["student_id"] or not fields["title"] or not fields["problem"]:
            raise ValueError("student_id, title and problem are required")
        track = str(request.get("track", "industrial20")).strip()
        if track not in {"industrial20", "research52"}:
            raise ValueError("track must be industrial20 or research52")
        max_week = 52 if track == "research52" else 20
        week = max(1, min(max_week, int(request.get("week", 1))))
        entry = {"idea_id": "idea_" + uuid.uuid4().hex[:12], "created_at": utc_now(), "track": track, "week": week, "source": source, **fields}
        with self._course_lock:
            with self.course_ideas_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.safety.record("course_idea_saved", {"idea_id": entry["idea_id"], "student_id": fields["student_id"], "week": week})
        return entry

    def course_ideas(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self.course_ideas_path.is_file():
            return []
        with self._course_lock:
            lines = self.course_ideas_path.read_text(encoding="utf-8").splitlines()
        values = []
        for line in lines[-max(1, min(500, limit)):]:
            try:
                values.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return list(reversed(values))

    def forward_action(self, path: str, payload: dict[str, Any], source: str, task_id: str | None = None, robot_id: str = "robot_01") -> tuple[int, dict[str, Any]]:
        rt = self.safety_for(robot_id)
        if path == "/api/upper_body/trunk_joint":
            try:
                payload = validated_trunk_joint_payload(payload)
            except ValueError as exc:
                rt.record("action_blocked", {"source": source, "path": path, "reason": str(exc), "robot_id": robot_id})
                return HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc), "robot_id": robot_id}
        if task_id is None:
            parsed = {
                "accepted": True, "confidence": 1.0, "language": "api", "normalized_text": path,
                "command": {
                    "command_id": "direct_api_action", "intent": "direct_action",
                    "slots": {}, "requires_unlock": path in MOTION_PATHS,
                    "requires_confirm": False, "allowed_when_locked": path in UNLOCKED_POST_PATHS,
                    "safety_rules": ["deterministic_safety_gate"],
                    "robot_api_mapping": {"kind": "robot", "path": path, "body": payload},
                },
            }
            task_id = self.tasks.create(source, path, parsed, True)["task_id"]
        allowed, reason, gate = rt.guard(path, payload)
        if not allowed:
            rt.record("action_blocked", {"source": source, "path": path, "reason": reason, "robot_id": robot_id})
            task = self.tasks.transition(task_id, "rejected", reason, execution={"executed": False, "reason": reason})
            return HTTPStatus.LOCKED, {"ok": False, "error": reason, "safety_gate": gate, "robot_id": robot_id, "runtime": rt.status(), "task": task}
        self.tasks.transition(task_id, "executing", "deterministic safety gate passed")
        clean = {key: value for key, value in payload.items() if not key.startswith("_dgx_")}
        before = feedback_snapshot(self.store, rt.bridge_key)
        try:
            status, raw, content_type, elapsed, base = self.transport_for(robot_id).request(
                path,
                method="POST",
                body=json_bytes(clean),
                content_type="application/json; charset=utf-8",
                timeout=float(self.cfg["robot"].get("action_timeout_s", 45)),
            )
            decoded = json.loads(raw.decode("utf-8", errors="replace")) if "json" in content_type else {"ok": status < 400, "data": {"raw": raw.decode("utf-8", errors="replace")}}
        except Exception as exc:
            status, elapsed, base = HTTPStatus.BAD_GATEWAY, 0.0, self.transport_for(robot_id).active()
            decoded = {"ok": False, "error": f"robot action transport failed: {exc}"}
        before_revision = int(before.get("bridge_revision") or 0)
        deadline = time.monotonic() + 0.08
        while time.monotonic() < deadline:
            current_revision = int(self.store.get(rt.bridge_key).get("data", {}).get("revision") or 0)
            if current_revision > before_revision:
                break
            time.sleep(0.005)
        after = feedback_snapshot(self.store, rt.bridge_key)
        trace = {
            "source": source,
            "path": path,
            "robot_base": base,
            "latency_ms": round(elapsed, 1),
            "forward_attempts": 1,
            "before": before,
            "after": after,
            "safety_gate": gate,
        }
        if isinstance(decoded.get("data"), dict):
            decoded["data"]["_dgx"] = trace
        else:
            decoded["_dgx"] = trace
        success = int(status) < 400 and bool(decoded.get("ok", True))
        final_state = "succeeded" if success else "failed"
        task = self.tasks.transition(
            task_id, final_state, "robot API completed" if success else "robot API failed",
            execution={"executed": success, "status": int(status), "response": decoded},
        )
        # Direct callers need an explicit execution result. A bare HTTP 2xx
        # cannot be displayed as a completed physical action by the desktop app.
        decoded["execution"] = task.get("execution", {})
        decoded["task_id"] = task_id
        decoded["task_state"] = task["state"]
        rt.record("action_forwarded", {"source": source, "path": path, "robot_id": robot_id, "status": int(status), "latency_ms": round(elapsed, 1)})
        return int(status), decoded

    def _vision_target(self, target: str) -> dict[str, Any]:
        items = self.store.get("vision").get("items", {})
        matches = []
        aliases = {"person": {"person", "人"}, "cup": {"cup", "水杯", "杯子"}, "red_ball": {"red_ball", "红球", "红色小球"}}
        accepted = aliases.get(target, {target})
        for camera_id, result in items.items() if isinstance(items, dict) else []:
            for item in result.get("detections", result.get("objects", [])) if isinstance(result, dict) else []:
                label = str(item.get("class_en") or item.get("label") or item.get("name") or "")
                label_zh = str(item.get("class_zh") or item.get("label_zh") or "")
                if label in accepted or label_zh in accepted:
                    matches.append({"camera_id": camera_id, **item})
        return {"target": target, "detected": bool(matches), "matches": matches[:20]}

    def _relative_navigation(self, command: dict[str, Any], bridge_key: str = "bridge") -> tuple[dict[str, Any] | None, str | None]:
        bridge = self.store.get(bridge_key).get("data", {})
        pose = bridge.get("map_pose", {})
        navigation = bridge.get("navigation", {})
        odom = bridge.get("odom", {})
        map_state = bridge.get("map", {})
        scan = bridge.get("scan", {})
        if not pose.get("ok") or float(pose.get("age_s", 99)) > 0.8:
            return None, "地图位姿不新鲜"
        if not odom.get("ok") or float(odom.get("age_s", 99)) > 0.8:
            return None, "里程计数据不新鲜"
        if not map_state.get("ok") or float(map_state.get("age_s", 999)) > 120:
            return None, "地图不可用或已过期"
        if not navigation.get("frame_aligned"):
            return None, f"导航坐标系未对齐: SLAM={navigation.get('slam_frame')} move_base={navigation.get('global_frame')}"
        if not scan.get("ok") or float(scan.get("age_s", 99)) > 0.8:
            return None, "雷达数据不新鲜"
        slots = command.get("slots", {})
        distance = float(slots.get("distance_m", 0))
        if slots.get("direction") == "backward":
            distance = -distance
        yaw = float(pose.get("yaw_rad", 0))
        goal = {"x": float(pose["x"]) + distance * math.cos(yaw), "y": float(pose["y"]) + distance * math.sin(yaw), "theta": yaw}
        planned = self.planner.plan(goal, bridge_key=bridge_key)
        if not planned.get("execution_ready"):
            return None, "路径已生成，但导航控制器未就绪"
        return {**goal, "type": 0, "task_id": "relative_navigation", "plan": planned}, None

    def _execute_language_task(self, task: dict[str, Any], source: str, robot_id: str | None = None) -> tuple[int, dict[str, Any]]:
        robot_id = robot_id or str(task.get("robot_id") or "robot_01")
        rt = self.safety_for(robot_id)
        command = task["parse"]["command"]
        mapping = command.get("robot_api_mapping", {})
        kind = mapping.get("kind")
        task_id = task["task_id"]
        if command.get("requires_unlock") and not rt.status().get("armed"):
            rejected = self.tasks.transition(task_id, "rejected", "控制未解锁", execution={"executed": False, "reason": "控制未解锁"})
            return HTTPStatus.LOCKED, rejected
        if kind == "robot":
            status, action = self.forward_action(str(mapping["path"]), dict(mapping.get("body", {})), source, task_id=task_id, robot_id=robot_id)
            return status, self.tasks.get(task_id) or {"task_id": task_id, "execution": action}
        if kind == "relative_navigation":
            goal, error = self._relative_navigation(command, bridge_key=rt.bridge_key)
            if error:
                return HTTPStatus.LOCKED, self.tasks.transition(task_id, "rejected", error, execution={"executed": False, "reason": error})
            body = {key: value for key, value in goal.items() if key != "plan"}
            status, _ = self.forward_action("/api/navigation/goto", body, source, task_id=task_id, robot_id=robot_id)
            value = self.tasks.get(task_id) or {}
            value["navigation_plan"] = goal["plan"]
            return status, value
        if kind == "absolute_navigation":
            slots = command.get("slots", {})
            if slots.get("x") is None or slots.get("y") is None:
                return HTTPStatus.BAD_REQUEST, self.tasks.transition(task_id, "clarification_required", "请提供目标点 x 和 y", execution={"executed": False, "reason": "missing x/y"})
            plan = self.planner.plan({"x": slots["x"], "y": slots["y"]}, bridge_key=rt.bridge_key)
            if not plan.get("execution_ready"):
                return HTTPStatus.LOCKED, self.tasks.transition(task_id, "rejected", "导航控制器或坐标系未就绪", navigation_plan=plan, execution={"executed": False, "reason": "navigation not ready"})
            status, _ = self.forward_action("/api/navigation/goto", {"x": slots["x"], "y": slots["y"], "theta": slots.get("theta", 0), "type": 0, "task_id": task_id}, source, task_id=task_id, robot_id=robot_id)
            value = self.tasks.get(task_id) or {}
            value["navigation_plan"] = plan
            return status, value
        if kind == "perception":
            perception = self._vision_target(str(mapping.get("target")))
            value = self.tasks.transition(task_id, "succeeded", "latest vision cache queried", perception=perception, execution={"executed": True, "kind": "read_only_perception"})
            return HTTPStatus.OK, value
        if kind == "client":
            value = self.tasks.transition(task_id, "succeeded", "client workflow authorized", execution={"executed": False, "client_action": mapping.get("action"), "reason": "browser context required"})
            return HTTPStatus.OK, value
        if kind == "local" and mapping.get("action") == "runtime_disarm":
            rt.disarm("language task", source)
            return HTTPStatus.OK, self.tasks.transition(task_id, "succeeded", "control locked", execution={"executed": True, "kind": "local_disarm"})
        if kind == "local":
            return HTTPStatus.LOCKED, self.tasks.transition(task_id, "rejected", "解锁必须在网页完成现场安全确认", execution={"executed": False, "reason": "physical confirmation required"})
        if kind == "template":
            template_name = str(mapping.get("template") or "")
            self.tasks.transition(task_id, "executing", f"动作模板 {template_name} 开始执行")
            status, response = self._execute_calibrated_csv_template(template_name, robot_id)
            if int(status) < 400 and response.get("ok") is True:
                task = self.tasks.transition(
                    task_id, "succeeded", f"动作模板 {template_name} 执行完成",
                    execution={"executed": True, "kind": "template", "template": template_name, "response": response},
                )
                return HTTPStatus.OK, task
            reason = str(response.get("error") or response.get("reason") or f"HTTP {status}")
            task = self.tasks.transition(
                task_id, "failed", reason,
                execution={"executed": False, "reason": reason, "response": response},
            )
            return int(status), task
        if kind == "waypoint_navigation":
            reason = "命名航点尚未完成实机标定"
            return HTTPStatus.LOCKED, self.tasks.transition(task_id, "rejected", reason, execution={"executed": False, "reason": reason})
        return HTTPStatus.BAD_REQUEST, self.tasks.transition(task_id, "rejected", "未知任务映射", execution={"executed": False, "reason": "unknown mapping"})

    def submit_task(self, text: str, execute: bool, source: str, confirmed: bool = False, robot_id: str = "robot_01") -> tuple[int, dict[str, Any]]:
        parsed = self.commands.parse(text)
        model: dict[str, Any]
        try:
            model_url = self.cfg["ai"]["command_url"].rstrip("/")
            model = post_json(model_url + "/infer", {"text": text}, timeout=15)
        except Exception as exc:
            model = {"accepted": False, "error": f"command model unavailable: {exc}"}
        task = self.tasks.create(source, text, parsed, execute, robot_id=robot_id)
        task_id = task["task_id"]
        self.safety_for(robot_id).record("model_output", {"source": source, "task_id": task_id, "robot_id": robot_id, "library": parsed, "model": model})
        if not parsed.get("accepted"):
            value = self.tasks.transition(task_id, "rejected", parsed.get("clarification", "command rejected"), execution={"executed": False, "reason": parsed.get("clarification")})
            return HTTPStatus.OK, {"ok": True, "accepted": False, "model": model, "task": value, "execution": value["execution"]}
        command = parsed["command"]
        normalized = {
            "command_id": command["command_id"], "intent": command["intent"],
            "language": parsed["language"], "confidence": parsed["confidence"],
            "slots": command["slots"], "safety_rules": command["safety_rules"],
            "requires_unlock": command["requires_unlock"], "requires_confirm": command["requires_confirm"],
        }
        task = self.tasks.transition(task_id, "ready", "deterministic command library matched", normalized_command=normalized)
        if not execute:
            task = self.tasks.transition(task_id, "ready", "dry-run preview", execution={"executed": False, "reason": "preview only", "dry_run_response": command["dry_run_response"]})
            return HTTPStatus.OK, {"ok": True, "accepted": True, "model": model, "normalized_command": normalized, "task": task, "plan": command["robot_api_mapping"], "execution": task["execution"]}
        if command.get("requires_unlock") and not self.safety_for(robot_id).status().get("armed"):
            task = self.tasks.transition(task_id, "rejected", "控制未解锁", execution={"executed": False, "reason": "控制未解锁"})
            return HTTPStatus.LOCKED, {"ok": False, "accepted": True, "model": model, "normalized_command": normalized, "task": task, "execution": task["execution"], "error": "控制未解锁"}
        if command.get("requires_confirm") and not confirmed:
            task = self.tasks.transition(task_id, "awaiting_confirmation", "human confirmation required", execution={"executed": False, "reason": "awaiting human confirmation"})
            return HTTPStatus.OK, {"ok": True, "accepted": True, "model": model, "normalized_command": normalized, "task": task, "plan": command["robot_api_mapping"], "execution": task["execution"]}
        status, task = self._execute_language_task(task, source, robot_id)
        return status, {"ok": status < 400, "accepted": True, "model": model, "normalized_command": normalized, "task": task, "plan": command["robot_api_mapping"], "execution": task.get("execution", {})}

    def confirm_task(self, task_id: str, request: dict[str, Any], source: str, robot_id: str = "robot_01") -> tuple[int, dict[str, Any]]:
        task = self.tasks.get(task_id)
        if task is None:
            return HTTPStatus.NOT_FOUND, {"ok": False, "error": "task not found"}
        if task["state"] != "awaiting_confirmation":
            return HTTPStatus.CONFLICT, {"ok": False, "error": f"task is not awaiting confirmation: {task['state']}", "task": task}
        if request.get("confirmation") != "确认执行任务":
            return HTTPStatus.BAD_REQUEST, {"ok": False, "error": "confirmation phrase is required", "task": task}
        target_robot_id = str(task.get("robot_id") or robot_id)
        if target_robot_id != robot_id:
            return HTTPStatus.CONFLICT, {"ok": False, "error": f"task belongs to {target_robot_id}; select that robot before confirming", "task": task}
        task = self.tasks.transition(task_id, "ready", "human confirmation received", confirmed=True)
        status, task = self._execute_language_task(task, source, target_robot_id)
        return status, {"ok": status < 400, "task": task, "execution": task.get("execution", {})}

    def cancel_task(self, task_id: str, source: str, robot_id: str = "robot_01") -> tuple[int, dict[str, Any]]:
        task = self.tasks.get(task_id)
        if task is None:
            return HTTPStatus.NOT_FOUND, {"ok": False, "error": "task not found"}
        if task["state"] == "executing":
            target_robot_id = str(task.get("robot_id") or robot_id)
            if target_robot_id != robot_id:
                return HTTPStatus.CONFLICT, {"ok": False, "error": f"task belongs to {target_robot_id}; select that robot before cancelling", "task": task}
            self.forward_action("/api/navigation/cmd", {"command": "cancel", "task_id": task_id}, source, robot_id=target_robot_id)
        try:
            task = self.tasks.transition(task_id, "cancelled", "operator cancelled task", execution={"executed": False, "reason": "cancelled"})
        except ValueError as exc:
            return HTTPStatus.CONFLICT, {"ok": False, "error": str(exc), "task": task}
        return HTTPStatus.OK, {"ok": True, "task": task}

    def grasp_cup_dry_run(self, request: dict[str, Any] | None = None) -> dict[str, Any]:
        request = request or {}
        ai_cfg = self.cfg.get("ai", {})
        service_url = str(
            request.get("service_url")
            or ai_cfg.get("grasp_cup_url")
            or os.environ.get("GINGER_GRASP_CUP_URL")
            or "http://127.0.0.1:18087"
        ).rstrip("/")
        if not bool(request.get("local_capture", False)):
            try:
                payload = post_json(service_url + "/api/grasp_cup/dry_run", request, timeout=float(request.get("timeout_s", 25.0)))
                data = payload.get("data", payload) if isinstance(payload, dict) else payload
                if isinstance(data, dict):
                    data.setdefault("service_url", service_url)
                    return data
            except Exception as exc:
                if bool(request.get("service_only", False)):
                    raise
                service_error = f"{type(exc).__name__}: {exc}"
            else:
                service_error = None
        else:
            service_error = None
        vision_url = str(ai_cfg.get("vision_url", "") or "").rstrip("/")
        if not vision_url:
            raise RuntimeError("vision_url is not configured")
        robot_host = str(request.get("robot_host") or robot_host_from_cfg(self.cfg, self.transport.active()))
        confidence = max(0.10, min(0.60, float(request.get("confidence", ai_cfg.get("vision_confidence", 0.18)))))
        image, meta = capture_robot_rgb_frame(robot_host, timeout_s=float(request.get("capture_timeout_s", 12.0)))
        status, raw, _, service_ms = http_request(
            vision_url + "/api/detect?" + urlencode({"confidence": f"{confidence:.3f}", "enhance": "off"}),
            method="POST",
            body=image,
            content_type="image/jpeg",
            timeout=float(ai_cfg.get("vision_timeout_s", 3.0)) + 8.0,
        )
        result = json.loads(raw.decode("utf-8", errors="replace"))
        if status != 200 or not result.get("ok"):
            raise RuntimeError(result.get("detail") or result.get("error") or f"vision HTTP {status}")
        detections = result.get("detections", result.get("objects", []))
        cups = []
        for item in detections if isinstance(detections, list) else []:
            if not isinstance(item, dict):
                continue
            label = str(item.get("class_en") or item.get("label") or "")
            label_zh = str(item.get("class_zh") or item.get("label_zh") or "")
            if label == "cup" or label_zh in {"水杯", "杯子"}:
                cups.append(item)
        cups.sort(key=lambda item: float(item.get("confidence", 0.0)), reverse=True)
        best = cups[0] if cups else None
        plan: dict[str, Any] = {
            "dry_run": True,
            "real_motion_sent": False,
            "real_execution_enabled": False,
            "robot_host": robot_host,
            "camera": {
                "topic": meta.get("rgb_topic", "/camera/rgb/image_raw"),
                "frame_id": meta.get("rgb_frame"),
                "shape": meta.get("rgb_shape"),
                "K": meta.get("K"),
            },
            "vision": {
                "service_ms": round(service_ms, 1),
                "confidence_threshold": confidence,
                "count": len(detections) if isinstance(detections, list) else 0,
            },
            "detected": bool(best),
            "target": None,
            "next_required": "depth_or_table_height_calibration",
        }
        if service_error:
            plan["service_fallback_error"] = service_error
        if best:
            box = best.get("bbox") or best.get("box") or []
            center = None
            if isinstance(box, list) and len(box) >= 4:
                center = [
                    round((float(box[0]) + float(box[2])) / 2.0, 1),
                    round((float(box[1]) + float(box[3])) / 2.0, 1),
                ]
            plan["target"] = {
                "label": best.get("label", "cup"),
                "label_zh": best.get("label_zh", "水杯"),
                "confidence": best.get("confidence"),
                "bbox": box,
                "pixel_center": center,
            }
            plan["reply"] = "我看到了杯子，但现在只完成检测和定位干跑，还没有执行抓取动作。"
        else:
            plan["reply"] = "没有看到杯子。"
        return plan

    def conversation_text(
        self, text: str, execute: bool, source: str, confirmed: bool = False, robot_id: str = "robot_01"
    ) -> tuple[int, dict[str, Any]]:
        text = simplify_chinese_text(text).strip()
        route = route_language_intent(text)
        if route.get("route") == "perception" and route.get("subtype") == "cup":
            plan = self.grasp_cup_dry_run({"source": source, "intent": "detect_cup"})
            detected = bool(plan.get("detected"))
            reply = plan.get("reply")
            if not reply:
                reply = "我看到了杯子。" if detected else "没有看到杯子。"
            return HTTPStatus.OK, {
                "ok": True,
                "type": "perception",
                "confidence": float((plan.get("target") or {}).get("confidence") or plan.get("confidence") or 0.0),
                "command_id": "detect_cup",
                "reply": reply,
                "requires_confirm": False,
                "requires_unlock": False,
                "task_id": None,
                "task": None,
                "route": route,
                "data": plan,
            }
        if route.get("route") == "command" and route.get("subtype") == "grasp_cup":
            plan = self.grasp_cup_dry_run({"source": source, "intent": "grasp_cup", "execute_requested": bool(execute)})
            detected = bool(plan.get("detected"))
            if detected:
                reply = plan.get("reply", "我看到了杯子，但现在只完成检测和定位干跑，还没有执行抓取动作。")
                if execute:
                    reply = reply.rstrip("。") + "。当前真实抓取还需要等待硬件使能、控制桥恢复和现场确认。"
            else:
                reply = "没有看到杯子，所以不会执行抓取。"
            return HTTPStatus.OK, {
                "ok": True,
                "type": "grasp_cup_dry_run",
                "confidence": float((plan.get("target") or {}).get("confidence") or plan.get("confidence") or 0.0),
                "command_id": "grasp_cup",
                "reply": reply,
                "requires_confirm": bool(execute),
                "requires_unlock": bool(execute),
                "task_id": None,
                "task": None,
                "route": route,
                "data": plan,
            }
        if route.get("route") == "vision":
            result = vlm_speak_answer(text)
            result["route"] = route
            return HTTPStatus.OK, result
        force_command = route.get("route") == "command" or any(m in text for m in ["点头", "摇头", "招手", "挥手", "握手", "前进", "后退", "停止", "过来", "拿", "导航", "巡航", "建图", "拍照", "打招呼", "挥手打招呼", "跟我打个招呼", "去厨房", "去客厅", "去卧室", "去门口", "去那里", "去这边", "去那边", "去充电", "导航到", "走到", "移动到"])
        if not force_command and self._is_pure_greeting(text):
            return HTTPStatus.OK, {
                "ok": True,
                "type": "chat",
                "confidence": 0.0,
                "command_id": None,
                "reply": self.chat_text(text, source),
                "requires_confirm": False,
                "requires_unlock": False,
                "task_id": None,
                "task": None,
                "route": route,
            }
        parsed = self.commands.parse(text)
        if parsed.get("accepted"):
            status, result = self.submit_task(text, execute, source, confirmed=confirmed, robot_id=robot_id)
            task = result.get("task", {}) or {}
            state = task.get("state")
            cmd = parsed.get("command", {}) or {}
            cid = cmd.get("command_id")
            intent = cmd.get("intent") or cid
            requires_confirm = bool(cmd.get("requires_confirm"))
            requires_unlock = bool(cmd.get("requires_unlock"))
            if state == "awaiting_confirmation":
                reply = "我识别到你要执行：" + str(intent) + "。需要你确认后执行。"
            elif result.get("ok") is False and state == "rejected":
                reply = task.get("reason") or result.get("error") or "指令被拒绝。"
            else:
                reply = "我识别到这是动作指令：" + str(intent) + "。"
            return status, {
                **result,
                "type": "command",
                "confidence": round(float(parsed.get("confidence", 0.0)), 3),
                "command_id": cid,
                "reply": reply,
                "requires_confirm": requires_confirm,
                "requires_unlock": requires_unlock,
                "task_id": task.get("task_id"),
                "task": task,
                "route": route,
            }
        if force_command:
            status, result = self.submit_task(text, execute, source, confirmed=confirmed, robot_id=robot_id)
            task = result.get("task", {}) or {}
            return status, {
                **result,
                "type": "command",
                "confidence": 0.0,
                "command_id": None,
                "reply": task.get("reason") or "未匹配到具体动作指令。",
                "requires_confirm": False,
                "requires_unlock": False,
                "task_id": task.get("task_id"),
                "task": task,
                "route": route,
            }
        fuzzy_markers = ["动一下", "做个动作", "做一个动作", "过去", "拿一下", "帮我弄一下", "帮个忙", "做点什么", "动一动", "来个动作"]
        if any(m in text for m in fuzzy_markers):
            return HTTPStatus.OK, {
                "ok": True,
                "type": "clarify",
                "confidence": 0.0,
                "command_id": None,
                "reply": "你想让我执行哪个动作？比如点头、招手、握手。",
                "requires_confirm": False,
                "requires_unlock": False,
                "task_id": None,
                "task": None,
                "route": route,
            }
        return HTTPStatus.OK, {
            "ok": True,
            "type": "chat",
            "confidence": 0.0,
            "command_id": None,
            "reply": self.chat_text(text, source),
            "requires_confirm": False,
            "requires_unlock": False,
            "task_id": None,
            "task": None,
            "route": route,
        }

    def chat_text(self, text: str, source: str) -> str:
        fallback = "我在呢。这个先当作聊天处理，没有执行机器人动作。"
        ai = self.cfg.get("ai", {})
        if not ai.get("chat_enabled", False):
            return fallback
        url = str(ai.get("chat_url", "") or "").rstrip("/")
        if not url:
            return fallback
        try:
            payload = post_json(url + "/v1/chat/completions", {
                "model": ai.get("chat_model", "qwen2.5-3b-instruct"),
                "messages": [
                    {"role": "system", "content": "你是Ginger机器人上的中文对话助手，请用中文简短自然地回答。你只能聊天，不能执行机器人动作；动作指令会由专门的指令系统处理。"},
                    {"role": "user", "content": text},
                ],
                "max_tokens": 160,
            }, timeout=float(ai.get("chat_timeout_s", 30)))
            choices = payload.get("choices") or []
            reply = str((choices[0].get("message") or {}).get("content", "")).strip() if choices else ""
            return reply or fallback
        except Exception as exc:
            print(f"chat_llm_fallback text={text!r} source={source!r} error={exc!r}", flush=True)
            return fallback

    def _is_pure_greeting(self, text: str) -> bool:
        greetings = {"你好", "您好", "嗨", "哈喽", "hello", "hi", "早上好", "下午好", "晚上好", "你在吗"}
        cleaned = re.sub(r"[\s\.,!?;:，。！？、；：()（）\"'…\-_~“”‘’]+", "", text, flags=re.UNICODE).lower()
        return cleaned in greetings

    def ai_request(self, text: str, execute: bool, source: str, confirmed: bool = False) -> tuple[int, dict[str, Any]]:
        return self.submit_task(text, execute, source, confirmed=confirmed)

class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "GingerDGX/2.0"

    @property
    def runtime(self) -> DashboardServer:
        return self.server  # type: ignore[return-value]

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"{self.client_address[0]} {fmt % args}")

    def send_bytes(self, status: int, payload: bytes, content_type: str, cache: str = "no-store") -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, status: int, value: Any) -> None:
        self.send_bytes(status, json_bytes(value), "application/json; charset=utf-8")

    def read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > MAX_BODY_BYTES:
            raise ValueError("request body too large")
        return self.rfile.read(length) if length else b""

    def read_json(self) -> dict[str, Any]:
        raw = self.read_body()
        value = json.loads(raw.decode("utf-8")) if raw else {}
        if not isinstance(value, dict):
            raise ValueError("JSON object required")
        return value

    def request_robot_id(self) -> str:
        robot_id = self.headers.get("X-Ginger-Robot-Id", "robot_01").strip() or "robot_01"
        return "robot_01" if robot_id == "ginger_01" else robot_id

    def request_identity_reason(self, robot_id: str) -> str | None:
        robot = self.runtime.fleet_robot(robot_id)
        rt = self.runtime.safety_for(robot_id)
        if not robot:
            return "unknown robot_id"
        if not robot.get("enabled"):
            return "robot is not commissioned (disabled) — 用 POST /api/fleet/{id}/commission 启用"
        bridge = self.runtime.store.get(rt.bridge_key)
        identity = bridge.get("identity_match")
        hardware = self.runtime.hardware_identity_for(robot)
        if not identity_gate_passed(hardware):
            return (
                f"hardware identity {hardware.get('hardware_identity')}："
                f"observed '{hardware.get('neighbor_mac') or 'unknown'}', "
                f"expected '{hardware.get('expected_mac') or 'not configured'}'"
            )
        if bridge.get("ok") is False:
            return f"机器人状态桥离线（{bridge.get('error', '无心跳')}）"
        if identity is False:
            return f"identity mismatch：机端自报 '{bridge.get('reported_robot_id')}'，期望 '{robot_id}'"
        return None

    def serve_file(self, root: Path, relative: str, cache: str = "public, max-age=300") -> None:
        relative = unquote(relative)
        path = (root / relative).resolve()
        if root.resolve() not in path.parents and path != root.resolve():
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".mjs":
            content_type = "application/javascript"
        if content_type.startswith("text/") or "javascript" in content_type or "json" in content_type:
            content_type += "; charset=utf-8"
        self.send_bytes(HTTPStatus.OK, path.read_bytes(), content_type, cache)

    def serve_original(self, relative: str) -> None:
        mapping = {"": "index.html", "index.html": "index.html", "static/app.js": "app.js", "static/styles.css": "styles.css"}
        source = mapping.get(relative)
        if not source:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        path = ORIGINAL_ROOT / source
        content_type = "text/html; charset=utf-8" if source.endswith(".html") else "application/javascript; charset=utf-8" if source.endswith(".js") else "text/css; charset=utf-8"
        payload = rewrite_original(path.read_bytes(), content_type)
        self.send_bytes(HTTPStatus.OK, payload, content_type, "no-store" if source.endswith(".html") else "public, max-age=300")

    def proxy_robot_get(self, robot_path: str) -> None:
        if not robot_path.startswith("/api/"):
            self.send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "invalid robot API path"})
            return
        try:
            status, payload, content_type, _, _ = self.runtime.transport.request(
                robot_path + (("?" + self.path.split("?", 1)[1]) if "?" in self.path else ""),
                timeout=float(self.runtime.cfg["robot"].get("read_timeout_s", 15)),
                accept=self.headers.get("Accept", "*/*"),
            )
            self.send_bytes(status, rewrite_original(payload, content_type), content_type)
        except Exception as exc:
            self.send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})

    def stream_camera(self, camera_id: str) -> None:
        if camera_id not in self.runtime.camera.camera_ids():
            self.send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "unknown camera"})
            return
        sequence, payload = self.runtime.camera.wait_frame(camera_id, -1, timeout=5)
        if payload is None:
            self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "camera frame unavailable"})
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        last_sequence = -1
        try:
            while True:
                sequence, payload = self.runtime.camera.wait_frame(camera_id, last_sequence, timeout=2)
                if payload is None or sequence <= last_sequence:
                    continue
                last_sequence = sequence
                header = (
                    f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(payload)}\r\n"
                    f"X-Frame-Sequence: {sequence}\r\n\r\n"
                ).encode("ascii")
                self.wfile.write(header)
                self.wfile.write(payload)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            self.serve_file(WEB_ROOT, "index.html", "no-store")
            return
        if path.startswith("/static/"):
            self.serve_file(WEB_ROOT, path[len("/static/"):])
            return
        if path in ("/original", "/original/"):
            self.serve_original("")
            return
        if path.startswith("/original/"):
            self.serve_original(path[len("/original/"):])
            return
        if path.startswith("/robot-api/"):
            self.proxy_robot_get("/api/" + path[len("/robot-api/"):])
            return
        if path == "/api/health":
            bridge = self.runtime.store.get("bridge")
            self.send_json(HTTPStatus.OK, {
                "ok": True,
                "mode": "safety_gated_control",
                "runtime": self.runtime.safety.status(),
                "bridge_online": bool(bridge.get("ok")),
                "active_robot": self.runtime.transport.active(),
                "time": utc_now(),
            })
            return
        if path == "/api/auth/session":
            token = self.headers.get("X-Ginger-Session", "")
            self.send_json(HTTPStatus.OK, {"ok": True, "session": self.runtime.auth.get(token)})
            return
        if path == "/api/snapshot":
            self.send_json(HTTPStatus.OK, self.runtime.snapshot())
            return
        if path == "/api/lidar/diagnostics":
            _, values = self.runtime.store.snapshot()
            self.send_json(HTTPStatus.OK, {"ok": True, "data": lidar_diagnostics_from_values(values, self.runtime.cfg)})
            return
        if path == "/api/lidar/pointcloud":
            _, values = self.runtime.store.snapshot()
            bridge = values.get("bridge", {})
            data = bridge.get("data", {}) if isinstance(bridge, dict) else {}
            scan = data.get("scan", {}) if isinstance(data, dict) else {}
            points = scan.get("points_xy", []) if isinstance(scan, dict) else []
            diagnostics = lidar_diagnostics_from_values(values, self.runtime.cfg)
            self.send_json(HTTPStatus.OK, {"ok": bool(diagnostics.get("ok")), "data": {
                "frame_id": scan.get("frame_id"), "source_topic": scan.get("source_topic"),
                "age_s": scan.get("age_s"), "points_count": scan.get("points_count", len(points)),
                "points": points, "coordinate_frame": "laser",
                "source_kind": diagnostics.get("source_kind"),
                "verified": diagnostics.get("verified", False),
                "trusted": diagnostics.get("ok", False),
                "navigation_allowed": diagnostics.get("navigation_allowed", False),
                "reason": diagnostics.get("reason"),
            }})
            return
        if path == "/api/vision/objects":
            _, values = self.runtime.store.snapshot()
            self.send_json(HTTPStatus.OK, {"ok": True, "items": perception_objects_from_values(values, self.runtime.cfg)})
            return
        if path == "/api/school/integration":
            self.send_json(HTTPStatus.OK, {"ok": True, "data": school_integration_status(self.runtime.cfg)})
            return
        if path == "/api/events":
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            last_revision = -1
            try:
                while True:
                    snapshot = self.runtime.snapshot()
                    if snapshot["revision"] != last_revision:
                        self.wfile.write(b"event: snapshot\ndata: " + json_bytes(snapshot) + b"\n\n")
                        self.wfile.flush()
                        last_revision = snapshot["revision"]
                    time.sleep(0.25)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return
        if path == "/api/runtime/audit":
            self.send_json(HTTPStatus.OK, {"ok": True, "items": list(self.runtime.safety.audit)})
            return
        if path == "/api/commands":
            items = self.runtime.commands.list()
            self.send_json(HTTPStatus.OK, {"ok": True, "count": len(items), "items": items})
            return
        if path == "/api/edge/models":
            try:
                manifest = json.loads(JETSON_EDGE_MANIFEST.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": str(exc)})
                return
            self.send_json(HTTPStatus.OK, {
                "ok": True,
                "device_id": manifest.get("device_id"),
                "jetson_ip": manifest.get("jetson_ip"),
                "edge_budget": manifest.get("edge_budget"),
                "voice": manifest.get("voice"),
                "vlm": manifest.get("vlm"),
                "navigation": manifest.get("navigation"),
                "deployment_evidence": "not_verified_until_ssh_inventory",
            })
            return
        if path == "/api/vision/config":
            self.send_json(HTTPStatus.OK, {"ok": True, "data": self.runtime.vision.settings()})
            return
        if path == "/api/fleet":
            self.send_json(HTTPStatus.OK, {"ok": True, "items": self.runtime.fleet_status()})
            return
        match = re.fullmatch(r"/api/fleet/(robot_\d{2})/snapshot", path)
        if match:
            try:
                self.send_json(HTTPStatus.OK, self.runtime.fleet_snapshot(match.group(1)))
            except Exception as exc:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "robot_id": match.group(1), "error": str(exc)})
            return
        match = re.fullmatch(r"/api/fleet/(robot_\d{2})/lidar", path)
        if match:
            try:
                self.send_json(HTTPStatus.OK, self.runtime.fleet_lidar(match.group(1)))
            except Exception as exc:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "robot_id": match.group(1), "error": str(exc)})
            return
        match = re.fullmatch(r"/api/fleet/(robot_\d{2})/map\.png", path)
        if match:
            try:
                status, payload, content_type = self.runtime.fleet_map(match.group(1))
                self.send_bytes(status, payload, content_type, "no-store")
            except Exception as exc:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "robot_id": match.group(1), "error": str(exc)})
            return
        match = re.fullmatch(r"/api/fleet/(robot_\d{2})/camera/(front|sence|back|rgb|depth|ir)\.jpg", path)
        if match:
            try:
                status, payload, content_type, sequence = self.runtime.fleet_camera(match.group(1), match.group(2))
                if status == 200:
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", content_type or "image/jpeg")
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Frame-Sequence", str(sequence))
                    self.end_headers()
                    self.wfile.write(payload)
                else:
                    self.send_json(status, {"ok": False, "robot_id": match.group(1), "camera_id": match.group(2), "error": f"upstream HTTP {status}"})
            except Exception as exc:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "robot_id": match.group(1), "error": str(exc)})
            return
        if path == "/api/course/ideas":
            self.send_json(HTTPStatus.OK, {"ok": True, "items": self.runtime.course_ideas()})
            return
        if path == "/api/tasks":
            limit = int(parse_qs(parsed.query).get("limit", ["100"])[0])
            self.send_json(HTTPStatus.OK, {"ok": True, "items": self.runtime.tasks.list(limit)})
            return
        if path.startswith("/api/tasks/"):
            task_id = path[len("/api/tasks/"):]
            if not re.fullmatch(r"task_[a-f0-9]{16}", task_id):
                self.send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid task id"})
                return
            task = self.runtime.tasks.get(task_id)
            self.send_json(HTTPStatus.OK if task else HTTPStatus.NOT_FOUND, {"ok": bool(task), "task": task, **({} if task else {"error": "task not found"})})
            return
        if path == "/api/media":
            self.send_json(HTTPStatus.OK, {
                "ok": True,
                "recording": self.runtime.media.status(),
                "items": self.runtime.media.list_files(),
            })
            return
        if path == "/api/media/file":
            try:
                relative = parse_qs(parsed.query).get("path", [""])[0]
                target = self.runtime.media.resolve_download(relative)
                content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                self.send_bytes(HTTPStatus.OK, target.read_bytes(), content_type, "private, max-age=3600")
            except Exception as exc:
                self.send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": str(exc)})
            return
        if path.startswith("/api/camera/") and path.endswith(".mjpg"):
            camera_id = path[len("/api/camera/"):-5]
            self.stream_camera(camera_id)
            return
        if path.startswith("/api/camera/") and path.endswith(".jpg"):
            camera_id = path[len("/api/camera/"):-4]
            sequence, payload = self.runtime.camera.frame(camera_id)
            if payload is None:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "camera frame unavailable"})
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Sequence", str(sequence))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/map.png":
            try:
                source = self.runtime.bridge.active_url
                if source:
                    status, payload, content_type, _ = http_request(source + "/api/map.png", timeout=2, accept="image/png")
                    if status != 200:
                        raise RuntimeError(f"state bridge map HTTP {status}")
                else:
                    status, payload, content_type, _, _ = self.runtime.transport.request("/api/map/bitmap.png", timeout=12, accept="image/png")
                    if status != 200:
                        raise RuntimeError(f"robot map HTTP {status}")
                self.runtime.map_cache = (time.time(), payload)
                self.send_bytes(HTTPStatus.OK, payload, content_type)
            except Exception as exc:
                if self.runtime.map_cache:
                    self.send_bytes(HTTPStatus.OK, self.runtime.map_cache[1], "image/png")
                else:
                    self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": str(exc)})
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/auth/login":
                request = self.read_json()
                session = self.runtime.auth.login(str(request.get("role", "student")), str(request.get("display_name", "")))
                self.runtime.safety.record("role_login", {"role": session["role"], "display_name": session["display_name"], "client": self.client_address[0]})
                self.send_json(HTTPStatus.OK, {"ok": True, "session": session, "note": "Role context controls teaching views; robot motion still requires the safety gate."})
                return
            if path == "/api/auth/logout":
                self.runtime.auth.logout(self.headers.get("X-Ginger-Session", ""))
                self.send_json(HTTPStatus.OK, {"ok": True})
                return
            if path == "/api/runtime/arm":
                robot_id = self.request_robot_id()
                rt = self.runtime.safety_for(robot_id)
                identity_error = self.request_identity_reason(robot_id)
                if identity_error:
                    rt.record("runtime_arm_blocked", {"robot_id": robot_id, "client": self.client_address[0], "reason": identity_error})
                    self.send_json(HTTPStatus.LOCKED, {"ok": False, "message": identity_error, "runtime": rt.status(), "robot_id": robot_id})
                    return
                ok, message, status = rt.arm(self.read_json(), self.client_address[0])
                self.send_json(HTTPStatus.OK if ok else HTTPStatus.LOCKED, {"ok": ok, "message": message, "runtime": status})
                return
            if path == "/api/runtime/disarm":
                robot_id = self.request_robot_id()
                rt = self.runtime.safety_for(robot_id)
                request = self.read_json()
                status = rt.disarm(str(request.get("reason", "operator request")), self.client_address[0])
                self.send_json(HTTPStatus.OK, {"ok": True, "runtime": status})
                return
            if path == "/api/navigation/plan":
                robot_id = self.request_robot_id()
                rt = self.runtime.safety_for(robot_id)
                request = self.read_json()
                if rt.bridge_key == "bridge":
                    result = self.runtime.planner.plan(request)
                else:
                    result = self.runtime.planner.plan(request, bridge_key=rt.bridge_key)
                result["robot_id"] = robot_id
                self.send_json(HTTPStatus.OK, {"ok": True, "data": result})
                return
            if path == "/api/vision/config":
                result = self.runtime.vision.configure(self.read_json())
                self.runtime.safety.record("vision_config_changed", {"client": self.client_address[0], **result})
                self.send_json(HTTPStatus.OK, {"ok": True, "data": result})
                return
            if path == "/api/task/grasp_cup":
                request = self.read_json()
                if bool(request.get("execute", False)) and not bool(request.get("dry_run", True)):
                    self.send_json(HTTPStatus.LOCKED, {
                        "ok": False,
                        "error": "real cup grasp execution is not enabled; run dry_run first",
                    })
                    return
                result = self.runtime.grasp_cup_dry_run(request)
                self.send_json(HTTPStatus.OK, {"ok": True, "data": result, "reply": result.get("reply")})
                return
            if path == "/api/tasks/submit":
                request = self.read_json()
                text = str(request.get("text", "")).strip()
                if not text:
                    raise ValueError("text is required")
                status, result = self.runtime.submit_task(
                    text, bool(request.get("execute", False)), str(request.get("source", "web")), False,
                    robot_id=self.request_robot_id(),
                )
                self.send_json(status, result)
                return
            if path == "/api/course/ideas":
                result = self.runtime.save_course_idea(self.read_json(), self.client_address[0])
                self.send_json(HTTPStatus.CREATED, {"ok": True, "data": result})
                return
            if path.startswith("/api/tasks/"):
                parts = path.strip("/").split("/")
                if len(parts) != 4 or not re.fullmatch(r"task_[a-f0-9]{16}", parts[2]):
                    self.send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid task operation"})
                    return
                request = self.read_json()
                robot_id = self.request_robot_id()
                if parts[3] == "confirm":
                    status, result = self.runtime.confirm_task(parts[2], request, self.client_address[0], robot_id=robot_id)
                elif parts[3] == "cancel":
                    status, result = self.runtime.cancel_task(parts[2], self.client_address[0], robot_id=robot_id)
                else:
                    status, result = HTTPStatus.NOT_FOUND, {"ok": False, "error": "unknown task operation"}
                self.send_json(status, result)
                return
            if path.startswith("/robot-api/"):
                robot_id = self.request_robot_id()
                # 多机 commissioning 门：已知 robot → 已启用 → 状态桥身份 + DGX 邻居表 MAC 均匹配。
                rt = self.runtime.safety_for(robot_id)
                reason = self.request_identity_reason(robot_id)
                if reason:
                    rt.record("fleet_action_blocked", {"robot_id": robot_id, "path": path, "reason": reason})
                    self.send_json(HTTPStatus.LOCKED, {"ok": False, "robot_id": robot_id, "error": reason})
                    return
                robot_path = "/api/" + path[len("/robot-api/"):]
                request = self.read_json()
                status, result = self.runtime.forward_action(
                    robot_path, request,
                    "original-v32" if self.headers.get("Referer", "").find("/original/") >= 0 else "dashboard",
                    robot_id=robot_id,
                )
                self.send_json(status, result)
                return
            # 多机：热启用/停用某台 robot（写回 robots.yaml）
            m = re.fullmatch(r"/api/fleet/(robot_\d{2})/commission", path)
            if m:
                robot_id = m.group(1)
                request = self.read_json()
                enabled = bool(request.get("enabled", True))
                try:
                    result = self.runtime.commission_robot(robot_id, enabled)
                    self.send_json(HTTPStatus.OK, {"ok": True, **result})
                except ValueError as exc:
                    self.send_json(HTTPStatus.NOT_FOUND, {"ok": False, "robot_id": robot_id, "error": str(exc)})
                return
            if path == "/api/ai/route":
                request = self.read_json()
                text = str(request.get("text", "")).strip()
                if not text:
                    raise ValueError("text is required")
                self.send_json(HTTPStatus.OK, {"ok": True, "text": text, "route": route_language_intent(text)})
                return
            if path == "/api/ai/text":
                request = self.read_json()
                text = str(request.get("text", "")).strip()
                if not text:
                    raise ValueError("text is required")
                confirmed = request.get("confirmation") == "确认执行任务"
                robot_id = self.request_robot_id()
                status, result = self.runtime.conversation_text(
                    text, bool(request.get("execute", False)), str(request.get("source", "text")), confirmed,
                    robot_id=robot_id,
                )
                route = result.get("route", {}) if isinstance(result, dict) else {}
                self.runtime.safety_for(robot_id).record(
                    "vlm_response" if route.get("route") == "vision" else "conversation_text",
                    {"robot_id": robot_id, "source": str(request.get("source", "text")),
                     "status": int(status), "execute": bool(request.get("execute", False)),
                     "text_length": len(text), "route": route.get("route", result.get("type") if isinstance(result, dict) else None)},
                )
                self.send_json(status, result)
                return
            if path == "/api/conversation/text":
                request = self.read_json()
                text = simplify_chinese_text(str(request.get("text", ""))).strip()
                if not text:
                    raise ValueError("text is required")
                confirmed = request.get("confirmation") == "确认执行任务"
                robot_id = self.request_robot_id()
                status, result = self.runtime.conversation_text(
                    text, bool(request.get("execute", False)), str(request.get("source", "conversation")), confirmed,
                    robot_id=robot_id,
                )
                route = result.get("route", {}) if isinstance(result, dict) else {}
                self.runtime.safety_for(robot_id).record(
                    "vlm_response" if route.get("route") == "vision" else "conversation_text",
                    {"robot_id": robot_id, "source": str(request.get("source", "conversation")),
                     "status": int(status), "execute": bool(request.get("execute", False)),
                     "text_length": len(text), "route": route.get("route", result.get("type") if isinstance(result, dict) else None)},
                )
                self.send_json(status, result)
                return
            if path == "/api/ai/voice":
                body = self.read_body()
                filename, mime, audio = multipart_file(self.headers.get("Content-Type", ""), body, "audio")
                execute = self.headers.get("X-Ginger-Execute", "false").lower() == "true"
                saved = self.runtime.media.save_audio(filename, audio, mime)
                ai_cfg = self.runtime.cfg.get("ai", {})
                transcription_engine = str(ai_cfg.get("transcription_engine", "sensevoice")).lower()
                sensevoice_url = ai_cfg.get("sensevoice_url")
                whisper_url = ai_cfg.get("whisper_url")
                prefer_sensevoice = (
                    transcription_engine == "sensevoice"
                    or (sensevoice_url and transcription_engine != "whisper")
                )
                if prefer_sensevoice:
                    primary_url, primary_fn, primary_name = sensevoice_url, sensevoice_transcribe, "sensevoice"
                    fallback_url, fallback_fn, fallback_name = whisper_url, gradio_transcribe, "whisper"
                else:
                    primary_url, primary_fn, primary_name = whisper_url, gradio_transcribe, "whisper"
                    fallback_url, fallback_fn, fallback_name = sensevoice_url, sensevoice_transcribe, "sensevoice"
                text = None
                used_engine = None
                used_fallback = False
                robot_id = self.request_robot_id()
                try:
                    if not primary_url:
                        raise RuntimeError("no primary transcription url configured")
                    text = primary_fn(primary_url, filename, mime, audio)
                    used_engine = primary_name
                except Exception as primary_error:
                    if fallback_url and fallback_url != primary_url:
                        try:
                            text = fallback_fn(fallback_url, filename, mime, audio)
                            used_engine = fallback_name
                            used_fallback = True
                        except Exception as fallback_error:
                            self.runtime.safety_for(robot_id).record(
                                "speech_transcription_failed",
                                {"robot_id": robot_id, "filename": Path(filename).name,
                                 "bytes": len(audio), "primary_engine": primary_name,
                                 "fallback_engine": fallback_name,
                                 "primary_error": repr(primary_error), "fallback_error": repr(fallback_error)},
                            )
                            raise
                    else:
                        self.runtime.safety_for(robot_id).record(
                            "speech_transcription_failed",
                            {"robot_id": robot_id, "filename": Path(filename).name,
                             "bytes": len(audio), "primary_engine": primary_name,
                             "primary_error": repr(primary_error)},
                        )
                        raise
                status, result = self.runtime.conversation_text(text, execute, "voice", robot_id=robot_id)
                reply_text = result.get("reply") if isinstance(result, dict) else None
                if reply_text and result.get("type") != "vision":
                    try:
                        result["speak"] = speak_reply(str(reply_text))
                    except Exception as exc:
                        result["speak"] = {"ok": False, "error": repr(exc)}
                result["transcription"] = {
                    "text": text,
                    "engine": used_engine,
                    "fallback": used_fallback,
                    **saved,
                }
                route = result.get("route", {}) if isinstance(result, dict) else {}
                self.runtime.safety_for(robot_id).record(
                    "speech_transcription",
                    {"robot_id": robot_id, "filename": Path(filename).name, "bytes": len(audio),
                     "engine": used_engine, "fallback": used_fallback, "text_length": len(text or ""),
                     "execute": execute, "status": int(status),
                     "route": route.get("route", result.get("type") if isinstance(result, dict) else None)},
                )
                self.send_json(status, result)
                return
            if path == "/api/media/photo":
                request = self.read_json()
                result = self.runtime.media.capture_photo(str(request.get("camera_id", "front")))
                self.runtime.safety_for(self.request_robot_id()).record(
                    "camera_capture", {"robot_id": self.request_robot_id(), "camera_id": str(request.get("camera_id", "front")),
                                       "relative_path": result.get("relative_path"), "bytes": result.get("bytes")})
                self.send_json(HTTPStatus.OK, {"ok": True, "data": result})
                return
            if path == "/api/camera/select":
                request = self.read_json()
                result = self.runtime.camera.select(str(request.get("camera_id", "front")))
                self.runtime.safety_for(self.request_robot_id()).record(
                    "camera_selected", {"robot_id": self.request_robot_id(), "camera_id": str(request.get("camera_id", "front"))})
                self.send_json(HTTPStatus.OK, {"ok": True, "data": result})
                return
            if path == "/api/media/snapshot-all":
                request = self.read_json()
                camera_ids = request.get("camera_ids")
                if camera_ids is not None and not isinstance(camera_ids, list):
                    raise ValueError("camera_ids must be an array")
                result = self.runtime.media.capture_all(camera_ids)
                self.runtime.safety_for(self.request_robot_id()).record(
                    "camera_capture_all", {"robot_id": self.request_robot_id(), "camera_ids": camera_ids,
                                           "captured_count": len(result.get("items", []))})
                self.send_json(HTTPStatus.OK, {"ok": bool(result["items"]), "data": result})
                return
            if path == "/api/media/dataset/capture":
                request = self.read_json()
                camera_ids = request.get("camera_ids", ["front", "sence", "back", "rgb"])
                if not isinstance(camera_ids, list):
                    raise ValueError("camera_ids must be an array")
                bridge = self.runtime.store.get("bridge").get("data", {})
                vision = self.runtime.store.get("vision").get("items", {})
                context = {
                    "robot_id": str(request.get("robot_id", "robot01")),
                    "active_link": self.runtime.transport.active(),
                    "bridge_revision": bridge.get("revision"),
                    "odom": bridge.get("odom", {}),
                    "scan": {
                        key: bridge.get("scan", {}).get(key)
                        for key in ("age_s", "nearest_m", "frame_id")
                    },
                    "detections": {
                        camera_id: item.get("detections", [])
                        for camera_id, item in vision.items()
                        if camera_id in camera_ids
                    },
                    "safety_state": {
                        "runtime": self.runtime.safety.status(),
                        "scan_valid": bool(bridge.get("scan", {}).get("ok")),
                        "odom_valid": bool(bridge.get("odom", {}).get("ok")),
                        "nearest_m": bridge.get("scan", {}).get("nearest_m"),
                    },
                }
                result = self.runtime.media.capture_dataset(
                    str(request.get("session_id", "")), camera_ids, context
                )
                self.runtime.safety_for(self.request_robot_id()).record(
                    "dataset_capture", {"robot_id": self.request_robot_id(),
                                        "session_id": str(request.get("session_id", "")),
                                        "camera_ids": camera_ids, "image_count": len(result.get("images", []))})
                self.send_json(HTTPStatus.OK, {"ok": bool(result["images"]), "data": result})
                return
            if path == "/api/media/record/start":
                request = self.read_json()
                result = self.runtime.media.start_recording(str(request.get("camera_id", "front")))
                self.runtime.store.update("media", {"ok": True, "recording": result, "updated_at": utc_now()})
                self.runtime.safety_for(self.request_robot_id()).record(
                    "camera_record_start", {"robot_id": self.request_robot_id(),
                                            "camera_id": str(request.get("camera_id", "front"))})
                self.send_json(HTTPStatus.OK, {"ok": True, "data": result})
                return
            if path == "/api/media/record/stop":
                result = self.runtime.media.stop_recording()
                self.runtime.store.update("media", {"ok": True, "recording": result, "updated_at": utc_now()})
                self.runtime.safety_for(self.request_robot_id()).record(
                    "camera_record_stop", {"robot_id": self.request_robot_id(),
                                           "relative_path": result.get("relative_path"),
                                           "bytes": result.get("bytes")})
                self.send_json(HTTPStatus.OK, {"ok": True, "data": result})
                return
            self.send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})
        except (ValueError, json.JSONDecodeError) as exc:
            self.runtime.safety.record("api_request_failed", {"path": path, "status": int(HTTPStatus.BAD_REQUEST),
                                                               "error_type": type(exc).__name__, "error": str(exc)})
            self.send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self.runtime.safety.record("api_request_failed", {"path": path, "status": int(HTTPStatus.BAD_GATEWAY),
                                                               "error_type": type(exc).__name__, "error": str(exc)})
            self.send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


def main() -> int:
    parser = argparse.ArgumentParser(description="Ginger DGX integrated control gateway")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    cfg = load_config()
    host = args.host or cfg["server"].get("host", "0.0.0.0")
    port = args.port or int(cfg["server"].get("port", 8877))
    server = DashboardServer((host, port), cfg)
    server.start_workers()
    print(f"Ginger DGX control gateway: http://{host}:{port}")
    print("Motion is locked until on-site checks and fresh sensor gates pass.")
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.stop_workers()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
