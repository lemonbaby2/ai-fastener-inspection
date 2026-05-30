"""Generate the per-run training details table from a directory of training runs.

Expected layout (Ultralytics default):
    <root>/<model>_seed<N>/results.csv

Override the root directory with the environment variable RUNS_ROOT, e.g.:
    RUNS_ROOT=/path/to/runs/ablation python extract_per_run_metrics.py
"""
import csv
import os
from pathlib import Path

ROOT = Path(os.environ.get("RUNS_ROOT", "runs/ablation"))

MODELS = [
    ("YOLOv5n",          "yolov5n"),
    ("YOLOv8n",          "yolov8n"),
    ("YOLOv8s",          "yolov8s"),
    ("YOLOv8n + CBAM",   "yolov8n_cbam"),
    ("YOLOv8n + DSConv", "yolov8n_dsconv"),
    ("Fastener-YOLO",    "fastener_yolo"),
    ("RT-DETR-L",        "rtdetr_l"),
]
SEEDS = [42, 123, 456]


def extract(model_internal, seed):
    csv_path = ROOT / f"{model_internal}_seed{seed}" / "results.csv"
    if not csv_path.exists():
        return None
    rows = []
    with csv_path.open() as f:
        for r in csv.DictReader(f):
            try:
                rows.append({
                    "epoch":    int(r["epoch"]),
                    "time":     float(r["time"]),
                    "mAP50":    float(r["metrics/mAP50(B)"]),
                    "mAP5095":  float(r["metrics/mAP50-95(B)"]),
                })
            except (KeyError, ValueError):
                continue
    if not rows:
        return None
    best = max(rows, key=lambda r: r["mAP5095"])
    last = rows[-1]
    return {
        "epochs_run": last["epoch"],
        "best_epoch": best["epoch"],
        "best_mAP50": best["mAP50"],
        "best_mAP5095": best["mAP5095"],
        "wall_hours": last["time"] / 3600.0,
    }


def main():
    print(f"{'#':>3}  {'Model':<18}{'Seed':>5}{'Epochs':>8}{'BestE':>7}"
          f"{'mAP@0.5':>10}{'mAP@0.5:0.95':>14}{'Wall (h)':>10}")
    print("-" * 78)
    idx = 0
    grand_hours = 0.0
    for disp, internal in MODELS:
        for seed in SEEDS:
            idx += 1
            r = extract(internal, seed)
            if r is None:
                print(f"{idx:>3}  {disp:<18}{seed:>5}  MISSING")
                continue
            grand_hours += r["wall_hours"]
            print(f"{idx:>3}  {disp:<18}{seed:>5}{r['epochs_run']:>8}"
                  f"{r['best_epoch']:>7}{r['best_mAP50']:>10.4f}"
                  f"{r['best_mAP5095']:>14.4f}{r['wall_hours']:>10.2f}")
        print()
    print("-" * 78)
    print(f"{'TOTAL':>52}{' ':>14}{grand_hours:>10.2f} h")


if __name__ == "__main__":
    main()
