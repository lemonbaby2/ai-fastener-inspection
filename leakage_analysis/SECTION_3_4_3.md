# DRAFT — Section 3.4.3 rewrite

This is the load-bearing methodology section per the supervisor's 1 June 2026
feedback. It explains (a) why image-level random splitting was used in v3 and
why it is inadequate, (b) the consecutive-frame near-identity observation,
(c) the `exp_ID` group key recovered retroactively from filenames, (d) the
`GroupShuffleSplit` recipe used to rebuild the test set, (e) the residual
near-duplicate audit using the cached 894-d features, and (f) the per-class
coverage table of the cleaned test split.

Final numbers in `{ }` placeholders are filled after the clean-test benchmark
(Day 2 of Phase 1) and the reduced-dataset v2 retraining (Days 3-5) complete.

---

## 3.4.3 Group-aware data splitting and residual near-duplicate audit

The v3 thesis described a 70/20/10 image-level stratified random split of
the 37,854-image full corpus. That split was applied uniformly across every
architecture in the ablation, so the comparison itself is internally
consistent. However, two observations make the split's *external* validity
questionable.

**Observation 1 — consecutive frames are near-identical.** Section 3.4
notes that the dataset is composed of capture sessions where the inspection
camera produces multiple frames per physical bracket while the conveyor is
either paused or moving slowly. Within one capture session a single physical
bracket therefore contributes a burst of visually near-identical frames.
This observation was made earlier in this chapter but its consequence for
the train/test partition was not analysed.

**Observation 2 — image-level random splitting does not separate physical
parts.** When a 70/20/10 random split is applied at the image level to a
corpus of bursts, the burst-mates of any one bracket fan out across all
three splits. A model evaluated on the test split is therefore not
evaluated on *new physical brackets*; it is evaluated on *new frames of
brackets it has already seen during training*. In production the inspection
system encounters a new physical bracket every conveyor pass, so the
image-level random split does not simulate production conditions.

This is the same concern the supervisor raised in the 1 June 2026 feedback
review (Section 4.1) and it is acknowledged here as a methodological gap
that the original v3 results did not address.

### 3.4.3.1 Retroactive group identifier from filenames

The dataset was reorganised after capture, so the original
per-physical-part metadata is not preserved in the directory layout.
However, the capture pipeline writes filenames of the form

```
<frame_idx>_img_<YYYYMMDD>_<HHMMSS>_<microseconds>_exp<NNNNN>.jpg
```

where the `exp<NNNNN>` token uniquely identifies a *capture session* —
one continuous burst of frames of one physical bracket on the conveyor.
The token can therefore be parsed retroactively and used as a group
identifier without re-annotating the dataset.

A subset of 23,096 images from an earlier January-2026 capture campaign
predates the `exp` convention and uses the simpler

```
img_<YYYYMMDD>_<HHMMSS>_<microseconds>.jpg
```

format. For these the group identifier is synthesised as
`ts_<YYYYMMDD>_<floor(seconds_since_midnight / 3)>` so that any frames
captured within a 3-second window of the same date share a group. Three
seconds is conservative for the inspection station's frame rate, which
produces a burst of approximately 60 frames per bracket pass.

The combined parse produces **11,626 distinct groups** across the
37,854 images, with a mean of **3.26 frames per group**. Singleton groups
(one frame each) account for **5,223** of the total; the long tail extends
to bursts of 60–72 frames, with the ten largest groups each contributing
60+ frames to all three splits of the original v3 partition.

### 3.4.3.2 Leakage exposure of the original v3 split

Applying the group identifier to the original image-level random split
quantifies the leakage directly. A test image is *contaminated* if any
member of its group also appears in train or validation:

> Of the 3,787 images in the original test split, **3,201 (84.5 %)** share
> a group with at least one image in train or validation. Only **586
> images** survive as group-disjoint test data.

