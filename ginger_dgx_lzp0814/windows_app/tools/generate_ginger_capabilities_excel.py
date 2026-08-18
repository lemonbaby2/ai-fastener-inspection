"""Build a factual Ginger capability matrix from the checked-in command library."""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


ROOT = Path(__file__).resolve().parents[2]
COMMANDS_PATH = ROOT / "dgx_backend" / "orchestrator" / "commands.json"
OUT = ROOT / "release" / "20260805-rplidar-jetson-v6"


def status_for(command: dict) -> tuple[str, str]:
    mapping = command.get("robot_api_mapping", {})
    kind = mapping.get("kind")
    if command.get("command_id") in {"stop", "emergency_stop", "lock", "save_map", "detect_person", "detect_cup"}:
        return "代码已接入，实机需验收", "停止/锁定/只读感知允许跨锁定；保存地图需真实地图；检测需相机与YOLO在线"
    if kind == "template":
        return "模板已定义，需实机标定", "关节回读、限位、动作区域和模板标定全部通过后才可执行"
    if kind in {"relative_navigation", "absolute_navigation", "waypoint_navigation", "client"}:
        return "规划与安全门已接入，需实机验收", "新鲜LiDAR、odom、地图、TF、控制器就绪且无急停/近障"
    if kind == "robot":
        return "原生API已映射，需实机验收", "runtime arm、fresh state、方向安全门和动作前后回读"
    if kind in {"perception", "local"}:
        return "本地逻辑已接入", "服务健康与真实数据仍需现场检查"
    return "仅解析/影子规划", "不能直接产生真实运动"


def style(workbook: Workbook) -> None:
    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1D5B4F")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for col in sheet.columns:
            width = max(12, min(48, max(len(str(c.value or "")) for c in col) + 2))
            sheet.column_dimensions[col[0].column_letter].width = width
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)


