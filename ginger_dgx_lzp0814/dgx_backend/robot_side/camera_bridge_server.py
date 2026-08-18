#!/usr/bin/env python3
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlparse


HOST = os.environ.get("CAMERA_BRIDGE_HOST", "0.0.0.0")
PORT = int(os.environ.get("CAMERA_BRIDGE_PORT", "8766"))
SITE_VERSION = "20260802-camera-bridge-live8"

ROS_PREAMBLE = (
    "source /opt/ros/melodic/setup.bash >/dev/null 2>&1\n"
    "source /vendor/ginger_robot/install/setup.bash >/dev/null 2>&1\n"
)

CAMERA_2D_DEVICES = {
    "front": "/dev/video_front",
    "back": "/dev/video_back",
    "sence": "/dev/video_sence",
}

THREE_D_STREAMS = {
    "rgb": {
        "label": "3D RGB",
        # Use the head/robot_vision RGB path. The Astra driver cannot stream
        # its RGB and IR endpoints together, while the dashboard needs IR/depth
        # to stay available for mapping and close-range perception.
        "topic": "/robot_vision/raw",
        "fallback_topics": [
            "/ginger/head_camera/face/image",
        ],
        "pre_capture_command": (
            "timeout 8 rosservice call /ginger/robot_vision_node/set_parameters "
            "\"{config: {bools: [{name: publish_raw_image, value: true}]}}\" "
            ">/dev/null 2>&1 || true"
        ),
        "capture_timeout": 60,
        "allow_one_shot_fallback": False,
    },
    "ir": {
        "label": "3D IR",
        "topic": "/camera/ir/image",
        "allow_one_shot_fallback": False,
    },
    "depth": {
        "label": "3D Depth",
        "topic": "/camera/depth/image_raw",
        "fallback_topics": [
            "/cam2/image_depth",
            "/camera/depth/image",
            "/camera/depth/image_rect",
            "/camera/depth/image_rect_raw",
            "/camera/depth_registered/image_raw",
        ],
        "allow_one_shot_fallback": False,
    },
}

CAMERA_2D_LABELS = {
    "front": "前置 2D",
    "back": "后置 2D",
    "sence": "场景 2D",
}

ALLOWED_2D_CONTROLS = {
    "brightness",
    "contrast",
    "saturation",
    "hue",
    "white_balance_temperature_auto",
    "white_balance_temperature",
    "gamma",
    "gain",
    "power_line_frequency",
    "sharpness",
    "backlight_compensation",
    "exposure_auto",
    "exposure_absolute",
    "exposure_auto_priority",
}

TWO_D_FRAME_MIN_INTERVAL = 1.0
THREE_D_FRAME_MIN_INTERVAL = 1.0
FRAME_CACHE = {}
FRAME_CACHE_LOCKS = {}
FRAME_CACHE_LOCKS_LOCK = threading.Lock()
USB_CAPTURE_LOCK = threading.Lock()
LIVE_TARGET_FPS = float(os.environ.get("CAMERA_BRIDGE_FPS", "10"))
ROS_TARGET_FPS = float(os.environ.get("CAMERA_BRIDGE_ROS_FPS", "5"))
LIVE_JPEG_QUALITY = int(os.environ.get("CAMERA_BRIDGE_JPEG_QUALITY", "80"))
LIVE_CACHE_MAX_AGE = float(os.environ.get("CAMERA_BRIDGE_MAX_AGE", "2.0"))
WIFI_PREVIEW_WIDTH = int(os.environ.get("CAMERA_BRIDGE_WIFI_WIDTH", "384"))
WIFI_PREVIEW_QUALITY = int(os.environ.get("CAMERA_BRIDGE_WIFI_QUALITY", "55"))
WIFI_CAPTURE_WIDTH = int(os.environ.get("CAMERA_BRIDGE_CAPTURE_WIDTH", "512"))
WIFI_CAPTURE_QUALITY = int(os.environ.get("CAMERA_BRIDGE_CAPTURE_QUALITY", "65"))
THREE_D_FALLBACK_RETRY_S = float(os.environ.get("CAMERA_BRIDGE_3D_FALLBACK_RETRY_S", "30"))
THREE_D_SOURCE_STALE_S = float(os.environ.get("CAMERA_BRIDGE_3D_SOURCE_STALE_S", "2.0"))
THREE_D_RECOVERY_INTERVAL_S = float(os.environ.get("CAMERA_BRIDGE_3D_RECOVERY_S", "8.0"))


class LiveFrameCache(object):
    """Bounded latest-frame cache shared by producers and HTTP clients."""

    def __init__(self):
        self.condition = threading.Condition()
        self.frames = {}
        self.sequence = 0

    def publish(self, key, payload, width, height, captured_at=None, metadata=None):
        now = time.time()
        with self.condition:
            previous = self.frames.get(key, {})
            self.sequence += 1
            started_at = previous.get("started_at", now)
            frame_count = int(previous.get("frame_count", 0)) + 1
            self.frames[key] = {
                "key": key,
                "data": payload,
                "sequence": self.sequence,
                "captured_at": captured_at or now,
                "published_at": now,
                "started_at": started_at,
                "frame_count": frame_count,
                "fps": frame_count / max(0.001, now - started_at),
                "width": int(width),
                "height": int(height),
                "bytes": len(payload),
                "ok": True,
            }
            if metadata:
                self.frames[key].update(metadata)
            self.condition.notify_all()

    def error(self, key, message):
        with self.condition:
            previous = self.frames.get(key, {"key": key})
            previous["last_error"] = str(message)
            previous["last_error_at"] = time.time()
            previous["ok"] = bool(previous.get("data"))
            self.frames[key] = previous
            self.condition.notify_all()

    def get(self, key):
        with self.condition:
            item = self.frames.get(key)
            return dict(item) if item else None

    def wait_after(self, key, sequence, timeout=2.0):
        deadline = time.time() + timeout
        with self.condition:
            while time.time() < deadline:
                item = self.frames.get(key)
                if item and item.get("sequence", 0) > sequence:
                    return dict(item)
                self.condition.wait(max(0.01, deadline - time.time()))
            item = self.frames.get(key)
            return dict(item) if item else None

    def status(self):
        now = time.time()
        with self.condition:
            result = {}
            for key, value in self.frames.items():
                result[key] = {name: item for name, item in value.items() if name != "data"}
                result[key]["age_s"] = round(max(0.0, now - value.get("captured_at", now)), 3)
                result[key]["stale"] = result[key]["age_s"] > LIVE_CACHE_MAX_AGE
            return result


LIVE_CACHE = LiveFrameCache()
LIVE_THREADS = []
ROS_SUBSCRIBERS = []
ROS_LAST_ENCODED = {}
ROS_ACTIVE_SOURCES = {}
ROS_SOURCE_LAST_SEEN = {}
ROS_SUBSCRIPTION_STATUS = {}
ROS_SUBSCRIPTION_GENERATION = 0
THREE_D_FALLBACK_STATE = {}
THREE_D_FALLBACK_LOCK = threading.Lock()
ROS_CONFIG_LOCK = threading.Lock()


def _encode_frame(key, frame, cv2, metadata=None):
    ok, encoded = cv2.imencode(
        ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), LIVE_JPEG_QUALITY]
    )
    if not ok:
        raise BridgeError("cannot encode live frame: %s" % key)
    height, width = frame.shape[:2]
    LIVE_CACHE.publish(key, encoded.tobytes(), width, height, metadata=metadata)


