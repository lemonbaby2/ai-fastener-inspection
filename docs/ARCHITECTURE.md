# Fastener-YOLO: architecture and ablation

A self-contained explanation of the design choices behind `models/fastener_yolov8n.yaml`, with the empirical evidence that motivated each of them.

## Design objective

Reach mAP@0.5 > 0.90 on a 12-class fastener detection task **and** sustain &ge; 15 FPS on an NVIDIA Jetson Orin Nano at the 15 W power profile, using YOLOv8n as the smallest credible baseline. Two micro-architectural changes are made, both grounded in earlier published work, both chosen to compose cleanly.

## Change 1 &mdash; DSConv replaces stride-2 standard convolutions

A depthwise separable convolution (DSConv) factorises a standard k&times;k convolution into a depthwise k&times;k spatial convolution followed by a pointwise 1&times;1 projection (Howard et al. 2017, *MobileNets*). For a single layer with C<sub>in</sub> input channels, C<sub>out</sub> output channels and spatial extent H&times;W, the cost ratio is approximately:

`DSConv cost  /  standard-conv cost  =  1 / C_out  +  1 / k^2`

For 3&times;3 kernels and C<sub>out</sub> &ge; 64 (every stride-2 stage in YOLOv8n) this is well below 0.2, so each replacement is roughly a 5&times; FLOP saving at that layer.

**Where applied.** All five stride-2 backbone convolutions: layers **0, 1, 3, 5, 8**. These are the widest layers in the network, so the savings concentrate where they matter most. C2f, SPPF, the neck and the Detect head are left untouched.

## Change 2 &mdash; CBAM attention at P4 and P5

The Convolutional Block Attention Module (Woo et al. 2018) sequentially applies channel-wise and spatial-wise attention. The kernel-7 spatial map is large enough to encode the gross outline of a nut at the deepest two feature levels.

**Where applied.** After the C2f blocks that produce the P4 and P5 features: layers **7 and 10**. CBAM is *not* used at shallower scales; the upstream gradient signal at P3/8 is already strong and the additional parameters did not improve mAP in early experiments.

## Why these two together and not separately

Numbers below are seed-averaged across three random seeds (42, 123, 456) on the **leakage-corrected 586-image test subset** described in [docs/LEAKAGE_ANALYSIS.md](LEAKAGE_ANALYSIS.md). The leaky-test mAP@0.5:0.95 values (3,787 images, original v3 split) are shown in parentheses for context.

| Variant | Params (M) | GFLOPs | mAP@0.5 | mAP@0.5:0.95 (clean) | (leaky) | Verdict |
|---|---|---|---|---|---|---|
| YOLOv8n (baseline) | 3.01 | 4.10 | 0.9950 | **0.9302** | (0.9070) | reference |
| YOLOv8n + CBAM only | 3.10 | 4.10 | 0.9941 | 0.9165 | (0.8983) | **hurts** &mdash; attention without capacity to spend |
| YOLOv8n + DSConv only | 2.67 | 3.66 | 0.9949 | 0.9242 | (0.9018) | slightly worse than baseline |
| **Fastener-YOLO** | **2.75** | **3.66** | **0.9950** | **0.9257** | (0.9099) | **0.45 pp below baseline at 8.6 % fewer params** |

The interpretation is that DSConv removes capacity, and CBAM redirects what remains toward the discriminative regions of the nut crop. Neither change is helpful in isolation. Their combination recovers most of the CBAM-only accuracy loss while preserving the DSConv-only cost saving. On the leakage-corrected evaluation, Fastener-YOLO sits 0.45 mAP-points behind the unmodified YOLOv8n baseline at a measurably smaller parameter footprint &mdash; the contribution is parameter-efficient deployment for an embedded target, not a Pareto-dominant accuracy proposal.

## What was *not* changed

These were deliberate choices to keep the design lean:

- The PANet neck and three-scale Detect head are bit-for-bit identical to YOLOv8n.
- The training schedule (cosine LR, mosaic = 1.0, no MixUp, AMP, patience = 25, 300 epochs) is identical across every architecture in the ablation. Architecture-driven differences are therefore not confounded by hyperparameter search effort.
- Class-imbalance reweighting (`cls_pw`) is set to **0**, i.e. uniform BCE. The 12 classes are not perfectly balanced but the inverse-frequency weighting tried in early runs produced unstable training without improving final mAP.

## Optical context the model relies on

The training images were captured under a diffuse RGBW ring light operating in the W channel only, at a fixed 900 mm working distance, against a black anodised conveyor. This essentially eliminates specular glare on the brushed-steel nuts. Deploying the model under uncontrolled illumination is expected to degrade performance &mdash; this is acknowledged in the thesis as a scope condition, and an optical-ablation experiment to quantify the gap is listed as future work.

## Custom modules registration

DSConv is **not** part of the upstream Ultralytics distribution; CBAM is defined but not registered in `parse_model`. The script `models/patch_ultralytics.py` injects both classes and the YAML parser entries with a one-shot, idempotent patch (it makes a timestamped backup of every file it modifies). Re-run it whenever Ultralytics is upgraded.

## References

- Howard, A. G. et al. (2017). *MobileNets: Efficient Convolutional Neural Networks for Mobile Vision Applications.* arXiv:1704.04861.
- Woo, S. et al. (2018). *CBAM: Convolutional Block Attention Module.* ECCV 2018.
- Jocher, G., Chaurasia, A. and Qiu, J. (2023). *Ultralytics YOLO.* GitHub. https://github.com/ultralytics/ultralytics
