"""Local audit logging and optional MES HTTP reporting."""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


class EventReporter:
    def __init__(self, journal: str | Path, mes_url: str | None = None):
        self.journal = Path(journal)
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        self.mes_url = mes_url

    def report(self, payload: dict) -> tuple[bool, str]:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        with self.journal.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=True) + "\n")

        if not self.mes_url:
            return True, "journaled"
        data = json.dumps(record).encode("utf-8")
        request = urllib.request.Request(
            self.mes_url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=2.0) as response:
                return 200 <= response.status < 300, f"HTTP {response.status}"
        except Exception as exc:
            return False, str(exc)