def _cached_item_is_fresh(item):
    if not item or not item.get("data"):
        return False
    return time.time() - float(item.get("captured_at", 0.0)) <= LIVE_CACHE_MAX_AGE


def _call_dynamic_bool(service, name, value, timeout=8):
    payload = "{config: {bools: [{name: %s, value: %s}]}}" % (
        name,
        "true" if value else "false",
    )
    command = "timeout %d rosservice call %s %s >/dev/null 2>&1" % (
        int(timeout),
        shlex.quote(service),
        shlex.quote(payload),
    )
    return run_bash(command, timeout=timeout + 2, ros=True)


def configure_live_ros_sources():
    """Best-effort vendor-camera setup for low-latency live previews."""
    settings = (
        ("robot_vision_config", "/ginger/robot_vision_node/set_parameters", "publish_raw_image", True),
        ("astra_config", "/camera/driver/set_parameters", "rgb_preferred", False),
    )
    with ROS_CONFIG_LOCK:
        for status_key, service, name, value in settings:
            last_error = None
            for attempt in range(3):
                try:
                    _call_dynamic_bool(service, name, value, timeout=10)
                    ROS_SUBSCRIPTION_STATUS[status_key] = {
                        "ok": True,
                        name: value,
                        "attempt": attempt + 1,
                        "configured_at": time.time(),
                    }
                    last_error = None
                    break
                except Exception as exc:
                    last_error = exc
                    time.sleep(1.0)
            if last_error is not None:
                ROS_SUBSCRIPTION_STATUS[status_key] = {
                    "ok": False,
                    "error": "%s: %s" % (type(last_error).__name__, last_error),
                    "configured_at": time.time(),
                }


def _subscribe_3d_sources(rospy, image_type):
    """Create a fresh persistent TCPROS connection after vendor restarts."""
    global ROS_SUBSCRIPTION_GENERATION
    ROS_SUBSCRIPTION_GENERATION += 1
    generation = ROS_SUBSCRIPTION_GENERATION
    for stream, info in THREE_D_STREAMS.items():
        topics = [info["topic"]] + list(info.get("fallback_topics", []))
        ROS_SUBSCRIPTION_STATUS[stream] = {
            "ok": False,
            "state": "waiting_for_first_frame",
            "topics": list(topics),
            "subscription_generation": generation,
        }
        for priority, topic in enumerate(topics):
            ROS_SUBSCRIBERS.append(
                rospy.Subscriber(
                    topic,
                    image_type,
                    _make_ros_callback(stream, topic, priority),
                    queue_size=1,
                    buff_size=2 ** 24,
                )
            )
    ROS_SUBSCRIPTION_STATUS["connections"] = {
        "ok": True,
        "generation": generation,
        "subscriber_count": len(ROS_SUBSCRIBERS),
        "connected_at": time.time(),
    }


def _recover_3d_sources_forever():
    while True:
        time.sleep(max(3.0, THREE_D_RECOVERY_INTERVAL_S))
        now = time.time()
        stale = []
        for stream in ("rgb", "depth", "ir"):
            item = LIVE_CACHE.get("3d:%s" % stream)
            if not item or now - float(item.get("captured_at", 0.0)) > LIVE_CACHE_MAX_AGE * 2.0:
                stale.append(stream)
        if stale:
            ROS_SUBSCRIPTION_STATUS["recovery"] = {
                "ok": False,
                "stale_streams": stale,
                "attempted_at": now,
            }
            if ROS_SUBSCRIPTION_GENERATION < 4:
                configure_live_ros_sources()
                time.sleep(1.0)
                import rospy
                from sensor_msgs.msg import Image
                _subscribe_3d_sources(rospy, Image)
            else:
                ROS_SUBSCRIPTION_STATUS["recovery"]["state"] = "retry_limit_reached"
        else:
            ROS_SUBSCRIPTION_STATUS["recovery"] = {
                "ok": True,
                "checked_at": now,
            }


def _capture_2d_forever(camera):
    key = "2d:%s" % camera
    device = CAMERA_2D_DEVICES[camera]
    frame_period = 1.0 / max(1.0, LIVE_TARGET_FPS)
    while True:
        proc = None
        try:
            command = [
                "v4l2-ctl", "-d", device,
                "--set-fmt-video=width=640,height=480,pixelformat=MJPG",
                "--set-parm=%s" % max(1, int(LIVE_TARGET_FPS)),
                "--stream-mmap=3", "--stream-to=-",
            ]
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            buffer = b""
            last_published = 0.0
            read_chunk = getattr(proc.stdout, "read1", proc.stdout.read)
            while True:
                chunk = read_chunk(65536)
                if not chunk:
                    raise BridgeError("v4l2 stream ended: %s" % device)
                buffer += chunk
                while True:
                    start = buffer.find(b"\xff\xd8")
                    if start < 0:
                        buffer = buffer[-1:]
                        break
                    end = buffer.find(b"\xff\xd9", start + 2)
                    if end < 0:
                        if start:
                            buffer = buffer[start:]
                        break
                    payload = buffer[start:end + 2]
                    buffer = buffer[end + 2:]
                    now = time.time()
                    if now - last_published >= frame_period:
                        LIVE_CACHE.publish(key, payload, 640, 480, captured_at=now)
                        last_published = now
        except Exception as exc:
            LIVE_CACHE.error(key, exc)
            time.sleep(1.0)
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()


def _ros_image_to_frame(stream, msg, np, cv2):
    encoding = (msg.encoding or "").lower()
    if encoding in ("rgb8", "bgr8"):
        frame = np.frombuffer(msg.data, dtype=np.uint8).reshape((msg.height, msg.width, 3))
        return cv2.cvtColor(frame, cv2.COLOR_RGB2BGR) if encoding == "rgb8" else frame
    if encoding in ("rgba8", "bgra8"):
        frame = np.frombuffer(msg.data, dtype=np.uint8).reshape((msg.height, msg.width, 4))
        return cv2.cvtColor(frame, cv2.COLOR_RGBA2BGR if encoding == "rgba8" else cv2.COLOR_BGRA2BGR)
    if encoding == "mono8":
        frame = np.frombuffer(msg.data, dtype=np.uint8).reshape((msg.height, msg.width))
        if stream == "ir":
            return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(frame)
        return frame
    if encoding in ("mono16", "16uc1"):
        source = np.frombuffer(msg.data, dtype=np.uint16).reshape((msg.height, msg.width))
    elif encoding == "32fc1":
        source = np.frombuffer(msg.data, dtype=np.float32).reshape((msg.height, msg.width))
        source = np.where(np.isfinite(source) & (source > 0), source, 0.0)
    else:
        raise BridgeError("unsupported ROS image encoding: %s" % msg.encoding)
    valid = source[source > 0]
    if valid.size == 0:
        return np.zeros(source.shape, dtype=np.uint8)
    low, high = float(np.percentile(valid, 2)), float(np.percentile(valid, 98))
    if high <= low:
        return np.where(source > 0, 255, 0).astype(np.uint8)
    frame = ((source.astype(np.float32) - low) * (255.0 / (high - low))).clip(0, 255)
    frame[source <= 0] = 0
    frame = frame.astype(np.uint8)
    if stream == "depth":
        # Turbo keeps near/far structure visible without sending 16-bit frames to the browser.
        color_map = getattr(cv2, "COLORMAP_TURBO", cv2.COLORMAP_JET)
        return cv2.applyColorMap(frame, color_map)
    return frame


