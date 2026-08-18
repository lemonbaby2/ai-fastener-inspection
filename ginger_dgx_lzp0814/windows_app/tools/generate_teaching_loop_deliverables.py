# -*- coding: utf-8 -*-
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WORD_DIR = DOCS / "word"

sys.path.insert(0, str(ROOT / "tools"))
from generate_deliverables import add_markdown_to_doc  # noqa: E402


NEW_DOCS = [
    DOCS / "Ginger_DGX_教学平台教师使用说明_18周授课与闭环_2026-08-01.md",
    DOCS / "Ginger_DGX_2026-08-01_调试部署日志与待验证清单.md",
    DOCS / "Ginger_DGX_智能机器人雨课堂_App产品部署与教学闭环_2026-08-01.md",
]


def markdown_to_word() -> list[Path]:
    WORD_DIR.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for md in NEW_DOCS:
        doc = Document()
        doc.styles["Normal"].font.name = "Microsoft YaHei"
        doc.styles["Normal"].font.size = Pt(10.5)
        add_markdown_to_doc(doc, md.read_text(encoding="utf-8"))
        target = WORD_DIR / f"{md.stem}.docx"
        doc.save(target)
        outputs.append(target)
    return outputs


def style_sheet(ws, widths):
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    thin = Side(style="thin", color="D9E2F3")
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            if cell.row == 1:
                cell.fill = header_fill
                cell.font = header_font
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def build_excel() -> Path:
    wb = Workbook()

    ws = wb.active
    ws.title = "18周授课方案"
    ws.append(["周次", "模块", "主题", "老师课件重点", "学生实操产出", "平台端口"])
    rows = [
        ["第1周", "机器人与平台基础", "Ginger、DGX、网络、App 总览", "系统拓扑、只读诊断、安全边界", "设备清单、网络截图", "课程班级/工作台"],
        ["第2周", "下半身/底盘", "停止、前进、后退、转向、速度挡位", "停止优先、近障拒绝、状态回读", "底盘动作验收表", "设备控制/审计日志"],
        ["第3周", "上半身动作", "头部、手臂、手指、关节角度读取", "关节限位、Home 姿态、动作前后回读", "关节读数表、动作模板", "设备控制"],
        ["第4周", "App 与安全规范", "权限、急停、安全 DSL、日志", "不允许客户端直连裸 API", "拒绝码表、安全日志", "实训任务/审计日志"],
        ["第5周", "语音基础", "采样、降噪、VAD、ASR", "声音如何变文本", "录音样本、ASR 报告", "模型与智能"],
        ["第6周", "三语识别", "普通话、粤语、英语命令", "同义命令归一化", "三语命令测试集", "模型与智能"],
        ["第7周", "文本理解", "意图、槽位、单位解析", "文字必须转 JSON", "30 条命令 JSON 库", "模型与智能/实训任务"],
        ["第8周", "语音交互进阶", "LLM 工具规划、TTS、澄清", "模型只建议，安全层执行/拒绝", "语音到任务状态机 Demo", "模型与智能/审计日志"],
        ["第9周", "OpenCV 基础", "图像矩阵、滤波、边缘、标定", "先理解图像再上模型", "OpenCV 实验报告", "视觉与数据"],
        ["第10周", "YOLO 检测", "多目标框、类别、NMS、数据集", "人、杯子、电脑、屏幕、椅子等", "YOLO 证据包", "视觉与数据"],
        ["第11周", "VLM", "图像描述、视觉问答、Grounding", "VLM 可解释画面但不能直接控制", "VLM 问答记录", "模型与智能"],
        ["第12周", "VLA Shadow", "语言条件策略、动作 token、影子规划", "VLA 先 Shadow", "VLA 安全审查表", "模型与智能/审计日志"],
        ["第13周", "多传感器感知", "LiDAR、深度、IR、IMU、里程计", "坐标系、时间同步、状态估计", "传感器拓扑图", "视觉与数据/开发者中心"],
        ["第14周", "SLAM 与地图", "2D SLAM、地图保存、点云/3DGS 边界", "不伪称未完成实时 3DGS", "地图文件、轨迹截图", "视觉与数据"],
        ["第15周", "路径规划与避障", "A*、Dijkstra、DWA、TEB", "先规划预览，再确认执行", "路径预览实验", "设备控制/实训任务"],
        ["第16周", "决策与执行闭环", "Task Orchestrator、QoS、回归测试", "停止优先、过期拒绝、审计", "端到端测试报告", "实训任务/审计日志"],
        ["第17周", "综合联调与开题", "选题、接口、页面、安全评审", "把前 16 周拼成小项目", "项目立项书、原型", "实训任务"],
        ["第18周", "大作业实现与答辩", "实现、测试、演示、归档", "真实完成/Mock/失败案例讲清楚", "源码包、报告、PPT、视频", "实训任务/审计日志"],
    ]
    for row in rows:
        ws.append(row)
    style_sheet(ws, [10, 18, 30, 42, 34, 22])

    ws2 = wb.create_sheet("教师平台使用流程")
    ws2.append(["阶段", "老师动作", "学生动作", "平台记录", "验收标准"])
    flow_rows = [
        ["课前", "下发 PPT、实操手册、示例代码、安全清单", "下载并预习", "material_id、class_id、task_id", "材料齐全、版本一致"],
        ["课中", "演示只读诊断和低风险动作", "跟随实操并截图记录", "操作日志、桥状态、拒绝码", "不绕过安全层"],
        ["授权", "审批学生控制窗口", "在限定时间内实操", "control_grant、动作审计", "过期自动拒绝"],
        ["提交", "发布提交要求", "上传源码、编译日志、截图、视频、报告", "submission、artifacts", "可复现、证据完整"],
        ["验收", "评分、退回或归档", "按意见修改", "grade、feedback、archive", "边界诚实、结果可解释"],
    ]
    for row in flow_rows:
        ws2.append(row)
    style_sheet(ws2, [14, 40, 34, 34, 34])

    ws3 = wb.create_sheet("PPT课件制作清单")
    ws3.append(["模块", "PPT主线", "必须有的图/截图", "课堂实验", "提交物"])
    ppt_rows = [
        ["W1-W4", "机器人/App/安全规范，从只读到低风险动作", "系统拓扑、急停、拒绝码、App 按钮", "网络诊断、底盘/上半身低风险动作", "设备清单、动作验收表"],
        ["W5-W8", "语音到文本到 JSON，不让模型直接发动作", "ASR 流程、三语命令、低置信度澄清", "录音、命令解析、JSON 单测", "命令库、ASR 报告"],
        ["W9-W12", "OpenCV→YOLO→VLM/VLA Shadow", "多目标框、证据包、VLA 影子计划", "图像处理、YOLO 检测、VLM 问答", "证据包、VLA 安全审查"],
        ["W13-W16", "感知、SLAM、路径规划、避障、任务状态机", "地图、路径预览、Task Orchestrator", "建图、路径预览、回归测试", "地图、路径截图、测试报告"],
        ["W17-W18", "课程设计闭环、答辩、归档、评分", "提交物清单、评分表、失败案例", "项目联调、演示、答辩", "源码包、报告、视频、PPT"],
    ]
    for row in ppt_rows:
        ws3.append(row)
    style_sheet(ws3, [14, 44, 42, 38, 38])

    ws4 = wb.create_sheet("待验证清单")
    ws4.append(["项目", "当前状态", "后续动作", "负责人"])
    verify_rows = [
        ["Windows App Release", "本机已启动，8/8 CTest 通过", "干净 Windows 机器重装验证", "客户端/测试"],
        ["教师下发材料", "本机仓库、SHA256、manifest 可用", "六机共享时实现 materials API", "后端/教学"],
        ["学生提交成果", "本机仓库和提交列表可用", "六机共享时实现 submissions/artifacts API", "后端/平台"],
        ["老师验收评分", "评分事件可写 manifest", "补充批注、退回和 DGX 同步", "教学/平台"],
        ["手机无线 ADB", "192.168.0.108:5555 已连接", "测试 adb push/pull 和日志采集", "系统/助教"],
        ["手机 USB ADB", "USB no permissions", "配置 udev 规则或暂走无线 ADB", "系统"],
        ["3D RGB/IR", "Ginger 源 HTTP 500", "修驱动/profile 后再验收", "机器人/视觉"],
        ["深度", "过期缓存，约 7.46 s 源延迟", "修源并验证时间戳/FPS", "机器人/视觉"],
        ["地图", "200x200 全未知灰图", "形成非空占用栅格并人工验收", "SLAM/测试"],
        ["真实机器人动作", "未执行", "现场安全、runtime 解锁、教师确认", "机器人/老师"],
    ]
    for row in verify_rows:
        ws4.append(row)
    style_sheet(ws4, [24, 38, 46, 20])

    ws5 = wb.create_sheet("权限与课堂互动")
    ws5.append(["功能", "学生默认", "教师默认", "还需条件", "审计要求"])
    matrix_rows = [
        ["PPT/讲义/实操手册", "可查看已发布内容", "可下发", "周次开放", "记录材料 SHA256"],
        ["签到/点名/弹幕/测验", "参与", "发起和查看数据", "课堂会话", "记录发起人和时间"],
        ["设备/视觉/语音/导航页面", "可打开和只读诊断", "可打开", "DGX 在线", "记录模型和状态摘要"],
        ["真实机器人动作", "默认拒绝", "默认拒绝", "课程授权 + runtime + 安全门", "记录执行或拒绝原因"],
        ["VLA", "只看 Shadow Plan", "只看 Shadow Plan", "不得直发 cmd_vel", "记录输入输出摘要"],
        ["成果上传和评分", "可上传", "可评分", "本机仓库可写", "manifest.jsonl"],
    ]
    for row in matrix_rows:
        ws5.append(row)
    style_sheet(ws5, [28, 28, 26, 42, 34])

    target = DOCS / "Ginger_DGX_18周授课方案_PPT课件设计与平台闭环_2026-08-01.xlsx"
    wb.save(target)
    return target


def main():
    for p in markdown_to_word():
        print(p)
    print(build_excel())


if __name__ == "__main__":
    main()
