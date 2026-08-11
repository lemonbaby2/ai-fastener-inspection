"""
================================================================================
  jetson_gui.py  —  Fastener-YOLO Defect Detection GUI (Jetson Nano)
================================================================================
  Real-time conveyor belt inspection system with:

    • Live IP camera feed (LAN / RTSP / USB) with bounding boxes + confidence
    • Defect logic:
        – Wrong nut type: any "Big nut", "Small nut", "Inverted nut" → DEFECT
        – Missing nut: total nuts detected < expected (from parts LUT) → DEFECT
    • Conveyor-belt-aware inspection:
        – Waits for detection count to STABILISE before judging
        – Prevents false "missing" calls when part is only half in frame
    • Detection zone: only counts detections in the centre of the frame
    • Counters: defect / non-defect / per-part-type tallies
    • FPS overlay + confidence display

  Parts LUT:
    Edit parts_lut.json to define expected nut counts per car part type.

  Usage:
      python jetson_gui.py
      python jetson_gui.py --source rtsp://192.168.1.100:554/stream
      python jetson_gui.py --source 0                          # USB cam
      python jetson_gui.py --weights best.engine --imgsz 640
================================================================================
"""

import argparse
import json
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
from collections import Counter, deque
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageTk
from ultralytics import YOLO

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models.runtime_modules import register_ultralytics_modules


# ── Paths ────────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent

# ── Class names (must match data.yaml) ───────────────────────────────────────
CLASS_NAMES = ['2L', '8L', '8R', 'Small', 'XL', 'XR',
               'XL2', 'XR2', 'Nut', 'Small nut', 'Big nut', 'Inverted nut']

NORMAL_NUT_CLASS  = "Nut"                                       # class index 8
DEFECT_NUT_CLASSES = {"Small nut", "Big nut", "Inverted nut"}   # 9, 10, 11
ALL_NUT_CLASSES    = {NORMAL_NUT_CLASS} | DEFECT_NUT_CLASSES

# Colours (BGR for OpenCV)
CLR_NORMAL   = (0, 200, 0)      # green  – correct nut
CLR_DEFECT   = (0, 0, 230)      # red    – wrong nut type
CLR_OTHER    = (230, 165, 0)    # orange – bolts / screws (informational)
CLR_ZONE     = (200, 200, 0)    # cyan   – detection zone border


