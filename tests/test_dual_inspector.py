import unittest

from models.dual_inspector import DetectionSnapshot, DualModelQCGate


class DualModelQCGateTest(unittest.TestCase):
    @staticmethod
    def fill(gate, primary, secondary, frames=5):
        for _ in range(frames):
            gate.observe(DetectionSnapshot(primary), DetectionSnapshot(secondary))

    def test_pass_requires_both_models(self):
        gate = DualModelQCGate(window_frames=5, min_frames=5)
        self.fill(gate, {"Nut": 3}, {"Nut": 3})
        decision = gate.decide(3, ("Nut",), ("Inverted nut",))
        self.assertEqual(decision.status, "PASS")

    def test_disagreement_is_hold(self):
        gate = DualModelQCGate(window_frames=5, min_frames=5)
        self.fill(gate, {"Nut": 3}, {"Nut": 2})
        decision = gate.decide(3, ("Nut",), ("Inverted nut",))
        self.assertEqual(decision.status, "HOLD")

    def test_both_missing_is_fail(self):
        gate = DualModelQCGate(window_frames=5, min_frames=5)
        self.fill(gate, {"Nut": 2}, {"Nut": 2})
        decision = gate.decide(3, ("Nut",), ("Inverted nut",))
        self.assertEqual(decision.status, "FAIL")

    def test_stable_defect_from_either_model_fails(self):
        gate = DualModelQCGate(window_frames=5, min_frames=5, defect_ratio=0.6)
        for index in range(5):
            secondary = {"Nut": 3, "Inverted nut": 1} if index < 3 else {"Nut": 3}
            gate.observe(DetectionSnapshot({"Nut": 3}), DetectionSnapshot(secondary))
        decision = gate.decide(3, ("Nut",), ("Inverted nut",))
        self.assertEqual(decision.status, "FAIL")

    def test_insufficient_frames_holds(self):
        gate = DualModelQCGate(window_frames=5, min_frames=5)
        self.fill(gate, {"Nut": 3}, {"Nut": 3}, frames=2)
        self.assertEqual(gate.decide(3, ("Nut",), ()).status, "HOLD")


if __name__ == "__main__":
    unittest.main()
