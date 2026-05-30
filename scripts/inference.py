"""
================================================================================
  inference.py  —  Fastener-YOLO Real-Time Inference  (laptop + Jetson)
================================================================================
  Interactive: prompts you to pick a model, camera, and confidence threshold.
  Works with .pt weights on any machine and .engine on Jetson Nano.

  Usage:
      python inference.py
================================================================================
"""

import sys
import time
from pathlib import Path

import cv2
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent

# ── 12-class fastener palette (BGR for OpenCV) ───────────────────────────────
CLASS_NAMES = [
    "2L", "8L", "8R", "Small", "XL", "XR",
    "XL2", "XR2", "Nut", "Small nut", "Big nut", "Inverted nut",
]

COLORS = [
    (75,  25, 230),   # 2L
    (75, 180,  60),   # 8L
    (216, 99,  67),   # 8R
    (49, 130, 245),   # Small
    (180, 30, 145),   # XL
    (244, 212, 66),   # XR
    (255, 128,   0),  # XL2
    (0,  200, 200),   # XR2
    (230,  50, 240),  # Nut
    (144, 153,  70),  # Small nut
    (69,  239, 191),  # Big nut
    (212, 190, 250),  # Inverted nut
]

# Models that need CBAM / DSConv patches before loading
NEEDS_PATCH = {"yolov8n_cbam", "yolov8n_dsconv", "fastener_yolo"}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _ensure_patches(model_name: str) -> None:
    """Load CBAM / DSConv into Ultralytics if the model needs them."""
    if not any(p in model_name for p in NEEDS_PATCH):
        return
    try:
        from ultralytics.nn.modules.conv import CBAM, DSConv  # noqa: F401
    except ImportError:
        patch = ROOT / "patch_ultralytics.py"
        if not patch.exists():
            sys.exit("ERROR: patch_ultralytics.py not found.")
        import subprocess, importlib, ultralytics.nn.modules.conv as _cm
        subprocess.run([sys.executable, str(patch)], check=True)
        importlib.reload(_cm)


def _scan_weights() -> list:
    """
    Return a sorted list of (label, Path) for every best.pt / .engine found.

    Scanned locations (in order):
      1. runs/ablation/<name>_seed<N>/weights/best.pt
      2. jetson_nano_tensorrt_models/<name>/best.engine
      3. Root-level  *.pt  (yolov8n.pt, yolov8s.pt, …)
    """
    found = []

    # 1. Ablation trained weights
    ablation = ROOT / "runs" / "ablation"
    if ablation.exists():
        for p in sorted(ablation.glob("*/weights/best.pt")):
            label = p.parent.parent.name   # e.g. yolov8n_seed42
            found.append((label, p))

    # 2. Exported TensorRT engines
    trt_dir = ROOT / "jetson_nano_tensorrt_models"
    if trt_dir.exists():
        for p in sorted(trt_dir.glob("*/best.engine")):
            label = f"{p.parent.name}  [TensorRT]"
            found.append((label, p))

    # 3. Root-level generic .pt files
    for p in sorted(ROOT.glob("*.pt")):
        found.append((p.stem, p))

    return found


