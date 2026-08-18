#!/usr/bin/env python3
"""Select pose-spaced keyframes from a Ginger dashboard dataset manifest."""

import argparse
import json
import math
import os
import shutil
from pathlib import Path


def pose_of(sample):
    context = sample.get("context", {})
    pose = context.get("map_pose") or context.get("odom") or {}
    if not pose.get("ok", True):
        return None
    try:
        return float(pose["x"]), float(pose["y"]), float(pose.get("yaw_rad", 0.0))
    except (KeyError, TypeError, ValueError):
        return None


def angle_distance(a, b):
    return abs((a - b + math.pi) % (2.0 * math.pi) - math.pi)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--camera", default="rgb")
    parser.add_argument("--min-translation", type=float, default=0.12)
    parser.add_argument("--min-rotation-deg", type=float, default=7.0)
    parser.add_argument("--max-frames", type=int, default=2500)
    args = parser.parse_args()

    manifest = args.dataset / "manifest.jsonl"
    if not manifest.is_file():
        raise SystemExit("missing manifest.jsonl")
    image_output = args.output / "images"
    image_output.mkdir(parents=True, exist_ok=True)

    selected = []
    last_pose = None
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        sample = json.loads(line)
        image = next((item for item in sample.get("images", []) if item.get("camera_id") == args.camera), None)
        pose = pose_of(sample)
        if image is None or pose is None:
            continue
        if last_pose is not None:
            distance = math.hypot(pose[0] - last_pose[0], pose[1] - last_pose[1])
            rotation = angle_distance(pose[2], last_pose[2])
            if distance < args.min_translation and rotation < math.radians(args.min_rotation_deg):
                continue
        source = args.dataset / "images" / Path(image["relative_path"]).name
        if not source.is_file():
            continue
        target = image_output / f"{len(selected):06d}{source.suffix.lower()}"
        try:
            os.link(source, target)
        except OSError:
            shutil.copy2(source, target)
        selected.append({
            "image": target.name,
            "source": str(source),
            "sample_id": sample.get("sample_id"),
            "captured_at": sample.get("captured_at"),
            "pose": {"x": pose[0], "y": pose[1], "yaw_rad": pose[2]},
        })
        last_pose = pose
        if len(selected) >= args.max_frames:
            break

    (args.output / "keyframes.json").write_text(json.dumps(selected, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"camera": args.camera, "selected_frames": len(selected), "output": str(args.output)}
    (args.output / "status.json").write_text(json.dumps({"state": "prepared", **summary}, indent=2), encoding="utf-8")
    print(json.dumps(summary))
    if len(selected) < 30:
        raise SystemExit("fewer than 30 pose-spaced frames; collect more data before 3DGS training")


if __name__ == "__main__":
    main()
