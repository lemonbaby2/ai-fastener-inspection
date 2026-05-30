"""
Dataset Analysis Script
- Generates a PNG grid with representative cropped image of every class
- Generates a class distribution bar chart
- Prints comprehensive statistics (per-split, per-class counts)
- Saves statistics to CSV
"""

import os
import csv
import random
from pathlib import Path
from collections import defaultdict

import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

# ── Config ──────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
SPLITS = ["train", "val", "test"]
CLASS_NAMES = ['2L', '8L', '8R', 'Small', 'XL', 'XR',
               'XL2', 'XR2', 'Nut', 'Small nut', 'Big nut', 'Inverted nut']
NC = len(CLASS_NAMES)
OUTPUT_DIR = ROOT / "dataset_analysis_output"
SEED = 42

random.seed(SEED)
np.random.seed(SEED)


def parse_labels(label_dir: Path):
    """Parse all YOLO label files in a directory.
    Returns:
        annotations: dict[class_id] -> list of (label_file_stem, cx, cy, w, h)
        n_images: total number of label files (= images)
    """
    annotations = defaultdict(list)
    n_images = 0
    if not label_dir.exists():
        return annotations, n_images
    for lf in sorted(label_dir.glob("*.txt")):
        n_images += 1
        with open(lf) as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) < 5:
                    continue
                cls_id = int(parts[0])
                cx, cy, w, h = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
                annotations[cls_id].append((lf.stem, cx, cy, w, h))
    return annotations, n_images


def find_best_representative(annotations, image_dir: Path, cls_id: int, skip: int = 0):
    """Find the image with the largest bbox for a given class (best crop quality).
    Prefers non-augmented originals. Returns (image_path, cx, cy, w, h) or None.
    skip: number of valid candidates to skip before returning.
    """
    items = annotations.get(cls_id, [])
    if not items:
        return None
    # Sort by bbox area descending, prefer non-augmented
    def sort_key(item):
        stem, cx, cy, w, h = item
        area = w * h
        is_aug = "_aug" in stem
        return (-int(not is_aug), -area)  # prefer original, then larger area
    items_sorted = sorted(items, key=sort_key)
    skipped = 0
    for stem, cx, cy, w, h in items_sorted:
        img_path = image_dir / f"{stem}.jpg"
        if img_path.exists():
            if skipped < skip:
                skipped += 1
                continue
            return img_path, cx, cy, w, h
    return None


def crop_bbox_with_box(img, cx, cy, w, h, padding=0.15):
    """Draw bounding box on image, then crop around it with padding."""
    ih, iw = img.shape[:2]
    # Draw bounding box on the image
    bx1 = int((cx - w / 2) * iw)
    by1 = int((cy - h / 2) * ih)
    bx2 = int((cx + w / 2) * iw)
    by2 = int((cy + h / 2) * ih)
    cv2.rectangle(img, (bx1, by1), (bx2, by2), (0, 255, 0), thickness=2)
    # Crop with padding
    w_pad = w * (1 + padding)
    h_pad = h * (1 + padding)
    x1 = int(max(0, (cx - w_pad / 2) * iw))
    y1 = int(max(0, (cy - h_pad / 2) * ih))
    x2 = int(min(iw, (cx + w_pad / 2) * iw))
    y2 = int(min(ih, (cy + h_pad / 2) * ih))
    crop = img[y1:y2, x1:x2]
    if crop.size == 0:
        return img
    return crop


