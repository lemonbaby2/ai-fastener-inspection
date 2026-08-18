import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app  # noqa: E402


class LidarSchemaTests(unittest.TestCase):
    def test_object_coordinates_are_explicitly_unavailable_without_depth(self):
        values = {
            "vision": {
                "items": {
                    "front": {
                        "updated_at": "2026-08-05T00:00:00+00:00",
                        "detections": [{"label": "person", "bbox": [10, 20, 50, 100], "confidence": 0.91}],
                    }
                }
            }
        }
        objects = app.perception_objects_from_values(values, {"camera": {"calibration": {}}})
        self.assertEqual(objects[0]["center_px"], [30.0, 60.0])
        self.assertIsNone(objects[0]["robot_xy"])
        self.assertEqual(objects[0]["coordinate_status"], "unavailable")

    def test_depth_and_calibration_project_camera_coordinates(self):
        values = {
            "vision": {
                "items": {
                    "rgb": {
                        "detections": [{"label": "cup", "bbox": [50, 40, 70, 60], "depth_m": 2.0}]
                    }
                }
            }
        }
        cfg = {"camera": {"calibration": {"fx": 100, "fy": 100, "cx": 60, "cy": 50}}}
        objects = app.perception_objects_from_values(values, cfg)
        self.assertEqual(objects[0]["coordinate_status"], "depth_calibrated")
        self.assertEqual(objects[0]["camera_xyz"]["z"], 2.0)

    def test_role_context_is_not_a_motion_unlock(self):
        store = app.RoleSessionStore()
        session = store.login("student", "s01")
        self.assertEqual(store.get(session["token"])["role"], "student")
        self.assertFalse(app.SafetyRuntime.is_stop("/api/manual/pulse", {}))


if __name__ == "__main__":
    unittest.main()
