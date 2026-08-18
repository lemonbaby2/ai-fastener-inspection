#!/usr/bin/env python3
"""Language normalization, command matching and auditable task state storage."""

from __future__ import annotations

import copy
import json
import re
import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TERMINAL_STATES = {"succeeded", "failed", "rejected", "cancelled"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_text(value: str) -> str:
    text = (value or "").strip().lower()
    text = text.translate(str.maketrans({
        "後": "后", "進": "进", "轉": "转", "開": "开", "關": "关", "閉": "闭",
        "啟": "启", "動": "动", "圖": "图", "導": "导", "航": "航", "揮": "挥",
        "邊": "边", "點": "点", "紅": "红", "藍": "蓝", "黃": "黄", "綠": "绿",
        "個": "个", "請": "请", "讓": "让", "對": "对", "幫": "帮", "來": "来",
        "尋": "寻",
    }))
    replacements = {
        "米": "m", "公尺": "m", "metres": "meters", "metre": "meter",
        "十五": "15", "一米": "1m", "半米": "0.5m", "零点五": "0.5",
        "唔好郁": "停低", "不要移动": "不要动",
        "见图": "建图", "寻航": "巡航", "寻慌": "巡航", "群荒": "巡航", "许好": "巡航", "行行": "巡航",
        "学朋友": "巡航",
        "向左挪": "向左移", "向右挪": "向右移", "向右抹": "向右移", "向右我": "向右移",
        "回球": "红球", "明球": "红球",
        "枣人": "找人", "藻人": "找人",
        "停确": "停止", "停却": "停止",
        "回首": "挥手", "回手": "挥手", "挥首": "挥手", "挥一手": "挥手", "回一手": "挥手",
        "拿起来": "拿起",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    return re.sub(r"[\s,，。!！?？:：;；]+", "", text)


def detect_language(text: str) -> str:
    lowered = text.lower()
    if re.search(r"[a-z]", lowered) and not re.search(r"[\u3400-\u9fff]", lowered):
        return "en"
    if re.search(r"唔|冇|郁|返|睇|攞|波|摆低|望|个头|行前|停低|同我|转左|转右|握下", text):
        return "yue"
    return "zh"


class CommandLibrary:
    def __init__(self, path: Path) -> None:
        self.path = path
        source_commands = json.loads(path.read_text(encoding="utf-8"))
        if len(source_commands) < 29:
            raise ValueError(f"source command library must contain at least 29 commands, got {len(source_commands)}")
        removed_intents = {"mapping", "patrol", "patrol_stop", "navigate"}
        self.commands = [item for item in source_commands if item.get("intent") not in removed_intents]
        required = {
            "command_id", "intent", "zh_examples", "yue_examples", "en_examples", "slots",
            "requires_unlock", "requires_confirm", "max_speed", "max_duration",
            "allowed_when_locked", "safety_rules", "robot_api_mapping", "dry_run_response",
        }
        ids = set()
        for item in self.commands:
            missing = required.difference(item)
            if missing:
                raise ValueError(f"{item.get('command_id', 'unknown')} missing {sorted(missing)}")
            if item["command_id"] in ids:
                raise ValueError(f"duplicate command_id: {item['command_id']}")
            ids.add(item["command_id"])

    def list(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self.commands)

    def get(self, command_id: str) -> dict[str, Any] | None:
        return next((copy.deepcopy(item) for item in self.commands if item["command_id"] == command_id), None)

    def parse(self, text: str) -> dict[str, Any]:
        raw = (text or "").strip()
        normalized = normalize_text(raw)
        language = detect_language(raw)
        if not normalized:
            return {"accepted": False, "confidence": 0.0, "language": language, "clarification": "请输入机器人命令"}

        removed_terms = (
            "导航", "建图", "定位", "巡航", "航点", "地图保存", "保存地图",
            "navigate", "navigation", "mapping", "slam", "patrol", "waypoint", "goto",
        )
        if any(term in normalized.lower() for term in removed_terms):
            return {
                "accepted": False, "confidence": 0.0, "language": language,
                "normalized_text": normalized,
                "clarification": "本交付不包含导航、定位建图、航点或巡航教学任务",
            }

        if normalized in {"帮我", "帮帮我", "开始吧", "执行一下", "你来", "来吧"}:
            return {
                "accepted": False, "confidence": 0.0, "language": language,
                "normalized_text": normalized,
                "clarification": "指令缺少明确动作或目标，请补充要机器人做什么",
            }

        has_move_request = any(word in normalized for word in ("前进", "直行", "向前", "往前", "行前", "走"))
        if has_move_request and any(word in normalized for word in ("一直", "不停", "不要停", "别停", "持续", "无限", "随便走")):
            return {
                "accepted": False, "confidence": 0.0, "language": language,
                "normalized_text": normalized,
                "clarification": "不接受持续或无限移动指令，请改用半米或一米等有限距离",
            }

        if any(word in normalized for word in ("前进", "直行", "向前", "往前", "行前")) and any(word in raw for word in ("万米", "千米", "公里")):
            return {
                "accepted": False, "confidence": 0.0, "language": language,
                "normalized_text": normalized,
                "clarification": "移动距离超出安全范围，请使用半米或一米等白名单距离",
            }

        pickup_requested = any(word in normalized for word in ("抓", "拿", "取", "捡"))
        if pickup_requested and any(word in normalized for word in ("黄球", "黄色的球", "蓝球", "蓝色的球", "绿球", "绿色的球", "绿瓶", "绿色瓶", "绿色的瓶", "瓶子")):
            return {
                "accepted": False, "confidence": 0.0, "language": language,
                "normalized_text": normalized,
                "clarification": "首版只开放红球固定抓取；其他抓取目标需要先做视觉确认或补充动作模板",
            }

        red_ball_requested = any(word in normalized for word in ("红球", "红色球", "红色的球", "红色小球", "红色的小球"))
        red_ball_search = red_ball_requested and any(word in normalized for word in ("找", "找到", "寻找", "识别", "检测", "看看", "有没有", "能不能找到"))
        if red_ball_search and not pickup_requested:
            best = self.get("detect_cup")
            best["command_id"] = "detect_red_ball"
            best["intent"] = "detect"
            best["slots"] = {"target": "red_ball", "color": "red"}
            best["robot_api_mapping"] = {"kind": "perception", "target": "red_ball"}
            best["dry_run_response"] = "查询最新YOLO红球检测"
            return {
                "accepted": True, "confidence": 0.96, "language": language,
                "normalized_text": normalized, "command": copy.deepcopy(best),
            }

        best = None
        best_score = 0.0
        for command in self.commands:
            examples = command[f"{language}_examples"] + command["zh_examples"] + command["yue_examples"] + command["en_examples"]
            for example in examples:
                candidate = normalize_text(example)
                if normalized == candidate:
                    score = 0.99
                elif min(len(candidate), len(normalized)) >= 2 and (candidate in normalized or normalized in candidate):
                    score = 0.88
                else:
                    continue
                if score > best_score:
                    best, best_score = command, score

        distance = re.search(r"(前进|直行|向前|行前|go(?:straight)?|moveforward)(-?\d+(?:\.\d+)?)(?:m|meter|meters)", normalized, re.I)
        if distance:
            meters = float(distance.group(2))
            if 0.05 <= meters <= 2.0:
                template_id = "move_forward_0_5m" if meters <= 0.75 else "move_forward_1m"
                best = self.get(template_id)
                best["command_id"] = "move_forward_distance"
                best["slots"]["distance_m"] = meters
                best["dry_run_response"] = f"将从当前地图位姿规划前方{meters:g}米目标"
                best_score = 0.95

        if best is None or best_score < 0.75:
            return {
                "accepted": False, "confidence": round(best_score, 3), "language": language,
                "normalized_text": normalized,
                "clarification": "未匹配到机器人命令，请从24条基础命令中选择或补充目标参数",
            }
        return {
            "accepted": True, "confidence": round(best_score, 3), "language": language,
            "normalized_text": normalized, "command": copy.deepcopy(best),
        }


class TaskRegistry:
    def __init__(self, max_tasks: int = 500, audit_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, dict[str, Any]] = {}
        self._order: deque[str] = deque(maxlen=max_tasks)
        self.audit_path = audit_path
        if audit_path is not None:
            audit_path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, event: str, task: dict[str, Any], detail: dict[str, Any] | None = None) -> None:
        if self.audit_path is None:
            return
        entry = {"at": utc_now(), "event": event, "task_id": task["task_id"], "state": task["state"], **(detail or {})}
        with self.audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")

    def create(
        self,
        source: str,
        raw_text: str,
        parsed: dict[str, Any],
        execute_requested: bool,
        robot_id: str = "robot_01",
    ) -> dict[str, Any]:
        task_id = "task_" + uuid.uuid4().hex[:16]
        now = utc_now()
        task = {
            "task_id": task_id, "source": source, "robot_id": robot_id, "raw_text": raw_text,
            "state": "parsed" if parsed.get("accepted") else "clarification_required",
            "created_at": now, "updated_at": now, "execute_requested": bool(execute_requested),
            "confirmed": False, "parse": copy.deepcopy(parsed), "history": [],
            "execution": {"executed": False, "reason": "not evaluated"},
        }
        task["history"].append({"at": now, "state": task["state"], "reason": "task created"})
        with self._lock:
            if len(self._order) == self._order.maxlen and self._order:
                self._tasks.pop(self._order[-1], None)
            self._order.appendleft(task_id)
            self._tasks[task_id] = task
            self._write("task_created", task, {"source": source, "command_id": parsed.get("command", {}).get("command_id")})
        return copy.deepcopy(task)

    def transition(self, task_id: str, state: str, reason: str, **updates: Any) -> dict[str, Any]:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise KeyError("task not found")
            if task["state"] in TERMINAL_STATES and state != task["state"]:
                raise ValueError(f"task is already terminal: {task['state']}")
            task.update(copy.deepcopy(updates))
            task["state"] = state
            task["updated_at"] = utc_now()
            task["history"].append({"at": task["updated_at"], "state": state, "reason": reason})
            self._write("task_transition", task, {"reason": reason})
            return copy.deepcopy(task)

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._tasks.get(task_id)
            return copy.deepcopy(value) if value else None

    def list(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(self._tasks[task_id]) for task_id in list(self._order)[:max(1, min(500, limit))] if task_id in self._tasks]
