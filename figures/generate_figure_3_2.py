"""
Generates Figure 3.2 — Representative full-frame samples of the acquired dataset.

Selects one full-frame image for each of four representative bracket classes
and arranges them in a 2 x 2 grid for inclusion in Section 3.4.1. Each panel
shows the full uncropped capture, with the bracket class name as a sub-title.

Class selection is intentionally varied to show:
  - a short bracket that fits well within the FOV  (2L)
  - a long bracket that exceeds the FOV horizontal extent  (8L)
  - a mid-size bracket with multiple welded fasteners  (XL)
  - a variant bracket model  (XR2)
"""

import random
from pathlib import Path

import matplotlib.pyplot as plt
from PIL import Image

# ──────────────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
TRAIN_IMAGES = ROOT / "train" / "images"
TRAIN_LABELS = ROOT / "train" / "labels"
OUT_DIR = ROOT / "docs"
OUT_BASENAME = "figure_3_2_dataset_samples"

# Bracket class IDs (per data.yaml at repo root) and display label
BRACKET_CLASSES = {
    0: {"name": "2L",  "note": "short bracket, fits within FOV"},
    1: {"name": "8L",  "note": "long bracket, transits FOV"},
    4: {"name": "XL",  "note": "mid-size bracket with multiple fasteners"},
    7: {"name": "XR2", "note": "bracket variant"},
}

# Order in the 2 x 2 grid (top-left, top-right, bottom-left, bottom-right)
DISPLAY_ORDER = [0, 1, 4, 7]

RANDOM_SEED = 42


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────
def find_image_for_class(class_id: int, label_dir: Path, image_dir: Path):
    """Pick a deterministic representative image containing the requested class.

    Strategy: collect all images containing the class, sort by file name for
    determinism, then pick by seeded random choice from the first N to give
    some variety without depending on filesystem order.
    """
    candidates = []
    for label_path in sorted(label_dir.glob("*.txt")):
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
            except ValueError:
                continue
            if cls == class_id:
                img_path = image_dir / f"{label_path.stem}.jpg"
                if img_path.exists():
                    candidates.append(img_path)
                break  # one match per label file is enough

    if not candidates:
        raise FileNotFoundError(f"No image found containing class {class_id}")

    # Pick deterministically from the first 50 candidates for variety
    top = candidates[: min(50, len(candidates))]
    random.seed(RANDOM_SEED + class_id)
    return random.choice(top)


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────
def main():
    if not TRAIN_IMAGES.exists() or not TRAIN_LABELS.exists():
        raise SystemExit(f"Could not find train images/labels under {ROOT}")

    fig, axes = plt.subplots(2, 2, figsize=(9.5, 12.0), dpi=300)
    axes = axes.flatten()

    for ax, class_id in zip(axes, DISPLAY_ORDER):
        info = BRACKET_CLASSES[class_id]
        try:
            img_path = find_image_for_class(class_id, TRAIN_LABELS, TRAIN_IMAGES)
        except FileNotFoundError as exc:
            ax.text(0.5, 0.5, str(exc), ha="center", va="center", color="red")
            ax.axis("off")
            continue

        image = Image.open(img_path).convert("RGB")
        ax.imshow(image)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_color("#1F3864")
            spine.set_linewidth(1.2)

        ax.set_title(
            f"{info['name']}  —  {info['note']}",
            fontsize=11.5,
            fontweight="bold",
            color="#1F3864",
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
