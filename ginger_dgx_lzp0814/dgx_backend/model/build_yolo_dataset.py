#!/usr/bin/env python3
"""Build a reviewed YOLO dataset from Ginger capture sessions.

Annotations must exist as YOLO txt sidecars under session/annotations. The
builder never converts model predictions into ground truth automatically.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path


CLASSES = [
    "person", "chair", "cup", "laptop", "tv", "keyboard", "mouse", "dining_table",
    "tie", "bowl", "fork", "spoon", "door", "lamp", "red_ball", "green_ball",
    "blue_ball", "yellow_ball",
]


def split_for(value: str, validation_percent: int) -> str:
    bucket = int(hashlib.sha256(value.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "val" if bucket < validation_percent else "train"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions_root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--validation-percent", type=int, default=20)
    parser.add_argument("--include-unlabeled", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.validation_percent <= 50:
        raise SystemExit("validation percent must be 1-50")

    records = []
    for manifest in sorted(args.sessions_root.glob("*/manifest.jsonl")):
        session = manifest.parent
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            source = args.sessions_root.parent / record["image_path"]
            if not source.is_file():
                source = session / "images" / Path(record["image_path"]).name
            annotation = session / "annotations" / (source.stem + ".txt")
            if not source.is_file() or (not annotation.is_file() and not args.include_unlabeled):
                continue
            records.append((source, annotation if annotation.is_file() else None, record))

    counts = {"train": 0, "val": 0}
    for source, annotation, record in records:
        key = f"{record.get('session_id')}/{source.name}"
        split = split_for(key, args.validation_percent)
        name = f"{record.get('session_id','session')}_{record.get('camera','camera')}_{source.name}"
        image_target = args.output / "images" / split / name
        label_target = args.output / "labels" / split / (Path(name).stem + ".txt")
        image_target.parent.mkdir(parents=True, exist_ok=True)
        label_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, image_target)
        if annotation:
            shutil.copy2(annotation, label_target)
        else:
            label_target.write_text("", encoding="ascii")
        counts[split] += 1

    yaml = "path: {}\ntrain: images/train\nval: images/val\nnames:\n".format(args.output.resolve().as_posix())
    yaml += "".join(f"  {index}: {name}\n" for index, name in enumerate(CLASSES))
    (args.output / "data.yaml").write_text(yaml, encoding="utf-8")
    summary = {"ok": bool(records), "classes": CLASSES, "counts": counts, "reviewed_annotations_required": True}
    (args.output / "build_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
