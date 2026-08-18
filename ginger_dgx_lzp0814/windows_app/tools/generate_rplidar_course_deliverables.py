from pathlib import Path

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "release" / "20260805-rplidar-jetson-v6"
OUT.mkdir(parents=True, exist_ok=True)

WEEKS = [
    (1, "平台与设备基线", "Jetson/Windows/Ginger 网络、App、只读健康检查", "设备清单与网络截图", "工作台/开发者"),
    (2, "下半身与底盘", "停止、前后、平移、旋转、速度挡", "底盘动作验收表", "设备控制/审计"),
    (3, "上半身动作", "头部、手臂、手指、关节读取", "关节读数表与动作模板", "设备控制"),
    (4, "App与安全规范", "Safety Controller、TTL、拒绝码、审计", "安全DSL单测", "实训任务/审计"),
    (5, "普通话语音基础", "采样、降噪、VAD、ASR", "录音样本和转写报告", "模型与智能"),
    (6, "命令结构化", "同义词、方向距离、30条命令 JSON", "命令库与槽位测试", "模型与智能"),
    (7, "任务编排", "Task Orchestrator 状态机、确认/取消", "任务状态日志", "模型与智能"),
    (8, "语音闭环", "TTS、语音确认、停止优先", "语音任务演示", "模型与智能/审计"),
    (9, "OpenCV基础", "图像矩阵、滤波、标定、质量", "OpenCV实验报告", "视觉与数据"),
    (10, "YOLO多目标", "NMS、阈值、TensorRT、人/杯子/电脑/椅子", "多目标证据包", "视觉与数据"),
    (11, "坐标与深度", "bbox中心、深度、内参、坐标状态", "/api/vision/objects JSON", "视觉与数据"),
    (12, "VLM/VLA Shadow", "描述、Grounding、影子计划不可直控", "问答与安全审查", "模型与智能"),
    (13, "LiDAR链路", "串口、候选话题、points_xy", "RPLIDAR诊断报告", "开发者/链路"),
    (14, "SLAM与TF", "map/odom/base_link/laser一致性", "非空地图与TF截图", "地图巡航"),
    (15, "路径规划与避障", "A*预览、DWA/TEB接口、近障拒绝", "路径和回归测试", "地图巡航"),
    (16, "感知决策执行", "视觉、地图、动作回读闭环", "闭环验收报告", "实训任务"),
    (17, "综合调试", "弱网、断链、模型离线、日志", "故障注入记录", "设备日志"),
    (18, "课程设计与答辩", "源码、数据、报告、演示与评分", "可复现提交包", "课程设计"),
]


def style_workbook(workbook: Workbook) -> None:
    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1D5B4F")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for column in sheet.columns:
            width = max(12, min(44, max(len(str(cell.value or "")) for cell in column) + 2))
            sheet.column_dimensions[column[0].column_letter].width = width
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)


def build_workbook() -> Path:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "01_18周课程适配"
    sheet.append(["周次", "模块", "主题与知识点", "学生产出", "App页面", "运行位置"])
    for week, module, topic, output, page in WEEKS:
        sheet.append([f"第{week}周", module, topic, output, page, "Jetson本地"])

    sheets = {
        "02_雷达链路验收": [
            ["检查项", "当前实现", "验收条件", "失败处理"],
            ["控制/状态地址", "192.168.1.240首选，192.168.1.200兼容", "/api/health和/api/snapshot可达", "检查网段、防火墙、服务端口"],
            ["RPLIDAR话题", "/scan、/rplidar/scan、/scan_filtered、/laser/scan、/lidar/scan", "LaserScan新鲜、source_topic明确", "执行lsusb、udev、rostopic hz"],
            ["点云结构", "points_xy + point_cloud + valid_count", "frame_id、age_s、points_count有效", "禁止缓存/仿真用于导航"],
            ["坐标输出", "有深度和内参才输出camera_xyz/robot_xy", "coordinate_status为provided或depth_calibrated", "补齐深度帧与标定"],
            ["导航放行", "硬件来源 + 地图新鲜 + TF对齐", "navigation_allowed=true", "保持blocked_until_verified"],
        ],
        "03_角色与页面": [
            ["角色", "默认页面", "可见内容", "真实运动条件"],
            ["教师", "课程/设备/审计", "发布课件、任务、评分、全量诊断", "现场确认并通过runtime arm"],
            ["学生", "实训/模型/提交", "课程实验、Python SDK、证据上传", "默认只读，受教师安全窗口约束"],
            ["开发者", "设备日志/链路", "Jetson、ROS、容器、RPLIDAR、模型服务", "禁止绕过Safety Controller"],
        ],
        "04_API数据结构": [
            ["接口", "用途", "关键字段"],
            ["GET /api/lidar/diagnostics", "真实性和导航放行", "source_kind、checks、navigation_allowed、source_topic"],
            ["GET /api/lidar/pointcloud", "实时2D点云", "frame_id、age_s、points_count、points[{x,y,z,range_m,angle_rad}]"],
            ["GET /api/vision/objects", "统一目标列表", "object_id、label、bbox、camera_xyz、robot_xy、coordinate_status"],
            ["POST /api/auth/login", "教学角色上下文", "role、display_name、token"],
        ],
        "05_回归测试": [
            ["测试", "通过标准"],
            ["无硬件/旧缓存", "source_kind=offline/stale，navigation_allowed=false"],
            ["仿真/rosbag", "明确标记simulated/rosbag，动作和导航拒绝"],
            ["多话题", "任一候选话题发布时source_topic被记录"],
            ["点云", "points_count与points_xy坐标字段存在"],
            ["无深度目标", "coordinate_status=unavailable，不伪造米制坐标"],
            ["角色登录", "教师/学生/开发者上下文可切换，运动仍受安全门"],
        ],
    }
    for name, rows in sheets.items():
        target = workbook.create_sheet(name)
        for row in rows:
            target.append(row)
    style_workbook(workbook)
    path = OUT / "Ginger_Jetson_雷达链路与18周课程适配表_2026-08-05.xlsx"
    workbook.save(path)
    return path


