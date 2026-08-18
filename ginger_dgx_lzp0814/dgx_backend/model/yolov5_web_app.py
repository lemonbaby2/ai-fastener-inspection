import os
import sys
import threading
import time
from pathlib import Path

import cv2
import gradio as gr
import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse


REPO_DIR = Path("/opt/yolov5")
MODEL_DIR = Path(os.getenv("YOLO_MODEL_DIR", "/models"))
MODEL_NAME = os.getenv("YOLO_MODEL", "yolov5s.pt")
CONFIDENCE = float(os.getenv("YOLO_CONFIDENCE", "0.30"))
MIN_CONFIDENCE = float(os.getenv("YOLO_MIN_CONFIDENCE", "0.10"))
IOU = float(os.getenv("YOLO_IOU", "0.45"))
IMAGE_SIZE = int(os.getenv("YOLO_IMAGE_SIZE", "640"))
MAX_IMAGE_BYTES = int(os.getenv("YOLO_MAX_IMAGE_BYTES", str(8 * 1024 * 1024)))

LABEL_ZH = {
    "person": "人",
    "chair": "椅子",
    "cup": "水杯",
    "bottle": "瓶子",
    "laptop": "笔记本电脑",
    "tv": "屏幕/显示器",
    "keyboard": "键盘",
    "mouse": "鼠标",
    "cell phone": "手机",
    "book": "书",
    "clock": "时钟",
    "backpack": "背包",
    "potted plant": "盆栽",
    "dining table": "桌子",
    "tie": "领带",
    "bowl": "碗",
    "fork": "叉子",
    "spoon": "勺子",
    "knife": "餐刀",
    "sports ball": "球",
    "door": "门",
    "lamp": "灯",
    "red_ball": "红色小球",
    "green_ball": "绿色小球",
    "blue_ball": "蓝色小球",
    "yellow_ball": "黄色小球",
}
DISPLAY_ALIASES = {
    "laptop": ["电脑", "笔记本电脑"],
    "tv": ["屏幕", "显示器", "电视"],
    "cup": ["水杯", "杯子"],
    "person": ["人", "人员"],
    "chair": ["椅子"],
    "dining table": ["桌子", "餐桌"],
    "tie": ["领带"],
    "bowl": ["碗"],
    "fork": ["叉子", "餐叉"],
    "spoon": ["勺子", "汤匙"],
}
CLASS_MIN_CONFIDENCE = {
    "person": 0.25,
}

sys.path.insert(0, str(REPO_DIR))
from utils.downloads import attempt_download  # noqa: E402


MODEL_DIR.mkdir(parents=True, exist_ok=True)
weights = attempt_download(MODEL_DIR / MODEL_NAME)
model = torch.hub.load(str(REPO_DIR), "custom", path=str(weights), source="local")
model.conf = CONFIDENCE
model.iou = IOU
model_lock = threading.Lock()


def ball_color(image, box):
    x1, y1, x2, y2 = [int(round(value)) for value in box]
    crop = image[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
    if crop.size == 0:
        return None, 0.0
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    masks = {
        "red_ball": cv2.inRange(hsv, np.array([0, 80, 50]), np.array([10, 255, 255])) | cv2.inRange(hsv, np.array([170, 80, 50]), np.array([179, 255, 255])),
        "green_ball": cv2.inRange(hsv, np.array([35, 60, 40]), np.array([85, 255, 255])),
        "blue_ball": cv2.inRange(hsv, np.array([90, 70, 40]), np.array([135, 255, 255])),
        "yellow_ball": cv2.inRange(hsv, np.array([18, 80, 60]), np.array([35, 255, 255])),
    }
    scores = {name: float(np.count_nonzero(mask)) / float(mask.size) for name, mask in masks.items()}
    label = max(scores, key=scores.get)
    return (label, scores[label]) if scores[label] >= 0.15 else (None, scores[label])


def enhance_low_light(image, mode="auto"):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    luma = float(np.mean(gray))
    if mode == "off" or (mode == "auto" and luma >= 72.0):
        return image, {"mode": "off", "input_luma": round(luma, 1)}
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lightness, channel_a, channel_b = cv2.split(lab)
    lightness = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8)).apply(lightness)
    enhanced = cv2.cvtColor(cv2.merge((lightness, channel_a, channel_b)), cv2.COLOR_LAB2BGR)
    gamma = 0.62 if luma >= 35.0 else 0.48
    lookup = np.array([((value / 255.0) ** gamma) * 255 for value in range(256)], dtype=np.uint8)
    enhanced = cv2.LUT(enhanced, lookup)
    output_luma = float(np.mean(cv2.cvtColor(enhanced, cv2.COLOR_BGR2GRAY)))
    return enhanced, {"mode": "clahe_gamma", "input_luma": round(luma, 1), "output_luma": round(output_luma, 1), "gamma": gamma}


