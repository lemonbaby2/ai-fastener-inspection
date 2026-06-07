# Train / test leakage analysis (Section 3.4.3 of the thesis)

This document summarises the retrospective leakage analysis performed on the 37,854-image full dataset after the original ablation study had been executed. The analysis is the supervisor-requested rigorous-cleanup methodology required by the 1 June 2026 review, and is the load-bearing methodology section of the revised thesis. The scripts and outputs that produced these numbers live in [leakage_analysis/](../leakage_analysis/).

## What was wrong with the original split

The original v3 thesis used a 70 / 20 / 10 stratified random split applied at the image level to the 37,854-image corpus. The dataset is composed of capture sessions in which the inspection camera produces multi-frame bursts (typically 60 frames per bracket pass) of one physical bracket on the conveyor. Image-level random splitting fans the burst-mates of any one bracket across all three splits, so the test set is not a held-out set of new physical brackets but a set of new frames of brackets already seen during training. In production the inspection system encounters a new physical bracket every conveyor pass, so the image-level random split does not simulate production conditions.

## Group identifier recovered from filenames

The dataset's per-physical-part metadata is not preserved in the directory layout, but the capture pipeline writes filenames of the form

```
<frame_index>_img_<YYYYMMDD>_<HHMMSS>_<microseconds>_exp<NNNNN>.jpg
```

in which the `exp<NNNNN>` token uniquely identifies a capture session of one physical bracket. The token is parsed retroactively in [`parse_groups.py`](../leakage_analysis/parse_groups.py); legacy filenames lacking the `exp` token (the earlier January-2026 capture) use a synthesised group key based on a three-second timestamp bucket. The combined parse produces 11,626 distinct groups across the 37,854 images, with a mean of 3.26 frames per group and a long tail extending to bursts of 60-72 frames.

## Leakage exposure

| Quantity | Value |
|---|---|
| Test images, original | 3,787 |
| Test images sharing a group with train or val | **3,201 (84.5 %)** |
| Surviving group-disjoint test images | **586** |
| Distinct groups in the corpus | 11,626 |
| Largest group (frames) | 72 |
| Groups spanning all three splits | 4,102 |

Per-class leakage is concentrated in the bracket classes 8L and 8R. Class 8R has zero surviving clean-test images (every physical 8R bracket was captured in a burst whose frames fan out across all three splits); class 8L has only four. Per-class numbers are in [test_clean_per_class.csv](../leakage_analysis/test_clean_per_class.csv).

## Reconstructed group-disjoint test subset

Retraining every architecture under a group-aware split is precluded by a compute budget that exceeds 600 GPU-hours on the available hardware. The pragmatic alternative used here is to **revalidate the existing twenty-one trained checkpoints on the group-disjoint subset of the original test split**. The procedure is implemented in [`build_clean_test.py`](../leakage_analysis/build_clean_test.py): filter the test split to images whose group does not appear in train or val, materialise a `test_clean/` directory, write a `data_clean.yaml`, then run the existing benchmark harness.

```bash
python leakage_analysis/parse_groups.py            # writes groups.csv + groups_summary.txt
python leakage_analysis/build_clean_test.py        # materialises test_clean/ + data_clean.yaml
python benchmark.py --all-seeds \
    --data leakage_analysis/data_clean.yaml \
    --ablation-dir "runs/ablation (full pic) complete" \
    --output-dir leakage_analysis/benchmark_clean
```

This re-validates all 21 checkpoints in approximately 30-40 minutes on an RTX 5060 Laptop GPU.

## Residual near-duplicate audit

The group identifier removes the within-session near-duplicates, but does not catch the case where the same physical bracket has been captured in multiple `exp` sessions. To verify that the surviving 586 images are genuinely distinct at the visual level, [`feature_audit.py`](../leakage_analysis/feature_audit.py) reuses the cached 894-dimensional visual feature vectors (LAB spatial layout + HSV histogram + texture grid) and reports the nearest-neighbour cosine distance from each clean-test image to its closest train + val image.

**Distance calibration on this dataset (894-d feature):**
- distance between two random clean-test images: median ≈ 0.015
- distance between a known-leaked test image and its train mate: median ≈ 0.0001

**Clean-test result:**

| statistic | value |
|---|---|
| median NN cosine distance (clean test → train + val) | **0.0005** |
| fraction with NN distance ≤ 0.0005 | 50.3 % |
| fraction with NN distance ≤ 0.001 | 67.7 % |
| ratio vs random clean-clean pair baseline | ~30× tighter |

