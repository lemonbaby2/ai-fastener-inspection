"""
================================================================================
  train_ablation.py  —  Ablation Study Master Training Script
================================================================================
  Trains all model variants sequentially for the ablation study (Chapter 4).

  Models (in order):
    1. YOLOv5n           — lightweight baseline
    2. YOLOv8n           — nano baseline
    3. YOLOv8s           — small baseline (wider/deeper)
    4. YOLOv8n + CBAM    — attention only (standard Conv backbone)
    5. YOLOv8n + DSConv  — depthwise separable only (no attention)
    6. Fastener-YOLO     — YOLOv8n + DSConv + CBAM (proposed method)
    7. RT-DETR-l         — transformer baseline
    8. YOLOv11n          — generational successor to YOLOv8n
    9. YOLOv26n          — NMS-free one-to-one head (Jan 2026 release)

  Features:
    • GPU cache + memory cleared between each run
    • Per-model training log with wall-clock time
    • Auto-resumes interrupted runs (detects last.pt without best.pt)
    • Trains all 9 models per seed round before moving to next seed
    • Summary CSV at the end
    • Existing completed runs (with .done marker) are skipped automatically,
      so adding models 8 and 9 will not re-train the 21 prior runs.

  For strict statistical rigour each model is trained N times
  (default 3) with different random seeds. The final summary reports
  mean ± std for every metric across runs.

  Training order:
      Round 1 (seed 42):  models 1→7
      Round 2 (seed 123): models 1→7
      Round 3 (seed 456): models 1→7

  Usage:
      python train_ablation.py
      python train_ablation.py --epochs 300 --batch 16 --device 0
      python train_ablation.py --seeds 42,123,456          # 3 seeds (default)
      python train_ablation.py --seeds 42                  # single run
      python train_ablation.py --resume-from 4             # skip models 1–3
================================================================================
"""

import argparse
import csv
import gc
import sys
import time
from datetime import datetime
from pathlib import Path

import torch
from ultralytics import YOLO


# ── Paths ────────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
DATA_YAML = ROOT / "data.yaml"
RUNS_DIR = ROOT / "runs" / "ablation"


# ── Model definitions ────────────────────────────────────────────────────────
# Each entry: (experiment_name, model_source, needs_patch, extra_kwargs)
#   model_source: pretrained weight name OR path to custom YAML
#   needs_patch: True if CBAM/DSConv modules must be registered
MODELS = [
    {
        "name": "yolov5n",
        "source": "yolov5n.pt",
        "needs_patch": False,
        "desc": "YOLOv5n baseline",
    },
    {
        "name": "yolov8n",
        "source": "yolov8n.pt",
        "needs_patch": False,
        "desc": "YOLOv8n baseline",
    },
    {
        "name": "yolov8s",
        "source": "yolov8s.pt",
        "needs_patch": False,
        "desc": "YOLOv8s baseline",
    },
    {
        "name": "yolov8n_cbam",
        "source": str(ROOT / "yolov8n_cbam_only.yaml"),
        "needs_patch": True,
        "desc": "YOLOv8n + CBAM (attention only)",
    },
    {
        "name": "yolov8n_dsconv",
        "source": str(ROOT / "yolov8n_dsconv_only.yaml"),
        "needs_patch": True,
        "desc": "YOLOv8n + DSConv (depthwise sep. only)",
    },
    {
        "name": "fastener_yolo",
        "source": str(ROOT / "fastener_yolov8n.yaml"),
        "needs_patch": True,
        "desc": "Fastener-YOLO (DSConv + CBAM) — proposed",
    },
    {
        "name": "rtdetr_l",
        "source": "rtdetr-l.pt",
        "needs_patch": False,
        "desc": "RT-DETR-l transformer baseline",
    },
    {
        "name": "yolo11n",
        "source": "yolo11n.pt",
        "needs_patch": False,
        "desc": "YOLOv11n — generational successor to YOLOv8n",
    },
    {
        "name": "yolo26n",
        "source": "yolo26n.pt",
        "needs_patch": False,
        "desc": "YOLOv26n — NMS-free one-to-one head (Jan 2026)",
    },
]


