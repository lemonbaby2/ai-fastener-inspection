# AI-Driven Machine Vision for Automotive Fastener Inspection

> **宁波 2026-08-11 双模型落地分支：**新增 YOLOv8s + Fastener-YOLO 双模型保守裁决、控制器顺序防错、扭矩/角度/PSet 复核、SQLite MES 离线队列与幂等重试。请从 [宁波部署指南](docs/NINGBO_DEPLOYMENT_ZH.md) 和 [完整分析报告](reports/ningbo_2026-08-11/ANALYSIS_REPORT_ZH.md) 开始。现有权重尚未通过宁波现场标注集验收，不应直接自动放行。

> An edge-deployable, real-time object-detection system that inspects screws and nuts on automotive bracket sub-assemblies. **Fastener-YOLO** — a YOLOv8n variant with depthwise separable convolutions and CBAM attention — sustains **59.2 FPS at 15 W** on an NVIDIA Jetson Orin Nano while achieving **mAP@0.5:0.95 = 0.926** on a leakage-corrected test subset of twelve hierarchical classes.

<p align="center">
  <img src="assets/figure_4_1_pareto_master.png" alt="Pareto frontier: accuracy versus throughput on Jetson Orin Nano" width="780"/>
</p>

<p align="center"><em>Pareto frontier of accuracy versus on-device throughput. Fastener-YOLO trades 0.45 mAP-points against the YOLOv8n baseline for 8.6&nbsp;% fewer parameters and 10.7&nbsp;% fewer GFLOPs.</em></p>

---

## Headline result (leakage-corrected, see [docs/LEAKAGE_ANALYSIS.md](docs/LEAKAGE_ANALYSIS.md))

| Metric | Value | Target | Margin |
|---|---|---|---|
| mAP@0.5 (clean test, 586 images) | **0.9950 &plusmn; 0.0000** | > 0.90 | +9.5 pp |
| mAP@0.5:0.95 (clean test) | **0.9257 &plusmn; 0.0036** | n/a | &mdash; |
| Throughput on Jetson Orin Nano (15 W, FP16 TensorRT) | **59.2 FPS** | &ge; 15 FPS | 3.95&times; |
| Throughput on Jetson Orin Nano (MAXN_SUPER, FP16 TensorRT) | **73.8 FPS** | &ge; 15 FPS | 4.92&times; |
| Parameters | **2.75 M** | n/a | &minus;8.6 % vs YOLOv8n |
| GFLOPs | **3.66** | n/a | &minus;10.7 % vs YOLOv8n |
| p95 latency at 15 W | **17.9 ms** | n/a | &mdash; |

Numbers are seed-averaged across three random seeds (42, 123, 456) on a 586-image group-disjoint subset of the original held-out test split. The original v3 image-level random split contained 84.5&nbsp;% per-capture-session leakage; the cleanup methodology that produced the 586-image subset is documented in [docs/LEAKAGE_ANALYSIS.md](docs/LEAKAGE_ANALYSIS.md). Full per-architecture clean-vs-leaky comparison is in [docs/RESULTS.md](docs/RESULTS.md).

---

## What is in this repository?

Source code, model definitions, pretrained checkpoints, reproducibility scripts and the figure-generation pipeline used in the final-year-project thesis
*"An AI-Driven Machine Vision System for Inspection of Screws and Nuts in Automotive Parts"* (Universiti Sains Malaysia, January 2026).

