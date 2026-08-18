#!/usr/bin/env python3
"""Export the DGX pointcloud API response to an ASCII PCD for CloudCompare."""
from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8877/api/lidar/pointcloud")
    parser.add_argument("--output", default="ginger_scan.pcd")
    args = parser.parse_args()
    request = urllib.request.Request(args.url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=8) as response:
        payload = json.load(response)
    data = payload.get("data", payload)
    points = data.get("points", [])
    valid = [p for p in points if isinstance(p, dict) and all(k in p for k in ("x", "y", "z"))]
    if not valid:
        raise SystemExit("No valid points returned; verify bridge_online, scan freshness and source_kind.")
    out = Path(args.output)
    lines = [
        "# .PCD v0.7 - Point Cloud Data file format",
        "VERSION 0.7",
        "FIELDS x y z",
        "SIZE 4 4 4",
        "TYPE F F F",
        "COUNT 1 1 1",
        f"WIDTH {len(valid)}",
        "HEIGHT 1",
        "VIEWPOINT 0 0 0 1 0 0 0",
        f"POINTS {len(valid)}",
        "DATA ascii",
    ]
    lines.extend(f"{float(p['x']):.5f} {float(p['y']):.5f} {float(p['z']):.5f}" for p in valid)
    out.write_text("\n".join(lines) + "\n", encoding="ascii")
    print(json.dumps({"output": str(out.resolve()), "points": len(valid), "frame_id": data.get("frame_id"), "source_topic": data.get("source_topic")}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