def build_markdown() -> Path:
    text = """# Ginger + Jetson RPLIDAR 与课程适配记录（2026-08-05）

## 结论

截图中的“等待 DGX /scan 实时点云”不是解锁按钮本身造成的。状态桥在离线、话题不匹配、帧过期或点数不足时会主动显示等待并禁止导航。此次改造把 Ginger `192.168.1.240` 设为首选，保留 `192.168.1.200` 兼容地址，并监听 `/scan`、`/rplidar/scan`、`/scan_filtered`、`/laser/scan`、`/lidar/scan`。

## 数据链路

PC Qt App/Web -> Jetson/DGX `8877` -> state bridge `8767` -> Ginger ROS LaserScan/TF/Odom -> Safety Controller -> 原生控制 API。

2D LiDAR 输出 `points`、`points_xy`、`point_cloud`、`source_topic`、`stamp_s`、`points_count` 和 `age_s`。

## 物体坐标边界

YOLO 只有 bbox 时只能给像素坐标，不能推断真实米制坐标。`/api/vision/objects` 会明确返回 `coordinate_status=unavailable`。只有视觉服务提供 `depth_m` 且配置 `fx/fy/cx/cy`，或提供 `camera_xyz/bearing_rad` 时，后端才输出 `camera_xyz/robot_xy`。

## 现场验收

执行 `lsusb`、`dmesg | tail -n 80`、`ls -l /dev/serial/by-id /dev/ttyUSB* /dev/ttyACM*`、`rostopic hz /scan`、`rostopic echo -n1 /scan/header`、`rosparam get /use_sim_time`，然后检查 `/api/lidar/diagnostics`、`/api/lidar/pointcloud` 和 `/api/vision/objects`。

导航只有 `source_kind=hardware_candidate|hardware_verified`、扫描新鲜、地图新鲜且 TF 对齐时放行。开发机目前无法证明 Ginger 实机 `/scan` 已发布，也无法拉取 GitHub `feature/source-snapshot-20260805`（`github.com:443` 超时）；需在 Jetson 现场回填真实串口、话题、TF 和深度对齐证据。
"""
    path = OUT / "Ginger_DGX_RPLIDAR_课程适配与诊断记录_2026-08-05.md"
    path.write_text(text, encoding="utf-8")
    return path


def build_document() -> Path:
    document = Document()
    document.add_heading("Ginger + Jetson 教学平台教师使用说明（雷达链路与课程适配版）", 0)
    document.add_paragraph("版本：2026-08-05。角色登录用于区分教师、学生、开发者页面；机器人真实运动仍由 Safety Controller 决定。")
    sections = [
        ("1. 页面与角色", "教师端发布课件、任务、评分并查看审计；学生端按周实训、调用 Python SDK、上传代码和证据；开发者端查看 Jetson、ROS、容器、雷达、相机和模型服务。角色上下文不替代安全门。"),
        ("2. 雷达故障判断", "查看 /api/lidar/diagnostics 的 source_kind、checks、navigation_allowed，再看 /api/lidar/pointcloud 的 frame_id、source_topic、points_count 和 points_xy。offline、stale、simulated、rosbag 均不得用于导航。"),
        ("3. 物体坐标", "YOLO bbox 是像素坐标。无深度和相机内参时 coordinate_status=unavailable；配置 depth_m 与 fx/fy/cx/cy 后才生成 camera_xyz 或 robot_xy。"),
        ("4. 18周教学", "第1-4周设备、底盘、上半身、安全；第5-8周语音、JSON、任务编排；第9-12周 OpenCV、YOLO、坐标、VLM/VLA Shadow；第13-16周 LiDAR、SLAM、规划、避障、闭环；第17-18周综合调试、课程设计与答辩。"),
        ("5. 课前检查", "Jetson 8877、Ginger 8765/8766/8767、状态桥、相机桥和模型服务在线；runtime=locked；急停可触达；区域清空；日志可写。"),
        ("6. 证据与评分", "每周提交源码、构建日志、运行日志、截图、视频、manifest.jsonl 和报告，教师按可复现、真实性、安全边界和结果质量评分。"),
    ]
    for title, body in sections:
        document.add_heading(title, 1)
        document.add_paragraph(body)
    table = document.add_table(rows=1, cols=3)
    for cell, value in zip(table.rows[0].cells, ["接口", "用途", "验收字段"]):
        cell.text = value
    for row in [
        ("GET /api/lidar/diagnostics", "雷达真实性和放行", "source_kind、checks、navigation_allowed"),
        ("GET /api/lidar/pointcloud", "实时2D坐标点", "frame_id、points_count、points_xy"),
        ("GET /api/vision/objects", "YOLO目标和坐标状态", "bbox、camera_xyz、robot_xy、coordinate_status"),
        ("POST /api/auth/login", "教学角色上下文", "role、display_name、token"),
    ]:
        cells = table.add_row().cells
        for cell, value in zip(cells, row):
            cell.text = value
    document.add_heading("验收结论", 1)
    document.add_paragraph("代码已完成静态语法和配置校验；实机雷达、深度相机、TF 和串口仍需在 Jetson 现场验收，不能以缓存或仿真结果代替。")
    path = OUT / "Ginger_Jetson_教师使用说明_雷达链路与课程适配_2026-08-05.docx"
    document.save(path)
    return path


if __name__ == "__main__":
    for result in (build_workbook(), build_markdown(), build_document()):
        print(result)