def build() -> Path:
    commands = json.loads(COMMANDS_PATH.read_text(encoding="utf-8"))
    workbook = Workbook()
    summary = workbook.active
    summary.title = "01_功能总表"
    summary.append(["类别", "功能", "当前代码/API", "当前判断", "输入/依赖", "输出", "课程适配"])
    summary_rows = [
        ["底盘", "停止/急停/锁定", "/api/safety/estop; /api/navigation/cmd; runtime/disarm", "可直接调用，仍记录审计", "网络链路", "停止结果、审计事件", "第2、4周"],
        ["底盘", "低速前后/横移/旋转", "/api/manual/pulse", "原生API已映射，需实机验收", "runtime arm、fresh scan/odom", "动作状态与回读", "第2周"],
        ["上半身", "头部、手臂、手指、Home", "/api/upper_body/*", "原生API已映射，模板动作需标定", "关节状态、限位、急停", "角度/速度/力矩回读", "第3周"],
        ["语音", "语音转文本", "/api/ai/voice", "代码已接入，模型服务需在线", "浏览器录音、ASR服务", "转写文本和任务JSON", "第5、8周"],
        ["语言", "30条中/粤/英命令解析", "/api/commands; /api/ai/text", "命令库和任务状态机已接入", "命令文本、确认", "结构化任务、审计", "第6、7周"],
        ["视觉", "多相机快照/录像/数据集采集", "/api/media/photo; /api/media/record/*", "媒体代码已接入，真实相机需验收", "相机桥、DGX/Jetson存储", "照片、视频、manifest.jsonl", "第9、16周"],
        ["视觉", "YOLO多目标检测", "/api/vision/objects", "检测接口已接入，模型和相机需在线", "JPEG、YOLO服务", "类别、置信度、bbox", "第10周"],
        ["坐标", "目标米制坐标", "/api/vision/objects camera_xyz/robot_xy", "仅有深度/内参或服务坐标时可用", "depth_m、相机标定或bearing", "坐标和coordinate_status", "第11周"],
        ["雷达", "2D LiDAR扫描与笛卡尔点云", "/api/lidar/diagnostics; /api/lidar/pointcloud", "代码已接入，需Jetson串口/ROS实机验收", "LaserScan、frame_id、时间戳", "points_xy、point_cloud、最近障碍", "第13周"],
        ["SLAM", "地图缓存、地图图片、TF位姿", "/api/map.png; snapshot map/map_pose", "接口已接入，地图非空和TF需验收", "真实scan、odom、map、TF", "占用栅格、位姿", "第14周"],
        ["导航", "A*规划预览、航点巡航、goto", "/api/navigation/plan; /robot-api/navigation/goto", "预览已接入，真实执行受安全门", "有效地图、TF、控制器", "路径、距离、规划耗时", "第15、16周"],
        ["VLM/VLA", "高层意图影子规划", "/api/vla/plan", "Shadow-only，不直接发cmd_vel", "模型服务、场景输入", "候选计划和拒绝原因", "第12周"],
        ["教学", "教师/学生/开发者页面", "/api/auth/login; course/fleet/tasks", "角色上下文已接入，安全权限独立", "显示名称、课程材料", "页面视图、提交和审计", "第1、4、18周"],
    ]
    for row in summary_rows:
        summary.append(row)

    command_sheet = workbook.create_sheet("02_30条命令库")
    command_sheet.append(["序号", "command_id", "意图", "中文示例", "粤语示例", "English", "需要解锁", "需要确认", "映射类型", "当前判断", "安全条件"])
    for index, command in enumerate(commands, 1):
        status, note = status_for(command)
        command_sheet.append([
            index,
            command.get("command_id"),
            command.get("intent"),
            "；".join(command.get("zh_examples", [])),
            "；".join(command.get("yue_examples", [])),
            "; ".join(command.get("en_examples", [])),
            "是" if command.get("requires_unlock") else "否",
            "是" if command.get("requires_confirm") else "否",
            command.get("robot_api_mapping", {}).get("kind"),
            status,
            "；".join(command.get("safety_rules", [])) + "；" + note,
        ])

    sensor_sheet = workbook.create_sheet("03_传感器与模型")
    sensor_sheet.append(["链路", "输入", "当前输出", "状态", "现场验收"])
    for row in [
        ["Ginger控制", "HTTP原生API 8765", "动作结果/错误码", "兼容地址已配置", "curl /api/health"],
        ["状态桥", "ROS LaserScan/Odom/JointState/TF", "snapshot + age_s/valid", "代码已接入", "8767 /api/snapshot"],
        ["RPLIDAR", "/scan候选话题 + 串口", "points_xy、point_cloud", "硬件证据待验收", "lsusb、rostopic hz、frame_id"],
        ["相机", "front/sence/depth/ir/back/rgb JPEG", "实时帧、拍照、录像", "地址已改为240首选", "8766各源帧率和新鲜度"],
        ["YOLO", "JPEG", "多目标类别、bbox、置信度", "服务依赖待验收", "模型health和真实验证集"],
        ["深度坐标", "depth_m + 内参或服务坐标", "camera_xyz/robot_xy", "无深度时明确不可用", "标定板和误差报告"],
        ["ASR/命令", "音频/文本", "标准任务JSON", "服务依赖待验收", "普通话/粤语/英语样例集"],
        ["VLM/VLA", "图像+语言", "Shadow建议", "不进入真实控制", "检查无cmd_vel"],
    ]: sensor_sheet.append(row)

    port_sheet = workbook.create_sheet("04_端口与文件")
    port_sheet.append(["节点", "地址/端口", "用途", "备注"])
    for row in [
        ["Windows App/Web", "Jetson或DGX:8877", "统一教学与控制入口", "PC只连网关"],
        ["Ginger原生控制", "192.168.1.240:8765（首选）", "原生动作/状态代理", "192.168.1.200兼容"],
        ["Ginger状态桥", "192.168.1.240:8767", "ROS快照和点云", "需现场服务启动"],
        ["Ginger相机桥", "192.168.1.240:8766", "JPEG/流", "六路源逐路验收"],
        ["YOLO", "127.0.0.1:7861", "检测服务", "Jetson重建TensorRT引擎"],
        ["ASR", "127.0.0.1:7860", "语音转文本", "Jetson量化模型"],
        ["命令/VLA", "127.0.0.1:18081/18082", "解析和Shadow规划", "不直接绕过安全层"],
    ]: port_sheet.append(row)

    check_sheet = workbook.create_sheet("05_验收清单")
    check_sheet.append(["验收项", "通过标准", "记录位置", "当前结论"])
    for row in [
        ["停止优先", "锁定状态也能急停，且只转发一次", "audit/tasks", "代码有单测，需实机"],
        ["未解锁拒绝", "运动请求HTTP 423且无转发", "audit/tasks", "代码有单测"],
        ["近障拒绝", "nearest_m低于阈值时拒绝", "snapshot.scan", "代码有安全门"],
        ["雷达真实", "hardware_candidate/verified，非缓存/仿真", "lidar diagnostics", "Jetson待验收"],
        ["点云坐标", "points_count、frame_id、points_xy连续更新", "lidar pointcloud", "代码已输出，实机待验收"],
        ["目标坐标", "有深度和内参时误差可评估", "vision objects", "接口已接入，需标定"],
        ["相机实时", "帧序号增长、无旧帧堆积", "camera snapshot", "地址已修正，实机待验收"],
        ["地图导航", "地图/TF/odom新鲜后才允许执行", "navigation audit", "代码有门控"],
    ]: check_sheet.append(row)
    style(workbook)
    path = OUT / "Ginger_Jetson_Ginger小车当前可实现功能清单_2026-08-05.xlsx"
    workbook.save(path)
    return path


if __name__ == "__main__":
    print(build())
