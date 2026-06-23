"""
================================================================================
  benchmark.py  —  Master Benchmark Suite  (Ablation Study)
================================================================================
  Produces all quantitative results for thesis Chapter 4.

  Features:
    0. Model complexity profiling  : file size (MB), params (M), GFLOPs
    1. Per-image latency profiling : pre-process / inference / NMS
    2. mAP@0.5, mAP@0.5:0.95, precision, recall, F1  (test split)
    3. Prediction confidence analysis — full distribution + per-class stats
       (designed to prove deployment reliability on nut-defect edge cases)
    4. Confusion matrix PNG  (via Ultralytics val)
    5. GPU temperature & power monitoring  (Desktop NVIDIA + Jetson Nano)
    6. Jetson Nano power-mode control  (nvpmodel + jetson_clocks)
    7. Export: per-image CSV, JSON summary, comparison CSV, LaTeX CSV
    8. Automated presentation-ready PNG visualisations:
         * Pareto Frontier        -- mAP@0.5:0.95  vs  inference latency
         * Confidence Stability   -- >=90 % vs <50 % per model  (bar chart)
         * Thermal/Power Timeline -- GPU temp & power per model (dual-axis)

  Supported ablation models:
    yolov5n  |  yolov8n  |  yolov8s  |  yolov8n_cbam
    yolov8n_dsconv  |  fastener_yolo  |  rtdetr_l

  Usage examples:
    python benchmark.py                                  # all trained models
    python benchmark.py --model fastener_yolo            # one model
    python benchmark.py --model yolov8n fastener_yolo    # specific models
    python benchmark.py --weights /path/to/best.pt       # arbitrary weights
    python benchmark.py --jetson --jetson-mode 10w       # Jetson 10W mode
    python benchmark.py --weights best.engine --jetson   # Jetson TensorRT
================================================================================
"""

from __future__ import annotations   # allows list[X] hints on Python 3.8

# ─────────────────────────────────────────────────────────────────────────────
# Standard library
# ─────────────────────────────────────────────────────────────────────────────
import argparse
import csv
import gc
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

# ─────────────────────────────────────────────────────────────────────────────
# Third-party (required)
# ─────────────────────────────────────────────────────────────────────────────
import numpy as np
import torch
from ultralytics import YOLO, RTDETR


def load_model(weights_path, model_name: str = ""):
    """Load weights with the correct Ultralytics wrapper.

    YOLO() applies the YOLO detect validator regardless of the underlying
    architecture, which produces class-index out-of-bounds errors when used
    with RT-DETR .engine files (Ultralytics issue; the RT-DETR head emits
    300 query-based detections whose indices go through a different
    post-processing path). Using RTDETR() routes the engine through
    rtdetr/val.py which handles this correctly.
    """
    if "rtdetr" in str(weights_path).lower() or "rtdetr" in model_name.lower():
        return RTDETR(str(weights_path))
    return YOLO(str(weights_path))

# ─────────────────────────────────────────────────────────────────────────────
# Third-party (optional) -- graceful degradation if not installed
# ─────────────────────────────────────────────────────────────────────────────
try:
    import matplotlib
    matplotlib.use("Agg")           # headless / Jetson-safe backend
    import matplotlib.pyplot as plt
    import seaborn as sns
    HAS_VIZ = True
except ImportError:
    HAS_VIZ = False
    print("[WARN] matplotlib / seaborn not found -- visualisations disabled.")
    print("       Install with:  pip install matplotlib seaborn")


# ==============================================================================
#  CONSTANTS
# ==============================================================================
ROOT           = Path(__file__).resolve().parent
ABLATION_DIR   = ROOT / "runs" / "ablation"
TENSORRT_DIR   = ROOT / "jetson_nano_tensorrt_models"
PROPOSED_MODEL = "fastener_yolo"      # highlighted in every comparative plot

CLASS_NAMES = [
    "2L", "8L", "8R", "Small", "XL", "XR",
    "XL2", "XR2", "Nut", "Small nut", "Big nut", "Inverted nut",
]
NUM_CLASSES = len(CLASS_NAMES)

# "Nut" (class 8) is the CORRECT / expected nut — it is NOT a defect.
# The three defect variants are wrong-type / missing / inverted nuts, which
# trigger a rejection in the conveyor belt logic (see jetson_gui.py + parts_lut.json).
# NUT_CLASSES is used only for the "<- defect class" annotation in printouts;
# it has no effect on any computed metric (mAP, precision, recall, F1).
NUT_CLASSES = {"Small nut", "Big nut", "Inverted nut"}

ALL_MODELS = [
    "yolov5n",
    "yolov8n",
    "yolov8s",
    "yolov8n_cbam",
    "yolov8n_dsconv",
    "fastener_yolo",
    "rtdetr_l",
]

# Models that require CBAM / DSConv ultralytics patches before loading
NEEDS_PATCH = {"yolov8n_cbam", "yolov8n_dsconv", "fastener_yolo"}

# -- Jetson Orin Nano Power Modes (Updated from nvpmodel.conf) --------------
# Mode 0 = 15W
# Mode 1 = 25W (Your current default)
# Mode 2 = MAXN_SUPER (Unrestricted clocks)
JETSON_POWER_MODES: dict[str, int] = {
    "15w":  0,
    "25w":  1,
    "max":  2,  # MAXN_SUPER
}
THERMAL_SETTLE_SECS = 30    # wait after nvpmodel change for thermals to settle

# -- Per-model colour palette (used in all plots) -----------------------------
MODEL_COLORS: dict[str, str] = {
    "yolov5n":        "#4C72B0",
    "yolov8n":        "#DD8452",
    "yolov8s":        "#55A868",
    "yolov8n_cbam":   "#C44E52",
    "yolov8n_dsconv": "#8172B2",
    "fastener_yolo":  "#E8000B",   # proposed model -- vivid red
    "rtdetr_l":       "#937860",
}

# CSV fields to strip before writing comparison tables (internal / non-scalar)
_CSV_EXCLUDE = frozenset({"_gpu_timeline"})

# Number of test images sampled for the attention / feature heatmap panel
N_ATTN_SAMPLES = 8


# ==============================================================================
#  ARGUMENT PARSING
# ==============================================================================
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Master Benchmark Suite -- Ablation Study (Chapter 4)"
    )
    p.add_argument(
        "--model", type=str, nargs="*", default=None,
        help="Model name(s) to benchmark. Default: all found in runs/ablation/.",
    )
    p.add_argument(
        "--weights", type=str, default=None,
        help="Direct path to .pt / .engine weights (overrides --model).",
    )
    p.add_argument(
        "--data", type=str, default=str(ROOT / "data.yaml"),
        help="Path to data.yaml  (default: <repo>/data.yaml)",
    )
    p.add_argument("--imgsz",  type=int,   default=640,   help="Inference image size  (default: 640)")
    p.add_argument("--conf",   type=float, default=0.001, help="Confidence threshold for mAP evaluation  (default: 0.001)")
    p.add_argument("--iou",    type=float, default=0.6,   help="IoU threshold for NMS  (default: 0.6)")
    p.add_argument("--device", type=str,   default="0",   help="Device: '0' for first GPU, 'cpu' for CPU  (default: '0')")
    p.add_argument("--warmup", type=int,   default=10,    help="Warm-up iterations before timing  (default: 10)")
    p.add_argument(
        "--jetson", action="store_true",
        help="Enable Jetson Nano GPU monitoring via /sys fs.",
    )
    p.add_argument(
        "--jetson-mode",
        choices=["15w", "25w", "max"], # Updated choices
        default=None,
        help=(
            "Set Jetson Orin Nano power mode. "
            "15w -> nvpmodel -m 0. "
            "25w -> nvpmodel -m 1. "
            "max -> nvpmodel -m 2 (MAXN_SUPER)."
        ),
    )
    p.add_argument(
        "--output-dir", type=str, default="benchmark_results",
        help="Root directory for all saved results  (default: benchmark_results)",
    )
    p.add_argument(
        "--no-viz", action="store_true",
        help="Skip automated visualisation generation.",
    )
    p.add_argument(
        "--all-seeds", action="store_true",
        help=(
            "Benchmark ALL available seed runs per model and report mean ± std "
            "across seeds.  Produces ablation_stats.csv with 95%% confidence "
            "intervals.  Recommended for thesis / publication-quality results."
        ),
    )
    p.add_argument(
        "--seeds", type=str, default=None,
        help=(
            "Comma-separated seed numbers to include when --all-seeds is active. "
            "Example: --seeds 42,123,456   (default: all seeds found on disk)"
        ),
    )
    p.add_argument(
        "--tensorrt", action="store_true",
        help=(
            "Benchmark TensorRT .engine files from jetson_nano_tensorrt_models/ "
            "instead of .pt weights from runs/ablation/. "
            "Run export_tensorrt.py first to generate the engines."
        ),
    )
    p.add_argument(
        "--ablation-dir", type=str, default=None,
        help=(
            "Directory containing trained PyTorch model folders "
            "(<name>_seed<N>/weights/best.pt). Defaults to <repo>/runs/ablation. "
            "Use this on Jetson to point at the full-pic models, e.g. "
            "--ablation-dir '~/Desktop/hafiz/v2/ablation (full pic) complete'."
        ),
    )
    p.add_argument(
        "--tensorrt-dir", type=str, default=None,
        help=(
            "Directory containing TensorRT engine folders (<name>_seed<N>/*.engine). "
            "Defaults to <repo>/jetson_nano_tensorrt_models. Use this on Jetson "
            "to point at the v2 engines, e.g. --tensorrt-dir '~/Desktop/hafiz/v2/tensorrt_engines_full'."
        ),
    )
    return p.parse_args()


# ==============================================================================
#  JETSON NANO POWER-MODE CONTROL
# ==============================================================================
def set_jetson_power_mode(mode: str) -> bool:
    """
    Switch Jetson Nano to the requested nvpmodel power profile, lock clocks
    with jetson_clocks, then wait for thermals to settle.

    Args:
        mode: One of '5w', '10w', 'max'  (case-insensitive)

    Returns:
        True on success, False if nvpmodel is unavailable (e.g. desktop PC).
    """
    mode_id = JETSON_POWER_MODES.get(mode.lower())
    if mode_id is None:
        print(f"  [WARN] Unknown Jetson mode '{mode}' -- skipping.")
        return False

    if shutil.which("nvpmodel") is None:
        print("  [WARN] nvpmodel not found -- power mode change skipped.")
        print("         (Expected on a desktop machine; safe to ignore.)")
        return False

    print(f"\n{'='*60}")
    print(f"  Jetson Power Mode -> {mode.upper()}  (nvpmodel -m {mode_id})")
    print(f"{'='*60}")

    # -- Set power mode -------------------------------------------------------
    try:
        subprocess.run(
            ["sudo", "nvpmodel", "-m", str(mode_id)],
            check=True, timeout=30,
        )
        print(f"  [OK] nvpmodel set to mode {mode_id} ({mode.upper()})")
    except subprocess.CalledProcessError as e:
        print(f"  [ERROR] nvpmodel exited with code {e.returncode}.")
        print("          Ensure the script is run with sudo privileges.")
        return False
    except subprocess.TimeoutExpired:
        print("  [ERROR] nvpmodel timed out after 30 s.")
        return False

    # -- Lock clocks for deterministic benchmark results ----------------------
    if shutil.which("jetson_clocks"):
        try:
            subprocess.run(["sudo", "jetson_clocks"], check=True, timeout=30)
            print("  [OK] jetson_clocks: all clocks locked to maximum.")
        except Exception as e:
            print(f"  [WARN] jetson_clocks failed: {e}")
    else:
        print("  [WARN] jetson_clocks not found -- clocks not locked.")

    # -- Thermal settling delay -----------------------------------------------
    print(
        f"  Waiting {THERMAL_SETTLE_SECS} s for thermals to settle ...",
        end="", flush=True,
    )
    time.sleep(THERMAL_SETTLE_SECS)
    print(" done.")

    return True


