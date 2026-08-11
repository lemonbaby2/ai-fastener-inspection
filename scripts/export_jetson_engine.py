#!/usr/bin/env python3
"""Memory-conscious Fastener-YOLO ONNX and TensorRT export for Jetson."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", default="weights/fastener_yolo_best.pt")
    parser.add_argument("--imgsz", type=int, default=320)
    parser.add_argument("--workspace-mib", type=int, default=512)
    parser.add_argument("--builder-level", type=int, default=0, choices=range(0, 6))
    parser.add_argument("--opset", type=int, default=17)
    parser.add_argument("--onnx-only", action="store_true")
    parser.add_argument("--force-onnx", action="store_true")
    parser.add_argument(
        "--phase", choices=("all", "onnx", "metadata"), default="all", help=argparse.SUPPRESS
    )
    return parser.parse_args()


def write_metadata(weights: Path, imgsz: int) -> Path:
    from models.runtime_modules import load_yolo

    model = load_yolo(str(weights))
    metadata = {
        "description": "Fastener-YOLO TensorRT engine",
        "author": "ai-fastener-inspection",
        "version": "1",
        "license": "AGPL-3.0",
        "task": "detect",
        "batch": 1,
        "imgsz": [imgsz, imgsz],
        "stride": int(max(model.model.stride)),
        "names": model.names,
        "args": {"batch": 1, "half": True, "dynamic": False, "nms": False},
    }
    path = weights.with_suffix(".metadata.json")
    path.write_text(json.dumps(metadata), encoding="utf-8")
    print(f"Metadata ready: {path}")
    return path


def export_onnx(weights: Path, imgsz: int, opset: int) -> Path:
    from models.runtime_modules import load_yolo

    print(f"Exporting {weights} to ONNX on CPU at {imgsz}x{imgsz}")
    model = load_yolo(str(weights))
    result = model.export(
        format="onnx",
        imgsz=imgsz,
        opset=opset,
        simplify=False,
        device="cpu",
        dynamic=False,
    )
    path = Path(result)
    if not path.is_file():
        raise RuntimeError(f"Ultralytics did not produce expected ONNX file: {path}")
    write_metadata(weights, imgsz)
    print(f"ONNX ready: {path}")
    return path


def find_trtexec() -> str:
    candidates = [
        shutil.which("trtexec"),
        "/usr/src/tensorrt/bin/trtexec",
        "/usr/local/tensorrt/bin/trtexec",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise FileNotFoundError("trtexec not found; TensorRT development tools are required")


def add_ultralytics_metadata(raw_engine: Path, engine: Path, metadata_path: Path):
    metadata = metadata_path.read_text(encoding="utf-8").encode("utf-8")
    temporary = engine.with_suffix(engine.suffix + ".tmp")
    with temporary.open("wb") as output, raw_engine.open("rb") as source:
        output.write(len(metadata).to_bytes(4, byteorder="little", signed=True))
        output.write(metadata)
        shutil.copyfileobj(source, output)
    temporary.replace(engine)


def main() -> int:
    args = parse_args()
    weights = Path(args.weights).resolve()
    if not weights.is_file():
        raise FileNotFoundError(f"Weights not found: {weights}")
    onnx_path = weights.with_suffix(".onnx")

    if args.phase == "onnx":
        export_onnx(weights, args.imgsz, args.opset)
        return 0
    if args.phase == "metadata":
        write_metadata(weights, args.imgsz)
        return 0

    # A separate process releases all PyTorch memory before TensorRT starts.
    if args.force_onnx or not onnx_path.is_file():
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--phase", "onnx",
            "--weights", str(weights),
            "--imgsz", str(args.imgsz),
            "--opset", str(args.opset),
        ]
        subprocess.run(command, check=True, cwd=PROJECT_ROOT)
    else:
        print(f"Reusing existing ONNX: {onnx_path}")

    if args.onnx_only:
        return 0

    engine_path = weights.with_suffix(".engine")
    raw_engine_path = weights.with_suffix(".raw.engine")
    metadata_path = weights.with_suffix(".metadata.json")
    if not metadata_path.is_file():
        subprocess.run(
            [
                sys.executable, str(Path(__file__).resolve()),
                "--phase", "metadata", "--weights", str(weights),
                "--imgsz", str(args.imgsz),
            ],
            check=True,
            cwd=PROJECT_ROOT,
        )
    command = [
        find_trtexec(),
        f"--onnx={onnx_path}",
        f"--saveEngine={raw_engine_path}",
        "--fp16",
        f"--memPoolSize=workspace:{args.workspace_mib}",
        "--avgTiming=1",
        f"--builderOptimizationLevel={args.builder_level}",
        "--maxAuxStreams=0",
        "--skipInference",
    ]
    print("Building TensorRT engine in a clean process:")
    print(" ".join(command))
    subprocess.run(command, check=True, cwd=PROJECT_ROOT)
    if not raw_engine_path.is_file():
        raise RuntimeError(f"TensorRT did not produce expected engine: {raw_engine_path}")
    add_ultralytics_metadata(raw_engine_path, engine_path, metadata_path)
    print(f"TensorRT engine ready: {engine_path}")
    print(f"Raw trtexec engine: {raw_engine_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
