#!/usr/bin/env python3
"""Persistent ROS1 state cache for the Ginger wired control link."""

import json
import glob
import grp
import math
import os
import pwd
import struct
import threading
import time
import zlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

import rospy
from nav_msgs.msg import OccupancyGrid, Odometry
from sensor_msgs.msg import JointState, LaserScan

try:
    from std_msgs.msg import Bool, Empty
except Exception:
    Bool = None
    Empty = None

try:
    from cloud_robot_msgs.msg import RobotStatus
except Exception:
    RobotStatus = None

try:
    from tf2_msgs.msg import TFMessage
except Exception:
    TFMessage = None

try:
    from ultrasonic_controller_msg.msg import ultrasonic_data
except Exception:
    ultrasonic_data = None


HOST = os.environ.get("GINGER_STATE_BRIDGE_HOST", "0.0.0.0")
PORT = int(os.environ.get("GINGER_STATE_BRIDGE_PORT", "8767"))
OBSTACLE_STOP_M = float(os.environ.get("GINGER_OBSTACLE_STOP_M", "0.60"))
HARD_STOP_M = float(os.environ.get("GINGER_HARD_STOP_M", "0.22"))
FAST_TTL_S = float(os.environ.get("GINGER_STATE_TTL_S", "0.8"))
ROBOT_STATUS_TTL_S = float(os.environ.get("GINGER_ROBOT_STATUS_TTL_S", "60.0"))
DIRECT_ESTOP_SOURCES = frozenset(("/EStop", "/ginger/estop"))
MAP_MIN_INTERVAL_S = float(os.environ.get("GINGER_MAP_MIN_INTERVAL_S", "2.0"))
TOPIC_REFRESH_S = float(os.environ.get("GINGER_TOPIC_REFRESH_S", "15.0"))
TOPIC_SUMMARY_TTL_S = float(os.environ.get("GINGER_TOPIC_SUMMARY_TTL_S", str(max(30.0, TOPIC_REFRESH_S * 2.0))))
ESTOP_SIGNAL_TOPICS = frozenset((
    "/EStop",
    "/ginger/estop",
    "/ginger/status_monitor/robot_status",
    "/ginger/resume",
    "/ginger/estop/resumed",
    "/ginger/ecu_buttons_controller/emergency",
))
SCAN_TOPICS = tuple(filter(None, (os.environ.get("GINGER_SCAN_TOPICS", "/scan,/rplidar/scan,/scan_filtered,/laser/scan,/lidar/scan").split(","))))
ODOM_TOPICS = tuple(filter(None, (os.environ.get("GINGER_ODOM_TOPICS", "/odom,/ginger/odom").split(","))))
MAP_TOPICS = tuple(filter(None, (os.environ.get("GINGER_MAP_TOPICS", "/codex_slam/map,/occ_map,/map").split(","))))
MAX_POINT_CLOUD_POINTS = max(256, int(os.environ.get("GINGER_MAX_POINT_CLOUD_POINTS", "4096")))


def wall_time():
    return time.time()


def _robot_status_from_anymsg(msg):
    """Decode cloud_robot_msgs/RobotStatus without its generated Python class."""
    raw = getattr(msg, "_buff", b"")
    if isinstance(raw, str):
        raw = raw.encode("latin1")
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 4:
        return None
    try:
        state = struct.unpack_from("<i", raw, 0)[0]
    except (struct.error, TypeError, ValueError):
        return None
    return type("RawRobotStatus", (), {"state": state})()


def norm_angle(angle):
    while angle > math.pi:
        angle -= 2.0 * math.pi
    while angle < -math.pi:
        angle += 2.0 * math.pi
    return angle


