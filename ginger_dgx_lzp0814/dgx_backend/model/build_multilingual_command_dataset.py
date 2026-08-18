#!/usr/bin/env python3
"""Create Mandarin, Cantonese and English JSON-instruction SFT records."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


SYSTEM = (
    "You normalize robot requests into JSON. Never emit ROS, shell, HTTP, cmd_vel, or joint commands. "
    "Use only the supplied command_id and slots. Reject unrelated requests."
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--commands", type=Path, default=Path(__file__).parents[1] / "orchestrator" / "commands.json")
    parser.add_argument("--output", type=Path, default=Path("datasets/ginger_multilingual_commands"))
    args = parser.parse_args()
    commands = json.loads(args.commands.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    handles = {
        "train": (args.output / "train.jsonl").open("w", encoding="utf-8"),
        "val": (args.output / "val.jsonl").open("w", encoding="utf-8"),
    }
    counts = {"train": 0, "val": 0, "zh": 0, "yue": 0, "en": 0}
    try:
        for command in commands:
            answer = {
                "accepted": True,
                "command_id": command["command_id"],
                "intent": command["intent"],
                "slots": command["slots"],
                "requires_unlock": command["requires_unlock"],
                "requires_confirm": command["requires_confirm"],
            }
            for language in ("zh", "yue", "en"):
                for text in command[f"{language}_examples"]:
                    digest = int(hashlib.sha256(f"{language}:{text}".encode("utf-8")).hexdigest()[:8], 16)
                    split = "val" if digest % 10 < 2 else "train"
                    record = {
                        "messages": [
                            {"role": "system", "content": SYSTEM},
                            {"role": "user", "content": text},
                            {"role": "assistant", "content": json.dumps({"language": language, **answer}, ensure_ascii=False, separators=(",", ":"))},
                        ],
                        "language": language,
                        "command_id": command["command_id"],
                    }
                    handles[split].write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                    counts[split] += 1
                    counts[language] += 1
        rejection_examples = [
            ("zh", "帮我订咖啡"), ("zh", "打开淘宝"), ("yue", "帮我买杯奶茶"),
            ("en", "buy coffee for me"), ("en", "open an online store"),
        ]
        for language, text in rejection_examples:
            record = {
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": json.dumps({"language": language, "accepted": False, "reason": "non_robot_command"}, ensure_ascii=False)},
                ],
                "language": language,
                "command_id": "reject",
            }
            handles["val"].write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            counts["val"] += 1
    finally:
        for handle in handles.values():
            handle.close()
    (args.output / "dataset_info.json").write_text(json.dumps({"counts": counts, "source": str(args.commands)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