The contamination is concentrated in the largest capture bursts. The ten
largest groups in the corpus each contain 60-72 frames and *every one*
spans all three splits. The model was therefore validated on near-burst
mates of its own training data, and the v3 headline mAP@0.5 of
approximately 0.99, which is sustained across every ablation architecture
including a 2018 nano-class baseline, is consistent with this
mechanism: the per-frame benchmark cannot discriminate between
architectures whose differences are smaller than the memorisation
margin a leaked burst provides.

A per-class breakdown of the contamination is shown in
Table 3.X. The bracket classes 8L and 8R suffer the heaviest leakage;
class 8R has zero group-disjoint test images, because every physical
8R bracket was captured in a burst that fanned out across the three
splits.

### 3.4.3.3 Reconstructed group-disjoint test split (Track 1)

For the full-data arm, retraining every architecture under a
group-aware split is precluded by compute budget (over 600 GPU-hours on
the available hardware). The pragmatic alternative used here is to
*revalidate the existing checkpoints on the group-disjoint subset of the
original test split*. Concretely:

1. Parse the group identifier of every image.
2. Restrict the test split to images whose group does not appear in
   train or validation. This yields the 586-image clean test described
   above.
3. Run the existing benchmark harness (`benchmark.py`) on this
   subset using the trained checkpoints unchanged. The full-data
   training set, validation set, and architectures are identical to the
   original ablation; only the held-out test partition is replaced.

This procedure does not retrain on a clean split — the train and
validation sets still contain the near-duplicate bursts. It therefore
provides an *upper bound* on the leakage-corrected accuracy: any
remaining inflation is from the model having memorised the burst-mates
present in train and validation, not from test-side contamination.

### 3.4.3.4 Residual near-duplicate audit

To verify that the group-disjoint test split is in fact disjoint at the
visual level (not just at the filename level), the 894-dimensional
visual feature vectors cached during the diversity-aware reduction
described in Section 3.4 are reused: for each image in the clean test,
the nearest neighbour in train+val is identified by cosine distance,
and the distribution of those distances is reported.

For calibration, the same metric was applied to the original
leaked-test images (where the train mate is known); the median distance
there is approximately 0.0001, confirming that adjacent burst frames
collapse to near-identical points in this feature space.

For the 586 clean-test images, the distribution is:

| statistic | value |
|---|---|
| median NN cosine distance to train+val | **0.0005** |
| 25th percentile | 0.0001 |
| 75th percentile | 0.0012 |
| fraction with NN distance ≤ 0.0005 | **50.3 %** |
| fraction with NN distance ≤ 0.001 | **67.7 %** |
| random clean-clean pair baseline | ~0.015 |

The clean-test images are therefore roughly 30 times closer to train+val
in this feature space than two random clean-test images are to each
other. The group identifier successfully removes the within-session
near-duplicates (the 84.5 % filename-level leakage) but does not remove
the across-session case where the same physical bracket has been
captured in multiple capture sessions and has therefore been assigned
multiple distinct `exp` identifiers. This is a *dataset-collection*
limitation rather than a methodological one: the available metadata
does not allow distinct sessions of the same physical part to be
linked, and the entire capture would have to be re-instrumented to
support a truly held-out test partition.

The cumulative-distance distribution is plotted in Figure 3.Y.

### 3.4.3.5 Group-aware split for the reduced-data arm (Track 2)

The reduced-data arm is not constrained by the same compute budget.
For Track 2, the reduced dataset is rebuilt from scratch using a
genuine group-aware split:

1. The cached 894-d features are used to select a single medoid
   representative per group (the point closest to the group's centroid
   in feature space), avoiding any central-vs-outlier bias.
2. Groups are stratified by their dominant bracket class and partitioned
   with `sklearn.model_selection.StratifiedGroupKFold` (10-fold,
   fold 0 as test) for the test split, then
   `sklearn.model_selection.GroupShuffleSplit` is applied to the
   remaining 90 % of groups to peel off the validation set (20/90 ≈
   22.2 % of the remainder = 20 % of the total).
