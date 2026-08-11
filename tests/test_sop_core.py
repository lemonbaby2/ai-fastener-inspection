import json
import tempfile
import unittest
from pathlib import Path

from sop.core import SOPDefinition, SOPStateMachine, StepROI


class SOPStateMachineTest(unittest.TestCase):
    def setUp(self):
        self.steps = (
            StepROI("S01", (0.0, 0.0, 0.3, 0.3)),
            StepROI("S02", (0.4, 0.0, 0.7, 0.3)),
            StepROI("S03", (0.7, 0.7, 1.0, 1.0)),
        )

    def test_happy_path(self):
        fsm = SOPStateMachine(self.steps, dwell_frames=1)
        self.assertEqual(fsm.update((0.1, 0.1)).kind, "step_complete")
        fsm.update(None)
        self.assertEqual(fsm.update((0.5, 0.1)).kind, "step_complete")
        fsm.update(None)
        event = fsm.update((0.8, 0.8))
        self.assertEqual(event.kind, "sop_complete")
        self.assertTrue(fsm.complete)

    def test_wrong_order_does_not_advance(self):
        fsm = SOPStateMachine(self.steps, dwell_frames=2)
        self.assertIsNone(fsm.update((0.5, 0.1)))
        event = fsm.update((0.5, 0.1))
        self.assertEqual(event.kind, "wrong_order")
        self.assertEqual(event.expected_step, "S01")
        self.assertEqual(fsm.current_index, 0)

    def test_failed_tightening_does_not_advance(self):
        fsm = SOPStateMachine(self.steps, dwell_frames=1)
        event = fsm.trigger((0.1, 0.1), tightening_ok=False)
        self.assertEqual(event.kind, "tightening_failed")
        self.assertEqual(fsm.current_index, 0)

    def test_controller_step_enforces_order(self):
        fsm = SOPStateMachine(self.steps, dwell_frames=1)
        event = fsm.trigger_step("S02", tightening_ok=True)
        self.assertEqual(event.kind, "wrong_order")
        self.assertEqual(event.expected_step, "S01")
        self.assertEqual(fsm.trigger_step("S01", True).kind, "step_complete")

    def test_unknown_controller_step_is_rejected(self):
        fsm = SOPStateMachine(self.steps, dwell_frames=1)
        event = fsm.trigger_step("S99", tightening_ok=True)
        self.assertEqual(event.kind, "unknown_step")
        self.assertEqual(fsm.current_index, 0)

    def test_waits_for_external_tightening_result(self):
        fsm = SOPStateMachine(self.steps, dwell_frames=1)
        event = fsm.update((0.1, 0.1), tightening_ok=None)
        self.assertEqual(event.kind, "awaiting_tightening")
        self.assertEqual(fsm.current_index, 0)
        event = fsm.update((0.1, 0.1), tightening_ok=True)
        self.assertEqual(event.kind, "step_complete")
        self.assertEqual(fsm.current_index, 1)

    def test_load_definition(self):
        data = {
            "station_id": "A",
            "operation_id": "B",
            "steps": [{"id": "S01", "rect": [0.1, 0.2, 0.3, 0.4]}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sop.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            definition = SOPDefinition.load(path)
        self.assertEqual(definition.station_id, "A")
        self.assertEqual(definition.steps[0].pixels(100, 200), (10, 40, 30, 80))


if __name__ == "__main__":
    unittest.main()
