#!/usr/bin/env python3
"""Latest-frame ROS1 camera bridge for the second Ginger.

Only topics that deliver fresh frames are exposed. A missing depth/2D stream
returns HTTP 503 instead of reusing another camera frame.
"""

import os
import threading
import time

import cv2
import numpy as np
import rospy
from cv_bridge import CvBridge
from flask import Flask, Response, jsonify
from sensor_msgs.msg import Image


PORT = int(os.getenv("CAMERA_BRIDGE_PORT", "8866"))
JPEG_QUALITY = int(os.getenv("JPEG_QUALITY", "78"))
MAX_AGE_S = float(os.getenv("CAMERA_MAX_AGE_S", "1.0"))
STREAMS = {
    "rgb": os.getenv("RGB_TOPIC", "/camera/rgb/image_raw"),
    "ir": os.getenv("IR_TOPIC", "/camera/ir/image"),
    "depth": os.getenv("DEPTH_TOPIC", "/camera/depth/image_raw"),
    "front": os.getenv("FRONT_TOPIC", ""),
    "sence": os.getenv("SENCE_TOPIC", ""),
    "back": os.getenv("BACK_TOPIC", ""),
}

app = Flask(__name__)
converter = CvBridge()
lock = threading.RLock()
frames = {}


def encode_frame(message, stream):
    if stream == "depth":
        depth = converter.imgmsg_to_cv2(message, desired_encoding="passthrough")
        depth = np.nan_to_num(depth.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
        positive = depth[depth > 0]
        if positive.size == 0:
            raise ValueError("depth frame has no positive samples")
        ceiling = max(1.0, float(np.percentile(positive, 98)))
        image = np.clip(depth / ceiling * 255.0, 0, 255).astype(np.uint8)
        image = cv2.applyColorMap(image, cv2.COLORMAP_TURBO)
    elif stream == "ir":
        image = converter.imgmsg_to_cv2(message, desired_encoding="passthrough")
        if len(image.shape) == 2:
            image = cv2.normalize(image, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        else:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        image = converter.imgmsg_to_cv2(message, desired_encoding="bgr8")
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return encoded.tobytes(), int(image.shape[1]), int(image.shape[0])


def callback(message, stream):
    try:
        payload, width, height = encode_frame(message, stream)
        now = time.time()
        with lock:
            previous = frames.get(stream, {})
            frames[stream] = {
                "payload": payload,
                "captured_at": now,
                "sequence": int(previous.get("sequence", 0)) + 1,
                "width": width,
                "height": height,
                "topic": STREAMS[stream],
                "error": "",
            }
    except Exception as exc:
        with lock:
            previous = frames.get(stream, {})
            previous["error"] = str(exc)
            previous["error_at"] = time.time()
            frames[stream] = previous


def stream_status(stream):
    with lock:
        item = dict(frames.get(stream, {}))
    age = None if not item.get("captured_at") else max(0.0, time.time() - item["captured_at"])
    return {
        "topic": STREAMS.get(stream, ""),
        "configured": bool(STREAMS.get(stream)),
        "ok": bool(item.get("payload")) and age is not None and age <= MAX_AGE_S,
        "sequence": int(item.get("sequence", 0)),
        "age_s": None if age is None else round(age, 3),
        "width": item.get("width"),
        "height": item.get("height"),
        "error": item.get("error", ""),
    }


@app.route("/health", methods=["GET"])
def health():
    status = {name: stream_status(name) for name in STREAMS}
    return jsonify(ok=any(item["ok"] for item in status.values()), robot_id="robot_02", streams=status)


def frame_response(stream):
    status = stream_status(stream)
    if not status["ok"]:
        return jsonify(ok=False, robot_id="robot_02", stream=stream, status=status), 503
    with lock:
        payload = frames[stream]["payload"]
    return Response(payload, mimetype="image/jpeg", headers={"Cache-Control": "no-store", "X-Frame-Sequence": str(status["sequence"])})


@app.route("/api/stream/3d/<stream>.jpg", methods=["GET"])
def frame_3d(stream):
    if stream not in {"rgb", "ir", "depth"}:
        return jsonify(ok=False, error="unknown 3D stream"), 404
    return frame_response(stream)


@app.route("/api/stream/2d/<stream>.jpg", methods=["GET"])
def frame_2d(stream):
    if stream not in {"front", "sence", "back"}:
        return jsonify(ok=False, error="unknown 2D stream"), 404
    return frame_response(stream)


if __name__ == "__main__":
    rospy.init_node("dgx_robot02_multicamera_bridge", anonymous=False, disable_signals=True)
    for name, topic in STREAMS.items():
        if topic:
            rospy.Subscriber(topic, Image, callback, callback_args=name, queue_size=1, buff_size=16 * 1024 * 1024)
    app.run(host="0.0.0.0", port=PORT, threaded=True)