def _make_ros_callback(stream, topic, priority):
    def callback(msg):
        now = time.time()
        key = "3d:%s" % stream
        ROS_SOURCE_LAST_SEEN[topic] = now
        active = ROS_ACTIVE_SOURCES.get(stream)
        if active and active["topic"] != topic:
            active_is_fresh = now - active.get("last_frame_at", 0.0) <= THREE_D_SOURCE_STALE_S
            if active_is_fresh and active.get("priority", 999) < priority:
                return
        if now - ROS_LAST_ENCODED.get(key, 0.0) < 1.0 / max(1.0, ROS_TARGET_FPS):
            return
        try:
            import cv2
            import numpy as np
            frame = _ros_image_to_frame(stream, msg, np, cv2)
            _encode_frame(key, frame, cv2, {
                "source_topic": topic,
                "source_encoding": str(msg.encoding or ""),
                "source_width": int(msg.width),
                "source_height": int(msg.height),
            })
            ROS_LAST_ENCODED[key] = now
            ROS_ACTIVE_SOURCES[stream] = {
                "topic": topic,
                "priority": priority,
                "last_frame_at": now,
                "encoding": str(msg.encoding or ""),
            }
            ROS_SUBSCRIPTION_STATUS[stream] = {
                "ok": True,
                "active_topic": topic,
                "encoding": str(msg.encoding or ""),
                "last_frame_at": now,
            }
        except Exception as exc:
            ROS_SUBSCRIPTION_STATUS[stream] = {
                "ok": False,
                "active_topic": topic,
                "error": "%s: %s" % (type(exc).__name__, exc),
                "last_error_at": now,
            }
            LIVE_CACHE.error(key, exc)
    return callback


def start_live_capture_workers():
    for camera in CAMERA_2D_DEVICES:
        thread = threading.Thread(
            target=_capture_2d_forever,
            args=(camera,),
            name="live-camera-%s" % camera,
        )
        thread.daemon = True
        thread.start()
        LIVE_THREADS.append(thread)

    try:
        import rospy
        from sensor_msgs.msg import Image

        if not rospy.core.is_initialized():
            rospy.init_node("ginger_fast_camera_bridge", anonymous=False, disable_signals=True)
        _subscribe_3d_sources(rospy, Image)
        # Subscribe first, then configure after the vendor driver has seen the
        # persistent consumers. This avoids its startup defaults overwriting
        # rgb_preferred and prevents temporary one-shot subscribers.
        time.sleep(1.0)
        configure_live_ros_sources()
        # Astra restarts its stream endpoints when rgb_preferred changes. A
        # second persistent subscription is required because the old TCPROS
        # connection can remain registered in the master without carrying data.
        time.sleep(1.0)
        _subscribe_3d_sources(rospy, Image)
        recovery_thread = threading.Thread(
            target=_recover_3d_sources_forever,
            name="camera-3d-recovery",
        )
        recovery_thread.daemon = True
        recovery_thread.start()
        LIVE_THREADS.append(recovery_thread)
    except Exception as exc:
        ROS_SUBSCRIPTION_STATUS["startup"] = {
            "ok": False,
            "error": "%s: %s" % (type(exc).__name__, exc),
            "at": time.time(),
        }
        LIVE_CACHE.error("3d:startup", exc)


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    request_queue_size = 64


class BridgeError(RuntimeError):
    pass


def get_frame_cache_lock(key):
    with FRAME_CACHE_LOCKS_LOCK:
        if key not in FRAME_CACHE_LOCKS:
            FRAME_CACHE_LOCKS[key] = threading.Lock()
        return FRAME_CACHE_LOCKS[key]


def get_cached_frame(key, loader, min_interval, now_fn=time.time):
    now = now_fn()
    item = FRAME_CACHE.get(key)
    if item and now - item["captured_at"] < min_interval:
        return item["data"]

    lock = get_frame_cache_lock(key)
    with lock:
        now = now_fn()
        item = FRAME_CACHE.get(key)
        if item and now - item["captured_at"] < min_interval:
            return item["data"]
        try:
            data = loader()
        except Exception:
            if item:
                return item["data"]
            raise
        FRAME_CACHE[key] = {"captured_at": now_fn(), "data": data}
        return data


def start_bash_process(script):
    kwargs = {
        "shell": True,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "executable": "/bin/bash",
    }
    if hasattr(os, "setsid"):
        kwargs["preexec_fn"] = os.setsid
    return subprocess.Popen(
        script,
        **kwargs
    )


def terminate_process_group(proc, signal_number=signal.SIGTERM):
    if hasattr(os, "killpg") and hasattr(os, "getpgid"):
        try:
            os.killpg(os.getpgid(proc.pid), signal_number)
            return
        except Exception:
            pass
    proc.kill()


def finish_timed_out_process(proc):
    terminate_process_group(proc)
    try:
        return proc.communicate(timeout=2)
    except subprocess.TimeoutExpired:
        terminate_process_group(proc, signal.SIGKILL)
        return proc.communicate()


def run_bash(command, timeout=8, ros=False):
    script = (ROS_PREAMBLE if ros else "") + command
    proc = start_bash_process(script)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stdout, stderr = finish_timed_out_process(proc)
        raise BridgeError("command timeout: %s" % command)
    out = stdout.decode("utf-8", "replace")
    err = stderr.decode("utf-8", "replace")
    if proc.returncode != 0:
        raise BridgeError((err or out or "command failed").strip())
    return out


def run_bash_bytes(command, timeout=8, ros=False):
    script = (ROS_PREAMBLE if ros else "") + command
    proc = start_bash_process(script)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stdout, stderr = finish_timed_out_process(proc)
        raise BridgeError("command timeout: %s" % command)
    if proc.returncode != 0:
        raise BridgeError(stderr.decode("utf-8", "replace").strip() or "command failed")
    return stdout


def command_available(name):
    try:
        run_bash("command -v %s >/dev/null" % shlex.quote(name), timeout=2)
        return True
    except Exception:
        return False


def parse_v4l2_controls(text):
    controls = {}
    pattern = re.compile(
        r"^\s*(?P<name>[a-zA-Z0-9_]+)\s+0x[0-9a-fA-F]+\s+\((?P<type>[^)]+)\)\s*:\s*(?P<body>.*)$"
    )
    for line in text.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        name = match.group("name")
        body = match.group("body")
        item = {"name": name, "type": match.group("type").strip(), "flags": []}
        for key in ("min", "max", "step", "default", "value"):
            value_match = re.search(r"(?:^|\s)%s=(-?\d+)" % key, body)
            if value_match:
                item[key] = int(value_match.group(1))
        flags_match = re.search(r"flags=([a-zA-Z0-9_,]+)", body)
        if flags_match:
            item["flags"] = [flag for flag in flags_match.group(1).split(",") if flag]
        controls[name] = item
    return controls


