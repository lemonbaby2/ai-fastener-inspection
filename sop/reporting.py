"""Append-only audit journal plus a durable, idempotent MES HTTP outbox."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


class EventReporter:
    """Persist first, upload later; network failure never loses the event."""

    def __init__(
        self,
        journal: str | Path,
        mes_url: str | None = None,
        outbox: str | Path = "logs/mes_outbox.sqlite3",
        token_env: str = "MES_API_TOKEN",
        timeout_s: float = 3.0,
        retry_base_s: float = 1.0,
        retry_max_s: float = 300.0,
        auto_start: bool = True,
    ):
        self.journal = Path(journal)
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        self.mes_url = mes_url
        self.outbox = Path(outbox)
        self.outbox.parent.mkdir(parents=True, exist_ok=True)
        self.token_env = token_env
        self.timeout_s = timeout_s
        self.retry_base_s = retry_base_s
        self.retry_max_s = retry_max_s
        self._write_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._worker: threading.Thread | None = None
        self._init_db()
        if self.mes_url and auto_start:
            self.start()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.outbox, timeout=10.0)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS mes_outbox (
                    event_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt_at REAL NOT NULL DEFAULT 0,
                    sent_at TEXT,
                    last_error TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_mes_outbox_pending "
                "ON mes_outbox(sent_at, next_attempt_at)"
            )
            connection.commit()

    def report(self, payload: dict) -> tuple[bool, str]:
        event_id = str(payload.get("event_id") or uuid.uuid4())
        record = {
            "event_id": event_id,
            "timestamp": str(payload.get("timestamp") or self._now()),
            **payload,
        }
        encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        with self._write_lock:
            with self.journal.open("a", encoding="utf-8") as handle:
                handle.write(encoded + "\n")
            if self.mes_url:
                with closing(self._connect()) as connection:
                    connection.execute(
                        "INSERT OR IGNORE INTO mes_outbox "
                        "(event_id, created_at, payload_json) VALUES (?, ?, ?)",
                        (event_id, record["timestamp"], encoded),
                    )
                    connection.commit()
        if not self.mes_url:
            return True, f"journaled:{event_id}"
        self._wake.set()
        return True, f"queued:{event_id}"

    def start(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._stop.clear()
        self._worker = threading.Thread(target=self._run, name="mes-outbox", daemon=True)
        self._worker.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            sent = self.flush_once()
            self._wake.wait(0.25 if sent else 1.0)
            self._wake.clear()

    def _post(self, event_id: str, payload_json: str) -> tuple[bool, str]:
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Idempotency-Key": event_id,
        }
        token = os.getenv(self.token_env, "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(
            self.mes_url,
            data=payload_json.encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                return 200 <= response.status < 300, f"HTTP {response.status}"
        except urllib.error.HTTPError as exc:
            return False, f"HTTP {exc.code}"
        except Exception as exc:  # network and TLS failures must remain queued
            return False, f"{type(exc).__name__}: {exc}"

    def flush_once(self, limit: int = 20) -> int:
        if not self.mes_url:
            return 0
        now = time.time()
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT event_id, payload_json, attempts FROM mes_outbox "
                "WHERE sent_at IS NULL AND next_attempt_at <= ? "
                "ORDER BY created_at LIMIT ?",
                (now, limit),
            ).fetchall()
        sent = 0
        for row in rows:
            ok, message = self._post(row["event_id"], row["payload_json"])
            with closing(self._connect()) as connection:
                if ok:
                    connection.execute(
                        "UPDATE mes_outbox SET sent_at=?, last_error=NULL WHERE event_id=?",
                        (self._now(), row["event_id"]),
                    )
                    sent += 1
                else:
                    attempts = int(row["attempts"]) + 1
                    delay = min(self.retry_max_s, self.retry_base_s * (2 ** min(attempts - 1, 12)))
                    connection.execute(
                        "UPDATE mes_outbox SET attempts=?, next_attempt_at=?, last_error=? "
                        "WHERE event_id=?",
                        (attempts, time.time() + delay, message[:1000], row["event_id"]),
                    )
                connection.commit()
        return sent

    def pending_count(self) -> int:
        with closing(self._connect()) as connection:
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM mes_outbox WHERE sent_at IS NULL"
                ).fetchone()[0]
            )

    def close(self, flush_timeout_s: float = 2.0) -> None:
        deadline = time.time() + max(0.0, flush_timeout_s)
        while self.mes_url and self.pending_count() and time.time() < deadline:
            self.flush_once()
            time.sleep(0.05)
        self._stop.set()
        self._wake.set()
        if self._worker:
            self._worker.join(timeout=1.0)

    def __enter__(self) -> "EventReporter":
        return self

    def __exit__(self, *_args) -> None:
        self.close()
