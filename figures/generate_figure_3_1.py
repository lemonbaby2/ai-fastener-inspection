"""
Generates Figure 3.1 — Flowchart of the Overall Project Workflow.

Produces PNG (raster, 300 dpi) and PDF (vector) suitable for inclusion
in the thesis document.
"""

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
OUT_BASENAME = "figure_3_1_project_workflow"

PHASES = [
    {
        "title": "Phase 1  —  Optical Setup & Hardware Integration",
        "bullets": [
            "Industrial camera and lens configuration",
            "PT-HPD3 diffuse illumination at 900 mm working distance",
            "Suppression of specular glare on metallic fasteners",
        ],
        "fill": "#FCE4EC",
        "edge": "#AD1457",
    },
    {
        "title": "Phase 2  —  Dataset Collection & Preparation",
        "bullets": [
            "Acquisition of welded-fastener and bracket images",
            "12-class annotation (8 brackets + 4 nut states)",
            "Mosaic data augmentation",
        ],
        "fill": "#FFF3E0",
        "edge": "#E65100",
    },
    {
        "title": "Phase 3  —  Deep Learning Model Development",
        "bullets": [
            "YOLOv8n baseline + CBAM + DSConv  (Fastener-YOLO)",
            "Training with inverse-frequency BCE loss",
            "Ablation across 7 model configurations, 3 random seeds",
        ],
        "fill": "#E8F5E9",
        "edge": "#1B5E20",
    },
    {
        "title": "Phase 4  —  Edge Optimisation & Deployment",
        "bullets": [
            "TensorRT export with FP16 quantisation and operator fusion",
            "Hardware-accelerated NMS plugin baked into the engine",
            "Deployment on NVIDIA Jetson Orin Nano",
        ],
        "fill": "#E3F2FD",
        "edge": "#0D47A1",
    },
    {
        "title": "Phase 5  —  System Integration & Real-Time Validation",
        "bullets": [
            "Static validation:  mAP@0.5, F1-score",
            "Dynamic validation:  sustained FPS, FRR, FAR",
            "Pass/fail decision via count-based post-processing logic",
        ],
        "fill": "#F3E5F5",
        "edge": "#4A148C",
    },
]


def draw_flowchart():
    # Layout parameters
    fig_w, fig_h = 9.0, 13.0          # inches
    box_x, box_w = 0.5, 8.0           # box horizontal placement
    box_h = 2.05                       # box height
    gap = 0.55                         # vertical gap between boxes
    top_margin = 0.40

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=300)
    ax.set_xlim(0, 9)
    ax.set_ylim(0, 13)
    ax.set_aspect("equal")
    ax.axis("off")

    n = len(PHASES)
    for i, phase in enumerate(PHASES):
        y_top = 13 - top_margin - i * (box_h + gap)
        y_bot = y_top - box_h
        y_mid = (y_top + y_bot) / 2

        # Rounded box
        box = FancyBboxPatch(
            (box_x, y_bot),
            box_w,
            box_h,
            boxstyle="round,pad=0.06,rounding_size=0.18",
            linewidth=1.4,
            edgecolor=phase["edge"],
            facecolor=phase["fill"],
        )
        ax.add_patch(box)

        # Title
        ax.text(
            box_x + box_w / 2,
            y_top - 0.32,
            phase["title"],
            ha="center",
            va="top",
            fontsize=11.5,
            fontweight="bold",
            family="DejaVu Sans",
            color=phase["edge"],
        )

        # Separator line under title
        ax.plot(
            [box_x + 0.4, box_x + box_w - 0.4],
            [y_top - 0.62, y_top - 0.62],
            color=phase["edge"],
            linewidth=0.6,
            alpha=0.55,
        )

        # Bullets
        bullet_top = y_top - 0.88
        line_h = 0.38
        for j, text in enumerate(phase["bullets"]):
            ax.text(
                box_x + 0.55,
                bullet_top - j * line_h,
                "•   " + text,
                ha="left",
                va="top",
                fontsize=10.0,
                family="DejaVu Sans",
                color="#222222",
            )

        # Arrow to next phase
        if i < n - 1:
            arrow = FancyArrowPatch(
                (box_x + box_w / 2, y_bot - 0.02),
                (box_x + box_w / 2, y_bot - gap + 0.04),
                arrowstyle="-|>",
                mutation_scale=22,
                color="#1F3864",
                linewidth=1.8,
            )
            ax.add_patch(arrow)

    # Tight save with white background
    out_png = OUT_DIR / f"{OUT_BASENAME}.png"
    out_pdf = OUT_DIR / f"{OUT_BASENAME}.pdf"
    plt.savefig(out_png, dpi=300, bbox_inches="tight", facecolor="white")
    plt.savefig(out_pdf, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved: {out_png}")
    print(f"Saved: {out_pdf}")


if __name__ == "__main__":
    draw_flowchart()
