#!/usr/bin/env python3
"""Generate the 2026-08-06 command workbook and curated acceptance archive."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo


REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO
RELEASE = REPO / "release" / "20260805-rplidar-jetson-v6"
ACCEPTANCE = Path(r"E:\师兄的项目\app验收")
PACKAGE_NAME = "Ginger_DGX_OpenLab_教学与RPLIDAR完整交付_20260806_v8"
PACKAGE = ACCEPTANCE / PACKAGE_NAME
COMMANDS = REPO / "dgx_backend" / "orchestrator" / "commands.json"
VOICE_ACTIONS = REPO / "windows_app" / "sdk" / "python" / "voice_actions_24.json"


SDK_METHODS = {
    "stop": "ginger.stop()",
    "emergency_stop": "ginger.emergency_stop()",
    "unlock": "网页安全面板现场解锁（SDK不开放）",
    "lock": "ginger.run('lock', execute=True)",
    "turn_left": "ginger.run('turn_left')",
    "turn_right": "ginger.run('turn_right')",
    "rotate_left_15": "ginger.turn_left()",
    "rotate_right_15": "ginger.turn_right()",
    "move_forward_0_5m": "ginger.forward(0.5)",
    "move_forward_1m": "ginger.forward(1.0)",
    "move_backward_0_5m": "ginger.backward(0.5)",
    "strafe_left": "ginger.run('strafe_left')",
    "strafe_right": "ginger.run('strafe_right')",
    "move_forward_slow": "ginger.run('move_forward_slow')",
    "move_forward_normal": "ginger.run('move_forward_normal')",
    "return_home": "ginger.run('return_home')",
    "start_mapping": "ginger.start_mapping()",
    "save_map": "ginger.save_map()",
    "start_patrol": "ginger.run('start_patrol')",
    "stop_patrol": "ginger.run('stop_patrol')",
    "goto_point": "ginger.run('goto_point', x=..., y=...)",
    "look_left": "ginger.look_left()",
    "look_right": "ginger.look_right()",
    "nod": "ginger.run('nod')",
    "greet": "ginger.wave()",
    "handshake": "ginger.handshake()",
    "detect_person": "ginger.run('detect_person', execute=True)",
    "detect_cup": "ginger.run('detect_cup', execute=True)",
    "pick_red_ball": "ginger.run('pick_red_ball')",
    "release_object": "ginger.run('release_object')",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git(*args: str) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=REPO, text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    return completed.stdout.strip() if completed.returncode == 0 else f"unavailable: {completed.stderr.strip()}"


def status_for(command: dict) -> str:
    command_id = command["command_id"]
    kind = command["robot_api_mapping"].get("kind", "")
    if command_id in {"stop", "emergency_stop"}:
        return "安全优先通道已实现；仍需现场回归响应时间"
    if command_id == "unlock":
        return "仅允许网页现场确认；学生SDK不开放自动解锁"
    if kind == "template":
        return "代码存在但服务器主动拒绝；动作模板待实机标定"
    if kind == "waypoint_navigation":
        return "命名航点未完成实机标定，当前拒绝执行"
    if kind in {"relative_navigation", "absolute_navigation"}:
        return "规划代码已实现；依赖真实雷达、地图、TF和控制器验收"
    if kind == "perception":
        return "可读取YOLO缓存；必须核对相机新鲜度和模型来源"
    if kind == "client":
        return "仅完成客户端工作流授权，不直接驱动机器人"
    if command_id in {"start_mapping", "save_map"}:
        return "接口已实现；需真实/scan和有效地图现场验收"
    if command_id in {"look_left", "look_right", "release_object"}:
        return "直接接口已接入；关节/手部范围仍需实机标定"
    if kind == "local":
        return "DGX本地状态操作已实现"
    return "底层接口已接入；真实动作需安全门和实机回归"


def page_for(command: dict) -> str:
    intent = command.get("intent")
    if intent in {"mapping", "navigate", "patrol", "patrol_stop", "move_distance"}:
        return "设备控制 / SLAM与导航"
    if intent in {"detect", "pick"}:
        return "视觉数据 / 实训任务"
    if intent in {"head", "gesture", "release"}:
        return "设备控制 / 上半身"
    if intent in {"stop", "estop", "unlock", "lock"}:
        return "设备控制 / 安全控制"
    return "设备控制 / 自然语言任务"


def mode_for(command: dict) -> str:
    kind = command["robot_api_mapping"].get("kind")
    if kind == "perception":
        return "只读感知"
    if kind in {"template", "waypoint_navigation"}:
        return "待标定/拒绝"
    if kind == "client":
        return "客户端工作流"
    if command["command_id"] in {"unlock", "lock"}:
        return "本地安全状态"
    return "预览 + 受控执行"


def configure_sheet(ws, widths: dict[int, float], freeze: str = "A2") -> None:
    ws.freeze_panes = freeze
    ws.auto_filter.ref = ws.dimensions
    ws.sheet_view.showGridLines = False
    for column, width in widths.items():
        ws.column_dimensions[get_column_letter(column)].width = width
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            cell.font = Font(name="Microsoft YaHei", size=10, bold=cell.row == 1, color="FFFFFF" if cell.row == 1 else "1F2937")
            if cell.row == 1:
                cell.fill = PatternFill("solid", fgColor="176B5B")
    ws.row_dimensions[1].height = 30


def add_table(ws, name: str) -> None:
    if ws.max_row < 2:
        return
    table = Table(displayName=name, ref=ws.dimensions)
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium4", showRowStripes=True, showFirstColumn=False, showLastColumn=False)
    ws.add_table(table)


def build_workbook(target: Path) -> None:
    commands = json.loads(COMMANDS.read_text(encoding="utf-8"))
    voice = json.loads(VOICE_ACTIONS.read_text(encoding="utf-8"))
    workbook = Workbook()
    ws = workbook.active
    ws.title = "全部命令"
    headers = [
        "序号", "command_id", "中文示例", "粤语示例", "英语示例", "intent", "底层映射类型", "底层路径/动作",
        "参数slots", "安全规则", "需解锁", "需确认", "锁定时允许", "最大速度", "最长时长(s)", "App页面",
        "学生SDK示例", "工作模式", "当前验证状态", "说明",
    ]
    ws.append(headers)
    for index, command in enumerate(commands, 1):
        mapping = command["robot_api_mapping"]
        endpoint = mapping.get("path") or mapping.get("action") or mapping.get("template") or mapping.get("waypoint") or "由任务编排器计算"
        ws.append([
            index, command["command_id"], "；".join(command["zh_examples"]), "；".join(command["yue_examples"]),
            "; ".join(command["en_examples"]), command["intent"], mapping.get("kind"), endpoint,
            json.dumps(command["slots"], ensure_ascii=False), "；".join(command["safety_rules"]),
            "是" if command["requires_unlock"] else "否", "是" if command["requires_confirm"] else "否",
            "是" if command["allowed_when_locked"] else "否", command["max_speed"], command["max_duration"],
            page_for(command), SDK_METHODS.get(command["command_id"], "ginger.run('...')"), mode_for(command), status_for(command),
            command["dry_run_response"],
        ])
    configure_sheet(ws, {1: 7, 2: 24, 3: 26, 4: 26, 5: 28, 6: 18, 7: 22, 8: 30, 9: 32, 10: 38, 11: 10, 12: 10, 13: 12, 14: 11, 15: 13, 16: 24, 17: 38, 18: 18, 19: 42, 20: 38})
    add_table(ws, "AllCommands")

    ws = workbook.create_sheet("学生应用层示例")
    ws.append(["层级", "学生看到的内容", "示例", "禁止直接使用", "责任边界"])
    rows = [
        ("L3 学生应用", "StudentGingerApp", "ginger.forward(0.5)", "IP、URL、ROS topic、cmd_vel", "组织任务、处理返回值、提交作业"),
        ("L2 教学SDK", "ginger_student_sdk.py", "run(command_id, execute=False)", "任意裸path/body", "白名单、参数范围、默认预览"),
        ("L1 传输SDK", "ginger_dgx_client.py", "submit_command()", "直接绕过DGX访问Ginger", "HTTP传输、媒体与状态接口"),
        ("L0 平台底层", "Task Orchestrator + Safety Controller", "/api/ai/text", "学生修改安全策略", "解析、仲裁、审计、真实转发"),
        ("机器人/ROS", "Ginger原生API与ROS节点", "/scan、关节、相机", "学生直接发布动作", "驱动、回读、实机执行"),
    ]
    for row in rows:
        ws.append(row)
    configure_sheet(ws, {1: 18, 2: 32, 3: 38, 4: 36, 5: 42})
    add_table(ws, "StudentLayers")

    ws = workbook.create_sheet("24条语音按钮")
    ws.append(["序号", "id", "口令", "action", "原SDK写法", "建议学生SDK写法", "审查结论"])
    for index, item in enumerate(voice, 1):
        command_id = item.get("action", "")
        ws.append([index, item.get("id"), item.get("phrase"), command_id, item.get("python"), SDK_METHODS.get(command_id, f"ginger.run('{command_id}')"), "可作为按钮/语音短语；是否真实执行以30条命令状态为准"])
    configure_sheet(ws, {1: 7, 2: 12, 3: 24, 4: 26, 5: 38, 6: 42, 7: 46})
    add_table(ws, "VoiceActions")

    ws = workbook.create_sheet("安全拒绝矩阵")
    ws.append(["条件", "动作请求", "预期结果", "学生端提示", "审计事件/检查"])
    safety_rows = [
        ("未解锁", "移动/转向/关节/建图", "拒绝", "控制未解锁；先由教师完成现场安全确认", "runtime armed=false"),
        ("急停生效", "任意运动", "拒绝；停止优先", "急停未复位", "no_estop / stop_priority"),
        ("雷达过期或无真实来源", "移动/建图/导航", "拒绝", "检查source_kind、age_s、points_count", "fresh_scan"),
        ("前方近障", "前进", "拒绝", "前方距离不足", "front_clear / front_distance_gt_0_8m"),
        ("地图不可用", "按距离移动/导航", "拒绝", "先完成真实建图并保存", "fresh_map"),
        ("TF未对齐", "导航", "拒绝", "检查map/odom/base_link/laser", "valid_tf"),
        ("控制器离线", "导航", "拒绝", "move_base/控制器未就绪", "controller_ready"),
        ("动作模板未标定", "点头/招手/握手/抓红球", "拒绝", "模板待实机标定", "template_calibrated"),
        ("停止/急停", "锁定状态", "允许", "安全通道立即转发", "stop_priority"),
    ]
    for row in safety_rows:
        ws.append(row)
    configure_sheet(ws, {1: 28, 2: 28, 3: 22, 4: 48, 5: 34})
    add_table(ws, "SafetyMatrix")

    ws = workbook.create_sheet("角色可见性")
    ws.append(["角色", "可见页面", "可做操作", "不可做操作", "运动安全边界"])
    role_rows = [
        ("teacher", "课程、班级、课件、任务、设备、视觉、模型、审计、用户", "发布资料、查看提交、现场解锁", "绕过急停/近障/状态新鲜度", "与学生相同，必须通过Safety Controller"),
        ("student", "课程、任务、设备、视觉、模型", "写应用层代码、预览命令、提交成果", "自动解锁、直接ROS动作、修改白名单", "真实执行需教师现场解锁和安全检查"),
        ("developer", "全量诊断、设备、模型、日志、系统", "维护接口、查看真实性字段", "把模拟/缓存标为实测", "不能绕过硬件急停和安全仲裁"),
        ("开放实验模式", "本地演示页面", "无学校账号时学习/只读诊断", "默认取得真实运动授权", "仍受DGX运行锁和Safety Controller控制"),
    ]
    for row in role_rows:
        ws.append(row)
    configure_sheet(ws, {1: 18, 2: 54, 3: 46, 4: 42, 5: 48})
    add_table(ws, "RoleVisibility")

    ws = workbook.create_sheet("模型与分支审查")
    ws.append(["远端分支/模块", "提交", "发现的可用资源", "未发现/不能证明", "建议"])
    branch_rows = [
        ("feature/diao-source-snapshot-20260805", git("rev-parse", "origin/feature/diao-source-snapshot-20260805"), "24条语音动作、Windows录音代码、DGX命令编排、App源码快照", "无.pt/.onnx/.engine/.safetensors/.gguf权重", "复用接口和课程代码，不当作模型权重仓库"),
        ("feature/voice-lang-20260804", git("rev-parse", "origin/feature/voice-lang-20260804"), "中/粤/英命令示例、录音上传/API、30条确定性命令库", "未发现ASR/LLM训练权重或评测报告", "复用命令数据；权重用Release/LFS/模型仓库外置"),
        ("当前YOLO代码", "working tree", "数据集构建、训练脚本、Dockerfile、Web推理服务", "本地源码树无.pt/.onnx/.engine权重", "先记录权重SHA256、类别表、TensorRT版本和实机mAP/FPS"),
        ("当前VLA代码", "working tree", "vla_gateway、容器配置、shadow-only边界", "未证明实机闭环动作", "继续保持shadow-only，完成回放和安全验收后再升级"),
    ]
    for row in branch_rows:
        ws.append(row)
    configure_sheet(ws, {1: 38, 2: 44, 3: 60, 4: 54, 5: 60})
    add_table(ws, "ModelAudit")

    workbook.save(target)


def monthly_markdown() -> str:
    return """# Ginger + DGX + Jetson 教学与具身智能平台近一个月开发记录

