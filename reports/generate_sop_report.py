#!/usr/bin/env python3
"""Generate the Jetson fastener SOP report chart pack from repository data."""

from __future__ import annotations

import shutil
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyBboxPatch


ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "reports" / "jetson_sop_2026-08-11"
FIGURES = REPORT / "figures"

GREEN = "#16865C"
BLUE = "#2878B5"
ORANGE = "#E28A27"
RED = "#C94645"
INK = "#263238"
GRAY = "#8A9499"
LIGHT = "#F3F6F7"


def setup():
    FIGURES.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 14,
            "axes.labelsize": 10,
            "axes.edgecolor": "#B5BEC2",
            "axes.facecolor": "#FFFFFF",
            "figure.facecolor": "#FFFFFF",
            "grid.color": "#DFE5E7",
            "grid.linewidth": 0.8,
            "axes.titleweight": "bold",
        }
    )


def save(fig, name):
    fig.savefig(FIGURES / name, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def load_comparison():
    path = ROOT / "leakage_analysis" / "comparison_clean_vs_leaky.csv"
    frame = pd.read_csv(path, na_values=["—", "-"])
    return frame.sort_values("clean_mAP50_95", ascending=True)


def accuracy_comparison():
    data = load_comparison()
    labels = data["display_name"].str.replace(" (proposed)", "", regex=False)
    colors = [GREEN if name.startswith("Fastener-YOLO") else BLUE for name in labels]
    y = np.arange(len(data))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6.5), gridspec_kw={"width_ratios": [1.35, 1]})
    ax1.barh(y, data["clean_mAP50_95"], color=colors, height=0.62)
    ax1.set_yticks(y, labels)
    ax1.set_xlim(0.84, 0.97)
    ax1.set_xlabel("Clean mAP@0.5:0.95")
    ax1.set_title("Group-disjoint clean-test accuracy")
    ax1.grid(axis="x")
    for idx, value in enumerate(data["clean_mAP50_95"]):
        ax1.text(value + 0.002, idx, f"{value:.4f}", va="center", fontsize=9)

    valid = data.dropna(subset=["leaky_mAP50_95"])
    x = np.arange(len(valid))
    ax2.scatter(x, valid["leaky_mAP50_95"], s=70, color=GRAY, label="Original image split", zorder=3)
    ax2.scatter(x, valid["clean_mAP50_95"], s=85, color=ORANGE, label="Group-disjoint clean", zorder=3)
    for idx, (_, row) in enumerate(valid.iterrows()):
        ax2.plot([idx, idx], [row["leaky_mAP50_95"], row["clean_mAP50_95"]], color="#C7CFD2", lw=2)
    ax2.set_xticks(x, valid["display_name"].str.replace("YOLOv8n + ", "", regex=False), rotation=35, ha="right")
    ax2.set_ylabel("mAP@0.5:0.95")
    ax2.set_ylim(0.88, 0.965)
    ax2.set_title("Leakage audit: evaluation split effect")
    ax2.grid(axis="y")
    ax2.legend(frameon=False, loc="lower left")
    fig.suptitle("Fastener detector accuracy evidence", fontsize=18, fontweight="bold", color=INK)
    fig.text(0.01, 0.01, "Source: leakage_analysis/comparison_clean_vs_leaky.csv; 586-image group-disjoint clean subset.", color=GRAY)
    save(fig, "01_model_accuracy_comparison.png")