def validate_2d_setting(camera, control, value, controls):
    if camera not in CAMERA_2D_DEVICES:
        raise ValueError("unknown 2D camera: %s" % camera)
    if control not in ALLOWED_2D_CONTROLS:
        raise ValueError("unsupported 2D control: %s" % control)
    if control not in controls:
        raise ValueError("2D control is not reported by this camera: %s" % control)
    try:
        int_value = int(value)
    except (TypeError, ValueError):
        raise ValueError("2D control value must be an integer")
    info = controls[control]
    if "min" in info and int_value < int(info["min"]):
        raise ValueError("value outside range for %s: %s < %s" % (control, int_value, info["min"]))
    if "max" in info and int_value > int(info["max"]):
        raise ValueError("value outside range for %s: %s > %s" % (control, int_value, info["max"]))
    return int_value


def validate_3d_exposure(value, query):
    try:
        exposure = float(value)
    except (TypeError, ValueError):
        raise ValueError("3D exposure must be numeric")
    low = float(query.get("exposure_range_min", 1.0))
    high = float(query.get("exposure_range_max", 165000.0))
    if exposure < low or exposure > high:
        raise ValueError("outside 3D exposure range: %.1f not in %.1f..%.1f" % (exposure, low, high))
    return exposure


def validate_3d_stream(stream):
    if stream not in THREE_D_STREAMS:
        raise ValueError("unknown 3D stream: %s" % stream)
    return dict(THREE_D_STREAMS[stream])


def parse_rosservice_response(text):
    data = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if ":" not in line:
            continue
        key, raw_value = line.split(":", 1)
        value = raw_value.strip()
        if value in ("True", "False"):
            data[key] = value == "True"
        elif value.startswith('"') and value.endswith('"'):
            data[key] = value[1:-1].replace('\\"', '"')
        else:
            try:
                data[key] = float(value)
            except ValueError:
                data[key] = value
    return data


def get_v4l2_controls(camera):
    if camera not in CAMERA_2D_DEVICES:
        raise ValueError("unknown 2D camera: %s" % camera)
    device = CAMERA_2D_DEVICES[camera]
    text = run_bash("v4l2-ctl -d %s --list-ctrls" % shlex.quote(device), timeout=5)
    return parse_v4l2_controls(text)


def get_all_2d_parameters():
    cameras = {}
    for camera, device in CAMERA_2D_DEVICES.items():
        item = {
            "id": camera,
            "label": CAMERA_2D_LABELS[camera],
            "device": device,
            "exists": os.path.exists(device),
            "controls": {},
            "ok": False,
        }
        if item["exists"]:
            try:
                item["controls"] = get_v4l2_controls(camera)
                item["ok"] = True
            except Exception as exc:
                item["error"] = str(exc)
        cameras[camera] = item
    return {"cameras": cameras, "allowed_controls": sorted(ALLOWED_2D_CONTROLS)}


def set_2d_parameter(camera, control, value):
    controls = get_v4l2_controls(camera)
    int_value = validate_2d_setting(camera, control, value, controls)
    if "inactive" in controls[control].get("flags", []) and control not in (
        "exposure_auto",
        "white_balance_temperature_auto",
    ):
        raise ValueError(
            "%s is inactive. Disable the corresponding auto control first." % control
        )
    device = CAMERA_2D_DEVICES[camera]
    run_bash(
        "v4l2-ctl -d %s --set-ctrl %s=%d"
        % (shlex.quote(device), shlex.quote(control), int_value),
        timeout=5,
    )
    return {
        "camera": camera,
        "device": device,
        "control": control,
        "value": int_value,
        "controls": get_v4l2_controls(camera),
    }


def get_3d_query():
    text = run_bash(
        'timeout 6 rosservice call /3d_camera_parameters/query "camera_type: 0"',
        timeout=8,
        ros=True,
    )
    data = parse_rosservice_response(text)
    data["service"] = "/3d_camera_parameters/query"
    data["camera_type_note"] = "runtime currently returns depth exposure for tested camera_type values"
    return data


def get_iris_camera_parameters():
    text = run_bash('timeout 6 rosservice call /iris_camera/camera_parameters "{}"', timeout=8, ros=True)
    data = parse_rosservice_response(text)
    message = data.get("message", "")
    try:
        data["parsed_message"] = json.loads(message) if message else {}
    except Exception:
        data["parsed_message"] = {}
    data["service"] = "/iris_camera/camera_parameters"
    return data


def get_iris_system_version():
    text = run_bash('timeout 6 rosservice call /iris_camera/system_version "{}"', timeout=8, ros=True)
    data = parse_rosservice_response(text)
    data["service"] = "/iris_camera/system_version"
    return data


def get_3d_parameters():
    result = {"query": {}, "rgb_intrinsics": {}, "system_version": {}}
    for key, fn in (
        ("query", get_3d_query),
        ("rgb_intrinsics", get_iris_camera_parameters),
        ("system_version", get_iris_system_version),
    ):
        try:
            result[key] = fn()
            result[key]["ok"] = True
        except Exception as exc:
            result[key] = {"ok": False, "error": str(exc)}
    return result


def set_3d_exposure(value):
    query = get_3d_query()
    exposure = validate_3d_exposure(value, query)
    text = run_bash(
        'timeout 8 rosservice call /3d_camera_parameters/setting "exposure: %.6f"' % exposure,
        timeout=10,
        ros=True,
    )
    result = parse_rosservice_response(text)
    result["service"] = "/3d_camera_parameters/setting"
    result["requested_exposure"] = exposure
    result["query_after"] = get_3d_query()
    return result


def rtsp_describe(host="127.0.0.1", port=8554, path="/head", timeout=2.0):
    request = (
        "DESCRIBE rtsp://%s:%d%s RTSP/1.0\r\n"
        "CSeq: 1\r\n"
        "Accept: application/sdp\r\n\r\n"
    ) % (host, port, path)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        sock.sendall(request.encode("ascii"))
        data = sock.recv(4096).decode("utf-8", "replace")
        first = data.splitlines()[0] if data.splitlines() else ""
        return {
            "ok": " 200 " in first,
            "url": "rtsp://192.168.1.200:%d%s" % (port, path),
            "status_line": first,
        }
    except Exception as exc:
        return {
            "ok": False,
            "url": "rtsp://192.168.1.200:%d%s" % (port, path),
            "error": str(exc),
        }
    finally:
        sock.close()


def get_status():
    devices = {}
    for camera, device in CAMERA_2D_DEVICES.items():
        devices[camera] = {
            "label": CAMERA_2D_LABELS[camera],
            "device": device,
            "exists": os.path.exists(device),
        }
    status = {
        "version": SITE_VERSION,
        "port": PORT,
        "time": time.time(),
        "tools": {
            "v4l2_ctl": command_available("v4l2-ctl"),
            "python3": command_available("python3"),
        },
        "devices": devices,
        "rtsp_head": rtsp_describe(),
        "live": {
            "target_fps": LIVE_TARGET_FPS,
            "jpeg_quality": LIVE_JPEG_QUALITY,
            "latest_only": True,
            "streams": LIVE_CACHE.status(),
        },
    }
    try:
        status["three_d"] = {
            "query_service": run_bash("timeout 5 rosservice type /3d_camera_parameters/query", timeout=7, ros=True).strip(),
            "setting_service": run_bash("timeout 5 rosservice type /3d_camera_parameters/setting", timeout=7, ros=True).strip(),
            "ok": True,
        }
    except Exception as exc:
        status["three_d"] = {"ok": False, "error": str(exc)}
    return status


