"""
Generates Figure 3.5 — Fastener-YOLO backbone architecture.

Shows the 12 backbone layers of Fastener-YOLO in a vertical column, with
DSConv (modified) and CBAM (newly inserted) layers colour-coded to make the
modifications visible at a glance.  The PANet neck and Detect heads are
shown as a single summary block at the bottom, since they are unchanged
from baseline YOLOv8n.

Output shapes are at 640 x 640 input, nano scale (depth 0.33, width 0.25),
matching the configuration in fastener_yolov8n.yaml.
"""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT_DIR = Path(__file__).resolve().parent
OUT_BASENAME = "figure_3_5_fastener_yolo_backbone"

# Module colour palette
COLOURS = {
    "DSConv": {"fill": "#FFF3E0", "edge": "#E65100", "kind": "MODIFIED"},  # orange
    "C2f":    {"fill": "#E3F2FD", "edge": "#0D47A1", "kind": "STOCK"},     # blue
    "CBAM":   {"fill": "#FCE4EC", "edge": "#AD1457", "kind": "NEW"},       # pink
    "SPPF":   {"fill": "#E8F5E9", "edge": "#1B5E20", "kind": "STOCK"},     # green
    "Neck":   {"fill": "#ECEFF1", "edge": "#37474F", "kind": "STOCK"},     # grey
}

# The 12 backbone layers of Fastener-YOLO (from fastener_yolov8n.yaml).
# Output shapes at 640x640 input, nano scale (width=0.25).
LAYERS = [
    # (idx, module,   module_args,                  out_shape,   feature_tag)
    (0,  "DSConv", "k=3, s=2, c=64",      "320 x 320 x 16",  None),
    (1,  "DSConv", "k=3, s=2, c=128",     "160 x 160 x 32",  "P2/4"),
    (2,  "C2f",    "x3, c=128, shortcut", "160 x 160 x 32",  None),
    (3,  "DSConv", "k=3, s=2, c=256",     "80 x 80 x 64",    "P3/8"),
    (4,  "C2f",    "x6, c=256, shortcut", "80 x 80 x 64",    "P3 -> Neck"),
    (5,  "DSConv", "k=3, s=2, c=512",     "40 x 40 x 128",   "P4/16"),
    (6,  "C2f",    "x6, c=512, shortcut", "40 x 40 x 128",   None),
    (7,  "CBAM",   "kernel=7",            "40 x 40 x 128",   "P4 -> Neck"),
    (8,  "DSConv", "k=3, s=2, c=1024",    "20 x 20 x 256",   "P5/32"),
    (9,  "C2f",    "x3, c=1024, shortcut", "20 x 20 x 256",  None),
    (10, "CBAM",   "kernel=7",            "20 x 20 x 256",   None),
    (11, "SPPF",   "k=5, c=1024",         "20 x 20 x 256",   "P5 -> Neck"),
]