更新时间：2026-08-06  
范围：2026-07-23 至 2026-08-06  
说明：本文把需求、代码实现和现场验证分开记录。密码、私钥、token 和学校数据库凭据不进入文档或 GitHub。

## 一、目标演变

最初目标是分析 Ginger 指令地址和通信链路，把相机、雷达、关节、原网页与 DGX 推理统一到 8877 网页。随后需求扩展为 Windows Qt 教学 App、教师/学生/开发者角色、18/19/20/52 周课程、语音与多语言命令、YOLO 多目标识别、SLAM/导航真实性判定、Jetson Orin Nano 边缘迁移、安装包和 GitHub 源码交付。当前版本把“能显示”和“已实机验收”分开，不再用缓存、模拟点云或空地图表示真实能力。

## 二、时间线

### 7 月 23 日：通信与总体架构

- 分析 Ginger 原始网页、控制接口、DGX 服务器、相机/雷达/关节数据链。
- 确定由 DGX 作为推理、缓存、编排和审计中心，Ginger 保留原生驱动与控制接口。
- 建立 Task Orchestrator、Safety Controller、状态桥、媒体保存和 Web 聚合的边界。
- FAST-LIVO2、3DGS/4DGS、VLA 闭环仅列为研究路线，未伪称实机完成。

