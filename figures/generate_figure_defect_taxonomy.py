"""
Generates a defect-taxonomy figure for Chapter 3.4.1.

Picks one representative image for each of the four fastener-state classes
(Nut, Big nut, Small nut, Inverted nut) from the training set, extracts a
zoomed crop centred on the labelled bounding box, draws the bounding box,
and composes the four crops into a 2 × 2 panel for inclusion in the thesis.

Run from anywhere — paths are resolved relative to the script location.
"""

import random
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from PIL import Image

# ──────────────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
TRAIN_IMAGES = ROOT / "train" / "images"
TRAIN_LABELS = ROOT / "train" / "labels"
OUT_DIR = ROOT / "docs"
OUT_BASENAME = "figure_3_x_defect_taxonomy"

# Class IDs (per data.yaml)
FASTENER_CLASSES = {
    8:  {"name": "Nut",          "subtitle": "Correctly welded fastener", "edge": "#1B5E20"},
    10: {"name": "Big nut",      "subtitle": "Wrong-size (oversized)",    "edge": "#E65100"},
    9:  {"name": "Small nut",    "subtitle": "Wrong-size (undersized)",   "edge": "#E65100"},
    11: {"name": "Inverted nut", "subtitle": "Incorrect orientation",     "edge": "#AD1457"},
}

# Display order in the 2 × 2 grid (top-left, top-right, bottom-left, bottom-right)
DISPLAY_ORDER = [8, 11, 10, 9]

CROP_PADDING_RATIO = 2.0   # Crop extent = bbox * (1 + 2*padding) on each side
RANDOM_SEED = 42


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────
def find_image_for_class(class_id: int, label_dir: Path, image_dir: Path):
    """Return (image_path, bbox) for an image containing the requested class.

    bbox is in YOLO-normalised format: (xc, yc, w, h).
    Picks the largest bbox of that class in the image (most prominent example).
    """
    candidates = []
    for label_path in label_dir.glob("*.txt"):
        try:
            lines = label_path.read_text().strip().splitlines()
        except Exception:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) != 5:
                continue
            try:
                cls = int(parts[0])
                xc, yc, w, h = map(float, parts[1:])
            except ValueError:
                continue
            if cls == class_id:
                img_path = image_dir / f"{label_path.stem}.jpg"
                if img_path.exists():
                    candidates.append((img_path, (xc, yc, w, h), w * h))

    if not candidates:
        raise FileNotFoundError(f"No image found containing class {class_id}")

    # Sort by bbox area descending, then pick deterministically from the top 30
    candidates.sort(key=lambda c: -c[2])
    top = candidates[: min(30, len(candidates))]
    random.seed(RANDOM_SEED + class_id)
    chosen = random.choice(top)
    return chosen[0], chosen[1]


def crop_around_bbox(image: Image.Image, bbox, pad_ratio: float):
    """Return a square-ish crop centred on the YOLO bbox, padded outwards."""
    W, H = image.size
    xc, yc, w, h = bbox
    cx_px, cy_px = xc * W, yc * H
    w_px, h_px = w * W, h * H

    # Aim for a square crop sized by the larger bbox dimension plus padding
    side = max(w_px, h_px) * (1 + 2 * pad_ratio)
    side = max(side, 200)  # don't go absurdly small

    x0 = max(0, int(cx_px - side / 2))
    y0 = max(0, int(cy_px - side / 2))
    x1 = min(W, int(cx_px + side / 2))
    y1 = min(H, int(cy_px + side / 2))

    cropped = image.crop((x0, y0, x1, y1))

    # bbox coordinates relative to the crop, in pixels
    bbox_in_crop = (
        cx_px - x0,
        cy_px - y0,
        w_px,
        h_px,
    )
    return cropped, bbox_in_crop


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────
def main():
    if not TRAIN_IMAGES.exists() or not TRAIN_LABELS.exists():
        raise SystemExit(f"Could not find train images/labels under {ROOT}")

    fig, axes = plt.subplots(2, 2, figsize=(9.5, 9.5), dpi=300)
    axes = axes.flatten()

    for ax, class_id in zip(axes, DISPLAY_ORDER):
        info = FASTENER_CLASSES[class_id]
        try:
            img_path, bbox = find_image_for_class(class_id, TRAIN_LABELS, TRAIN_IMAGES)
        except FileNotFoundError as exc:
            ax.text(0.5, 0.5, str(exc), ha="center", va="center", color="red")
            ax.axis("off")
            continue

        image = Image.open(img_path).convert("RGB")
        cropped, (cx, cy, w_px, h_px) = crop_around_bbox(image, bbox, CROP_PADDING_RATIO)

        ax.imshow(cropped)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_color(info["edge"])
            spine.set_linewidth(2.0)

        # Draw bounding box
        bbox_rect = mpatches.Rectangle(
            (cx - w_px / 2, cy - h_px / 2),
            w_px,
            h_px,
            linewidth=2.2,
            edgecolor=info["edge"],
            facecolor="none",
        )
        ax.add_patch(bbox_rect)

        # Title (class name + subtitle)
        ax.set_title(
            f"{info['name']}\n{info['subtitle']}",
            fontsize=12,
            fontweight="bold",
            color=info["edge"],
            pad=8,
        )

    plt.tight_layout(pad=1.5)

    out_png = OUT_DIR / f"{OUT_BASENAME}.png"
    out_pdf = OUT_DIR / f"{OUT_BASENAME}.pdf"
    plt.savefig(out_png, dpi=300, bbox_inches="tight", facecolor="white")
    plt.savefig(out_pdf, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved: {out_png}")
    print(f"Saved: {out_pdf}")


if __name__ == "__main__":
    main()