def efficiency_tradeoff():
    data = load_comparison().dropna(subset=["clean_mAP50_95", "params_M", "clean_fps_5060"])
    fig, ax = plt.subplots(figsize=(11.5, 7))
    sizes = 70 + data["clean_fps_5060"] * 4
    colors = [GREEN if name.startswith("Fastener-YOLO") else ORANGE if "YOLOv8s" in name else BLUE for name in data["display_name"]]
    ax.scatter(data["params_M"], data["clean_mAP50_95"], s=sizes, c=colors, alpha=0.88, edgecolor="white", linewidth=1.5)
    label_offsets = {
        "YOLOv5n": (-4, 30),
        "YOLOv8n (baseline)": (10, 25),
        "Fastener-YOLO (proposed)": (20, 8),
        "YOLOv8n + DSConv only": (20, -25),
        "YOLOv8n + CBAM only": (20, -5),
        "YOLOv8s": (8, 10),
        "RT-DETR-L": (8, 10),
    }
    for _, row in data.iterrows():
        offset = label_offsets.get(row["display_name"], (7, 7))
        ax.annotate(
            row["display_name"].replace(" (proposed)", ""),
            (row["params_M"], row["clean_mAP50_95"]),
            xytext=offset, textcoords="offset points", fontsize=9,
            arrowprops={"arrowstyle": "-", "color": "#AEB8BC", "lw": 0.8},
        )
    ax.set_xscale("log")
    ax.set_xlabel("Parameters (million, log scale)")
    ax.set_ylabel("Clean mAP@0.5:0.95")
    ax.set_title("Accuracy and model-size tradeoff\nBubble area represents RTX 5060 clean-test FPS")
    ax.grid(True, which="both")
    ax.text(
        0.02, 0.04,
        "Fastener-YOLO: 2.75M params, 3.66 GFLOPs, 0.9257 clean mAP\n"
        "8.6% fewer parameters than YOLOv8n, with 0.45 pp lower clean mAP.",
        transform=ax.transAxes, bbox={"facecolor": LIGHT, "edgecolor": "#CDD5D8", "pad": 8},
    )
    fig.text(0.01, 0.01, "Source: leakage_analysis/comparison_clean_vs_leaky.csv.", color=GRAY)
    save(fig, "02_accuracy_efficiency_tradeoff.png")


def power_profile_performance():
    profiles = [
        ("15 W", "jetson_trt_fp16_15w.csv"),
        ("25 W", "jetson_trt_fp16_25w.csv"),
        ("MAXN", "jetson_trt_fp16_maxn.csv"),
    ]
    rows = []
    for label, filename in profiles:
        frame = pd.read_csv(ROOT / "results" / filename)
        row = frame.loc[frame["model"] == "fastener_yolo"].iloc[0]
        rows.append((label, row["throughput_fps"], row["total_ms"], row["p95_ms"]))

    labels = [row[0] for row in rows]
    fps = [row[1] for row in rows]
    total = [row[2] for row in rows]
    p95 = [row[3] for row in rows]
    x = np.arange(len(labels))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.8))
    bars = ax1.bar(x, fps, color=[BLUE, ORANGE, GREEN], width=0.62)
    ax1.axhline(15, color=RED, ls="--", lw=1.5, label="15 FPS production target")
    ax1.set_xticks(x, labels)
    ax1.set_ylabel("Throughput (FPS)")
    ax1.set_ylim(0, 85)
    ax1.set_title("Published FP16 TensorRT throughput")
    ax1.grid(axis="y")
    ax1.legend(frameon=False)
    for bar, value in zip(bars, fps):
        ax1.text(bar.get_x() + bar.get_width() / 2, value + 2, f"{value:.1f}", ha="center", fontweight="bold")

    ax2.plot(x, total, marker="o", ms=9, lw=2.5, color=BLUE, label="Mean total latency")
    ax2.plot(x, p95, marker="s", ms=8, lw=2.5, color=RED, label="p95 latency")
    ax2.set_xticks(x, labels)
    ax2.set_ylabel("Latency (ms)")
    ax2.set_ylim(0, 21)
    ax2.set_title("Published end-to-end benchmark latency")
    ax2.grid(axis="y")
    ax2.legend(frameon=False)
    for idx, value in enumerate(total):
        ax2.text(idx, value - 1.8, f"{value:.2f}", ha="center", color=BLUE)
    fig.suptitle("Fastener-YOLO on Jetson Orin Nano", fontsize=18, fontweight="bold", color=INK)
    fig.text(0.01, 0.01, "Published benchmark uses three seeds. Local SOP validation: 30.9 FPS at 320 input under desktop load.", color=GRAY)
    save(fig, "03_jetson_power_performance.png")


