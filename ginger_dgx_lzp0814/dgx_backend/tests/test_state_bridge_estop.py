import sys
import struct
import types
import unittest


def _install_ros_stubs():
    grp = types.ModuleType("grp")
    grp.getgrgid = lambda _gid: types.SimpleNamespace(gr_name="dialout")
    sys.modules.setdefault("grp", grp)

    pwd = types.ModuleType("pwd")
    pwd.getpwuid = lambda _uid: types.SimpleNamespace(pw_name="ginger")
    sys.modules.setdefault("pwd", pwd)

    rospy = types.ModuleType("rospy")
    rospy.get_param = lambda *_args: False
    rospy.get_published_topics = lambda: []
    sys.modules.setdefault("rospy", rospy)

    for package, names in {
        "nav_msgs.msg": ("OccupancyGrid", "Odometry"),
        "sensor_msgs.msg": ("JointState", "LaserScan"),
        "std_msgs.msg": ("Bool", "Empty"),
        "tf2_msgs.msg": ("TFMessage",),
        "cloud_robot_msgs.msg": ("RobotStatus",),
    }.items():
        module = types.ModuleType(package)
        for name in names:
            setattr(module, name, type(name, (), {}))
        sys.modules.setdefault(package, module)


_install_ros_stubs()
from robot_side import ginger_state_bridge as bridge  # noqa: E402

bridge.os.getgroups = lambda: []
bridge.os.getuid = lambda: 1000


class StateBridgeEstopTests(unittest.TestCase):
    @staticmethod
    def advertise_estop_source(cache, source="/EStop"):
        cache.topics = {
            "received_at": bridge.wall_time(),
            "source": "ros_master",
            "items": [{"name": source, "type": "std_msgs/Bool"}],
        }

    def test_clear_estop_remains_valid_while_a_source_is_advertised(self):
        cache = bridge.StateCache()
        self.advertise_estop_source(cache)
        message = type("BoolMessage", (), {"data": False})()
        cache.update_estop(message)
        cache.safety["soft_estop_received_at"] -= 3600.0

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], False)
        self.assertTrue(safety["soft_estop_valid"])
        self.assertEqual(safety["soft_estop_source"], "/EStop")
        self.assertIsNone(safety["soft_estop_ttl_s"])
        self.assertFalse(safety["soft_estop_latched"])

    def test_estop_defaults_to_unknown_until_a_message_arrives(self):
        safety = bridge.StateCache().snapshot()["safety"]
        self.assertEqual(safety["soft_estop"], "unknown")
        self.assertFalse(safety["soft_estop_valid"])

    def test_running_robot_status_is_a_fresh_clear_estop_signal(self):
        cache = bridge.StateCache()
        self.advertise_estop_source(cache, "/ginger/status_monitor/robot_status")
        message = type("RobotStatusMessage", (), {"state": 4, "msg": "RUNNING"})()
        cache.update_robot_status(message)

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], False)
        self.assertTrue(safety["soft_estop_valid"])
        self.assertEqual(safety["soft_estop_source"], "/ginger/status_monitor/robot_status")
        self.assertIsNone(safety["soft_estop_ttl_s"])

    def test_running_robot_status_explicitly_clears_latched_estop(self):
        cache = bridge.StateCache()
        self.advertise_estop_source(cache, "/ginger/status_monitor/robot_status")
        cache.update_estop(type("BoolMessage", (), {"data": True})())
        cache.update_robot_status(type("RobotStatusMessage", (), {"state": 4})())

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], False)
        self.assertEqual(safety["soft_estop_source"], "/ginger/status_monitor/robot_status")

    def test_internal_estop_signal_is_supported_as_direct_source(self):
        cache = bridge.StateCache()
        self.advertise_estop_source(cache, "/ginger/estop")
        cache.update_estop(type("BoolMessage", (), {"data": False})(), "/ginger/estop")

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], False)
        self.assertTrue(safety["soft_estop_valid"])
        self.assertEqual(safety["soft_estop_source"], "/ginger/estop")
        self.assertIsNone(safety["soft_estop_ttl_s"])

    def test_anymsg_robot_status_decodes_running_state(self):
        cache = bridge.StateCache()
        self.advertise_estop_source(cache, "/ginger/status_monitor/robot_status")
        raw = struct.pack("<iI", 4, 7) + b"RUNNING"
        cache.update_robot_status_anymsg(type("AnyMessage", (), {"_buff": raw})())

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], False)
        self.assertTrue(safety["soft_estop_valid"])
        self.assertEqual(safety["soft_estop_source"], "/ginger/status_monitor/robot_status")

    def test_triggered_estop_stays_valid_when_sources_disappear(self):
        cache = bridge.StateCache()
        cache.update_estop(type("BoolMessage", (), {"data": True})())
        cache.safety["soft_estop_received_at"] -= 3600.0

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], True)
        self.assertTrue(safety["soft_estop_valid"])
        self.assertTrue(safety["soft_estop_latched"])

    def test_clear_estop_is_invalid_when_all_sources_disappear(self):
        cache = bridge.StateCache()
        cache.update_estop(type("BoolMessage", (), {"data": False})())
        cache.topics = {"received_at": bridge.wall_time(), "source": "ros_master", "items": []}

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], False)
        self.assertFalse(safety["soft_estop_valid"])

    def test_clear_estop_is_invalid_when_topic_summary_expires(self):
        cache = bridge.StateCache()
        self.advertise_estop_source(cache)
        cache.update_estop(type("BoolMessage", (), {"data": False})())
        cache.topics["received_at"] -= bridge.TOPIC_SUMMARY_TTL_S + 1.0

        self.assertFalse(cache.snapshot()["safety"]["soft_estop_valid"])

    def test_resume_true_explicitly_clears_latched_estop(self):
        cache = bridge.StateCache()
        self.advertise_estop_source(cache, "/ginger/resume")
        cache.update_estop(type("BoolMessage", (), {"data": True})())
        cache.update_resume(type("BoolMessage", (), {"data": True})())

        safety = cache.snapshot()["safety"]
        self.assertIs(safety["soft_estop"], False)
        self.assertTrue(safety["soft_estop_valid"])
        self.assertEqual(safety["soft_estop_source"], "/ginger/resume")

    def test_resume_false_does_not_clear_latched_estop(self):
        cache = bridge.StateCache()
        cache.update_estop(type("BoolMessage", (), {"data": True})())
        cache.update_resume(type("BoolMessage", (), {"data": False})())

        self.assertIs(cache.snapshot()["safety"]["soft_estop"], True)


if __name__ == "__main__":
    unittest.main()
