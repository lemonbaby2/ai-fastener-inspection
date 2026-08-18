#!/usr/bin/env python3
"""Persistent TensorRT parser with an auditable multilingual safety lexicon."""

import json
import os
import re
import threading
import time
from pathlib import Path

import numpy as np
import tensorrt as trt
import torch
from fastapi import FastAPI
from pydantic import BaseModel


COMMAND_DIR = Path(os.environ.get("GINGER_COMMAND_MODEL_DIR", "/models/humanoid_lang_cmd_v5"))
GATE_DIR = Path(os.environ.get("GINGER_GATE_MODEL_DIR", "/models/humanoid_lang_gate_v2d"))
GATE_THRESHOLD = float(os.environ.get("GINGER_GATE_THRESHOLD", "0.90"))
PARSER_REVISION = "lexical-navigation-v10"


class InferRequest(BaseModel):
    text: str


class CommandSafeRequest(BaseModel):
    text: str
    confirm: bool = False
    mode: str = "dry_run"


def normalize_text(text):
    mapping = str.maketrans({
        "\u7d05": "\u7ea2", "\u7da0": "\u7eff", "\u85cd": "\u84dd", "\u9ec3": "\u9ec4",
        "\u908a": "\u8fb9", "\u63ee": "\u6325", "\u8f49": "\u8f6c", "\u5f8c": "\u540e",
        "\u9032": "\u8fdb", "\u958b": "\u5f00", "\u95dc": "\u5173", "\u555f": "\u542f",
        "\u52d5": "\u52a8", "\u5716": "\u56fe", "\u5c0e": "\u5bfc",
    })
    return re.sub(r"\s+", "", (text or "").translate(mapping).strip().lower())[:128]


def command_template(intent="unknown", direction=None, safety_stop=False):
    return {
        "intent": intent,
        "target": {"object": None, "color": None, "person": None, "location": None},
        "parameters": {
            "destination": None,
            "direction": direction,
            "speed": "normal",
            "gesture": None,
        },
        "constraints": {
            "avoid": [],
            "confirm": intent == "navigate",
            "safety_stop": safety_stop,
        },
    }


LEXICAL_PATTERNS = (
    ("stop", None, re.compile(r"(?:\u505c\u6b62|\u505c\u4e0b|\u4e0d\u8981\u52a8|\u6025\u505c|stop|halt|freeze)")),
    ("navigate", "backward", re.compile(r"(?:\u5411?\u540e\u9000|\u540e\u9000|\u5012\u8f66|\u884c\u540e|go?back(?:ward)?|reverse)")),
    ("navigate", "left", re.compile(r"(?:\u5411?\u5de6\u8f6c|\u5de6\u8f6c|\u8f6c\u5de6|turnleft|rotateleft)")),
    ("navigate", "right", re.compile(r"(?:\u5411?\u53f3\u8f6c|\u53f3\u8f6c|\u8f6c\u53f3|turnright|rotateright)")),
    ("navigate", "forward", re.compile(r"(?:\u5411?\u524d\u8d70|\u524d\u8fdb|\u884c\u524d|\u76f4\u884c|goforward|moveforward|straightahead)")),
)


def lexical_command(text):
    """Return only explicitly whitelisted motion intents.

    This layer is deliberately narrow. It fixes safety-critical direction
    confusion without pretending the small TensorRT classifier understands
    arbitrary language.
    """
    compact = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)
    for intent, direction, pattern in LEXICAL_PATTERNS:
        if pattern.search(compact):
            return command_template(intent, direction, intent == "stop")
    return None


def encode(text, vocab, max_len, device):
    unknown = vocab.get("<unk>", 1)
    padding = vocab.get("<pad>", 0)
    ids = [vocab.get(char, unknown) for char in text[:max_len]]
    length = max(1, len(ids))
    ids.extend([padding] * (max_len - len(ids)))
    return (
        torch.tensor([ids], dtype=torch.long, device=device),
        torch.tensor([length], dtype=torch.long, device=device),
    )


def build_command(flat):
    return {
        "intent": flat["intent"],
        "target": {
            "object": None if flat["object"] == "none" else flat["object"],
            "color": None if flat["color"] == "none" else flat["color"],
            "person": None if flat["person"] == "none" else flat["person"],
            "location": None if flat["location"] == "none" else flat["location"],
        },
        "parameters": {
            "destination": None if flat["destination"] == "none" else flat["destination"],
            "direction": None,
            "speed": flat["speed"],
            "gesture": None if flat["gesture"] == "none" else flat["gesture"],
        },
        "constraints": {
            "avoid": [],
            "confirm": flat["confirm"] == "true",
            "safety_stop": flat["safety_stop"] == "true",
        },
    }


def find_gate_model():
    configured = os.environ.get("GINGER_GATE_MODEL_PATH")
    if configured:
        return Path(configured)
    configured_name = os.environ.get("GINGER_GATE_MODEL_NAME")
    if configured_name:
        return GATE_DIR / configured_name
    for name in ("humanoid_lang_gate_v2d.torchscript", "humanoid_lang_gate_v1.torchscript"):
        candidate = GATE_DIR / name
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"no supported gate TorchScript model found under {GATE_DIR}")