### 7 月 24 日：网页、媒体与课程雏形

- 8877 页面集成原 8765 控制入口、相机、YOLO、地图、雷达、关节、语音任务。
- 增加拍照、录像、四路采集、数据清单和 DGX 本地保存设计。
- 规划 20 周和 52 周课程，从工程基础、机器人控制、语音、视觉到 SLAM/VLA/RL。
- 形成 RGB/Depth/IR 低延迟诊断思路：新鲜度、源错误、帧率、分辨率和缓存策略分开显示。

### 7 月 27-31 日：Qt App 与教学闭环

- Qt6/C++17 App 接入 DGX HTTP 网关，构建设备、视觉、模型、任务、课程、审计等页面。
- 教师发布课件和任务，学生读取资料、二次编程、上传成果，文件保存 SHA256 和 manifest。
- 引入教师/学生/开发者页面差异；开放实验模式仅简化教学登录，不绕过运动安全门。
- 整理 16+2、18、19 周课程：前 4 周机器人与安全，5-8 周语音/文本，9-12 周 OpenCV/YOLO/VLM/VLA，13-16 周感知/规划/决策/执行，18-19 周综合作业。

### 8 月 1-5 日：Jetson、发行与 RPLIDAR 真实性

- 增加 DGX 到 Jetson Orin Nano 的容器、配置和模型迁移清单；建议先 TensorRT FP16/INT8 和 4-bit 量化，未收集足够标注数据前不盲目蒸馏。
- 打包 Windows 便携版/安装器、源码精简包、部署说明、MobaXterm 和链路诊断资料。
- 雷达页面新增 source_kind、verified、trusted、navigation_allowed、reason，模拟/缓存数据不能放行导航。
- 增加 `/api/lidar/diagnostics`、`/api/lidar/pointcloud`、`/api/vision/objects`。
- Ginger 首选地址与兼容地址改为主动探测，不把单一 IP 写死成在线结论。

