"""
Generates Figure 4.4 - Representative qualitative detection results from the
deployed Fastener-YOLO model on the held-out test split.

Stitches together N validation-batch mosaics (Ultralytics generates three
by default: val_batch0 / val_batch1 / val_batch2) into a single grid:

    ground truth (left column)  |  predictions (right column)
    row 0  -> batch 0
    row 1  -> batch 1
    row 2  -> batch 2

Each Ultralytics val_batch jpg is itself a 4x4 mosaic of test images drawn
at random by the validation harness, so the final figure shows
N x 16 = 48 detection examples without any author curation.

Source: Ultralytics val output for the seed-42 std_results_15w
Fastener-YOLO run. The FP32 PyTorch validation pass produces the val_batch
images; the FP16 TensorRT engine produces visually identical predictions
per the Section 4.3.3 finding.

Change N_BATCHES below to 1 or 2 if the 3-row figure is too tall for the
page budget; the qualitative argument carries through with fewer rows.
"""

from pathlib import Path

import matplotlib.image as mpimg
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = (
    ROOT
    / "v2"
    / "jetson_full_sweep_20260527_135948"
    / "std_results_15w"
    / "fastener_yolo"
    / "seed42"
    / "val"
)
OUT_DIR = Path(__file__).resolve().parent
OUT_BASENAME = "figure_4_4_qualitative"

# Number of validation-batch rows to stack. 1, 2, or 3.
N_BATCHES = 3

ROW_HEIGHT_IN = 6.0
FIG_WIDTH_IN = 15.0
DPI_RENDER = 180
DPI_SAVE = 220


def _show_image(ax, path: Path, missing_label: str):
    if not path.exists():
        ax.text(
            0.5, 0.5, f"missing\n{missing_label}",
            ha="center", va="center", fontsize=12, color="#B71C1C",
        )
        ax.set_facecolor("#FCE4EC")
    else:
        img = mpimg.imread(str(path))
        ax.imshow(img)
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_color("#1F3864")
        spine.set_linewidth(1.4)


def draw():
    if not SRC_DIR.exists():
        raise SystemExit(
            f"Source directory not found: {SRC_DIR}\n"
            "Confirm the v2 sweep folder has been copied to the laptop."
        )

    fig, axes = plt.subplots(
        N_BATCHES, 2,
        figsize=(FIG_WIDTH_IN, ROW_HEIGHT_IN * N_BATCHES),
        dpi=DPI_RENDER,
    )
    # Make sure axes is always 2D even when N_BATCHES == 1
    if N_BATCHES == 1:
        axes = axes.reshape(1, 2)

    for row in range(N_BATCHES):
        labels_path = SRC_DIR / f"val_batch{row}_labels.jpg"
        preds_path  = SRC_DIR / f"val_batch{row}_pred.jpg"

        _show_image(axes[row, 0], labels_path, labels_path.name)
        _show_image(axes[row, 1], preds_path,  preds_path.name)

        # Row label on the left axis
        axes[row, 0].set_ylabel(
            f"Batch {row}",
            fontsize=14, fontweight="bold", color="#1F3864",
            labelpad=12, rotation=90,
        )

    # Column headers on the top row
    axes[0, 0].set_title(
        "(a)  Ground truth",
        fontsize=15, fontweight="bold", color="#1F3864", pad=12,
    )
    axes[0, 1].set_title(
        "(b)  Fastener-YOLO predictions",
        fontsize=15, fontweight="bold", color="#AD1457", pad=12,
    )

    fig.suptitle(
        "Qualitative detection results on the held-out test split "
        "(Fastener-YOLO, seed 42)",
        fontsize=15.5, fontweight="bold", color="#1F3864", y=1.0,
    )

    plt.tight_layout(rect=[0, 0, 1, 0.985])

    out_png = OUT_DIR / f"{OUT_BASENAME}.png"
    out_pdf = OUT_DIR / f"{OUT_BASENAME}.pdf"
    plt.savefig(out_png, dpi=DPI_SAVE, bbox_inches="tight", facecolor="white")
    plt.savefig(out_pdf, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved: {out_png}")
    print(f"Saved: {out_pdf}")


if __name__ == "__main__":
    draw()
