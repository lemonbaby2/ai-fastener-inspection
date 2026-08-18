# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WORD_DIR = DOCS / "word"
RELEASE_DIR = ROOT / "release"


def add_markdown_to_doc(doc: Document, text: str) -> None:
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("# "):
            p = doc.add_heading(line[2:].strip(), level=1)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=3)
        elif line.startswith("|") and i + 1 < len(lines) and lines[i + 1].startswith("|"):
            table_lines: list[str] = []
            while i < len(lines) and lines[i].startswith("|"):
                table_lines.append(lines[i])
                i += 1
            rows: list[list[str]] = []
            for idx, table_line in enumerate(table_lines):
                cells = [cell.strip() for cell in table_line.strip().strip("|").split("|")]
                is_separator = idx == 1 and all(set(cell.replace(":", "").replace("-", "")) == set() for cell in cells)
                if not is_separator:
                    rows.append(cells)
            if rows:
                table = doc.add_table(rows=len(rows), cols=max(len(row) for row in rows))
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                table.style = "Table Grid"
                for r_idx, row in enumerate(rows):
                    for c_idx, cell_text in enumerate(row):
                        cell = table.cell(r_idx, c_idx)
                        cell.text = cell_text
                        for paragraph in cell.paragraphs:
                            if paragraph.runs:
                                paragraph.runs[0].font.size = Pt(9)
                                paragraph.runs[0].font.name = "Microsoft YaHei"
                                if r_idx == 0:
                                    paragraph.runs[0].font.bold = True
                doc.add_paragraph("")
            continue
        elif line.startswith("- "):
            doc.add_paragraph(line[2:].strip(), style="List Bullet")
        elif re.match(r"^\d+\. ", line):
            doc.add_paragraph(re.sub(r"^\d+\. ", "", line).strip(), style="List Number")
        elif line.startswith("```"):
            block: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(lines[i])
                i += 1
            p = doc.add_paragraph("\n".join(block))
            for run in p.runs:
                run.font.name = "Consolas"
                run.font.size = Pt(9)
        else:
            doc.add_paragraph(line)
        i += 1


def markdown_to_word() -> list[Path]:
    WORD_DIR.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for md in [
        DOCS / "Ginger_DGX_Qt_App_集成框架与显示内容_2026-07-31.md",
        DOCS / "Ginger_DGX_16周本科实训与2周课程设计_2026-07-31.md",
    ]:
        doc = Document()
        doc.styles["Normal"].font.name = "Microsoft YaHei"
        doc.styles["Normal"].font.size = Pt(10.5)
        add_markdown_to_doc(doc, md.read_text(encoding="utf-8"))
        target = WORD_DIR / f"{md.stem}.docx"
        doc.save(target)
        outputs.append(target)
    return outputs


def parse_course_rows() -> list[list[str]]:
    md = DOCS / "Ginger_DGX_16周本科实训与2周课程设计_2026-07-31.md"
    text = md.read_text(encoding="utf-8")
    rows: list[list[str]] = []
    in_main_table = False
    for line in text.splitlines():
        if line.startswith("| 周次 | 主题 |"):
            in_main_table = True
            continue
        if in_main_table:
            if not line.startswith("|"):
                break
            if "---" in line:
                continue
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    for line in text.splitlines():
        if line.startswith("| 第 17 周 |") or line.startswith("| 第 18 周 |"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            rows.append([cells[0], cells[1], cells[2], cells[3], "学生小组/教师", "P0"])
    return rows


def build_excel() -> Path:
    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    thin = Side(style="thin", color="D9E2F3")

    def style_sheet(ws, widths: list[int]) -> None:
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

    ws = wb.active
    ws.title = "16周+2周课表"
    ws.append(["周次", "主题", "具体任务", "预期产出", "负责人角色", "优先级"])
    for row in parse_course_rows():
        ws.append(row)
    style_sheet(ws, [10, 24, 54, 38, 18, 10])

    ws2 = wb.create_sheet("App页面内容")
    ws2.append(["页面", "主要显示内容", "当前集成状态", "后端接入接口"])
    page_rows = [
        ["工作台", "今日课程、待激活账号、在线设备、安全状态、任务和审计", "mock 已集成 8877 在线/锁定/相机离线状态", "/api/platform/devices, /api/platform/tasks, /api/platform/audit"],
        ["课程班级", "16周课程、2周大作业、52周科研参考、班级邀请码", "前端完整展示", "/api/platform/classes, /api/platform/invitations"],
        ["实训任务", "任务发布、学生申请、教师授权、任务状态", "前端完整展示", "/api/platform/tasks, /api/platform/tasks/{id}/grant"],
        ["设备控制", "急停、底盘、上半身、关节、授权状态、按钮反馈", "前端动作队列演示", "/api/platform/control/action"],
        ["视觉与数据", "六路相机、YOLO、拍照、录像、四路采集、数据集记录", "显示 8766 refused 和 stale 历史证据", "/api/platform/devices/{id}/streams, /api/media/*"],
        ["模型与智能", "语音、LLM、VLA shadow、30条命令库、模型服务", "显示 8877 模型服务在线和 shadow-only 边界", "/api/commands, /api/ai/*, /api/vla/*"],
        ["审计日志", "登录、授权、动作、拒绝、采集、模型摘要", "前端完整展示", "/api/platform/audit"],
        ["用户权限", "角色、审批、班级成员、邀请码", "前端完整展示", "/api/platform/me, /api/platform/auth/*"],
        ["开发者中心", "8877 health、服务拓扑、相机桥、队列、诊断", "显示真实分析结论", "/api/platform/devices/status, /api/platform/ws"],
        ["系统设置", "Endpoint、WebSocket、视频、QoS、缓存、合规", "前端完整展示", "本地 SQLite + /api/platform/*"],
    ]
    for row in page_rows:
        ws2.append(row)
    style_sheet(ws2, [18, 42, 42, 46])

    target = DOCS / "Ginger_DGX_16周本科实训与2周课程设计_课件安排_2026-07-31.xlsx"
    wb.save(target)
    return target


def build_release_zip() -> tuple[Path, str]:
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = RELEASE_DIR / "datarobot_app_ginger_dgx_integrated_frontend_20260731.zip"
    exclude_dirs = {"build", ".git", "__pycache__", "release"}
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in ROOT.rglob("*"):
            rel = path.relative_to(ROOT)
            if any(part in exclude_dirs or part.startswith("build-") for part in rel.parts):
                continue
            if path.is_file():
                zf.write(path, rel.as_posix())
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    (RELEASE_DIR / "SHA256SUMS_20260731.txt").write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    return zip_path, digest


def main() -> None:
    outputs = markdown_to_word()
    outputs.append(build_excel())
    zip_path, digest = build_release_zip()
    print(zip_path)
    print(digest)
    for output in outputs:
        print(output)


if __name__ == "__main__":
    main()
