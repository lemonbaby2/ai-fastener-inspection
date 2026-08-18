"""Student-facing application layer for the Ginger teaching platform.

This module is deliberately one level above :mod:`ginger_dgx_client`:
students select a named command or call a small Python method and never need
to know robot IP addresses, HTTP paths, ROS topics, ``cmd_vel`` fields, or
vendor-specific payloads.  The DGX dashboard remains the single task
orchestrator and safety controller.  Preview is the default; real execution
must be requested explicitly and is still rejected by the server unless its
runtime safety checks pass.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterable

from ginger_dgx_client import GingerDGX


REPO_ROOT = Path(__file__).resolve().parents[3]


class StudentCommandError(ValueError):
    """Raised when a student asks for a command or parameter outside the SDK."""


class StudentGingerApp:
    """Small, safe application API used in weekly student exercises."""

    def __init__(
        self,
        endpoint: str | None = None,
        timeout: float = 20.0,
        client: GingerDGX | None = None,
        command_file: str | os.PathLike[str] | None = None,
    ) -> None:
        self.client = client or GingerDGX(endpoint or os.getenv("GINGER_DGX_ENDPOINT", "http://192.168.1.217:8877"), timeout)
        path = Path(command_file) if command_file else REPO_ROOT / "dgx_backend" / "orchestrator" / "commands.json"
        self._commands = self._read_commands(path)

    @staticmethod
    def _read_commands(path: Path) -> dict[str, dict[str, Any]]:
        if not path.exists():
            raise FileNotFoundError(f"command library not found: {path}")
        items = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(items, list):
            raise StudentCommandError("command library must be a JSON array")
        result = {str(item["command_id"]): item for item in items if isinstance(item, dict) and item.get("command_id")}
        if len(result) != len(items):
            raise StudentCommandError("command library contains duplicate or missing command_id")
        return result

    def available_commands(self) -> list[dict[str, Any]]:
        """Return a copy suitable for a student command palette."""
        return [dict(item) for item in self._commands.values()]

    def _phrase(self, command_id: str, **slots: Any) -> str:
        if command_id == "move_forward_distance":
            distance = float(slots.get("distance_m", 0.0))
            if not 0.05 <= distance <= 2.0:
                raise StudentCommandError("distance_m must be between 0.05 and 2.0")
            return f"直行{distance:g}米"
        command = self._commands.get(command_id)
        if command is None:
            raise StudentCommandError(f"unknown command_id: {command_id}")
        if command_id == "goto_point":
            if "x" not in slots or "y" not in slots:
                raise StudentCommandError("goto_point requires x and y")
            return f"导航到 x={float(slots['x']):g}, y={float(slots['y']):g}"
        examples = command.get("zh_examples") or command.get("en_examples")
        if not examples:
            raise StudentCommandError(f"command has no teaching phrase: {command_id}")
        return str(examples[0])

    def run(self, command_id: str, *, execute: bool = False, confirm: bool = False, **slots: Any) -> dict[str, Any]:
        """Preview or execute a whitelisted command through the DGX gate.

        ``execute=False`` is intentionally the default for classroom code.
        Set both ``execute=True`` and ``confirm=True`` only after the teacher
        has armed the runtime and the lab area has been checked.
        """
        phrase = self._phrase(command_id, **slots)
        if execute:
            return self.client.submit_command(phrase, execute=True, confirm=confirm)
        return self.client.say_and_plan(phrase)

    def run_sequence(self, command_ids: Iterable[str], *, execute: bool = False, confirm: bool = False) -> list[dict[str, Any]]:
        """Run a short deterministic sequence; stop on the first server error."""
        results: list[dict[str, Any]] = []
        for command_id in command_ids:
            result = self.run(command_id, execute=execute, confirm=confirm)
            results.append(result)
            if not result.get("ok", True):
                break
        return results

    # Application-level examples.  Parameters are intentionally constrained.
    def stop(self) -> dict[str, Any]:
        return self.run("stop", execute=True)

    def emergency_stop(self) -> dict[str, Any]:
        return self.run("emergency_stop", execute=True)

    def forward(self, meters: float = 0.5, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("move_forward_distance", distance_m=meters, execute=execute, confirm=confirm)

    def backward(self, meters: float = 0.5, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        command_id = "move_backward_0_5m" if abs(float(meters) - 0.5) < 1e-9 else None
        if command_id is None:
            raise StudentCommandError("backward currently exposes the calibrated 0.5 m exercise")
        return self.run(command_id, execute=execute, confirm=confirm)

    def turn_left(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("rotate_left_15", execute=execute, confirm=confirm)

    def turn_right(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("rotate_right_15", execute=execute, confirm=confirm)

    def look_left(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("look_left", execute=execute, confirm=confirm)

    def look_right(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("look_right", execute=execute, confirm=confirm)

    def wave(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("greet", execute=execute, confirm=confirm)

    def handshake(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("handshake", execute=execute, confirm=confirm)

    def photo(self, camera: str = "front") -> dict[str, Any]:
        return self.client.capture_photo(camera)

    def start_recording(self, camera: str = "front") -> dict[str, Any]:
        return self.client.start_recording(camera)

    def stop_recording(self) -> dict[str, Any]:
        return self.client.stop_recording()

    def lidar(self) -> dict[str, Any]:
        return self.client.lidar_diagnostics()

    def pointcloud(self) -> dict[str, Any]:
        return self.client.pointcloud()

    def objects(self) -> list[dict[str, Any]]:
        return self.client.vision_objects()

    def plan(self, waypoint: str = "A") -> dict[str, Any]:
        return self.client.plan_path(waypoint, preview_only=True)

    def start_mapping(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("start_mapping", execute=execute, confirm=confirm)

    def save_map(self, *, execute: bool = False, confirm: bool = False) -> dict[str, Any]:
        return self.run("save_map", execute=execute, confirm=confirm)


__all__ = ["StudentGingerApp", "StudentCommandError"]