def parse_args():
    parser = argparse.ArgumentParser(description="Ablation Study — Train All Models")
    parser.add_argument("--epochs", type=int, default=300, help="Training epochs (default: 300)")
    parser.add_argument("--batch", type=int, default=16, help="Batch size (default: 16)")
    parser.add_argument("--imgsz", type=int, default=640, help="Image size (default: 640)")
    parser.add_argument("--device", type=str, default="0", help="Device (default: '0')")
    parser.add_argument("--patience", type=int, default=25, help="Early stopping patience (default: 25)")
    parser.add_argument("--seeds", type=str, default="42,123,456",
                        help="Comma-separated random seeds for repeated runs (default: '42,123,456')")
    parser.add_argument("--resume-from", type=int, default=1,
                        help="Start from model N (1-indexed, default: 1). Skips earlier models.")
    parser.add_argument("--models", type=str, default="",
                        help="Comma-separated subset of model names to train (e.g. "
                             "'yolo11n,yolo26n'). Empty means train all models.")
    return parser.parse_args()


def clear_gpu():
    """Aggressively clear GPU memory between training runs."""
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.ipc_collect()
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()
    gc.collect()
    print("  [GPU] Cache cleared, memory released.")


def ensure_patches():
    """Run patch_ultralytics.py if custom modules are needed."""
    try:
        from ultralytics.nn.modules.conv import CBAM, DSConv
        print("  [PATCH] CBAM and DSConv already registered.")
    except ImportError:
        print("  [PATCH] Running patch_ultralytics.py ...")
        patch_script = ROOT / "patch_ultralytics.py"
        if not patch_script.exists():
            sys.exit("ERROR: patch_ultralytics.py not found. Cannot register custom modules.")
        import subprocess
        result = subprocess.run(
            [sys.executable, str(patch_script)],
            capture_output=True, text=True,
        )
        print(result.stdout)
        if result.returncode != 0:
            print(result.stderr)
            sys.exit("ERROR: Patching failed.")
        # Force reimport
        import importlib
        import ultralytics.nn.modules.conv as conv_mod
        importlib.reload(conv_mod)
        print("  [PATCH] Done.")


def get_common_train_kwargs(args, seed=42):
    """Return training kwargs shared by all models."""
    return dict(
        data        = str(DATA_YAML),
        epochs      = args.epochs,
        batch       = args.batch,
        imgsz       = args.imgsz,
        optimizer   = "SGD",
        device      = args.device if args.device != "cpu" else "cpu",
	workers     = 8,
	amp         = True,
	cache       = False,	
        lr0         = 0.01,
        cos_lr      = True,
        patience    = args.patience,
        seed        = seed,
        deterministic = True,
        mosaic      = 1.0,
        close_mosaic= 10,
        hsv_h       = 0.015,
        hsv_s       = 0.7,
        hsv_v       = 0.4,
        degrees     = 180.0,
        translate   = 0.1,
        scale       = 0.5,
        fliplr      = 0.0,
        flipud      = 0.5,
        verbose     = True,
        plots       = True,
        save        = True,
        save_period = -1,
    )


def check_run_status(run_name):
    """Check if a run is complete, interrupted, or not started.
    Returns: 'complete' | 'interrupted' | 'new'

    Uses a .done marker written after model.train() returns successfully.
    best.pt alone is NOT reliable — YOLO saves it mid-training whenever
    metrics improve, so it exists even in interrupted runs.
    """
    run_dir = RUNS_DIR / run_name
    done_marker = run_dir / ".done"
    last_pt = run_dir / "weights" / "last.pt"
    best_pt = run_dir / "weights" / "best.pt"
    if done_marker.exists():
        return "complete"
    elif last_pt.exists() or best_pt.exists():
        return "interrupted"
    return "new"


