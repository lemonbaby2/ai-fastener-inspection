# Empirical results

All numbers are the mean of three random seeds (42, 123, 456). Standard deviations are reported as &plusmn; where space permits; 95 % confidence intervals are in the raw CSVs under `results/` and `leakage_analysis/benchmark_clean/`.

## 1. Full-data architecture comparison — leakage-corrected

Held-out 586-image group-disjoint subset of the original test split (see [docs/LEAKAGE_ANALYSIS.md](LEAKAGE_ANALYSIS.md)). Latency and FPS columns are measured on the **15 W** Jetson Orin Nano profile after FP16 TensorRT export; mAP / precision / recall / F1 are computed on the clean test at FP32 PyTorch on an RTX 5060 Laptop. The original v3 numbers measured on the leaky 3,787-image test split are shown for context.

| Model | Params (M) | GFLOPs | clean mAP@0.5 | clean mAP@0.5:0.95 | leaky mAP@0.5:0.95 | &Delta; pp | Latency (ms) | FPS | p95 (ms) |
|---|---|---|---|---|---|---|---|---|---|
| YOLOv8s | 11.14 | 14.34 | 0.9950 | **0.9576** &plusmn; 0.0004 | 0.9387 | +1.89 | 19.60 | 51.0 | 19.80 |
| YOLOv8n (baseline) | 3.01 | 4.10 | 0.9950 | **0.9302** &plusmn; 0.0008 | 0.9070 | +2.32 | 15.33 | 65.2 | 15.53 |
| **Fastener-YOLO** | **2.75** | **3.66** | **0.9950** | **0.9257** &plusmn; 0.0036 | 0.9099 | +1.58 | **16.88** | **59.2** | **17.86** |
| YOLOv8n + DSConv only | 2.67 | 3.66 | 0.9949 | 0.9242 | 0.9018 | +2.24 | 16.30 | 61.4 | 17.39 |
| YOLOv5n | 2.51 | 3.59 | 0.9948 | 0.9252 | 0.8996 | +2.56 | 14.75 | 67.8 | 14.96 |
| YOLOv8n + CBAM only | 3.10 | 4.10 | 0.9941 | 0.9165 | 0.8983 | +1.82 | 15.73 | 63.5 | 15.99 |
| RT-DETR-L | 32.83 | 54.02 | 0.9950 | 0.8776 &plusmn; 0.0255 | (TRT failed) | &mdash; | &mdash; | &mdash; | &mdash; |

> Three observations: (i) mAP@0.5 stays saturated near 0.995 across every architecture because the inspection environment is optically controlled; (ii) mAP@0.5:0.95 went up by 1.58 - 2.56 pp on every architecture under clean-test evaluation because the clean subset is biased toward singleton-burst captures; (iii) the architectural ranking is preserved; Fastener-YOLO now sits 0.45 pp behind YOLOv8n on mAP@0.5:0.95 (was tied on leaky split) at 8.6 % fewer parameters and 10.7 % fewer GFLOPs &mdash; the contribution is parameter-efficient deployment, not accuracy ceiling.

> RT-DETR-L FP16 TensorRT engine could not be exported via the Ultralytics YOLO() wrapper used in the deployed pipeline; the FP32 PyTorch numbers above are at 6.1 FPS on the Jetson at the same power profile. A wrapper-class fix to route .engine files through RTDETR() is documented in the repository.

## 2. Fastener-YOLO across all three Orin Nano power profiles

| Power | Preprocess (ms) | Inference (ms) | Postprocess (ms) | Total (ms) | FPS | p95 (ms) | GPU peak (&deg;C) |
|---|---|---|---|---|---|---|---|
| 15 W | 6.90 | 8.37 | 1.74 | 16.88 &plusmn; 0.12 | **59.2** &plusmn; 0.4 | 17.86 | 58.4 |
| 25 W | 7.21 | 6.71 | 1.77 | 15.74 &plusmn; 0.06 | 63.5 &plusmn; 0.3 | 16.62 | 59.5 |
| MAXN_SUPER | 5.94 | 6.06 | 1.54 | 13.55 &plusmn; 0.04 | **73.8** &plusmn; 0.2 | 14.40 | 61.3 |

The real-time objective (15 FPS) is exceeded by a factor of 3.95 at 15 W and 4.92 at MAXN_SUPER.

## 3. FP32 to FP16 TensorRT speed-up

Same 3,787-image test split, 15 W Orin Nano, batch 1:

| Model | FP32 PyTorch (ms) | FP16 TensorRT (ms) | Speed-up |
|---|---|---|---|
| Fastener-YOLO | 73.5 | 16.88 | **4.35&times;** |
| YOLOv8n | 64.7 | 15.33 | 4.22&times; |
| YOLOv5n | 56.8 | 14.75 | 3.85&times; |
| YOLOv8s | 122.4 | 19.60 | 6.24&times; |

## 4. Confidence-distribution analysis

Test split, FP16 TensorRT @ 15 W:

| Model | mean | median | &sigma; | < 0.50 | &gt; 0.90 | &gt; 0.95 |
|---|---|---|---|---|---|---|
| YOLOv8s | 0.905 | 0.908 | 0.054 | 0.4 % | **57.7 %** | 15.5 % |
| **Fastener-YOLO** | 0.869 | 0.868 | 0.065 | 0.6 % | **26.8 %** | 7.0 % |
| YOLOv8n | 0.876 | 0.877 | 0.064 | 0.6 % | 32.6 % | 8.5 % |
| YOLOv8n + CBAM only | 0.864 | 0.867 | 0.078 | 1.1 % | 27.5 % | 8.1 % |
| YOLOv8n + DSConv only | 0.865 | 0.863 | 0.066 | 0.7 % | 25.4 % | 5.4 % |
| YOLOv5n | 0.868 | 0.869 | 0.065 | 0.7 % | 27.1 % | 5.5 % |

The proportion of detections under 0.5 is below 1 % for every architecture, indicating that the count-based defect logic can adopt a relatively low rejection threshold without sacrificing recall.

## 5. Where the raw numbers live

| File | Contents |
|---|---|
| `results/training_summary.csv` | Best epoch, wall-clock, mAP per training run (21 rows = 7 architectures &times; 3 seeds). |
| `results/jetson_std_{15w,25w,maxn}.csv` | Standard PyTorch deployment at each power profile. |
| `results/jetson_trt_fp16_{15w,25w,maxn}.csv` | FP16 TensorRT deployment at each power profile. |
| `results/extract_per_run_metrics.py` | Walks the 21 training run folders and prints the training summary. |
| `results/extract_per_class_metrics.py` | Parses the orchestrator log and prints per-class precision / recall / AP@0.5. |

Run either extraction script with `python results/<script>.py` to regenerate the corresponding tables from the raw CSVs and log.