```
ai-fastener-inspection/
|-- README.md                  <- you are here
|-- LICENSE                    <- MIT (Ultralytics components remain AGPL-3.0)
|-- requirements.txt
|-- configs/                   <- dataset + parts lookup table
|-- models/                    <- Fastener-YOLO + ablation YAMLs + patch script
|-- weights/                   <- 7 trained checkpoints, one per architecture
|-- scripts/                   <- train, benchmark, export, infer, dataset prep
|-- deployment/                <- Jetson orchestrator, real-time GUI
|-- figures/                   <- matplotlib scripts that produce every figure
|-- assets/                    <- rendered PNGs for the README / thesis
|-- results/                   <- aggregated CSVs (Jetson sweep + clean-test re-eval)
|-- leakage_analysis/          <- group-aware split + residual audit + clean-test re-eval
`-- docs/                      <- ARCHITECTURE.md, RESULTS.md, REPRODUCIBILITY.md, LEAKAGE_ANALYSIS.md
```

---

## The model: Fastener-YOLO

A minimal, principled modification of YOLOv8n targeting Jetson Orin Nano deployment:

| Change | Where | Effect |
|---|---|---|
| **DSConv** (depthwise separable convolution) replaces 5 standard stride-2 convolutions | Backbone layers 0, 1, 3, 5, 8 | &minus;8.6 % params, &minus;10.7 % GFLOPs |
| **CBAM** (kernel = 7) inserted after the P4 and P5 C2f blocks | Backbone layers 7 and 10 | Channel + spatial attention on the deepest feature maps |
| Everything else (C2f, SPPF, PANet neck, anchor-free Detect head, training schedule) | Unchanged | &mdash; |

<p align="center">
  <img src="assets/figure_3_5_fastener_yolo_backbone.png" alt="Fastener-YOLO backbone diagram" width="640"/>
</p>

The ablation (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) demonstrates the design is genuinely synergistic: DSConv alone or CBAM alone underperforms the YOLOv8n baseline; the combined design recovers to parity at a smaller parameter count.

---

## Twelve-class hierarchical detection

| Group | Classes | Purpose |
|---|---|---|
| Brackets (8) | 2L, 8L, 8R, Small, XL, XR, XL2, XR2 | Identify which part is on the conveyor |
| Fastener states (4) | Nut, Small nut, Big nut, Inverted nut | Detect correct vs. defective fastening |

"Missing fastener" is **not** trained as a class. It is inferred deterministically by comparing the detected nut count against the bracket-specific lookup ([`configs/parts_lut.json`](configs/parts_lut.json)) and stabilised across 15 consecutive frames in the deployed inference loop.

<p align="center">
  <img src="assets/figure_3_x_defect_taxonomy.png" alt="Four nut states the system distinguishes" width="640"/>
</p>

---

## Quick start

For Jetson Orin Nano + IMX219 ordered SOP deployment, use
[`docs/JETSON_SOP_ZH.md`](docs/JETSON_SOP_ZH.md). It includes a root-free
DSConv loader, ROI calibration, S01/S02/S03 enforcement, TensorRT export,
MES event reporting, and electric-screwdriver UDP input.

The complete 2026-08-11 implementation record, accuracy evidence, industrial
visualization plan, and 15-chart report pack are available in
[`reports/jetson_sop_2026-08-11/`](reports/jetson_sop_2026-08-11/README.md).

### 1. Install

```bash
git clone https://github.com/hafizradzi8901/ai-fastener-inspection.git
cd ai-fastener-inspection
python -m venv .venv && . .venv/bin/activate     # PowerShell: . .venv/Scripts/Activate.ps1
pip install -r requirements.txt
```

### 2. Register DSConv + CBAM

Inference and export entry points register the custom modules in memory through
`models/runtime_modules.py`. They do not modify the installed Ultralytics
package. This is the supported path on Jetson when Ultralytics is installed in
a root-owned `/usr/local` directory.

```bash
python run_imx219_fastener.py --weights weights/fastener_yolo_best.pt
```

The legacy `models/patch_ultralytics.py` is only needed when constructing a new
model from the custom YAML for training. Run it only against a writable,
environment-local Ultralytics installation, never the Jetson system package.

### 3. Run inference on a webcam or a folder of images

```bash
python scripts/inference.py
```

The script discovers every checkpoint under `weights/` and prompts you to pick one. It supports `.pt` on any machine and `.engine` files on the Jetson.

### 4. Reproduce the published metrics

```bash
# Train one architecture for a single seed (~30 GPU-hours on RTX A5000)
python scripts/train_fastener.py

# Run the full 21-run ablation across 3 seeds (~600 GPU-hours)
python scripts/train_ablation.py --seeds 42 123 456

# Benchmark every checkpoint on the original test split
python scripts/benchmark.py --ablation-dir runs/ablation

# Reproduce the leakage analysis and clean-test re-evaluation (~30 min)
python leakage_analysis/parse_groups.py
python leakage_analysis/build_clean_test.py
python leakage_analysis/feature_audit.py
python scripts/benchmark.py --all-seeds \
    --data leakage_analysis/data_clean.yaml \
    --ablation-dir runs/ablation \
    --output-dir leakage_analysis/benchmark_clean
