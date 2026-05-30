"""
Generates Figure 4.2 - Training convergence across the seven candidate models
in the architecture ablation, seed-averaged on the full 37,854-image training
set.

Each model was trained three times with seeds 42, 123, 456 under the protocol
in Section 3.5.2 (300 epochs, batch 16, SGD, lr0 = 0.01, cosine LR, mosaic with
close_mosaic = 10, three independent random initialisations of the new
CBAM/DSConv parameters where applicable, COCO-pretrained YOLO backbones).

For each (model, epoch) the script computes the mean and standard deviation
across the seeds that reached that epoch (RT-DETR-L early-stopped at 61, 193,
and 236 epochs for seeds 42, 123, 456 respectively, so the seed count is
not always 3 in the tail). Lines = means, shaded bands = +/-1 std.

Panels:
  (a) Training box-regression loss vs epoch
  (b) Training classification (BCE) loss vs epoch
  (c) Validation mAP @ 0.5 vs epoch
  (d) Validation mAP @ 0.5:0.95 vs epoch

Source layout: <RUNS_DIR>/<model>_seed<N>/results.csv

Override the runs directory with the environment variable RUNS_DIR, e.g.:
    RUNS_DIR=/path/to/runs/ablation python generate_figure_4_2_training_convergence.py
"""

from __future__ import annotations

import csv
import os
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = Path(os.environ.get("RUNS_DIR", ROOT / "runs" / "ablation"))
OUT_DIR = ROOT / "assets"
OUT_BASENAME = "figure_4_2_training_convergence"

# (display name, internal folder prefix, colour, linestyle, is_proposed)
MODELS = [
    ("Fastener-YOLO",     "fastener_yolo",  "#AD1457", "-",  True),
    ("YOLOv8n",           "yolov8n",        "#0D47A1", "-",  False),
    ("YOLOv5n",           "yolov5n",        "#1976D2", "--", False),
    ("YOLOv8s",           "yolov8s",        "#4A148C", "-",  False),
    ("YOLOv8n + CBAM",    "yolov8n_cbam",   "#E65100", "-",  False),
    ("YOLOv8n + DSConv",  "yolov8n_dsconv", "#FB8C00", "--", False),
    ("RT-DETR-L",         "rtdetr_l",       "#37474F", "-",  False),
]
SEEDS = [42, 123, 456]


def load_run(model_name: str, seed: int):
    csv_path = RUNS_DIR / f"{model_name}_seed{seed}" / "results.csv"
    if not csv_path.exists():
        return None
    rows = []
    with csv_path.open() as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    "epoch":    int(r["epoch"]),
                    "box_loss": float(r["train/box_loss"]),
                    "cls_loss": float(r["train/cls_loss"]),
                    "mAP50":    float(r["metrics/mAP50(B)"]),
                    "mAP5095":  float(r["metrics/mAP50-95(B)"]),
                })
            except (KeyError, ValueError):
                continue
    return rows


def seed_average(model_internal: str):
    """For each epoch, mean and std across the seeds that reached it."""
    per_seed = []
    for seed in SEEDS:
        rows = load_run(model_internal, seed)
        if rows is not None:
            per_seed.append(rows)
    if not per_seed:
        return None

    by_epoch = defaultdict(list)
    for rows in per_seed:
        for r in rows:
            by_epoch[r["epoch"]].append(r)

    epochs = sorted(by_epoch.keys())
    out = {"epoch": np.array(epochs)}
    for field in ("box_loss", "cls_loss", "mAP50", "mAP5095"):
        means, stds = [], []
        for e in epochs:
            vals = [r[field] for r in by_epoch[e]]
            means.append(float(np.mean(vals)))
            stds.append(float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0)
        out[f"{field}_mean"] = np.array(means)
        out[f"{field}_std"]  = np.array(stds)
    return out


def draw():
    data = {m[1]: seed_average(m[1]) for m in MODELS}

    fig, axes = plt.subplots(2, 2, figsize=(13.0, 9.5), dpi=300)
    (ax_a, ax_b), (ax_c, ax_d) = axes

    panels = [
        (ax_a, "box_loss", "(a)  Training box-regression loss",       "Loss"),
        (ax_b, "cls_loss", "(b)  Training classification (BCE) loss", "Loss"),
        (ax_c, "mAP50",    "(c)  Validation mAP @ 0.5",               "mAP@0.5"),
        (ax_d, "mAP5095",  "(d)  Validation mAP @ 0.5:0.95",          "mAP@0.5:0.95"),
    ]

    for ax, field, title, ylab in panels:
        for disp_name, internal, colour, linestyle, is_prop in MODELS:
            d = data.get(internal)
            if d is None:
                continue
            ep = d["epoch"]
            mean = d[f"{field}_mean"]
            std  = d[f"{field}_std"]
            lw = 2.5 if is_prop else 1.4
            z  = 7 if is_prop else 4
            ax.plot(ep, mean, color=colour, linewidth=lw,
                    linestyle=linestyle, label=disp_name, zorder=z)
            ax.fill_between(ep, mean - std, mean + std,
                            color=colour, alpha=0.12, zorder=z - 1, linewidth=0)

        ax.set_xlabel("Epoch", fontsize=11, fontweight="bold")
        ax.set_ylabel(ylab,    fontsize=11, fontweight="bold")
        ax.set_title(title, fontsize=12.5, fontweight="bold",
                     color="#1F3864", loc="left", pad=8)
        ax.grid(True, linestyle=":", linewidth=0.5, alpha=0.55)
        for spine in ("top", "right"):
            ax.spines[spine].set_color("#bbbbbb")

    # Zoom validation-metric panels so the dataset saturation is visible
    ax_c.set_ylim(0.0, 1.02)
    ax_d.set_ylim(0.0, 1.0)

    # Shared legend at the bottom (one row, 7 entries)
    handles, labels = ax_a.get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=7,
               fontsize=10.5, frameon=False, bbox_to_anchor=(0.5, -0.005))

    fig.suptitle(
        "Training convergence across the seven candidate models  "
        "(seed-averaged, n = 3,  shaded ±1 std)",
        fontsize=14.5, fontweight="bold", color="#1F3864", y=1.0,
    )

    plt.tight_layout(rect=[0, 0.045, 1, 0.97])

    out_png = OUT_DIR / f"{OUT_BASENAME}.png"
    out_pdf = OUT_DIR / f"{OUT_BASENAME}.pdf"
    plt.savefig(out_png, dpi=300, bbox_inches="tight", facecolor="white")
    plt.savefig(out_pdf, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved: {out_png}")
    print(f"Saved: {out_pdf}")


if __name__ == "__main__":
    draw()
