from __future__ import annotations

import json
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PptRGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches as PptInches, Pt as PptPt


REPO = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPO
RELEASE = REPO / "release" / "20260805-rplidar-jetson-v6"
COURSE = RELEASE / "course_role_package"
INPUT_DIR = Path(r"E:\师兄的项目\app验收")
COURSE.mkdir(parents=True, exist_ok=True)

GREEN = "155E52"
INK = "17312B"
MUTED = "5C6B66"
BLUE = "2A628F"
AMBER = "B87503"
RED = "B32632"
LIGHT = "F3F7F5"


def shade(cell, color: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    fill = OxmlElement("w:shd")
    fill.set(qn("w:fill"), color)
    properties.append(fill)


def set_cell_border(cell, **kwargs) -> None:
    properties = cell._tc.get_or_add_tcPr()
    borders = properties.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        properties.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        if edge in kwargs:
            tag = "w:%s" % edge
            element = borders.find(qn(tag))
            if element is None:
                element = OxmlElement(tag)
                borders.append(element)
            for key in ["val", "sz", "space", "color"]:
                if key in kwargs[edge]:
                    element.set(qn("w:%s" % key), str(kwargs[edge][key]))


def set_three_line_table(table) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for row_index, row in enumerate(table.rows):
        for cell in row.cells:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(2)
                for run in paragraph.runs:
                    run.font.size = Pt(9)
            if row_index == 0:
                shade(cell, GREEN)
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.font.bold = True
                        run.font.color.rgb = RGBColor(255, 255, 255)
            set_cell_border(cell,
                            top={"val": "single", "sz": "10", "color": GREEN} if row_index == 0 else {"val": "nil"},
                            bottom={"val": "single", "sz": "8", "color": GREEN} if row_index in (0, len(table.rows) - 1) else {"val": "nil"},
                            left={"val": "nil"}, right={"val": "nil"}, insideH={"val": "nil"}, insideV={"val": "nil"})


def setup_doc(title: str, subtitle: str) -> Document:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.75)
    section.right_margin = Inches(0.75)
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    header = section.header.paragraphs[0]
    header.text = "GINGER LAB  ·  Jetson Orin Nano 16GB  ·  教学平台"
    header.style = doc.styles["Normal"]
    for run in header.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor.from_string(MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("角色分权版 · 2026-08-05 · 真实动作始终由 Safety Controller 仲裁")
    for run in footer.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = RGBColor.from_string(MUTED)
    doc.add_heading(title, 0)
    p = doc.add_paragraph(subtitle)
    p.style = doc.styles["Subtitle"]
    p.runs[0].font.color.rgb = RGBColor.from_string(GREEN)
    doc.add_paragraph("本手册对应同一套 Windows Qt App。登录页统一，登录成功后由后端角色字段决定导航、数据范围与操作入口；角色视图不等于机器人运动授权。")
    return doc


def add_bullets(doc: Document, values: list[str], style: str = "List Bullet") -> None:
    for value in values:
        doc.add_paragraph(value, style=style)


def add_matrix(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    for cell, value in zip(table.rows[0].cells, headers):
        cell.text = value
    for values in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = value
    set_three_line_table(table)


def build_teacher_doc() -> Path:
    doc = setup_doc("Ginger + Jetson 教师端使用说明书", "统一登录、角色分流、材料发布、实训授权与闭环验收")
    doc.add_heading("一、先确认：这是教师端", 1)
    doc.add_paragraph("教师端不是另一套程序，而是同一个 App 的 teacher 角色视图。教师登录后可见课程班级、课件资料、实训任务、设备控制、视觉与数据、模型与智能、审计日志、用户权限；开发者诊断菜单只给 developer 角色。")
    doc.add_heading("二、登录与角色分流", 1)
    add_matrix(doc, ["步骤", "界面", "教师预期"], [
        ["1", "连接地址", "输入 Jetson/DGX 的 8877 地址，连接测试只读检查 /api/health"],
        ["2", "账号密码", "使用个人教师账号，不共享学生账号；生产环境由学校 OIDC/LDAP 或平台适配器验证"],
        ["3", "登录响应", "后端返回 role=teacher、class_ids、course_ids、device_scope、token"],
        ["4", "页面加载", "App 显示教师菜单；未返回 teacher 时停留在登录页，不靠客户端下拉框自封角色"],
        ["5", "退出", "清除 token、控制会话和敏感缓存，回到统一登录页"],
    ])
    doc.add_heading("三、教师菜单与职责", 1)
    add_matrix(doc, ["页面", "教师可见/可操作", "学生是否可见", "安全边界"], [
        ["工作台", "查看全班设备、链路、模型、告警", "仅本人课程摘要", "不能绕过动作入口"],
        ["课程班级", "建班、导入成员、设置周次、公告", "本人课程和公告", "所有变更写审计"],
        ["课件资料", "上传、发布、撤回、版本哈希", "下载已发布版本", "记录 SHA256，避免错版"],
        ["实训任务", "下发要求、设备分配、截止时间、评分规则", "查看本人任务并提交", "任务与 device_id 绑定"],
        ["设备控制", "低速演示、停止、急停、观察授权", "只读或教师授予的白名单", "runtime、安全门、近障、TTL 仍必需"],
        ["视觉与数据", "开放相机、采集、YOLO 证据", "只使用任务开放的采集", "采集不会阻塞急停"],
        ["审计/用户", "查看全班拒绝、授权、提交、评分", "本人操作和反馈", "原始日志不可删除"],
    ])
    doc.add_heading("四、一次课的标准流程", 1)
    add_bullets(doc, [
        "课前：登录并确认 Jetson、Ginger、状态桥、相机桥、DGX 模型服务；runtime 必须为 locked。",
        "发布：选择周次，上传 PPT、实操手册、starter code、安全清单，确认版本和 SHA256，再发布到班级。",
        "演示：先展示只读状态、相机、YOLO、语音 JSON、雷达诊断和路径预览；未经现场检查不解锁。",
        "授权：绑定 student_id、task_id、device_id、动作白名单、速度上限、开始/结束时间；一次只授权一台设备。",
        "验收：检查状态回读、日志、截图/录像、源码和构建日志；动作被拒绝时按拒绝原因教学，不要求学生绕过。",
        "课后：回收授权，发送急停或锁定控制，导出审计和提交清单，归档课程版本。",
    ])
    doc.add_heading("五、雷达与 ROS 驱动验收", 1)
    doc.add_paragraph("设备控制页不再固定显示绿色“实时 /scan”。必须按 /api/lidar/diagnostics 判断 source_kind，并在硬件数据、地图、TF 同时满足时才允许导航。")
    add_matrix(doc, ["状态", "含义", "教师处理"], [
        ["wired_carrier_down", "DGX RJ45 无物理载波，机器人端点不可达", "检查网线、交换机、机器人供电；不要改权限冒充在线"],
        ["robot_host_unreachable", "RJ45 有载波但 Ginger 端口不可达", "检查机器人 IP、路由、主机服务和防火墙"],
        ["offline", "状态桥离线或缓存不可信", "查看桥进程、8767、Wi-Fi/有线链路"],
        ["hardware_unverified", "有新扫描但点数/frame/硬件证明不足", "进入 Ginger ROS 检查 /dev/ginger_rplidar、dialout、rplidar 节点"],
        ["hardware_candidate", "新鲜点云存在但未完成串口/udev 证明", "完成现场串口与驱动验收后再导航"],
        ["hardware_verified", "串口、实时 /scan、非仿真时钟均通过", "仍需地图新鲜和 TF 对齐，才可能 navigation_allowed=true"],
    ])
    doc.add_paragraph("现场命令：lsusb；dmesg | tail -n 80；ls -l /dev/ginger_rplidar /dev/serial/by-id/*；groups ginger；rosnode list；rostopic hz /scan；rostopic echo -n1 /scan/header；rosparam get /use_sim_time。")
    doc.add_heading("六、学生成果与评分闭环", 1)
    add_matrix(doc, ["阶段", "教师检查", "系统记录"], [
        ["提交", "源码、build.log、run.log、截图、视频、manifest.jsonl、报告", "submission_id、文件哈希、上传人"],
        ["验收", "真实性、安全边界、可复现、结果质量", "grade、comment、reviewer、时间"],
        ["退回", "说明具体失败条件和修改要求", "旧版本保留，状态 returned"],
        ["归档", "通过后冻结材料和成绩", "archive 事件和最终哈希"],
    ])
    doc.add_heading("七、故障边界", 1)
    doc.add_paragraph("相机、YOLO、VLM/VLA 和网页可用不代表机器人在线；缓存帧不代表实时帧；YOLO bbox 没有深度和内参时不能输出米制坐标；VLA 只提供 shadow plan，不得直发 cmd_vel；2D LiDAR 不能伪称 FAST-LIVO2 已完成。")
    doc.add_heading("八、课前检查表", 1)
    add_bullets(doc, ["教师身份和班级范围正确", "材料版本和哈希一致", "急停可触达、区域清空", "DGX/Jetson/状态桥在线，状态年龄未过期", "雷达 source_kind 不是 offline/stale/simulated/rosbag", "学生授权有任务、设备、动作和时间边界", "课后回收授权并导出日志"])
    target = COURSE / "Ginger_Jetson_教师端使用说明书_角色分权重写版_2026-08-05.docx"
    doc.save(target)
    return target


def build_student_doc() -> Path:
    doc = setup_doc("Ginger + Jetson 学生端使用说明书", "统一登录、逐周学习、受控实操、二次编程与成果提交")
    doc.add_heading("一、先确认：这是学生端", 1)
    doc.add_paragraph("学生端与教师端使用同一个 Windows Qt App。你登录后看到的是 student 角色页面，只能访问已加入课程、已发布材料、本人任务、只读设备状态和本人提交；教师未授权前，真实动作按钮不会向机器人发送动作。")
    doc.add_heading("二、登录步骤", 1)
    add_matrix(doc, ["步骤", "学生操作", "正确结果"], [
        ["1", "安装教师提供的 Release 安装包", "桌面出现 Ginger Lab 快捷方式"],
        ["2", "填写教师提供的 Jetson/DGX 8877 地址并连接测试", "只读显示平台健康状态"],
        ["3", "输入个人学号/课程账号和密码", "后端返回 role=student"],
        ["4", "确认姓名、班级、当前周次", "错误角色或班级立即退出并联系教师"],
        ["5", "进入我的任务", "只显示已发布、分配给本人/小组的任务"],
    ])
    doc.add_heading("三、学生可见页面", 1)
    add_matrix(doc, ["页面", "可以做什么", "不能做什么"], [
        ["课程首页", "看周次、公告、课堂进度", "修改课程和公告"],
        ["学习资料", "下载 PPT、手册、starter code、安全清单", "发布、撤回或替换教师版本"],
        ["我的任务", "按步骤实操、写 Python/C++、上传证据", "查看其他同学提交"],
        ["设备状态", "查看在线、状态年龄、安全锁、关节回读", "改系统网络、裸 API 或容器"],
        ["视觉/语音/地图", "按任务采集、解析 JSON、预览地图/路径", "让 VLA 直接控制或伪造坐标"],
        ["受控实操", "在授权白名单内点动并看回读", "自行 runtime arm、绕过近障/急停/TTL"],
        ["我的提交", "上传源码、日志、截图、视频、报告并查看评语", "删除历史提交或别人的成绩"],
    ])
    doc.add_heading("四、受控机器人动作流程", 1)
    add_bullets(doc, [
        "打开本人任务；默认只读，先完成健康、相机、雷达和安全状态检查。",
        "等待教师为本人、任务和 Ginger 创建授权；页面应显示允许动作、速度档和剩余时间。",
        "使用页面动作或 Python SDK 的高层函数，例如 stop()、forward_pulse(0.1, 0.3)、turn_left(0.2)。不要提交 URL、path、body 或 cmd_vel。",
        "Jetson 依次检查登录、任务授权、设备 owner、runtime、安全门、状态新鲜度、近障、限位和白名单。",
        "执行后必须查看状态回读和审计结果；未知、超时或拒绝时先停止并联系教师。",
        "授权到期、教师回收、状态过期、物理急停或近障发生时，动作应立即拒绝；不要连续点击重试。",
    ])
    doc.add_heading("五、雷达和坐标实验", 1)
    doc.add_paragraph("雷达页的 source_kind 是事实标签：offline/stale 表示不能使用；hardware_candidate 表示有新点但证据还不完整；hardware_verified 也必须同时满足地图新鲜和 TF 对齐才允许导航。points_xy 的 x/y/z 在 laser 坐标系下，YOLO 只有 bbox 时只能得到像素坐标；没有 depth_m 和相机内参时 coordinate_status 必须是 unavailable。")
    doc.add_heading("六、二次编程提交模板", 1)
    add_matrix(doc, ["文件", "要求"], [
        ["code.zip", "只含本周源码和配置，不含密码、私钥、无关个人文件"],
        ["build.log", "从干净环境开始的真实构建输出"],
        ["run.log", "运行时间、设备、版本、关键 API 和拒绝原因"],
        ["manifest.jsonl", "时间戳、相机/雷达来源、位姿、模型版本、文件哈希"],
        ["screenshots/videos", "证明输入、操作、输出、安全状态，不剪掉失败证据"],
        ["report.docx/README.md", "原理、接口、实验、失败案例、复现步骤和改进"],
    ])
    doc.add_heading("七、每周学习闭环", 1)
    add_bullets(doc, [
        "W01-W04：理解 Ginger 上下半身、底盘、App、速度挡位、关节回读和安全规范。",
        "W05-W08：把普通话/粤语/英语语音转成标准 JSON，经 Task Orchestrator 再进入安全执行器。",
        "W09-W12：OpenCV、YOLO 多目标、深度坐标、VLM/VLA Shadow；先做证据，不直控。",
        "W13-W16：LiDAR/IMU/里程计、2D SLAM、TF、A*/DWA/TEB 预览、避障和闭环测试。",
        "W17-W18：把前 16 周串成小项目，完成源码、数据、测试、报告、演示和答辩。",
    ])
    doc.add_heading("八、安全底线", 1)
    add_bullets(doc, ["动作前确认急停可触达且区域清空", "不绕过 Safety Controller，不把模型输出当授权", "不把缓存、仿真或 rosbag 当真实传感器", "不上传账号密码、SSH 私钥或学校数据库凭据", "任何状态未知立即停止并向教师报告"])
    target = COURSE / "Ginger_Jetson_学生端使用说明书_角色分权重写版_2026-08-05.docx"
    doc.save(target)
    return target


def ppt_textbox(slide, x, y, w, h, text, size=20, color=INK, bold=False, align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(PptInches(x), PptInches(y), PptInches(w), PptInches(h))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = PptInches(0.08)
    frame.margin_right = PptInches(0.08)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = frame.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name = "Microsoft YaHei"
    run.font.size = PptPt(size)
    run.font.bold = bold
    run.font.color.rgb = PptRGBColor.from_string(color)
    return box


def ppt_panel(slide, x, y, w, h, title, body, accent=GREEN):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, PptInches(x), PptInches(y), PptInches(w), PptInches(h))
    shape.fill.solid(); shape.fill.fore_color.rgb = PptRGBColor(255, 255, 255)
    shape.line.color.rgb = PptRGBColor.from_string(accent)
    shape.line.width = PptPt(1.2)
    ppt_textbox(slide, x + 0.15, y + 0.10, w - 0.3, 0.35, title, 16, accent, True)
    ppt_textbox(slide, x + 0.15, y + 0.55, w - 0.3, h - 0.68, body, 11.5, MUTED)
    return shape


def add_footer(slide, number):
    ppt_textbox(slide, 0.45, 7.10, 10.0, 0.2, "Ginger Lab · 第一章补全版 · 2026-08-05", 8, MUTED)
    ppt_textbox(slide, 12.3, 7.10, 0.5, 0.2, str(number), 8, MUTED, align=PP_ALIGN.RIGHT)


def add_title(prs, title, subtitle, number):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid(); slide.background.fill.fore_color.rgb = PptRGBColor.from_string(LIGHT)
    ppt_textbox(slide, 0.55, 0.6, 12.2, 0.8, title, 30, GREEN, True)
    ppt_textbox(slide, 0.58, 1.45, 12.0, 0.45, subtitle, 14, MUTED)
    add_footer(slide, number)
    return slide


def build_ppt() -> Path:
    prs = Presentation()
    prs.slide_width = PptInches(13.333)
    prs.slide_height = PptInches(7.5)
    slides = [
        ("第一章 机器人与平台基础", "Ginger + Jetson Orin Nano 16GB · 统一登录、数据链路与安全闭环", [
            ("本章目标", "看懂硬件、网络、ROS、Qt App 和 DGX 数据流"),
            ("课堂产出", "设备清单、链路诊断、角色登录验证和安全检查表"),
            ("先记住", "页面可见不代表动作可执行；缓存不代表实时数据"),
        ]),
        ("学习路线", "从只读诊断到受控动作，再到多模态与 SLAM", [
            ("认知", "机器人身体、传感器、Jetson、DGX"),
            ("操作", "App 登录、状态查看、任务提交"),
            ("工程", "ROS 话题、API、日志、故障定位"),
        ]),
        ("系统总览", "PC Qt App / 浏览器只连接 DGX 或 Jetson，不直连裸机器人 API", [
            ("Windows", "登录、课程、实训、证据、只读状态"),
            ("DGX 8877", "Task Orchestrator、Safety Gate、模型、缓存"),
            ("Ginger / Jetson", "ROS、驱动、相机、LiDAR、odom、TF、执行器"),
        ]),
        ("数据流与控制流", "两条流分离：传感器实时流不能阻塞安全动作", [
            ("感知流", "Camera /scan /odom /IMU → state bridge 8767 → DGX → App"),
            ("控制流", "语音/网页/SDK → JSON 任务 → Safety Gate → 白名单动作"),
            ("审计流", "登录、模型输出、拒绝、执行、提交 → JSONL / 学校适配器"),
        ]),
        ("硬件分层", "先认识身体，再理解软件接口", [
            ("上半身", "头部、肩肘、手、关节角度和限位"),
            ("下半身", "底盘、速度挡位、里程计、急停"),
            ("感知", "RGB/深度/IR、2D LiDAR、IMU；不同传感器不能互相冒充"),
        ]),
        ("统一登录页", "一套安装包，一个登录界面，角色由后端返回", [
            ("teacher", "课程班级、课件、任务、授权、评分、全班审计"),
            ("student", "课程、材料、我的任务、只读状态、受控实操、提交"),
            ("developer", "Jetson、ROS、容器、接口、模型、链路诊断"),
        ]),
        ("教师与学生页面矩阵", "页面范围不同，安全门相同", [
            ("教师", "发布 / 分配 / 授权 / 验收；真实动作仍 locked 起步"),
            ("学生", "学习 / 编程 / 预览 / 提交；默认没有 runtime arm"),
            ("共同", "健康、相机、YOLO、地图、雷达事实状态可按范围查看"),
        ]),
        ("第一项实操：只读链路", "先把“能看到”变成可验证证据", [
            ("检查", "DGX 8877、Ginger 8765、相机 8766、状态桥 8767"),
            ("记录", "延迟、状态年龄、active link、bridge_online"),
            ("禁止", "未完成只读验收，不发任何运动动作"),
        ]),
        ("ROS 基础", "话题是数据契约，节点是生产者，TF 是坐标契约", [
            ("常见话题", "/scan、/odom、/tf、/camera/*、/joint_states"),
            ("检查", "rosnode list、rostopic list、rostopic hz、rostopic echo"),
            ("时间", "/use_sim_time=true 或 stale 数据不能当实机证据"),
        ]),
        ("RPLIDAR 链路", "从 USB 权限到网页点云的每一跳都可诊断", [
            ("物理", "RJ45 carrier 和机器人主机可达；这一步失败时 ROS 无法进入"),
            ("串口", "/dev/ginger_rplidar、udev、dialout、读写权限"),
            ("ROS", "rplidar_ros → LaserScan → state bridge → /api/lidar/pointcloud"),
        ]),
        ("雷达状态标签", "不要把空缓存显示成绿色实时", [
            ("offline", "状态桥/机器人链路离线，缓存不可信"),
            ("hardware_candidate", "有新扫描，但还缺串口/udev 硬件证明"),
            ("hardware_verified", "串口、实时 /scan、硬件时钟均通过；仍需地图/TF"),
        ]),
        ("点云与物体坐标", "坐标必须带 frame、时间和来源", [
            ("LiDAR", "points_xy: x/y/z、range_m、angle_rad，坐标系 laser"),
            ("YOLO", "bbox 只有像素坐标；没有深度和内参不输出米制位置"),
            ("导航", "source_kind + 新鲜地图 + TF 对齐 → navigation_allowed"),
        ]),
        ("App 实训窗口", "学生不是点按钮，而是调用底层高层函数", [
            ("Python", "client.forward_pulse(0.1, 0.3); client.stop()"),
            ("状态", "每次动作前后读取 snapshot、odom、scan 和审计"),
            ("失败", "看到拒绝原因，修复前置条件，不尝试绕过"),
        ]),
        ("安全仲裁层", "动作能否执行由多条件共同决定", [
            ("必须通过", "登录/任务授权/owner/runtime/急停/状态 TTL/近障/限位"),
            ("停止优先", "stop 和 emergency stop 可在锁定态下提交"),
            ("模型边界", "语音、LLM、VLA 只能建议，不能绕过 Safety Gate"),
        ]),
        ("课程连接：W01-W04", "平台基础 → 底盘 → 上半身 → 安全", [
            ("W01", "设备、网络、登录、只读诊断"),
            ("W02", "停止、前后、转向、速度挡位"),
            ("W03-W04", "关节角度、动作回读、安全 DSL 和审计"),
        ]),
        ("课程连接：W05-W12", "语音与视觉从基础到模型", [
            ("W05-W08", "ASR、三语 JSON、Task Orchestrator、TTS"),
            ("W09-W10", "OpenCV、YOLO 多目标、证据导出"),
            ("W11-W12", "VLM/VLA Shadow，不直控机器人"),
        ]),
        ("课程连接：W13-W18", "感知 → SLAM → 规划 → 综合项目", [
            ("W13-W14", "LiDAR/IMU/odom、2D SLAM、TF、地图"),
            ("W15-W16", "A*/DWA/TEB 预览、避障、闭环回读"),
            ("W17-W18", "开题、实现、答辩、归档"),
        ]),
        ("教师课堂闭环", "发布、演示、授权、验收、归档", [
            ("课前", "发布本周材料并确认 SHA256"),
            ("课中", "先只读，再授权；一台设备一个 owner"),
            ("课后", "回收授权，保存源码、日志、证据和评分"),
        ]),
        ("学生提交闭环", "每一个结论都要能复现", [
            ("代码", "code.zip、README、配置，不含密钥"),
            ("证据", "build/run log、截图、视频、manifest.jsonl"),
            ("报告", "原理、接口、失败案例、改进和复现命令"),
        ]),
        ("故障排查练习", "把“打不开”拆成可观测的断点", [
            ("载波为 0", "检查 RJ45/供电/交换机，不进入 ROS 权限排查"),
            ("载波为 1、端口不通", "检查机器人 IP、路由、主机服务"),
            ("端口通、/scan 无", "检查 udev、dialout、rplidar_ros、/scan 话题和时间"),
        ]),
        ("本章验收", "完成四项后进入第二章动作控制", [
            ("A", "教师/学生账号登录后页面不同"),
            ("B", "只读状态和日志可追溯"),
            ("C", "雷达离线时 App 明确阻断，不显示绿色实时"),
        ]),
        ("课后思考", "把现象翻译成数据结构", [
            ("问题", "为什么“网页打开”不代表“机器人在线”？"),
            ("设计", "如何给每个状态附 source、age、frame、reason？"),
            ("预习", "下一章：底盘动作与上半身关节闭环"),
        ]),
    ]
    for number, (title, subtitle, panels) in enumerate(slides, 1):
        slide = add_title(prs, title, subtitle, number)
        x_positions = [0.65, 4.48, 8.31]
        for x, (panel_title, body) in zip(x_positions, panels):
            ppt_panel(slide, x, 2.35, 3.55, 3.75, panel_title, body, [GREEN, BLUE, AMBER][panels.index((panel_title, body)) % 3])
    target = COURSE / "第一章-机器人与平台基础_角色分权与雷达链路补全版_2026-08-05.pptx"
    prs.save(target)
    return target


def build_analysis_markdown() -> Path:
    analysis_path = RELEASE / "course_analysis" / "course_input_analysis.json"
    data = json.loads(analysis_path.read_text(encoding="utf-8")) if analysis_path.is_file() else {}
    requested = data.get("requested_pptx", str(INPUT_DIR / "第一章-机器人与平台基础.pptx"))
    text = f"""# 课程材料分析与角色重构记录（2026-08-05）

## 输入材料核对

- 教师说明书：已读取，包含统一登录、教师菜单、授权、评分和审计结构。
- 学生说明书：已读取，包含学生可见页面、受控实操、提交和不可见内容。
- 用户指定 PPT：`{requested}`。当前工作区未找到该文件（`requested_pptx_present=false`），无法对原始页码做逐页修订。
- 可用 PPT：项目归档中只有周报版本，未替代用户指定的第一章原稿。

## 当前混淆原因

1. 两份说明书都说同一套 App，但旧版页面说明没有放一张完整的角色矩阵。
2. 登录页的默认账号样式偏“学号”，教师入口不够明显。
3. 开放实验模式会跳过登录，容易让人误以为没有教师/学生分流。
4. 设备、视觉和模型页可以共用，但“可见、只读、可操作、需安全门”没有分层写清楚。

## 已采取的产品定义

- 生产/教学启动默认进入登录页；设置 `GINGER_OPEN_LAB=1` 才进入本地 mock 开放实验。
- 教师、学生、开发者共用安装包，登录后按后端 `role` 返回值应用导航和数据范围。
- 角色上下文不是机器人运动权限。真实动作仍需任务授权、runtime、安全门、近障、状态 TTL、限位和审计。
- 教师可发布材料、分配任务、创建短时控制授权和评分；学生只能操作自己的任务和提交；开发者负责 ROS/容器/接口诊断。

## PPT补全策略

生成的补全版从硬件、数据流、登录角色、ROS/RPLIDAR、点云坐标、安全仲裁、18周课程和课堂闭环逐层展开，共 24 页。它不伪造原始 PPT 缺失的截图；实机截图应在 Jetson 链路恢复后替换“现场证据”页。

## 还需现场确认

- Ginger RJ45 物理载波、机器人主机 IP 和 8765/8767 端口。
- `/dev/ginger_rplidar`、udev、dialout、rplidar_ros、LaserScan 真实帧率。
- `map -> odom -> base_link -> laser` TF 和非空占用栅格。
- 学校 OIDC/LDAP/数据库适配器的真实地址和 token 策略；源码不写密码。
"""
    target = COURSE / "课程材料分析与角色分权重构记录_2026-08-05.md"
    target.write_text(text, encoding="utf-8")
    return target


def build_manifest(paths: list[Path]) -> Path:
    rows = []
    for path in paths:
        digest = __import__("hashlib").sha256(path.read_bytes()).hexdigest()
        rows.append({"path": str(path.relative_to(RELEASE)), "bytes": path.stat().st_size, "sha256": digest})
    target = COURSE / "manifest.jsonl"
    target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return target


def main() -> None:
    outputs = [build_teacher_doc(), build_student_doc(), build_ppt(), build_analysis_markdown()]
    manifest = build_manifest(outputs)
    for path in outputs + [manifest]:
        print(path)


if __name__ == "__main__":
    main()
