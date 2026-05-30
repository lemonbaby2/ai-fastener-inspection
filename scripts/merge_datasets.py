"""
================================================================================
  merge_datasets.py  —  Merge two YOLO datasets with different class mappings
================================================================================
  Merges the existing train/val/test dataset with the new dataset_yolo/ dataset.
  Remaps class IDs to a unified 12-class scheme, then randomly splits the
  combined data into 70/20/10 train/val/test.

  Unified class list (12 classes):
    0: 2L           (existing=0, new=0)
    1: 8L           (existing=1, new=—)
    2: 8R           (existing=2, new=—)
    3: Small        (existing=3, new=4)
    4: XL           (existing=4, new=6)
    5: XR           (existing=5, new=8)
    6: XL2          (existing=—, new=7)
    7: XR2          (existing=—, new=9)
    8: Nut          (existing=6, new=3)
    9: Small nut    (existing=9, new=5)
   10: Big nut      (existing=7, new=1)
   11: Inverted nut (existing=8, new=2)

  Usage:
      python merge_datasets.py
      python merge_datasets.py --seed 42
================================================================================
"""

import argparse
import os
import random
import shutil
import sys
from pathlib import Path
from collections import Counter


# ── Unified class list (12 classes) ──────────────────────────────────────────
UNIFIED_NAMES = [
    '2L', '8L', '8R', 'Small', 'XL', 'XR',
    'XL2', 'XR2', 'Nut', 'Small nut', 'Big nut', 'Inverted nut',
]

# ── Remapping tables ────────────────────────────────────────────────────────
# existing old_id → unified_id
EXISTING_REMAP = {
    0: 0,   # 2L → 2L
    1: 1,   # 8L → 8L
    2: 2,   # 8R → 8R
    3: 3,   # Small → Small
    4: 4,   # XL → XL
    5: 5,   # XR → XR
    6: 8,   # Nut → Nut
    7: 10,  # Big nut → Big nut
    8: 11,  # Inverted nut → Inverted nut
    9: 9,   # Small nut → Small nut
}

# new dataset old_id → unified_id
NEW_REMAP = {
    0: 0,   # 2L → 2L
    1: 10,  # Big nut → Big nut
    2: 11,  # Inverted nut → Inverted nut
    3: 8,   # Nut → Nut
    4: 3,   # Small → Small
    5: 9,   # Small nut → Small nut
    6: 4,   # XL → XL
    7: 6,   # XL2 → XL2
    8: 5,   # XR → XR
    9: 7,   # XR2 → XR2
}


def parse_args():
    parser = argparse.ArgumentParser(description="Merge YOLO datasets")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print plan without copying files")
    return parser.parse_args()


