"""Compile a one-table summary of the full-dataset ablation runs.

For each (model, seed) pair, pulls from results.csv:
  - epochs completed
  - best epoch (by mAP50-95, Ultralytics' default fitness)
  - precision, recall, mAP50, mAP50-95 at that best epoch
  - same at final epoch (to see if early-stopped before peak)
Then prints both per-run rows and seed-averaged means with std.
"""
import csv
import os
import statistics
from pathlib import Path

ROOT = Path(os.environ.get("RUNS_ROOT", "runs/ablation"))

MODELS = ["fastener_yolo", "yolov8n", "yolov5n", "yolov8s",
          "yolov8n_cbam", "yolov8n_dsconv", "rtdetr_l"]
SEEDS = [42, 123, 456]


def read_run(run_dir: Path):
    csv_path = run_dir / "results.csv"
    if not csv_path.exists():
        return None
    rows = []
    with csv_path.open() as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    "epoch": int(r["epoch"]),
                    "P": float(r["metrics/precision(B)"]),
                    "R": float(r["metrics/recall(B)"]),
                    "mAP50": float(r["metrics/mAP50(B)"]),
                    "mAP5095": float(r["metrics/mAP50-95(B)"]),
                })
            except (KeyError, ValueError):
                continue
    if not rows:
        return None
    best = max(rows, key=lambda r: r["mAP5095"])
    final = rows[-1]
    return {"best": best, "final": final, "epochs": final["epoch"]}


def main():
    print(f"{'Model':<18}{'Seed':>6}{'Eps':>6}  {'BestE':>6}{'P':>8}{'R':>8}{'mAP50':>9}{'mAP5095':>10}")
    print("-" * 75)

    by_model = {m: [] for m in MODELS}
    for model in MODELS:
        for seed in SEEDS:
            run_dir = ROOT / f"{model}_seed{seed}"
            run = read_run(run_dir)
            if run is None:
                print(f"{model:<18}{seed:>6}  MISSING")
                continue
            b = run["best"]
            print(f"{model:<18}{seed:>6}{run['epochs']:>6}{b['epoch']:>7}"
                  f"{b['P']:>8.4f}{b['R']:>8.4f}{b['mAP50']:>9.4f}{b['mAP5095']:>10.4f}")
            by_model[model].append(b)
        print()

    print("=" * 75)
    print("SEED-AVERAGED (best epoch per seed)")
    print(f"{'Model':<18}{'P (mean±std)':>16}{'R (mean±std)':>16}"
          f"{'mAP50 (mean±std)':>20}{'mAP5095 (mean±std)':>20}")
    print("-" * 90)

    def m_s(vals):
        m = statistics.mean(vals)
        s = statistics.stdev(vals) if len(vals) > 1 else 0.0
        return f"{m:.4f} ± {s:.4f}"

    for model in MODELS:
        runs = by_model[model]
        if not runs:
            continue
        Ps = [r["P"] for r in runs]
        Rs = [r["R"] for r in runs]
        m50 = [r["mAP50"] for r in runs]
        m95 = [r["mAP5095"] for r in runs]
        print(f"{model:<18}{m_s(Ps):>16}{m_s(Rs):>16}{m_s(m50):>20}{m_s(m95):>20}")


if __name__ == "__main__":
    main()