def local_lidar_diagnostics(topic_items, scan, use_sim_time=False):
    candidates = []
    paths = set()
    for pattern in ("/dev/ginger_rplidar", "/dev/serial/by-id/*", "/dev/ttyUSB*", "/dev/ttyACM*"):
        paths.update(glob.glob(pattern))
    for path in sorted(paths):
        try:
            resolved = os.path.realpath(path)
            stat = os.stat(resolved)
            candidates.append({
                "path": path,
                "resolved_path": resolved,
                "stable_rplidar_path": path == "/dev/ginger_rplidar",
                "owner": pwd.getpwuid(stat.st_uid).pw_name,
                "group": grp.getgrgid(stat.st_gid).gr_name,
                "readable": os.access(resolved, os.R_OK),
                "writable": os.access(resolved, os.W_OK),
            })
        except (KeyError, OSError):
            candidates.append({"path": path, "resolved_path": os.path.realpath(path), "error": "stat_failed"})
    groups = []
    for gid in os.getgroups():
        try:
            groups.append(grp.getgrgid(gid).gr_name)
        except KeyError:
            groups.append(str(gid))
    topic_names = [str(item.get("name", "")) for item in topic_items if isinstance(item, dict)]
    scan_topics = [name for name in SCAN_TOPICS if name in topic_names]
    stable_devices = [item for item in candidates if item.get("stable_rplidar_path")]
    serial_ready = any(item.get("readable") and item.get("writable") for item in stable_devices)
    scan_age_s = None
    if isinstance(scan, dict) and scan.get("received_at"):
        scan_age_s = max(0.0, wall_time() - float(scan["received_at"]))
    scan_topic_advertised = bool(scan_topics)
    scan_message_live = bool(
        isinstance(scan, dict)
        and scan.get("ok")
        and scan.get("source_topic") in scan_topics
        and scan_age_s is not None
        and scan_age_s <= FAST_TTL_S
    )
    if not candidates:
        permission_hint = "No USB serial device found; inspect lsusb, cable and kernel driver"
    elif not stable_devices:
        permission_hint = "Serial device exists but /dev/ginger_rplidar is missing; install the udev rule and replug USB"
    elif not serial_ready:
        permission_hint = "RPLIDAR device exists but is not read/write; add ginger to dialout and restart the service session"
    else:
        permission_hint = "Stable RPLIDAR device is readable and writable"
    return {
        "received_at": wall_time(),
        "ok": serial_ready and scan_message_live and not bool(use_sim_time),
        "process_user": pwd.getpwuid(os.getuid()).pw_name,
        "process_groups": groups,
        "dialout_member": "dialout" in groups,
        "serial_ready": serial_ready,
        "serial_candidates": candidates,
        "scan_topic_advertised": scan_topic_advertised,
        "scan_topic_live": scan_message_live,
        "scan_age_s": round(scan_age_s, 4) if scan_age_s is not None else None,
        "scan_topics": scan_topics,
        "use_sim_time": bool(use_sim_time),
        "permission_hint": permission_hint,
    }


class StateCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.revision = 0
        self.started_at = wall_time()
        self.joints = {"received_at": None, "values": {}}
        self.scan = {"received_at": None, "ok": False, "sectors": {}, "source_topic": None, "points_xy": [], "point_cloud": {"frame_id": None, "points": []}}
        self.odom = {"received_at": None, "ok": False}
        self.ultrasonic = {"received_at": None, "ok": False, "rear_min_m": None}
        self.map = {"received_at": None, "ok": False}
        self.map_pose = {"received_at": None, "ok": False}
        self.map_to_odom = {"received_at": None, "ok": False}
        self.navigation = {"frame_aligned": False}
        self.safety = {
            "received_at": None, "source": "derived:/scan+ultrasonic",
            "soft_estop": "unknown", "collision": "unknown", "battery": "unknown",
            "soft_estop_received_at": None, "soft_estop_source": "/EStop",
            "soft_estop_direct_received_at": None,
        }
        self.topics = {"received_at": None, "source": "ros_master", "items": []}
        self.use_sim_time = False
        self.map_png = None
        self.map_grid_zlib = None

    def _changed(self):
        self.revision += 1

    def update_joints(self, msg):
        values = {}
        for index, name in enumerate(msg.name):
            values[name] = {
                "position": float(msg.position[index]) if index < len(msg.position) else None,
                "velocity": float(msg.velocity[index]) if index < len(msg.velocity) else None,
                "effort": float(msg.effort[index]) if index < len(msg.effort) else None,
            }
        with self.lock:
            self.joints = {"received_at": wall_time(), "count": len(values), "values": values}
            self._changed()

    def update_scan(self, msg, source_topic="/scan"):
        buckets = {name: [] for name in ("front", "front_left", "front_right", "left", "right", "rear")}
        valid = []
        points = []
        points_xy = []
        for index, raw in enumerate(msg.ranges):
            if raw is None or math.isnan(raw) or math.isinf(raw):
                continue
            distance = float(raw)
            if distance < max(0.01, msg.range_min) or distance > msg.range_max:
                continue
            angle = norm_angle(msg.angle_min + index * msg.angle_increment)
            valid.append(distance)
            if index % 3 == 0:
                points.append([round(angle, 5), round(distance, 4)])
            if len(points_xy) < MAX_POINT_CLOUD_POINTS:
                points_xy.append({
                    "x": round(distance * math.cos(angle), 4),
                    "y": round(distance * math.sin(angle), 4),
                    "z": 0.0,
                    "range_m": round(distance, 4),
                    "angle_rad": round(angle, 5),
                })
            if abs(angle) <= math.radians(30):
                buckets["front"].append(distance)
            if math.radians(10) <= angle <= math.radians(45):
                buckets["front_left"].append(distance)
            if -math.radians(45) <= angle <= -math.radians(10):
                buckets["front_right"].append(distance)
            if math.radians(60) <= angle <= math.radians(120):
                buckets["left"].append(distance)
            if -math.radians(120) <= angle <= -math.radians(60):
                buckets["right"].append(distance)
            if abs(abs(angle) - math.pi) <= math.radians(30):
                buckets["rear"].append(distance)
        sectors = {name + "_min_m": (min(values) if values else None) for name, values in buckets.items()}
        nearest = min(valid) if valid else None
        with self.lock:
            rear_ultrasonic = self.ultrasonic.get("rear_min_m")
            rear_values = [value for value in (sectors.get("rear_min_m"), rear_ultrasonic) if value is not None]
            sectors["rear_ultrasonic_min_m"] = rear_ultrasonic
            sectors["rear_min_m"] = min(rear_values) if rear_values else None
            self.scan = {
                "received_at": wall_time(), "ok": True, "frame_id": msg.header.frame_id,
                "source_topic": str(source_topic), "stamp_s": float(msg.header.stamp.to_sec()) if msg.header.stamp else None,
                "range_min": float(msg.range_min), "range_max": float(msg.range_max),
                "angle_min": float(msg.angle_min), "angle_max": float(msg.angle_max),
                "valid_count": len(valid), "points_count": len(valid), "nearest_m": nearest, "sectors": sectors,
                "points": points,
                "points_xy": points_xy,
                "point_cloud": {"frame_id": str(msg.header.frame_id), "coordinate_frame": "laser", "points": points_xy},
                "obstacle_stop_m": OBSTACLE_STOP_M, "hard_stop_m": HARD_STOP_M,
                "clear_for_forward": sectors["front_min_m"] is not None and sectors["front_min_m"] >= OBSTACLE_STOP_M and (nearest is None or nearest >= HARD_STOP_M),
                "clear_for_backward": sectors["rear_min_m"] is not None and sectors["rear_min_m"] >= OBSTACLE_STOP_M and (nearest is None or nearest >= HARD_STOP_M),
                "clear_for_left": min([x for x in (sectors["left_min_m"], sectors["front_left_min_m"]) if x is not None] or [0]) >= OBSTACLE_STOP_M and (nearest is None or nearest >= HARD_STOP_M),
                "clear_for_right": min([x for x in (sectors["right_min_m"], sectors["front_right_min_m"]) if x is not None] or [0]) >= OBSTACLE_STOP_M and (nearest is None or nearest >= HARD_STOP_M),
                "clear_for_rotate": nearest is None or nearest >= HARD_STOP_M,
            }
            self.safety.update({
                "received_at": wall_time(), "nearest_m": nearest,
                "obstacle_stop": nearest is not None and nearest < OBSTACLE_STOP_M,
                "hard_stop": nearest is not None and nearest < HARD_STOP_M,
            })
            self._changed()

    def update_odom(self, msg):
        q = msg.pose.pose.orientation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        with self.lock:
            self.odom = {
                "received_at": wall_time(), "ok": True,
                "x": float(msg.pose.pose.position.x), "y": float(msg.pose.pose.position.y),
                "z": float(msg.pose.pose.position.z), "yaw_rad": yaw,
                "yaw_deg": math.degrees(yaw),
                "linear_x": float(msg.twist.twist.linear.x),
                "linear_y": float(msg.twist.twist.linear.y),
                "angular_z": float(msg.twist.twist.angular.z),
            }
            self._update_map_pose_locked()
            self._changed()

    def _update_map_pose_locked(self):
        transform = self.map_to_odom
        odom = self.odom
        if not transform.get("ok") or not odom.get("ok"):
            return
        cos_yaw = math.cos(transform["yaw_rad"])
        sin_yaw = math.sin(transform["yaw_rad"])
        x = transform["x"] + cos_yaw * odom["x"] - sin_yaw * odom["y"]
        y = transform["y"] + sin_yaw * odom["x"] + cos_yaw * odom["y"]
        yaw = norm_angle(transform["yaw_rad"] + odom["yaw_rad"])
        self.map_pose = {
            "received_at": wall_time(), "ok": True,
            "frame_id": transform["frame_id"], "source": "tf_map_to_odom+odom",
            "x": float(x), "y": float(y), "z": float(transform["z"] + odom.get("z", 0.0)),
            "yaw_rad": yaw, "yaw_deg": math.degrees(yaw),
        }

    def update_tf(self, msg):
        with self.lock:
            map_frame = str(self.map.get("frame_id") or "codex_map").lstrip("/")
        for stamped in msg.transforms:
            parent = str(stamped.header.frame_id).lstrip("/")
            child = str(stamped.child_frame_id).lstrip("/")
            if parent != map_frame or child != "odom":
                continue
            translation = stamped.transform.translation
            rotation = stamped.transform.rotation
            yaw = math.atan2(
                2.0 * (rotation.w * rotation.z + rotation.x * rotation.y),
                1.0 - 2.0 * (rotation.y * rotation.y + rotation.z * rotation.z),
            )
            with self.lock:
                self.map_to_odom = {
                    "received_at": wall_time(), "ok": True, "frame_id": map_frame,
                    "child_frame_id": child,
                    "x": float(translation.x), "y": float(translation.y),
                    "z": float(translation.z), "yaw_rad": yaw,
                }
                self._update_map_pose_locked()
                self._changed()
            return

    def update_topics(self):
        try:
            items = [{"name": name, "type": msg_type} for name, msg_type in rospy.get_published_topics()]
        except Exception:
            return
        with self.lock:
            self.topics = {"received_at": wall_time(), "source": "ros_master", "items": items}
            self._changed()

    def update_ultrasonic(self, msg):
        values = []
        samples = []
        for sample in getattr(msg, "data", []):
            frame_id = getattr(getattr(sample, "header", None), "frame_id", "")
            raw = getattr(sample, "range", None)
            if raw is None or math.isnan(raw) or math.isinf(raw):
                continue
            value = float(raw)
            samples.append({"frame_id": frame_id, "range": value})
            if frame_id in ("back_ultrasonic", "left_back_ultrasonic", "right_back_ultrasonic"):
                values.append(value)
        with self.lock:
            self.ultrasonic = {
                "received_at": wall_time(), "ok": bool(samples), "samples": samples,
                "rear_min_m": min(values) if values else None,
            }
            self._changed()

    def update_estop(self, msg, source_topic="/EStop"):
        """Latch robot-reported e-stop transitions; these topics are not heartbeats."""
        received_at = wall_time()
        estop = bool(getattr(msg, "data", False))
        with self.lock:
            self.safety.update({
                "soft_estop": estop,
                "soft_estop_received_at": received_at,
                "soft_estop_source": str(source_topic),
                "soft_estop_direct_received_at": received_at,
                "soft_estop_latched": estop,
            })
            self._changed()

    def update_robot_status(self, msg, source_topic="/ginger/status_monitor/robot_status"):
        """Use Ginger's status monitor only when the direct e-stop topic is absent or stale."""
        state = getattr(msg, "state", None)
        try:
            state = int(state)
        except (TypeError, ValueError):
            state = None
        if state == 4:  # cloud_robot_msgs/RobotStatus.RUNNING
            estop = False
        elif state == 5:  # cloud_robot_msgs/RobotStatus.E_STOPPING
            estop = True
        else:
            return
        received_at = wall_time()
        with self.lock:
            self.safety.update({
                "soft_estop": estop,
                "soft_estop_received_at": received_at,
                "soft_estop_source": str(source_topic),
                "soft_estop_latched": estop,
            })
            self._changed()

    def update_resume(self, msg, source_topic="/ginger/resume"):
        """Clear a latched e-stop only when the resume Bool is explicitly true."""
        if not bool(getattr(msg, "data", False)):
            return
        self._clear_estop(source_topic)

    def update_estop_resumed(self, _msg, source_topic="/ginger/estop/resumed"):
        """Clear a latched e-stop on Ginger's explicit resumed event."""
        self._clear_estop(source_topic)

    def _clear_estop(self, source_topic):
        with self.lock:
            self.safety.update({
                "soft_estop": False,
                "soft_estop_received_at": wall_time(),
                "soft_estop_source": str(source_topic),
                "soft_estop_latched": False,
            })
            self._changed()

    def update_robot_status_anymsg(self, msg, source_topic="/ginger/status_monitor/robot_status"):
        decoded = _robot_status_from_anymsg(msg)
        if decoded is not None:
            self.update_robot_status(decoded, source_topic)

    def update_map(self, msg, source_topic="/occ_map"):
        now = wall_time()
        with self.lock:
            current_source = self.map.get("source_topic")
            current_at = float(self.map.get("received_at") or 0.0)
        if source_topic != "/codex_slam/map" and current_source == "/codex_slam/map" and now - current_at <= 5.0:
            return
        if current_source == source_topic and now - current_at < MAP_MIN_INTERVAL_S:
            return
        png = None
        try:
            import cv2
            import numpy as np
            flat_grid = np.asarray(msg.data, dtype=np.int16)
            known = int(np.count_nonzero(flat_grid >= 0))
            occupied = int(np.count_nonzero(flat_grid >= 65))
            free = int(np.count_nonzero(flat_grid == 0))
            grid_zlib = zlib.compress(flat_grid.astype(np.int8, copy=False).tobytes(), 1)
            grid = flat_grid.reshape((msg.info.height, msg.info.width))
            image = np.full(grid.shape, 205, dtype=np.uint8)
            image[grid == 0] = 255
            image[grid >= 65] = 0
            image = np.flipud(image)
            ok, encoded = cv2.imencode(".png", image)
            if ok:
                png = encoded.tobytes()
        except Exception:
            png = None
            known = sum(1 for value in msg.data if value >= 0)
            occupied = sum(1 for value in msg.data if value >= 65)
            free = sum(1 for value in msg.data if value == 0)
            grid_zlib = zlib.compress(bytes((int(value) & 0xFF) for value in msg.data), 1)
        with self.lock:
            current_source = self.map.get("source_topic")
            current_at = float(self.map.get("received_at") or 0.0)
            prefer_candidate = (
                source_topic == "/codex_slam/map"
                or current_source != "/codex_slam/map"
                or wall_time() - current_at > 5.0
            )
            if not prefer_candidate:
                return
            self.map = {
                "received_at": wall_time(), "ok": True, "frame_id": msg.header.frame_id,
                "source_topic": source_topic,
                "width": int(msg.info.width), "height": int(msg.info.height),
                "resolution": float(msg.info.resolution),
                "origin_x": float(msg.info.origin.position.x),
                "origin_y": float(msg.info.origin.position.y),
                "known_cells": known, "occupied_cells": occupied, "free_cells": free,
                "unknown_cells": int(len(msg.data) - known),
                "grid_encoding": "int8-zlib",
                "grid_compressed_bytes": len(grid_zlib),
            }
            self.navigation["slam_frame"] = str(msg.header.frame_id).lstrip("/")
            self.navigation["frame_aligned"] = (
                str(self.navigation.get("global_frame", "")).lstrip("/")
                == str(msg.header.frame_id).lstrip("/")
            )
            self.map_grid_zlib = grid_zlib
            if png:
                self.map_png = png
            self._changed()

    def topic_snapshot(self):
        with self.lock:
            value = dict(self.topics)
            value["items"] = list(self.topics.get("items", []))
        received_at = value.get("received_at")
        if received_at:
            age = max(0.0, wall_time() - received_at)
            value["age_s"] = round(age, 4)
            value["age_ms"] = round(age * 1000.0, 1)
            value["valid"] = age <= 15.0
        else:
            value.update({"age_s": None, "age_ms": None, "valid": False})
        value["count"] = len(value["items"])
        return value

    def snapshot(self):
        with self.lock:
            now = wall_time()
            topic_received_at = self.topics.get("received_at")
            topic_age = max(0.0, now - topic_received_at) if topic_received_at else None
            result = {
                "revision": self.revision, "server_time": now,
                "uptime_s": round(now - self.started_at, 3),
                "joints": dict(self.joints), "scan": dict(self.scan),
                "odom": dict(self.odom), "ultrasonic": dict(self.ultrasonic),
                "map": dict(self.map), "map_pose": dict(self.map_pose),
                "navigation": dict(self.navigation),
                "safety": dict(self.safety),
                "topic_summary": {
                    "received_at": topic_received_at,
                    "source": "ros_master",
                    "count": len(self.topics.get("items", [])),
                    "age_s": round(topic_age, 4) if topic_age is not None else None,
                    "age_ms": round(topic_age * 1000.0, 1) if topic_age is not None else None,
                    "valid": topic_age is not None and topic_age <= TOPIC_SUMMARY_TTL_S,
                },
            }
            topic_items = list(self.topics.get("items", []))
            use_sim_time = self.use_sim_time
        result["lidar_local"] = local_lidar_diagnostics(topic_items, result.get("scan", {}), use_sim_time)
        sources = {
            "joints": "/ginger/joint_states", "scan": "/scan", "odom": "/odom",
            "ultrasonic": "/ginger/ultrasonic", "map": result.get("map", {}).get("source_topic", "/occ_map"),
            "map_pose": "/tf+/odom", "navigation": "rosparam:/move_base", "safety": "derived:/scan+ultrasonic",
            "lidar_local": "linux:/dev+ros_master",
        }
        ttl = {"map": 120.0, "topic_summary": TOPIC_SUMMARY_TTL_S, "navigation": 15.0}
        for name, value in result.items():
            if not isinstance(value, dict):
                continue
            value.setdefault("source", sources.get(name, "state_bridge"))
            if value.get("received_at"):
                age = max(0.0, now - value["received_at"])
                value["age_s"] = round(age, 4)
                value["age_ms"] = round(age * 1000.0, 1)
                value["valid"] = bool(value.get("ok", True)) and age <= ttl.get(name, FAST_TTL_S)
            elif name == "navigation":
                value["age_ms"] = None
                value["valid"] = bool(value.get("global_frame") and value.get("local_planner"))
            else:
                value["age_ms"] = None
                value["valid"] = False
        estop_at = result.get("safety", {}).get("soft_estop_received_at")
        advertised_topics = {
            str(item.get("name")) for item in topic_items if isinstance(item, dict) and item.get("name")
        }
        available_sources = sorted(ESTOP_SIGNAL_TOPICS.intersection(advertised_topics))
        topic_summary_fresh = topic_age is not None and topic_age <= TOPIC_SUMMARY_TTL_S
        estop_value = result.get("safety", {}).get("soft_estop", "unknown")
        source = result.get("safety", {}).get("soft_estop_source")
        result["safety"]["soft_estop_latched"] = estop_value is True
        result["safety"]["soft_estop_source_available"] = source in advertised_topics
        result["safety"]["soft_estop_available_sources"] = available_sources
        if estop_at:
            estop_age = max(0.0, now - float(estop_at))
            result["safety"]["soft_estop_age_s"] = round(estop_age, 4)
            result["safety"]["soft_estop_age_ms"] = round(estop_age * 1000.0, 1)
            result["safety"]["soft_estop_valid"] = bool(
                estop_value is True or (estop_value is False and topic_summary_fresh and available_sources)
            )
            result["safety"]["soft_estop_ttl_s"] = None
        else:
            result["safety"]["soft_estop_age_s"] = None
            result["safety"]["soft_estop_age_ms"] = None
            result["safety"]["soft_estop_valid"] = False
            result["safety"]["soft_estop_ttl_s"] = None
        return result

    def map_image(self):
        with self.lock:
            return self.map_png

    def map_grid(self):
        with self.lock:
            return self.map_grid_zlib


