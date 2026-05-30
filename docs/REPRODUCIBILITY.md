# Reproducibility guide

How to reproduce the numbers in [docs/RESULTS.md](RESULTS.md) end to end. Total compute is roughly 600 GPU-hours for the full ablation (RTX A5000) plus 8 wall-clock hours for the Jetson benchmark sweep.

## 1. Dataset

The training dataset is **not** included in this repository (it contains material that is not yet cleared for public release). The full corpus is 37,854 RGBW-captured images, split 70 / 20 / 10 into 26,497 / 7,570 / 3,787, with 12 classes:

```
0  2L              4  XL          8   Nut
1  8L              5  XR          9   Small nut
2  8R              6  XL2         10  Big nut
3  Small           7  XR2         11  Inverted nut
```

Layout expected by `configs/data.yaml`:

```
<dataset_root>/
  train/images/*.jpg      train/labels/*.txt
  val/images/*.jpg        val/labels/*.txt
  test/images/*.jpg       test/labels/*.txt
```

If you have your own data in a different layout, copy `configs/data.yaml.example` to `configs/data.yaml` and edit the `path` key.

The reduced dataset used for the data-efficiency arm (1,429 images) is built by `scripts/prepare_reduced_dataset.py`, which performs diversity-aware MiniBatchKMeans clustering on 894-dimensional features (LAB spatial + HSV histogram + texture grid).

## 2. Environment

The reference environment is documented in `requirements.txt`. The only step that is **not** pip-installable is the custom-module patcher:

```bash
python models/patch_ultralytics.py
```

This injects DSConv and registers CBAM in the installed Ultralytics package. Re-run it after any `pip install --upgrade ultralytics`. The script makes a timestamped `*.bak_YYYYmmdd_HHMMSS` backup of every file it touches, so the patch is reversible.

## 3. Train one architecture

```bash
python scripts/train_fastener.py
```

Approximately 30 GPU-hours on an RTX A5000 at the canonical hyperparameters:

| Param | Value |
|---|---|
| epochs | 300 |
| patience | 25 |
| batch | 16 (nbs = 64 grad-accumulation) |
| imgsz | 640 |
| optimizer | SGD (RT-DETR-L uses AdamW) |
| lr0 / lrf | 0.01 / 0.01 |
| momentum / weight_decay | 0.937 / 0.0005 |
| warmup_epochs | 3.0 (RT-DETR-L: 5.0) |
| cos_lr | true |
| close_mosaic | 10 |
| amp | true |
| deterministic | true |
| seeds | 42, 123, 456 |
| mosaic / mixup / cutmix / copy_paste | 1.0 / 0 / 0 / 0 |
| degrees / flipud / fliplr | 180.0 / 0.5 / 0.0 |
| hsv_h / hsv_s / hsv_v | 0.015 / 0.7 / 0.4 |
| cls_pw | 0.0 (uniform BCE, no inverse-frequency reweighting) |

## 4. Train the full ablation

```bash
# All 7 architectures x 3 seeds = 21 runs, sequential
python scripts/train_ablation.py --seeds 42 123 456

# Resume after a crash (last.pt without best.pt is detected automatically)
python scripts/train_ablation.py --seeds 42 123 456 --resume

# Train just the v11 / v26 successor models (added after the published study)
python scripts/train_ablation.py --models yolo11n yolo26n --seeds 42 123 456
```

Outputs land under `runs/ablation/<model>_seed<N>/`. Each run writes `weights/best.pt`, `weights/last.pt`, `results.csv`, the standard Ultralytics validation curves and confusion matrices, plus an `args.yaml` capturing the exact resolved hyperparameters.

## 5. Benchmark on the host machine

```bash
python scripts/benchmark.py \
    --ablation-dir runs/ablation \
    --output-dir   benchmarks
```

This produces `ablation_comparison.csv` (one row per architecture, seed-averaged) plus per-image latency CSVs, the confusion matrices and the confidence-bucket histogram. The CSV layout matches the published `results/jetson_*.csv` files so the figure-generation scripts work without modification.

## 6. Export to TensorRT and benchmark on the Jetson

On the Jetson Orin Nano (JetPack 6.x), with the trained checkpoints copied across:

```bash
# Export all .pt checkpoints to FP16 .engine
python scripts/export_tensorrt.py \
    --source-dir weights \
    --output-dir trt_engines \
    --half

# Sweep std PyTorch + TensorRT FP16 across 15W, 25W and MAXN_SUPER
./deployment/run_full_jetson_benchmarks.sh
```

To send a notification to a Telegram bot at the end of each phase, set the environment variables before invoking the orchestrator:

```bash
export TG_TOKEN=123456:abc...
export TG_CHAT=987654321
./deployment/run_full_jetson_benchmarks.sh
```

Outputs land under `v2/jetson_full_sweep_<timestamp>/` with one subdirectory per (mode, optimisation) phase and an `orchestrator.log` capturing the full transcript.

## 7. Re-generate every published figure

```bash
python figures/generate_figure_4_1_pareto_master.py
python figures/generate_figure_4_2_training_convergence.py
python figures/generate_figure_4_3_confidence_distribution.py
python figures/generate_figure_4_4_qualitative.py
```

Each script writes both a PNG (for the README and slides) and a vector PDF (for the thesis) into `assets/`. Path constants at the top of each script point at the canonical results directories listed in [docs/RESULTS.md](RESULTS.md); edit them if your local layout differs.

## 8. Statistical conventions

- Every architecture is trained at three seeds: 42, 123, 456.
- Reported point estimates are arithmetic means of the three seeds.
- Reported uncertainty (`&plusmn;`) is sample standard deviation across the three seeds.
- 95 % confidence intervals are computed as `mean &plusmn; t(0.975, 2) &times; SE` with Student-t at n &minus; 1 = 2 degrees of freedom, and are present in the raw CSVs.
- Throughput is reported as steady-state FPS after a 50-image warm-up; p95 latency is across the full 3,787-image test split.

If any of these conventions are not what you expected, please open an issue.
