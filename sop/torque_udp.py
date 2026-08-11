"""Non-blocking JSON/UDP input for electric screwdriver results."""

from __future__ import annotations

import json
import socket


class TorqueUDPReceiver:
    def __init__(self, port: int):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(("0.0.0.0", port))
        self.socket.setblocking(False)

    def poll(self) -> list[dict]:
        messages = []
        while True:
            try:
                data, address = self.socket.recvfrom(8192)
            except BlockingIOError:
                return messages
            try:
                payload = json.loads(data.decode("utf-8"))
                payload["source_ip"] = address[0]
                messages.append(payload)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue

    def close(self):
        self.socket.close()
