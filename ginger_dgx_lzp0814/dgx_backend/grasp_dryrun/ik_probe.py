#!/usr/bin/env python2
# -*- coding: utf-8 -*-
"""调用 /ginger/compute_ik 做 IK dry-run（只读计算，不下发动作）。

用法（在机器人上）：
  python2 ik_probe.py /tmp/grasp_point.json

grasp_point.json: {"x": 0.4, "y": 0.2, "z": 0.5, "frame_id": "base_link",
                   "qx": 0, "qy": 0, "qz": 0, "qw": 1, "avoid_collisions": false}
"""

import json
import base64
import os
import sys

import rospy
from geometry_msgs.msg import PoseStamped
from moveit_msgs.srv import GetPositionIK, GetPositionIKRequest
from sensor_msgs.msg import JointState


def main():
    if len(sys.argv) < 2 and not os.environ.get("IK_POINT_JSON_B64"):
        print("usage: ik_probe.py <point.json>")
        return 1
    inline_point = os.environ.get("IK_POINT_JSON_B64")
    if inline_point:
        point = json.loads(base64.b64decode(inline_point))
    else:
        with open(sys.argv[1]) as handle:
            point = json.load(handle)
    rospy.init_node("ik_probe", anonymous=True)
    rospy.wait_for_service("/ginger/compute_ik", timeout=15)
    proxy = rospy.ServiceProxy("/ginger/compute_ik", GetPositionIK)
    seed = None
    try:
        seed = rospy.wait_for_message("/ginger/joint_states", JointState, timeout=8)
    except Exception:
        seed = None
    groups = point.get("groups") or ["left_arm", "right_arm"]
    default_ik_links = {
        "left_arm": "left_hand_grasp_frame",
        "right_arm": "right_hand_grasp_frame",
    }
    results = {}
    for arm in groups:
        req = GetPositionIKRequest()
        req.ik_request.group_name = arm
        req.ik_request.ik_link_name = point.get(
            "ik_link_names", {}
        ).get(arm, point.get("ik_link_name", default_ik_links.get(arm, "")))
        if not req.ik_request.ik_link_name:
            raise ValueError("missing ik_link_name for %s" % arm)
        req.ik_request.pose_stamped.header.frame_id = point.get("frame_id", "base_link")
        req.ik_request.pose_stamped.header.stamp = rospy.Time.now()
        req.ik_request.pose_stamped.pose.position.x = point["x"]
        req.ik_request.pose_stamped.pose.position.y = point["y"]
        req.ik_request.pose_stamped.pose.position.z = point["z"]
        req.ik_request.pose_stamped.pose.orientation.x = float(point.get("qx", 0.0))
        req.ik_request.pose_stamped.pose.orientation.y = float(point.get("qy", 0.0))
        req.ik_request.pose_stamped.pose.orientation.z = float(point.get("qz", 0.0))
        req.ik_request.pose_stamped.pose.orientation.w = float(point.get("qw", 1.0))
        req.ik_request.avoid_collisions = bool(point.get("avoid_collisions", False))
        req.ik_request.timeout = rospy.Duration(float(point.get("timeout_s", 5.0)))
        req.ik_request.attempts = int(point.get("attempts", 10))
        if seed is not None:
            req.ik_request.robot_state.joint_state.name = seed.name
            req.ik_request.robot_state.joint_state.position = seed.position
        try:
            resp = proxy(req)
            err = resp.error_code.val
            names = resp.solution.joint_state.name
            positions = resp.solution.joint_state.position
            results[arm] = {
                "error_code": err,
                "reachable": err == 1,
                "joints": dict(zip(names, [round(float(p), 4) for p in positions])),
            }
            print("%s error_code=%s reachable=%s joints=%d" % (arm, err, err == 1, len(names)))
        except Exception as exc:
            results[arm] = {"error": str(exc)}
            print("%s EXC %s" % (arm, exc))
    with open("/tmp/ik_result.json", "w") as handle:
        json.dump(results, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
