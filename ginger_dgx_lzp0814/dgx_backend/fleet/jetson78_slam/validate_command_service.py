#!/usr/bin/env python3
import argparse
import json
import time
import urllib.request


CASES = [
    ("向前走", "navigate", "forward"),
    ("前进两米", "navigate", "forward"),
    ("向后退", "navigate", "backward"),
    ("后退一米", "navigate", "backward"),
    ("向左转", "navigate", "left"),
    ("左转九十度", "navigate", "left"),
    ("向右转", "navigate", "right"),
    ("右转九十度", "navigate", "right"),
]


def request_command(base_url: str, text: str) -> dict:
    body = json.dumps({"text": text}, ensure_ascii=True).encode("ascii")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/command",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:18080")
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    rows = []
    for text, expected_intent, expected_direction in CASES:
        started = time.perf_counter()
        payload = request_command(args.url, text)
        command = payload.get("command", {})
        direction = command.get("parameters", {}).get("direction")
        intent = command.get("intent")
        passed = intent == expected_intent and direction == expected_direction
        rows.append({
            "text": text,
            "expected": {"intent": expected_intent, "direction": expected_direction},
            "actual": {"intent": intent, "direction": direction},
            "accepted": payload.get("accepted"),
            "latency_ms": payload.get("latency_ms", round((time.perf_counter() - started) * 1000, 3)),
            "passed": passed,
        })
    passed_count = sum(int(row["passed"]) for row in rows)
    report = {
        "cases": len(rows),
        "passed": passed_count,
        "accuracy": passed_count / len(rows),
        "rows": rows,
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as stream:
            stream.write(rendered + "\n")
    return 0 if passed_count == len(rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