python leakage_analysis/build_comparison_table.py
```

A walk-through of the leakage analysis methodology is in [docs/LEAKAGE_ANALYSIS.md](docs/LEAKAGE_ANALYSIS.md); a walk-through of the full reproducibility pipeline is in [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md).

---

## Edge deployment workflow

The bundled checkpoints were exported to FP16 TensorRT on the Jetson and benchmarked across all three Orin Nano power modes:

```bash
# On the Jetson (JetPack 6.x), with the .pt checkpoints in ./weights/
python scripts/export_tensorrt.py --source-dir weights --output-dir trt_engines

# Sweep std PyTorch + TensorRT FP16 across 15W / 25W / MAXN_SUPER
./deployment/run_full_jetson_benchmarks.sh
```

The orchestrator can post per-phase status to a Telegram bot for unattended overnight runs &mdash; set `TG_TOKEN` and `TG_CHAT` environment variables to enable.

A real-time inspection GUI for the conveyor demo lives at [`deployment/jetson_gui.py`](deployment/jetson_gui.py).

---

## Visual results

<table>
  <tr>
    <td align="center"><img src="assets/figure_4_2_training_convergence.png" width="100%"/><br/><em>Training convergence across all seven architectures (loss + mAP panels).</em></td>
    <td align="center"><img src="assets/figure_4_3_confidence_distribution.png" width="100%"/><br/><em>Confidence-distribution analysis. Fastener-YOLO emits 26.8&nbsp;% of detections above 0.9.</em></td>
  </tr>
  <tr>
    <td align="center" colspan="2"><img src="assets/figure_4_4_qualitative.png" width="80%"/><br/><em>Qualitative detection examples spanning all 12 classes and three power profiles.</em></td>
  </tr>
</table>

---

## Hardware used in the published study

| Layer | Component | Notes |
|---|---|---|
| Camera | Hikrobot MV-CS050-60GM (5 MP GigE, 2/3" CMOS global shutter) | 2,448 &times; 2,048 native, 3.45 &micro;m pixel |
| Lens | MVL-MF0828M-8MP, 8 mm fixed focal | F2.8 &ndash; F16, 2/3" format |
| Illumination | PT-HPD3-00-130-X-RGBW-24V diffuse ring | W channel only; effectively monochrome capture |
| Working distance | 900 mm | FOV &asymp; 950 &times; 795 mm |
| Edge platform | NVIDIA Jetson Orin Nano (Super firmware), 8 GB LPDDR5 | 1024-core Ampere, 32 third-gen tensor cores, JetPack 6.x |
| Training rig | NVIDIA RTX A5000, 24 GB VRAM | CUDA, AMP |

---

## Author and citation

**Mohamad Hafiz Bin Mohd Radzi**
Universiti Sains Malaysia &mdash; B.Eng. (Hons.) in Mechatronic Engineering, 2026
Supervisor: Prof. Madya Dr. Bakhtiar Affendi Rosdi
Email: hafizradzi8901@gmail.com

If you reference this work, please cite the thesis:

```bibtex
@thesis{Radzi2026FastenerYOLO,
  author       = {Mohamad Hafiz Bin Mohd Radzi},
  title        = {An AI-Driven Machine Vision System for Inspection of Screws and Nuts in Automotive Parts},
  school       = {Universiti Sains Malaysia},
  type         = {B.Eng. (Hons.) thesis (EEM499)},
  year         = {2026},
  month        = {January}
}
```

---

## Acknowledgements

This work builds on the [Ultralytics](https://github.com/ultralytics/ultralytics) YOLO and RT-DETR implementations, the original [CBAM](https://arxiv.org/abs/1807.06521) and [MobileNet](https://arxiv.org/abs/1704.04861) papers, and NVIDIA TensorRT. The Jetson Orin Nano benchmark platform was provided by the School of Electrical and Electronic Engineering, Universiti Sains Malaysia.

## Licence

Code in this repository is released under the [MIT licence](LICENSE). The Ultralytics-derived components (model YAMLs, training entry points) remain subject to the AGPL-3.0 licence as upstream. See `LICENSE` for the full notice.