### 8 月 6 日：现场链路与学生 SDK

- DGX 有线接口载波从 down 恢复为 up，Ginger 状态桥端口恢复可达。
- 定位到 ROS 节点重名导致状态桥 shutdown 后端口仍监听但不处理请求；重启服务后 HTTP 恢复。
- Ginger 用户已加入串口访问组，但现场仍未看到稳定的 RPLIDAR 串口设备节点，需继续检查 USB、电源、udev 和驱动。
- 定位到状态桥中的超声回调覆盖 LaserScan 缓存：把 `source/received_at/ok` 改成 ultrasonic，导致 `/scan` 点云丢失。修复原则是超声只更新 `self.ultrasonic` 和后向距离扇区，不能覆盖 LaserScan 元数据。
- 新增 `StudentGingerApp` 第二层教学 SDK。学生调用 `forward()`、`photo()`、`lidar()` 等方法，不接触 IP、裸 API、ROS topic 或 `cmd_vel`；所有运动默认预览。

## 三、当前已实现

| 模块 | 已实现内容 | 当前边界 |
|---|---|---|
| DGX Web | 8877 聚合页面、健康/状态/媒体/任务/雷达/视觉接口 | 现场服务需按发行版本重启并回归 |
| Qt App | 角色页面、课程、任务、设备、视觉、模型、审计 | 最新源码需完成最终链接和安装包回归 |
| 命令编排 | 30 条中/粤/英确定性命令、任务状态机、审计 | 部分模板和航点主动拒绝，待标定 |
| 学生 SDK | 底层传输库 + 表层白名单应用库 + 周案例 | 默认预览，真实动作仍需安全门 |
| 相机/媒体 | 单帧、MJPEG、拍照、录像、四路采集、DGX保存 | RGB/IR/Depth 源必须逐路验证新鲜度 |
| YOLO | 数据集脚本、训练/推理容器、对象接口、多框前端 | 当前仓库未包含训练权重，不能证明模型版本 |
| RPLIDAR | 多话题探测、点云接口、来源真实性、串口权限脚本 | 串口节点和现场点云仍需验收 |
| SLAM/导航 | 2D SLAM接口、规划预览、地图/TF/新鲜度安全门 | 未完成真实地图与闭环导航验收 |
| Jetson | 容器迁移清单、量化配置、网络诊断 | 模型引擎需按 JetPack/TensorRT 重新构建 |

