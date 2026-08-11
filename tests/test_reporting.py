import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sop.reporting import EventReporter


class _Handler(BaseHTTPRequestHandler):
    attempts = 0
    keys = []
    payloads = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.__class__.keys.append(self.headers.get("Idempotency-Key"))
        self.__class__.payloads.append(json.loads(self.rfile.read(length)))
        self.__class__.attempts += 1
        self.send_response(500 if self.__class__.attempts == 1 else 201)
        self.end_headers()

    def log_message(self, _format, *_args):
        return


class EventReporterTest(unittest.TestCase):
    def setUp(self):
        _Handler.attempts = 0
        _Handler.keys = []
        _Handler.payloads = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_failed_post_remains_and_retries_with_same_idempotency_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reporter = EventReporter(
                root / "audit.jsonl",
                f"http://127.0.0.1:{self.server.server_port}/mes",
                outbox=root / "outbox.sqlite3",
                retry_base_s=0.0,
                auto_start=False,
            )
            ok, message = reporter.report({"event_id": "evt-001", "result": "PASS"})
            self.assertTrue(ok)
            self.assertIn("queued", message)
            self.assertEqual(reporter.flush_once(), 0)
            self.assertEqual(reporter.pending_count(), 1)
            self.assertEqual(reporter.flush_once(), 1)
            self.assertEqual(reporter.pending_count(), 0)
            self.assertEqual(_Handler.keys, ["evt-001", "evt-001"])
            self.assertEqual(_Handler.payloads[0], _Handler.payloads[1])
            reporter.close(flush_timeout_s=0)


if __name__ == "__main__":
    unittest.main()