def _ask_model(weights: list) -> tuple:
    """Print a numbered menu and return the chosen (label, Path)."""
    print("\n" + "=" * 60)
    print("  Available models")
    print("=" * 60)
    for i, (label, path) in enumerate(weights, 1):
        size_mb = path.stat().st_size / 1e6
        print(f"  [{i:>2}]  {label:<40}  ({size_mb:.1f} MB)")
    print("=" * 60)

    while True:
        raw = input("  Select model number: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(weights):
            return weights[int(raw) - 1]
        print(f"  Invalid choice. Enter a number between 1 and {len(weights)}.")


def _ask_camera() -> int:
    """Prompt for camera index (default 0)."""
    raw = input("\n  Camera index [default 0]: ").strip()
    if raw == "":
        return 0
    if raw.isdigit():
        return int(raw)
    print("  Invalid — using camera 0.")
    return 0


def _ask_conf() -> float:
    """Prompt for confidence threshold (default 0.5)."""
    raw = input("  Confidence threshold [default 0.5]: ").strip()
    if raw == "":
        return 0.5
    try:
        val = float(raw)
        if 0.0 < val < 1.0:
            return val
    except ValueError:
        pass
    print("  Invalid — using 0.5.")
    return 0.5


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    # ── Discover weights ─────────────────────────────────────────────────
    weights = _scan_weights()
    if not weights:
        sys.exit(
            "ERROR: No model weights found.\n"
            "Train with train_ablation.py or place .pt files in the project root."
        )

    # ── Interactive prompts ───────────────────────────────────────────────
    label, model_path = _ask_model(weights)
    camera_idx        = _ask_camera()
    conf_thresh       = _ask_conf()
    iou_thresh        = 0.45
    imgsz             = 640

    print(f"\n  Model   : {label}")
    print(f"  Weights : {model_path}")
    print(f"  Camera  : {camera_idx}")
    print(f"  Conf    : {conf_thresh}   IoU: {iou_thresh}")

    # ── Patch custom modules if needed ───────────────────────────────────
    _ensure_patches(label)

    # ── Load model ────────────────────────────────────────────────────────
    print("\n  Loading model …", end=" ", flush=True)
    model = YOLO(str(model_path), task="detect")
    print("done.")

    # ── Open camera ──────────────────────────────────────────────────────
    cap = cv2.VideoCapture(camera_idx)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  imgsz)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, imgsz)

    if not cap.isOpened():
        sys.exit(f"ERROR: Cannot open camera index {camera_idx}.")

    print(f"\n  Camera {camera_idx} opened  |  Press 'q' to quit")
    print("-" * 50)

    # ── FPS smoothing ────────────────────────────────────────────────────
    fps   = 0.0
    alpha = 0.9   # exponential moving average factor

    try:
        while True:
            t_start = time.perf_counter()

            ret, frame = cap.read()
            if not ret:
                print("Frame grab failed — retrying…")
                continue

            # ── Inference ────────────────────────────────────────────────
            results = model.predict(
                source  = frame,
                imgsz   = imgsz,
                conf    = conf_thresh,
                iou     = iou_thresh,
                verbose = False,
            )

            # ── Draw detections ──────────────────────────────────────────
            for r in results:
                if r.boxes is None:
                    continue
                for box in r.boxes:
                    x1, y1, x2, y2 = box.xyxy[0].int().tolist()
                    cls_id   = int(box.cls[0])
                    conf_val = float(box.conf[0])

                    color = COLORS[cls_id % len(COLORS)]
                    lbl   = f"{CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else cls_id} {conf_val:.2f}"

                    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                    (tw, th), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                    cv2.rectangle(frame, (x1, y1 - th - 6), (x1 + tw, y1), color, -1)
                    cv2.putText(frame, lbl, (x1, y1 - 4),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1,
                                cv2.LINE_AA)

            # ── FPS overlay ──────────────────────────────────────────────
            t_end       = time.perf_counter()
            current_fps = 1.0 / max(t_end - t_start, 1e-6)
            fps         = alpha * fps + (1 - alpha) * current_fps

            cv2.putText(frame, f"FPS: {fps:.1f}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2,
                        cv2.LINE_AA)

            # Model name watermark (top-right corner)
            wm = label.split("[")[0].strip()
            (ww, wh), _ = cv2.getTextSize(wm, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
            cv2.putText(frame, wm, (frame.shape[1] - ww - 8, 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1,
                        cv2.LINE_AA)

            # ── Display ──────────────────────────────────────────────────
            cv2.imshow("Fastener-YOLO  |  Press 'q' to quit", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:
        cap.release()
        cv2.destroyAllWindows()
        print(f"\nStopped. Average FPS: {fps:.1f}")


if __name__ == "__main__":
    main()
