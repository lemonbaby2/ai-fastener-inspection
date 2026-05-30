"""
Generate a single PNG showing Nut vs Defect Nut classes
(Nut, Small nut, Big nut, Inverted nut) with bounding boxes.
"""

from pathlib import Path
from collections import defaultdict

import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
CLASS_NAMES = ['2L', '8L', '8R', 'Small', 'XL', 'XR',
               'XL2', 'XR2', 'Nut', 'Small nut', 'Big nut', 'Inverted nut']
# Classes to display: (class_id, display_label)
TARGETS = [
    (8,  "Nut (Correct)"),
    (9,  "Small Nut (Defect)"),
    (10, "Big Nut (Defect)"),
    (11, "Inverted Nut (Defect)"),
]
OUTPUT = ROOT / "dataset_analysis_output" / "nut_classes.png"


def parse_all_labels():
    annotations = defaultdict(list)
    for split in ["train", "val", "test"]:
        label_dir = ROOT / split / "labels"
        if not label_dir.exists():
            continue
        for lf in sorted(label_dir.glob("*.txt")):
            with open(lf) as f:
                for line in f:
                    parts = line.strip().split()
                    if len(parts) < 5:
                        continue
                    cls_id = int(parts[0])
                    cx, cy, w, h = map(float, parts[1:5])
                    annotations[cls_id].append((split, lf.stem, cx, cy, w, h))
    return annotations


SKIP_MAP = {8: 100, 10: 100}  # Same as dataset_analysis.py


def pick_representative(annotations, cls_id):
    items = annotations.get(cls_id, [])
    if not items:
        return None
    skip = SKIP_MAP.get(cls_id, 0)
    # Prefer non-augmented, largest bbox
    def key(item):
        split, stem, cx, cy, w, h = item
        return (-int("_aug" not in stem), -(w * h))
    skipped = 0
    for split, stem, cx, cy, w, h in sorted(items, key=key):
        img_path = ROOT / split / "images" / f"{stem}.jpg"
        if img_path.exists():
            if skipped < skip:
                skipped += 1
                continue
            return img_path, cx, cy, w, h
    return None


def crop_with_box(img, cx, cy, w, h, padding=0.15):
    ih, iw = img.shape[:2]
    bx1, by1 = int((cx - w / 2) * iw), int((cy - h / 2) * ih)
    bx2, by2 = int((cx + w / 2) * iw), int((cy + h / 2) * ih)
    cv2.rectangle(img, (bx1, by1), (bx2, by2), (0, 255, 0), thickness=2)
    wp, hp = w * (1 + padding), h * (1 + padding)
    x1 = int(max(0, (cx - wp / 2) * iw))
    y1 = int(max(0, (cy - hp / 2) * ih))
    x2 = int(min(iw, (cx + wp / 2) * iw))
    y2 = int(min(ih, (cy + hp / 2) * ih))
    crop = img[y1:y2, x1:x2]
    return crop if crop.size else img


def main():
    OUTPUT.parent.mkdir(exist_ok=True)
    annotations = parse_all_labels()

    fig, axes = plt.subplots(1, 4, figsize=(16, 4.5))
    fig.suptitle("Nut Classification: Correct vs Defect Types",
                 fontsize=15, fontweight="bold", y=1.0)

    for ax, (cls_id, label) in zip(axes, TARGETS):
        result = pick_representative(annotations, cls_id)
        if result:
            img_path, cx, cy, w, h = result
            img = cv2.cvtColor(cv2.imread(str(img_path)), cv2.COLOR_BGR2RGB)
            crop = crop_with_box(img, cx, cy, w, h)
            crop = cv2.resize(crop, (300, 300))
            ax.imshow(crop)
        else:
            ax.text(0.5, 0.5, "No Sample", ha="center", va="center",
                    transform=ax.transAxes)
        color = "green" if cls_id == 8 else "red"
        ax.set_title(label, fontsize=11, fontweight="bold", color=color)
        ax.axis("off")

    plt.tight_layout()
    fig.savefig(str(OUTPUT), dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved -> {OUTPUT}")


if __name__ == "__main__":
    main()
