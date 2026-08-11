"""Pure SOP state and ROI logic with no camera or model dependency."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class StepROI:
    step_id: str
    rect: tuple[float, float, float, float]
    label: str = ""
    pset_id: str = ""
    torque_min_nm: float | None = None
    torque_max_nm: float | None = None
    angle_min_deg: float | None = None
    angle_max_deg: float | None = None

    def __post_init__(self):
        x1, y1, x2, y2 = self.rect
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            raise ValueError(
                f"ROI {self.step_id!r} must be normalized [x1,y1,x2,y2]: {self.rect}"
            )
        if self.torque_min_nm is not None and self.torque_max_nm is not None and self.torque_min_nm > self.torque_max_nm:
            raise ValueError(f"ROI {self.step_id!r} torque minimum exceeds maximum")
        if self.angle_min_deg is not None and self.angle_max_deg is not None and self.angle_min_deg > self.angle_max_deg:
            raise ValueError(f"ROI {self.step_id!r} angle minimum exceeds maximum")

    def contains(self, point: tuple[float, float]) -> bool:
        x, y = point
        x1, y1, x2, y2 = self.rect
        return x1 <= x <= x2 and y1 <= y <= y2

    def pixels(self, width: int, height: int) -> tuple[int, int, int, int]:
        x1, y1, x2, y2 = self.rect
        return (
            round(x1 * width),
            round(y1 * height),
            round(x2 * width),
            round(y2 * height),
        )


@dataclass(frozen=True)
class SOPDefinition:
    station_id: str
    operation_id: str
    steps: tuple[StepROI, ...]
    tool_classes: tuple[str, ...] = ("tool_tip",)
    normal_fastener_classes: tuple[str, ...] = ("Nut",)
    defect_classes: tuple[str, ...] = ("Small nut", "Big nut", "Inverted nut")
    expected_fasteners: int = 0
    line_id: str = ""
    product_model: str = ""
    recipe_id: str = ""
    sop_version: str = ""

    @classmethod
    def load(cls, path: str | Path) -> "SOPDefinition":
        config = json.loads(Path(path).read_text(encoding="utf-8"))
        steps = tuple(
            StepROI(
                step_id=str(item["id"]),
                label=str(item.get("label", item["id"])),
                rect=tuple(float(value) for value in item["rect"]),
                pset_id=str(item.get("pset_id", "")),
                torque_min_nm=(float(item["torque_min_nm"]) if item.get("torque_min_nm") is not None else None),
                torque_max_nm=(float(item["torque_max_nm"]) if item.get("torque_max_nm") is not None else None),
                angle_min_deg=(float(item["angle_min_deg"]) if item.get("angle_min_deg") is not None else None),
                angle_max_deg=(float(item["angle_max_deg"]) if item.get("angle_max_deg") is not None else None),
            )
            for item in config["steps"]
        )
        if not steps:
            raise ValueError("SOP configuration must contain at least one step")
        ids = [step.step_id for step in steps]
        if len(set(ids)) != len(ids):
            raise ValueError(f"SOP step IDs must be unique: {ids}")
        expected_fasteners = int(config.get("expected_fasteners", 0))
        if expected_fasteners < 0:
            raise ValueError("expected_fasteners cannot be negative")
        return cls(
            station_id=str(config.get("station_id", "JETSON-01")),
            operation_id=str(config.get("operation_id", "FASTENER-SOP")),
            steps=steps,
            tool_classes=tuple(config.get("tool_classes", ["tool_tip"])),
            normal_fastener_classes=tuple(config.get("normal_fastener_classes", ["Nut"])),
            defect_classes=tuple(
                config.get("defect_classes", ["Small nut", "Big nut", "Inverted nut"])
            ),
            expected_fasteners=expected_fasteners,
            line_id=str(config.get("line_id", "")),
            product_model=str(config.get("product_model", "")),
            recipe_id=str(config.get("recipe_id", "")),
            sop_version=str(config.get("sop_version", "")),
        )


@dataclass(frozen=True)
class SOPEvent:
    kind: str
    step_id: str | None
    expected_step: str | None
    message: str


class SOPStateMachine:
    """Enforce an ordered list of ROI operations.

    Automatic tool detections must remain in an ROI for ``dwell_frames``.
    Once accepted, the same ROI is latched until the point leaves it. This
    prevents one stationary detection from producing repeated events.
    """

    def __init__(self, steps: Iterable[StepROI], dwell_frames: int = 5):
        self.steps = tuple(steps)
        if not self.steps:
            raise ValueError("At least one SOP step is required")
        if dwell_frames < 1:
            raise ValueError("dwell_frames must be at least 1")
        self.dwell_frames = dwell_frames
        self.reset()

    @property
    def complete(self) -> bool:
        return self.current_index >= len(self.steps)

    @property
    def expected_step(self) -> StepROI | None:
        return None if self.complete else self.steps[self.current_index]

    @property
    def completed_ids(self) -> tuple[str, ...]:
        return tuple(step.step_id for step in self.steps[: self.current_index])

    def reset(self) -> SOPEvent:
        self.current_index = 0
        self._candidate_id = None
        self._candidate_frames = 0
        self._latched_id = None
        return SOPEvent("reset", None, self.steps[0].step_id, "SOP reset")

    def roi_at(self, point: tuple[float, float] | None) -> StepROI | None:
        if point is None:
            return None
        return next((step for step in self.steps if step.contains(point)), None)

    def update(
        self,
        point: tuple[float, float] | None,
        tightening_ok: bool | None = True,
    ) -> SOPEvent | None:
        """Process one normalized tool point from the current video frame."""
        roi = self.roi_at(point)
        roi_id = roi.step_id if roi else None

        if roi_id is None:
            self._candidate_id = None
            self._candidate_frames = 0
            self._latched_id = None
            return None
        if roi_id == self._latched_id:
            return None
        if roi_id != self._candidate_id:
            self._candidate_id = roi_id
            self._candidate_frames = 1
        else:
            self._candidate_frames += 1
        if self._candidate_frames < self.dwell_frames:
            return None

        if roi is self.expected_step and tightening_ok is None:
            return SOPEvent(
                "awaiting_tightening",
                roi.step_id,
                roi.step_id,
                f"Tool positioned at {roi.step_id}; awaiting tightening result",
            )
        self._latched_id = roi_id
        return self._evaluate(roi, tightening_ok)

    def trigger(
        self,
        point: tuple[float, float],
        tightening_ok: bool = True,
    ) -> SOPEvent:
        """Immediately evaluate a mouse click or external torque event."""
        roi = self.roi_at(point)
        if roi is None:
            return SOPEvent(
                "outside_roi",
                None,
                self.expected_step.step_id if self.expected_step else None,
                "Input is outside every SOP ROI",
            )
        return self._evaluate(roi, tightening_ok)

    def trigger_step(self, step_id: str, tightening_ok: bool = True) -> SOPEvent:
        """Evaluate a step ID reported by a tightening controller or PLC."""
        roi = next((step for step in self.steps if step.step_id == step_id), None)
        if roi is None:
            return SOPEvent(
                "unknown_step",
                step_id or None,
                self.expected_step.step_id if self.expected_step else None,
                f"Unknown controller step: {step_id!r}",
            )
        return self._evaluate(roi, tightening_ok)

    def _evaluate(self, roi: StepROI, tightening_ok: bool | None) -> SOPEvent:
        expected = self.expected_step
        expected_id = expected.step_id if expected else None
        index = self.steps.index(roi)
        if self.complete:
            return SOPEvent("already_complete", roi.step_id, None, "SOP already complete")
        if index < self.current_index:
            return SOPEvent(
                "already_completed",
                roi.step_id,
                expected_id,
                f"{roi.step_id} was already completed",
            )
        if index > self.current_index:
            return SOPEvent(
                "wrong_order",
                roi.step_id,
                expected_id,
                f"Wrong order: complete {expected_id} before {roi.step_id}",
            )
        if not tightening_ok:
            return SOPEvent(
                "tightening_failed",
                roi.step_id,
                expected_id,
                f"Tightening result failed at {roi.step_id}",
            )

        self.current_index += 1
        next_step = self.expected_step
        if self.complete:
            return SOPEvent(
                "sop_complete",
                roi.step_id,
                None,
                f"{roi.step_id} accepted; SOP complete",
            )
        return SOPEvent(
            "step_complete",
            roi.step_id,
            next_step.step_id,
            f"{roi.step_id} accepted; next {next_step.step_id}",
        )