def remap_label_file(src_path, remap_table):
    """Read a YOLO label file and remap class IDs. Returns list of lines."""
    lines = []
    with open(src_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            old_id = int(parts[0])
            if old_id not in remap_table:
                print(f"  WARNING: Unknown class ID {old_id} in {src_path}, skipping line")
                continue
            parts[0] = str(remap_table[old_id])
            lines.append(' '.join(parts))
    return lines


def collect_samples(img_dir, lbl_dir, remap_table, source_name):
    """Collect (image_path, remapped_label_lines, stem) tuples."""
    img_dir = Path(img_dir)
    lbl_dir = Path(lbl_dir)
    samples = []
    img_exts = {'.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff'}

    images = sorted([p for p in img_dir.iterdir() if p.suffix.lower() in img_exts])
    skipped = 0

    for img_path in images:
        lbl_path = lbl_dir / (img_path.stem + '.txt')
        if not lbl_path.exists():
            skipped += 1
            continue
        label_lines = remap_label_file(lbl_path, remap_table)
        samples.append({
            'img_src': img_path,
            'label_lines': label_lines,
            'stem': img_path.stem,
            'ext': img_path.suffix,
            'source': source_name,
        })

    print(f"  {source_name}: {len(samples)} paired samples "
          f"({skipped} images without labels skipped)")
    return samples


def main():
    args = parse_args()
    root = Path(__file__).resolve().parent

    print("=" * 60)
    print("  YOLO Dataset Merger")
    print("=" * 60)

    # ── Collect from existing train/val/test ─────────────────────────────
    print("\nCollecting existing dataset samples...")
    existing_samples = []
    for split in ['train', 'val', 'test']:
        img_dir = root / split / 'images'
        lbl_dir = root / split / 'labels'
        if img_dir.exists():
            existing_samples.extend(
                collect_samples(img_dir, lbl_dir, EXISTING_REMAP, f'existing/{split}')
            )

    # ── Collect from new dataset ─────────────────────────────────────────
    print("\nCollecting new dataset samples...")
    new_samples = collect_samples(
        root / 'dataset_yolo' / 'images',
        root / 'dataset_yolo' / 'labels',
        NEW_REMAP,
        'dataset_yolo',
    )

    # ── Check for filename collisions ────────────────────────────────────
    existing_stems = {s['stem'] for s in existing_samples}
    new_stems = {s['stem'] for s in new_samples}
    collisions = existing_stems & new_stems
    if collisions:
        print(f"\n  WARNING: {len(collisions)} filename collisions detected!")
        print(f"  Adding 'new_' prefix to colliding new dataset files.")
        for s in new_samples:
            if s['stem'] in collisions:
                s['stem'] = 'new_' + s['stem']

    # ── Combine ──────────────────────────────────────────────────────────
    all_samples = existing_samples + new_samples
    print(f"\n  Total combined samples: {len(all_samples)}")

    # ── Count annotations per unified class ──────────────────────────────
    class_counts = Counter()
    for s in all_samples:
        for line in s['label_lines']:
            cid = int(line.split()[0])
            class_counts[cid] += 1

    print("\n  ── Unified class distribution ──")
    for i in range(len(UNIFIED_NAMES)):
        print(f"    {i:>2}: {UNIFIED_NAMES[i]:<15s} {class_counts.get(i, 0):>6} annotations")
    print(f"    {'TOTAL':<18s} {sum(class_counts.values()):>6}")

    # ── Shuffle and split 70/20/10 ───────────────────────────────────────
    random.seed(args.seed)
    random.shuffle(all_samples)

    n = len(all_samples)
    n_train = int(n * 0.70)
    n_val = int(n * 0.20)
    # rest goes to test

    train_samples = all_samples[:n_train]
    val_samples = all_samples[n_train:n_train + n_val]
    test_samples = all_samples[n_train + n_val:]

    print(f"\n  Split (seed={args.seed}):")
    print(f"    train: {len(train_samples)} ({len(train_samples)/n*100:.1f}%)")
    print(f"    val:   {len(val_samples)} ({len(val_samples)/n*100:.1f}%)")
    print(f"    test:  {len(test_samples)} ({len(test_samples)/n*100:.1f}%)")

    if args.dry_run:
        print("\n  DRY RUN — no files written.")
        return

    # ── Write to a temporary staging directory first ─────────────────────
    #    (avoids deleting source files that are still needed for copying)
    staging = root / '_merge_staging'
    if staging.exists():
        shutil.rmtree(staging)

    splits = {
        'train': train_samples,
        'val': val_samples,
        'test': test_samples,
    }

    for split_name, samples in splits.items():
        img_out = staging / split_name / 'images'
        lbl_out = staging / split_name / 'labels'
        img_out.mkdir(parents=True, exist_ok=True)
        lbl_out.mkdir(parents=True, exist_ok=True)

        print(f"  Writing {split_name} ({len(samples)} samples)...")
        for s in samples:
            # Copy image
            dst_img = img_out / (s['stem'] + s['ext'])
            shutil.copy2(s['img_src'], dst_img)

            # Write remapped label
            dst_lbl = lbl_out / (s['stem'] + '.txt')
            with open(dst_lbl, 'w') as f:
                f.write('\n'.join(s['label_lines']))
                if s['label_lines']:
                    f.write('\n')

    # ── Swap staging into place ──────────────────────────────────────────
    print("\n  Replacing existing splits with merged data...")
    for split in ['train', 'val', 'test']:
        dst = root / split
        if dst.exists():
            shutil.rmtree(dst)
        (staging / split).rename(dst)
    shutil.rmtree(staging, ignore_errors=True)

    # ── Update data.yaml ─────────────────────────────────────────────────
    yaml_content = (
        "path: .  # relative to this file's location\n"
        "train: train/images\n"
        "val: val/images\n"
        "test: test/images\n"
        f"nc: {len(UNIFIED_NAMES)}  # number of classes\n"
        f"names: {UNIFIED_NAMES}\n"
    )
    yaml_path = root / 'data.yaml'
    with open(yaml_path, 'w') as f:
        f.write(yaml_content)
    print(f"\n  Updated data.yaml → {len(UNIFIED_NAMES)} classes")

    # ── Final summary ────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  MERGE COMPLETE")
    print("=" * 60)
    print(f"  Total images : {len(all_samples)}")
    print(f"  Train        : {len(train_samples)}")
    print(f"  Val          : {len(val_samples)}")
    print(f"  Test         : {len(test_samples)}")
    print(f"  Classes      : {len(UNIFIED_NAMES)}")
    print("=" * 60)


if __name__ == "__main__":
    main()