def draw():
    fig_w, fig_h = 11.0, 22.0
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=300)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 22)
    ax.set_aspect("equal")
    ax.axis("off")

    # Header
    ax.text(5, 21.55, "Fastener-YOLO Backbone Architecture",
            ha="center", va="bottom", fontsize=18, fontweight="bold", color="#1F3864")
    ax.text(5, 21.10, "Modified YOLOv8n  ·  input 640 x 640  ·  nc = 12  ·  nano scale (width 0.25)",
            ha="center", va="bottom", fontsize=12, color="#37474F", style="italic")

    # Input block
    in_y_top, in_y_bot = 20.55, 19.75
    in_box = FancyBboxPatch(
        (1.75, in_y_bot), 6.5, in_y_top - in_y_bot,
        boxstyle="round,pad=0.05,rounding_size=0.15",
        linewidth=1.4, edgecolor="#1F3864", facecolor="#FFFFFF",
    )
    ax.add_patch(in_box)
    ax.text(5, (in_y_top + in_y_bot) / 2, "Input image  ·  640 x 640 x 1  (monochrome)",
            ha="center", va="center", fontsize=13, fontweight="bold", color="#1F3864")

    # Arrow into first layer
    arrow = FancyArrowPatch((5, in_y_bot - 0.05), (5, in_y_bot - 0.40),
                            arrowstyle="-|>", mutation_scale=22,
                            color="#1F3864", linewidth=1.8)
    ax.add_patch(arrow)

    # Backbone layers — vertical column
    box_w = 4.0
    box_h = 1.05
    gap = 0.22
    start_y = 19.20  # top of first backbone box
    box_x_left = 3.0  # leftmost x of backbone boxes

    layer_y = []  # store centres for tag arrows
    for i, (idx, mod, args, shape, tag) in enumerate(LAYERS):
        y_top = start_y - i * (box_h + gap)
        y_bot = y_top - box_h
        y_mid = (y_top + y_bot) / 2
        layer_y.append((y_mid, tag))

        c = COLOURS[mod]
        box = FancyBboxPatch(
            (box_x_left, y_bot), box_w, box_h,
            boxstyle="round,pad=0.04,rounding_size=0.10",
            linewidth=1.3, edgecolor=c["edge"], facecolor=c["fill"],
        )
        ax.add_patch(box)

        # Layer index — left of box
        ax.text(box_x_left - 0.20, y_mid, f"{idx}",
                ha="right", va="center", fontsize=13, fontweight="bold",
                color="#37474F", family="monospace")

        # Module name + args — centre of box
        ax.text(box_x_left + 0.30, y_mid + 0.14, mod,
                ha="left", va="center", fontsize=13.5, fontweight="bold",
                color=c["edge"])
        ax.text(box_x_left + 0.30, y_mid - 0.22, args,
                ha="left", va="center", fontsize=10.5, color="#37474F",
                family="DejaVu Sans")

        # Output shape — right of box
        ax.text(box_x_left + box_w + 0.20, y_mid, shape,
                ha="left", va="center", fontsize=11, color="#37474F",
                family="monospace")

        # Feature tag (P-level skip connection to neck)
        if tag and "Neck" in tag:
            ax.text(box_x_left + box_w + 2.70, y_mid, "->  " + tag,
                    ha="left", va="center", fontsize=12, fontweight="bold",
                    color="#0D47A1")
        elif tag:
            ax.text(box_x_left + box_w + 2.70, y_mid, tag,
                    ha="left", va="center", fontsize=10.5, color="#90A4AE",
                    style="italic")

        # Inter-layer arrow
        if i < len(LAYERS) - 1:
            arrow = FancyArrowPatch(
                (5, y_bot - 0.005), (5, y_bot - gap + 0.020),
                arrowstyle="-|>", mutation_scale=16,
                color="#37474F", linewidth=1.2,
            )
            ax.add_patch(arrow)

    # Arrow from last backbone layer into neck block
    last_y_bot = start_y - (len(LAYERS) - 1) * (box_h + gap) - box_h
    arrow = FancyArrowPatch((5, last_y_bot - 0.05), (5, last_y_bot - 0.50),
                            arrowstyle="-|>", mutation_scale=22,
                            color="#1F3864", linewidth=1.8)
    ax.add_patch(arrow)

    # Neck + Detect block
    neck_y_top = last_y_bot - 0.55
    neck_y_bot = neck_y_top - 1.60
    neck_box = FancyBboxPatch(
        (1.25, neck_y_bot), 7.5, neck_y_top - neck_y_bot,
        boxstyle="round,pad=0.06,rounding_size=0.18",
        linewidth=1.5, edgecolor="#37474F", facecolor="#ECEFF1",
    )
    ax.add_patch(neck_box)
    ax.text(5, neck_y_top - 0.40, "PANet Neck  +  Detect Heads",
            ha="center", va="top", fontsize=14.5, fontweight="bold", color="#37474F")
    ax.text(5, neck_y_top - 0.88,
            "Fuses P3 / P4 / P5 features (top-down then bottom-up),",
            ha="center", va="top", fontsize=11.5, color="#37474F")
    ax.text(5, neck_y_top - 1.20,
            "feeds anchor-free Detect head at three scales (unchanged from baseline).",
            ha="center", va="top", fontsize=11.5, color="#37474F")

    # Legend
    legend_y = neck_y_bot - 0.95
    legend_items = [
        ("DSConv (replaces baseline Conv)", COLOURS["DSConv"]),
        ("CBAM (newly inserted)",            COLOURS["CBAM"]),
        ("C2f / SPPF (unchanged)",           COLOURS["C2f"]),
    ]
    legend_x_start = 0.5
    legend_x = legend_x_start
    for label, c in legend_items:
        sw = FancyBboxPatch(
            (legend_x, legend_y - 0.18), 0.40, 0.36,
            boxstyle="round,pad=0.01,rounding_size=0.08",
            linewidth=1.2, edgecolor=c["edge"], facecolor=c["fill"],
        )
        ax.add_patch(sw)
        ax.text(legend_x + 0.55, legend_y, label,
                ha="left", va="center", fontsize=11.5, color="#37474F")
        legend_x += 3.50

    plt.tight_layout(pad=0.6)

    out_png = OUT_DIR / f"{OUT_BASENAME}.png"
    out_pdf = OUT_DIR / f"{OUT_BASENAME}.pdf"
    plt.savefig(out_png, dpi=300, bbox_inches="tight", facecolor="white")
    plt.savefig(out_pdf, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved: {out_png}")
    print(f"Saved: {out_pdf}")


if __name__ == "__main__":
    draw()
