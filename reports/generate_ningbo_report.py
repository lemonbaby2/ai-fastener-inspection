#!/usr/bin/env python3
"""Generate source-backed Ningbo accuracy and field-domain figures."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "ningbo_2026-08-11" / "figures"


def load_models():
    path = ROOT / "leakage_analysis" / "comparison_clean_vs_leaky.csv"
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        return list(csv.DictReader(handle))


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def accuracy_comparison(rows):
    selected = [row for row in rows if row["model"] in {"yolov8s", "fastener_yolo"}]
    labels = ["YOLOv8s\nprimary", "Fastener-YOLO\nsecondary"]
    map50 = [float(row["clean_mAP50"]) * 100 for row in selected]
    map95 = [float(row["clean_mAP50_95"]) * 100 for row in selected]
    x = range(len(labels))
    fig, ax = plt.subplots(figsize=(8, 5))
    bars1 = ax.bar([v - 0.18 for v in x], map50, width=0.36, label="mAP@0.50", color="#1f77b4")
    bars2 = ax.bar([v + 0.18 for v in x], map95, width=0.36, label="mAP@0.50:0.95", color="#ff8c42")
    ax.bar_label(bars1, fmt="%.2f%%", padding=3)
    ax.bar_label(bars2, fmt="%.2f%%", padding=3)
    ax.set_xticks(list(x), labels)
    ax.set_ylim(85, 101)
    ax.set_ylabel("Clean group-disjoint test score")
    ax.set_title("Shipped model accuracy (repository clean test, 586 images)")
    ax.grid(axis="y", alpha=0.25)
    ax.legend(loc="lower left")
    fig.text(0.01, 0.01, "Source: leakage_analysis/comparison_clean_vs_leaky.csv", fontsize=8, color="#555")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    save(fig, "01_dual_model_clean_accuracy.png")


def tradeoff(rows):
    points = []
    for row in rows:
        try:
            points.append((row["display_name"], float(row["clean_fps_5060"]), float(row["clean_mAP50_95"]) * 100, row["model"]))
        except ValueError:
            continue
    fig, ax = plt.subplots(figsize=(9, 6))
    for label, fps, score, model in points:
        chosen = model in {"yolov8s", "fastener_yolo"}
        ax.scatter(fps, score, s=150 if chosen else 65, color="#d62728" if chosen else "#9aa0a6", zorder=3)
        ax.annotate(label.replace(" (proposed)", ""), (fps, score), xytext=(5, 5), textcoords="offset points", fontsize=8)
    ax.set_xlabel("Repository clean-test platform throughput (FPS)")
    ax.set_ylabel("Clean mAP@0.50:0.95 (%)")
    ax.set_title("Accuracy–throughput trade-off and selected dual models")
    ax.grid(alpha=0.25)
    fig.text(0.01, 0.01, "Red = selected roles. Values are not Ningbo station acceptance results.", fontsize=8, color="#555")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    save(fig, "02_accuracy_throughput_tradeoff.png")


def site_domain_shift():
    path = ROOT / "reports" / "ningbo_2026-08-11" / "site_media_validation.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    frames = [sample["frame_index"] for sample in data["samples"]]
    primary_nut = [sample["primary"]["counts"].get("Nut", 0) for sample in data["samples"]]
    secondary_nut = [sample["secondary"]["counts"].get("Nut", 0) for sample in data["samples"]]
    secondary_other = [
        sum(count for name, count in sample["secondary"]["counts"].items() if name != "Nut")
        for sample in data["samples"]
    ]
    x = range(len(frames))
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(x, primary_nut, "o-", linewidth=2, label="YOLOv8s Nut count", color="#1f77b4")
    ax.plot(x, secondary_nut, "s-", linewidth=2, label="Fastener-YOLO Nut count", color="#ff8c42")
    ax.bar(x, secondary_other, width=0.42, alpha=0.25, label="Fastener-YOLO non-Nut detections", color="#d62728")
    ax.set_xticks(list(x), [str(frame) for frame in frames])
    ax.set_xlabel("Sampled video frame")
    ax.set_ylabel("Detections at confidence >= 0.25")
    ax.set_title("Ningbo video smoke test: strong model disagreement indicates domain shift")
    ax.grid(axis="y", alpha=0.25)
    ax.legend()
    fig.text(0.01, 0.01, "Unlabelled smoke test; this is not an accuracy measurement and customer frames are not stored.", fontsize=8, color="#555")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    save(fig, "03_ningbo_video_model_disagreement.png")


def decision_policy():
    states = ["Both confirm\nnormal count", "Stable defect\nfrom either", "Both report\nmissing", "Any disagreement /\ninsufficient frames"]
    outcomes = ["PASS", "FAIL", "FAIL", "HOLD"]
    colors = ["#2ca02c", "#d62728", "#d62728", "#ffbf00"]
    fig, ax = plt.subplots(figsize=(10, 3.5))
    ax.axis("off")
    for index, (state, outcome, color) in enumerate(zip(states, outcomes, colors)):
        x = 0.04 + index * 0.245
        ax.text(x + 0.10, 0.67, state, ha="center", va="center", fontsize=10,
                bbox={"boxstyle": "round,pad=0.5", "facecolor": "#eef2f7", "edgecolor": "#6b7280"})
        ax.annotate("", xy=(x + 0.10, 0.35), xytext=(x + 0.10, 0.52), arrowprops={"arrowstyle": "->", "lw": 1.5})
        ax.text(x + 0.10, 0.22, outcome, ha="center", va="center", color="white", weight="bold", fontsize=12,
                bbox={"boxstyle": "round,pad=0.55", "facecolor": color, "edgecolor": color})
    ax.set_title("Fail-safe dual-model release policy", fontsize=14, pad=14)
    fig.tight_layout()
    save(fig, "04_dual_model_release_policy.png")


def main():
    rows = load_models()
    accuracy_comparison(rows)
    tradeoff(rows)
    site_domain_shift()
    decision_policy()
    print(OUT)


if __name__ == "__main__":
    main()