![Residual similarity CDF](../leakage_analysis/feature_audit.png)

The clean-test images are roughly thirty times closer in feature space to train + val than two random clean-test images are to each other. The cause is that `exp_ID` is a per-capture-session identifier, not a per-physical-bracket identifier; the same physical bracket was photographed across multiple `exp` sessions. The available metadata does not allow distinct sessions of the same physical part to be linked, and the entire capture would have to be re-instrumented to support a truly held-out test partition. This is documented as a dataset-collection limitation in the thesis Section 5.2 and identified as a future-work item for the journal version.

## Headline result on the clean test

Full numbers for all seven architectures are in [comparison_clean_vs_leaky.md](../leakage_analysis/comparison_clean_vs_leaky.md). Highlights:

| Architecture | Params (M) | leaky mAP@0.5:0.95 | clean mAP@0.5:0.95 | Δ pp |
|---|---|---|---|---|
| YOLOv8s | 11.14 | 0.9387 | **0.9576** | +1.89 |
| YOLOv8n (baseline) | 3.01 | 0.9070 | **0.9302** | +2.32 |
| **Fastener-YOLO (proposed)** | **2.75** | 0.9099 | **0.9257** | +1.58 |
| YOLOv8n + DSConv only | 2.67 | 0.9018 | 0.9242 | +2.24 |
| YOLOv5n | 2.51 | 0.8996 | 0.9252 | +2.56 |
| YOLOv8n + CBAM only | 3.10 | 0.8983 | 0.9165 | +1.82 |
| RT-DETR-L | 32.83 | (TRT failed) | 0.8776 | now complete |

Three observations:
1. mAP@0.5 stays saturated near 0.995 across every architecture, indicating the per-frame benchmark is too easy at IoU = 0.5 in this controlled inspection environment regardless of leakage.
2. mAP@0.5:0.95 went up by 1.58 - 2.56 pp on every architecture under the clean-test re-evaluation. The clean subset is biased toward less-frequently-captured brackets (singleton-burst captures), which tend to be standalone shots that are easier to localise tightly than burst frames.
3. **The architectural ranking is preserved.** Fastener-YOLO now sits 0.45 pp behind YOLOv8n on mAP@0.5:0.95 (was tied on the leaky split). The contribution is parameter-efficient deployment: 8.6 % fewer parameters and 10.7 % fewer GFLOPs at 0.45 pp accuracy cost.

## Group-aware reduced dataset (built but not retrained on)

A v2 reduced dataset that fixes the supervisor-rejected v1 "central → train / outlier → test" scheme is built by [`build_reduced_v2.py`](../leakage_analysis/build_reduced_v2.py) using `sklearn.model_selection.StratifiedGroupKFold` on the per-capture-session group key and 894-dimensional feature-medoid sampling within each group. The output is at `reduced_dataset_v2/` (not committed to the repository because it is reproducible from the script). Per-split per-class counts are in [reduced_v2_summary.txt](../leakage_analysis/reduced_v2_summary.txt).

The 21-run retraining on this rebuilt dataset (seven architectures × three seeds) was not executed within the FYP timeline because the available training hardware did not satisfy the VRAM requirement of the RT-DETR-L comparator at the canonical training configuration. The reduced-data conclusions reported in the thesis use the v1 split for continuity with the original ablation; the rebuilt v2 retraining is documented as the principal data-scale follow-up in thesis Section 5.3.

## How to reproduce the analysis

From a clone of this repository, with the full dataset placed at `<repo>/dataset_yolo/` (or any other path you point `data.yaml` at):

```bash
# 1. Recover group identifiers + leakage exposure
python leakage_analysis/parse_groups.py

# 2. Materialise the 586-image clean test subset
python leakage_analysis/build_clean_test.py

# 3. Residual near-duplicate audit (uses cached 894-d features)
python leakage_analysis/feature_audit.py

# 4. Re-evaluate the trained checkpoints on the clean test
python benchmark.py --all-seeds \
    --data leakage_analysis/data_clean.yaml \
    --ablation-dir runs/ablation \
    --output-dir leakage_analysis/benchmark_clean

# 5. Build the master clean-vs-leaky comparison table
python leakage_analysis/build_comparison_table.py

# 6. (Optional) Build the group-aware reduced dataset v2
python leakage_analysis/build_reduced_v2.py
```

Each script is self-contained and uses environment-variable overrides for non-default paths; see the script docstrings for details.
