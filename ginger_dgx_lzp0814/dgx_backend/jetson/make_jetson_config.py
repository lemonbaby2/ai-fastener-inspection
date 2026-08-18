#!/usr/bin/env python3
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "config.json"
target = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "jetson" / "config.jetson.json"
config = json.loads(source.read_text(encoding="utf-8"))
config["server"] = {"host": "0.0.0.0", "port": 8877}
config["robot"]["base_urls"] = ["http://192.168.1.240:8765", "http://192.168.1.200:8765"]
config["robot"]["state_bridge_urls"] = ["http://192.168.1.240:8767", "http://192.168.1.200:8767"]
config["media"]["storage_root"] = "/data"
config["audit"]["task_log"] = "/data/logs/tasks.jsonl"
config["audit"]["event_log"] = "/data/logs/events.jsonl"
config["course"]["ideas_log"] = "/data/course/ideas.jsonl"
target.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(target)
