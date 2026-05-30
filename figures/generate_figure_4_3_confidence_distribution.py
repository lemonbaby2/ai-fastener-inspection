"""
Generates Figure 4.3 - Detection-confidence distribution per model at the
operating threshold of 0.25 used by the count-based decision logic of
Section 3.5.4.

Each detection that survives the model's non-maximum suppression at the
operating threshold falls into one of four confidence buckets:

    < 0.50          uncertain   (would propagate into the counting logic
                                 but with low reliability per detection)
    0.50 - 0.90     typical     (the operating regime for most detections)
    0.90 - 0.95     high
    >= 0.95         very high

The figure shows, for each of the seven trained architectures, what fraction
of test-split detections fell into each bucket. Models are sorted top-to-
bottom by mean detection confidence so the calibration ordering is visible
at a glance. RT-DETR-L is reported on its native PyTorch FP32 runtime; the
other six models are FP32 PyTorch at the 15 W Jetson Orin Nano power
profile, ensuring a like-for-like precision comparison.

Source data: seed-averaged values from
v2/jetson_full_sweep_20260527_135948/std_results_15w/ablation_comparison.csv
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

OUT_DIR = Path(__file__).resolve().parent
OUT_BASENAME = "figure_4_3_confidence_distribution"

# (display name, internal name, pct_below_50, pct_above_90, pct_above_95,
#  conf_mean, family, is_proposed)
MODELS = [
    ("RT-DETR-L (FP32)",  "rtdetr_l",        0.73, 82.96, 38.19, 0.9288, "transformer", False),
    ("YOLOv8s",           "yolov8s",         0.32, 58.24, 15.21, 0.9055, "light",       False),
    ("YOLOv8n",           "yolov8n",         0.41, 32.22,  7.79, 0.8773, "nano",        False),
    ("YOLOv5n",           "yolov5n",         0.51, 27.82,  4.59, 0.8695, "nano",        False),
    ("Fastener-YOLO",     "fastener_yolo",   0.46, 27.51,  5.98, 0.8697, "proposed",    True),
    ("YOLOv8n + CBAM",    "yolov8n_cbam",    0.80, 28.01,  7.22, 0.8671, "nano-ablate", False),
    ("YOLOv8n + DSConv",  "yolov8n_dsconv",  0.58, 25.05,  4.40, 0.8647, "nano-ablate", False),
]

# Bucket colours (red = uncertain ... dark green = very high confidence)
BUCKET_COLOURS = {
    "< 0.50":      "#C62828",   # red - uncertain detections
    "0.50 - 0.90": "#FFA000",   # amber - typical operating regime
    "0.90 - 0.95": "#7CB342",   # light green - high confidence
    ">= 0.95":     "#1B5E20",   # dark green - very high confidence
}

PROPOSED_COLOUR = "#AD1457"


def buckets(pct_below_50, pct_above_90, pct_above_95):
    """Derive the four bucket percentages from the three cumulative stats."""
    b_low   = pct_below_50
    b_vhigh = pct_above_95
    b_high  = pct_above_90 - pct_above_95
    b_mid   = 100.0 - pct_below_50 - pct_above_90
    return [b_low, b_mid, b_high, b_vhigh]


def draw():
    fig, ax = plt.subplots(figsize=(12.5, 6.6), dpi=300)

    y_pos = list(range(len(MODELS)))
    bucket_labels = list(BUCKET_COLOURS.keys())

    for i, (disp, _, p50, p90, p95, cmean, family, is_prop) in enumerate(MODELS):
        widths = buckets(p50, p90, p95)
        left = 0
        for w, label in zip(widths, bucket_labels):
            ax.barh(
                i, w, left=left, height=0.62,
                color=BUCKET_COLOURS[label],
                edgecolor="black",
                linewidth=2.0 if is_prop else 0.6,
                zorder=3,
            )
            if w > 4.0:  # only annotate non-tiny segments
                ax.text(left + w / 2, i, f"{w:.1f}%",
                        ha="center", va="center",
                        fontsize=9.0, color="white" if label in {"< 0.50", ">= 0.95"} else "#111111",
                        fontweight="bold" if label in {">= 0.95", "0.90 - 0.95"} else "normal",
                        zorder=4)
            left += w

        # Mean-confidence annotation at the right edge
        ax.text(101.5, i, f"mean = {cmean:.3f}",
                ha="left", va="center", fontsize=9.5,
                color="#111111",
                fontweight="bold" if is_prop else "normal")

    ax.set_yticks(y_pos)
    ax.set_yticklabels([m[0] for m in MODELS], fontsize=10.5)
    ax.invert_yaxis()

    # Bold + colour the proposed-model label
    for tick, m in zip(ax.get_yticklabels(), MODELS):
        if m[7]:
            tick.set_fontweight("bold")
            tick.set_color(PROPOSED_COLOUR)

    ax.set_xlabel("Percentage of detections at the operating threshold (%)",
                  fontsize=11.5, fontweight="bold")
    ax.set_xlim(0, 118)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_title(
        "Detection-confidence distribution at the operating threshold = 0.25  "
        "(test split, seed-averaged n = 3)",
        fontsize=13, fontweight="bold", color="#1F3864", pad=12,
    )
    ax.grid(True, axis="x", linestyle=":", linewidth=0.5, alpha=0.55)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)

    # Bucket legend
    handles = [
        Line2D([0], [0], marker="s", color="white",
               markerfacecolor=BUCKET_COLOURS[lbl],
               markersize=14, markeredgecolor="black",
               markeredgewidth=0.8, label=f"  {lbl}")
        for lbl in bucket_labels
    ]
    ax.legend(handles=handles, loc="lower right",
              fontsize=10, frameon=True, framealpha=0.94,
              edgecolor="#888888",
              title="Confidence bucket", title_fontsize=10.5,
              bbox_to_anchor=(0.999, -0.005))

    plt.tight_layout()

    out_png = OUT_DIR / f"{OUT_BASENAME}.png"
    out_pdf = OUT_DIR / f"{OUT_BASENAME}.pdf"
    plt.savefig(out_png, dpi=300, bbox_inches="tight", facecolor="white")
    plt.savefig(out_pdf, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved: {out_png}")
    print(f"Saved: {out_pdf}")


if __name__ == "__main__":
    draw()
