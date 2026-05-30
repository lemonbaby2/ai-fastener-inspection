import argparse
import shutil
import sys
import traceback
from pathlib import Path
from ultralytics import YOLO, RTDETR


def _load(weights_path, label: str = ""):
    """Pick the correct Ultralytics wrapper. RT-DETR engines need RTDETR()
    to get the right validator and post-processing; everything else uses YOLO()."""
    if "rtdetr" in str(weights_path).lower() or "rtdetr" in label.lower():
        return RTDETR(str(weights_path))
    return YOLO(str(weights_path))

try:
    from tqdm import tqdm
except ImportError:
    sys.exit("ERROR: tqdm is required. Install it with: pip install tqdm")

# ── Paths (overridable via --source-dir / --output-dir) ──────────────────────
ROOT = Path(__file__).resolve().parent
DEFAULT_ABLATION_DIR = ROOT / "runs" / "ablation"
DEFAULT_OUTPUT_DIR = ROOT / "jetson_nano_tensorrt_models"

# Base model names to look for (matches any directory starting with these)
ALL_MODELS = [
    "yolov5n",
    "yolov8n",
    "yolov8s",
    "yolov8n_cbam",
    "yolov8n_dsconv",
    "fastener_yolo",
    "rtdetr_l",
    "yolo11n",
    "yolo26n",
]

NEEDS_PATCH = {"yolov8n_cbam", "yolov8n_dsconv", "fastener_yolo"}

def parse_args():
    parser = argparse.ArgumentParser(description="Export ablation models to TensorRT")
    parser.add_argument(
        "--model",
        type=str,
        nargs="*",
        default=None,
        help="Base model name(s) to export (e.g. yolov8n). Finds all seeds.",
    )
    parser.add_argument(
        "--weights",
        type=str,
        default=None,
        help="Path to a specific best.pt file.",
    )
    parser.add_argument(
        "--imgsz", type=int, default=640,
        help="Input image size (default: 640)",
    )
    parser.add_argument(
        "--source-dir", type=str, default=None,
        help="Directory containing the trained model folders (each with weights/best.pt). "
             "Defaults to <repo>/runs/ablation. Use this on the Jetson to point at the "
             "full-pic models, e.g. --source-dir '/root/workspace/v2/ablation (full pic) complete'.",
    )
    parser.add_argument(
        "--output-dir", type=str, default=None,
        help="Where the TensorRT engines are placed. Defaults to <repo>/jetson_nano_tensorrt_models.",
    )
    return parser.parse_args()

def ensure_patches():
    """Register CBAM/DSConv modules if not already available."""
    try:
        from ultralytics.nn.modules.conv import CBAM, DSConv
    except ImportError:
        print("  [PATCH] Running patch_ultralytics.py ...")
        patch_script = ROOT / "patch_ultralytics.py"
        if not patch_script.exists():
            sys.exit("ERROR: patch_ultralytics.py not found.")
        import subprocess
        subprocess.run([sys.executable, str(patch_script)], check=True)
        import importlib
        import ultralytics.nn.modules.conv as conv_mod
        importlib.reload(conv_mod)
        print("  [PATCH] Done.")

def export_one(weights: Path, label: str, imgsz: int, output_dir: Path):
    print(f"\n>>> Exporting: {label}")
    model = _load(weights, label=label)
    # Note: On Jetson Orin Nano, ensure you have sufficient swap space for the engine build!
    engine_path = Path(model.export(
        format="engine",
        imgsz=imgsz,
        half=True,
        simplify=True,
        nms=True,
        device=0,
        workspace=4,
    ))

    # Move engine into dedicated output folder: <output_dir> / <label> / best.engine
    dest_dir = output_dir / label
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / engine_path.name
    shutil.move(str(engine_path), str(dest))
    print(f"  [SAVED] {dest}")
    return dest


def _print_bar(label: str, idx: int, total: int):
    """Print a simple ASCII progress header for each model."""
    print(f"\n{'='*60}")
    print(f"  Model {idx}/{total}: {label}")
    print(f"{'='*60}")

def main():
    args = parse_args()

    source_dir = Path(args.source_dir).expanduser() if args.source_dir else DEFAULT_ABLATION_DIR
    output_dir = Path(args.output_dir).expanduser() if args.output_dir else DEFAULT_OUTPUT_DIR

    print(f"  Source : {source_dir}")
    print(f"  Output : {output_dir}")

    if args.weights:
        weights = Path(args.weights)
        if any(p in weights.as_posix() for p in NEEDS_PATCH):
            ensure_patches()
        label = weights.parent.parent.name  # e.g. yolov8n_seed42 from .../yolov8n_seed42/weights/best.pt
        export_one(weights, label, args.imgsz, output_dir)
        return

    # ── Logic Change: Pattern matching for seeds ─────────────────────────────
    # We look for any directory under source_dir that starts with our model names
    search_targets = args.model if args.model else ALL_MODELS
    found_dirs = []

    for base_name in search_targets:
        # Matches yolov8n, yolov8n_seed42, yolov8n_v2, etc.
        matches = list(source_dir.glob(f"{base_name}*"))
        for d in matches:
            if d.is_dir() and (d / "weights" / "best.pt").exists():
                found_dirs.append(d)

    if not found_dirs:
        sys.exit(f"No valid model directories found in {source_dir}")

    # Check if we need patches based on the folders found
    if any(any(p in d.name for p in NEEDS_PATCH) for d in found_dirs):
        ensure_patches()

    total = len(found_dirs)
    print(f"Found {total} models to export.\n")

    passed, failed = [], []

    pbar = tqdm(found_dirs, desc="Overall export progress", unit="model",
                dynamic_ncols=True, colour="green")
    for idx, d in enumerate(pbar, start=1):
        weights = d / "weights" / "best.pt"
        pbar.set_postfix_str(d.name)
        _print_bar(d.name, idx, total)
        try:
            engine = export_one(weights, d.name, args.imgsz, output_dir)
            passed.append((d.name, engine))
            pbar.write(f"  [OK] {d.name}")
        except Exception as exc:
            failed.append((d.name, str(exc)))
            pbar.write(f"  [FAILED] {d.name}: {exc}")
            traceback.print_exc()
            # Continue with the remaining models

    print("\n" + "="*60)
    print(f"EXPORT SUMMARY  ({len(passed)} passed / {len(failed)} failed)")
    print("="*60)
    for name, engine in passed:
        print(f"  OK      {name:<35} -> {engine}")
    for name, err in failed:
        print(f"  FAILED  {name:<35}    {err}")
    if failed:
        sys.exit(f"\n{len(failed)} model(s) failed to export. See above for details.")

if __name__ == "__main__":
    main()