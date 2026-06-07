"""
================================================================================
  build_comparison_table.py  —  After Day 2 benchmark sweep
================================================================================
  Combines the original v3 leaky-test numbers with the new clean-test
  benchmark results into a single Markdown table for Section 4.5 + the
  thesis Table 4.5 master ablation grid.

  The original leaky-test numbers come from the published v3 Jetson sweep
  (15 W FP16 TensorRT, three seeds, full 3,787-image test split). The new
  clean-test numbers come from this Day 2 sweep on the RTX 5060 Laptop
  (FP32 PyTorch, three seeds, 586-image clean test). The two are not on
  identical hardware, so the FPS column is reported separately for each.

  Outputs:
      leakage_analysis/comparison_clean_vs_leaky.md
      leakage_analysis/comparison_clean_vs_leaky.csv

  Usage:
      python leakage_analysis/build_comparison_table.py
================================================================================
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LA = Path(__file__).resolve().parent

CLEAN_CSV = LA / "benchmark_clean" / "ablation_comparison.csv"
LEAKY_CSV = ROOT / "v2" / "jetson_full_sweep_20260527_135948" / "trt_results_15w" / "ablation_comparison.csv"
OUT_MD = LA / "comparison_clean_vs_leaky.md"
OUT_CSV = LA / "comparison_clean_vs_leaky.csv"

# Display order + label per model name as it appears in the CSVs
MODEL_ORDER = [
    ("yolov8s",         "YOLOv8s"),
    ("yolov8n",         "YOLOv8n (baseline)"),
    ("fastener_yolo",   "Fastener-YOLO (proposed)"),
    ("yolov8n_dsconv",  "YOLOv8n + DSConv only"),
    ("yolov8n_cbam",    "YOLOv8n + CBAM only"),
    ("yolov5n",         "YOLOv5n"),
    ("rtdetr_l",        "RT-DETR-L"),
]


def load_csv(path: Path) -> dict[str, dict]:
    if not path.exists():
        print(f"WARNING: missing {path}")
        return {}
    out = {}
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["model"]] = r
    return out


def fmt(val: str, digits: int = 4) -> str:
    if not val:
        return "—"
    try:
        return f"{float(val):.{digits}f}"
    except ValueError:
        return val


def fmt_pp(clean: str, leaky: str) -> str:
    try:
        delta = float(clean) - float(leaky)
        sign = "+" if delta >= 0 else ""
        return f"{sign}{delta * 100:.2f}"
    except (ValueError, TypeError):
        return "—"


def main() -> int:
    clean = load_csv(CLEAN_CSV)
    leaky = load_csv(LEAKY_CSV)

    if not clean:
        sys.exit("ERROR: clean-test benchmark results not found. Run benchmark.py first.")

    # Markdown table
    md_lines = []
    md_lines.append("# Clean vs leaky test comparison — Section 4.5 master table\n")
    md_lines.append(f"Clean test: 586 group-disjoint images from the original test split, "
                    f"FP32 PyTorch on RTX 5060 Laptop, three seeds averaged.\n")
    md_lines.append(f"Leaky test (original v3): 3,787 images, FP16 TensorRT on Jetson Orin Nano @ 15 W, "
                    f"three seeds averaged.\n\n")
    md_lines.append("| Architecture | params (M) | GFLOPs | leaky mAP@0.5 | clean mAP@0.5 | Δ (pp) | leaky mAP@0.5:0.95 | clean mAP@0.5:0.95 | Δ (pp) | clean FPS (5060) | leaky FPS (Jetson 15W) |")
    md_lines.append("|---|---|---|---|---|---|---|---|---|---|---|")

    csv_rows = [["model", "display_name", "params_M", "gflops",
                 "leaky_mAP50", "clean_mAP50", "delta_mAP50_pp",
                 "leaky_mAP50_95", "clean_mAP50_95", "delta_mAP50_95_pp",
                 "clean_fps_5060", "leaky_fps_jetson_15w"]]

    for key, name in MODEL_ORDER:
        c = clean.get(key, {})
        l = leaky.get(key, {})
        params = c.get("num_params_M") or l.get("num_params_M") or ""
        gflops = c.get("gflops") or l.get("gflops") or ""
        leaky_m50 = l.get("mAP50", "")
        clean_m50 = c.get("mAP50", "")
        leaky_m5095 = l.get("mAP50-95", "")
        clean_m5095 = c.get("mAP50-95", "")
        clean_fps = c.get("throughput_fps", "")
        leaky_fps = l.get("throughput_fps", "")
        md_lines.append(
            f"| {name} | {fmt(params, 2)} | {fmt(gflops, 2)} | "
            f"{fmt(leaky_m50)} | {fmt(clean_m50)} | {fmt_pp(clean_m50, leaky_m50)} | "
            f"{fmt(leaky_m5095)} | {fmt(clean_m5095)} | {fmt_pp(clean_m5095, leaky_m5095)} | "
            f"{fmt(clean_fps, 1)} | {fmt(leaky_fps, 1)} |"
        )
        csv_rows.append([
            key, name, fmt(params, 2), fmt(gflops, 2),
            fmt(leaky_m50), fmt(clean_m50), fmt_pp(clean_m50, leaky_m50),
            fmt(leaky_m5095), fmt(clean_m5095), fmt_pp(clean_m5095, leaky_m5095),
            fmt(clean_fps, 2), fmt(leaky_fps, 2),
        ])

    md_lines.append("")
    md_lines.append("**Reading guide.**")
    md_lines.append("- Δ (pp) is the clean-test value minus the leaky-test value, in percentage points.")
    md_lines.append("- The clean test is *biased toward less-frequently-captured brackets* — those whose entire physical-part presence was concentrated in a single capture session, producing group-disjoint test images.")
    md_lines.append("- A positive Δ does not mean the architecture is 'better on clean data'; it means the clean subset is somewhat easier (fewer multi-view-of-same-bracket confusions).")
    md_lines.append("- Class 8R has zero clean-test images (every physical 8R bracket leaked); per-class metrics for 8R are not reported.")
    md_lines.append("- Class 8L has only 4 clean-test images; per-class metrics flagged as not statistically meaningful.")

    OUT_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerows(csv_rows)
    print(f"wrote {OUT_MD}")
    print(f"wrote {OUT_CSV}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
