#!/usr/bin/env python
"""Play one calibrated vendor CSV gesture and return all controllers home."""

from __future__ import print_function

import csv
import json
import sys
import time

import rospy
from controller_manager_msgs.srv import LoadController, SwitchController
from sensor_msgs.msg import JointState
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint


CSV_PATH = sys.argv[1]
TEMPLATE = sys.argv[2]
SCALE = float(sys.argv[3])
SPEED_SCALE = float(sys.argv[4])
PREP_SEC = float(sys.argv[5])
HOLD_SEC = float(sys.argv[6])
RETURN_SEC = float(sys.argv[7])
JOINT_STATES = "/ginger/joint_states"

GROUPS = [
    ("right_arm_pos_controller", "/ginger/right_arm_pos_controller/command", True, [
        "right_shoulder_pitch", "right_shoulder_roll", "right_elbow_yaw",
        "right_elbow_pitch", "right_wrist_yaw", "right_wrist_pitch", "right_wrist_roll",
    ]),
    ("left_arm_pos_controller", "/ginger/left_arm_pos_controller/command", True, [
        "left_shoulder_pitch", "left_shoulder_roll", "left_elbow_yaw",
        "left_elbow_pitch", "left_wrist_yaw", "left_wrist_pitch", "left_wrist_roll",
    ]),
    ("head_pos_controller", "/ginger/head_pos_controller/command", False, [
        "neck_yaw", "neck_pitch", "neck_roll",
    ]),
    ("trunk_pos_controller", "/ginger/trunk_pos_controller/command", True, [
        "lumbar_yaw", "lumbar_pitch", "lumbar_roll",
    ]),
]

HEAD_ONLY_TEMPLATES = {"nod_once", "nodright", "nodleft"}


def current_positions(joints):
    msg = rospy.wait_for_message(JOINT_STATES, JointState, timeout=5.0)
    values = dict(zip(msg.name, msg.position))
    return {joint: float(values.get(joint, 0.0)) for joint in joints}


def build_trajectory(header, rows, joints, before, last_t):
    indices = [header.index(joint) for joint in joints]
    trajectory = JointTrajectory()
    trajectory.joint_names = joints
    start = JointTrajectoryPoint()
    start.positions = [before[joint] for joint in joints]
    start.time_from_start = rospy.Duration(PREP_SEC)
    trajectory.points.append(start)
    selected = rows[0::4]
    if selected[-1] is not rows[-1]:
        selected.append(rows[-1])
    end_positions = list(start.positions)
    for row in selected:
        point = JointTrajectoryPoint()
        point.positions = [before[joint] + float(row[indices[i]]) * SCALE for i, joint in enumerate(joints)]
        point.time_from_start = rospy.Duration(PREP_SEC + float(row[0]) / SPEED_SCALE)
        end_positions = list(point.positions)
        trajectory.points.append(point)
    if HOLD_SEC > 0:
        hold = JointTrajectoryPoint()
        hold.positions = end_positions
        hold.time_from_start = rospy.Duration(PREP_SEC + last_t + HOLD_SEC)
        trajectory.points.append(hold)
    reset = JointTrajectoryPoint()
    reset.positions = list(start.positions)
    reset.time_from_start = rospy.Duration(PREP_SEC + last_t + HOLD_SEC + RETURN_SEC)
    trajectory.points.append(reset)
    return trajectory


def main():
    with open(CSV_PATH, "r") as handle:
        csv_rows = list(csv.reader(handle))
    header = csv_rows[1]
    rows = csv_rows[2:]
    if not rows:
        raise RuntimeError("vendor CSV has no trajectory rows")
    last_t = float(rows[-1][0]) / SPEED_SCALE
    rospy.init_node("ginger_csv_gesture", anonymous=True)
    rospy.wait_for_service("/ginger/controller_focus_manager/load_controller")
    rospy.wait_for_service("/ginger/controller_focus_manager/switch_controller")
    load = rospy.ServiceProxy("/ginger/controller_focus_manager/load_controller", LoadController)
    switch = rospy.ServiceProxy("/ginger/controller_focus_manager/switch_controller", SwitchController)
    active = []
    summary = {"ok": False, "template": TEMPLATE, "csv": CSV_PATH, "groups": []}
    try:
        groups = GROUPS
        if TEMPLATE in HEAD_ONLY_TEMPLATES:
            groups = [group for group in GROUPS if group[0] == "head_pos_controller"]
        for controller, topic, should_activate, candidates in groups:
            joints = [joint for joint in candidates if joint in header]
            if not joints:
                continue
            if should_activate:
                try:
                    load(controller)
                except Exception:
                    pass
                switch([controller], [], 1, True, 3.0)
                active.append(controller)
            before = current_positions(joints)
            trajectory = build_trajectory(header, rows, joints, before, last_t)
            publisher = rospy.Publisher(topic, JointTrajectory, queue_size=1)
            time.sleep(0.5)
            subscribers = publisher.get_num_connections()
            for _ in range(5):
                publisher.publish(trajectory)
                time.sleep(0.1)
            summary["groups"].append({
                "controller": controller, "topic": topic, "joints": joints,
                "subscriber_count": subscribers, "point_count": len(trajectory.points),
            })
        if not summary["groups"]:
            raise RuntimeError("vendor CSV has no supported arm or trunk joints")
        if any(group["subscriber_count"] < 1 for group in summary["groups"]):
            raise RuntimeError("one or more trajectory controllers have no subscriber")
        time.sleep(PREP_SEC + last_t + HOLD_SEC + RETURN_SEC + 0.2)
        summary["ok"] = True
    except Exception as exc:
        summary["error"] = repr(exc)
    finally:
        for controller in active:
            try:
                switch([], [controller], 1, True, 3.0)
            except Exception:
                pass
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
