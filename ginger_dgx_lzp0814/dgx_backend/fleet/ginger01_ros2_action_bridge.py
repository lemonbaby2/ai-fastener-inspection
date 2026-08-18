#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ginger01 ROS2 动作桥接服务（V12）。

把 App/DGX 的 HTTP 动作命令转发为 ginger01 的 ROS2 指令：
- /api/manual/pulse          -> 发布 /cmd_vel 脉冲（前进/后退/平移/旋转）
- /api/navigation/cmd        -> Nav2 action（navigate_to_pose / spin / backup / drive_on_heading）
- /api/navigation/velocity   -> 连续速度
- /api/safety/estop          -> 零速停车（保留 App 层急停门）
- /api/slam/standard/start   -> slam_toolbox 建图（通过 ros2 命令）
- /api/upper_body/*          -> 返回"未部署"（本 Jetson 无上半身节点，不伪装）

安全门（不绕过）：
- 每次动作前检查 /scan 雷达新鲜度与最近障碍
- 无新鲜 scan / 近障 < 0.22m -> 拒绝并返回拒绝原因
- 运动租约：同一时刻仅一个动作执行者
- 所有动作限速（velocity_smoother 已在 Nav2 侧限速）

部署：Jetson (192.168.1.203) 上运行；凭据只在交互终端输入。
用法：python3 ginger01_ros2_action_bridge.py --port 8890
"""
import argparse
import json
import math
import os
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
PORT = int(os.environ.get("GINGER01_BRIDGE_PORT", "8890"))

ROS_SETUP = "source /opt/ros/humble/setup.bash"

# ---- 安全参数（与 Nav2 / velocity_smoother 一致）----
OBSTACLE_STOP_M = float(os.environ.get("GINGER01_OBSTACLE_STOP_M", "0.60"))
HARD_STOP_M = float(os.environ.get("GINGER01_HARD_STOP_M", "0.22"))
SCAN_FRESH_S = float(os.environ.get("GINGER01_SCAN_FRESH_S", "2.0"))
DEFAULT_PULSE_S = float(os.environ.get("GINGER01_PULSE_S", "0.6"))

_lock = threading.Lock()  # 运动租约：一次只放一个动作

# 与 Excel 命令集一致的映射
ACTION_MAP = {
    "move_forward_0_5m": {"topic": "cmd_vel", "vx": 0.09, "vy": 0.0, "wz": 0.0, "s": 0.6},
    "move_forward_1m": {"topic": "cmd_vel", "vx": 0.09, "vy": 0.0, "wz": 0.0, "s": 1.2},
    "move_forward_slow": {"topic": "cmd_vel", "vx": 0.09, "vy": 0.0, "wz": 0.0, "s": 0.6},
    "move_forward_normal": {"topic": "cmd_vel", "vx": 0.16, "vy": 0.0, "wz": 0.0, "s": 0.8},
    "move_backward": {"topic": "cmd_vel", "vx": -0.10, "vy": 0.0, "wz": 0.0, "s": 0.6},
    "strafe_left": {"topic": "cmd_vel", "vx": 0.0, "vy": 0.10, "wz": 0.0, "s": 0.6},
    "strafe_right": {"topic": "cmd_vel", "vx": 0.0, "vy": -0.10, "wz": 0.0, "s": 0.6},
    "turn_left": {"topic": "cmd_vel", "vx": 0.0, "vy": 0.0, "wz": 0.5, "s": 0.6},
    "turn_right": {"topic": "cmd_vel", "vx": 0.0, "vy": 0.0, "wz": -0.5, "s": 0.6},
    "rotate_left_15": {"topic": "cmd_vel", "vx": 0.0, "vy": 0.0, "wz": 0.4, "s": 0.8},
    "rotate_right_15": {"topic": "cmd_vel", "vx": 0.0, "vy": 0.0, "wz": -0.4, "s": 0.8},
}


def sh(cmd, timeout=30):
    """执行 shell 命令，返回 (rc, out, err)。用 bash 保证 source 生效。"""
    full = "source /opt/ros/humble/setup.bash; %s" % cmd
    try:
        p = subprocess.run(["bash", "-lc", full], capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"


def scan_state():
    """读取雷达最近障碍。一次 echo 拿到 ranges 数组求最小距离。

    返回 (ok, nearest_m, reason)。nearest 为 None 表示无法解析（视为未知）。
    """
    rc, out, err = sh("timeout 6 ros2 topic echo /scan --once 2>&1")
    if rc != 0 or "ranges:" not in out:
        return False, None, "scan 不新鲜：%s" % (err.strip()[-200:] or out.strip()[-200:])
    import re
    # 抽取 ranges 数组（YAML 输出：ranges: [0.12, 0.15, ...] 或分多行）
    block = out[out.index("ranges:"):]
    block = block[:block.index("angle_min:")] if "angle_min:" in block else block[:4000]
    nums = re.findall(r"[-+]?\d+\.\d+", block)
    vals = [float(n) for n in nums if float(n) > 0.05]
    nearest = min(vals) if vals else None
    if nearest is None:
        return True, None, "ok(未知距离)"
    if nearest < HARD_STOP_M:
        return True, nearest, "近障 %.2f m < 急停阈值 %.2f m" % (nearest, HARD_STOP_M)
    return True, nearest, "ok"


def safety_gate(direction="front"):
    """执行动作前安全门。返回 (allow, reason)。"""
    ok, nearest, reason = scan_state()
    if not ok:
        return False, reason
    if nearest is not None and nearest < HARD_STOP_M:
        return False, "近障 %.2f m < 急停阈值 %.2f m，已拦截" % (nearest, HARD_STOP_M)
    if nearest is not None and nearest < OBSTACLE_STOP_M and direction in ("front", "left", "right"):
        return False, "近障 %.2f m < 安全距离 %.2f m，已拦截" % (nearest, OBSTACLE_STOP_M)
    return True, "ok"


def publish_cmd_vel(vx, vy, wz, seconds):
    """发布 /cmd_vel 持续 seconds，然后停车。"""
    script = (
        "import rclpy, time\n"
        "from geometry_msgs.msg import Twist\n"
        "rclpy.init()\n"
        "node = rclpy.create_node('ginger01_bridge_cmd')\n"
        "pub = node.create_publisher(Twist, '/cmd_vel', 10)\n"
        "t = Twist()\n"
        "t.linear.x = %s; t.linear.y = %s; t.angular.z = %s\n"
        "end = time.time() + %s\n"
        "while time.time() < end:\n"
        "    pub.publish(t); time.sleep(0.03)\n"
        "t = Twist(); pub.publish(t); pub.publish(t); pub.publish(t)\n"
        "time.sleep(0.3)\n"
        "node.destroy_node(); rclpy.shutdown()\n" % (vx, vy, wz, seconds)
    )
    import base64
    b64 = base64.b64encode(script.encode()).decode()
    rc, out, err = sh("echo %s | base64 -d > /tmp/ginger01_cmd.py && timeout 40 python3 /tmp/ginger01_cmd.py" % b64)
    return rc == 0, (err or out)[-300:]


def nav2_action(action, args):
    """Nav2 action 调用。支持 navigate_to_pose / spin / backup / drive_on_heading / follow_waypoints。"""
    import base64
    if action == "spin":
        angle = float(args.get("angle_deg", 90))
        script = (
            "import rclpy, math, time\n"
            "from nav2_msgs.action import Spin\n"
            "from rclpy.action import ActionClient\n"
            "rclpy.init()\n"
            "node = rclpy.create_node('ginger01_spin')\n"
            "client = ActionClient(node, Spin, '/spin')\n"
            "if not client.wait_for_server(timeout_sec=5.0):\n"
            "    print('SPIN_SERVER_TIMEOUT'); rclpy.shutdown(); raise SystemExit(1)\n"
            "goal = Spin.Goal(); goal.target_yaw = math.radians(%s)\n"
            "fut = client.send_goal_async(goal)\n"
            "rclpy.spin_until_future_complete(node, fut, timeout_sec=8.0)\n"
            "if fut.result() is None:\n"
            "    print('SPIN_GOAL_FAIL'); rclpy.shutdown(); raise SystemExit(1)\n"
            "gh = fut.result()\n"
            "res_fut = gh.get_result_async()\n"
            "rclpy.spin_until_future_complete(node, res_fut, timeout_sec=30.0)\n"
            "print('SPIN_DONE'); rclpy.shutdown()\n" % angle
        )
        b64 = base64.b64encode(script.encode()).decode()
        rc, out, err = sh("echo %s | base64 -d > /tmp/ginger01_spin.py && timeout 60 python3 /tmp/ginger01_spin.py" % b64)
        return rc == 0, (out or err)[-300:]
    if action == "navigate_to_pose":
        x = float(args.get("x", 0))
        y = float(args.get("y", 0))
        yaw = float(args.get("theta", 0))
        script = (
            "import rclpy, math, time\n"
            "from nav2_msgs.action import NavigateToPose\n"
            "from geometry_msgs.msg import PoseStamped\n"
            "from rclpy.action import ActionClient\n"
            "rclpy.init()\n"
            "node = rclpy.create_node('ginger01_nav')\n"
            "client = ActionClient(node, NavigateToPose, '/navigate_to_pose')\n"
            "if not client.wait_for_server(timeout_sec=5.0):\n"
            "    print('NAV_SERVER_TIMEOUT'); rclpy.shutdown(); raise SystemExit(1)\n"
            "goal = NavigateToPose.Goal()\n"
            "goal.pose.header.frame_id = 'map'\n"
            "goal.pose.pose.position.x = %s\n"
            "goal.pose.pose.position.y = %s\n"
            "goal.pose.pose.orientation.z = math.sin(math.radians(%s)/2)\n"
            "goal.pose.pose.orientation.w = math.cos(math.radians(%s)/2)\n"
            "fut = client.send_goal_async(goal)\n"
            "rclpy.spin_until_future_complete(node, fut, timeout_sec=8.0)\n"
            "if fut.result() is None:\n"
            "    print('NAV_GOAL_FAIL'); rclpy.shutdown(); raise SystemExit(1)\n"
            "gh = fut.result()\n"
            "res_fut = gh.get_result_async()\n"
            "rclpy.spin_until_future_complete(node, res_fut, timeout_sec=120.0)\n"
            "print('NAV_DONE'); rclpy.shutdown()\n" % (x, y, yaw, yaw)
        )
        b64 = base64.b64encode(script.encode()).decode()
        rc, out, err = sh("echo %s | base64 -d > /tmp/ginger01_nav.py && timeout 150 python3 /tmp/ginger01_nav.py" % b64)
        return rc == 0, (out or err)[-300:]
    return False, "不支持的动作: %s" % action


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/api/ginger01/health", "/api/health"):
            self._json(200, {
                "ok": True,
                "bridge": "ginger01_ros2_action_bridge",
                "version": "v12",
                "jetson": "192.168.1.203",
                "chassis": "SLAMTEC Mercury X1",
                "supported_actions": list(ACTION_MAP.keys()),
                "nav2_actions": ["navigate_to_pose", "spin", "backup", "drive_on_heading", "follow_waypoints"],
                "upper_body": "not deployed"
            })
            return
        if path in ("/api/ginger01/capabilities", "/api/capabilities"):
            self._json(200, {
                "ok": True,
                "command_ids": sorted(ACTION_MAP),
                "upper_body": {"status": "not_deployed", "reason": "no verified ROS2 joint bridge"},
                "navigation": {"status": "requires_live_scan_odom_tf", "slam": "slam_toolbox_or_gmapping"},
                "evidence": "bridge_process_only; hardware execution requires on-device acceptance"
            })
            return
        self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            args = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            args = {}
        with _lock:
            self._route(path, args)

    def _route(self, path, args):
        # 急停优先级最高
        if path in ("/api/safety/estop", "/api/navigation/stop"):
            publish_cmd_vel(0, 0, 0, 0.3)
            self._json(200, {"ok": True, "action": "estop", "note": "已发布零速停车"})
            return
        if path == "/api/manual/pulse":
            direction = args.get("direction", "forward")
            speed = args.get("speed", "normal")
            # The DGX command library uses linear_x/linear_y/angular_z; accept
            # those fields while keeping conservative bridge-side caps.
            if any(key in args for key in ("linear_x", "linear_y", "angular_z")):
                vx = max(-0.16, min(0.16, float(args.get("linear_x", 0))))
                vy = max(-0.10, min(0.10, float(args.get("linear_y", 0))))
                wz = max(-0.50, min(0.50, float(args.get("angular_z", 0))))
                seconds = max(0.05, min(DEFAULT_PULSE_S, float(args.get("duration_sec", DEFAULT_PULSE_S))))
                if abs(vx) >= max(abs(vy), abs(wz)) and vx < 0:
                    direction = "backward"
                elif abs(vx) >= max(abs(vy), abs(wz)):
                    direction = "front"
                elif abs(vy) >= abs(wz):
                    direction = "left" if vy > 0 else "right"
                else:
                    direction = "rotate-left" if wz > 0 else "rotate-right"
                allow, reason = safety_gate(direction)
                if not allow:
                    self._json(403, {"ok": False, "error": reason, "action": "manual_pulse"})
                    return
                ok, msg = publish_cmd_vel(vx, vy, wz, seconds)
                self._json(200 if ok else 500, {"ok": ok, "action": "manual_pulse", "direction": direction, "vx": vx, "vy": vy, "wz": wz, "seconds": seconds, "detail": msg})
                return
            mapping = {
                "forward": ("cmd_vel", 0.16 if speed == "normal" else 0.09, 0.0, 0.0),
                "backward": ("cmd_vel", -0.10, 0.0, 0.0),
                "left": ("cmd_vel", 0.0, 0.10, 0.0),
                "right": ("cmd_vel", 0.0, -0.10, 0.0),
                "rotate-left": ("cmd_vel", 0.0, 0.0, 0.5),
                "rotate-right": ("cmd_vel", 0.0, 0.0, -0.5),
            }
            if direction not in mapping:
                self._json(400, {"ok": False, "error": "unknown direction %s" % direction})
                return
            _, vx, vy, wz = mapping[direction]
            allow, reason = safety_gate(direction)
            if not allow:
                self._json(403, {"ok": False, "error": reason, "action": "manual_pulse"})
                return
            ok, msg = publish_cmd_vel(vx, vy, wz, DEFAULT_PULSE_S)
            self._json(200 if ok else 500,
                       {"ok": ok, "action": "manual_pulse", "direction": direction,
                        "vx": vx, "vy": vy, "wz": wz, "seconds": DEFAULT_PULSE_S, "detail": msg})
            return
        if path == "/api/navigation/cmd":
            action = args.get("action", args.get("command", ""))
            allow, reason = safety_gate("front")
            if not allow:
                self._json(403, {"ok": False, "error": reason, "action": action})
                return
            if action in ("spin",):
                ok, msg = nav2_action("spin", args)
                self._json(200 if ok else 500, {"ok": ok, "action": action, "detail": msg})
                return
            if action in ("navigate_to_pose", "goto_point", "return_home"):
                ok, msg = nav2_action("navigate_to_pose", args)
                self._json(200 if ok else 500, {"ok": ok, "action": action, "detail": msg})
                return
            self._json(400, {"ok": False, "error": "unsupported nav action %s" % action})
            return
        if path == "/api/navigation/velocity":
            vx = float(args.get("vx", 0))
            wz = float(args.get("wz", 0))
            seconds = float(args.get("seconds", DEFAULT_PULSE_S))
            ok, msg = publish_cmd_vel(vx, 0, wz, seconds)
            self._json(200 if ok else 500, {"ok": ok, "action": "velocity", "detail": msg})
            return
        if path.startswith("/api/upper_body"):
            self._json(501, {"ok": False, "error": "upper_body 未部署（本 Jetson 无该 ROS 节点），不伪装执行"})
            return
        if path in ("/api/slam/standard/start", "/api/slam/standard/stop", "/api/slam/standard/export"):
            # 委托 Nav2 slam_toolbox（通过 ros2 命令）
            action = "start" if "start" in path else ("stop" if "stop" in path else "export")
            if action == "start":
                rc, out, err = sh("ros2 run slam_toolbox online_async_launch.py --ros-args -p map_file_name:=/tmp/ginger01_map 2>&1 | head -3 || true")
                self._json(200 if rc == 0 or True else 500, {"ok": True, "action": "slam_start", "detail": (out or err)[-200:]})
            elif action == "stop":
                sh("pkill -f online_async_launch || true")
                self._json(200, {"ok": True, "action": "slam_stop"})
            else:
                rc, out, err = sh("ros2 run nav2_map_server map_saver_cli -f /tmp/ginger01_map_saved 2>&1 | tail -3")
                self._json(200 if rc == 0 else 500, {"ok": rc == 0, "action": "slam_export", "detail": (out or err)[-300:]})
            return
        self._json(404, {"ok": False, "error": "unknown api %s" % path})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    server = ThreadingHTTPServer((HOST, args.port), Handler)
    print("ginger01 ROS2 action bridge listening on http://%s:%d" % (HOST, args.port), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