def generate_class_grid(all_annotations, train_img_dir: Path):
    """Generate a 3x4 grid PNG with one cropped representative per class."""
    rows, cols = 3, 4
    cell_size = 300
    fig, axes = plt.subplots(rows, cols, figsize=(cols * 3.5, rows * 3.5))
    fig.suptitle("Representative Sample for Each Class", fontsize=16, fontweight="bold", y=0.98)

    # Skip counts: pick a different candidate for specific classes
    skip_map = {8: 100, 10: 100}  # Nut (class 8) and Big nut (class 10): skip first 100 candidates

    for idx in range(NC):
        r, c = divmod(idx, cols)
        ax = axes[r][c]
        skip = skip_map.get(idx, 0)
        result = find_best_representative(all_annotations, train_img_dir, idx, skip=skip)
        if result is not None:
            img_path, cx, cy, w, h = result
            img = cv2.imread(str(img_path))
            if img is not None:
                img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                crop = crop_bbox_with_box(img, cx, cy, w, h)
                crop = cv2.resize(crop, (cell_size, cell_size))
                ax.imshow(crop)
            else:
                ax.text(0.5, 0.5, "Load Error", ha="center", va="center", transform=ax.transAxes)
        else:
            ax.text(0.5, 0.5, "No Sample", ha="center", va="center", transform=ax.transAxes)
        ax.set_title(f"{CLASS_NAMES[idx]}", fontsize=12, fontweight="bold")
        ax.axis("off")

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    out = OUTPUT_DIR / "class_representatives.png"
    fig.savefig(str(out), dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved class representative grid -> {out}")


def generate_distribution_chart(split_annotations, split_images):
    """Generate a grouped bar chart of class distribution across splits."""
    x = np.arange(NC)
    width = 0.25

    fig, ax = plt.subplots(figsize=(14, 6))
    for i, split in enumerate(SPLITS):
        counts = [len(split_annotations[split].get(c, [])) for c in range(NC)]
        bars = ax.bar(x + i * width, counts, width, label=f"{split.capitalize()}")
        # Add count labels on bars
        for bar, count in zip(bars, counts):
            if count > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(),
                        str(count), ha="center", va="bottom", fontsize=6)

    ax.set_xlabel("Class", fontsize=12)
    ax.set_ylabel("Number of Annotations", fontsize=12)
    ax.set_title("Class Distribution Across Dataset Splits", fontsize=14, fontweight="bold")
    ax.set_xticks(x + width)
    ax.set_xticklabels(CLASS_NAMES, rotation=30, ha="right", fontsize=9)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    out = OUTPUT_DIR / "class_distribution.png"
    fig.savefig(str(out), dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved distribution chart -> {out}")


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    # ── Parse all splits ────────────────────────────────────────────────────
    split_annotations = {}
    split_images = {}

    for split in SPLITS:
        label_dir = ROOT / split / "labels"
        annots, n_imgs = parse_labels(label_dir)
        split_annotations[split] = annots
        split_images[split] = n_imgs
        print(f"[{split:5s}]  Images: {n_imgs:,}")

    # ── Merge annotations from all splits for representative selection ──────
    all_annotations = defaultdict(list)
    for split in SPLITS:
        for cls_id, items in split_annotations[split].items():
            all_annotations[cls_id].extend(items)

    # ── Print comprehensive statistics ──────────────────────────────────────
    total_images = sum(split_images.values())
    total_annotations = sum(len(v) for v in all_annotations.values())

    print(f"\n{'='*70}")
    print(f"DATASET SUMMARY")
    print(f"{'='*70}")
    print(f"Total images:       {total_images:,}")
    print(f"Total annotations:  {total_annotations:,}")
    print(f"Number of classes:  {NC}")
    print()

    # Per-split summary
    print(f"{'Split':<8} {'Images':>8} {'Pct':>7} {'Annotations':>13}")
    print(f"{'-'*40}")
    for split in SPLITS:
        n = split_images[split]
        pct = n / total_images * 100 if total_images > 0 else 0
        n_ann = sum(len(split_annotations[split].get(c, [])) for c in range(NC))
        print(f"{split:<8} {n:>8,} {pct:>6.1f}% {n_ann:>13,}")
    print()

    # Per-class summary
    header = f"{'Class':<15}" + "".join(f"{s:>8}" for s in SPLITS) + f"{'Total':>10}"
    print(header)
    print("-" * len(header))

    csv_rows = []
    for cls_id in range(NC):
        row = {"Class": CLASS_NAMES[cls_id]}
        counts = []
        for split in SPLITS:
            c = len(split_annotations[split].get(cls_id, []))
            counts.append(c)
            row[split] = c
        row["Total"] = sum(counts)
        csv_rows.append(row)
        line = f"{CLASS_NAMES[cls_id]:<15}" + "".join(f"{c:>8,}" for c in counts) + f"{sum(counts):>10,}"
        print(line)

    totals_per_split = []
    for split in SPLITS:
        totals_per_split.append(sum(len(split_annotations[split].get(c, [])) for c in range(NC)))
    print("-" * len(header))
    total_line = f"{'TOTAL':<15}" + "".join(f"{t:>8,}" for t in totals_per_split) + f"{sum(totals_per_split):>10,}"
    print(total_line)
    print()

    # ── Save CSV ────────────────────────────────────────────────────────────
    csv_path = OUTPUT_DIR / "dataset_statistics.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["Class"] + SPLITS + ["Total"])
        writer.writeheader()
        writer.writerows(csv_rows)
        # Summary row
        summary = {"Class": "TOTAL"}
        for split in SPLITS:
            summary[split] = sum(r[split] for r in csv_rows)
        summary["Total"] = sum(summary[s] for s in SPLITS)
        writer.writerow(summary)
        # Image count rows
        writer.writerow({})
        img_row = {"Class": "Images"}
        for split in SPLITS:
            img_row[split] = split_images[split]
        img_row["Total"] = total_images
        writer.writerow(img_row)
    print(f"Saved statistics CSV -> {csv_path}")

    # ── Generate PNG outputs ────────────────────────────────────────────────
    train_img_dir = ROOT / "train" / "images"
    generate_class_grid(all_annotations, train_img_dir)
    generate_distribution_chart(split_annotations, split_images)

    print(f"\nAll outputs saved to: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
