"""
Resize Dataset for Minimal-Data Research  (with Visual Diversity)
==================================================================
Creates a reduced dataset (1000 train / 286 val / 143 test) from the full
37k-image pool, selecting the most **visually diverse** images per class via
OpenCV feature extraction + K-means clustering.

Strategy
--------
1. Pool every image from train/ + val/ + test/.
2. Extract a compact visual feature vector per image using OpenCV:
   - Spatial colour layout  (16x16 LAB thumbnail → 768-d)
   - HSV colour histogram   (H 30 bins + S 32 + V 32 → 94-d)
   - Texture grid           (4x4 grayscale mean/std → 32-d)
   Total: 894-d per image.  Features are cached to disk (.npy) so
   re-runs skip the expensive extraction step.
3. Assign each image to its **rarest class** (the class with the fewest total
   instances).  This ensures minority classes get maximum representation.
4. Within each class bucket, run **MiniBatchKMeans** (K = quota for that
   bucket) and pick the image closest to each cluster centroid.  This
   guarantees the selected subset spans the widest visual variety —
   different lighting, flare, exposure, angle, background, etc.
5. Split into train / val / test with per-class stratification.
6. Copy selected images + labels into a new output directory with data.yaml.

Usage
-----
    python resize_dataset.py                    # defaults
    python resize_dataset.py --train 1000       # custom train count
    python resize_dataset.py --output reduced   # custom output dir
    python resize_dataset.py --dry-run          # preview only, no copy
    python resize_dataset.py --no-cache         # force re-extract features
"""

import argparse
import random
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

try:
    import cv2
except ImportError:
    sys.exit("ERROR: opencv-python is required.  pip install opencv-python")

try:
    from sklearn.cluster import MiniBatchKMeans
    from sklearn.preprocessing import StandardScaler
except ImportError:
    sys.exit("ERROR: scikit-learn is required.  pip install scikit-learn")

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None  # graceful fallback

# ── Config ──────────────────────────────────────────────────────────────────
SEED = 42
ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "reduced_dataset"
FEATURE_CACHE = ROOT / "_feature_cache.npy"
STEM_ORDER_CACHE = ROOT / "_feature_stems.txt"


def parse_args():
    ap = argparse.ArgumentParser(
        description="Resize dataset with visual-diversity-aware stratified sampling"
    )
    ap.add_argument("--train", type=int, default=1000,
                    help="Number of training images (default: 1000)")
    ap.add_argument("--ratio", type=str, default="70:20:10",
                    help="Train:Val:Test ratio (default: 70:20:10)")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                    help="Output directory")
    ap.add_argument("--seed", type=int, default=SEED,
                    help="Random seed (default: 42)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Print plan without copying files")
    ap.add_argument("--no-cache", action="store_true",
                    help="Force re-extraction of visual features (ignore cache)")
    return ap.parse_args()


# ── Helpers ─────────────────────────────────────────────────────────────────

def load_class_names():
    with open(ROOT / "data.yaml", "r") as f:
        cfg = yaml.safe_load(f)
    return cfg["names"]


def collect_all_images():
    """Return a dict  {stem: (image_path, label_path)}  for every image that
    has a matching label file across all three splits."""
    pool = {}
    for split in ("train", "val", "test"):
        img_dir = ROOT / split / "images"
        lbl_dir = ROOT / split / "labels"
        if not img_dir.exists():
            continue
        for img_file in img_dir.iterdir():
            if img_file.suffix.lower() not in (".jpg", ".jpeg", ".png", ".bmp"):
                continue
            lbl_file = lbl_dir / (img_file.stem + ".txt")
            if lbl_file.exists():
                pool[img_file.stem] = (img_file, lbl_file)
    return pool


def parse_label(label_path):
    """Return set of class IDs present in a label file."""
    classes = set()
    with open(label_path, "r") as f:
        for line in f:
            parts = line.strip().split()
            if parts:
                classes.add(int(parts[0]))
    return classes


def compute_class_instance_counts(pool):
    """Count total instances of each class across the whole pool."""
    counts = defaultdict(int)
    for _, (_, lbl_path) in pool.items():
        for cls_id in parse_label(lbl_path):
            counts[cls_id] += 1
    return counts


def assign_to_rarest_class(pool, class_counts):
    """Assign each image to its rarest class to maximise minority representation."""
    sorted_classes = sorted(class_counts, key=lambda c: class_counts[c])
    class_rank = {c: i for i, c in enumerate(sorted_classes)}

    buckets = defaultdict(list)
    for stem, (_, lbl_path) in pool.items():
        classes = parse_label(lbl_path)
        if not classes:
            continue
        rarest = min(classes, key=lambda c: class_rank.get(c, 999))
        buckets[rarest].append(stem)
    return buckets