def train_one(model_cfg, args, run_index, seed, total_runs):
    """Train a single model variant with a given seed. Returns a results dict."""
    name = model_cfg["name"]
    source = model_cfg["source"]
    run_name = f"{name}_seed{seed}"

    # Check for completed or interrupted runs
    status = check_run_status(run_name)
    if status == "complete":
        print(f"\n  [{run_index}/{total_runs}] {run_name} — already complete, skipping.")
        # Try to load existing results from best.pt validation
        best_pt = RUNS_DIR / run_name / "weights" / "best.pt"
        return {
            "model": name,
            "seed": seed,
            "run_name": run_name,
            "status": "OK (cached)",
            "wall_time_min": 0,
            "epochs_completed": "prev",
            "mAP50": "—",
            "mAP50-95": "—",
            "precision": "—",
            "recall": "—",
            "best_weights": str(best_pt),
        }

    resuming = status == "interrupted"
    last_pt = RUNS_DIR / run_name / "weights" / "last.pt"

    print("\n" + "=" * 60)
    print(f"  [{run_index}/{total_runs}] {model_cfg['desc']}")
    print(f"  Model  : {source}")
    print(f"  Run    : {run_name}  (seed={seed})")
    if resuming:
        print(f"  RESUME : Interrupted run detected — resuming from {last_pt}")
    print("=" * 60)

    # Clear GPU before loading new model
    clear_gpu()

    # Ensure patches if needed
    if model_cfg["needs_patch"]:
        ensure_patches()

    # Load model — resume from last.pt if interrupted, otherwise fresh
    if resuming:
        model = YOLO(str(last_pt))
    else:
        model = YOLO(source)

    # Train
    train_kwargs = get_common_train_kwargs(args, seed=seed)
    train_kwargs["project"] = str(RUNS_DIR)
    train_kwargs["name"] = run_name
    train_kwargs["exist_ok"] = True
    if resuming:
        train_kwargs["resume"] = True

    # RT-DETR overrides: transformer backbone needs gentler training
    if name == "rtdetr_l":
        train_kwargs["optimizer"]     = "AdamW"
        train_kwargs["lr0"]           = 0.0001
        train_kwargs["warmup_epochs"] = 5.0
        train_kwargs["amp"]           = False

    t0 = time.time()
    try:
        metrics = model.train(**train_kwargs)
        elapsed = time.time() - t0
        status = "OK"

        # Mark run as complete
        done_marker = RUNS_DIR / run_name / ".done"
        done_marker.write_text(f"completed {datetime.now().isoformat()}\n")

        # Extract key metrics
        rd = metrics.results_dict if hasattr(metrics, "results_dict") else {}
        result = {
            "model": name,
            "seed": seed,
            "run_name": run_name,
            "status": status,
            "wall_time_min": round(elapsed / 60, 1),
            "epochs_completed": metrics.epoch if hasattr(metrics, "epoch") else "?",
            "mAP50": round(float(rd.get("metrics/mAP50(B)", 0)), 4),
            "mAP50-95": round(float(rd.get("metrics/mAP50-95(B)", 0)), 4),
            "precision": round(float(rd.get("metrics/precision(B)", 0)), 4),
            "recall": round(float(rd.get("metrics/recall(B)", 0)), 4),
            "best_weights": str(RUNS_DIR / run_name / "weights" / "best.pt"),
        }

    except Exception as e:
        elapsed = time.time() - t0
        print(f"\n  ERROR training {name}: {e}")
        result = {
            "model": name,
            "seed": seed,
            "run_name": run_name,
            "status": f"FAILED: {e}",
            "wall_time_min": round(elapsed / 60, 1),
            "epochs_completed": "—",
            "mAP50": "—",
            "mAP50-95": "—",
            "precision": "—",
            "recall": "—",
            "best_weights": "—",
        }

    # Explicit cleanup
    del model
    clear_gpu()

    return result


