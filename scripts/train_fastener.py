"""
================================================================================
  train_fastener.py  —  Fastener-YOLO Training Script
================================================================================
  Trains the custom Fastener-YOLO model (YOLOv8n + DSConv + CBAM) on the
  10-class automotive fastener inspection dataset.

  Methodology parameters (thesis-specified):
    • 300 epochs, batch size 16, input size 640×640
    • SGD optimiser, lr0 = 0.01, Cosine Annealing schedule
    • Early stopping patience = 25
    • 100% YOLOv8-Mosaic augmentation

  Usage:
      python train_fastener.py
================================================================================
"""

from pathlib import Path
from ultralytics import YOLO


def main():
    # ── Paths ────────────────────────────────────────────────────────────────────
    ROOT        = Path(__file__).resolve().parent
    MODEL_YAML  = ROOT / "fastener_yolov8n.yaml"   # custom architecture
    DATA_YAML   = ROOT / "data.yaml"               # dataset config
    PROJECT_DIR = ROOT / "runs"                     # output directory
    EXP_NAME    = "fastener_yolo"                   # experiment name

    # ── Build model from custom YAML ────────────────────────────────────────────
    model = YOLO(str(MODEL_YAML))

    # ── Train ────────────────────────────────────────────────────────────────────
    results = model.train(
        data        = str(DATA_YAML),
        epochs      = 300,
        batch       = 16,
        imgsz       = 640,
        optimizer   = "SGD",
        device      = 0,             # use GPU 0 (RTX 5060)
        lr0         = 0.01,          # initial learning rate
        cos_lr      = True,          # cosine annealing schedule
        patience    = 25,            # early stopping patience

        # ── 100% Mosaic augmentation ─────────────────────────────────────
        # Mosaic is disabled for the final 10 epochs (default) to let the
        # model fine-tune on clean, unaugmented images.
        mosaic      = 1.0,           # mosaic probability = 100%
        close_mosaic= 10,            # disable mosaic for last 10 epochs (standard)

        # ── Standard augmentations (YOLO defaults) ───────────────────────
        hsv_h       = 0.015,         # hue augmentation
        hsv_s       = 0.7,           # saturation augmentation
        hsv_v       = 0.4,           # value/brightness augmentation
        degrees     = 15.0,          # random rotation ±15°
        translate   = 0.1,           # translation
        scale       = 0.5,           # scale
        fliplr      = 0.0,           # NO horizontal flip (preserves L/R class semantics)
        flipud      = 0.5,           # vertical flip

        # ── Output ───────────────────────────────────────────────────────
        project     = str(PROJECT_DIR),
        name        = EXP_NAME,
        exist_ok    = True,          # overwrite if re-running
        verbose     = True,
        plots       = True,          # generate confusion matrix, PR curves, etc.
        save        = True,          # save checkpoints
        save_period = -1,            # only save best and last
    )

    print("\n" + "=" * 60)
    print("  Training complete.")
    print(f"  Best weights → {PROJECT_DIR / EXP_NAME / 'weights' / 'best.pt'}")
    print("=" * 60)


if __name__ == "__main__":
    main()