CACHE = StateCache()


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    server_version = "GingerStateBridge/1.0"

    def log_message(self, fmt, *args):
        return

    def send_json(self, status, body):
        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/health":
            snap = CACHE.snapshot()
            self.send_json(HTTPStatus.OK, {"ok": True, "revision": snap["revision"], "uptime_s": snap["uptime_s"]})
            return
        if path == "/api/snapshot":
            self.send_json(HTTPStatus.OK, {"ok": True, "data": CACHE.snapshot()})
            return
        if path == "/api/lidar/local":
            snap = CACHE.snapshot()
            self.send_json(HTTPStatus.OK, {"ok": True, "data": snap.get("lidar_local", {})})
            return
        if path == "/topics":
            self.send_json(HTTPStatus.OK, {"ok": True, "data": CACHE.topic_snapshot()})
            return
        if path == "/metrics":
            snap = CACHE.snapshot()
            scan = snap.get("scan", {})
            joints = snap.get("joints", {})
            lines = [
                "# HELP ginger_state_bridge_revision Latest cache revision",
                "# TYPE ginger_state_bridge_revision gauge",
                "ginger_state_bridge_revision %s" % snap.get("revision", 0),
                "ginger_scan_valid %d" % int(bool(scan.get("valid"))),
                "ginger_scan_age_seconds %s" % (scan.get("age_s") if scan.get("age_s") is not None else "NaN"),
                "ginger_nearest_obstacle_meters %s" % (scan.get("nearest_m") if scan.get("nearest_m") is not None else "NaN"),
                "ginger_joint_count %s" % joints.get("count", 0),
                "ginger_joint_state_valid %d" % int(bool(joints.get("valid"))),
            ]
            payload = ("\n".join(lines) + "\n").encode("ascii")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/map.png":
            payload = CACHE.map_image()
            if payload is None:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "map frame unavailable"})
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/map/grid.bin":
            payload = CACHE.map_grid()
            if payload is None:
                self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "map grid unavailable"})
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Map-Encoding", "int8-zlib")
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})


