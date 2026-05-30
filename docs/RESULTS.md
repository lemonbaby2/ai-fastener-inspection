# Empirical results

All numbers are the mean of three random seeds (42, 123, 456). Standard deviations are reported as &plusmn; where space permits; 95 % confidence intervals are in the raw CSVs under `results/`.

## 1. Full-data architecture comparison

Test split (3,787 images, 9,659 instances), measured at the **15 W** Jetson Orin Nano profile after FP16 TensorRT export.

| Model | Params (M) | GFLOPs | mAP@0.5 | mAP@0.5:0.95 | Latency (ms) | FPS | p95 (ms) |
|---|---|---|---|---|---|---|---|
| YOLOv8s | 11.14 | 14.34 | 0.9948 | **0.9404** &plusmn; 0.0009 | 19.60 | 51.0 | 19.80 |
| YOLOv8n (baseline) | 3.01 | 4.10 | 0.9947 | 0.9094 &plusmn; 0.0013 | 15.33 | 65.2 | 15.53 |
| **Fastener-YOLO** | **2.75** | **3.66** | **0.9947** | **0.9099** &plusmn; 0.0006 | **16.88** | **59.2** | **17.86** |
| YOLOv8n + DSConv only | 2.67 | 3.66 | 0.9947 | 0.9034 | 16.30 | 61.4 | 17.39 |
| YOLOv5n | 2.51 | 3.59 | 0.9946 | 0.8996 | 14.75 | 67.8 | 14.96 |
| YOLOv8n + CBAM only | 3.10 | 4.10 | 0.9938 | 0.8970 | 15.73 | 63.5 | 15.99 |
| RT-DETR-L | 32.83 | 54.02 | 0.9945 | 0.8773 &plusmn; 0.0258 | &mdash; | &mdash; | &mdash; |

> RT-DETR-L FP16 export is pending a wrapper-class fix; the FP32 PyTorch number is 6.1 FPS on the same hardware, off the lower-right corner of the Pareto frontier.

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
