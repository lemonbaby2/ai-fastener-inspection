"""
================================================================================
  parse_groups.py  —  Day 1 of leakage analysis
================================================================================
  Walks the canonical full-dataset split, extracts the `exp_ID` token from
  every filename (the physical-bracket / capture-session group key), and
  writes one row per image to `groups.csv`.

  Filename schema (observed in this dataset):
      <frame_idx>_img_<YYYYMMDD>_<HHMMSS>_<microseconds>_exp<NNNNN>.jpg
                                                          ^^^^^^^^^^
                                                          group key
  Some legacy files lack the frame index but keep the `exp<N>` suffix; the
  regex below tolerates both. Any filename without a matching `exp<N>` falls
  back to a synthetic group keyed by `floor(seconds_since_midnight / 3)` so
  consecutive bursts captured during the same 3-second window are grouped.

  Outputs (all under leakage_analysis/):
      groups.csv               One row per image: stem, split, exp_id, group_id
      groups_summary.txt       Human-readable counts + leakage tally

  Usage:
      python leakage_analysis/parse_groups.py
================================================================================
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

DATA_ROOT = Path(__file__).resolve().parent.parent / "FUll dataset" / "Dataset"
OUT_DIR = Path(__file__).resolve().parent
OUT_DIR.mkdir(exist_ok=True)

SPLITS = ("train", "val", "test")

# Primary group key: exp<digits> token. Matches even when other underscores are present.
RE_EXP = re.compile(r"exp(\d+)", re.IGNORECASE)
# Fallback timestamp parse (covers the legacy ~7,481 frames without exp tokens):
#   img_YYYYMMDD_HHMMSS_microseconds[...]
RE_TS = re.compile(r"_(\d{8})_(\d{6})_(\d{1,7})")


def parse_group(stem: str) -> tuple[str, str]:
    """Return (exp_id_or_empty, group_id). group_id never empty.

    For files with an `exp<N>` token: group_id = f"exp{N}".
    Otherwise: group_id = f"ts_<YYYYMMDD>_<bucket>", where bucket is the
    3-second window index of the capture timestamp (so consecutive frames of
    one bracket land together).
    """
    m = RE_EXP.search(stem)
    if m:
        gid = f"exp{m.group(1)}"
        return m.group(1), gid

    m = RE_TS.search(stem)
    if m:
        ymd, hms, _us = m.group(1), m.group(2), m.group(3)
        h, mn, s = int(hms[:2]), int(hms[2:4]), int(hms[4:6])
        secs = h * 3600 + mn * 60 + s
        bucket = secs // 3
        return "", f"ts_{ymd}_{bucket:05d}"

    # Last resort: stem itself, each file its own group.
    return "", f"orphan_{stem}"


def main() -> int:
    if not DATA_ROOT.exists():
        sys.exit(f"ERROR: dataset root not found at {DATA_ROOT}")

    rows = []
    split_counts: dict[str, int] = {}
    group_to_splits: dict[str, set[str]] = defaultdict(set)
    group_sizes: Counter[str] = Counter()

    for split in SPLITS:
        img_dir = DATA_ROOT / split / "images"
        if not img_dir.is_dir():
            sys.exit(f"ERROR: {img_dir} missing")
        imgs = sorted(img_dir.glob("*.jpg"))
        split_counts[split] = len(imgs)
        for p in imgs:
            stem = p.stem
            exp_id, gid = parse_group(stem)
            rows.append({"stem": stem, "split": split, "exp_id": exp_id, "group_id": gid})
            group_to_splits[gid].add(split)
            group_sizes[gid] += 1

    # Write per-image CSV
    csv_path = OUT_DIR / "groups.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["stem", "split", "exp_id", "group_id"])
        w.writeheader()
        w.writerows(rows)

    # Compute leakage signatures
    total_groups = len(group_to_splits)
    multi_split_groups = {g: s for g, s in group_to_splits.items() if len(s) > 1}
    leaked_test_train = sum(
        1 for g, s in group_to_splits.items() if "test" in s and "train" in s
    )
    leaked_test_val = sum(
        1 for g, s in group_to_splits.items() if "test" in s and "val" in s
    )
    leaked_val_train = sum(
        1 for g, s in group_to_splits.items() if "val" in s and "train" in s
    )

    # How many test rows belong to a group also present in train or val?
    test_rows = [r for r in rows if r["split"] == "test"]
    test_leaked = sum(
        1
        for r in test_rows
        if "train" in group_to_splits[r["group_id"]] or "val" in group_to_splits[r["group_id"]]
    )

    # Group-size distribution
    size_counter: Counter[int] = Counter(group_sizes.values())
    large_groups = sorted(group_sizes.items(), key=lambda kv: -kv[1])[:10]

    # Write summary
    summary = OUT_DIR / "groups_summary.txt"
    with summary.open("w", encoding="utf-8") as f:
        f.write("LEAKAGE ANALYSIS — Group Parsing Summary\n")
        f.write("=" * 72 + "\n\n")
        f.write(f"Dataset root: {DATA_ROOT}\n\n")

        f.write("Per-split image counts:\n")
        for s in SPLITS:
            f.write(f"  {s:>5}: {split_counts[s]:>6}\n")
        f.write(f"  TOTAL: {sum(split_counts.values()):>6}\n\n")

        n_exp = sum(1 for r in rows if r["exp_id"])
        n_ts = sum(1 for r in rows if not r["exp_id"] and r["group_id"].startswith("ts_"))
        n_orphan = sum(1 for r in rows if r["group_id"].startswith("orphan_"))
        f.write(f"Group-key origin:\n")
        f.write(f"  exp<N>      tokens : {n_exp:>6}\n")
        f.write(f"  ts_ bucket  (fallback) : {n_ts:>6}\n")
        f.write(f"  orphan      (last resort): {n_orphan:>6}\n\n")

        f.write(f"Distinct groups: {total_groups}\n")
        f.write(f"Mean frames per group: {sum(group_sizes.values()) / total_groups:.2f}\n\n")

        f.write("Top-10 largest groups (potential capture clips):\n")
        for gid, n in large_groups:
            splits_of = ",".join(sorted(group_to_splits[gid]))
            f.write(f"  {gid:>16}  {n:>4} frames  splits=[{splits_of}]\n")
        f.write("\n")

        f.write("LEAKAGE SIGNATURE (groups spanning multiple splits):\n")
        f.write(f"  groups in test AND train         : {leaked_test_train}\n")
        f.write(f"  groups in test AND val           : {leaked_test_val}\n")
        f.write(f"  groups in val  AND train         : {leaked_val_train}\n")
        f.write(f"  groups in any 2+ splits          : {len(multi_split_groups)}\n\n")

        f.write("TEST-SET LEAKAGE EXPOSURE:\n")
        f.write(f"  test images total                  : {len(test_rows)}\n")
        f.write(f"  test images whose group is in train OR val : {test_leaked}\n")
        f.write(f"  pct of test contaminated           : {100.0 * test_leaked / len(test_rows):.2f}%\n")
        f.write(f"  test images surviving as clean test: {len(test_rows) - test_leaked}\n\n")

        f.write("Group-size distribution (count of groups by frame count):\n")
        for size in sorted(size_counter):
            f.write(f"  {size:>4} frames: {size_counter[size]:>5} groups\n")

    print(f"wrote {csv_path}")
    print(f"wrote {summary}")
    print()
    print(f"HEADLINE: {test_leaked}/{len(test_rows)} test images "
          f"({100.0 * test_leaked / len(test_rows):.1f}%) share a group with train/val "
          f"→ {len(test_rows) - test_leaked} clean test images would survive.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