def _aggregate_results(all_results, seeds):
    """
    Compute mean ± std for each model across seeds.
    Returns a list of summary dicts (one per model).
    """
    import numpy as _np
    from collections import defaultdict as _dd

    METRICS = ["mAP50", "mAP50-95", "precision", "recall", "wall_time_min"]
    by_model = _dd(list)
    for r in all_results:
        by_model[r["model"]].append(r)

    summaries = []
    for model_name in dict.fromkeys(r["model"] for r in all_results):
        runs = by_model[model_name]
        ok_runs = [r for r in runs if r["status"] == "OK"]
        s = {"model": model_name, "n_runs": len(runs), "n_ok": len(ok_runs)}
        for m in METRICS:
            vals = [float(r[m]) for r in ok_runs if r[m] not in ("—", "?")]
            if vals:
                s[f"{m}_mean"] = round(_np.mean(vals), 4)
                s[f"{m}_std"]  = round(_np.std(vals, ddof=1) if len(vals) > 1 else 0.0, 4)
            else:
                s[f"{m}_mean"] = "—"
                s[f"{m}_std"]  = "—"
        # Best weights: pick seed with highest mAP50-95
        ok_sorted = sorted(ok_runs, key=lambda r: float(r.get("mAP50-95", 0)), reverse=True)
        s["best_weights"] = ok_sorted[0]["best_weights"] if ok_sorted else "—"
        s["seeds"] = ",".join(str(r["seed"]) for r in runs)
        summaries.append(s)
    return summaries


