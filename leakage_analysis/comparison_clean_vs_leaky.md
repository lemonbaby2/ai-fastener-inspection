# Clean vs leaky test comparison — Section 4.5 master table

Clean test: 586 group-disjoint images from the original test split, FP32 PyTorch on RTX 5060 Laptop, three seeds averaged.

Leaky test (original v3): 3,787 images, FP16 TensorRT on Jetson Orin Nano @ 15 W, three seeds averaged.


| Architecture | params (M) | GFLOPs | leaky mAP@0.5 | clean mAP@0.5 | Δ (pp) | leaky mAP@0.5:0.95 | clean mAP@0.5:0.95 | Δ (pp) | clean FPS (5060) | leaky FPS (Jetson 15W) |
|---|---|---|---|---|---|---|---|---|---|---|
| YOLOv8s | 11.14 | 14.34 | 0.9939 | 0.9950 | +0.11 | 0.9387 | 0.9576 | +1.89 | 91.6 | 51.0 |
| YOLOv8n (baseline) | 3.01 | 4.10 | 0.9938 | 0.9950 | +0.12 | 0.9070 | 0.9302 | +2.32 | 85.7 | 65.2 |
| Fastener-YOLO (proposed) | 2.75 | 3.66 | 0.9937 | 0.9950 | +0.13 | 0.9099 | 0.9257 | +1.58 | 79.4 | 59.2 |
| YOLOv8n + DSConv only | 2.67 | 3.66 | 0.9937 | 0.9949 | +0.12 | 0.9018 | 0.9242 | +2.24 | 82.9 | 61.4 |
| YOLOv8n + CBAM only | 3.10 | 4.10 | 0.9924 | 0.9941 | +0.17 | 0.8983 | 0.9165 | +1.82 | 81.8 | 63.5 |
| YOLOv5n | 2.51 | 3.59 | 0.9933 | 0.9948 | +0.15 | 0.8996 | 0.9252 | +2.56 | 79.0 | 67.8 |
| RT-DETR-L | 32.83 | 54.02 | — | 0.9950 | — | — | 0.8776 | — | 32.8 | — |

**Reading guide.**
- Δ (pp) is the clean-test value minus the leaky-test value, in percentage points.
- The clean test is *biased toward less-frequently-captured brackets* — those whose entire physical-part presence was concentrated in a single capture session, producing group-disjoint test images.
- A positive Δ does not mean the architecture is 'better on clean data'; it means the clean subset is somewhat easier (fewer multi-view-of-same-bracket confusions).
- Class 8R has zero clean-test images (every physical 8R bracket leaked); per-class metrics for 8R are not reported.
- Class 8L has only 4 clean-test images; per-class metrics flagged as not statistically meaningful.
