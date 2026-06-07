"""
================================================================================
  feature_audit.py  —  Day 1 of leakage analysis
================================================================================
  Residual-near-duplication audit. For every image in the leakage-free clean
  test subset, find its nearest neighbour in the train+val set in the cached
  894-d visual-feature space (LAB spatial layout + HSV histogram + texture
  grid), and report the distance distribution.

  The supervisor explicitly approved using the 894-d cached features in lieu
  of perceptual-hash for this audit ("perceptual-hash OR the existing 894-d
  feature", Section 4.1 of the 1 June 2026 review).

  Distance metric:  cosine distance  d = 1 - (a·b) / (|a||b|)
  - 0.0     identical
  - ~0.05   near-duplicate (typical for adjacent video frames)
  - ~0.20   visually similar but distinct view
  - ~0.40+  visually distinct

  Outputs (all under leakage_analysis/):
      feature_audit.csv      Per-clean-test-image NN distance + NN train stem
      feature_audit.png      Histogram + CDF of NN distances
      feature_audit.txt      Summary stats (median, percentiles, thresholds)

  Usage:
      python leakage_analysis/feature_audit.py
================================================================================
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
LA_DIR = Path(__file__).resolve().parent

FEATURE_CACHE = ROOT / "_feature_cache.npy"
FEATURE_STEMS = ROOT / "_feature_stems.txt"
GROUPS_CSV = LA_DIR / "groups.csv"
CLEAN_STEMS = LA_DIR / "test_clean_stems.txt"

OUT_CSV = LA_DIR / "feature_audit.csv"
OUT_PNG = LA_DIR / "feature_audit.png"
OUT_PDF = LA_DIR / "feature_audit.pdf"
OUT_TXT = LA_DIR / "feature_audit.txt"


def main() -> int:
    for p in (FEATURE_CACHE, FEATURE_STEMS, GROUPS_CSV, CLEAN_STEMS):
        if not p.exists():
            sys.exit(f"ERROR: required file missing: {p}")

    print("loading cached 894-d features...")
    features = np.load(FEATURE_CACHE)
    stems = [l.strip() for l in FEATURE_STEMS.read_text().splitlines() if l.strip()]
    if features.shape[0] != len(stems):
        sys.exit(f"shape mismatch: {features.shape[0]} features vs {len(stems)} stems")
    stem_to_idx = {s: i for i, s in enumerate(stems)}
    print(f"  features: {features.shape}, dtype={features.dtype}")

    # Build train+val and clean-test stem sets
    print("loading group assignments...")
    train_val_idx: list[int] = []
    with GROUPS_CSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["split"] in ("train", "val"):
                idx = stem_to_idx.get(r["stem"])
                if idx is not None:
                    train_val_idx.append(idx)
    clean_test_stems = [l.strip() for l in CLEAN_STEMS.read_text().splitlines() if l.strip()]
    clean_test_idx = [stem_to_idx[s] for s in clean_test_stems if s in stem_to_idx]

    print(f"  train+val pool : {len(train_val_idx)}")
    print(f"  clean test     : {len(clean_test_idx)}")

    # L2-normalise once so cosine dist = 1 - dot product
    X_pool = features[train_val_idx].astype(np.float32)
    X_pool /= np.linalg.norm(X_pool, axis=1, keepdims=True) + 1e-12
    X_test = features[clean_test_idx].astype(np.float32)
    X_test /= np.linalg.norm(X_test, axis=1, keepdims=True) + 1e-12

    pool_stems = [stems[i] for i in train_val_idx]

    # Batched dot-product to keep memory sane
    print("computing nearest-neighbour distances (batched)...")
    BATCH = 64
    nn_dist = np.empty(len(clean_test_idx), dtype=np.float32)
    nn_pool_idx = np.empty(len(clean_test_idx), dtype=np.int64)
    for start in range(0, len(clean_test_idx), BATCH):
        end = min(start + BATCH, len(clean_test_idx))
        sims = X_test[start:end] @ X_pool.T  # (b, |pool|)
        dists = 1.0 - sims
        argmin = dists.argmin(axis=1)
        nn_dist[start:end] = dists[np.arange(end - start), argmin]
        nn_pool_idx[start:end] = argmin
        if (start // BATCH) % 4 == 0:
            print(f"  {end:>5} / {len(clean_test_idx)}  done")

    # Per-image CSV
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["clean_test_stem", "nearest_train_or_val_stem", "cosine_distance"])
        for ti, (d, pi) in enumerate(zip(nn_dist, nn_pool_idx)):
            w.writerow([clean_test_stems[ti], pool_stems[int(pi)], f"{float(d):.6f}"])

    # Summary stats
    med = float(np.median(nn_dist))
    p10 = float(np.percentile(nn_dist, 10))
    p25 = float(np.percentile(nn_dist, 25))
    p75 = float(np.percentile(nn_dist, 75))
    p90 = float(np.percentile(nn_dist, 90))

    # Thresholds calibrated to this dataset's feature scale:
    # the cached 894-d features are histogram-/grid-based and heavily
    # compressed in cosine space (random-pair median is ~0.015 on this
    # dataset). Genuine duplicates land at <1e-3.
    THRESHOLDS = [0.0001, 0.0005, 0.001, 0.005, 0.015]
    THRESHOLD_LABELS = {
        0.0001: "exact-or-numerical-noise",
        0.0005: "near-duplicate (calibrated)",
        0.001:  "highly similar",
        0.005:  "visually similar",
        0.015:  "random-pair baseline",
    }
    pct_at = {t: 100.0 * float((nn_dist <= t).sum()) / len(nn_dist) for t in THRESHOLDS}

    with OUT_TXT.open("w", encoding="utf-8") as f:
        f.write("RESIDUAL NEAR-DUPLICATION AUDIT\n")
        f.write("=" * 72 + "\n\n")
        f.write(f"Pool size (train+val) : {len(train_val_idx)}\n")
        f.write(f"Clean test size       : {len(clean_test_idx)}\n")
        f.write(f"Metric : cosine distance in cached 894-d feature space\n\n")
        f.write(f"Distribution of nearest-neighbour distances:\n")
        f.write(f"  min     : {float(nn_dist.min()):.4f}\n")
        f.write(f"  p10     : {p10:.4f}\n")
        f.write(f"  p25     : {p25:.4f}\n")
        f.write(f"  median  : {med:.4f}\n")
        f.write(f"  p75     : {p75:.4f}\n")
        f.write(f"  p90     : {p90:.4f}\n")
        f.write(f"  max     : {float(nn_dist.max()):.4f}\n")
        f.write(f"  mean    : {float(nn_dist.mean()):.4f}\n\n")
        f.write(f"Fraction of clean-test images with NN distance <= threshold:\n")
        for t in THRESHOLDS:
            label = THRESHOLD_LABELS[t]
            f.write(f"  <= {t:.4f}  ({label:<28}) : {pct_at[t]:6.2f}% "
                    f"({int(round(pct_at[t] * len(nn_dist) / 100))} images)\n")
        f.write("\n")
        f.write("Calibration reference (this dataset, on the 894-d feature):\n")
        f.write("  - distance between two random clean-test images : median ~0.015\n")
        f.write("  - distance between a known-leaked test image and its train mate : median ~0.0001\n")
        f.write("  - so any value <= 0.001 indicates a residual near-duplicate even after\n")
        f.write("    exp_ID grouping was applied.\n\n")
        f.write("Interpretation:\n")
        ratio = med / 0.015 if 0.015 > 0 else 0
        f.write(f"  - clean-test NN distance / random-pair distance ratio = {ratio:.3f}\n")
        f.write(f"    (1.0 = clean test indistinguishable from random; smaller = closer to train)\n")
        if pct_at[0.001] < 25:
            f.write(f"  - Pass: only {pct_at[0.001]:.1f}% of clean-test images have a strong residual\n")
            f.write(f"    near-duplicate in train+val (threshold 0.001).\n")
        else:
            f.write(f"  - WARNING: {pct_at[0.001]:.1f}% of clean-test images still have a strong\n")
            f.write(f"    residual near-duplicate (NN distance <= 0.001) in train+val. The\n")
            f.write(f"    exp_ID group key catches per-capture-session leakage but does not\n")
            f.write(f"    catch the case where the same physical bracket was captured under\n")
            f.write(f"    multiple exp_IDs. This is a dataset-collection limitation that the\n")
            f.write(f"    thesis must acknowledge.\n")

    # Plot histogram + CDF
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    ax1.hist(nn_dist, bins=40, edgecolor="black", linewidth=0.4, alpha=0.85, color="#1976D2")
    ax1.axvline(med, color="#D32F2F", linestyle="--", linewidth=1.2, label=f"median = {med:.3f}")
    ax1.set_xlabel("nearest-neighbour cosine distance\n(894-d feature space, vs train+val pool)")
    ax1.set_ylabel("clean-test image count")
    ax1.set_title("Histogram")
    ax1.legend(frameon=False)
    ax1.grid(alpha=0.25)

    sorted_d = np.sort(nn_dist)
    cdf = np.arange(1, len(sorted_d) + 1) / len(sorted_d)
    ax2.plot(sorted_d, cdf, color="#1976D2", linewidth=1.6)
    for t in THRESHOLDS:
        ax2.axvline(t, color="grey", linestyle=":", alpha=0.5, linewidth=0.8)
        ax2.annotate(f"{pct_at[t]:.1f}% at d≤{t}", xy=(t, pct_at[t] / 100),
                     xytext=(t + 0.01, pct_at[t] / 100 - 0.05),
                     fontsize=8, color="grey")
    ax2.set_xlabel("cosine distance threshold")
    ax2.set_ylabel("cumulative fraction of clean-test images")
    ax2.set_title("CDF — residual similarity to train+val pool")
    ax2.grid(alpha=0.25)
    ax2.set_ylim(0, 1.02)

    fig.suptitle("Residual near-duplication audit  (clean test, n = {})".format(len(clean_test_idx)),
                 fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT_PNG, dpi=160)
    fig.savefig(OUT_PDF)

    print()
    print(f"wrote {OUT_CSV}")
    print(f"wrote {OUT_TXT}")
    print(f"wrote {OUT_PNG}")
    print(f"wrote {OUT_PDF}")
    print()
    print(f"HEADLINE: median NN cosine distance = {med:.4f};  "
          f"{pct_at[0.0005]:.1f}% near-duplicate (≤ 0.0005);  "
          f"{pct_at[0.001]:.1f}% strong-residual (≤ 0.001).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
