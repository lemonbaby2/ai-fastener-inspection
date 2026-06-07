"""
================================================================================
  build_reduced_v2.py  —  Day 3 of leakage analysis
================================================================================
  Group-aware rebuild of the reduced 1,429-image dataset.

  v1 (the central->train / outlier->test scheme used in the published v3
  thesis) is rejected by the supervisor because it deliberately shifts the
  test distribution, conflating "harder" with "different distribution".

  v2 protocol (per supervisor's 1 June 2026 feedback, Section 4.1):
    1. Sample ~1,429 distinct groups (one image per group = no leakage)
    2. Per-image selection within group: pick the medoid in the cached
       894-d feature space (= most representative diverse view, not biased
       toward central or outlier)
    3. Determine each group's dominant bracket class from labels
    4. Use sklearn StratifiedGroupKFold to assign groups to train/val/test
       (70/20/10) while preserving per-class proportions
    5. Verify per-class instance counts are reasonable in test split

  Outputs:
      reduced_dataset_v2/
          train/images/*.jpg    ~1,000 images
          train/labels/*.txt
          val/images/*.jpg      ~286 images
          val/labels/*.txt
          test/images/*.jpg     ~143 images
          test/labels/*.txt
          data.yaml             Ultralytics config
      leakage_analysis/reduced_v2_summary.txt  Per-split / per-class stats

  Usage:
      python leakage_analysis/build_reduced_v2.py
================================================================================
"""

from __future__ import annotations

import csv
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "FUll dataset" / "Dataset"
LA_DIR = Path(__file__).resolve().parent

GROUPS_CSV = LA_DIR / "groups.csv"
FEATURE_CACHE = ROOT / "_feature_cache.npy"
FEATURE_STEMS = ROOT / "_feature_stems.txt"
OUT_ROOT = ROOT / "reduced_dataset_v2"
OUT_DATA_YAML = OUT_ROOT / "data.yaml"
SUMMARY = LA_DIR / "reduced_v2_summary.txt"

CLASS_NAMES = [
    "2L", "8L", "8R", "Small", "XL", "XR", "XL2", "XR2",
    "Nut", "Small nut", "Big nut", "Inverted nut",
]
BRACKET_CIDS = list(range(8))         # 0-7 brackets
FASTENER_CIDS = list(range(8, 12))    # 8-11 fastener states

TARGET_TOTAL = 1429
TRAIN_FRAC, VAL_FRAC, TEST_FRAC = 0.70, 0.20, 0.10
SEED = 42


def find_label_source(stem: str, split: str) -> Path | None:
    for src in (DATA_ROOT / split / "labels" / f"{stem}.txt",):
        if src.exists():
            return src
    return None


def find_image_source(stem: str, split: str) -> Path | None:
    src = DATA_ROOT / split / "images" / f"{stem}.jpg"
    return src if src.exists() else None