def capture_2d_jpeg_once(camera):
    if camera not in CAMERA_2D_DEVICES:
        raise ValueError("unknown 2D camera: %s" % camera)
    device = CAMERA_2D_DEVICES[camera]
    code = r"""
import cv2
import sys

device = sys.argv[1]
cap = cv2.VideoCapture(device)
if not cap.isOpened():
    raise SystemExit("cannot open " + device)
ok, frame = cap.read()
cap.release()
if not ok or frame is None:
    raise SystemExit("cannot read frame from " + device)
ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
if not ok:
    raise SystemExit("cannot encode frame")
sys.stdout.buffer.write(encoded.tobytes())
"""
    with USB_CAPTURE_LOCK:
        proc = subprocess.Popen(
            ["python3", "-c", code, device],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            stdout, stderr = proc.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            raise BridgeError("2D capture timeout: %s" % camera)
    if proc.returncode != 0:
        raise BridgeError(stderr.decode("utf-8", "replace") or "capture failed")
    return stdout


def capture_jpeg(camera):
    item = LIVE_CACHE.get("2d:%s" % camera)
    if item and item.get("data"):
        return item["data"]
    return get_cached_frame(
        "2d:%s" % camera,
        lambda: capture_2d_jpeg_once(camera),
        TWO_D_FRAME_MIN_INTERVAL,
    )


def build_3d_capture_command(stream):
    info = validate_3d_stream(stream)
    code = r"""
import cv2
import numpy as np
import rospy
from sensor_msgs.msg import Image

topics = %r
rospy.init_node("camera_bridge_capture_%s", anonymous=True, disable_signals=True)
last_error = None
msg = None
for index, topic in enumerate(topics):
    timeout_seconds = 10.0 if len(topics) == 1 else 3.0
    try:
        msg = rospy.wait_for_message(topic, Image, timeout=timeout_seconds)
        break
    except Exception as exc:
        last_error = exc
if msg is None:
    raise SystemExit("no depth/rgb frame received from topics %%s (%%s)" %% (topics, last_error))

def scale_visible_u8(frame):
    valid = frame[frame > 0]
    if valid.size == 0:
        return np.zeros(frame.shape, dtype=np.uint8)
    low = float(valid.min())
    high = float(valid.max())
    if high <= low:
        return np.where(frame > 0, 255, 0).astype(np.uint8)
    scaled = ((frame.astype(np.float32) - low) * (255.0 / (high - low))).clip(0, 255)
    scaled[frame <= 0] = 0
    return scaled.astype(np.uint8)

encoding = (msg.encoding or "").lower()
if encoding in ("rgb8", "bgr8"):
    data = np.frombuffer(msg.data, dtype=np.uint8)
    frame = data.reshape((msg.height, msg.width, 3))
    if encoding == "rgb8":
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
elif encoding in ("rgba8", "bgra8"):
    data = np.frombuffer(msg.data, dtype=np.uint8)
    frame = data.reshape((msg.height, msg.width, 4))
    if encoding == "rgba8":
        frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2BGR)
    else:
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
elif encoding == "mono8":
    data = np.frombuffer(msg.data, dtype=np.uint8)
    frame = data.reshape((msg.height, msg.width))
elif encoding in ("mono16", "16uc1"):
    data = np.frombuffer(msg.data, dtype=np.uint16)
    frame = scale_visible_u8(data.reshape((msg.height, msg.width)))
elif encoding == "32fc1":
    data = np.frombuffer(msg.data, dtype=np.float32)
    frame32 = data.reshape((msg.height, msg.width))
    finite = np.isfinite(frame32) & (frame32 > 0)
    if not finite.any():
        frame = np.zeros((msg.height, msg.width), dtype=np.uint8)
    else:
        masked = np.where(finite, frame32, 0.0)
        frame = scale_visible_u8(masked)
else:
    raise SystemExit("unsupported ros image encoding: " + msg.encoding)
ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
if not ok:
    raise SystemExit("cannot encode ros frame")
import sys
sys.stdout.buffer.write(encoded.tobytes())
""" % ([info["topic"]] + list(info.get("fallback_topics", [])), stream)
    command = ""
    post_capture_command = info.get("post_capture_command")
    if post_capture_command:
        command += "cleanup() { %s; }\ntrap cleanup EXIT\n" % post_capture_command
    if info.get("pre_capture_command"):
        command += info["pre_capture_command"] + "\n"
    command += "python3 - <<'PY3'\n" + code + "\nPY3\n"
    return command, int(info.get("capture_timeout", 20))


def capture_3d_jpeg_once(stream):
    command, timeout = build_3d_capture_command(stream)
    with THREE_D_FALLBACK_LOCK:
        return run_bash_bytes(command, timeout=timeout, ros=True)


def publish_3d_fallback(stream, payload):
    """Make a successful slow one-shot capture available to fast HTTP clients."""
    import cv2
    import numpy as np

    frame = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if frame is None:
        raise BridgeError("one-shot %s capture did not return a JPEG frame" % stream)
    height, width = frame.shape[:2]
    LIVE_CACHE.publish(
        "3d:%s" % stream,
        payload,
        width,
        height,
        metadata={
            "source_topic": "one-shot-fallback",
            "source_encoding": "jpeg",
            "fallback": True,
        },
    )


def capture_3d_jpeg(stream):
    info = validate_3d_stream(stream)
    item = LIVE_CACHE.get("3d:%s" % stream)
    if _cached_item_is_fresh(item):
        return item["data"]
    if not info.get("allow_one_shot_fallback", True):
        if item and item.get("data"):
            return item["data"]
        raise BridgeError("live %s frame unavailable; recovery worker active" % stream)
    now = time.time()
    fallback = THREE_D_FALLBACK_STATE.get(stream, {})
    if now - fallback.get("attempted_at", 0.0) < THREE_D_FALLBACK_RETRY_S:
        if item and item.get("data"):
            return item["data"]
        raise BridgeError(
            "live %s frame unavailable; one-shot fallback cooling down (%s)"
            % (stream, fallback.get("error", "no frame"))
        )
    THREE_D_FALLBACK_STATE[stream] = {"attempted_at": now, "state": "running"}
    try:
        payload = get_cached_frame(
            "3d:%s" % stream,
            lambda: capture_3d_jpeg_once(stream),
            THREE_D_FRAME_MIN_INTERVAL,
        )
        live_item = LIVE_CACHE.get("3d:%s" % stream)
        if live_item and live_item.get("data"):
            payload = live_item["data"]
        else:
            publish_3d_fallback(stream, payload)
        THREE_D_FALLBACK_STATE[stream] = {
            "attempted_at": now, "completed_at": time.time(), "state": "succeeded",
        }
        return payload
    except Exception as exc:
        THREE_D_FALLBACK_STATE[stream] = {
            "attempted_at": now,
            "failed_at": time.time(),
            "state": "failed",
            "error": "%s: %s" % (type(exc).__name__, exc),
        }
        if item and item.get("data"):
            return item["data"]
        raise


def wifi_preview_jpeg(key, payload):
    def encode():
        import cv2
        import numpy as np

        frame = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if frame is None:
            raise BridgeError("cannot decode Wi-Fi preview: %s" % key)
        height, width = frame.shape[:2]
        if width > WIFI_PREVIEW_WIDTH:
            target_height = max(1, int(round(height * WIFI_PREVIEW_WIDTH / float(width))))
            frame = cv2.resize(frame, (WIFI_PREVIEW_WIDTH, target_height), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(
            ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), WIFI_PREVIEW_QUALITY]
        )
        if not ok:
            raise BridgeError("cannot encode Wi-Fi preview: %s" % key)
        return encoded.tobytes()

    return get_cached_frame("wifi-preview:%s" % key, encode, 0.20)