def main():
    rospy.init_node("ginger_dgx_state_bridge", anonymous=False, disable_signals=True)
    with CACHE.lock:
        CACHE.use_sim_time = bool(rospy.get_param("/use_sim_time", False))
        CACHE.navigation = {
            "global_frame": str(rospy.get_param("/move_base/global_costmap/global_frame", "map")).lstrip("/"),
            "local_frame": str(rospy.get_param("/move_base/local_costmap/global_frame", "odom")).lstrip("/"),
            "base_frame": str(rospy.get_param("/move_base/global_costmap/robot_base_frame", "base_footprint")).lstrip("/"),
            "global_planner": rospy.get_param("/move_base/base_global_planner", "unknown"),
            "local_planner": rospy.get_param("/move_base/base_local_planner", "unknown"),
            "frame_aligned": False,
        }
    rospy.Subscriber("/ginger/joint_states", JointState, CACHE.update_joints, queue_size=1)
    for topic in SCAN_TOPICS:
        rospy.Subscriber(topic, LaserScan, CACHE.update_scan, callback_args=topic, queue_size=1)
    for topic in ODOM_TOPICS:
        rospy.Subscriber(topic, Odometry, CACHE.update_odom, queue_size=1)
    for topic in MAP_TOPICS:
        rospy.Subscriber(topic, OccupancyGrid, CACHE.update_map, callback_args=topic, queue_size=1)
    if TFMessage is not None:
        rospy.Subscriber("/tf", TFMessage, CACHE.update_tf, queue_size=10)
    rospy.Timer(rospy.Duration(TOPIC_REFRESH_S), lambda _event: CACHE.update_topics())
    if ultrasonic_data is not None:
        rospy.Subscriber("/ginger/ultrasonic", ultrasonic_data, CACHE.update_ultrasonic, queue_size=1)
    if Bool is not None:
        rospy.Subscriber("/EStop", Bool, CACHE.update_estop, queue_size=1)
        rospy.Subscriber("/ginger/estop", Bool, CACHE.update_estop,
                         callback_args="/ginger/estop", queue_size=1)
        rospy.Subscriber("/ginger/ecu_buttons_controller/emergency", Bool, CACHE.update_estop,
                         callback_args="/ginger/ecu_buttons_controller/emergency", queue_size=1)
        rospy.Subscriber("/ginger/resume", Bool, CACHE.update_resume,
                         callback_args="/ginger/resume", queue_size=1)
    if Empty is not None:
        rospy.Subscriber("/ginger/estop/resumed", Empty, CACHE.update_estop_resumed,
                         callback_args="/ginger/estop/resumed", queue_size=1)
    status_topic = "/ginger/status_monitor/robot_status"
    if hasattr(rospy, "AnyMsg"):
        rospy.Subscriber(status_topic, rospy.AnyMsg, CACHE.update_robot_status_anymsg, callback_args=status_topic, queue_size=1)
        print("Ginger state bridge subscribed to %s via rospy.AnyMsg" % status_topic, flush=True)
    elif RobotStatus is not None:
        rospy.Subscriber(status_topic, RobotStatus, CACHE.update_robot_status, callback_args=status_topic, queue_size=1)
        print("Ginger state bridge subscribed to %s via RobotStatus" % status_topic, flush=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    rospy.on_shutdown(server.shutdown)
    print("Ginger state bridge listening on http://%s:%s" % (HOST, PORT), flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
