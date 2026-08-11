import unittest

from sop.core import StepROI
from sop.tightening import validate_tightening


class TighteningValidationTest(unittest.TestCase):
    def setUp(self):
        self.step = StepROI(
            "S01",
            (0.0, 0.0, 1.0, 1.0),
            pset_id="P001",
            torque_min_nm=1.8,
            torque_max_nm=2.2,
            angle_min_deg=20,
            angle_max_deg=180,
        )

    def test_valid_packet(self):
        result = validate_tightening(
            self.step,
            {"step": "S01", "ok": True, "pset_id": "P001", "torque_nm": 2.0, "angle_deg": 90},
        )
        self.assertTrue(result.ok)

    def test_out_of_range_packet(self):
        result = validate_tightening(
            self.step,
            {"step": "S01", "ok": True, "pset_id": "P001", "torque_nm": 2.5, "angle_deg": 10},
        )
        self.assertFalse(result.ok)
        self.assertGreaterEqual(len(result.errors), 2)

    def test_missing_measurements_fail_closed(self):
        result = validate_tightening(self.step, {"step": "S01", "ok": True, "pset_id": "P001"})
        self.assertFalse(result.ok)


if __name__ == "__main__":
    unittest.main()