# ══════════════════════════════════════════════════════════════════════════════
#  PARTS LUT
# ══════════════════════════════════════════════════════════════════════════════
def load_part_lut(path=None):
    """Load {part_name: expected_nut_count} from JSON. Falls back to defaults."""
    p = Path(path) if path else ROOT / "parts_lut.json"
    if p.exists():
        with open(p, "r") as f:
            lut = json.load(f)
        # Strip comment keys
        return {k: v for k, v in lut.items() if not k.startswith("_")}
    # Defaults if no file
    return {
        "2L": 1,
        "Small": 1,
        "XL": 3,
        "XR": 3,
        "XL2": 3,
        "XR2": 3,
        "8L": 2,
        "8R": 2,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  CONVEYOR BELT STATE MACHINE
# ══════════════════════════════════════════════════════════════════════════════
class ConveyorInspector:
    """
    Tracks nut detection counts over frames and decides WHEN to inspect.

    States:
        IDLE      → no part visible, waiting
        DETECTING → part entering frame, counts changing
        RESULT    → inspection done, showing result until part exits
    """
    IDLE      = "IDLE"
    DETECTING = "DETECTING"
    RESULT    = "RESULT"

    def __init__(self, stability_frames=15, exit_frames=10):
        self.stability_frames = stability_frames
        self.exit_frames = exit_frames
        self.state = self.IDLE
        self.count_history = deque(maxlen=stability_frames)
        self.wrong_flag_history = deque(maxlen=stability_frames)
        self.zero_streak = 0
        self.last_result = None

    # ------------------------------------------------------------------
    def update(self, total_nuts, has_wrong):
        """
        Call every frame with (total nut-class detections in zone,
        whether any wrong-type nut was seen this frame).

        Returns True when inspection should be triggered.
        """
        should_inspect = False

        if self.state == self.IDLE:
            if total_nuts > 0:
                self.state = self.DETECTING
                self.count_history.clear()
                self.wrong_flag_history.clear()
                self.count_history.append(total_nuts)
                self.wrong_flag_history.append(has_wrong)
                self.zero_streak = 0

        elif self.state == self.DETECTING:
            if total_nuts == 0:
                self.zero_streak += 1
                if self.zero_streak >= self.exit_frames:
                    # Part left before stabilising — reset
                    self.state = self.IDLE
                    self.count_history.clear()
                    self.wrong_flag_history.clear()
            else:
                self.zero_streak = 0
                self.count_history.append(total_nuts)
                self.wrong_flag_history.append(has_wrong)

                if len(self.count_history) >= self.stability_frames:
                    # Stable if max-min <= 1 across the window
                    if max(self.count_history) - min(self.count_history) <= 1:
                        should_inspect = True

        elif self.state == self.RESULT:
            if total_nuts == 0:
                self.zero_streak += 1
                if self.zero_streak >= self.exit_frames:
                    self.state = self.IDLE
                    self.count_history.clear()
                    self.wrong_flag_history.clear()
                    self.zero_streak = 0
            else:
                self.zero_streak = 0

        return should_inspect

    # ------------------------------------------------------------------
    def get_stable_count(self):
        """Mode of the count history — most robust estimate."""
        if not self.count_history:
            return 0
        return Counter(self.count_history).most_common(1)[0][0]

    def had_wrong_type(self):
        """True if ANY frame in the stability window saw a wrong nut type."""
        return any(self.wrong_flag_history)

    def set_result(self, result_dict):
        self.last_result = result_dict
        self.state = self.RESULT
        self.zero_streak = 0

    def force_inspect(self):
        """Manual trigger — skip stability check."""
        if self.state in (self.IDLE, self.DETECTING):
            self.state = self.DETECTING   # ensure we can transition
            return True
        return False

    def reset(self):
        self.state = self.IDLE
        self.count_history.clear()
        self.wrong_flag_history.clear()
        self.zero_streak = 0
        self.last_result = None


# ══════════════════════════════════════════════════════════════════════════════
#  GUI APPLICATION
# ══════════════════════════════════════════════════════════════════════════════
class DefectDetectionApp:
    """Tkinter GUI for live defect detection on conveyor belt."""

    DISPLAY_W = 960
    DISPLAY_H = 540

    def __init__(self, root, args):
        self.root = root
        self.args = args

        # Model
        self.model = None
        self.weights = Path(args.weights)

        # Camera
        self.cap = None
        self.source = args.source
        self.running = False
        self.frame_queue = queue.Queue(maxsize=2)

        # Detection zone (fraction of frame): left, top, right, bottom
        self.zone = (args.zone_left, 0.0, 1.0 - args.zone_left, 1.0)

        # Parts LUT
        self.part_lut = load_part_lut(args.lut)
        self.part_names = sorted(self.part_lut.keys())

        # Inspector
        self.inspector = ConveyorInspector(
            stability_frames=args.stability_frames,
            exit_frames=args.exit_frames,
        )

        # Counters
        self.total_parts = 0
        self.defect_count = 0
        self.nondefect_count = 0
        self.per_part_counts = {p: {"total": 0, "defect": 0, "pass": 0}
                                for p in self.part_names}

        # FPS tracking
        self.fps = 0.0
        self.frame_times = deque(maxlen=30)

        self._build_gui()

    # ──────────────────────────────────────────────────────────────────────
    #  GUI Layout
    # ──────────────────────────────────────────────────────────────────────
    def _build_gui(self):
        self.root.title("Fastener-YOLO Defect Detection")
        self.root.configure(bg="#1e1e1e")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # ── Main frame ───────────────────────────────────────────────────
        main = tk.Frame(self.root, bg="#1e1e1e")
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Left: camera feed
        left = tk.Frame(main, bg="#1e1e1e")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas_label = tk.Label(left, bg="black")
        self.canvas_label.pack(fill=tk.BOTH, expand=True)

        fps_frame = tk.Frame(left, bg="#1e1e1e")
        fps_frame.pack(fill=tk.X, pady=(4, 0))
        self.fps_label = tk.Label(fps_frame, text="FPS: --", font=("Consolas", 12),
                                  fg="#00ff00", bg="#1e1e1e")
        self.fps_label.pack(side=tk.LEFT)
        self.det_label = tk.Label(fps_frame, text="Detections: --", font=("Consolas", 12),
                                  fg="#cccccc", bg="#1e1e1e")
        self.det_label.pack(side=tk.RIGHT)

        # Right: controls + status
        right = tk.Frame(main, bg="#2d2d2d", width=320)
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        right.pack_propagate(False)

        # ── Part selector ────────────────────────────────────────────────
        tk.Label(right, text="CAR PART TYPE", font=("Segoe UI", 10, "bold"),
                 fg="#aaaaaa", bg="#2d2d2d").pack(pady=(12, 2))
        self.part_var = tk.StringVar(value=self.part_names[0] if self.part_names else "")
        part_combo = ttk.Combobox(right, textvariable=self.part_var,
                                  values=self.part_names, state="readonly", width=28)
        part_combo.pack(pady=(0, 4))

        self.expected_label = tk.Label(right, text="Expected nuts: --",
                                       font=("Consolas", 11), fg="#cccccc", bg="#2d2d2d")
        self.expected_label.pack()
        part_combo.bind("<<ComboboxSelected>>", self._on_part_changed)
        self._on_part_changed()

        # ── Status banner ────────────────────────────────────────────────
        self.status_frame = tk.Frame(right, bg="#555555", height=70)
        self.status_frame.pack(fill=tk.X, pady=12, padx=12)
        self.status_frame.pack_propagate(False)
        self.status_label = tk.Label(self.status_frame, text="IDLE",
                                     font=("Segoe UI", 22, "bold"),
                                     fg="white", bg="#555555")
        self.status_label.pack(expand=True)

        # ── Live inspection info ─────────────────────────────────────────
        info = tk.Frame(right, bg="#2d2d2d")
        info.pack(fill=tk.X, padx=12)

        self.nuts_label = tk.Label(info, text="Nuts detected: --",
                                   font=("Consolas", 11), fg="#cccccc", bg="#2d2d2d",
                                   anchor="w")
        self.nuts_label.pack(fill=tk.X)
        self.wrong_label = tk.Label(info, text="Wrong type: --",
                                    font=("Consolas", 11), fg="#cccccc", bg="#2d2d2d",
                                    anchor="w")
        self.wrong_label.pack(fill=tk.X)
        self.conf_label = tk.Label(info, text="Avg confidence: --",
                                   font=("Consolas", 11), fg="#cccccc", bg="#2d2d2d",
                                   anchor="w")
        self.conf_label.pack(fill=tk.X)
        self.reason_label = tk.Label(info, text="",
                                     font=("Consolas", 10), fg="#ff8888", bg="#2d2d2d",
                                     anchor="w", wraplength=280)
        self.reason_label.pack(fill=tk.X, pady=(4, 0))

        # ── Counters ────────────────────────────────────────────────────
        sep = ttk.Separator(right, orient="horizontal")
        sep.pack(fill=tk.X, padx=12, pady=12)

        tk.Label(right, text="COUNTERS", font=("Segoe UI", 10, "bold"),
                 fg="#aaaaaa", bg="#2d2d2d").pack()

        ctr = tk.Frame(right, bg="#2d2d2d")
        ctr.pack(fill=tk.X, padx=12, pady=4)

        self.total_label = tk.Label(ctr, text="Total parts:  0",
                                    font=("Consolas", 12), fg="#cccccc", bg="#2d2d2d",
                                    anchor="w")
        self.total_label.pack(fill=tk.X)
        self.pass_ctr_label = tk.Label(ctr, text="✓ Pass:       0",
                                       font=("Consolas", 12), fg="#44dd44", bg="#2d2d2d",
                                       anchor="w")
        self.pass_ctr_label.pack(fill=tk.X)
        self.defect_ctr_label = tk.Label(ctr, text="✗ Defect:     0",
                                         font=("Consolas", 12), fg="#ff5555", bg="#2d2d2d",
                                         anchor="w")
        self.defect_ctr_label.pack(fill=tk.X)

        # Per-part counter (scrollable in case many parts)
        self.part_ctr_text = tk.Text(ctr, height=5, width=32, font=("Consolas", 10),
                                      bg="#1e1e1e", fg="#cccccc", state="disabled",
                                      relief="flat", borderwidth=0)
        self.part_ctr_text.pack(fill=tk.X, pady=(6, 0))

        # ── Buttons ─────────────────────────────────────────────────────
        btn_frame = tk.Frame(right, bg="#2d2d2d")
        btn_frame.pack(fill=tk.X, padx=12, pady=12, side=tk.BOTTOM)

        self.start_btn = tk.Button(btn_frame, text="▶  START", width=12,
                                   font=("Segoe UI", 10, "bold"),
                                   bg="#2ea043", fg="white", command=self._start)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 4))

        self.stop_btn = tk.Button(btn_frame, text="■  STOP", width=12,
                                  font=("Segoe UI", 10, "bold"),
                                  bg="#da3633", fg="white", command=self._stop,
                                  state="disabled")
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 4))

        tk.Button(btn_frame, text="⟳", width=3,
                  font=("Segoe UI", 10), bg="#555555", fg="white",
                  command=self._reset_counters).pack(side=tk.LEFT, padx=(0, 4))

        tk.Button(btn_frame, text="INSPECT", width=9,
                  font=("Segoe UI", 10), bg="#1f6feb", fg="white",
                  command=self._force_inspect).pack(side=tk.RIGHT)

    # ──────────────────────────────────────────────────────────────────────
    #  Controls
    # ──────────────────────────────────────────────────────────────────────
    def _on_part_changed(self, event=None):
        part = self.part_var.get()
        n = self.part_lut.get(part, "?")
        self.expected_label.config(text=f"Expected nuts: {n}")

    def _start(self):
        if self.running:
            return
        # Open camera
        src = self.source
        try:
            src = int(src)
        except ValueError:
            pass
        self.cap = cv2.VideoCapture(src)
        if not self.cap.isOpened():
            self._set_status("CAM ERROR", "#da3633")
            return

        # Load model
        if self.model is None:
            self._set_status("LOADING MODEL…", "#e3b341")
            self.root.update_idletasks()
            if not self.weights.exists():
                self._set_status("NO WEIGHTS", "#da3633")
                return
            register_ultralytics_modules()
            self.model = YOLO(str(self.weights), task="detect")

        self.running = True
        self.inspector.reset()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self._set_status("IDLE", "#555555")

        self.capture_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.capture_thread.start()
        self._update_gui()

    def _stop(self):
        self.running = False
        if self.cap:
            self.cap.release()
            self.cap = None
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self._set_status("STOPPED", "#555555")

    def _on_close(self):
        self.running = False
        if self.cap:
            self.cap.release()
        self.root.destroy()

    def _reset_counters(self):
        self.total_parts = 0
        self.defect_count = 0
        self.nondefect_count = 0
        for p in self.per_part_counts:
            self.per_part_counts[p] = {"total": 0, "defect": 0, "pass": 0}
        self._refresh_counters()

    # ──────────────────────────────────────────────────────────────────────
    #  Capture + inference thread
    # ──────────────────────────────────────────────────────────────────────
    def _capture_loop(self):
        while self.running and self.cap and self.cap.isOpened():
            ret, frame = self.cap.read()
            if not ret:
                time.sleep(0.01)
                continue

            t0 = time.perf_counter()

            # Inference
            results = self.model.predict(
                source=frame,
                imgsz=self.args.imgsz,
                conf=self.args.conf,
                iou=0.6,
                verbose=False,
                device=self.args.device,
            )

            dt = time.perf_counter() - t0

            # Process detections → counts inside detection zone
            frame_h, frame_w = frame.shape[:2]
            info = self._process_detections(results[0], frame_w, frame_h)
            info["dt"] = dt

            # Annotate frame
            annotated = self._annotate_frame(frame, results[0], info)

            # Push to GUI thread (drop if queue full)
            try:
                self.frame_queue.put_nowait((annotated, info))
            except queue.Full:
                pass

    def _process_detections(self, result, frame_w, frame_h):
        """
        Filter detections by zone, separate correct/wrong nuts, collect confs.
        """
        zx1 = frame_w * self.zone[0]
        zy1 = frame_h * self.zone[1]
        zx2 = frame_w * self.zone[2]
        zy2 = frame_h * self.zone[3]

        correct_nuts = 0
        wrong_nuts = 0
        wrong_details = []
        all_confs = []
        nut_confs = []
        total_in_zone = 0

        boxes = result.boxes
        for i in range(len(boxes)):
            x1, y1, x2, y2 = boxes.xyxy[i].cpu().numpy()
            cls_id = int(boxes.cls[i].cpu())
            conf = float(boxes.conf[i].cpu())
            cx = (x1 + x2) / 2
            cy = (y1 + y2) / 2
            cname = CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else str(cls_id)

            # Check if centre is inside detection zone
            in_zone = (zx1 <= cx <= zx2) and (zy1 <= cy <= zy2)

            if in_zone and cname in ALL_NUT_CLASSES:
                total_in_zone += 1
                all_confs.append(conf)
                nut_confs.append(conf)
                if cname == NORMAL_NUT_CLASS:
                    correct_nuts += 1
                else:
                    wrong_nuts += 1
                    wrong_details.append(f"{cname} ({conf:.2f})")
            elif in_zone:
                all_confs.append(conf)

        return {
            "correct_nuts": correct_nuts,
            "wrong_nuts": wrong_nuts,
            "total_nuts": correct_nuts + wrong_nuts,
            "wrong_details": wrong_details,
            "avg_conf": float(np.mean(nut_confs)) if nut_confs else 0.0,
            "all_confs": all_confs,
            "total_dets": len(boxes),
        }

    def _annotate_frame(self, frame, result, info):
        """Draw bounding boxes, zone, FPS, confidence on the frame."""
        frame = frame.copy()
        frame_h, frame_w = frame.shape[:2]

        # Draw detection zone
        zx1 = int(frame_w * self.zone[0])
        zy1 = int(frame_h * self.zone[1])
        zx2 = int(frame_w * self.zone[2])
        zy2 = int(frame_h * self.zone[3])
        cv2.rectangle(frame, (zx1, zy1), (zx2, zy2), CLR_ZONE, 2)

        # Draw bounding boxes
        boxes = result.boxes
        for i in range(len(boxes)):
            x1, y1, x2, y2 = [int(v) for v in boxes.xyxy[i].cpu().numpy()]
            cls_id = int(boxes.cls[i].cpu())
            conf = float(boxes.conf[i].cpu())
            cname = CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else str(cls_id)

            if cname == NORMAL_NUT_CLASS:
                color = CLR_NORMAL
            elif cname in DEFECT_NUT_CLASSES:
                color = CLR_DEFECT
            else:
                color = CLR_OTHER

            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            label = f"{cname} {conf:.2f}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
            cv2.rectangle(frame, (x1, y1 - th - 6), (x1 + tw, y1), color, -1)
            cv2.putText(frame, label, (x1, y1 - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1,
                        cv2.LINE_AA)

        # State overlay (top-left)
        state = self.inspector.state
        if state == ConveyorInspector.RESULT and self.inspector.last_result:
            tag = self.inspector.last_result.get("verdict", "")
            overlay_color = (0, 200, 0) if tag == "PASS" else (0, 0, 230)
        elif state == ConveyorInspector.DETECTING:
            tag = "DETECTING…"
            overlay_color = (0, 200, 230)
        else:
            tag = "IDLE"
            overlay_color = (150, 150, 150)

        cv2.putText(frame, tag, (12, 36),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, overlay_color, 2, cv2.LINE_AA)

        return frame

    # ──────────────────────────────────────────────────────────────────────
    #  GUI update (runs on main thread)
    # ──────────────────────────────────────────────────────────────────────
    def _update_gui(self):
        if not self.running:
            return

        try:
            annotated, info = self.frame_queue.get_nowait()
        except queue.Empty:
            self.root.after(15, self._update_gui)
            return

        # ── FPS ──────────────────────────────────────────────────────────
        self.frame_times.append(info["dt"])
        if self.frame_times:
            self.fps = 1.0 / (sum(self.frame_times) / len(self.frame_times))
        self.fps_label.config(text=f"FPS: {self.fps:.1f}")
        self.det_label.config(text=f"Detections: {info['total_dets']}")

        # ── Conveyor state machine ───────────────────────────────────────
        should_inspect = self.inspector.update(
            info["total_nuts"], info["wrong_nuts"] > 0,
        )

        if should_inspect:
            self._perform_inspection(info)

        # ── Update live info labels ──────────────────────────────────────
        self.nuts_label.config(text=f"Nuts detected: {info['total_nuts']}")
        wrong_str = ", ".join(info["wrong_details"]) if info["wrong_details"] else "None"
        self.wrong_label.config(
            text=f"Wrong type: {info['wrong_nuts']}",
            fg="#ff5555" if info["wrong_nuts"] > 0 else "#cccccc",
        )
        self.conf_label.config(
            text=f"Avg confidence: {info['avg_conf']:.3f}" if info['avg_conf'] > 0 else "Avg confidence: --"
        )

        # Status banner colour
        state = self.inspector.state
        if state == ConveyorInspector.IDLE:
            self._set_status("IDLE", "#555555")
            self.reason_label.config(text="")
        elif state == ConveyorInspector.DETECTING:
            filled = len(self.inspector.count_history)
            needed = self.inspector.stability_frames
            self._set_status(f"DETECTING ({filled}/{needed})", "#e3b341")
            self.reason_label.config(text="Waiting for part to stabilise…")
        elif state == ConveyorInspector.RESULT and self.inspector.last_result:
            res = self.inspector.last_result
            if res["verdict"] == "PASS":
                self._set_status("✓ PASS", "#2ea043")
            else:
                self._set_status("✗ DEFECT", "#da3633")
            self.reason_label.config(text=res.get("reason", ""))

        # ── Display frame ────────────────────────────────────────────────
        frame_rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame_rgb)

        # Fit to display area while keeping aspect ratio
        img.thumbnail((self.DISPLAY_W, self.DISPLAY_H), Image.LANCZOS)
        imgtk = ImageTk.PhotoImage(image=img)
        self.canvas_label.imgtk = imgtk  # prevent GC
        self.canvas_label.config(image=imgtk)

        self.root.after(1, self._update_gui)

    # ──────────────────────────────────────────────────────────────────────
    #  Inspection logic
    # ──────────────────────────────────────────────────────────────────────
    def _perform_inspection(self, info):
        """Run defect logic and update counters."""
        part = self.part_var.get()
        expected = self.part_lut.get(part, 0)

        # Use mode of count history for robustness
        stable_count = self.inspector.get_stable_count()
        had_wrong = self.inspector.had_wrong_type()

        reasons = []
        is_defect = False

        # Check 1: wrong nut type
        if had_wrong or info["wrong_nuts"] > 0:
            is_defect = True
            reasons.append(f"Wrong nut type detected: {', '.join(info['wrong_details']) or 'seen in prior frames'}")

        # Check 2: missing nuts
        if stable_count < expected:
            is_defect = True
            reasons.append(f"Missing nuts: {stable_count} detected, {expected} expected")

        verdict = "DEFECT" if is_defect else "PASS"
        reason_text = " | ".join(reasons) if reasons else f"All {stable_count} nuts OK"

        result = {
            "verdict": verdict,
            "reason": reason_text,
            "part": part,
            "expected": expected,
            "detected": stable_count,
            "wrong_count": info["wrong_nuts"],
            "avg_conf": info["avg_conf"],
        }
        self.inspector.set_result(result)

        # Update counters
        self.total_parts += 1
        if is_defect:
            self.defect_count += 1
        else:
            self.nondefect_count += 1

        if part in self.per_part_counts:
            self.per_part_counts[part]["total"] += 1
            if is_defect:
                self.per_part_counts[part]["defect"] += 1
            else:
                self.per_part_counts[part]["pass"] += 1

        self._refresh_counters()

    def _force_inspect(self):
        """Manual inspect trigger (bypasses stability wait)."""
        if not self.running:
            return
        # Grab the latest info from queue if available
        try:
            _, info = self.frame_queue.get_nowait()
        except queue.Empty:
            info = {"correct_nuts": 0, "wrong_nuts": 0, "total_nuts": 0,
                    "wrong_details": [], "avg_conf": 0, "all_confs": [],
                    "total_dets": 0}
        self.inspector.force_inspect()
        self._perform_inspection(info)

    # ──────────────────────────────────────────────────────────────────────
    #  UI helpers
    # ──────────────────────────────────────────────────────────────────────
    def _set_status(self, text, bg_color):
        self.status_frame.config(bg=bg_color)
        self.status_label.config(text=text, bg=bg_color)

    def _refresh_counters(self):
        self.total_label.config(text=f"Total parts:  {self.total_parts}")
        self.pass_ctr_label.config(text=f"✓ Pass:       {self.nondefect_count}")
        self.defect_ctr_label.config(text=f"✗ Defect:     {self.defect_count}")

        # Per-part breakdown
        self.part_ctr_text.config(state="normal")
        self.part_ctr_text.delete("1.0", tk.END)
        for p, c in self.per_part_counts.items():
            if c["total"] > 0:
                self.part_ctr_text.insert(tk.END,
                    f"  {p}: {c['total']} (✓{c['pass']} ✗{c['defect']})\n")
        self.part_ctr_text.config(state="disabled")