# ==============================================================================
#  GPU MONITORING  (Desktop NVIDIA via nvidia-smi + Jetson /sys fs)
# ==============================================================================
class GPUMonitor:
    """
    Background thread that samples GPU temperature (Celsius) and power draw
    (milliwatts) at a configurable interval.

    Works on:
      - Desktop NVIDIA GPUs  (nvidia-smi)
      - Jetson Nano           (/sys thermal zones + INA3221 power rail)
    """

    def __init__(self, jetson: bool = False, interval: float = 0.5):
        self.jetson   = jetson
        self.interval = interval
        self.temps:      list[float] = []
        self.powers:     list[float] = []
        self.timestamps: list[float] = []   # seconds relative to start()
        self._t0     = 0.0
        self._stop   = threading.Event()
        self._thread = None

    def start(self) -> None:
        self._stop.clear()
        self._t0     = time.time()
        self._thread = threading.Thread(target=self._poll, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _poll(self) -> None:
        while not self._stop.is_set():
            temp, power = self._read()
            if temp is not None:
                self.temps.append(temp)
                self.powers.append(power if power is not None else 0.0)
                self.timestamps.append(time.time() - self._t0)
            self._stop.wait(self.interval)

    def _read(self):
        return self._read_jetson() if self.jetson else self._read_nvidia_smi()

    @staticmethod
    def _read_nvidia_smi():
        try:
            raw = subprocess.check_output(
                ["nvidia-smi",
                 "--query-gpu=temperature.gpu,power.draw",
                 "--format=csv,noheader,nounits"],
                timeout=5, text=True, stderr=subprocess.DEVNULL,
            ).strip()
            parts = raw.split(",")
            return float(parts[0].strip()), float(parts[1].strip()) * 1000  # W->mW
        except Exception:
            return None, None

    @staticmethod
    def _read_jetson():
        temp, power = None, None
        # Temperature -- scan thermal zones for the GPU zone
        for zone in sorted(Path("/sys/class/thermal/").glob("thermal_zone*")):
            try:
                if "gpu" in (zone / "type").read_text().strip().lower():
                    temp = int((zone / "temp").read_text().strip()) / 1000.0
                    break
            except Exception:
                continue
        # Power -- INA3221 rail 0 (total board on Nano)
        ina = Path("/sys/bus/i2c/drivers/ina3221x/6-0040/iio:device0")
        if ina.exists():
            try:
                rails = sorted(ina.glob("in_power*_input"))
                if rails:
                    power = float(rails[0].read_text().strip())  # mW
            except Exception:
                pass
        return temp, power

    def summary(self) -> dict:
        if not self.temps:
            return {}
        return {
            "gpu_temp_mean_C":   round(float(np.mean(self.temps)),  1),
            "gpu_temp_max_C":    round(float(np.max(self.temps)),   1),
            "gpu_temp_min_C":    round(float(np.min(self.temps)),   1),
            "gpu_power_mean_mW": round(float(np.mean(self.powers)), 1),
            "gpu_power_max_mW":  round(float(np.max(self.powers)),  1),
            "samples":           len(self.temps),
        }

    def get_timeline(self) -> dict:
        """Return raw timeline arrays used by the thermal visualisation."""
        return {
            "timestamps": list(self.timestamps),
            "temps":      list(self.temps),
            "powers":     list(self.powers),
        }


# ==============================================================================
#  CUSTOM MODULE PATCH  (CBAM / DSConv)
# ==============================================================================
def ensure_patches() -> None:
    """Register CBAM / DSConv modules with Ultralytics if not already present."""
    try:
        from ultralytics.nn.modules.conv import CBAM, DSConv  # noqa: F401
    except ImportError:
        print("  [PATCH] Running patch_ultralytics.py ...")
        patch = ROOT / "patch_ultralytics.py"
        if not patch.exists():
            sys.exit("ERROR: patch_ultralytics.py not found.")
        result = subprocess.run(
            [sys.executable, str(patch)], capture_output=True, text=True
        )
        print(result.stdout)
        if result.returncode != 0:
            print(result.stderr)
            sys.exit("ERROR: Patching failed.")
        import importlib
        import ultralytics.nn.modules.conv as _conv_mod
        importlib.reload(_conv_mod)
        print("  [PATCH] Done.")


# ==============================================================================
#  PHASE 0 -- MODEL COMPLEXITY PROFILING  (file size, params, GFLOPs)
# ==============================================================================
def profile_model_complexity(model: YOLO, weights: Path, imgsz: int = 640) -> dict:
    """
    Extract physical file size, total parameter count, and GFLOPs.

    GFLOPs strategy (priority order):
      1. Ultralytics model.info(verbose=False, imgsz=X) ->
         tuple (layers, params, grads, GFLOPs)
      2. thop  (if installed:  pip install thop)
      3. None  (graceful degradation -- field left as null in JSON/CSV)

    Returns:
        dict with keys: file_size_mb, num_params_M, gflops
    """
    result = {
        "file_size_mb": round(weights.stat().st_size / 1e6, 2),
        "num_params_M": None,
        "gflops":       None,
    }

    # -- TensorRT engines: compiled binary -- params/GFLOPs not inspectable --
    # model.model is a plain str (the engine path), not a nn.Module.
    # Look up the values from the corresponding .pt benchmark_summary.json
    # produced by an earlier standard benchmark run.
    if weights.suffix == ".engine":
        import re as _re
        import json as _json
        base_name = _re.sub(r"_seed\d+$", "", weights.parent.name)
        summary_json = ROOT / "benchmark_results" / base_name / "benchmark_summary.json"
        if summary_json.exists():
            try:
                with open(summary_json) as _f:
                    _prior = _json.load(_f)
                if _prior.get("num_params_M") is not None:
                    result["num_params_M"] = _prior["num_params_M"]
                if _prior.get("gflops") is not None:
                    result["gflops"] = _prior["gflops"]
                print("  [INFO] params/GFLOPs sourced from prior .pt benchmark summary.")
            except Exception:
                pass
        if result["num_params_M"] is None:
            print("  [INFO] TensorRT engine: params/GFLOPs N/A (run .pt benchmark first to populate).")
        return result

    # -- Parameter count ------------------------------------------------------
    try:
        n = sum(p.numel() for p in model.model.parameters())
        result["num_params_M"] = round(n / 1e6, 3)
    except Exception as e:
        print(f"  [WARN] Parameter count failed: {e}")

    # -- GFLOPs via Ultralytics built-in --------------------------------------
    try:
        info = model.info(verbose=False, imgsz=imgsz)
        # Returned tuple: (nlayers, nparams, ngrad, GFLOPs)
        if isinstance(info, (list, tuple)) and len(info) >= 4:
            result["gflops"] = round(float(info[3]), 2)
    except Exception:
        pass   # fall through to thop

    # -- GFLOPs via thop (fallback) -------------------------------------------
    # IMPORTANT: thop.profile() registers forward hooks on every sub-module to
    # count FLOPs but never removes them.  If predict() is called on the same
    # model object afterward the stale hooks fire and raise:
    #   AttributeError: 'ReLU' object has no attribute 'total_ops'
    # We therefore scrub ALL forward hooks from the model after profiling.
    if result["gflops"] is None:
        try:
            from thop import profile as thop_profile  # type: ignore
            dummy = torch.zeros(1, 3, imgsz, imgsz)
            flops, _ = thop_profile(model.model, inputs=(dummy,), verbose=False)
            result["gflops"] = round(flops / 1e9, 2)
        except ImportError:
            pass   # thop not installed; leave as None
        except Exception as e:
            print(f"  [WARN] thop GFLOPs failed: {e}")
        finally:
            # Always scrub thop's leftover hooks regardless of success/failure
            try:
                for m in model.model.modules():
                    m._forward_hooks.clear()
                    m._forward_pre_hooks.clear()
                    for attr in ("total_ops", "total_params"):
                        if hasattr(m, attr):
                            delattr(m, attr)
            except Exception:
                pass

    return result


# ==============================================================================
#  PHASE 1 -- PER-IMAGE LATENCY PROFILING
# ==============================================================================
def profile_latency(
    model,
    test_images,
    imgsz: int,
    conf: float,
    iou: float,
    device: str,
    warmup: int = 10,
) -> list:
    """
    Run inference on every test image and record individual latencies
    broken down into pre-process / inference / post-process (NMS).

    Returns:
        list[dict] -- one entry per image with timing fields in ms
    """
    # -- Warm-up (excluded from timing) ---------------------------------------
    warmup_imgs = test_images[:min(warmup, len(test_images))]
    print(f"\n  Warm-up: {len(warmup_imgs)} iterations ...", end=" ", flush=True)
    for img in warmup_imgs:
        model.predict(source=str(img), imgsz=imgsz, conf=conf, iou=iou,
                      verbose=False, device=device)
    print("done.")

    if torch.cuda.is_available() and device != "cpu":
        torch.cuda.synchronize()

    print(f"  Profiling {len(test_images)} images ...\n")
    log = []
    t0  = time.perf_counter()

    for i, img_path in enumerate(test_images):
        preds  = model.predict(
            source=str(img_path), imgsz=imgsz, conf=conf, iou=iou,
            verbose=False, device=device,
        )
        speed  = preds[0].speed   # {preprocess, inference, postprocess} in ms
        t_pre  = speed.get("preprocess",  0.0)
        t_inf  = speed.get("inference",   0.0)
        t_post = speed.get("postprocess", 0.0)

        log.append({
            "image":          img_path.name,
            "preprocess_ms":  round(t_pre,                  3),
            "inference_ms":   round(t_inf,                  3),
            "postprocess_ms": round(t_post,                 3),
            "total_ms":       round(t_pre + t_inf + t_post, 3),
            "detections":     len(preds[0].boxes),
        })

        if (i + 1) % 200 == 0 or (i + 1) == len(test_images):
            elapsed = time.perf_counter() - t0
            avg_ms  = np.mean([r["total_ms"] for r in log])
            print(
                f"    [{i+1:>5}/{len(test_images)}]  "
                f"avg {avg_ms:.1f} ms/img  "
                f"({(i+1)/elapsed:.1f} img/s)"
            )

    return log


# ==============================================================================
#  PHASE 3 -- PREDICTION CONFIDENCE ANALYSIS
# ==============================================================================
def profile_confidence(
    model,
    test_images,
    imgsz: int,
    device: str,
    conf_thresh: float = 0.25,
) -> dict:
    """
    Run inference at a realistic operating threshold and collect every
    detection's confidence score, broken down by class.

    This is the key differentiator when mAP values are similar.  In nut
    inspection, high average confidence = a model that does not hesitate on
    critical defects (Inverted nut / missing nut edge cases).

    NUT_CLASSES receive a special annotation in the printout for quick
    identification during presentation.

    Returns:
        dict with overall and per-class confidence statistics + distribution
    """
    print("\n" + "=" * 60)
    print("  PHASE 3 -- Prediction Confidence Analysis")
    print(f"  Operating threshold: {conf_thresh}")
    print("=" * 60)

    all_confs        = []
    per_class_confs  = defaultdict(list)
    total_dets       = 0
    images_with_dets = 0

    for i, img_path in enumerate(test_images):
        preds = model.predict(
            source=str(img_path), imgsz=imgsz,
            conf=conf_thresh, iou=0.6,
            verbose=False, device=device,
        )
        boxes = preds[0].boxes
        if len(boxes) > 0:
            images_with_dets += 1
            confs   = boxes.conf.cpu().numpy()
            cls_ids = boxes.cls.cpu().numpy().astype(int)
            all_confs.extend(confs.tolist())
            total_dets += len(confs)
            for c, s in zip(cls_ids, confs):
                per_class_confs[int(c)].append(float(s))

        if (i + 1) % 500 == 0 or (i + 1) == len(test_images):
            print(f"    [{i+1:>5}/{len(test_images)}]  detections so far: {total_dets}")

    arr = np.array(all_confs) if all_confs else np.array([0.0])

    # Confidence distribution bins
    bins       = [0.25, 0.50, 0.75, 0.90, 0.95, 1.01]
    bin_labels = ["0.25-0.50", "0.50-0.75", "0.75-0.90", "0.90-0.95", "0.95-1.00"]
    counts, _  = np.histogram(arr, bins=bins)
    conf_dist  = {lbl: int(c) for lbl, c in zip(bin_labels, counts)}

    # Per-class statistics
    per_class_stats = {}
    for cls_id in sorted(per_class_confs):
        scores = np.array(per_class_confs[cls_id])
        cname  = CLASS_NAMES[cls_id] if cls_id < NUM_CLASSES else str(cls_id)
        per_class_stats[cname] = {
            "count":        len(scores),
            "mean":         round(float(np.mean(scores)),   4),
            "median":       round(float(np.median(scores)), 4),
            "std":          round(float(np.std(scores)),    4),
            "min":          round(float(np.min(scores)),    4),
            "max":          round(float(np.max(scores)),    4),
            "pct_above_90": round(float(np.mean(scores >= 0.90) * 100), 1),
            "pct_above_95": round(float(np.mean(scores >= 0.95) * 100), 1),
        }

    low_rate  = float(np.mean(arr < 0.50)  * 100)
    high_rate = float(np.mean(arr >= 0.90) * 100)

    conf_results = {
        "conf_threshold_used":    conf_thresh,
        "total_detections":       total_dets,
        "images_with_detections": images_with_dets,
        "images_total":           len(test_images),
        "overall_mean":           round(float(np.mean(arr)),     4),
        "overall_median":         round(float(np.median(arr)),   4),
        "overall_std":            round(float(np.std(arr)),      4),
        "overall_min":            round(float(np.min(arr)),      4),
        "overall_max":            round(float(np.max(arr)),      4),
        "pct_below_50":           round(low_rate,                2),
        "pct_above_90":           round(high_rate,               2),
        "pct_above_95":           round(float(np.mean(arr >= 0.95) * 100), 2),
        "distribution":           conf_dist,
        "per_class":              per_class_stats,
    }

    # -- Print summary --------------------------------------------------------
    print(f"\n  -- Overall Confidence (threshold={conf_thresh}) --")
    print(f"  Total detections  : {total_dets}")
    print(f"  Mean confidence   : {conf_results['overall_mean']:.4f}")
    print(f"  Median confidence : {conf_results['overall_median']:.4f}")
    print(f"  Std deviation     : {conf_results['overall_std']:.4f}")
    print(f"  Low conf (<0.50)  : {conf_results['pct_below_50']:.1f}%")
    print(f"  High conf (>=0.90): {conf_results['pct_above_90']:.1f}%")
    print(f"  Very high (>=0.95): {conf_results['pct_above_95']:.1f}%")

    print(f"\n  -- Distribution --")
    for lbl, cnt in conf_dist.items():
        pct = cnt / total_dets * 100 if total_dets > 0 else 0
        print(f"    {lbl}: {cnt:>7d}  ({pct:5.1f}%)  {'#'*int(pct/2)}")

    print(f"\n  -- Per-Class Confidence --")
    print(f"  {'Class':<15s} {'Count':>6s} {'Mean':>7s} {'Median':>7s} "
          f"{'>=0.90':>7s} {'>=0.95':>7s}  Note")
    print(f"  {'-'*15} {'-'*6} {'-'*7} {'-'*7} {'-'*7} {'-'*7}  ----")
    for cname, s in per_class_stats.items():
        note = "<- defect class" if cname in NUT_CLASSES else ""
        print(f"  {cname:<15s} {s['count']:>6d} {s['mean']:>7.4f} "
              f"{s['median']:>7.4f} {s['pct_above_90']:>6.1f}% "
              f"{s['pct_above_95']:>6.1f}%  {note}")

    return conf_results


# ==============================================================================
#  PHASE 2 -- mAP / PRECISION / RECALL / F1  (Ultralytics val runner)
# ==============================================================================
def evaluate_map(
    model,
    data_yaml: str,
    imgsz: int,
    conf: float,
    iou: float,
    device: str,
    output_dir: Path,
) -> dict:
    """
    Run the full Ultralytics validation pipeline on the test split.

    Returns:
        dict with mAP50, mAP50-95, precision, recall, F1, per-class AP@0.5
    """
    print("\n" + "=" * 60)
    print("  PHASE 2 -- mAP Evaluation on Test Split")
    print("=" * 60)

    # Direct Ultralytics val output into the model's own benchmark folder
    # (avoids generic runs/detect/val, val2, val3 ... noise).
    # exist_ok=True prevents Ultralytics from appending a counter suffix.
    output_dir.mkdir(parents=True, exist_ok=True)
    metrics = model.val(
        data=data_yaml, split="test",
        imgsz=imgsz, conf=conf, iou=iou,
        device=device, plots=True, save_json=False, verbose=True,
        project=str(output_dir),
        name="val",
        exist_ok=True,
    )

    mp      = float(metrics.results_dict.get("metrics/precision(B)", 0))
    mr      = float(metrics.results_dict.get("metrics/recall(B)",    0))
    map50   = float(metrics.results_dict.get("metrics/mAP50(B)",     0))
    map5095 = float(metrics.results_dict.get("metrics/mAP50-95(B)",  0))
    f1      = 2 * mp * mr / (mp + mr) if (mp + mr) > 0 else 0.0

    # Per-class AP@0.5
    per_class_ap50 = {}
    if hasattr(metrics, "box"):
        ap50_arr = getattr(metrics.box, "ap50",           [])
        cls_idx  = getattr(metrics.box, "ap_class_index", list(range(len(ap50_arr))))
        for j, cidx in enumerate(cls_idx):
            cname = CLASS_NAMES[int(cidx)] if int(cidx) < NUM_CLASSES else str(cidx)
            per_class_ap50[cname] = round(float(ap50_arr[j]), 4)

    # val/ is now a sub-folder of output_dir — copy confusion matrices up one
    # level so they sit alongside the JSON / CSV artefacts for convenience.
    val_dir = Path(metrics.save_dir) if hasattr(metrics, "save_dir") else None
    for cm_name in ("confusion_matrix.png", "confusion_matrix_normalized.png"):
        if val_dir and (val_dir / cm_name).exists():
            dest = output_dir / cm_name
            if not dest.exists():
                shutil.copy2(val_dir / cm_name, dest)
            print(f"  {cm_name}  ->  {dest}")

    return {
        "precision":      round(mp,      4),
        "recall":         round(mr,      4),
        "F1":             round(f1,      4),
        "mAP50":          round(map50,   4),
        "mAP50-95":       round(map5095, 4),
        "per_class_AP50": per_class_ap50,
    }


# ==============================================================================
#  VISUALISATIONS  (matplotlib + seaborn)
# ==============================================================================

def _apply_style() -> None:
    """Apply a clean whitegrid style; handles renamed styles across versions."""
    for style in ("seaborn-v0_8-whitegrid", "seaborn-whitegrid"):
        try:
            plt.style.use(style)
            return
        except OSError:
            continue


def _compute_pareto_frontier(points: list) -> list:
    """
    Return indices of Pareto-optimal points where we want to
    MINIMISE x (latency) and MAXIMISE y (accuracy).

    Point p is Pareto-optimal if no other point q satisfies both:
        q.x <= p.x   AND   q.y >= p.y   (with at least one strict inequality)
    """
    pareto = []
    for i, (xi, yi) in enumerate(points):
        dominated = any(
            (xj <= xi and yj >= yi and (xj < xi or yj > yi))
            for j, (xj, yj) in enumerate(points) if j != i
        )
        if not dominated:
            pareto.append(i)
    return sorted(pareto, key=lambda i: points[i][0])


def generate_pareto_plot(results: list, output_dir: Path) -> None:
    """
    Scatter plot: Inference Latency (ms/image) vs mAP@0.5:0.95.

    Each model is a labelled scatter point with a unique colour.
    The proposed model (fastener_yolo) uses a star marker + bold annotation.
    A dashed Pareto frontier curve shows the accuracy-speed trade-off boundary.

    When results contain ``inference_ms_std`` / ``mAP50-95_std`` fields
    (produced by --all-seeds aggregation), ±1 std error crosses are drawn
    on each point so the reader can immediately see cross-seed variance.
    """
    if not HAS_VIZ:
        return
    _apply_style()
    fig, ax = plt.subplots(figsize=(10, 7))
    pts = [(r["inference_ms"], r["mAP50-95"]) for r in results]
    multi_seed = any(r.get("inference_ms_std") is not None for r in results)

    for r, (x, y) in zip(results, pts):
        name    = r["model"]
        is_prop = name == PROPOSED_MODEL
        color   = MODEL_COLORS.get(name, "#888888")

        # Error bars: ±1 std in both axes (only when multi-seed)
        xerr = r.get("inference_ms_std") if multi_seed else None
        yerr = r.get("mAP50-95_std")     if multi_seed else None
        if xerr is not None or yerr is not None:
            ax.errorbar(
                x, y,
                xerr=xerr, yerr=yerr,
                fmt="none",
                ecolor=color, elinewidth=1.8, capsize=5, capthick=1.5,
                zorder=4, alpha=0.75,
            )

        ax.scatter(
            x, y,
            s          = 400 if is_prop else 120,
            c          = color,
            marker     = "*" if is_prop else "o",
            zorder     = 6 if is_prop else 5,
            edgecolors = "black",
            linewidths = 2.0 if is_prop else 1.2,
            label      = name,
        )
        ax.annotate(
            name, (x, y),
            textcoords="offset points",
            xytext=(10, 6) if is_prop else (7, 4),
            fontsize=9,
            fontweight="bold" if is_prop else "normal",
        )

    # Pareto frontier curve (based on mean values)
    p_idx = _compute_pareto_frontier(pts)
    if len(p_idx) > 1:
        px = [pts[i][0] for i in p_idx]
        py = [pts[i][1] for i in p_idx]
        ax.plot(px, py, "k--", alpha=0.45, linewidth=1.8,
                label="Pareto Frontier", zorder=3)
        ax.fill_between(px, py, alpha=0.06, color="grey", zorder=2)

    ax.set_xlabel("Inference Latency (ms / image)", fontsize=12)
    ax.set_ylabel("mAP @ 0.5:0.95", fontsize=12)
    subtitle = "  (error bars = ±1 std across seeds)" if multi_seed else ""
    ax.set_title(
        f"Pareto Frontier: Accuracy vs. Inference Speed{subtitle}\n"
        "(closer to top-left corner = better trade-off)",
        fontsize=13, fontweight="bold", pad=14,
    )
    ax.legend(loc="lower right", fontsize=9, framealpha=0.9)
    ax.grid(True, alpha=0.35)
    plt.tight_layout()

    out_path = output_dir / "pareto_frontier.png"
    fig.savefig(str(out_path), dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Pareto plot          -> {out_path}")


def generate_confidence_bar_chart(results: list, output_dir: Path) -> None:
    """
    Grouped bar chart comparing prediction confidence stability per model.

    Two bars per model:
      Green -- % detections with confidence >= 90 %  (highly reliable)
      Red   -- % detections with confidence <  50 %  (uncertain / borderline)

    When --all-seeds results are passed, ±1 std error bars are drawn on each
    bar to show cross-seed reproducibility of the confidence behaviour.
    """
    if not HAS_VIZ:
        return
    _apply_style()

    names    = [r["model"]             for r in results]
    pct_high = [r["conf_pct_above_90"] for r in results]
    pct_low  = [r["conf_pct_below_50"] for r in results]
    multi_seed = any(r.get("conf_pct_above_90_std") is not None for r in results)
    err_high = [r.get("conf_pct_above_90_std") or 0 for r in results] if multi_seed else None
    err_low  = [r.get("conf_pct_below_50_std")  or 0 for r in results] if multi_seed else None

    x     = np.arange(len(names))
    width = 0.35
    fig, ax = plt.subplots(figsize=(12, 6))

    bar_kw_high = dict(
        label=">= 90% confidence  (reliable)",
        color="#2ecc71", edgecolor="black", linewidth=0.8,
    )
    bar_kw_low = dict(
        label="<  50% confidence  (uncertain)",
        color="#e74c3c", edgecolor="black", linewidth=0.8,
    )
    err_kw = dict(ecolor="#333333", elinewidth=1.4, capsize=5, capthick=1.4)

    bars_high = ax.bar(
        x - width / 2, pct_high, width,
        yerr=err_high, error_kw=err_kw if err_high else {},
        **bar_kw_high,
    )
    bars_low = ax.bar(
        x + width / 2, pct_low, width,
        yerr=err_low, error_kw=err_kw if err_low else {},
        **bar_kw_low,
    )

    # Thicker border on the proposed model's bars for visual emphasis
    for idx, name in enumerate(names):
        if name == PROPOSED_MODEL:
            for bar_group in (bars_high, bars_low):
                bar_group[idx].set_edgecolor("#000000")
                bar_group[idx].set_linewidth(2.8)

    # Value labels above each bar
    for bar in list(bars_high) + list(bars_low):
        h = bar.get_height()
        if h > 0.1:
            ax.text(
                bar.get_x() + bar.get_width() / 2, h + 0.4,
                f"{h:.1f}%", ha="center", va="bottom", fontsize=8,
            )

    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=25, ha="right", fontsize=10)
    ax.set_ylabel("Percentage of Detections (%)", fontsize=12)
    ax.set_ylim(
        0,
        max(max(pct_high, default=0), max(pct_low, default=0)) * 1.25 + 5,
    )
    subtitle = "  (error bars = ±1 std across seeds)" if multi_seed else ""
    ax.set_title(
        f"Confidence Stability: High-Confidence vs. Uncertain Detections{subtitle}\n"
        "(conf threshold = 0.25 -- higher green bar = more reliable deployment)",
        fontsize=13, fontweight="bold", pad=12,
    )
    ax.legend(fontsize=10)
    ax.grid(axis="y", alpha=0.35)
    plt.tight_layout()

    out_path = output_dir / "confidence_stability.png"
    fig.savefig(str(out_path), dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Confidence chart     -> {out_path}")


def generate_thermal_timelines(results: list, output_dir: Path) -> None:
    """
    Combined figure with one dual-axis subplot per model showing:
      Left Y-axis  : GPU Temperature (Celsius) -- solid red line
      Right Y-axis : Power Draw (mW)            -- dashed blue line

    Only models that produced GPU monitoring data are included.
    The proposed model's subplot title is starred for quick identification.
    """
    if not HAS_VIZ:
        return

    with_data = [
        r for r in results
        if r.get("_gpu_timeline")
        and len(r["_gpu_timeline"].get("temps", [])) > 0
    ]
    if not with_data:
        print("  [INFO] No GPU timeline data available -- thermal plot skipped.")
        return

    _apply_style()
    n     = len(with_data)
    ncols = min(3, n)
    nrows = (n + ncols - 1) // ncols

    fig, axes = plt.subplots(
        nrows, ncols,
        figsize=(6 * ncols, 4.5 * nrows),
        squeeze=False,
    )

    COLOR_TEMP  = "#e74c3c"
    COLOR_POWER = "#2980b9"

    for idx, r in enumerate(with_data):
        tl   = r["_gpu_timeline"]
        t    = np.array(tl["timestamps"])
        temp = np.array(tl["temps"])
        pwr  = np.array(tl["powers"])
        name = r["model"]

        row, col = divmod(idx, ncols)
        ax1 = axes[row][col]
        ax2 = ax1.twinx()

        ln1 = ax1.plot(t, temp, color=COLOR_TEMP,  linewidth=1.6, label="Temp (C)")
        ln2 = ax2.plot(t, pwr,  color=COLOR_POWER, linewidth=1.6,
                       linestyle="--", label="Power (mW)")

        ax1.set_xlabel("Time (s)", fontsize=9)
        ax1.set_ylabel("GPU Temp (C)",    color=COLOR_TEMP,  fontsize=9)
        ax2.set_ylabel("Power Draw (mW)", color=COLOR_POWER, fontsize=9)
        ax1.tick_params(axis="y", labelcolor=COLOR_TEMP)
        ax2.tick_params(axis="y", labelcolor=COLOR_POWER)

        is_prop = name == PROPOSED_MODEL
        ax1.set_title(
            f"{'[Proposed]  ' if is_prop else ''}{name}",
            fontsize=11,
            fontweight="bold" if is_prop else "normal",
            color=MODEL_COLORS.get(name, "black"),
        )

        # Combined legend for both axes
        lns  = ln1 + ln2
        labs = [ln.get_label() for ln in lns]
        ax1.legend(lns, labs, fontsize=8, loc="upper left")
        ax1.grid(True, alpha=0.3)

    # Hide any unused subplot cells
    for idx in range(n, nrows * ncols):
        row, col = divmod(idx, ncols)
        axes[row][col].set_visible(False)

    fig.suptitle(
        "GPU Thermal & Power Draw Timeline  (per model)",
        fontsize=14, fontweight="bold", y=1.01,
    )
    plt.tight_layout()

    out_path = output_dir / "thermal_power_timeline.png"
    fig.savefig(str(out_path), dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Thermal timeline     -> {out_path}")


def generate_seed_consistency_chart(
    per_model_seeds: dict,
    output_dir: Path,
) -> None:
    """
    Reproducibility figure — 4 key metrics, one subplot each:
        mAP@0.5:0.95  |  F1 Score  |  Inference ms  |  Mean Confidence

    For each metric:
      - One bar per model showing the cross-seed mean (model colour).
      - ±1 std error whiskers on each bar.
      - Individual seed values overlaid as scatter dots (one per seed).
      - Proposed model bar outlined in thick black for emphasis.

    This figure is the direct evidence of training-seed reproducibility.
    Save it as ``seed_consistency.png`` in the output directory.
    """
    if not HAS_VIZ:
        return

    METRICS = [
        ("mAP50-95",     "mAP @ 0.5:0.95",        "higher is better"),
        ("F1",           "F1 Score",               "higher is better"),
        ("inference_ms", "Inference Latency (ms)",  "lower is better"),
        ("conf_mean",    "Mean Detection Confidence", "higher is better"),
    ]

    models     = list(per_model_seeds.keys())
    n_metrics  = len(METRICS)
    _apply_style()
    fig, axes  = plt.subplots(1, n_metrics, figsize=(5 * n_metrics, 6), squeeze=False)

    SEED_MARKERS = ["o", "s", "^", "D", "v", "P", "X"]
    # Build a seed-number -> marker map dynamically
    all_seeds_seen = sorted({
        r.get("_seed") for sr_list in per_model_seeds.values()
        for r in sr_list if r.get("_seed") is not None
    })
    seed_marker = {s: SEED_MARKERS[i % len(SEED_MARKERS)]
                   for i, s in enumerate(all_seeds_seen)}

    for col, (field, ylabel, direction) in enumerate(METRICS):
        ax = axes[0][col]
        x_pos = np.arange(len(models))

        for xi, model_name in enumerate(models):
            seed_results = per_model_seeds[model_name]
            values = []
            for r in seed_results:
                try:
                    values.append(float(r[field]))
                except (TypeError, ValueError, KeyError):
                    pass
            if not values:
                continue

            mean = float(np.mean(values))
            std  = float(np.std(values, ddof=1)) if len(values) > 1 else 0.0
            color   = MODEL_COLORS.get(model_name, "#888888")
            is_prop = model_name == PROPOSED_MODEL

            # Mean bar
            bar = ax.bar(
                xi, mean, 0.6,
                color=color, alpha=0.75,
                edgecolor="black" if is_prop else "#555555",
                linewidth=2.5   if is_prop else 0.8,
                zorder=3,
            )
            # Std error whisker
            ax.errorbar(
                xi, mean, yerr=std,
                fmt="none", ecolor="#222222",
                elinewidth=2.0, capsize=7, capthick=1.8,
                zorder=5,
            )
            # Individual seed dots overlaid
            for r in seed_results:
                try:
                    v = float(r[field])
                except (TypeError, ValueError, KeyError):
                    continue
                s_num = r.get("_seed")
                ax.scatter(
                    xi, v,
                    marker=seed_marker.get(s_num, "o"),
                    s=70, color="white",
                    edgecolors=color, linewidths=1.8,
                    zorder=6,
                )

        ax.set_xticks(x_pos)
        ax.set_xticklabels(
            [m.replace("_", "\n") for m in models],
            fontsize=8, ha="center",
        )
        ax.set_ylabel(ylabel, fontsize=10)
        ax.set_title(
            f"{ylabel}\n({direction})",
            fontsize=10, fontweight="bold", pad=8,
        )
        ax.grid(axis="y", alpha=0.35)

    # Unified seed legend (dots)
    legend_handles = [
        plt.scatter([], [], marker=seed_marker.get(s, "o"),
                    s=60, facecolors="white", edgecolors="grey",
                    linewidths=1.6, label=f"seed {s}")
        for s in all_seeds_seen
    ]
    # Add bar + error bar legend entry
    legend_handles += [
        plt.Rectangle((0, 0), 1, 1, fc="#aaaaaa", alpha=0.75, label="Mean"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="lower center",
        ncol=len(all_seeds_seen) + 1,
        fontsize=9,
        framealpha=0.9,
        bbox_to_anchor=(0.5, -0.04),
    )

    n_seeds_str = f"{len(all_seeds_seen)} seed{'s' if len(all_seeds_seen) != 1 else ''}"
    fig.suptitle(
        f"Training-Seed Reproducibility  ({n_seeds_str})\n"
        "Bars = mean, whiskers = ±1 std, dots = individual seed runs",
        fontsize=13, fontweight="bold", y=1.02,
    )
    plt.tight_layout()

    out_path = output_dir / "seed_consistency.png"
    fig.savefig(str(out_path), dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Seed consistency     -> {out_path}")


# ==============================================================================
#  ATTENTION / FEATURE HEATMAP VISUALISATION
# ==============================================================================

def _find_hook_module(model_nn, model_name: str):
    """
    Return (module, label) for forward-hook attachment.

    CBAM models  : first SpatialAttention instance — the actual learned
                   per-pixel attention gate that suppresses glare.
    Other models : SPPF backbone output — comparable activation map that
                   shows where the backbone responds strongest (EigenCAM-style).
    Fallback     : last layer before the Detect head.
    """
    if any(p in model_name for p in ("cbam", "fastener")):
        try:
            from ultralytics.nn.modules.conv import CBAM
            for m in model_nn.modules():
                if isinstance(m, CBAM):
                    return m.spatial_attention, "CBAM spatial attn"
        except (ImportError, AttributeError):
            pass

    try:
        from ultralytics.nn.modules.block import SPPF
        for m in model_nn.modules():
            if isinstance(m, SPPF):
                return m, "backbone features"
    except ImportError:
        pass

    try:
        from ultralytics.nn.modules.head import Detect
        for layer in reversed(list(model_nn.model)):
            if not isinstance(layer, Detect):
                return layer, "backbone features"
    except Exception:
        pass

    return model_nn, "features"


def generate_attention_heatmaps(
    model_weights_list: list,
    test_images: list,
    output_dir: Path,
    n_samples: int = N_ATTN_SAMPLES,
    imgsz: int = 640,
    device: str = "0",
) -> None:
    """
    Generate a comparison grid of spatial attention / feature activation heatmaps.

    CBAM models (yolov8n_cbam, fastener_yolo):
        Hooks into the CBAM SpatialAttention gate — the actual learned
        per-pixel attention weight produced by the spatial gate sigmoid.
        This proves the attention module is focusing on the fastener surface
        rather than on specular glare or background clutter.

    All other models:
        Hooks into the SPPF backbone output and computes mean absolute
        feature activation across channels (gradient-free, EigenCAM-equivalent).

    Grid layout : rows = n_samples test images,  cols = one per model.
    Each cell   : original image blended with jet heatmap + model detections.
    Saved as    : <output_dir>/attention_heatmap_comparison.png
    """
    if not HAS_VIZ or not model_weights_list:
        return

    import random
    import torch.nn.functional as _F
    from matplotlib.patches import Rectangle as _Rect

    try:
        from PIL import Image as _PILImage
        def _load_rgb(p):
            return np.array(_PILImage.open(p).convert("RGB"))
    except ImportError:
        def _load_rgb(p):
            arr = plt.imread(str(p))
            return (arr * 255).astype(np.uint8) if arr.max() <= 1.0 else arr.astype(np.uint8)

    print("\n" + "=" * 60)
    print("  GENERATING ATTENTION HEATMAPS")
    print("=" * 60)

    if len(test_images) <= n_samples:
        sample_imgs = list(test_images)
    else:
        idxs = sorted(random.sample(range(len(test_images)), n_samples))
        sample_imgs = [test_images[i] for i in idxs]

    n_imgs   = len(sample_imgs)
    n_models = len(model_weights_list)
    _cmap    = plt.get_cmap("jet")

    _apply_style()
    fig, axes = plt.subplots(
        n_imgs, n_models,
        figsize=(3.2 * n_models, 3.2 * n_imgs),
        squeeze=False,
    )

    for col, (model_name, weights_path) in enumerate(model_weights_list):
        print(f"  [{col + 1}/{n_models}] {model_name} ...", flush=True)

        try:
            mdl = load_model(weights_path, model_name=model_name)
        except Exception as exc:
            for row in range(n_imgs):
                axes[row][col].text(
                    0.5, 0.5, f"load error\n{exc}",
                    ha="center", va="center", fontsize=6,
                    transform=axes[row][col].transAxes,
                )
                axes[row][col].axis("off")
            continue

        target_mod, attn_label = _find_hook_module(mdl.model, model_name)
        is_cbam_hook = any(p in model_name for p in ("cbam", "fastener"))
        captured: dict = {}

        def _make_hook(store, cbam_mode):
            def _h(module, inp, out):
                with torch.no_grad():
                    if cbam_mode:
                        # SpatialAttention: out = x * attn  (B, C, H, W)
                        # Recover scalar spatial attn: ratio of mean activations.
                        # This is exact because SpatialAttention is per-pixel
                        # (same scalar applied to every channel at each location).
                        x     = inp[0]
                        denom = x.abs().mean(1, keepdim=True).clamp(min=1e-8)
                        store["map"] = (
                            out.abs().mean(1, keepdim=True) / denom
                        )[0, 0].float().cpu()
                    else:
                        # Mean absolute activation across all feature channels
                        store["map"] = out[0].abs().mean(0).float().cpu()
            return _h

        handle = target_mod.register_forward_hook(_make_hook(captured, is_cbam_hook))

        for row, img_path in enumerate(sample_imgs):
            img_rgb = _load_rgb(img_path)
            h, w    = img_rgb.shape[:2]
            captured.clear()

            try:
                preds = mdl.predict(
                    source=str(img_path), imgsz=imgsz,
                    conf=0.25, verbose=False, device=device,
                )
            except Exception:
                axes[row][col].axis("off")
                continue

            ax = axes[row][col]

            if "map" in captured:
                feat    = captured["map"]
                feat    = (feat - feat.min()) / (feat.max() - feat.min() + 1e-8)
                feat_up = _F.interpolate(
                    feat[None, None], size=(h, w),
                    mode="bilinear", align_corners=False,
                )[0, 0].numpy()
                heatmap = (_cmap(feat_up)[:, :, :3] * 255).astype(np.uint8)
                overlay = (0.45 * img_rgb + 0.55 * heatmap).clip(0, 255).astype(np.uint8)
            else:
                overlay = img_rgb.copy()

            ax.imshow(overlay)

            if preds and len(preds[0].boxes):
                for box in preds[0].boxes:
                    x1, y1, x2, y2 = box.xyxy[0].cpu().numpy().astype(int)
                    cls_id = int(box.cls[0])
                    conf   = float(box.conf[0])
                    cname  = CLASS_NAMES[cls_id] if cls_id < NUM_CLASSES else str(cls_id)
                    ax.add_patch(_Rect(
                        (x1, y1), x2 - x1, y2 - y1,
                        linewidth=1.2, edgecolor="white", facecolor="none",
                    ))
                    ax.text(
                        x1 + 2, max(y1 - 3, 8),
                        f"{cname} {conf:.2f}",
                        fontsize=4.5, color="white",
                        bbox=dict(boxstyle="square,pad=0.1", fc="black", alpha=0.5, lw=0),
                    )

            ax.axis("off")
            if row == 0:
                is_prop = model_name == PROPOSED_MODEL
                ax.set_title(
                    f"{'[P] ' if is_prop else ''}{model_name}\n({attn_label})",
                    fontsize=7.5,
                    fontweight="bold" if is_prop else "normal",
                    color=MODEL_COLORS.get(model_name, "black"),
                    pad=4,
                )

        handle.remove()
        del mdl
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    # Row labels — image filename (truncated)
    for row, img_path in enumerate(sample_imgs):
        axes[row][0].set_ylabel(
            img_path.stem[:18], fontsize=6, rotation=0, labelpad=75, va="center",
        )

    # Shared colourbar — placed in its own narrow axes on the right so it
    # does not conflict with tight_layout / constrained_layout.
    fig.subplots_adjust(right=0.88, top=0.94, hspace=0.04, wspace=0.04)
    cbar_ax = fig.add_axes([0.90, 0.10, 0.015, 0.78])   # [left, bottom, w, h]
    sm = plt.cm.ScalarMappable(cmap=_cmap, norm=plt.Normalize(vmin=0, vmax=1))
    sm.set_array([])
    cbar = fig.colorbar(sm, cax=cbar_ax)
    cbar.set_label("Attention / activation intensity", fontsize=8)

    fig.suptitle(
        "Spatial Attention & Feature Activation Heatmap Comparison\n"
        "CBAM models = learned spatial gate  |  Others = backbone feature activation",
        fontsize=11, fontweight="bold",
    )

    out_path = output_dir / "attention_heatmap_comparison.png"
    fig.savefig(str(out_path), dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Attention heatmap    -> {out_path}")


def generate_all_visualizations(
    results: list,
    output_dir: Path,
    per_model_seeds: dict | None = None,
) -> None:
    """
    Top-level entry point: generate all presentation-ready plots.

    Output files (always):
        pareto_frontier.png          -- accuracy vs. speed scatter
        confidence_stability.png     -- reliability bar chart
        thermal_power_timeline.png   -- GPU temp / power over time

    Output files (when per_model_seeds is supplied, i.e. --all-seeds):
        seed_consistency.png         -- reproducibility across training seeds

    Silently skips if matplotlib / seaborn are unavailable (use --no-viz
    to suppress even the warning).
    """
    if not HAS_VIZ:
        print("\n  [INFO] Skipping visualisations (matplotlib not installed).")
        return
    if not results:
        return

    print("\n" + "=" * 60)
    print("  GENERATING VISUALISATIONS")
    print("=" * 60)
    output_dir.mkdir(parents=True, exist_ok=True)

    generate_pareto_plot(results, output_dir)
    generate_confidence_bar_chart(results, output_dir)
    generate_thermal_timelines(results, output_dir)

    if per_model_seeds:
        generate_seed_consistency_chart(per_model_seeds, output_dir)

    print("  All visualisations saved.\n")


# ==============================================================================
#  BENCHMARK ONE MODEL  (all phases combined)
# ==============================================================================
def benchmark_one(
    model_name:  str,
    weights:     Path,
    data_yaml:   Path,
    test_images: list,
    args,
    output_dir:  Path,
) -> dict:
    """
    Run the complete benchmark pipeline for a single model:
        Phase 0: Model complexity  (file size, params, GFLOPs)
        Phase 1: Latency profiling (per-image timing breakdown)
        Phase 2: mAP evaluation    (precision, recall, F1, mAP50, mAP50-95)
        Phase 3: Confidence        (distribution, per-class, nut-class focus)
        Monitor: GPU temp & power  (runs across phases 1-3)

    Returns:
        Flat dict suitable for cross-model comparison CSV / LaTeX table.
        Internal fields prefixed '_' are excluded from all CSV output.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    device = args.device

    # -- System info banner --------------------------------------------------
    print("\n" + "=" * 60)
    print(f"  BENCHMARKING: {model_name}")
    print("=" * 60)
    print(f"  OS        : {platform.system()} {platform.release()}")
    print(f"  Python    : {sys.version.split()[0]}")
    print(f"  PyTorch   : {torch.__version__}")
    print(f"  CUDA      : {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"  GPU       : {torch.cuda.get_device_name(0)}")
        print(f"  VRAM      : "
              f"{torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")
    print(f"  Weights   : {weights}")
    print(f"  ImgSize   : {args.imgsz}")
    print(f"  Test imgs : {len(test_images)}")

    # -- Load model ----------------------------------------------------------
    # Use load_model() so RT-DETR engines are wrapped in RTDETR() (which
    # uses the correct validator); other models still go through YOLO().
    print(f"\n  Loading model ...", end=" ", flush=True)
    model = load_model(weights, model_name=model_name)
    print("done.")

    # -- PHASE 0: Model complexity -------------------------------------------
    print("\n" + "=" * 60)
    print("  PHASE 0 -- Model Complexity Profiling")
    print("=" * 60)
    model_profile = profile_model_complexity(model, weights, args.imgsz)
    print(f"  File size   : {model_profile['file_size_mb']} MB")
    if model_profile["num_params_M"] is not None:
        print(f"  Parameters  : {model_profile['num_params_M']} M")
    else:
        print(f"  Parameters  : N/A")
    if model_profile["gflops"] is not None:
        print(f"  GFLOPs      : {model_profile['gflops']}")
    else:
        print(f"  GFLOPs      : N/A")

    # -- GPU monitoring (spans phases 1-3) -----------------------------------
    gpu_mon = GPUMonitor(jetson=args.jetson, interval=0.5)
    gpu_mon.start()

    # -- PHASE 1: Latency ----------------------------------------------------
    print("\n" + "=" * 60)
    print("  PHASE 1 -- Per-Image Latency Profiling")
    print("=" * 60)
    lat_log = profile_latency(
        model, test_images, args.imgsz, args.conf, args.iou,
        device, warmup=args.warmup,
    )
    pre  = [r["preprocess_ms"]  for r in lat_log]
    inf  = [r["inference_ms"]   for r in lat_log]
    post = [r["postprocess_ms"] for r in lat_log]
    tot  = [r["total_ms"]       for r in lat_log]

    lat_stats = {
        "preprocess_mean_ms":  round(float(np.mean(pre)),  2),
        "preprocess_std_ms":   round(float(np.std(pre)),   2),
        "inference_mean_ms":   round(float(np.mean(inf)),  2),
        "inference_std_ms":    round(float(np.std(inf)),   2),
        "postprocess_mean_ms": round(float(np.mean(post)), 2),
        "postprocess_std_ms":  round(float(np.std(post)),  2),
        "total_mean_ms":       round(float(np.mean(tot)),  2),
        "total_std_ms":        round(float(np.std(tot)),   2),
        "total_median_ms":     round(float(np.median(tot)), 2),
        "total_p95_ms":        round(float(np.percentile(tot, 95)), 2),
        "total_p99_ms":        round(float(np.percentile(tot, 99)), 2),
        "throughput_fps":      round(1000.0 / float(np.mean(tot)), 1)
                               if float(np.mean(tot)) > 0 else 0.0,
        "num_images":          len(test_images),
    }

    print("\n  -- Latency Summary --")
    print(f"  Pre-process : {lat_stats['preprocess_mean_ms']:>7.2f} "
          f"+/- {lat_stats['preprocess_std_ms']:.2f} ms")
    print(f"  Inference   : {lat_stats['inference_mean_ms']:>7.2f} "
          f"+/- {lat_stats['inference_std_ms']:.2f} ms")
    print(f"  Post-process: {lat_stats['postprocess_mean_ms']:>7.2f} "
          f"+/- {lat_stats['postprocess_std_ms']:.2f} ms")
    print(f"  Total       : {lat_stats['total_mean_ms']:>7.2f} "
          f"+/- {lat_stats['total_std_ms']:.2f} ms")
    print(f"  p95 / p99   : {lat_stats['total_p95_ms']:.2f} / "
          f"{lat_stats['total_p99_ms']:.2f} ms")
    print(f"  Throughput  : {lat_stats['throughput_fps']:>7.1f} FPS")

    # -- PHASE 2: mAP / Precision / Recall / F1 ------------------------------
    map_results = evaluate_map(
        model, str(data_yaml), args.imgsz, args.conf, args.iou,
        device, output_dir,
    )
    print("\n  -- Detection Metrics --")
    print(f"  Precision   : {map_results['precision']:.4f}")
    print(f"  Recall      : {map_results['recall']:.4f}")
    print(f"  F1 Score    : {map_results['F1']:.4f}")
    print(f"  mAP@0.5     : {map_results['mAP50']:.4f}")
    print(f"  mAP@0.5:0.95: {map_results['mAP50-95']:.4f}")
    if map_results["per_class_AP50"]:
        print("\n  -- Per-Class AP@0.5 --")
        for cls_name, ap in map_results["per_class_AP50"].items():
            note = "<- defect" if cls_name in NUT_CLASSES else ""
            print(f"    {cls_name:<15s}: {ap:.4f}  {note}")

    # -- PHASE 3: Confidence -------------------------------------------------
    conf_results = profile_confidence(
        model, test_images, args.imgsz, device, conf_thresh=0.25,
    )

    # -- Stop GPU monitoring -------------------------------------------------
    gpu_mon.stop()
    gpu_stats    = gpu_mon.summary()
    gpu_timeline = gpu_mon.get_timeline()

    if gpu_stats:
        print("\n  -- GPU Thermal & Power --")
        print(f"  Temp  (mean/max): {gpu_stats['gpu_temp_mean_C']:.1f} / "
              f"{gpu_stats['gpu_temp_max_C']:.1f} C")
        print(f"  Power (mean/max): {gpu_stats['gpu_power_mean_mW']:.0f} / "
              f"{gpu_stats['gpu_power_max_mW']:.0f} mW")

    # -- Save per-model artefacts --------------------------------------------
    print("\n  -- Saving Results --")

    # Per-image latency CSV
    lat_csv = output_dir / "per_image_latency.csv"
    with open(lat_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=lat_log[0].keys())
        writer.writeheader()
        writer.writerows(lat_log)
    print(f"  Per-image latency  -> {lat_csv}")

    # Per-class confidence CSV
    if conf_results["per_class"]:
        conf_csv = output_dir / "per_class_confidence.csv"
        fields   = ["class", "count", "mean", "median", "std",
                    "min", "max", "pct_above_90", "pct_above_95"]
        with open(conf_csv, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for cname, s in conf_results["per_class"].items():
                writer.writerow({"class": cname, **s})
        print(f"  Per-class conf CSV -> {conf_csv}")

    # Full JSON summary (everything in one place for post-processing)
    summary = {
        "model":   model_name,
        "weights": str(weights),
        "system": {
            "os":      f"{platform.system()} {platform.release()}",
            "python":  sys.version.split()[0],
            "pytorch": torch.__version__,
            "cuda":    str(torch.cuda.is_available()),
            "gpu":     torch.cuda.get_device_name(0)
                       if torch.cuda.is_available() else "N/A",
            "imgsz":   args.imgsz,
        },
        "model_profile":     model_profile,
        "latency":           lat_stats,
        "detection_metrics": map_results,
        "confidence":        conf_results,
        "gpu_monitoring":    gpu_stats,
    }
    json_path = output_dir / "benchmark_summary.json"
    with open(json_path, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  Summary JSON       -> {json_path}")

    # -- Clean up VRAM -------------------------------------------------------
    del model
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    # -- Return flat comparison row ------------------------------------------
    # Fields prefixed '_' are internal (used for plotting) and stripped from
    # every CSV written by _csv_row().
    return {
        # Identity
        "model":             model_name,
        # Complexity
        "file_size_mb":      model_profile["file_size_mb"],
        "num_params_M":      model_profile["num_params_M"],
        "gflops":            model_profile["gflops"],
        # Accuracy
        "mAP50":             map_results["mAP50"],
        "mAP50-95":          map_results["mAP50-95"],
        "precision":         map_results["precision"],
        "recall":            map_results["recall"],
        "F1":                map_results["F1"],
        # Speed
        "inference_ms":      lat_stats["inference_mean_ms"],
        "total_ms":          lat_stats["total_mean_ms"],
        "throughput_fps":    lat_stats["throughput_fps"],
        "p95_ms":            lat_stats["total_p95_ms"],
        "p99_ms":            lat_stats["total_p99_ms"],
        # Confidence
        "conf_mean":         conf_results["overall_mean"],
        "conf_median":       conf_results["overall_median"],
        "conf_std":          conf_results["overall_std"],
        "conf_pct_below_50": conf_results["pct_below_50"],
        "conf_pct_above_90": conf_results["pct_above_90"],
        "conf_pct_above_95": conf_results["pct_above_95"],
        "total_detections":  conf_results["total_detections"],
        # Thermals
        "gpu_temp_mean_C":   gpu_stats.get("gpu_temp_mean_C",   "N/A") if gpu_stats else "N/A",
        "gpu_temp_max_C":    gpu_stats.get("gpu_temp_max_C",    "N/A") if gpu_stats else "N/A",
        "gpu_power_mean_mW": gpu_stats.get("gpu_power_mean_mW", "N/A") if gpu_stats else "N/A",
        "gpu_power_max_mW":  gpu_stats.get("gpu_power_max_mW",  "N/A") if gpu_stats else "N/A",
        # Internal -- thermal timeline for visualisation (stripped before CSV)
        "_gpu_timeline":     gpu_timeline,
    }


# ==============================================================================
#  WEIGHT RESOLUTION  (train_ablation.py uses {name}_seed{N} subdirs)
# ==============================================================================

def resolve_weights(model_name: str) -> Path | None:
    """
    Locate the best trained weights for *model_name*, produced by
    train_ablation.py.  Checks three locations in priority order:

    1. ablation_summary.csv  ``best_weights`` column  (highest mAP50-95 seed)
    2. Direct path:  runs/ablation/{name}/weights/best.pt       (legacy layout)
    3. Glob pattern: runs/ablation/{name}_seed*/weights/best.pt  (new layout)
       – If multiple seeds exist, prefer the one listed in ablation_results.csv
         with the highest mAP50-95; otherwise return the first found.

    Returns the Path to best.pt, or None if no weights are found.
    """
    # -- 1. ablation_summary.csv (most reliable — written by train_ablation) --
    summary_csv = ABLATION_DIR / "ablation_summary.csv"
    if summary_csv.exists():
        try:
            with open(summary_csv, newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("model") == model_name:
                        bw = Path(row.get("best_weights", ""))
                        if bw.exists():
                            return bw
        except Exception:
            pass   # corrupt CSV; fall through

    # -- 2. Legacy direct path ------------------------------------------------
    direct = ABLATION_DIR / model_name / "weights" / "best.pt"
    if direct.exists():
        return direct

    # -- 3. Seed-suffixed directories  ({name}_seed*) -------------------------
    candidates = sorted(
        ABLATION_DIR.glob(f"{model_name}_seed*/weights/best.pt")
    )
    if not candidates:
        return None

    # Sub-priority: pick the seed run with the highest mAP50-95 if available
    results_csv = ABLATION_DIR / "ablation_results.csv"
    if results_csv.exists():
        try:
            best_path, best_map = None, -1.0
            with open(results_csv, newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("model") == model_name:
                        try:
                            m = float(row.get("mAP50-95", -1))
                        except (ValueError, TypeError):
                            continue
                        bw = Path(row.get("best_weights", ""))
                        if m > best_map and bw.exists():
                            best_map  = m
                            best_path = bw
            if best_path is not None:
                return best_path
        except Exception:
            pass

    # Fallback: first candidate alphabetically (lowest seed number)
    return candidates[0]


# ==============================================================================
#  MULTI-SEED WEIGHT RESOLUTION
# ==============================================================================

def resolve_all_seed_weights(
    model_name: str,
    seed_filter: list[int] | None = None,
) -> list[tuple[int, Path]]:
    """
    Return all (seed, best.pt path) pairs for *model_name* found in
    runs/ablation/{model_name}_seed<N>/weights/best.pt.

    Args:
        model_name:  One of ALL_MODELS.
        seed_filter: If provided, only return entries whose seed number is in
                     this list.

    Returns:
        Sorted list of (seed_int, Path) tuples, e.g.
            [(42, Path('.../seed42/weights/best.pt')),
             (123, Path('.../seed123/weights/best.pt')), ...]
        Empty list if no weights are found.
    """
    import re as _re
    candidates = []
    for p in sorted(ABLATION_DIR.glob(f"{model_name}_seed*/weights/best.pt")):
        m = _re.search(r"_seed(\d+)", p.parent.parent.name)
        if m:
            seed_num = int(m.group(1))
            if seed_filter is None or seed_num in seed_filter:
                candidates.append((seed_num, p))
    return sorted(candidates, key=lambda x: x[0])


# ==============================================================================
#  TENSORRT WEIGHT RESOLUTION
# ==============================================================================

def resolve_tensorrt_weights(model_name: str) -> Path | None:
    """
    Locate the best TensorRT engine for *model_name* in
    jetson_nano_tensorrt_models/ (produced by export_tensorrt.py).

    Checks in priority order:
    1. Direct:        jetson_nano_tensorrt_models/{name}/*.engine
    2. Seed-suffixed: jetson_nano_tensorrt_models/{name}_seed*/*.engine
       – Returns the first found (lowest seed number alphabetically).

    Returns Path to .engine file, or None if not found.
    """
    # -- 1. Direct path -------------------------------------------------------
    direct_dir = TENSORRT_DIR / model_name
    if direct_dir.is_dir():
        engines = sorted(direct_dir.glob("*.engine"))
        if engines:
            return engines[0]

    # -- 2. Seed-suffixed directories -----------------------------------------
    candidates = sorted(TENSORRT_DIR.glob(f"{model_name}_seed*/*.engine"))
    if candidates:
        return candidates[0]

    return None


def resolve_all_seed_tensorrt_weights(
    model_name: str,
    seed_filter: list[int] | None = None,
) -> list[tuple[int, Path]]:
    """
    Return all (seed, engine_path) pairs for *model_name* found in
    jetson_nano_tensorrt_models/{model_name}_seed<N>/*.engine.

    Args:
        model_name:  One of ALL_MODELS.
        seed_filter: If provided, only return entries whose seed number is in
                     this list.

    Returns:
        Sorted list of (seed_int, Path) tuples.  Empty list if none found.
    """
    import re as _re
    candidates = []
    for p in sorted(TENSORRT_DIR.glob(f"{model_name}_seed*/*.engine")):
        m = _re.search(r"_seed(\d+)", p.parent.name)
        if m:
            seed_num = int(m.group(1))
            if seed_filter is None or seed_num in seed_filter:
                candidates.append((seed_num, p))
    return sorted(candidates, key=lambda x: x[0])


# ==============================================================================
#  SEED RESULT AGGREGATION  (statistical rigor)
# ==============================================================================

# Numeric metrics we aggregate across seeds
_AGGREGATE_FIELDS = [
    "file_size_mb", "num_params_M", "gflops",
    "mAP50", "mAP50-95", "precision", "recall", "F1",
    "inference_ms", "total_ms", "throughput_fps", "p95_ms", "p99_ms",
    "conf_mean", "conf_median", "conf_std",
    "conf_pct_below_50", "conf_pct_above_90", "conf_pct_above_95",
    "total_detections",
    "gpu_temp_mean_C", "gpu_temp_max_C",
    "gpu_power_mean_mW", "gpu_power_max_mW",
]


def aggregate_seed_results(model_name: str, seed_results: list[dict]) -> dict:
    """
    Aggregate a list of per-seed benchmark dicts into a single summary row
    that contains mean, std, and 95 %% confidence interval bounds for every
    numeric metric.

    The aggregated dict uses the same keys as a single-seed result so it can
    be passed unchanged to all existing CSV / plot helpers.  Extra ``_std_``
    and ``_ci95_`` sibling keys are added alongside each metric.

    Args:
        model_name:   Logical model name (used as the ``model`` field).
        seed_results: List of flat dicts returned by benchmark_one(), one per
                      seed run.  Must contain at least one entry.

    Returns:
        Flat dict with:
          - Original metric keys -> mean across seeds
          - ``<metric>_std``     -> sample std (ddof=1)
          - ``<metric>_ci95_lo`` -> lower bound of 95 %% CI (t-dist, df=n-1)
          - ``<metric>_ci95_hi`` -> upper bound of 95 %% CI
          - ``n_seeds``          -> number of seed runs aggregated
          - ``seeds``            -> comma-separated seed list (if _seed field
                                   present) or empty string
    """
    from scipy import stats as _stats  # lazy import; only needed with --all-seeds

    n = len(seed_results)
    agg = {"model": model_name, "n_seeds": n}

    # Collect seed numbers if stored
    seed_nums = [r.get("_seed") for r in seed_results if r.get("_seed") is not None]
    agg["seeds"] = ",".join(str(s) for s in sorted(seed_nums))

    for field in _AGGREGATE_FIELDS:
        values = []
        for r in seed_results:
            v = r.get(field)
            try:
                v = float(v)
                values.append(v)
            except (TypeError, ValueError):
                pass   # N/A or missing — skip

        if not values:
            agg[field]                     = None
            agg[f"{field}_std"]            = None
            agg[f"{field}_ci95_lo"]        = None
            agg[f"{field}_ci95_hi"]        = None
            continue

        arr  = np.array(values, dtype=float)
        mean = float(np.mean(arr))
        std  = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0

        # 95 % CI using t-distribution (exact for normal data, robust for n>=3)
        if len(arr) > 1:
            se   = std / np.sqrt(len(arr))
            t_cv = float(_stats.t.ppf(0.975, df=len(arr) - 1))
            lo   = mean - t_cv * se
            hi   = mean + t_cv * se
            # All benchmarked metrics (sizes, params, FLOPs, timings, FPS, temps,
            # power, accuracy fractions) are non-negative, so a symmetric CR can
            # produce a meaningless negative lower bound on small, high-variance
            # samples (e.g. the RT-DETR engine file size). Clamp the lower bound.
            lo   = max(0.0, lo)
        else:
            lo = hi = mean

        agg[field]              = round(mean, 4)
        agg[f"{field}_std"]     = round(std,  4)
        agg[f"{field}_ci95_lo"] = round(lo,   4)
        agg[f"{field}_ci95_hi"] = round(hi,   4)

    # Carry through non-numeric fields from the first seed run
    for field in ("file_size_mb", "num_params_M", "gflops"):
        # These are structural constants — just use first seed's value
        if agg.get(field) is None:
            agg[field] = seed_results[0].get(field)

    # Internal timeline: merge all timelines (first seed only for plotting)
    agg["_gpu_timeline"] = seed_results[0].get("_gpu_timeline", {})

    return agg


# ==============================================================================
#  OUTPUT UTILITIES
# ==============================================================================

def _csv_row(result: dict) -> dict:
    """Return a copy of result with all internal (_-prefixed) fields removed."""
    return {k: v for k, v in result.items() if k not in _CSV_EXCLUDE}


def _save_comparison_csv(results: list, output_dir: Path) -> None:
    """
    Save cross-model comparison CSV.
    Called after each model completes (crash-safe incremental save).
    """
    if not results:
        return
    rows = [_csv_row(r) for r in results]
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "ablation_comparison.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def _save_stats_csv(per_model_seeds: dict, output_dir: Path) -> None:
    """
    Save ablation_stats.csv — one row per (model, metric) with:
        mean, std, n_seeds, ci95_lo, ci95_hi, seed_values

    This is the machine-readable reproducibility record referenced in the
    thesis Methods section.
    """
    rows = []
    for model_name, seed_results in per_model_seeds.items():
        for field in _AGGREGATE_FIELDS:
            values = []
            for r in seed_results:
                v = r.get(field)
                try:
                    values.append(float(v))
                except (TypeError, ValueError):
                    pass
            if not values:
                continue
            arr  = np.array(values, dtype=float)
            mean = float(np.mean(arr))
            std  = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
            seed_nums = sorted(
                r.get("_seed") for r in seed_results if r.get("_seed") is not None
            )
            rows.append({
                "model":       model_name,
                "metric":      field,
                "mean":        round(mean, 4),
                "std":         round(std, 4),
                "n_seeds":     len(values),
                "ci95_lo":     round(mean - 1.96 * std / np.sqrt(len(values)), 4)
                               if len(values) > 1 else round(mean, 4),
                "ci95_hi":     round(mean + 1.96 * std / np.sqrt(len(values)), 4)
                               if len(values) > 1 else round(mean, 4),
                "seed_values": "|".join(f"{v:.4f}" for v in values),
                "seeds":       ",".join(str(s) for s in seed_nums),
            })

    if not rows:
        return
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "ablation_stats.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["model", "metric", "mean", "std", "n_seeds",
                        "ci95_lo", "ci95_hi", "seed_values", "seeds"]
        )
        writer.writeheader()
        writer.writerows(rows)
    print(f"  Stats CSV (CI)     -> {csv_path}")


def _save_latex_table(results: list, output_dir: Path) -> None:
    """
    Save a LaTeX-ready CSV containing only the thesis Chapter 4 columns.
    Column order mirrors the suggested comparison table layout.
    Paste values directly into \\input{} or manually format as tabular.
    """
    if not results:
        return
    fields = [
        "model",
        # Complexity
        "file_size_mb", "num_params_M", "gflops",
        # Accuracy
        "mAP50", "mAP50-95", "precision", "recall", "F1",
        # Confidence
        "conf_mean", "conf_median", "conf_pct_above_90", "conf_pct_above_95",
        # Speed
        "inference_ms", "throughput_fps",
        # Thermals (Jetson section of thesis)
        "gpu_temp_mean_C", "gpu_power_mean_mW",
    ]
    csv_path = output_dir / "comparison_for_latex.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in results:
            writer.writerow(_csv_row(r))
    print(f"  LaTeX table CSV    -> {csv_path}")


def _print_final_banner(
    results: list,
    output_dir: Path,
    total_hours=None,
) -> None:
    """Print a formatted cross-model comparison table to stdout."""
    print("\n\n" + "=" * 115)
    print("  ABLATION BENCHMARK COMPLETE")
    print("=" * 115)
    if total_hours is not None:
        print(f"  Total wall time : {total_hours:.2f} hours\n")

    multi_seed = any(r.get("n_seeds", 1) > 1 for r in results)

    if multi_seed:
        hdr = (
            f"  {'Model':<22s} {'Seeds':>5s} {'mAP50':>14s} {'mAP50-95':>14s} "
            f"{'F1':>14s} {'Conf':>14s} {'ms':>12s} {'FPS':>7s}"
        )
        div = (
            f"  {'-'*22} {'-'*5} {'-'*14} {'-'*14} "
            f"{'-'*14} {'-'*14} {'-'*12} {'-'*7}"
        )
        print(hdr)
        print(f"  {'':22s} {'':5s} {'mean±std':>14s} {'mean±std':>14s} "
              f"{'mean±std':>14s} {'mean±std':>14s} {'mean±std':>12s}")
        print(div)
        for r in results:
            star = "*" if r["model"] == PROPOSED_MODEL else " "
            n    = r.get("n_seeds", 1)

            def _fmt(mean_key, std_key=None, fmt=".4f"):
                v = r.get(mean_key)
                if v is None:
                    return "N/A"
                s = r.get(std_key or f"{mean_key}_std")
                if s is not None and n > 1:
                    return f"{v:{fmt}}±{s:{fmt}}"
                return f"{v:{fmt}}"

            print(
                f"  {star}{r['model']:<21s} {n:>5d} "
                f"{_fmt('mAP50'):>14s} {_fmt('mAP50-95'):>14s} "
                f"{_fmt('F1'):>14s} {_fmt('conf_mean'):>14s} "
                f"{_fmt('inference_ms', fmt='.2f'):>12s} "
                f"{r.get('throughput_fps', 0):>7.1f}"
            )
    else:
        hdr = (
            f"  {'Model':<22s} {'MB':>6s} {'Params':>7s} {'GFLOPs':>8s} "
            f"{'mAP50':>7s} {'mAP50-95':>9s} {'F1':>7s} "
            f"{'Conf':>7s} {'>=90%':>6s} {'ms':>7s} {'FPS':>7s}"
        )
        div = (
            f"  {'-'*22} {'-'*6} {'-'*7} {'-'*8} "
            f"{'-'*7} {'-'*9} {'-'*7} "
            f"{'-'*7} {'-'*6} {'-'*7} {'-'*7}"
        )
        print(hdr)
        print(div)
        for r in results:
            sz   = f"{r['file_size_mb']}"       if r.get("file_size_mb")  is not None else "N/A"
            pm   = f"{r['num_params_M']}M"      if r.get("num_params_M")  is not None else "N/A"
            gf   = f"{r['gflops']}"             if r.get("gflops")        is not None else "N/A"
            star = "*" if r["model"] == PROPOSED_MODEL else " "
            print(
                f"  {star}{r['model']:<21s} {sz:>6s} {pm:>7s} {gf:>8s} "
                f"{r['mAP50']:>7.4f} {r['mAP50-95']:>9.4f} {r['F1']:>7.4f} "
                f"{r['conf_mean']:>7.4f} {r['conf_pct_above_90']:>5.1f}% "
                f"{r['inference_ms']:>7.2f} {r['throughput_fps']:>7.1f}"
            )

    print("=" * 115)
    print(f"  Results saved to : {output_dir.resolve()}")
    print("=" * 115)


# ==============================================================================
#  MAIN
# ==============================================================================
def main() -> None:
    args      = parse_args()
    data_yaml = Path(args.data)
    base_out  = Path(args.output_dir)

    # -- Override search directories from CLI (used on Jetson for v2 paths) ---
    global ABLATION_DIR, TENSORRT_DIR
    if args.ablation_dir:
        ABLATION_DIR = Path(args.ablation_dir).expanduser()
        print(f"  [override] ABLATION_DIR -> {ABLATION_DIR}")
    if args.tensorrt_dir:
        TENSORRT_DIR = Path(args.tensorrt_dir).expanduser()
        print(f"  [override] TENSORRT_DIR -> {TENSORRT_DIR}")

    if not data_yaml.exists():
        sys.exit(f"ERROR: data.yaml not found: {data_yaml}")

    # -- Jetson power mode (must run before any inference) -------------------
    if args.jetson_mode:
        if not args.jetson:
            print("[INFO] --jetson-mode implies --jetson; enabling automatically.")
            args.jetson = True
        set_jetson_power_mode(args.jetson_mode)

    # -- Resolve test image directory ----------------------------------------
    test_img_dir = data_yaml.resolve().parent / "test" / "images"
    if not test_img_dir.exists():
        sys.exit(f"ERROR: Test images directory not found: {test_img_dir}")

    test_images = sorted([
        p for p in test_img_dir.iterdir()
        if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
    ])
    print(f"\n  Test images found: {len(test_images)}")

    # -- Direct weights path (single-model mode) -----------------------------
    if args.weights:
        weights = Path(args.weights)
        if not weights.exists():
            sys.exit(f"ERROR: Weights not found: {weights}")
        # Strip _seed<N> suffix so "fastener_yolo_seed42" maps to "fastener_yolo"
        import re as _re
        parent_name = _re.sub(r"_seed\d+$", "", weights.parent.parent.name)
        if parent_name in NEEDS_PATCH and not args.tensorrt:
            ensure_patches()
        out    = base_out / parent_name if parent_name in ALL_MODELS else base_out
        result = benchmark_one(parent_name, weights, data_yaml,
                               test_images, args, out)
        _save_comparison_csv([result], base_out)
        _save_latex_table([result], base_out)
        if not args.no_viz:
            generate_all_visualizations([result], base_out, per_model_seeds=None)
            generate_attention_heatmaps(
                [(parent_name, weights)], test_images, base_out,
                imgsz=args.imgsz, device=args.device,
            )
        _print_final_banner([result], base_out)
        return

    # -- Determine target models ---------------------------------------------
    if args.model:
        invalid = [m for m in args.model if m not in ALL_MODELS]
        if invalid:
            sys.exit(
                f"ERROR: Unknown model(s): {invalid}. "
                f"Valid choices: {', '.join(ALL_MODELS)}"
            )
        targets = args.model
    else:
        if args.tensorrt:
            targets = [m for m in ALL_MODELS if resolve_tensorrt_weights(m) is not None]
            if not targets:
                sys.exit(
                    f"ERROR: No TensorRT engines found in {TENSORRT_DIR}.\n"
                    "Run export_tensorrt.py first to generate .engine files."
                )
        else:
            targets = [m for m in ALL_MODELS if resolve_weights(m) is not None]
            if not targets:
                sys.exit(
                    f"ERROR: No trained models found in {ABLATION_DIR}.\n"
                    "train_ablation.py saves to {name}_seed<N>/weights/best.pt -- "
                    "ensure at least one run has completed, or use --weights."
                )

    print("\n" + "=" * 60)
    print("  ABLATION STUDY -- Batch Benchmark" + (" [TensorRT]" if args.tensorrt else ""))
    print("=" * 60)
    print(f"  Models  : {', '.join(targets)}")
    print(f"  ImgSize : {args.imgsz}")
    print(f"  Device  : {args.device}")
    print("=" * 60)

    if not args.tensorrt and any(m in NEEDS_PATCH for m in targets):
        ensure_patches()

    # -- Parse seed filter ---------------------------------------------------
    seed_filter: list[int] | None = None
    if getattr(args, "seeds", None):
        try:
            seed_filter = [int(s.strip()) for s in args.seeds.split(",")]
        except ValueError:
            sys.exit(f"ERROR: --seeds must be comma-separated integers, got: {args.seeds}")

    # -- Benchmark each model ------------------------------------------------
    all_results        = []   # final rows passed to CSV / plots
    per_model_seeds    = {}   # {model_name: [seed_result, ...]}  (for stats CSV)
    _attn_weights_list = []   # (model_name, weights_path) collected for heatmap
    total_start        = time.time()

    for i, name in enumerate(targets, 1):
        print(f"\n{'#'*60}")
        print(f"  MODEL {i}/{len(targets)}: {name}")
        print(f"{'#'*60}")

        # ---- Multi-seed mode (--all-seeds) ----------------------------------
        if getattr(args, "all_seeds", False):
            if args.tensorrt:
                seed_pairs = resolve_all_seed_tensorrt_weights(name, seed_filter=seed_filter)
                if not seed_pairs:
                    print(f"  SKIP {name}: no .engine files found under {TENSORRT_DIR}")
                    continue
            else:
                seed_pairs = resolve_all_seed_weights(name, seed_filter=seed_filter)
                if not seed_pairs:
                    print(f"  SKIP {name}: no seed weights found under {ABLATION_DIR}")
                    continue

            print(f"  Seeds found: {[s for s, _ in seed_pairs]}")
            seed_results = []
            for seed_num, w in seed_pairs:
                print(f"\n  --- Seed {seed_num} --- ({w})")
                sr = benchmark_one(
                    name, w, data_yaml, test_images, args,
                    output_dir=base_out / name / f"seed{seed_num}",
                )
                sr["_seed"] = seed_num   # tag for aggregation
                seed_results.append(sr)

            per_model_seeds[name] = seed_results
            _attn_weights_list.append((name, seed_pairs[0][1]))  # first seed for heatmap

            # Aggregate across seeds -> single summary row for comparison table
            try:
                agg = aggregate_seed_results(name, seed_results)
            except ImportError:
                print(
                    "\n  [WARN] scipy not installed -- CI calculation requires scipy.\n"
                    "         Install with:  pip install scipy\n"
                    "         Falling back to best-seed result (no aggregation).\n"
                )
                # Graceful degradation: use best-mAP50-95 seed
                agg = max(seed_results, key=lambda r: r.get("mAP50-95") or 0)

            all_results.append(agg)

        # ---- Single-seed mode (default: best seed only) ---------------------
        else:
            if args.tensorrt:
                weights = resolve_tensorrt_weights(name)
                if weights is None:
                    print(f"  SKIP {name}: no .engine found in {TENSORRT_DIR}")
                    continue
            else:
                weights = resolve_weights(name)
                if weights is None:
                    print(f"  SKIP {name}: no best.pt found (checked ablation_summary.csv, "
                          f"{ABLATION_DIR / name}, and {ABLATION_DIR / (name + '_seed*')}")
                    continue

            result = benchmark_one(
                name, weights, data_yaml, test_images, args,
                output_dir=base_out / name,
            )
            all_results.append(result)
            _attn_weights_list.append((name, weights))

        # Crash-safe: save intermediate comparison CSV after every model
        _save_comparison_csv(all_results, base_out)

    total_hours = (time.time() - total_start) / 3600

    # -- Final outputs -------------------------------------------------------
    _print_final_banner(all_results, base_out, total_hours)
    _save_comparison_csv(all_results, base_out)
    _save_latex_table(all_results, base_out)

    if per_model_seeds:
        _save_stats_csv(per_model_seeds, base_out)

    if not args.no_viz:
        generate_all_visualizations(
            all_results, base_out,
            per_model_seeds=per_model_seeds if per_model_seeds else None,
        )
        if _attn_weights_list:
            generate_attention_heatmaps(
                _attn_weights_list, test_images, base_out,
                imgsz=args.imgsz, device=args.device,
            )


if __name__ == "__main__":
    main()