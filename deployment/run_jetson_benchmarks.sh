#!/bin/bash

# --- CONFIGURATION ---
MY_PASS="jetson"
MODES=("15w" "25w" "max")
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
SESSION_DIR="jetson_study_$TIMESTAMP"

# Always run from the directory containing this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

mkdir -p "$SESSION_DIR"

echo "=========================================================="
echo " Starting Automated Jetson Orin Nano TensorRT Benchmarks"
echo " Session : $SESSION_DIR"
echo " Root    : $SCRIPT_DIR"
echo "=========================================================="

# Find where your torch-enabled python is
PYTHON_PATH=$(which python3)

# ── TensorRT (.engine) benchmarks across all power modes ──────────────────
for MODE in "${MODES[@]}"
do
    echo -e "\n>>> SWITCHING TO MODE: $MODE  [TensorRT]"

    OUTPUT_DIR="${SESSION_DIR}/trt_results_${MODE}"

    # We use sudo -E to preserve the user's PYTHONPATH
    # and provide the full path to the python interpreter.
    echo "$MY_PASS" | sudo -S -E "$PYTHON_PATH" "$SCRIPT_DIR/benchmark.py" \
        --jetson \
        --jetson-mode "$MODE" \
        --tensorrt \
        --output-dir "$OUTPUT_DIR" \
        --device 0

    if [ -d "$SCRIPT_DIR/runs/detect" ]; then
        mv "$SCRIPT_DIR/runs/detect" "${OUTPUT_DIR}/val_plots"
        echo "[OK] Moved detection plots to $OUTPUT_DIR"
    fi

    echo ">>> Finished $MODE  [TensorRT]."
    echo "----------------------------------------------------------"
done

echo -e "\n[DONE] All results organized in: $SCRIPT_DIR/$SESSION_DIR"