def safety_review(infer_result, confirm, mode):
    command = infer_result.get("command") or {}
    constraints = command.get("constraints") or {}
    accepted = bool(infer_result.get("accepted"))
    reasons = []
    warnings = []
    requires_confirm = False
    mode = mode or "dry_run"
    if command.get("intent") in {"pick", "place", "move", "navigate", "approach"}:
        constraints["confirm"] = True
    if constraints.get("safety_stop") or command.get("intent") == "stop":
        allowed = True
        warnings.append("safety_stop has highest priority")
    elif not accepted:
        allowed = False
        reasons.append(infer_result.get("reason") or "command gate rejected text")
    elif constraints.get("confirm") and not confirm:
        allowed = False
        requires_confirm = True
        reasons.append("command requires confirmation")
    else:
        allowed = True
    if allowed and mode != "execute":
        warnings.append("dry_run mode; robot action not executed")
    return {
        "allowed": allowed,
        "requires_confirm": requires_confirm,
        "mode": mode,
        "reasons": reasons,
        "warnings": warnings,
    }


class Models:
    def __init__(self):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.gate_device = self.device
        self.lock = threading.Lock()
        self.command_meta = json.loads((COMMAND_DIR / "vocab.json").read_text(encoding="utf-8"))
        logger = trt.Logger(trt.Logger.ERROR)
        self.runtime = trt.Runtime(logger)
        self.engine = self.runtime.deserialize_cuda_engine((COMMAND_DIR / "humanoid_lang_v5.engine").read_bytes())
        if self.engine is None:
            raise RuntimeError("failed to load humanoid_lang_v5.engine")
        self.context = self.engine.create_execution_context()
        self.tensor_names = [self.engine.get_tensor_name(index) for index in range(self.engine.num_io_tensors)]
        self.input_names = [name for name in self.tensor_names if self.engine.get_tensor_mode(name) == trt.TensorIOMode.INPUT]
        self.output_names = [name for name in self.tensor_names if self.engine.get_tensor_mode(name) == trt.TensorIOMode.OUTPUT]
        self.gate_model_path = find_gate_model()
        self.gate_meta = json.loads((GATE_DIR / "vocab.json").read_text(encoding="utf-8"))
        self.gate = torch.jit.load(str(self.gate_model_path), map_location=self.gate_device)
        self.gate.eval()

    @torch.no_grad()
    def gate_score(self, text):
        ids, lengths = encode(text, self.gate_meta["vocab"], self.gate_meta["max_len"], self.gate_device)
        return float(self.gate(ids, lengths).softmax(dim=1)[0, 1].item())

    def infer_command(self, text):
        ids, lengths = encode(text, self.command_meta["vocab"], self.command_meta["max_len"], "cuda")
        outputs = {}
        for name in self.output_names:
            outputs[name] = torch.empty(tuple(self.context.get_tensor_shape(name)), dtype=torch.float32, device="cuda")
            self.context.set_tensor_address(name, outputs[name].data_ptr())
        for name in self.input_names:
            shape = tuple(self.context.get_tensor_shape(name))
            self.context.set_tensor_address(name, ids.data_ptr() if len(shape) == 2 else lengths.data_ptr())
        stream = torch.cuda.current_stream()
        self.context.execute_async_v3(stream_handle=stream.cuda_stream)
        stream.synchronize()
        flat = {}
        for name, output in zip(self.command_meta["slot_names"], [outputs[item] for item in self.output_names]):
            flat[name] = self.command_meta["slots"][name][int(np.argmax(output.detach().cpu().numpy()[0]))]
        return build_command(flat)

    def infer(self, raw_text):
        text = normalize_text(raw_text)
        if not text:
            return {"accepted": False, "reason": "empty command", "text": text}
        lexical = lexical_command(text)
        if lexical is not None:
            return {
                "accepted": True,
                "text": text,
                "parser": PARSER_REVISION,
                "gate": {"command_probability": 1.0, "threshold": GATE_THRESHOLD, "source": "lexical_whitelist"},
                "command": lexical,
                "reason": None,
            }
        with self.lock:
            gate_probability = self.gate_score(text)
            command = self.infer_command(text)
        accepted = gate_probability >= GATE_THRESHOLD and command.get("intent") != "unknown"
        return {
            "accepted": accepted,
            "text": text,
            "parser": "tensorrt_v5",
            "gate": {"command_probability": round(gate_probability, 6), "threshold": GATE_THRESHOLD, "source": "torchscript_gate"},
            "command": command,
            "reason": None if accepted else "command gate rejected text",
        }


MODELS = Models()
APP = FastAPI(title="Ginger DGX Command Model", version="1.1")


@APP.get("/health")
def health():
    return {
        "ok": True,
        "device": MODELS.device,
        "gate_device": MODELS.gate_device,
        "command_engine": str(COMMAND_DIR / "humanoid_lang_v5.engine"),
        "gate_model": str(MODELS.gate_model_path),
        "gate_threshold": GATE_THRESHOLD,
        "parser_revision": PARSER_REVISION,
        "lexical_directions": ["forward", "backward", "left", "right", "stop"],
    }


def run_infer(request):
    started = time.perf_counter()
    result = MODELS.infer(request.text)
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return result


@APP.post("/infer")
def infer(request: InferRequest):
    return run_infer(request)


@APP.post("/command")
def command(request: InferRequest):
    return run_infer(request)


@APP.post("/command_safe")
def command_safe(request: CommandSafeRequest):
    result = run_infer(request)
    result["safety"] = safety_review(result, request.confirm, request.mode)
    return result


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(APP, host="0.0.0.0", port=int(os.environ.get("GINGER_COMMAND_PORT", "18081")))