# ── Visual Feature Extraction ──────────────────────────────────────────────

def extract_feature(image_path, target_size=(64, 64)):
    """Extract a 894-d visual feature vector from a single image.

    Components
    ----------
    1. **Spatial colour layout** — 16×16 LAB thumbnail (768-d).
       Captures where bright/dark/coloured regions sit in the image, so
       images with different lighting direction or flare position are far apart.
    2. **HSV colour histogram** — 30 H + 32 S + 32 V bins (94-d).
       Captures overall colour temperature and exposure level.
    3. **Texture grid** — 4×4 grid of grayscale mean+std (32-d).
       Captures local contrast/texture patterns (burn marks, reflections).
    """
    img = cv2.imread(str(image_path))
    if img is None:
        return None
    img = cv2.resize(img, target_size)

    # 1) Spatial colour in perceptually-uniform LAB space
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    spatial = cv2.resize(lab, (16, 16)).flatten().astype(np.float32)

    # 2) HSV colour histogram
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    hist_h = cv2.calcHist([hsv], [0], None, [30], [0, 180]).flatten()
    hist_s = cv2.calcHist([hsv], [1], None, [32], [0, 256]).flatten()
    hist_v = cv2.calcHist([hsv], [2], None, [32], [0, 256]).flatten()

    # 3) Texture grid — 4×4 cells of grayscale mean & std-dev
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape
    cells = []
    for i in range(4):
        for j in range(4):
            cell = gray[i * h // 4 : (i + 1) * h // 4,
                        j * w // 4 : (j + 1) * w // 4]
            cells.append(cell.mean())
            cells.append(cell.std())
    texture = np.array(cells, dtype=np.float32)

    return np.concatenate([spatial, hist_h, hist_s, hist_v, texture])


def extract_all_features(pool, stems_ordered, use_cache=True):
    """Extract features for every image in the pool.  Results are cached to
    disk so re-runs are instant.

    Returns
    -------
    features : dict  {stem: np.ndarray}
    """
    # Try loading from cache
    if use_cache and FEATURE_CACHE.exists() and STEM_ORDER_CACHE.exists():
        cached_stems = STEM_ORDER_CACHE.read_text().strip().splitlines()
        if set(cached_stems) == set(stems_ordered):
            print("       Loading cached features ...")
            matrix = np.load(str(FEATURE_CACHE))
            return {s: matrix[i] for i, s in enumerate(cached_stems)}
        else:
            print("       Cache outdated (pool changed) — re-extracting ...")

    # Extract
    features = {}
    failed = 0
    iterator = stems_ordered
    if tqdm is not None:
        iterator = tqdm(iterator, desc="       Extracting features", unit="img")
    else:
        total = len(stems_ordered)
        print(f"       Extracting features for {total} images (no tqdm — printing every 5000) ...")

    for idx, stem in enumerate(iterator):
        img_path = pool[stem][0]
        feat = extract_feature(img_path)
        if feat is not None:
            features[stem] = feat
        else:
            failed += 1
        if tqdm is None and (idx + 1) % 5000 == 0:
            print(f"         {idx + 1}/{total} done ...")

    if failed:
        print(f"       [WARN] {failed} images could not be read — skipped.")

    # Save cache
    ordered_stems = list(features.keys())
    matrix = np.stack([features[s] for s in ordered_stems])
    np.save(str(FEATURE_CACHE), matrix)
    STEM_ORDER_CACHE.write_text("\n".join(ordered_stems))
    print(f"       Cached {len(features)} feature vectors to {FEATURE_CACHE.name}")

    return features


# ── Diversity-Aware Sampling via K-Means ───────────────────────────────────

def compute_quotas(buckets, n_total):
    """Proportional allocation with min-1 guarantee, adjusted to hit exact total."""
    pool_size = sum(len(v) for v in buckets.values())
    allocations = {}
    remaining = n_total
    for cls_id, stems in buckets.items():
        quota = max(1, round(len(stems) / pool_size * n_total))
        quota = min(quota, len(stems))
        allocations[cls_id] = quota
        remaining -= quota

    sorted_ids = sorted(buckets.keys(), key=lambda c: len(buckets[c]), reverse=True)
    idx = 0
    while remaining > 0:
        cls_id = sorted_ids[idx % len(sorted_ids)]
        if allocations[cls_id] < len(buckets[cls_id]):
            allocations[cls_id] += 1
            remaining -= 1
        idx += 1
    while remaining < 0:
        cls_id = sorted_ids[idx % len(sorted_ids)]
        if allocations[cls_id] > 1:
            allocations[cls_id] -= 1
            remaining += 1
        idx += 1
    return allocations


def diversity_sample(buckets, features, n_total, rng):
    """For each class bucket, run K-Means (K = quota) and pick the single
    image closest to each centroid.  This maximises visual spread.

    Falls back to random sampling for tiny buckets (≤ quota).
    """
    allocations = compute_quotas(buckets, n_total)

    selected = []
    for cls_id, stems in buckets.items():
        quota = allocations[cls_id]

        # Filter to stems that have features
        valid = [s for s in stems if s in features]
        if not valid:
            continue

        if len(valid) <= quota:
            selected.extend(valid)
            continue

        # Build feature matrix for this bucket
        feat_matrix = np.stack([features[s] for s in valid])

        # Normalise per-bucket so all feature components contribute equally
        scaler = StandardScaler()
        feat_norm = scaler.fit_transform(feat_matrix)

        # K-Means clustering
        km = MiniBatchKMeans(
            n_clusters=quota,
            random_state=rng.randint(0, 2**31),
            batch_size=min(1024, len(valid)),
            n_init=3,
        )
        km.fit(feat_norm)

        # For each cluster, pick the image closest to centroid
        chosen_indices = set()
        for k in range(quota):
            mask = np.where(km.labels_ == k)[0]
            if len(mask) == 0:
                continue
            centroid = km.cluster_centers_[k]
            dists = np.linalg.norm(feat_norm[mask] - centroid, axis=1)
            best_local = mask[np.argmin(dists)]
            chosen_indices.add(best_local)

        # If some clusters were empty, fill from remaining unclaimed images
        if len(chosen_indices) < quota:
            all_indices = set(range(len(valid)))
            unclaimed = list(all_indices - chosen_indices)
            rng.shuffle(unclaimed)
            for ui in unclaimed:
                if len(chosen_indices) >= quota:
                    break
                chosen_indices.add(ui)

        selected.extend(valid[i] for i in chosen_indices)

    return selected


# ── Train / Val / Test Splitting ───────────────────────────────────────────

def split_selected(selected_stems, pool, features, n_train, n_val, n_test, rng):
    """Split selected stems into train / val / test while keeping class balance
    AND visual diversity across splits (val/test shouldn't be clones of train)."""
    class_counts = compute_class_instance_counts(
        {s: pool[s] for s in selected_stems}
    )
    stem_classes = {}
    for stem in selected_stems:
        _, lbl_path = pool[stem]
        classes = parse_label(lbl_path)
        rarest = min(classes, key=lambda c: class_counts.get(c, 0))
        stem_classes[stem] = rarest

    buckets = defaultdict(list)
    for stem in selected_stems:
        buckets[stem_classes[stem]].append(stem)

    total = n_train + n_val + n_test
    train, val, test = [], [], []

    for cls_id, stems in buckets.items():
        n = len(stems)
        nt = max(1, round(n * n_train / total))
        nv = max(1, round(n * n_val / total)) if n > 1 else 0
        nte = n - nt - nv
        if nte < 0:
            nv = n - nt
            nte = 0

        # Sort by distance from bucket centroid — most "central" images go to
        # train, most "outlier" (unusual) go to val/test for harder evaluation
        valid = [s for s in stems if s in features]
        if len(valid) >= 2:
            feat_matrix = np.stack([features[s] for s in valid])
            centroid = feat_matrix.mean(axis=0)
            dists = np.linalg.norm(feat_matrix - centroid, axis=1)
            order = np.argsort(dists)  # closest-to-centroid first
            sorted_stems = [valid[i] for i in order]
        else:
            sorted_stems = valid

        train.extend(sorted_stems[:nt])
        val.extend(sorted_stems[nt : nt + nv])
        test.extend(sorted_stems[nt + nv :])

    # Fine-tune to hit exact counts
    rng.shuffle(train)
    rng.shuffle(val)
    rng.shuffle(test)
    all_sets = {"train": train, "val": val, "test": test}
    targets = {"train": n_train, "val": n_val, "test": n_test}

    for _ in range(100):
        diffs = {k: len(all_sets[k]) - targets[k] for k in all_sets}
        if all(d == 0 for d in diffs.values()):
            break
        over = max(diffs, key=lambda k: diffs[k])
        under = min(diffs, key=lambda k: diffs[k])
        if diffs[over] > 0 and diffs[under] < 0:
            item = all_sets[over].pop()
            all_sets[under].append(item)

    return all_sets["train"], all_sets["val"], all_sets["test"]


# ── File Operations ────────────────────────────────────────────────────────

def copy_files(stems, pool, dst_dir):
    img_dst = dst_dir / "images"
    lbl_dst = dst_dir / "labels"
    img_dst.mkdir(parents=True, exist_ok=True)
    lbl_dst.mkdir(parents=True, exist_ok=True)

    for stem in stems:
        src_img, src_lbl = pool[stem]
        shutil.copy2(src_img, img_dst / src_img.name)
        shutil.copy2(src_lbl, lbl_dst / (stem + ".txt"))


def write_data_yaml(output_dir, class_names):
    cfg = {
        "path": str(output_dir.resolve()),
        "train": "train/images",
        "val": "val/images",
        "test": "test/images",
        "nc": len(class_names),
        "names": class_names,
    }
    with open(output_dir / "data.yaml", "w") as f:
        yaml.dump(cfg, f, default_flow_style=False, sort_keys=False)


def print_class_distribution(stems, pool, class_names, label):
    counts = defaultdict(int)
    for stem in stems:
        _, lbl_path = pool[stem]
        for cls_id in parse_label(lbl_path):
            counts[cls_id] += 1

    print(f"\n  {label} — {len(stems)} images")
    for cls_id in sorted(counts):
        name = class_names[cls_id] if cls_id < len(class_names) else f"class_{cls_id}"
        print(f"    {name:>15s}: {counts[cls_id]:>5d} instances")


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    args = parse_args()
    rng = random.Random(args.seed)

    parts = args.ratio.split(":")
    r_train, r_val, r_test = int(parts[0]), int(parts[1]), int(parts[2])
    n_train = args.train
    n_val = round(n_train * r_val / r_train)
    n_test = round(n_train * r_test / r_train)
    n_total = n_train + n_val + n_test

    class_names = load_class_names()

    print("=" * 65)
    print("  Dataset Resizer — Visual Diversity + Stratified Sampling")
    print("=" * 65)
    print(f"  Target : {n_train} train / {n_val} val / {n_test} test  ({n_total} total)")
    print(f"  Ratio  : {r_train}:{r_val}:{r_test}")
    print(f"  Seed   : {args.seed}")
    print(f"  Output : {args.output}")
    print()

    # Step 1: Collect
    print("[1/6] Collecting images from train/ + val/ + test/ ...")
    pool = collect_all_images()
    print(f"       Found {len(pool)} images with labels.")

    # Step 2: Extract visual features
    t0 = time.time()
    print("\n[2/6] Extracting visual features (OpenCV) ...")
    stems_ordered = sorted(pool.keys())
    features = extract_all_features(pool, stems_ordered, use_cache=not args.no_cache)
    elapsed = time.time() - t0
    print(f"       Feature extraction took {elapsed:.1f}s  "
          f"({len(features)} images, 894-d vectors)")

    # Step 3: Count class instances
    print("\n[3/6] Counting class instances ...")
    class_counts = compute_class_instance_counts(pool)
    for cls_id in sorted(class_counts):
        name = class_names[cls_id] if cls_id < len(class_names) else f"class_{cls_id}"
        print(f"       {name:>15s}: {class_counts[cls_id]:>6d}")

    # Step 4: Assign to rarest class → diversity sample via K-Means
    print(f"\n[4/6] Diversity-aware sampling ({n_total} images via K-Means) ...")
    buckets = assign_to_rarest_class(pool, class_counts)
    print("       Images per rarest-class bucket:")
    for cls_id in sorted(buckets):
        name = class_names[cls_id] if cls_id < len(class_names) else f"class_{cls_id}"
        print(f"         {name:>15s}: {len(buckets[cls_id]):>5d}")

    selected = diversity_sample(buckets, features, n_total, rng)
    print(f"       Selected {len(selected)} visually-diverse images.")

    # Step 5: Split
    print(f"\n[5/6] Splitting into {n_train} / {n_val} / {n_test} ...")
    train_stems, val_stems, test_stems = split_selected(
        selected, pool, features, n_train, n_val, n_test, rng
    )
    print(f"       Train: {len(train_stems)}  Val: {len(val_stems)}  Test: {len(test_stems)}")

    print_class_distribution(train_stems, pool, class_names, "TRAIN")
    print_class_distribution(val_stems, pool, class_names, "VAL")
    print_class_distribution(test_stems, pool, class_names, "TEST")

    if args.dry_run:
        print("\n[DRY RUN] No files copied.")
        return

    # Step 6: Copy
    output = args.output
    if output.exists():
        print(f"\n  Output dir already exists — removing: {output}")
        shutil.rmtree(output)

    print(f"\n[6/6] Copying files to {output} ...")
    copy_files(train_stems, pool, output / "train")
    copy_files(val_stems, pool, output / "val")
    copy_files(test_stems, pool, output / "test")
    write_data_yaml(output, class_names)

    print("\n  Done! data.yaml written to:")
    print(f"    {output / 'data.yaml'}")
    print("=" * 65)


if __name__ == "__main__":
    main()
