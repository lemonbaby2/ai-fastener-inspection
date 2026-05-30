#!/bin/bash
# ============================================================================
#  run_full_jetson_benchmarks.sh
#  Full sweep for the v2 (full-pic) models on the Jetson Orin Nano.
#
#  Runs benchmark.py --all-seeds for both optimization paths across all
#  three Orin Nano power modes:
#
#      Standard PyTorch (.pt)  @ 15W, 25W, MAXN_SUPER
#      TensorRT       (.engine) @ 15W, 25W, MAXN_SUPER
#
#  Each invocation iterates 7 models x 3 seeds = 21 sub-runs (one per
#  trained checkpoint), so the full sweep = 6 invocations x 21 = 126
#  per-model evaluations. The benchmark.py crash-safe CSV write means
#  partial progress is never lost.
#
#  Telegram notifications are sent at:
#    - sweep start
#    - after each of the 6 (mode, optimization) phases (success or fail)
#    - sweep end / total wall time
#
#  Usage (from ~/Desktop/hafiz):
#      ./run_full_jetson_benchmarks.sh
#
#  Stop with Ctrl-C (the orchestrator will not auto-restart; see the
#  unattended wrapper if you want crash-resume.)
# ============================================================================

# ── CONFIG ──────────────────────────────────────────────────────────────────
# Sudo password for nvpmodel power-mode switching. Override at run time:
#     SUDO_PASS=mypass ./run_full_jetson_benchmarks.sh
MY_PASS="${SUDO_PASS:-jetson}"
MODES=("15w" "25w" "max")

# Optional Telegram bot for unattended-run notifications.
# Leave both blank to disable alerts. Set via env vars:
#     export TG_TOKEN=123:abc
#     export TG_CHAT=987654321
TG_TOKEN="${TG_TOKEN:-}"
TG_CHAT="${TG_CHAT:-}"

# Resolve script directory (so relative paths work regardless of cwd)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# v2 paths (the full-pic models on the Jetson)
ABLATION_SRC="$SCRIPT_DIR/v2/ablation (full pic) complete"
TENSORRT_SRC="$SCRIPT_DIR/v2/tensorrt_engines_full"

# Session output directory (timestamped so reruns don't clash)
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
SESSION_DIR="$SCRIPT_DIR/v2/jetson_full_sweep_$TIMESTAMP"
mkdir -p "$SESSION_DIR"

LOG_FILE="$SESSION_DIR/orchestrator.log"

PYTHON_PATH=$(which python3)

# ── TELEGRAM HELPER ─────────────────────────────────────────────────────────
tg_notify() {
    local msg="$1"
    # Skip silently if no bot configured.
    [[ -z "$TG_TOKEN" || -z "$TG_CHAT" ]] && return 0
    # Best-effort: silently ignore curl failures so a flaky network can't
    # bring down the sweep.
    curl -s -m 10 -o /dev/null \
        -X POST "https://api.telegram.org/bot${TG_TOKEN}/sendMessage" \
        -d chat_id="${TG_CHAT}" \
        -d parse_mode="Markdown" \
        --data-urlencode "text=${msg}" || true
}

log() {
    local msg="$1"
    echo "$(date '+%Y-%m-%d %H:%M:%S')  $msg" | tee -a "$LOG_FILE"
}

# ── PREFLIGHT CHECKS ────────────────────────────────────────────────────────
log "=========================================================="
log " Full Jetson Orin Nano Benchmark Sweep"
log " Session     : $SESSION_DIR"
log " Ablation src: $ABLATION_SRC"
log " TensorRT src: $TENSORRT_SRC"
log " Python      : $PYTHON_PATH"
log "=========================================================="

if [ ! -d "$ABLATION_SRC" ]; then
    msg="ERROR: ablation source not found: $ABLATION_SRC"
    log "$msg"
    tg_notify "❌ Sweep aborted: \`$msg\`"
    exit 1
fi
if [ ! -d "$TENSORRT_SRC" ]; then
    msg="ERROR: TensorRT engines not found: $TENSORRT_SRC"
    log "$msg"
    tg_notify "❌ Sweep aborted: \`$msg\`"
    exit 1
