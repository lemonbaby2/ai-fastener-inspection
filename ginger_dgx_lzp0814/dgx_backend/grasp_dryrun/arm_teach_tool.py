#!/usr/bin/env python2
# -*- coding: utf-8 -*-
"""左臂固定点示教/回放工具（绕过 IK）。

用法（机器人上，python2）：
  python2 arm_teach_tool.py status                 # 查看当前左臂 7 关节角
  python2 arm_teach_tool.py jog <idx> <delta>      # 单关节小步移动（调试/摆位，安全自检）
  python2 arm_teach_tool.py record                 # 把当前左臂关节角记录到 /tmp/teach_left_arm.json
  python2 arm_teach_tool.py play [duration]        # 回放记录的关节角（默认 3 秒）

安全：这是真实动作。操作前确认急停可触达、运动范围无人；首次回放用小步慢速。
"""

import json
import sys

import rospy
from controller_manager_msgs.srv import ListControllers, SwitchController
from sensor_msgs.msg import JointState
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

LEFT_ARM_JOINTS = [
    "left_shoulder_pitch",
    "left_shoulder_roll",
    "left_elbow_yaw",
    "left_elbow_pitch",
    "left_wrist_yaw",
    "left_wrist_pitch",
    "left_wrist_roll",
]
LEFT_FINGERS = ["left_index", "left_middle", "left_pinky", "left_ring", "left_thumb"]
CMD_TOPIC = "/ginger/left_arm_pos_controller/command"
HAND_CMD_TOPIC = "/ginger/left_hand_pos_controller/command"
TEACH_FILE = "/tmp/teach_left_arm.json"
CONTROLLER_NAME = "left_arm_pos_controller"
STOP_CONTROLLER_NAME = "unlimit_left_arm_pos_controller"


def ensure_controller():
    """确保左臂位置控制器处于 running（否则轨迹命令不会执行）。"""
    rospy.wait_for_service("/ginger/controller_focus_manager/list_controllers", timeout=8)
    rospy.wait_for_service("/ginger/controller_focus_manager/switch_controller", timeout=8)
    list_proxy = rospy.ServiceProxy("/ginger/controller_focus_manager/list_controllers", ListControllers)
    states = {c.name: c.state for c in list_proxy().controller}
    if states.get(CONTROLLER_NAME) != "running":
        sw = rospy.ServiceProxy("/ginger/controller_focus_manager/switch_controller", SwitchController)
        try:
            stop = [STOP_CONTROLLER_NAME] if states.get(STOP_CONTROLLER_NAME) == "running" else []
            ok = sw([CONTROLLER_NAME], stop, 2, True, 5.0).ok
            print("STARTED %s ok=%s" % (CONTROLLER_NAME, ok))
        except Exception as exc:
            print("WARN switch_controller:", exc)
    else:
        print("controller already running")


def current_joints():
    js = rospy.wait_for_message("/ginger/joint_states", JointState, timeout=8)
    values = dict(zip(js.name, js.position))
    return [float(values.get(j, 0.0)) for j in LEFT_ARM_JOINTS]


def publish_positions(positions, duration):
    pub = rospy.Publisher(CMD_TOPIC, JointTrajectory, queue_size=1)
    rospy.sleep(0.5)
    msg = JointTrajectory()
    msg.joint_names = LEFT_ARM_JOINTS
    pt = JointTrajectoryPoint()
    pt.positions = positions
    pt.time_from_start = rospy.Duration(duration)
    msg.points.append(pt)
    pub.publish(msg)


def fmt(vals):
    return dict(zip(LEFT_ARM_JOINTS, [round(v, 4) for v in vals]))


def status():
    print("CURRENT", fmt(current_joints()))


def jog(index, delta):
    ensure_controller()
    vals = current_joints()
    vals[index] += delta
    publish_positions(vals, 1.0)
    print("JOG %s %+.4f -> %.4f" % (LEFT_ARM_JOINTS[index], delta, vals[index]))
    print("NOW", fmt(vals))


def record():
    vals = current_joints()
    js = rospy.wait_for_message("/ginger/joint_states", JointState, timeout=8)
    d = dict(zip(js.name, js.position))
    fingers = [float(d.get(j, 0.0)) for j in LEFT_FINGERS]
    json.dump({"joints": LEFT_ARM_JOINTS + LEFT_FINGERS,
               "positions": vals + fingers},
              open(TEACH_FILE, "w"), indent=1)
    print("RECORDED arm", fmt(vals))
    print("FINGERS", dict(zip(LEFT_FINGERS, [round(v, 4) for v in fingers])))
    print("SAVED", TEACH_FILE)


def play(duration):
    ensure_controller()
    data = json.load(open(TEACH_FILE))
    arm_pos = data["positions"][:len(LEFT_ARM_JOINTS)]
    publish_positions(arm_pos, duration)
    if len(data["positions"]) > len(LEFT_ARM_JOINTS):
        finger_pos = data["positions"][len(LEFT_ARM_JOINTS):]
        pub = rospy.Publisher(HAND_CMD_TOPIC, JointTrajectory, queue_size=1)
        rospy.sleep(0.5)
        msg = JointTrajectory(); msg.joint_names = LEFT_FINGERS
        pt = JointTrajectoryPoint(); pt.positions = finger_pos
        pt.time_from_start = rospy.Duration(duration)
        msg.points.append(pt)
        pub.publish(msg)
    print("PLAYED", dict(zip(data["joints"], [round(v, 4) for v in data["positions"]])),
          "dur", duration)


def main():
    rospy.init_node("arm_teach_tool", anonymous=True)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        status()
    elif cmd == "jog":
        jog(int(sys.argv[2]), float(sys.argv[3]))
    elif cmd == "record":
        record()
    elif cmd == "play":
        play(float(sys.argv[2]) if len(sys.argv) > 2 else 3.0)
    else:
        print("usage: arm_teach_tool.py status|jog <idx> <delta>|record|play [duration]")


if __name__ == "__main__":
    main()