def wifi_capture_jpeg(key, payload):
    def encode():
        import cv2
        import numpy as np

        frame = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if frame is None:
            raise BridgeError("cannot decode Wi-Fi capture: %s" % key)
        height, width = frame.shape[:2]
        if width > WIFI_CAPTURE_WIDTH:
            target_height = max(1, int(round(height * WIFI_CAPTURE_WIDTH / float(width))))
            frame = cv2.resize(frame, (WIFI_CAPTURE_WIDTH, target_height), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(
            ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), WIFI_CAPTURE_QUALITY]
        )
        if not ok:
            raise BridgeError("cannot encode Wi-Fi capture: %s" % key)
        return encoded.tobytes()

    return get_cached_frame("wifi-capture:%s" % key, encode, 0.50)


HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ginger 相机桥</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f5f7fb;
      --panel: #ffffff;
      --text: #19202a;
      --muted: #637083;
      --line: #d9e0ea;
      --accent: #0d7f73;
      --warn: #9b5c00;
      --bad: #a5282c;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 16px 20px;
      border-bottom: 1px solid var(--line);
      background: #fff;
      position: sticky;
      top: 0;
      z-index: 4;
    }
    h1 { font-size: 20px; margin: 0; font-weight: 700; letter-spacing: 0; }
    main { padding: 18px 20px 28px; max-width: 1440px; margin: 0 auto; }
    section {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px;
      margin-bottom: 14px;
    }
    h2 { margin: 0 0 12px; font-size: 16px; letter-spacing: 0; }
    button, select, input {
      font: inherit;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 8px 10px;
      background: #fff;
      color: var(--text);
    }
    button {
      cursor: pointer;
      background: #eef8f6;
      border-color: #abd9d1;
      color: #075d54;
      font-weight: 650;
    }
    button.danger { background: #fff2f2; border-color: #e4b1b4; color: var(--bad); }
    button:disabled { opacity: 0.48; cursor: not-allowed; }
    .toolbar { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .grid { display: grid; grid-template-columns: repeat(3, minmax(260px, 1fr)); gap: 12px; }
    .split { display: grid; grid-template-columns: minmax(320px, 1fr) minmax(320px, 1fr); gap: 12px; }
    .camera {
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
      background: #fafcff;
    }
    .camera-head, .row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }
    .camera-head { padding: 10px 12px; border-bottom: 1px solid var(--line); }
    .preview {
      width: 100%;
      aspect-ratio: 4 / 3;
      display: grid;
      place-items: center;
      background: #111923;
      color: #c7d2e1;
      overflow: hidden;
    }
    .preview img { width: 100%; height: 100%; object-fit: contain; display: block; }
    .controls { padding: 10px 12px; display: grid; gap: 8px; }
    .row { border-bottom: 1px solid #edf1f6; padding-bottom: 8px; }
    .row:last-child { border-bottom: 0; padding-bottom: 0; }
    .row span { color: var(--muted); }
    .row strong { font-variant-numeric: tabular-nums; }
    .setting-line { display: grid; grid-template-columns: 1fr 90px 72px; gap: 8px; align-items: center; }
    .setting-line input { width: 100%; }
    .status { color: var(--muted); }
    .ok { color: var(--accent); }
    .warn { color: var(--warn); }
    .bad { color: var(--bad); }
    pre {
      margin: 0;
      background: #101820;
      color: #dce7f3;
      padding: 10px;
      border-radius: 6px;
      min-height: 120px;
      overflow: auto;
      white-space: pre-wrap;
      font-size: 12px;
    }
    @media (max-width: 980px) {
      .grid, .split { grid-template-columns: 1fr; }
      header { align-items: flex-start; flex-direction: column; }
    }
  </style>
</head>
<body>
  <header>
    <h1>Ginger 相机桥</h1>
    <div class="toolbar">
      <button id="refresh">刷新参数</button>
      <button id="toggle-streams">开始视频刷新</button>
      <button id="unlock" class="danger">解锁参数修改</button>
      <span id="status" class="status">正在加载...</span>
    </div>
  </header>
  <main>
    <section>
      <h2>状态</h2>
      <div id="status-grid" class="grid"></div>
    </section>
    <section>
      <h2>2D 相机视频与参数</h2>
      <div id="camera-grid" class="grid"></div>
    </section>
    <section>
      <h2>3D 相机参数</h2>
      <div class="split">
        <div id="three-d"></div>
        <div>
          <div class="toolbar" style="margin-bottom: 10px;">
            <input id="exposure3d" type="number" min="1" max="165000" step="1" value="33000">
            <button id="set3d" class="danger" disabled>设置 3D 曝光</button>
          </div>
          <pre id="log">-</pre>
        </div>
      </div>
    </section>
  </main>
  <script>
    const cameras = ["front", "back", "sence"];
    const SAFE_STREAM_REFRESH_MS = 15000;
    const labels = { front: "前置 2D", back: "后置 2D", sence: "场景 2D" };
    const editableControls = [
      "brightness", "contrast", "saturation", "hue", "gamma", "gain",
      "sharpness", "backlight_compensation", "exposure_auto",
      "exposure_absolute", "white_balance_temperature_auto",
      "white_balance_temperature"
    ];
    let unlocked = false;
    let streaming = false;
    let streamTimer = null;
    let refreshFramesInFlight = false;
    let latest2d = null;
    let latest3d = null;

    const $ = (id) => document.getElementById(id);

    function log(title, data) {
      $("log").textContent = `[${new Date().toLocaleTimeString()}] ${title}\n${typeof data === "string" ? data : JSON.stringify(data, null, 2)}\n\n${$("log").textContent}`;
    }

    async function api(path, options = {}) {
      const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || "request failed");
      return data.data;
    }

    function rows(items) {
      return items.map(([label, value, cls = ""]) => `<div class="row"><span>${label}</span><strong class="${cls}">${value ?? "-"}</strong></div>`).join("");
    }

    function renderStatus(data) {
      const devs = data.devices || {};
      $("status-grid").innerHTML = [
        ["端口", data.port],
        ["V4L2 工具", data.tools?.v4l2_ctl ? "可用" : "缺失", data.tools?.v4l2_ctl ? "ok" : "bad"],
        ["3D 参数服务", data.three_d?.ok ? "可用" : (data.three_d?.error || "不可用"), data.three_d?.ok ? "ok" : "bad"],
        ["RTSP /head", data.rtsp_head?.ok ? data.rtsp_head.url : (data.rtsp_head?.error || data.rtsp_head?.status_line || "不可用"), data.rtsp_head?.ok ? "ok" : "warn"],
        ["front", devs.front?.exists ? devs.front.device : "缺失", devs.front?.exists ? "ok" : "bad"],
        ["back", devs.back?.exists ? devs.back.device : "缺失", devs.back?.exists ? "ok" : "bad"],
        ["sence", devs.sence?.exists ? devs.sence.device : "缺失", devs.sence?.exists ? "ok" : "bad"],
      ].map((item) => `<section style="margin:0;">${rows([item])}</section>`).join("");
    }

    function render2d(data) {
      latest2d = data;
      const cams = data.cameras || {};
      $("camera-grid").innerHTML = cameras.map((id) => {
        const item = cams[id] || {};
        const controls = item.controls || {};
        const settings = editableControls.filter((name) => controls[name]).map((name) => {
          const ctl = controls[name];
          const inactive = (ctl.flags || []).includes("inactive") ? " inactive" : "";
          return `<div class="setting-line">
            <label title="${name}${inactive}">${name}</label>
            <input id="${id}-${name}" type="number" value="${ctl.value ?? 0}" min="${ctl.min ?? 0}" max="${ctl.max ?? 1}" step="${ctl.step ?? 1}">
            <button data-camera="${id}" data-control="${name}" disabled>设置</button>
          </div>`;
        }).join("");
        return `<div class="camera">
          <div class="camera-head"><strong>${labels[id]}</strong><span>${item.exists ? item.device : "缺失"}</span></div>
          <div class="preview"><img id="img-${id}" alt="${labels[id]} 视频帧"><span id="empty-${id}">尚未刷新视频</span></div>
          <div class="controls">${settings || `<span class="bad">${item.error || "无参数"}</span>`}</div>
        </div>`;
      }).join("");
      document.querySelectorAll("[data-camera][data-control]").forEach((button) => {
        button.disabled = !unlocked;
        button.addEventListener("click", () => set2d(button.dataset.camera, button.dataset.control));
      });
    }

    function render3d(data) {
      latest3d = data;
      const q = data.query || {};
      const intr = data.rgb_intrinsics?.parsed_message?.rgb_camera?.intrinsic || {};
      const fw = data.system_version?.message || data.system_version?.error || "-";
      $("three-d").innerHTML = `<div class="controls">
        ${rows([
          ["query", q.ok || q.success ? "可用" : (q.error || "失败"), q.ok || q.success ? "ok" : "bad"],
          ["当前 depth exposure", q.exposure],
          ["范围", `${q.exposure_range_min ?? "-"} ~ ${q.exposure_range_max ?? "-"}`],
          ["step/default", `${q.exposure_range_step ?? "-"} / ${q.exposure_range_def ?? "-"}`],
          ["RGB 内参", `fx=${intr.fx ?? "-"}, fy=${intr.fy ?? "-"}, cx=${intr.cx ?? "-"}, cy=${intr.cy ?? "-"}`],
          ["固件", fw],
        ])}
      </div>
      <div class="camera" style="margin-top: 12px;">
        <div class="camera-head"><strong>3D RGB</strong><span>/robot_vision/raw</span></div>
        <div class="preview">
          <img id="img-3d-rgb" alt="3D RGB preview" hidden>
          <span id="empty-3d-rgb">3D RGB not refreshed yet</span>
        </div>
      </div>
      <div class="camera" style="margin-top: 12px;">
        <div class="camera-head"><strong>3D IR</strong><span>/camera/ir/image</span></div>
        <div class="preview">
          <img id="img-3d-ir" alt="3D IR preview" hidden>
          <span id="empty-3d-ir">3D IR not refreshed yet</span>
        </div>
      </div>
      <div class="camera" style="margin-top: 12px;">
        <div class="camera-head"><strong>3D Depth</strong><span>/camera/depth/image_raw</span></div>
        <div class="preview">
          <img id="img-3d-depth" alt="3D Depth preview" hidden>
          <span id="empty-3d-depth">3D Depth not refreshed yet</span>
        </div>
      </div>`;
      if (q.exposure !== undefined) $("exposure3d").value = String(q.exposure);
      $("set3d").disabled = !unlocked;
    }

    async function refreshAll() {
      $("status").textContent = "刷新中...";
      const status = await api("/api/cameras/status");
      renderStatus(status);
      const twoD = await api("/api/cameras/2d/parameters");
      render2d(twoD);
      const threeD = await api("/api/cameras/3d/parameters");
      render3d(threeD);
      $("status").textContent = "已刷新";
      log("refresh", { status, twoD, threeD });
    }

    async function set2d(camera, control) {
      const input = $(`${camera}-${control}`);
      if (!unlocked || !input) return;
      if (!confirm(`确认修改 ${labels[camera]} 的 ${control} = ${input.value}？`)) return;
      const data = await api("/api/cameras/2d/setting", {
        method: "POST",
        body: JSON.stringify({ camera, control, value: Number(input.value), confirm: "CAMERA_2D_PARAM_OK" })
      });
      log("set_2d", data);
      await refreshAll();
    }

    async function set3d() {
      if (!unlocked) return;
      const exposure = Number($("exposure3d").value);
      if (!confirm(`确认设置 3D/depth exposure = ${exposure}？画面亮度会改变。`)) return;
      const data = await api("/api/cameras/3d/exposure", {
        method: "POST",
        body: JSON.stringify({ exposure, confirm: "CAMERA_3D_EXPOSURE_OK" })
      });
      log("set_3d", data);
      await refreshAll();
    }

    function refreshFrames() {
      for (const id of cameras) {
        const img = $(`img-${id}`);
        const empty = $(`empty-${id}`);
        if (!img) continue;
        img.onload = () => { img.hidden = false; if (empty) empty.hidden = true; };
        img.onerror = () => { if (empty) { empty.hidden = false; empty.textContent = "视频帧读取失败"; } };
        img.src = `/api/stream/2d/${id}.jpg?ts=${Date.now()}`;
      }
      const rgb3d = $("img-3d-rgb");
      const rgb3dEmpty = $("empty-3d-rgb");
      if (rgb3d) {
        rgb3d.onload = () => { rgb3d.hidden = false; if (rgb3dEmpty) rgb3dEmpty.hidden = true; };
        rgb3d.onerror = () => { if (rgb3dEmpty) { rgb3dEmpty.hidden = false; rgb3dEmpty.textContent = "3D RGB read failed"; } };
        rgb3d.src = `/api/stream/3d/rgb.jpg?ts=${Date.now()}`;
      }
      const ir3d = $("img-3d-ir");
      const ir3dEmpty = $("empty-3d-ir");
      if (ir3d) {
        ir3d.onload = () => { ir3d.hidden = false; if (ir3dEmpty) ir3dEmpty.hidden = true; };
        ir3d.onerror = () => { if (ir3dEmpty) { ir3dEmpty.hidden = false; ir3dEmpty.textContent = "3D IR read failed"; } };
        ir3d.src = `/api/stream/3d/ir.jpg?ts=${Date.now()}`;
      }
      const depth3d = $("img-3d-depth");
      const depth3dEmpty = $("empty-3d-depth");
      if (depth3d) {
        depth3d.onload = () => { depth3d.hidden = false; if (depth3dEmpty) depth3dEmpty.hidden = true; };
        depth3d.onerror = () => { if (depth3dEmpty) { depth3dEmpty.hidden = false; depth3dEmpty.textContent = "3D Depth read failed"; } };
        depth3d.src = `/api/stream/3d/depth.jpg?ts=${Date.now()}`;
      }
    }

    async function safeRefreshImage(id, url, emptyId, errorText) {
      const img = $(id);
      const empty = $(emptyId);
      if (!img) return;
      await new Promise((resolve) => {
        img.onload = () => { img.hidden = false; if (empty) empty.hidden = true; resolve(); };
        img.onerror = () => { if (empty) { empty.hidden = false; empty.textContent = errorText; } resolve(); };
        img.src = `${url}?ts=${Date.now()}`;
      });
    }

    async function safeRefreshFrames() {
      if (refreshFramesInFlight) return;
      refreshFramesInFlight = true;
      try {
        for (const id of cameras) {
          await safeRefreshImage(`img-${id}`, `/api/stream/2d/${id}.jpg`, `empty-${id}`, "video frame read failed");
        }
        await safeRefreshImage("img-3d-rgb", "/api/stream/3d/rgb.jpg", "empty-3d-rgb", "3D RGB read failed");
        await safeRefreshImage("img-3d-ir", "/api/stream/3d/ir.jpg", "empty-3d-ir", "3D IR read failed");
        await safeRefreshImage("img-3d-depth", "/api/stream/3d/depth.jpg", "empty-3d-depth", "3D Depth read failed");
      } finally {
        refreshFramesInFlight = false;
      }
    }

    $("refresh").addEventListener("click", () => refreshAll().catch((err) => log("refresh error", err.message)));
    $("unlock").addEventListener("click", () => {
      unlocked = !unlocked;
      $("unlock").textContent = unlocked ? "锁定参数修改" : "解锁参数修改";
      document.querySelectorAll("[data-camera][data-control]").forEach((button) => button.disabled = !unlocked);
      $("set3d").disabled = !unlocked;
    });
    $("toggle-streams").addEventListener("click", () => {
      streaming = !streaming;
      $("toggle-streams").textContent = streaming ? "停止视频刷新" : "开始视频刷新";
      if (streamTimer) clearInterval(streamTimer);
      if (streaming) {
        safeRefreshFrames();
        streamTimer = setInterval(safeRefreshFrames, SAFE_STREAM_REFRESH_MS);
      }
    });
    $("set3d").addEventListener("click", () => set3d().catch((err) => log("set_3d error", err.message)));
    refreshAll().catch((err) => { $("status").textContent = "加载失败"; log("boot error", err.message); });
  </script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "GingerCameraBridge/" + SITE_VERSION

    def log_message(self, format, *args):
        # Frame polling can exceed ten requests per second. Keep diagnostics,
        # but do not grow a multi-gigabyte access log with successful frames.
        path = getattr(self, "path", "")
        status = str(args[1]) if len(args) > 1 else ""
        if status.startswith("2") and path.startswith(("/api/stream/", "/api/mjpeg/")):
            return
        BaseHTTPRequestHandler.log_message(self, format, *args)

    def _send_bytes(self, status, body, content_type, cache_control="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _handle_error(self, exc):
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        try:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            return

    def _send_mjpeg(self, key):
        item = LIVE_CACHE.wait_after(key, -1, timeout=5.0)
        if not item or not item.get("data"):
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"ok": False, "error": "live frame unavailable"})
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        sequence = -1
        try:
            while True:
                item = LIVE_CACHE.wait_after(key, sequence, timeout=2.0)
                if not item or not item.get("data"):
                    continue
                sequence = item["sequence"]
                payload = item["data"]
                header = (
                    "--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n"
                    "X-Frame-Sequence: %d\r\nX-Captured-At: %.6f\r\n\r\n"
                    % (len(payload), sequence, item.get("captured_at", 0.0))
                ).encode("ascii")
                self.wfile.write(header)
                self.wfile.write(payload)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        profile = parse_qs(parsed.query).get("profile", [""])[0]
        try:
            if path in ("/", "/index.html"):
                self._send_bytes(HTTPStatus.OK, HTML.encode("utf-8"), "text/html; charset=utf-8")
                return
            if path == "/health":
                live = LIVE_CACHE.status()
                self._send_json(HTTPStatus.OK, {
                    "ok": any(item.get("ok") and not item.get("stale") for item in live.values()),
                    "version": SITE_VERSION,
                    "target_fps": LIVE_TARGET_FPS,
                    "streams": live,
                    "three_d_subscriptions": dict(ROS_SUBSCRIPTION_STATUS),
                    "three_d_active_sources": dict(ROS_ACTIVE_SOURCES),
                    "three_d_fallback": dict(THREE_D_FALLBACK_STATE),
                })
                return
            if path == "/api/cameras/status":
                self._send_json(HTTPStatus.OK, {"ok": True, "data": get_status()})
                return
            if path == "/api/cameras/2d/parameters":
                self._send_json(HTTPStatus.OK, {"ok": True, "data": get_all_2d_parameters()})
                return
            if path == "/api/cameras/3d/parameters":
                self._send_json(HTTPStatus.OK, {"ok": True, "data": get_3d_parameters()})
                return
            if path.startswith("/api/stream/2d/") and path.endswith(".jpg"):
                camera = path.split("/api/stream/2d/", 1)[1].split(".jpg", 1)[0]
                payload = capture_jpeg(camera)
                if profile == "wifi":
                    payload = wifi_preview_jpeg("2d:%s" % camera, payload)
                elif profile == "capture":
                    payload = wifi_capture_jpeg("2d:%s" % camera, payload)
                self._send_bytes(HTTPStatus.OK, payload, "image/jpeg", "no-cache")
                return
            if path.startswith("/api/stream/3d/") and path.endswith(".jpg"):
                stream = path.split("/api/stream/3d/", 1)[1].split(".jpg", 1)[0]
                payload = capture_3d_jpeg(stream)
                if profile == "wifi":
                    payload = wifi_preview_jpeg("3d:%s" % stream, payload)
                elif profile == "capture":
                    payload = wifi_capture_jpeg("3d:%s" % stream, payload)
                self._send_bytes(HTTPStatus.OK, payload, "image/jpeg", "no-cache")
                return
            if path.startswith("/api/mjpeg/2d/"):
                camera = path.split("/api/mjpeg/2d/", 1)[1]
                if camera not in CAMERA_2D_DEVICES:
                    raise ValueError("unknown 2D camera: %s" % camera)
                self._send_mjpeg("2d:%s" % camera)
                return
            if path.startswith("/api/mjpeg/3d/"):
                stream = path.split("/api/mjpeg/3d/", 1)[1]
                validate_3d_stream(stream)
                self._send_mjpeg("3d:%s" % stream)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})
        except Exception as exc:
            self._handle_error(exc)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
            if path == "/api/cameras/2d/setting":
                if payload.get("confirm") != "CAMERA_2D_PARAM_OK":
                    raise ValueError("missing confirmation token")
                data = set_2d_parameter(
                    str(payload.get("camera", "")),
                    str(payload.get("control", "")),
                    payload.get("value"),
                )
                self._send_json(HTTPStatus.OK, {"ok": True, "data": data})
                return
            if path == "/api/cameras/3d/exposure":
                if payload.get("confirm") != "CAMERA_3D_EXPOSURE_OK":
                    raise ValueError("missing confirmation token")
                data = set_3d_exposure(payload.get("exposure"))
                self._send_json(HTTPStatus.OK, {"ok": True, "data": data})
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})
        except Exception as exc:
            self._handle_error(exc)


def main():
    # Bind first. A duplicate launcher must fail before it can replace the
    # active ROS node with the same name and leave the HTTP owner unsubscribed.
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    start_live_capture_workers()
    print("Ginger camera bridge listening on http://%s:%d" % (HOST, PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