def run_detection(image, render=False, confidence=None, enhance="auto"):
    if image is None:
        raise ValueError("image is required")
    threshold = max(MIN_CONFIDENCE, min(0.60, float(CONFIDENCE if confidence is None else confidence)))
    inference_image, preprocessing = enhance_low_light(image, enhance)
    started = time.perf_counter()
    with model_lock, torch.inference_mode():
        previous_confidence = float(model.conf)
        try:
            model.conf = threshold
            results = model(inference_image, size=IMAGE_SIZE)
            rows = results.xyxy[0].detach().cpu().numpy()
            names = results.names
            rendered = results.render()[0] if render else None
        finally:
            model.conf = previous_confidence
    detections = []
    suppressed = 0
    for x1, y1, x2, y2, confidence, class_id in rows:
        label = str(names[int(class_id)])
        if float(confidence) < CLASS_MIN_CONFIDENCE.get(label, threshold):
            suppressed += 1
            continue
        bbox = [round(float(x1), 1), round(float(y1), 1), round(float(x2), 1), round(float(y2), 1)]
        source = "yolo"
        color_score = None
        if label == "sports ball":
            colored_label, color_score = ball_color(image, bbox)
            if colored_label:
                label = colored_label
                source = "yolo+saturation_hsv"
        detections.append({
            "class_id": int(class_id),
            "label": label,
            "label_zh": LABEL_ZH.get(label, label),
            "class_en": label,
            "class_zh": LABEL_ZH.get(label, label),
            "aliases": DISPLAY_ALIASES.get(label, []),
            "confidence": round(float(confidence), 4),
            "box": bbox,
            "bbox": bbox,
            "source": source,
            "color_score": round(color_score, 4) if color_score is not None else None,
        })
    return {
        "detections": detections,
        "objects": detections,
        "count": len(detections),
        "suppressed_count": suppressed,
        "inference_ms": round((time.perf_counter() - started) * 1000, 2),
        "width": int(image.shape[1]),
        "height": int(image.shape[0]),
        "model": MODEL_NAME,
        "device": str(next(model.model.parameters()).device),
        "confidence_threshold": threshold,
        "preprocessing": preprocessing,
        "rendered": rendered,
    }


def decode_jpeg(payload):
    if not payload or len(payload) > MAX_IMAGE_BYTES:
        raise ValueError("image payload is empty or too large")
    image = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("cannot decode JPEG image")
    return image


def public_result(result):
    return {key: value for key, value in result.items() if key != "rendered"}


def detect_upload(image):
    if image is None:
        return None, {"ok": False, "error": "请选择图片"}
    result = run_detection(image, render=True)
    return result["rendered"], {"ok": True, **public_result(result)}


api = FastAPI(title="Ginger YOLO vision API", version="2.0")


@api.get("/health")
def health():
    return {
        "ok": True,
        "model": MODEL_NAME,
        "device": str(next(model.model.parameters()).device),
        "confidence": CONFIDENCE,
        "image_size": IMAGE_SIZE,
        "native_classes": len(model.names),
        "coco_classes_ready": ["person", "chair", "cup", "laptop", "tv", "keyboard", "mouse", "dining table", "tie", "bowl", "fork", "spoon", "sports ball"],
        "color_postprocess": ["red_ball", "green_ball", "blue_ball", "yellow_ball"],
        "custom_training_required": ["door", "lamp", "red_ball", "green_ball", "blue_ball", "yellow_ball"],
    }


@api.post("/api/detect")
async def detect(request: Request):
    try:
        image = decode_jpeg(await request.body())
        confidence = request.query_params.get("confidence")
        enhance = str(request.query_params.get("enhance", "auto")).lower()
        if enhance not in {"auto", "off", "on"}:
            raise ValueError("enhance must be auto, on or off")
        return JSONResponse({"ok": True, **public_result(run_detection(image, confidence=confidence, enhance=enhance))})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


with gr.Blocks(title="Ginger YOLOv5 视觉检测") as demo:
    gr.Markdown("# Ginger YOLOv5 视觉检测")
    with gr.Row():
        upload_input = gr.Image(type="numpy", label="上传图片")
        upload_output = gr.Image(type="numpy", label="检测结果")
    detection_json = gr.JSON(label="结构化结果")
    submit_button = gr.Button("检测", variant="primary")
    submit_button.click(
        detect_upload,
        inputs=upload_input,
        outputs=[upload_output, detection_json],
        concurrency_limit=1,
    )


app = gr.mount_gradio_app(api, demo, path="/ui")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=7861, log_level="info")
