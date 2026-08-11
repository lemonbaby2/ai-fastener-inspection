"""Dual-model inference and conservative multi-frame quality gating.

The gate deliberately does not average away disagreements.  A PASS requires
both models to see the configured number of normal fasteners over a stable
window.  A disagreement is HOLD so that a PLC/MES integration can divert the
part to manual review instead of silently accepting it.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from statistics import median
from typing import Mapping

from models.runtime_modules import load_yolo


@dataclass(frozen=True)
class DetectionSnapshot:
    counts: Mapping[str, int]
    max_confidence: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class QCDecision:
    status: str
    reason: str
    primary_counts: Mapping[str, int]
    secondary_counts: Mapping[str, int]
    primary_frames: int
    secondary_frames: int

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "reason": self.reason,
            "primary_counts": dict(self.primary_counts),
            "secondary_counts": dict(self.secondary_counts),
            "primary_frames": self.primary_frames,
            "secondary_frames": self.secondary_frames,
        }


def snapshot_from_result(result) -> DetectionSnapshot:
    """Convert one Ultralytics result into a testable, model-neutral summary."""
    counts: Counter[str] = Counter()
    confidence: dict[str, float] = {}
    if result.boxes is None:
        return DetectionSnapshot({}, {})
    for box in result.boxes:
        class_name = str(result.names[int(box.cls[0])])
        score = float(box.conf[0])
        counts[class_name] += 1
        confidence[class_name] = max(confidence.get(class_name, 0.0), score)
    return DetectionSnapshot(dict(counts), confidence)


class _TemporalWindow:
    def __init__(self, max_frames: int):
        if max_frames < 1:
            raise ValueError("max_frames must be at least 1")
        self._frames: deque[DetectionSnapshot] = deque(maxlen=max_frames)

    def add(self, snapshot: DetectionSnapshot) -> None:
        self._frames.append(snapshot)

    @property
    def size(self) -> int:
        return len(self._frames)

    def stable_counts(self) -> dict[str, int]:
        """Return median per-class counts, robust to a single noisy frame."""
        classes = {name for frame in self._frames for name in frame.counts}
        return {
            name: int(median([int(frame.counts.get(name, 0)) for frame in self._frames]))
            for name in sorted(classes)
        }

    def presence_ratio(self, class_name: str) -> float:
        if not self._frames:
            return 0.0
        hits = sum(int(frame.counts.get(class_name, 0) > 0) for frame in self._frames)
        return hits / len(self._frames)


class DualModelQCGate:
    """Fail-safe consensus policy for final fastener inspection."""

    def __init__(self, window_frames: int = 7, min_frames: int = 5, defect_ratio: float = 0.6):
        if not 1 <= min_frames <= window_frames:
            raise ValueError("min_frames must be between 1 and window_frames")
        if not 0.0 < defect_ratio <= 1.0:
            raise ValueError("defect_ratio must be in (0, 1]")
        self.primary = _TemporalWindow(window_frames)
        self.secondary = _TemporalWindow(window_frames)
        self.min_frames = min_frames
        self.defect_ratio = defect_ratio

    def reset(self) -> None:
        self.primary._frames.clear()
        self.secondary._frames.clear()

    def observe(
        self,
        primary: DetectionSnapshot,
        secondary: DetectionSnapshot | None = None,
    ) -> None:
        self.primary.add(primary)
        if secondary is not None:
            self.secondary.add(secondary)

    def decide(
        self,
        expected_fasteners: int,
        normal_classes: tuple[str, ...],
        defect_classes: tuple[str, ...],
    ) -> QCDecision:
        primary_counts = self.primary.stable_counts()
        secondary_counts = self.secondary.stable_counts()
        common = {
            "primary_counts": primary_counts,
            "secondary_counts": secondary_counts,
            "primary_frames": self.primary.size,
            "secondary_frames": self.secondary.size,
        }
        if self.primary.size < self.min_frames or self.secondary.size < self.min_frames:
            return QCDecision(
                "HOLD",
                f"Insufficient stable frames: primary={self.primary.size}, secondary={self.secondary.size}",
                **common,
            )

        detected_defects = [
            f"{model}:{name}"
            for model, window in (("primary", self.primary), ("secondary", self.secondary))
            for name in defect_classes
            if window.presence_ratio(name) >= self.defect_ratio
        ]
        if detected_defects:
            return QCDecision(
                "FAIL",
                "Stable defect detection: " + ", ".join(detected_defects),
                **common,
            )

        primary_normal = sum(primary_counts.get(name, 0) for name in normal_classes)
        secondary_normal = sum(secondary_counts.get(name, 0) for name in normal_classes)
        if expected_fasteners <= 0:
            return QCDecision("PASS", "No count requirement and no stable defect", **common)
        if primary_normal >= expected_fasteners and secondary_normal >= expected_fasteners:
            return QCDecision(
                "PASS",
                f"Both models confirmed at least {expected_fasteners} normal fasteners",
                **common,
            )
        if primary_normal < expected_fasteners and secondary_normal < expected_fasteners:
            return QCDecision(
                "FAIL",
                f"Both models report missing fasteners: primary={primary_normal}, secondary={secondary_normal}",
                **common,
            )
        return QCDecision(
            "HOLD",
            f"Model disagreement on normal count: primary={primary_normal}, secondary={secondary_normal}",
            **common,
        )


class DualModelInspector:
    """Load and run the primary high-accuracy and secondary edge models."""

    def __init__(self, primary_weights: str, secondary_weights: str):
        self.primary_weights = primary_weights
        self.secondary_weights = secondary_weights
        self.primary = load_yolo(primary_weights)
        self.secondary = load_yolo(secondary_weights)

    def predict_primary(self, frame, **kwargs):
        return self.primary.predict(frame, verbose=False, **kwargs)[0]

    def predict_secondary(self, frame, **kwargs):
        return self.secondary.predict(frame, verbose=False, **kwargs)[0]