def class_coverage():
    data = pd.read_csv(ROOT / "leakage_analysis" / "test_clean_per_class.csv")
    fig, ax = plt.subplots(figsize=(12, 6))
    colors = [BLUE if idx < 8 else ORANGE for idx in data["class_id"]]
    bars = ax.bar(data["class_name"], data["n_instances"], color=colors)
    ax.set_ylabel("Instances in clean test")
    ax.set_title("Clean-test class coverage (coverage, not per-class accuracy)")
    ax.tick_params(axis="x", rotation=35)
    ax.grid(axis="y")
    for bar, value in zip(bars, data["n_instances"]):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 8, str(value), ha="center", fontsize=9)
    ax.legend(
        handles=[
            plt.Line2D([0], [0], color=BLUE, lw=8, label="Bracket classes"),
            plt.Line2D([0], [0], color=ORANGE, lw=8, label="Fastener-state classes"),
        ],
        frameon=False,
    )
    fig.text(0.01, 0.01, "Class 8R has zero clean-test instances; its field accuracy cannot be claimed from this subset.", color=RED)
    save(fig, "04_clean_test_class_coverage.png")


def add_box(ax, xy, width, height, title, subtitle, color):
    x, y = xy
    patch = FancyBboxPatch(
        (x, y), width, height,
        boxstyle="round,pad=0.012,rounding_size=0.025",
        facecolor="white", edgecolor=color, linewidth=2.2,
    )
    ax.add_patch(patch)
    ax.text(x + width / 2, y + height * 0.62, title, ha="center", va="center", fontsize=12, fontweight="bold", color=INK)
    ax.text(x + width / 2, y + height * 0.28, subtitle, ha="center", va="center", fontsize=8.5, color=GRAY)


def sop_state_machine():
    fig, ax = plt.subplots(figsize=(14, 5.6))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    steps = [
        (0.03, "WAIT", "work order + part"),
        (0.22, "S01", "ROI + torque OK"),
        (0.41, "S02", "ROI + torque OK"),
        (0.60, "S03", "ROI + torque OK"),
        (0.79, "FINAL QC", "count + defect class"),
    ]
    for idx, (x, title, subtitle) in enumerate(steps):
        add_box(ax, (x, 0.55), 0.15, 0.22, title, subtitle, GREEN if idx in {1, 2, 3} else BLUE)
        if idx < len(steps) - 1:
            ax.annotate("", xy=(steps[idx + 1][0], 0.66), xytext=(x + 0.15, 0.66), arrowprops={"arrowstyle": "->", "lw": 2, "color": INK})
    add_box(ax, (0.31, 0.12), 0.19, 0.20, "WRONG ORDER", "future ROI entered", RED)
    add_box(ax, (0.56, 0.12), 0.19, 0.20, "TIGHTEN FAIL", "torque / angle NG", RED)
    ax.annotate("", xy=(0.405, 0.32), xytext=(0.49, 0.55), arrowprops={"arrowstyle": "->", "lw": 1.8, "color": RED})
    ax.annotate("", xy=(0.655, 0.32), xytext=(0.68, 0.55), arrowprops={"arrowstyle": "->", "lw": 1.8, "color": RED})
    ax.text(0.5, 0.92, "Ordered screw-tightening SOP with explicit exception branches", ha="center", fontsize=18, fontweight="bold", color=INK)
    ax.text(0.5, 0.02, "Vision confirms position; the electric screwdriver confirms actual tightening.", ha="center", color=GRAY)
    save(fig, "05_sop_state_machine.png")