## 四、远端语音与模型分支审查

- `feature/diao-source-snapshot-20260805` 与 `feature/voice-lang-20260804` 的 24 条语音动作文件一致，可复用到当前命令下拉框和课程示例。
- 两个分支包含录音、上传、命令解析和 App 源码，但没有发现模型权重文件；它们不是 YOLO/ASR 权重仓库。
- 当前仓库有 YOLO 数据集、训练、容器和推理服务代码，也没有发现 `.pt/.onnx/.engine` 权重。
- 模型分支应只提交代码、类别表、配置、评测和权重 SHA256；大权重使用 GitHub Release、Git LFS 或学校模型仓库存储，不把设备密码写进仓库。

## 五、必须继续现场验收

1. 在 Ginger 上修复超声回调覆盖 LaserScan 后重启状态桥。
2. 检查 `lsusb`、`dmesg`、`/dev/serial/by-id`、`/dev/ttyUSB*`、`rostopic hz /scan`。
3. 8877 验收 `frame_id`、`source_topic=/scan`、`points_count>30`、`trusted=true`。
4. 在 RViz 先验证 LaserScan、TF 和地图，再允许导航；当前不能声称 RViz 建图已完成。
5. 对语音模型记录模型名、权重路径、语言集、WER/CER、实时因子和服务健康接口。
6. 对 YOLO 记录权重 SHA256、类别表、输入尺寸、mAP、四路相机 FPS、TensorRT/CUDA/JetPack 版本。
7. 完成 Qt Release 最终链接、CTest、windeployqt、安装/卸载和弱网回归。

## 六、学生二次开发分层

```text
学生应用 Python
    -> StudentGingerApp（白名单、范围、默认预览）
        -> GingerDGX（传输、媒体、状态）
            -> DGX Task Orchestrator + Safety Controller
                -> Ginger 原生 API / ROS 驱动
```

这套分层允许学生学习任务逻辑、状态判断和多模态应用，同时把裸控制报文、设备地址和安全策略留在平台底层。真实运动永远以急停、近障、状态新鲜度、运行锁、地图和 TF 检查结果为准。
"""


def model_audit_markdown() -> str:
    diao = git("rev-parse", "origin/feature/diao-source-snapshot-20260805")
    voice = git("rev-parse", "origin/feature/voice-lang-20260804")
    return f"""# GitHub 语音、YOLO 与模型分支审查

日期：2026-08-06

## 审查结果

