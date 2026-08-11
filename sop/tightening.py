"""Independent validation of tightening-controller packets."""

from __future__ import annotations

from dataclasses import dataclass

from sop.core import StepROI


@dataclass(frozen=True)
class TighteningValidation:
    ok: bool
    errors: tuple[str, ...]

    def as_dict(self) -> dict:
        return {"ok": self.ok, "errors": list(self.errors)}


def _controller_ok(value) -> bool:
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "ok", "pass", "qualified"}
    return value is True or value == 1


def _number(packet: dict, key: str, errors: list[str]) -> float | None:
    if key not in packet:
        errors.append(f"missing {key}")
        return None
    try:
        return float(packet[key])
    except (TypeError, ValueError):
        errors.append(f"invalid {key}")
        return None


def validate_tightening(step: StepROI, packet: dict) -> TighteningValidation:
    errors: list[str] = []
    if str(packet.get("step", "")) != step.step_id:
        errors.append(f"step mismatch: expected {step.step_id}")
    if not _controller_ok(packet.get("ok", False)):
        errors.append("controller result is NOK")
    if step.pset_id and str(packet.get("pset_id", "")) != step.pset_id:
        errors.append(f"PSet mismatch: expected {step.pset_id}")

    if step.torque_min_nm is not None or step.torque_max_nm is not None:
        torque = _number(packet, "torque_nm", errors)
        if torque is not None:
            if step.torque_min_nm is not None and torque < step.torque_min_nm:
                errors.append(f"torque {torque} below {step.torque_min_nm} Nm")
            if step.torque_max_nm is not None and torque > step.torque_max_nm:
                errors.append(f"torque {torque} above {step.torque_max_nm} Nm")

    if step.angle_min_deg is not None or step.angle_max_deg is not None:
        angle = _number(packet, "angle_deg", errors)
        if angle is not None:
            if step.angle_min_deg is not None and angle < step.angle_min_deg:
                errors.append(f"angle {angle} below {step.angle_min_deg} deg")
            if step.angle_max_deg is not None and angle > step.angle_max_deg:
                errors.append(f"angle {angle} above {step.angle_max_deg} deg")
    return TighteningValidation(not errors, tuple(errors))
