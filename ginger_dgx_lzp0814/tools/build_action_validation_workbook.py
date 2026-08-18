"""Build the dated, evidence-aware Ginger01 action and edge validation workbook."""
from __future__ import annotations

import json
import os
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get(
    "GINGER_COMMAND_XLSX",
    r"E:\wechat\微信聊天记录\xwechat_files\wxid_zmxb0wapngqm22_00d0\msg\file\2026-08\Ginger_App_当前可用命令集与学生SDK映射_2026-08-06.xlsx",
))
OUTPUT = Path(os.environ.get("GINGER_VALIDATION_XLSX", r"E:\师兄的项目\app验收\2026.8.13\Ginger01_V12_命令与Jetson203现场验收_2026-08-13.xlsx"))
COMMANDS = ROOT / "dgx_backend" / "orchestrator" / "commands.json"
ACTION_MAP = {
    "stop", "emergency_stop", "turn_left", "turn_right", "rotate_left_15", "rotate_right_15",
    "move_forward_0_5m", "move_forward_1m", "move_backward_0_5m", "strafe_left", "strafe_right",
    "move_forward_slow", "move_forward_normal", "start_mapping", "save_map",
}
UPPER_BODY = {"look_left", "look_right", "nod", "greet", "handshake", "release_object", "shake_head", "put_down_object", "take_photo"}
NOT_EXECUTABLE = {"unlock", "lock", "start_patrol", "stop_patrol", "goto_point", "return_home", "pick_red_ball", "pick_generic", "dance", "goto_kitchen", "goto_living_room", "goto_bedroom", "goto_door", "pick_red_ball_alt", "detect_person", "detect_cup"}


def fill(sheet):
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1D5B4F")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for col in sheet.columns:
        width = max(14, min(54, max(len(str(c.value or "")) for c in col) + 2))
        sheet.column_dimensions[col[0].column_letter].width = width
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def add_sheet(wb, title, headers, rows):
    if title in wb.sheetnames:
        del wb[title]
    sheet = wb.create_sheet(title)
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    fill(sheet)


def main():
    if not SOURCE.is_file():
        raise SystemExit(f"source workbook not found: {SOURCE}")
    commands = json.loads(COMMANDS.read_text(encoding="utf-8"))
    wb = load_workbook(SOURCE)
    rows = []
    for index, cmd in enumerate(commands, 1):
        cid = cmd.get("command_id", "")
        mapping = cmd.get("robot_api_mapping", {})
        kind = mapping.get("kind", "")
        if cid in {"stop", "emergency_stop"}:
            status = "code_mapped; field_readback_not_tested"
            reason = "stop path is allowed while locked; confirm physical e-stop and ROS zero-velocity receipt"
        elif cid in ACTION_MAP:
            status = "code_mapped; field_readback_not_tested"
            reason = "requires live scan/odom, safety gate, serial execution and post-action state readback"
        elif cid in UPPER_BODY:
            status = "not_deployed"
            reason = "upper-body ROS2 joint bridge and limits were not observed on Jetson203"
        elif cid in NOT_EXECUTABLE:
            status = "preview_or_read_only"
            reason = "template, client workflow, navigation dependency, or perception result; not a verified motor action"
        else:
            status = "not_tested"
            reason = "no field evidence"
        rows.append([
            index, cid, cmd.get("intent"), kind, mapping.get("path") or mapping.get("action") or "",
            "yes" if cmd.get("requires_unlock") else "no", "yes" if cmd.get("requires_confirm") else "no",
            "yes" if cid in ACTION_MAP else "no", status, reason,
            "; ".join(cmd.get("safety_rules", [])), "V12 /api/commands + task orchestrator",
        ])
    add_sheet(wb, "V12实际命令映射", ["序号", "command_id", "intent", "mapping_kind", "API或本地动作", "需解锁", "需确认", "Jetson桥命令集", "证据状态", "判定说明", "安全规则", "App入口"], rows)

    edge_rows = [
        ["PC -> Jetson SSH", "192.168.1.203:22", "TCP reachable", "TCP/ARP unreachable in current probe", "not_tested", "Check Ethernet carrier/IP route; then use interactive SSH; do not put password in files"],
        ["Jetson memory/disk", "free -h / df -h /", "8GB target profile", "not readable until SSH succeeds", "not_tested", "Run inventory_jetson.sh after login"],
        ["USB headset capture", "arecord -l / 5s WAV", "USB microphone + speaker", "not readable until SSH succeeds", "not_tested", "Record and play back locally before ASR"],
        ["ASR", "SenseVoice Small INT8 or Whisper Small", "deterministic transcript -> command_id", "artifact not verified on Jetson203", "not_tested", "Run verify_voice_command_loop.sh"],
        ["VLM", "SmolVLM-256M candidate", "advisory only", "candidate metadata only; no weights verified", "not_tested", "Keep VLA disabled and never publish cmd_vel"],
        ["2D SLAM", "slam_toolbox /scan + odom + TF", "RViz + map export", "ROS topics not readable until SSH succeeds", "not_tested", "start_mapping_edge.sh refuses stale/simulated scan"],
        ["Ginger01 action bridge", "192.168.1.203:8890", "health/capabilities/manual pulse/estop", "TCP/ARP unreachable in current probe", "not_tested", "Start bridge on Jetson after SSH; GET health before any low-risk action"],
        ["Jetson -> Ginger native", "192.168.1.200:8765/8766/8767", "health/camera/state bridge", "TCP/ARP unreachable in current probe", "not_tested", "Verify RJ45 link and Ginger services from Jetson"],
    ]
    add_sheet(wb, "Jetson203现场验收状态", ["链路", "检查项", "预期", "当前观测", "证据状态", "下一步"], edge_rows)

    audio_rows = [[
        "USB headset", "Jetson 192.168.1.203", "arecord -l; aplay -l; lsusb", "not_tested", "SSH/ARP unreachable", "16 kHz mono capture, non-zero WAV, local playback, then ASR transcript"
    ], ["ASR command loop", "voice router :18091", "POST /api/command/parse", "code_tested", "deterministic whitelist only; never sends motion directly", "Run verify_voice_command_loop.sh and save JSON output"]]
    add_sheet(wb, "USB音频验收", ["设备", "目标主机", "命令/接口", "证据状态", "阻塞原因", "通过标准"], audio_rows)

    motion_rows = []
    for cmd in commands:
        cid = cmd.get("command_id", "")
        motion_rows.append([cid, "not_tested", "", "", "", "", "先 GET /api/ginger01/health；确认 /scan、odom、TF、急停，再单动作低速执行并回读"])
    add_sheet(wb, "动作实测回读", ["command_id", "现场状态", "执行前快照", "HTTP结果", "执行后快照", "回读结论", "现场步骤"], motion_rows)

    model_rows = [
        ["slam_toolbox", "native ROS2", "priority 0", "~700 MB runtime", "recommended", "requires live /scan + odom + TF"],
        ["SenseVoice Small", "INT8 ONNX", "priority 1", "~380 MB weights (estimate)", "candidate", "rebuild/verify on JetPack; USB audio required"],
        ["SmolVLM-256M", "INT4/FP16", "priority 2", "~900 MB weights (estimate)", "candidate advisory", "no action execution; disable when memory pressure"],
        ["VLA", "DGX only", "excluded", "not allocated", "disabled", "shadow plan is outside this 8GB edge deployment"],
    ]
    add_sheet(wb, "Jetson8GB模型预算", ["模型", "运行时", "优先级", "估计占用", "状态", "约束"], model_rows)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()