def main():
    args = parse_args()
    seeds = [int(s.strip()) for s in args.seeds.split(",")]
    RUNS_DIR.mkdir(parents=True, exist_ok=True)

    # Optional filter: only train the named subset of MODELS
    global MODELS
    if args.models.strip():
        wanted = {m.strip() for m in args.models.split(",") if m.strip()}
        filtered = [m for m in MODELS if m["name"] in wanted]
        missing = wanted - {m["name"] for m in filtered}
        if missing:
            sys.exit(f"ERROR: --models requested unknown name(s): {sorted(missing)}. "
                     f"Available: {[m['name'] for m in MODELS]}")
        MODELS = filtered
        print(f"\n  [filter] Training subset of {len(MODELS)} model(s): "
              f"{[m['name'] for m in MODELS]}\n")

    total_runs = len(MODELS) * len(seeds)

    print("=" * 60)
    print("  ABLATION STUDY — Master Training Script")
    print("=" * 60)
    print(f"  Date      : {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"  Epochs    : {args.epochs}")
    print(f"  Batch     : {args.batch}")
    print(f"  ImgSize   : {args.imgsz}")
    print(f"  Device    : {args.device}")
    print(f"  Patience  : {args.patience}")
    print(f"  Seeds     : {seeds}  ({len(seeds)} run(s) per model)")
    print(f"  Models    : {len(MODELS)}")
    print(f"  Total runs: {total_runs}")
    if args.resume_from > 1:
        print(f"  Resuming from model #{args.resume_from}")
    print(f"  Output    : {RUNS_DIR}")
    print("=" * 60)

    # ── Scan for interrupted runs ────────────────────────────────────────
    interrupted = []
    for m in MODELS:
        for seed in seeds:
            rn = f"{m['name']}_seed{seed}"
            st = check_run_status(rn)
            if st == "interrupted":
                interrupted.append(rn)
    if interrupted:
        print(f"\n  Interrupted runs detected ({len(interrupted)}):")
        for rn in interrupted:
            print(f"    • {rn}  — will auto-resume from last.pt")
    else:
        print("\n  No interrupted runs found.")

    print("\n  Training plan (seed-first order):")
    for si, seed in enumerate(seeds, 1):
        print(f"    Round {si} (seed {seed}):")
        for mi, m in enumerate(MODELS, 1):
            skip = " (SKIP)" if mi < args.resume_from else ""
            rn = f"{m['name']}_seed{seed}"
            st = check_run_status(rn)
            tag = ""
            if st == "complete":
                tag = " ✓ done"
            elif st == "interrupted":
                tag = " ↻ resume"
            print(f"      {mi}. {m['desc']}{skip}{tag}")

    all_results = []
    total_start = time.time()
    run_counter = 0

    for si, seed in enumerate(seeds, 1):
        print(f"\n{'─' * 60}")
        print(f"  ROUND {si}/{len(seeds)}  —  seed {seed}")
        print(f"{'─' * 60}")

        for mi, model_cfg in enumerate(MODELS, 1):
            if mi < args.resume_from:
                print(f"\n  Skipping [{mi}/{len(MODELS)}] {model_cfg['name']}")
                run_counter += 1
                continue

            run_counter += 1
            result = train_one(model_cfg, args, run_counter, seed, total_runs)
            all_results.append(result)

            # Print running summary
            print(f"\n  [{run_counter}/{total_runs}] {result['run_name']}: "
                  f"mAP50={result['mAP50']}  mAP50-95={result['mAP50-95']}  "
                  f"({result['wall_time_min']} min)  [{result['status']}]")

            # Save intermediate CSV (crash-safe)
            _save_csv(all_results)

    total_elapsed = (time.time() - total_start) / 3600

    # ── Per-run results ──────────────────────────────────────────────────
    print("\n\n" + "=" * 80)
    print("  INDIVIDUAL RUN RESULTS")
    print("=" * 80)
    print(f"  {'Run':<28s} {'Seed':>5s} {'mAP50':>8s} {'mAP50-95':>10s} {'P':>8s} {'R':>8s} {'Time':>8s}  Status")
    print(f"  {'-'*28} {'-'*5} {'-'*8} {'-'*10} {'-'*8} {'-'*8} {'-'*8}  {'-'*10}")
    for r in all_results:
        print(f"  {r['run_name']:<28s} {str(r['seed']):>5s} "
              f"{str(r['mAP50']):>8s} {str(r['mAP50-95']):>10s} "
              f"{str(r['precision']):>8s} {str(r['recall']):>8s} "
              f"{str(r['wall_time_min']):>7s}m  {r['status']}")

    # ── Aggregated mean ± std ────────────────────────────────────────────
    summaries = _aggregate_results(all_results, seeds)
    _save_summary_csv(summaries)

    print("\n" + "=" * 100)
    print("  ABLATION STUDY COMPLETE — AGGREGATED RESULTS (mean ± std)")
    print("=" * 100)
    print(f"  Total wall time: {total_elapsed:.1f} hours")
    print(f"  Seeds: {seeds}\n")
    print(f"  {'Model':<22s} {'mAP50':>14s} {'mAP50-95':>14s} {'Precision':>14s} {'Recall':>14s} {'n':>3s}")
    print(f"  {'-'*22} {'-'*14} {'-'*14} {'-'*14} {'-'*14} {'-'*3}")
    for s in summaries:
        def _fmt(key):
            m = s.get(f"{key}_mean", "—")
            d = s.get(f"{key}_std", "—")
            if m == "—":
                return "—"
            return f"{m:.4f}±{d:.4f}"
        print(f"  {s['model']:<22s} "
              f"{_fmt('mAP50'):>14s} {_fmt('mAP50-95'):>14s} "
              f"{_fmt('precision'):>14s} {_fmt('recall'):>14s} "
              f"{s['n_ok']:>3d}")
    print("=" * 100)


def _save_csv(results):
    """Save per-run results to CSV (called after each run finishes)."""
    csv_path = RUNS_DIR / "ablation_results.csv"
    if not results:
        return
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
    print(f"  Results saved → {csv_path}")


def _save_summary_csv(summaries):
    """Save aggregated mean±std results to CSV."""
    csv_path = RUNS_DIR / "ablation_summary.csv"
    if not summaries:
        return
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=summaries[0].keys())
        writer.writeheader()
        writer.writerows(summaries)
    print(f"  Summary saved → {csv_path}")


if __name__ == "__main__":
    main()
