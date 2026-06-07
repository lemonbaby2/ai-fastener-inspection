"""
================================================================================
  build_clean_test.py  —  Day 1 of leakage analysis
================================================================================
  Reads `groups.csv` (produced by parse_groups.py) and materialises a clean
  test subset containing only the test images whose group is NOT shared with
  any train or val image.

  Outputs (all under leakage_analysis/):
      test_clean_stems.txt           Sorted stems of the surviving images
      test_clean_per_class.csv       Per-class instance counts in clean test
      data_clean.yaml                Ultralytics data config for the clean test
      test_clean/images/*.jpg        Hard-copied image files
      test_clean/labels/*.txt        Hard-copied label files

  Hard-copy (not symlink) is used because Windows symlinks require admin
  privileges and the test set is small (~100 MB).

  Usage:
      python leakage_analysis/build_clean_test.py
================================================================================
"""

from __future__ import annotations

import csv
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "FUll dataset" / "Dataset"
LA_DIR = Path(__file__).resolve().parent

GROUPS_CSV = LA_DIR / "groups.csv"
OUT_DIR = LA_DIR / "test_clean"
OUT_IMG = OUT_DIR / "images"
OUT_LBL = OUT_DIR / "labels"
STEMS_TXT = LA_DIR / "test_clean_stems.txt"
PER_CLASS = LA_DIR / "test_clean_per_class.csv"
DATA_YAML = LA_DIR / "data_clean.yaml"

CLASS_NAMES = [
    "2L", "8L", "8R", "Small", "XL", "XR", "XL2", "XR2",
    "Nut", "Small nut", "Big nut", "Inverted nut",
]


def main() -> int:
    if not GROUPS_CSV.exists():
        sys.exit("ERROR: groups.csv not found — run parse_groups.py first.")

    # Load groups.csv, build per-split sets of groups
    rows: list[dict] = []
    with GROUPS_CSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append(r)

    groups_in: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        groups_in[r["split"]].add(r["group_id"])

    contaminated = groups_in["train"] | groups_in["val"]
    test_rows = [r for r in rows if r["split"] == "test"]
    clean_test_rows = [r for r in test_rows if r["group_id"] not in contaminated]

    print(f"test images total                : {len(test_rows)}")
    print(f"test images leaked               : {len(test_rows) - len(clean_test_rows)}")
    print(f"test images surviving as clean   : {len(clean_test_rows)}")
    print()

    # Materialise the clean test directory
    if OUT_DIR.exists():
        print(f"removing existing {OUT_DIR}")
        shutil.rmtree(OUT_DIR)
    OUT_IMG.mkdir(parents=True)
    OUT_LBL.mkdir(parents=True)

    src_img = DATA_ROOT / "test" / "images"
    src_lbl = DATA_ROOT / "test" / "labels"

    copied_img, copied_lbl, missing = 0, 0, 0
    class_instances: Counter[int] = Counter()
    images_per_class: Counter[int] = Counter()
    for r in clean_test_rows:
        stem = r["stem"]
        # Image
        img_src = src_img / f"{stem}.jpg"
        if not img_src.exists():
            missing += 1
            continue
        shutil.copy2(img_src, OUT_IMG / f"{stem}.jpg")
        copied_img += 1
        # Label
        lbl_src = src_lbl / f"{stem}.txt"
        if lbl_src.exists():
            shutil.copy2(lbl_src, OUT_LBL / f"{stem}.txt")
            copied_lbl += 1
            # Tally per-class instance + per-class image-presence counts
            seen_in_this_image: set[int] = set()
            for line in lbl_src.read_text().splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    cid = int(line.split()[0])
                except ValueError:
                    continue
                class_instances[cid] += 1
                seen_in_this_image.add(cid)
            for cid in seen_in_this_image:
                images_per_class[cid] += 1

    print(f"images copied : {copied_img}")
    print(f"labels copied : {copied_lbl}")
    print(f"missing files : {missing}")
    print()

    # Sorted stems file
    with STEMS_TXT.open("w", encoding="utf-8") as f:
        for r in sorted(clean_test_rows, key=lambda r: r["stem"]):
            f.write(r["stem"] + "\n")

    # Per-class CSV
    with PER_CLASS.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["class_id", "class_name", "n_instances", "n_images"])
        for cid, name in enumerate(CLASS_NAMES):
            w.writerow([cid, name, class_instances[cid], images_per_class[cid]])

    # Print per-class summary at console
    print("Per-class coverage in clean test:")
    print(f"  {'id':>2} {'class':<14} {'instances':>10} {'images':>8}")
    for cid, name in enumerate(CLASS_NAMES):
        flag = "  ⚠️ thin" if images_per_class[cid] < 20 else ""
        print(f"  {cid:>2} {name:<14} {class_instances[cid]:>10} {images_per_class[cid]:>8}{flag}")
    print()

    # data_clean.yaml — point at FULL train/val (we are NOT cleaning those, only test)
    # The test entry points at the new clean test directory.
    yaml_text = f"""# Auto-generated by leakage_analysis/build_clean_test.py
# Path values are absolute so Ultralytics resolves them regardless of cwd.
# Train and val use the ORIGINAL splits — we are not retraining; we are only
# revalidating the existing checkpoints on a leakage-free test subset.
path: {(DATA_ROOT).resolve().as_posix()}
train: train/images
val:   val/images
test:  {OUT_IMG.resolve().as_posix()}

nc: 12
names:
  - 2L
  - 8L
  - 8R
  - Small
  - XL
  - XR
  - XL2
  - XR2
  - Nut
  - Small nut
  - Big nut
  - Inverted nut
"""
    DATA_YAML.write_text(yaml_text, encoding="utf-8")

    print(f"wrote {STEMS_TXT}")
    print(f"wrote {PER_CLASS}")
    print(f"wrote {DATA_YAML}")
    print(f"materialised {OUT_DIR} ({copied_img} images + {copied_lbl} labels)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
