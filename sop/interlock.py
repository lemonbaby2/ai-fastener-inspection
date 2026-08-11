"""Optional UDP quality-handshake publisher for a PLC/station controller.

This channel is a production-quality interlock request, not a personnel-safety
function. Emergency stop and guarding must remain hardwired/safety-rated.
"""

from __future__ import annotations

import json
import socket
from datetime import datetime, timezone


class QualityInterlockUDP:
    def __init__(self, host: str, port: int):
        if not host or not 1 <= port <= 65535:
            raise ValueError("A valid PLC host and UDP port are required")
        self.target = (host, port)
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def publish(
        self,
        *,
        station_id: str,
        serial: str,
        state: str,
        expected_step: str | None,
        release_part: bool,
        alarm: bool,
        reason: str,
    ) -> None:
        payload = {
            "type": "quality_interlock",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "station_id": station_id,
            "serial": serial,
            "state": state,
            "expected_step": expected_step,
            "enable_only_step": expected_step if not release_part else None,
            "release_part": release_part,
            "alarm": alarm,
            "reason": reason,
        }
        self.socket.sendto(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            self.target,
        )

    def close(self) -> None:
        self.socket.close()