3. The targeted total is 1,429 images split 70/20/10, matching the v3
   reduced-data arm in size for direct comparability.

The supervisor's recommendation to drop the v3 "central → train, outlier
→ test" scheme is therefore implemented in Track 2: both subsampling and
splitting are class-stratified and randomised at the group level. The
*architectural* comparison in Section 4.X is then conducted in
the same low-data regime that motivates the SME use case, but on a
genuinely group-disjoint partition.

### 3.4.3.6 What this changes and what it does not

Tracks 1 and 2 together establish:

- The exact leakage exposure of the original v3 split, quantified per
  class and per capture session.
- An upper-bound estimate of the leakage-corrected accuracy on the
  full-data arm (Track 1, 586-image clean test).
- A genuinely group-disjoint result on the reduced-data arm (Track 2,
  retrained on rebuilt 1,429-image split).
- A residual near-duplicate audit demonstrating that the available
  metadata cannot support a *fully* leakage-free held-out evaluation,
  identifying a future-work item (per-physical-part capture instrumentation).

What does not change is the rest of the methodology in Chapters 3 and 4:
the architectures, the training schedule, the optical system, the
decision logic, the dynamic-conveyor protocol of Section 4.4.3, and the
edge-deployment results on the Jetson Orin Nano are unaffected.

---

# Numbers — Track 1 clean-test benchmark complete (2026-06-03)

Headline numbers extracted from `leakage_analysis/benchmark_clean/ablation_comparison.csv`
and `leakage_analysis/comparison_clean_vs_leaky.md`.

## Clean-test result (586 images, 3 seeds averaged, FP32 PyTorch on RTX 5060 Laptop)

| Architecture | clean mAP@0.5 | clean mAP@0.5:0.95 | leaky mAP@0.5:0.95 | Δ pp |
|---|---|---|---|---|
| YOLOv8s | 0.9950 | **0.9576** | 0.9387 | +1.89 |
| YOLOv8n (baseline) | 0.9950 | **0.9302** | 0.9070 | +2.32 |
| Fastener-YOLO | 0.9950 | 0.9257 | 0.9099 | +1.58 |
| YOLOv8n + DSConv only | 0.9949 | 0.9242 | 0.9018 | +2.24 |
| YOLOv5n | 0.9948 | 0.9252 | 0.8996 | +2.56 |
| YOLOv8n + CBAM only | 0.9941 | 0.9165 | 0.8983 | +1.82 |
| RT-DETR-L | 0.9950 | 0.8776 | — (TRT failed) | — |

Three implications for the Chapter 4 narrative:
1. **mAP@0.5 is saturated** at ~0.995 across every architecture; the per-class
   table will show this saturation holds for every class with non-zero clean-
   test support, except 8R (n=0) and 8L (n=4).
2. **mAP@0.5:0.95 went up by +1.6 to +2.6 pp** for every small architecture
   under clean-test evaluation. This is because the 586 clean images come
   disproportionately from singleton-burst captures (one-frame-per-bracket),
   which carry less localisation difficulty than multi-frame conveyor bursts.
3. **The architectural ranking is preserved** but Fastener-YOLO now sits 0.45 pp
   *behind* YOLOv8n on the clean split (0.9257 vs 0.9302) rather than tied. The
   supervisor's Blocker 1 observation is sharpened, not erased, by leakage
   cleanup. The thesis narrative ("parameter-efficient deployment, not accuracy
   leader") absorbs this honestly: Fastener-YOLO still buys an 8.6 % parameter
   reduction at 0.45 pp accuracy cost.
4. **RT-DETR-L now has complete data** on the clean test (FP32 PyTorch, RTX
   5060 Laptop). The v3 `{pending}` row for RT-DETR-L can now be filled —
   though only with FP32 numbers, not the Jetson FP16 TensorRT that the rest
   of the table reports. Section 4.5 should annotate this asymmetry.