| 分支/模块 | 提交 | 可直接复用 | 不能据此证明 |
|---|---|---|---|
| `feature/diao-source-snapshot-20260805` | `{diao}` | 24 条语音动作、Windows 录音上传、命令编排、App 快照 | 没有模型权重和独立评测 |
| `feature/voice-lang-20260804` | `{voice}` | 中/粤/英示例、30 条确定性命令、语音 API 链 | 没有 ASR/LLM 权重、WER/CER 或部署引擎 |
| 当前 YOLO 代码 | working tree | 数据集构建、训练脚本、Docker、Web 推理接口 | 没有 `.pt/.onnx/.engine` 权重，不能确认类别与性能 |
| 当前 VLA 代码 | working tree | shadow-only 网关和容器边界 | 未完成实机闭环控制验收 |

两个远端分支的 `voice_actions_24.json` 内容一致。可把 24 条口令接到当前 App 的下拉框和学生 SDK，但必须以当前 30 条命令库的安全状态为准：`nod/greet/handshake/pick_red_ball/return_home` 等映射仍可能因为模板或航点未标定而被服务器拒绝。

## 建议的模型分支

- `model/20260806-multilingual-command-asr`
- `model/20260806-yolo-multicamera`
- `model/20260806-vla-shadow-jetson`

分支只保存源码、配置、类别表、模型卡、评测模板和 SHA256 清单。实际大权重优先使用 Git LFS、GitHub Release 或学校模型仓库；当前未发现可安全上传的训练权重，因此本次不会制造或伪造模型文件。

## 模型上线前的最小清单

| 模型 | 必须补齐 |
|---|---|
| ASR/SenseVoice/Whisper | 权重名、来源、许可证、三语数据集、WER/CER、RTF、采样率、健康接口 |
| 命令 LLM | 基座、LoRA、量化格式、30 条 JSON schema 通过率、拒绝率、越权测试 |
| YOLO | 权重 SHA256、类别 YAML、输入尺寸、mAP50-95、四路 FPS、TensorRT 版本 |
| VLA | 仅 shadow 输出、离线回放、动作白名单、人工确认、安全回归 |
"""


def github_branch_markdown() -> str:
    return """# GitHub 发布与分支清单（2026-08-06）

