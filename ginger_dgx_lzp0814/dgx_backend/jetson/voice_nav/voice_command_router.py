#!/usr/bin/env python3
"""Deterministic transcript-to-command gateway; never sends robot actions."""
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALIASES = {
    "stop": ["stop", "halt", "\u505c\u6b62", "\u505c\u4e0b", "\u6025\u505c", "\u5514\u597d\u90c1"],
    "turn_left": ["turn left", "rotate left", "\u5de6\u8f6c", "\u5411\u5de6\u8f6c", "\u8f6c\u5de6", "\u8f49\u5de6"],
    "turn_right": ["turn right", "rotate right", "\u53f3\u8f6c", "\u5411\u53f3\u8f6c", "\u8f6c\u53f3", "\u8f49\u53f3"],
    "move_forward_0_5m": ["go straight", "move forward", "\u76f4\u884c", "\u5411\u524d", "\u884c\u524d", "\u524d\u8fdb"],
    "move_backward_0_5m": ["move backward", "back up", "\u540e\u9000", "\u5411\u540e", "\u9000\u540e"],
    "detect_person": ["detect person", "find people", "\u8bc6\u522b\u4eba", "\u627e\u4eba", "\u641e\u4eba"],
    "detect_cup": ["detect cup", "find a cup", "\u8bc6\u522b\u676f\u5b50", "\u627e\u676f", "\u641e\u676f"],
    "wave": ["wave", "\u6325\u624b", "\u6325\u624b\u6253\u62db\u547c", "\u6253\u62db\u547c", "\u63ee\u624b"],
    "shake_head": ["shake head", "\u6447\u5934", "\u6416\u982d"],
}

def normalize(text):
    return re.sub(r"\s+", " ", str(text or "").strip().lower())

def parse_transcript(text, language=None):
    value = normalize(text)
    matches = [(alias, command) for command, aliases in ALIASES.items()
               for alias in aliases if normalize(alias) in value]
    if not matches:
        return {"ok": False, "reason": "unrecognized_transcript", "transcript": text, "language": language}
    alias, command = max(matches, key=lambda item: len(item[0]))
    return {"ok": True, "command_id": command, "transcript": text,
            "language": language or "auto", "matched_alias": alias,
            "execution": "orchestrator_only",
            "requires_confirmation": command not in {"stop", "detect_person", "detect_cup"}}

class Handler(BaseHTTPRequestHandler):
    def _send(self, body, status=200):
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self._send({"ok": True, "service": "voice-command-router"})
        else:
            self._send({"ok": False, "reason": "not_found"}, 404)

    def do_POST(self):
        if self.path not in {"/api/command/parse", "/api/transcript"}:
            self._send({"ok": False, "reason": "not_found"}, 404)
            return
        try:
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        except (ValueError, json.JSONDecodeError):
            self._send({"ok": False, "reason": "invalid_json"}, 400)
            return
        result = parse_transcript(payload.get("transcript", payload.get("text", "")), payload.get("language"))
        self._send(result, 200 if result["ok"] else 422)

    def log_message(self, *_):
        pass

if __name__ == "__main__":
    port = int(os.getenv("GINGER_VOICE_PORT", "18091"))
    ThreadingHTTPServer((os.getenv("GINGER_EDGE_BIND", "127.0.0.1"), port), Handler).serve_forever()
