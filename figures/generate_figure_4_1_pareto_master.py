"""
Generates Figure 4.1 - Master Pareto scatter for the comparative analysis.

Replaces the earlier deployment-cost bar chart. Each point represents one
trained model evaluated on the held-out 3,787-image test split.

Axes:
  x : mAP @ 0.5:0.95   (held-out test split; the stricter mAP - 0.5 is saturated)
  y : Sustained FPS @ 15 W on Jetson Orin Nano
      (FP16 TensorRT, except RT-DETR-L which is FP32 PyTorch because
       its TensorRT export fails on JetPack 6.)

Encoding:
  size   : Parameter count (log scale)
  shape  : Training data scale  (circle = Full 37,854 images; triangle = Reduced 1,429)
  colour : Architecture family  (see legend)

Decorations:
  Dashed horizontal line at 15 FPS - the real-time deployment objective (Section 1.3)
  Pareto frontier connected with thin dashed line
  Full-Reduced pairs of the same architecture connected with a thin coloured line,
  showing the cost of training-data reduction per architecture
  Fastener-YOLO points are annotated by name

Source data: master ablation table (Section 4.5, Table 4.3) compiled from
the new full-pic Jetson sweep (std + TRT, three power modes) and the prior
1k-pic Jetson sweep for the reduced-data arm.
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

OUT_DIR = Path(__file__).resolve().parent
OUT_BASENAME = "figure_4_1_pareto_master"

# Colour per architecture family
COLOURS = {
    "nano":        "#0D47A1",  # YOLOv5n, YOLOv8n  (baseline nano)
    "nano-ablate": "#E65100",  # +CBAM-only, +DSConv-only  (intermediate)
    "proposed":    "#AD1457",  # Fastener-YOLO  (proposed)
    "light":       "#4A148C",  # YOLOv8s  (one tier up)
    "transformer": "#37474F",  # RT-DETR-L  (server-class reference)
}

# (label, params_M, mAP@0.5:0.95, FPS@15W, family, datascale, is_proposed)
POINTS = [
    ("YOLOv5n",          2.51, 0.8996, 67.8, "nano",        "full",    False),
    ("YOLOv5n",          2.51, 0.6691, 70.8, "nano",        "reduced", False),
    ("YOLOv8n",          3.01, 0.9094, 65.2, "nano",        "full",    False),
    ("YOLOv8n",          3.01, 0.7570, 68.5, "nano",        "reduced", False),
    ("YOLOv8s",         11.14, 0.9404, 51.0, "light",       "full",    False),
    ("YOLOv8s",         11.14, 0.7590, 53.7, "light",       "reduced", False),
    ("YOLOv8n + CBAM",   3.10, 0.8970, 63.5, "nano-ablate", "full",    False),
    ("YOLOv8n + CBAM",   3.10, 0.6526, 66.8, "nano-ablate", "reduced", False),
    ("YOLOv8n + DSConv", 2.67, 0.9034, 61.4, "nano-ablate", "full",    False),
    ("YOLOv8n + DSConv", 2.67, 0.6412, 68.2, "nano-ablate", "reduced", False),
    ("Fastener-YOLO",    2.75, 0.9071, 59.2, "proposed",    "full",    True),
    ("Fastener-YOLO",    2.75, 0.5758, 66.4, "proposed",    "reduced", True),
    ("RT-DETR-L (FP32)",32.83, 0.8773,  6.1, "transformer", "full",    False),
]

FPS_TARGET = 15.0  # Real-time deployment objective (Section 1.3)


# ────────────────────────────────────────────────────────────────────────────
def size_for(params_m):
    """Marker area scales with log(params)."""
    return 80 + 240 * np.log10(params_m + 1.0)


def compute_pareto_max_max(points):
    """Indices of Pareto-optimal points when maximising both axes."""
    pareto = []
    for i, (xi, yi) in enumerate(points):
        dominated = any(
            (xj >= xi and yj >= yi and (xj > xi or yj > yi))
            for j, (xj, yj) in enumerate(points) if j != i
        )
        if not dominated:
            pareto.append(i)
    return sorted(pareto, key=lambda k: points[k][0])


# ────────────────────────────────────────────────────────────────────────────
def draw():
    fig, ax = plt.subplots(figsize=(11.5, 7.2), dpi=300)

    # 1. Full-Reduced connector lines (drawn first, low z-order) -------------
    by_label = {}
    for p in POINTS:
        by_label.setdefault(p[0], []).append(p)
    for label, group in by_label.items():
        if len(group) == 2:
            (_, _, x1, y1, fam, _, _) = group[0]
            (_, _, x2, y2, _,   _, _) = group[1]
            ax.plot([x1, x2], [y1, y2],
                    color=COLOURS[fam], alpha=0.25,
                    linestyle="-", linewidth=0.9, zorder=2)

    # 2. Pareto frontier (max-max on (mAP, FPS)) -----------------------------
    pts2d = [(p[2], p[3]) for p in POINTS]
    p_idx = compute_pareto_max_max(pts2d)
    if len(p_idx) > 1:
        px = [pts2d[i][0] for i in p_idx]
        py = [pts2d[i][1] for i in p_idx]
        ax.plot(px, py, "--", color="#222222", linewidth=1.7,
                alpha=0.75, zorder=3)
        # Shade the dominated region lightly
        ax.fill_between(px, 0, py, alpha=0.04, color="grey", zorder=1)

    # 3. 15 FPS real-time threshold -----------------------------------------
    ax.axhline(FPS_TARGET, color="#B71C1C", linestyle="--",
               linewidth=1.4, alpha=0.85, zorder=2)
    ax.text(0.515, FPS_TARGET + 1.5,
            "15 FPS real-time objective (Section 1.3)",
            color="#B71C1C", fontsize=9.5, style="italic")

    # 4. The actual data points ---------------------------------------------
    for label, params, x, y, family, scale, is_prop in POINTS:
        colour = COLOURS[family]
        marker = "o" if scale == "full" else "^"
        size = size_for(params)
        edge = 2.4 if is_prop else 1.0
        z = 7 if is_prop else 5
        ax.scatter(x, y, s=size, marker=marker, c=colour,
                   edgecolors="black", linewidths=edge,
                   alpha=0.92, zorder=z)

    # 5. Annotate the proposed model ----------------------------------------
    for label, params, x, y, family, scale, is_prop in POINTS:
        if is_prop:
            if scale == "full":
                offset = (14, 8)
            else:
                offset = (14, -4)
            ax.annotate(
                f"Fastener-YOLO\n({scale} data)",
                (x, y), xytext=offset,
                textcoords="offset points",
                fontsize=10.5, fontweight="bold",
                color=COLOURS["proposed"],
                ha="left", va="center",
            )

    # 6. Family / shape / Pareto legend -------------------------------------
    family_handles = [
        Line2D([0], [0], marker="o", color="white",
               markerfacecolor=COLOURS["proposed"],
               markeredgecolor="black", markeredgewidth=2.0,
               markersize=13, label="Proposed (Fastener-YOLO)"),
        Line2D([0], [0], marker="o", color="white",
               markerfacecolor=COLOURS["nano"],
               markeredgecolor="black", markersize=11,
               label="Nano baselines (YOLOv5n, YOLOv8n)"),
        Line2D([0], [0], marker="o", color="white",
               markerfacecolor=COLOURS["nano-ablate"],
               markeredgecolor="black", markersize=11,
               label="Single-mod ablations (+CBAM, +DSConv)"),
        Line2D([0], [0], marker="o", color="white",
               markerfacecolor=COLOURS["light"],
               markeredgecolor="black", markersize=11,
               label="Light (YOLOv8s)"),
        Line2D([0], [0], marker="o", color="white",
               markerfacecolor=COLOURS["transformer"],
               markeredgecolor="black", markersize=11,
               label="Transformer (RT-DETR-L, FP32)"),
        Line2D([0], [0], marker="o", color="black",
               markerfacecolor="lightgrey", markersize=10,
               linestyle="None", label="Full data (37,854 imgs)"),
        Line2D([0], [0], marker="^", color="black",
               markerfacecolor="lightgrey", markersize=10,
               linestyle="None", label="Reduced data (1,429 imgs)"),
        Line2D([0], [0], color="#222222", linestyle="--", linewidth=1.7,
               label="Pareto frontier"),
    ]
    leg1 = ax.legend(handles=family_handles, loc="lower left",
                     fontsize=9.0, frameon=True, framealpha=0.94,
                     edgecolor="#888888", title="Family · Data · Frontier",
                     title_fontsize=9.5)

    # 7. Marker-size key (inset box top-right) -------------------------------
    key_x, key_y0 = 0.935, 76
    ax.text(key_x, key_y0, "Marker size = params (log)",
            fontsize=9, fontweight="bold", color="#1F3864",
            ha="center", va="center")
    for i, p in enumerate([3, 11, 33]):
        cy = key_y0 - 6 - 7.5 * i
        ax.scatter(key_x - 0.012, cy, s=size_for(p),
                   facecolors="white", edgecolors="black",
                   linewidths=1.1, zorder=8)
        ax.text(key_x + 0.012, cy, f"{p} M", fontsize=9,
                va="center", ha="left")

    # Re-add the first legend (Axes only keeps the last legend by default)
    ax.add_artist(leg1)

    # 8. Axes cosmetics ------------------------------------------------------
    ax.set_xlabel("mAP @ 0.5:0.95  (held-out 3,787-image test split)",
                  fontsize=12, fontweight="bold")
    ax.set_ylabel("Sustained FPS @ 15 W on Jetson Orin Nano  (FP16 TensorRT)",
                  fontsize=12, fontweight="bold")
    ax.set_title(
        "Detection accuracy vs. edge throughput across architectures and data scales",
        fontsize=13.5, fontweight="bold", color="#1F3864", pad=14,
    )
    ax.set_xlim(0.50, 0.97)
    ax.set_ylim(0, 82)
    ax.grid(True, linestyle=":", linewidth=0.5, alpha=0.55)
    for spine in ("top", "right"):
        ax.spines[spine].set_color("#bbbbbb")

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