def deployment_architecture():
    fig, ax = plt.subplots(figsize=(14, 7))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    nodes = [
        (0.04, 0.64, "IMX219", "CSI / Argus", BLUE),
        (0.23, 0.64, "GStreamer", "NVMM -> BGR", ORANGE),
        (0.42, 0.64, "TensorRT", "Fastener-YOLO FP16", GREEN),
        (0.61, 0.64, "SOP FSM", "ROI + order + dwell", BLUE),
        (0.80, 0.64, "MES", "HTTP JSON trace", ORANGE),
        (0.42, 0.22, "Tool-tip model", "production retraining", RED),
        (0.61, 0.22, "Screwdriver / PLC", "torque + angle UDP", GREEN),
        (0.80, 0.22, "Local journal", "JSONL audit trail", BLUE),
    ]
    for x, y, title, subtitle, color in nodes:
        add_box(ax, (x, y), 0.15, 0.18, title, subtitle, color)
    for left, right in [(0.19, 0.23), (0.38, 0.42), (0.57, 0.61), (0.76, 0.80)]:
        ax.annotate("", xy=(right, 0.73), xytext=(left, 0.73), arrowprops={"arrowstyle": "->", "lw": 2, "color": INK})
    ax.annotate("", xy=(0.50, 0.64), xytext=(0.50, 0.40), arrowprops={"arrowstyle": "->", "lw": 2, "color": RED})
    ax.annotate("", xy=(0.685, 0.64), xytext=(0.685, 0.40), arrowprops={"arrowstyle": "->", "lw": 2, "color": GREEN})
    ax.annotate("", xy=(0.875, 0.40), xytext=(0.875, 0.64), arrowprops={"arrowstyle": "<->", "lw": 2, "color": BLUE})
    ax.text(0.5, 0.93, "Jetson industrial fastener SOP deployment architecture", ha="center", fontsize=18, fontweight="bold", color=INK)
    ax.text(0.5, 0.07, "Current pretrained checkpoint covers fastener state detection; automatic tool position requires site-specific tool-tip data.", ha="center", color=GRAY)
    save(fig, "06_deployment_architecture.png")


def validation_matrix():
    checks = [
        ("TensorRT 10.7", "PASS", "runtime + Python binding"),
        ("Fastener-YOLO PT", "PASS", "DSConv runtime registration"),
        ("ONNX 320", "PASS", "10.6 MB static model"),
        ("FP16 engine", "PASS", "9.8 MB, Orin-local build"),
        ("IMX219 Argus", "PASS", "sensor 0, 30-frame EOS"),
        ("CSI + TRT SOP", "PASS", "30 frames, 30.9 FPS"),
        ("FSM tests", "PASS", "5/5 unit tests"),
        ("640 PT under load", "LIMIT", "desktop memory OOM"),
        ("Automatic tool tip", "PENDING", "new labeled class required"),
        ("MES contract", "PENDING", "site API/auth required"),
    ]
    fig, ax = plt.subplots(figsize=(12, 7.2))
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.text(0.02, 0.95, "Jetson SOP implementation validation matrix", fontsize=18, fontweight="bold", color=INK)
    for idx, (name, status, detail) in enumerate(checks):
        row = idx // 2
        col = idx % 2
        x = 0.02 + col * 0.49
        y = 0.82 - row * 0.16
        color = GREEN if status == "PASS" else ORANGE if status == "LIMIT" else RED
        add_box(ax, (x, y), 0.46, 0.115, name, detail, color)
        ax.text(x + 0.435, y + 0.082, status, ha="right", va="center", fontsize=9, fontweight="bold", color=color)
    ax.text(0.02, 0.02, "PASS means directly verified during the 2026-08-11 Jetson session. PENDING items require site data or interface contracts.", color=GRAY)
    save(fig, "07_runtime_validation_matrix.png")


def copy_source_figures():
    names = [
        "figure_3_1_project_workflow.png",
        "figure_3_2_dataset_samples.png",
        "figure_3_5_fastener_yolo_backbone.png",
        "figure_3_x_defect_taxonomy.png",
        "figure_4_1_pareto_master.png",
        "figure_4_2_training_convergence.png",
        "figure_4_3_confidence_distribution.png",
        "figure_4_4_qualitative.png",
    ]
    for name in names:
        shutil.copy2(ROOT / "assets" / name, FIGURES / f"source_{name}")


def main():
    setup()
    accuracy_comparison()
    efficiency_tradeoff()
    power_profile_performance()
    class_coverage()
    sop_state_machine()
    deployment_architecture()
    validation_matrix()
    copy_source_figures()
    print(f"Generated report figures in {FIGURES}")


if __name__ == "__main__":
    main()