仓库：[chhhx943/datarobot_app](https://github.com/chhhx943/datarobot_app)

| 分支 | 用途 | 提交 | 权重状态 |
|---|---|---|---|
| `codex/20260805-rplidar-jetson-v6-openaccess` | 最新 Ginger + DGX + RPLIDAR 源码、Qt App、学生 SDK、诊断和课程工具 | 以远端 HEAD 为准 | 源码包中的训练权重为空；发行 ZIP 用 Git LFS |
| `model/20260806-multilingual-command-asr` | 三语命令/ASR 数据格式、训练脚本、24 条语音动作和模型卡 | `cefff1c` | 代码配置分支，无 ASR/LLM 权重 |
| `model/20260806-yolo-multicamera` | 四路相机 YOLO 数据集、训练/推理容器和模型卡 | `68e99d0` | 代码配置分支，无 `.pt/.onnx/.engine` 权重 |
| `model/20260806-vla-shadow-jetson` | VLA shadow gateway、Jetson 容器、量化/迁移配置和模型卡 | `5702c1a` | 影子代码分支，无 VLA 权重，不能闭环执行 |

## 使用顺序

1. 教学开发从 `codex/20260805-rplidar-jetson-v6-openaccess` 开始。
2. 语音/命令实验切到 `model/20260806-multilingual-command-asr`。
3. 视觉训练切到 `model/20260806-yolo-multicamera`，在 DGX 训练并导出 Jetson 引擎。
4. VLA 研究切到 `model/20260806-vla-shadow-jetson`，保持 shadow-only，经过回放和安全验收才允许进入确定性命令层。

所有分支禁止提交密码、SSH 私钥、学校数据库凭据和未经许可的公开数据集。权重必须带许可证、来源、SHA256、版本和评测报告。
"""


def manifest() -> dict:
    model_root = SOURCE / "dgx_backend" / "model"
    files = []
    for path in sorted(model_root.glob("*")):
        if path.is_file():
            files.append({"path": path.relative_to(REPO).as_posix(), "size": path.stat().st_size, "sha256": sha256(path)})
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_branch": git("branch", "--show-current"),
        "source_commit": git("rev-parse", "HEAD"),
        "weights_in_source_tree": [],
        "note": "No trained model weights were found. This manifest covers model source/config only.",
        "files": files,
    }


def copy_source() -> None:
    resolved_acceptance = ACCEPTANCE.resolve()
    resolved_package = PACKAGE.resolve()
    if resolved_acceptance not in resolved_package.parents:
        raise RuntimeError("package target escaped the acceptance directory")
    if PACKAGE.exists():
        shutil.rmtree(PACKAGE)
    PACKAGE.mkdir(parents=True)
    shutil.copytree(
        SOURCE, PACKAGE / "source" / SOURCE.name,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", "build*", "release", "*.zip", "*.exe", "*.msi"),
    )
    if (RELEASE / "course_role_package").exists():
        shutil.copytree(RELEASE / "course_role_package", PACKAGE / "course_role_package")
    diagnostics = PACKAGE / "diagnostics"
    diagnostics.mkdir()
    for name in [
        "Ginger_RPLIDAR_现场链路诊断_2026-08-05.md",
        "Ginger_DGX_RPLIDAR_课程适配与诊断记录_2026-08-05.md",
        "Ginger_DGX_RPLIDAR_Jetson_v6_交付清单_2026-08-05.md",
    ]:
        source = RELEASE / name
        if source.exists():
            shutil.copy2(source, diagnostics / name)
    portable = ACCEPTANCE / "Ginger_DGX_Windows_Console_20260806"
    if portable.exists():
        shutil.copytree(portable, PACKAGE / "windows_portable")


def write_acceptance() -> tuple[Path, Path, Path, Path]:
    ACCEPTANCE.mkdir(parents=True, exist_ok=True)
    workbook = ACCEPTANCE / "Ginger_App_当前可用命令集与学生SDK映射_2026-08-06.xlsx"
    monthly = ACCEPTANCE / "Ginger_DGX_机器人平台_近一个月完整开发记录_2026-08-06.md"
    audit = ACCEPTANCE / "GitHub_语音YOLO模型分支审查_2026-08-06.md"
    branches = ACCEPTANCE / "GitHub_分支与发布清单_2026-08-06.md"
    build_workbook(workbook)
    monthly.write_text(monthly_markdown(), encoding="utf-8")
    audit.write_text(model_audit_markdown(), encoding="utf-8")
    branches.write_text(github_branch_markdown(), encoding="utf-8")
    return workbook, monthly, audit, branches


def package_acceptance(outputs: tuple[Path, Path, Path]) -> Path:
    copy_source()
    for output in outputs:
        shutil.copy2(output, PACKAGE / output.name)
    (PACKAGE / "model_source_manifest.json").write_text(json.dumps(manifest(), ensure_ascii=False, indent=2), encoding="utf-8")
    readme = PACKAGE / "README_交付说明_2026-08-06.md"
    readme.write_text(
        "# Ginger DGX OpenLab 2026-08-06 v8\n\n"
        "本包包含最新源码、学生应用层 SDK、30 条命令 Excel、课程角色材料、雷达诊断和近一个月开发记录。\n\n"
        "重要：雷达串口、RViz 实图、动作模板、真实地图/TF、导航闭环和模型权重仍需现场验收；包内不含密码、私钥或训练权重。\n",
        encoding="utf-8",
    )
    checksum = PACKAGE / "SHA256SUMS.txt"
    entries = []
    for path in sorted(PACKAGE.rglob("*")):
        if path.is_file() and path != checksum:
            entries.append(f"{sha256(path)}  {path.relative_to(PACKAGE).as_posix()}")
    checksum.write_text("\n".join(entries) + "\n", encoding="utf-8")
    archive = ACCEPTANCE / f"{PACKAGE_NAME}.zip"
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as handle:
        for path in sorted(PACKAGE.rglob("*")):
            if path.is_file():
                handle.write(path, f"{PACKAGE.name}/{path.relative_to(PACKAGE).as_posix()}")
    return archive


def main() -> int:
    outputs = write_acceptance()
    archive = package_acceptance(outputs)
    print(json.dumps({
        "workbook": str(outputs[0]),
        "monthly_markdown": str(outputs[1]),
        "model_audit": str(outputs[2]),
        "github_branches": str(outputs[3]),
        "package": str(PACKAGE),
        "archive": str(archive),
        "archive_sha256": sha256(archive),
        "archive_size": archive.stat().st_size,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