fi

SWEEP_START_EPOCH=$(date +%s)
tg_notify "🏁 *Jetson full sweep started*
Session: \`$(basename $SESSION_DIR)\`
Hardware: Jetson Orin Nano
Modes: 15W / 25W / MAXN_SUPER
Phases: 6 (3 std + 3 trt)"

# ── RUN ONE PHASE ───────────────────────────────────────────────────────────
# Args: <phase-label> <mode> <std|trt> <output-subdir>
run_phase() {
    local phase_label="$1"
    local mode="$2"
    local kind="$3"
    local output_dir="$4"

    local phase_start_epoch
    phase_start_epoch=$(date +%s)

    log "----------------------------------------------------------"
    log " PHASE: $phase_label  (mode=$mode, kind=$kind)"
    log " Output: $output_dir"
    log "----------------------------------------------------------"
    tg_notify "▶️ *${phase_label}* starting…"

    local extra_flag=""
    local src_flag=""
    if [ "$kind" = "trt" ]; then
        extra_flag="--tensorrt"
        src_flag="--tensorrt-dir"
        src_path="$TENSORRT_SRC"
    else
        src_flag="--ablation-dir"
        src_path="$ABLATION_SRC"
    fi

    # sudo -E preserves PYTHONPATH; nvpmodel inside benchmark.py needs sudo
    echo "$MY_PASS" | sudo -S -E "$PYTHON_PATH" "$SCRIPT_DIR/benchmark.py" \
        --jetson \
        --jetson-mode "$mode" \
        --all-seeds \
        $extra_flag \
        "$src_flag" "$src_path" \
        --output-dir "$output_dir" \
        --device 0 \
        2>&1 | tee -a "$LOG_FILE"

    local rc=${PIPESTATUS[1]}
    local phase_end_epoch
    phase_end_epoch=$(date +%s)
    local phase_minutes=$(( (phase_end_epoch - phase_start_epoch) / 60 ))

    if [ $rc -eq 0 ]; then
        log "[OK]  Phase '$phase_label' completed in ${phase_minutes} min."
        tg_notify "✅ *${phase_label}* done in ${phase_minutes} min."
    else
        log "[FAIL] Phase '$phase_label' exited with code $rc after ${phase_minutes} min."
        tg_notify "❌ *${phase_label}* FAILED (exit $rc) after ${phase_minutes} min. Check log: \`$LOG_FILE\`"
    fi

    # Move any leftover Ultralytics detect plots so they don't pollute the next run
    if [ -d "$SCRIPT_DIR/runs/detect" ]; then
        mv "$SCRIPT_DIR/runs/detect" "$output_dir/val_plots_leftover" 2>/dev/null || true
    fi
}

# ── PHASE 1: Standard PyTorch across power modes ────────────────────────────
for MODE in "${MODES[@]}"; do
    OUT="$SESSION_DIR/std_results_${MODE}"
    run_phase "Standard PyTorch @ ${MODE}" "$MODE" "std" "$OUT"
done

# ── PHASE 2: TensorRT FP16 across power modes ───────────────────────────────
for MODE in "${MODES[@]}"; do
    OUT="$SESSION_DIR/trt_results_${MODE}"
    run_phase "TensorRT FP16 @ ${MODE}" "$MODE" "trt" "$OUT"
done

# ── FINAL SUMMARY ───────────────────────────────────────────────────────────
SWEEP_END_EPOCH=$(date +%s)
TOTAL_HOURS=$(awk "BEGIN {printf \"%.1f\", ($SWEEP_END_EPOCH - $SWEEP_START_EPOCH) / 3600}")

log "=========================================================="
log " Full sweep complete in ${TOTAL_HOURS} hours."
log " All results under: $SESSION_DIR"
log "=========================================================="

tg_notify "🎉 *Jetson full sweep complete*
Total: ${TOTAL_HOURS} h
Results: \`$(basename $SESSION_DIR)\`
- 3 standard PyTorch phases
- 3 TensorRT FP16 phases
Ready for analysis."