# ══════════════════════════════════════════════════════════════════════════════
#  CLI + ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════
def parse_args():
    parser = argparse.ArgumentParser(description="Fastener-YOLO Defect Detection GUI")
    parser.add_argument(
        "--weights", type=str,
        default=str(ROOT / "runs" / "ablation" / "fastener_yolo" / "weights" / "best.pt"),
        help="Path to model weights (.pt or .engine)",
    )
    parser.add_argument(
        "--source", type=str, default="rtsp://192.168.1.100:554/stream",
        help="Camera source: RTSP URL, HTTP URL, or integer for USB cam (default: RTSP)",
    )
    parser.add_argument("--imgsz", type=int, default=640, help="Inference image size")
    parser.add_argument("--conf", type=float, default=0.5,
                        help="Confidence threshold (default: 0.5 — higher for production)")
    parser.add_argument("--device", type=str, default="0", help="Device: '0' for GPU")
    parser.add_argument(
        "--lut", type=str, default=None,
        help="Path to parts_lut.json (default: auto-detect next to script)",
    )
    parser.add_argument("--zone-left", type=float, default=0.15,
                        help="Detection zone margin from left/right edges (0-0.4, default: 0.15)")
    parser.add_argument("--stability-frames", type=int, default=15,
                        help="Frames with stable count before inspection (default: 15)")
    parser.add_argument("--exit-frames", type=int, default=10,
                        help="Consecutive zero-detection frames to confirm part exit (default: 10)")
    return parser.parse_args()


def main():
    args = parse_args()

    # Patch custom modules if weights belong to a custom model
    wname = Path(args.weights).parent.parent.name
    if wname in {"yolov8n_cbam", "yolov8n_dsconv", "fastener_yolo"}:
        try:
            from ultralytics.nn.modules.conv import CBAM, DSConv
        except ImportError:
            import subprocess, sys
            patch = ROOT / "patch_ultralytics.py"
            if patch.exists():
                subprocess.run([sys.executable, str(patch)], check=True)

    root = tk.Tk()
    app = DefectDetectionApp(root, args)
    root.mainloop()


if __name__ == "__main__":
    main()
