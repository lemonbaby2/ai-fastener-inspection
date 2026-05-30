"""Extract per-class precision / recall / AP@0.5 for all 7 architectures from
the orchestrator log, restricted to the Standard PyTorch @ 15 W phase, and
aggregate across the three seeds of each model.

Output: a 12-row x 7-architecture comparison table for Appendix C.

Override the log location with the environment variable ORCHESTRATOR_LOG,
e.g.:
    ORCHESTRATOR_LOG=/path/to/orchestrator.log python extract_per_class_metrics.py
"""

import os
import re
import sys
from collections import defaultdict
from pathlib import Path

LOG = Path(os.environ.get("ORCHESTRATOR_LOG", "orchestrator.log"))
if not LOG.exists():
    sys.exit(
        f"orchestrator.log not found at {LOG}. "
        "Set ORCHESTRATOR_LOG to the path of the sweep log."
    )

CLASSES = [
    "2L", "8L", "8R", "Small", "XL", "XR", "XL2", "XR2",
    "Nut", "Small nut", "Big nut", "Inverted nut",
]
MODELS = [
    ("YOLOv5n",          "yolov5n"),
    ("YOLOv8n",          "yolov8n"),
    ("YOLOv8s",          "yolov8s"),
    ("YOLOv8n + CBAM",   "yolov8n_cbam"),
    ("YOLOv8n + DSConv", "yolov8n_dsconv"),
    ("Fastener-YOLO",    "fastener_yolo"),
    ("RT-DETR-L",        "rtdetr_l"),
]


def parse_log():
    """Walk the log line-by-line, tracking (phase, model, seed) and capturing
    per-class P / R / mAP@0.5 / mAP@0.5:0.95 from each val pass.

    Returns: dict[model_name][class_name] -> list of (P, R, AP50, AP5095)
    """
    text = LOG.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    phase_label = None
    current_model = None
    current_seed = None

    accum = defaultdict(lambda: defaultdict(list))  # accum[model][class] = list of (P, R, AP50, AP5095)

    re_phase = re.compile(r"PHASE:\s*(Standard PyTorch|TensorRT FP16)\s*@\s*(\w+)")
    re_model = re.compile(r"MODEL\s+\d+/\d+:\s+(\w+)")
    re_seed  = re.compile(r"---\s*Seed\s+(\d+)\s*---")
    # Per-class row format:
    #         <class>  <images>  <instances>  <P>  <R>  <mAP50>  <mAP50-95>
    # Class names can contain a space (e.g. "Big nut", "Inverted nut").
    re_class = re.compile(
        r"^\s*(2L|8L|8R|Small|XL|XR|XL2|XR2|Nut|Small nut|Big nut|Inverted nut)"
        r"\s+\d+\s+\d+\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$"
    )

    only_std_15w = True

    for line in lines:
        m = re_phase.search(line)
        if m:
            phase_label = (m.group(1), m.group(2))
            continue
        m = re_model.search(line)
        if m:
            current_model = m.group(1)
            continue
        m = re_seed.search(line)
        if m:
            current_seed = int(m.group(1))
            continue
        m = re_class.match(line)
        if m and phase_label is not None and current_model is not None:
            if only_std_15w and phase_label != ("Standard PyTorch", "15w"):
                continue
            cls = m.group(1)
            p, r, ap50, ap5095 = (float(x) for x in m.groups()[1:])
            accum[current_model][cls].append((p, r, ap50, ap5095))

    return accum


def mean(vals):
    return sum(vals) / len(vals) if vals else None


def main():
    accum = parse_log()

    # Header
    header = ["Class"]
    for disp, _ in MODELS:
        header.append(disp)
    col_widths = [14] + [18] * len(MODELS)

    def row_str(cells):
        return " | ".join(c.ljust(w) for c, w in zip(cells, col_widths))

    print("Per-class AP@0.5 (seed-averaged across 3 seeds, FP32 PyTorch @ 15 W)\n")
    print(row_str(header))
    print(row_str(["-" * w for w in col_widths]))
    for cls in CLASSES:
        cells = [cls]
        for _, internal in MODELS:
            recs = accum.get(internal, {}).get(cls, [])
            if not recs:
                cells.append("missing")
                continue
            ap50s = [r[2] for r in recs]
            cells.append(f"{mean(ap50s):.4f} (n={len(recs)})")
        print(row_str(cells))

    print("\n\nPer-class Recall (seed-averaged)\n")
    print(row_str(header))
    print(row_str(["-" * w for w in col_widths]))
    for cls in CLASSES:
        cells = [cls]
        for _, internal in MODELS:
            recs = accum.get(internal, {}).get(cls, [])
            if not recs:
                cells.append("missing")
                continue
            rs = [r[1] for r in recs]
            cells.append(f"{mean(rs):.4f} (n={len(recs)})")
        print(row_str(cells))

    print("\n\nPer-class Precision (seed-averaged)\n")
    print(row_str(header))
    print(row_str(["-" * w for w in col_widths]))
    for cls in CLASSES:
        cells = [cls]
        for _, internal in MODELS:
            recs = accum.get(internal, {}).get(cls, [])
            if not recs:
                cells.append("missing")
                continue
            ps = [r[0] for r in recs]
            cells.append(f"{mean(ps):.4f} (n={len(recs)})")
        print(row_str(cells))


if __name__ == "__main__":
    main()