def main() -> int:
    try:
        from sklearn.model_selection import StratifiedGroupKFold, GroupShuffleSplit
    except ImportError:
        sys.exit("ERROR: scikit-learn missing. pip install scikit-learn")

    if not GROUPS_CSV.exists():
        sys.exit("ERROR: groups.csv missing. Run parse_groups.py first.")

    # 1. Load groups.csv
    print("Loading groups.csv ...")
    rows = list(csv.DictReader(GROUPS_CSV.open(encoding="utf-8")))
    stem_to_row = {r["stem"]: r for r in rows}
    group_to_stems: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        group_to_stems[r["group_id"]].append(r["stem"])
    print(f"  rows: {len(rows)}, groups: {len(group_to_stems)}")

    # 2. For each group, gather classes seen in labels
    print("Reading labels to determine dominant class per group ...")
    group_classes: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        lbl = find_label_source(r["stem"], r["split"])
        if lbl is None:
            continue
        for line in lbl.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                cid = int(line.split()[0])
            except ValueError:
                continue
            group_classes[r["group_id"]][cid] += 1

    def dominant_bracket(classes: Counter) -> int | None:
        candidates = {c: n for c, n in classes.items() if c in BRACKET_CIDS}
        if not candidates:
            return None
        return max(candidates, key=candidates.get)

    # Drop groups with no labels or no bracket present (rare edge case)
    candidate_groups: list[str] = []
    candidate_dom: list[int] = []
    for g, classes in group_classes.items():
        d = dominant_bracket(classes)
        if d is not None:
            candidate_groups.append(g)
            candidate_dom.append(d)
    print(f"  groups with labelled bracket class: {len(candidate_groups)}")

    # 3. Subsample to ~TARGET_TOTAL groups while preserving class proportions
    rng = np.random.default_rng(SEED)
    by_class: dict[int, list[str]] = defaultdict(list)
    for g, d in zip(candidate_groups, candidate_dom):
        by_class[d].append(g)
    total_avail = sum(len(v) for v in by_class.values())
    quotas = {
        d: max(1, int(round(TARGET_TOTAL * len(v) / total_avail)))
        for d, v in by_class.items()
    }
    sampled_groups: list[str] = []
    for d, gs in by_class.items():
        n = min(quotas[d], len(gs))
        idx = rng.choice(len(gs), size=n, replace=False)
        sampled_groups.extend([gs[i] for i in idx])
    # Build aligned dominant-class list for the sampled groups
    g_to_dom = dict(zip(candidate_groups, candidate_dom))
    sampled_dom = [g_to_dom[g] for g in sampled_groups]
    print(f"  sampled groups: {len(sampled_groups)} (target {TARGET_TOTAL})")

    # 4. Stratified group-aware split: peel test (10%), then val (~22.2% of remainder = 20% of total)
    print("Splitting groups ...")
    sgk = StratifiedGroupKFold(n_splits=10, shuffle=True, random_state=SEED)
    sampled_idx = np.arange(len(sampled_groups))
    sampled_groups_arr = np.array(sampled_groups)
    sampled_dom_arr = np.array(sampled_dom)
    # Take fold 0 as test
    train_val_idx, test_idx = next(sgk.split(sampled_idx, sampled_dom_arr, sampled_groups_arr))
    # Now peel val from train_val
    tv_doms = sampled_dom_arr[train_val_idx]
    tv_groups = sampled_groups_arr[train_val_idx]
    val_target_within_tv = VAL_FRAC / (TRAIN_FRAC + VAL_FRAC)  # 20/90 = 0.222
    gss = GroupShuffleSplit(n_splits=1, test_size=val_target_within_tv, random_state=SEED)
    train_rel, val_rel = next(gss.split(np.arange(len(tv_groups)), groups=tv_groups))
    train_groups = set(tv_groups[train_rel].tolist())
    val_groups = set(tv_groups[val_rel].tolist())
    test_groups = set(sampled_groups_arr[test_idx].tolist())
    print(f"  train groups: {len(train_groups)}")
    print(f"  val   groups: {len(val_groups)}")
    print(f"  test  groups: {len(test_groups)}")

    # 5. Per group, pick the medoid in 894-d feature space among that group's images
    print("Selecting one medoid image per group ...")
    features = np.load(FEATURE_CACHE)
    stems = [l.strip() for l in FEATURE_STEMS.read_text().splitlines() if l.strip()]
    stem_to_idx = {s: i for i, s in enumerate(stems)}

    def pick_medoid(stems_in_group: list[str]) -> str:
        if len(stems_in_group) == 1:
            return stems_in_group[0]
        idxs = [stem_to_idx[s] for s in stems_in_group if s in stem_to_idx]
        if not idxs:
            return stems_in_group[0]
        X = features[idxs].astype(np.float32)
        Xn = X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-12)
        # Medoid = point closest to centroid
        centroid = Xn.mean(axis=0, keepdims=True)
        centroid /= np.linalg.norm(centroid) + 1e-12
        dists = 1.0 - (Xn @ centroid.T).ravel()
        return [stems_in_group[i] for i in range(len(stems_in_group)) if stems_in_group[i] in stem_to_idx][int(dists.argmin())]

    chosen: dict[str, list[tuple[str, str]]] = {"train": [], "val": [], "test": []}
    for g, target_set, target_split in (
        (None, train_groups, "train"),
        (None, val_groups, "val"),
        (None, test_groups, "test"),
    ):
        for grp in target_set:
            stem = pick_medoid(group_to_stems[grp])
            src_split = stem_to_row[stem]["split"]
            chosen[target_split].append((stem, src_split))
    for split, lst in chosen.items():
        print(f"  {split}: {len(lst)} representative images")

    # 6. Materialise reduced_dataset_v2/
    if OUT_ROOT.exists():
        print(f"removing existing {OUT_ROOT}")
        shutil.rmtree(OUT_ROOT)
    for split in ("train", "val", "test"):
        (OUT_ROOT / split / "images").mkdir(parents=True)
        (OUT_ROOT / split / "labels").mkdir(parents=True)

    per_split_class_inst: dict[str, Counter[int]] = {s: Counter() for s in chosen}
    per_split_class_img: dict[str, Counter[int]] = {s: Counter() for s in chosen}
    for split, items in chosen.items():
        for stem, src_split in items:
            src_img = find_image_source(stem, src_split)
            src_lbl = find_label_source(stem, src_split)
            if src_img is None:
                continue
            shutil.copy2(src_img, OUT_ROOT / split / "images" / f"{stem}.jpg")
            seen = set()
            if src_lbl is not None:
                shutil.copy2(src_lbl, OUT_ROOT / split / "labels" / f"{stem}.txt")
                for line in src_lbl.read_text().splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        cid = int(line.split()[0])
                    except ValueError:
                        continue
                    per_split_class_inst[split][cid] += 1
                    seen.add(cid)
            for cid in seen:
                per_split_class_img[split][cid] += 1

    # 7. data.yaml
    yaml_text = f"""# Auto-generated by leakage_analysis/build_reduced_v2.py on {{date}}.
# Group-aware rebuild of the reduced fastener dataset per supervisor's
# 1 June 2026 feedback (StratifiedGroupKFold + GroupShuffleSplit on `exp_ID`
# group key, then 894-d feature-medoid selection within each group).
path: {OUT_ROOT.resolve().as_posix()}
train: train/images
val:   val/images
test:  test/images

nc: 12
names:
""" + "\n".join(f"  - {n}" for n in CLASS_NAMES) + "\n"
    OUT_DATA_YAML.write_text(yaml_text.replace("{date}", "build_reduced_v2.py run"), encoding="utf-8")

    # 8. Summary file + console print
    with SUMMARY.open("w", encoding="utf-8") as f:
        f.write("REDUCED DATASET v2 — Group-aware rebuild\n")
        f.write("=" * 64 + "\n\n")
        f.write(f"Source full dataset: {DATA_ROOT}\n")
        f.write(f"Output: {OUT_ROOT}\n\n")
        f.write(f"Target total images: {TARGET_TOTAL}\n")
        f.write(f"Per-split target: train {TRAIN_FRAC*100:.0f}%, val {VAL_FRAC*100:.0f}%, test {TEST_FRAC*100:.0f}%\n\n")
        f.write(f"Actual counts:\n")
        for s in ("train", "val", "test"):
            f.write(f"  {s:>5}: {len(chosen[s]):>4}\n")
        f.write("\n")
        f.write("Per-class instance counts (instances / images):\n")
        f.write(f"  {'class':<14} {'train':>14} {'val':>14} {'test':>14}\n")
        for cid, name in enumerate(CLASS_NAMES):
            row = f"  {name:<14}"
            for s in ("train", "val", "test"):
                row += f"  {per_split_class_inst[s][cid]:>5}/{per_split_class_img[s][cid]:<5}  "
            f.write(row + "\n")

    print()
    print(f"wrote {OUT_DATA_YAML}")
    print(f"wrote {SUMMARY}")
    print(f"materialised {OUT_ROOT}")
    print()
    print("Per-class instance counts:")
    print(f"  {'class':<14} {'train':>10} {'val':>8} {'test':>8}")
    for cid, name in enumerate(CLASS_NAMES):
        flag = "  ⚠️" if per_split_class_img["test"][cid] < 5 else ""
        print(f"  {name:<14} {per_split_class_inst['train'][cid]:>10} "
              f"{per_split_class_inst['val'][cid]:>8} {per_split_class_inst['test'][cid]:>8}{flag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
