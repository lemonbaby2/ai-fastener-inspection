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
COURSE_MD = DOCS / "Ginger_DGX_19周机器人多模态控制课程教案与大纲_2026-07-31.md"
COURSE_DOCX = WORD_DIR / "Ginger_DGX_19周机器人多模态控制课程教案与大纲_2026-07-31.docx"
COURSE_XLSX = DOCS / "Ginger_DGX_19周机器人多模态控制课程课件安排_2026-07-31.xlsx"

sys.path.insert(0, str(ROOT / "tools"))
from generate_deliverables import add_markdown_to_doc  # noqa: E402


def md_table_to_rows(lines: list[str], header_prefix: str) -> list[list[str]]:
    rows: list[list[str]] = []
    active = False
    for line in lines:
        if line.startswith(header_prefix):
            active = True
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
            continue
        if active:
            if not line.startswith("|"):
                break
            if "---" in line:
                continue
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def extract_lesson_rows(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = [["周次", "课次", "课堂主题", "教师课件重点", "学生操作", "课堂验收"]]
    current_week = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("### 第 ") and "周：" in line:
            current_week = line.replace("### ", "").split("：", 1)[0]
        if line.startswith("| 课次 | 课堂主题 |"):
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                cells = [cell.strip() for cell in lines[i].strip().strip("|").split("|")]
                if len(cells) == 5:
                    rows.append([current_week, *cells])
                i += 1
            continue
        i += 1
    return rows


def style_sheet(ws, widths: list[int]) -> None:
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


def build_word() -> Path:
    WORD_DIR.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.styles["Normal"].font.name = "Microsoft YaHei"
    doc.styles["Normal"].font.size = Pt(10.5)
    add_markdown_to_doc(doc, COURSE_MD.read_text(encoding="utf-8"))
    doc.save(COURSE_DOCX)
    return COURSE_DOCX


def build_excel() -> Path:
    text = COURSE_MD.read_text(encoding="utf-8")
    lines = text.splitlines()
    wb = Workbook()

    sheets = [
        ("总课程大纲", md_table_to_rows(lines, "| 周次 | 模块 |"), [10, 18, 26, 42, 36, 10]),
        ("逐节课教案", extract_lesson_rows(lines), [12, 10, 24, 56, 44, 38]),
        ("30条命令库", md_table_to_rows(lines, "| 编号 | 命令意图 |"), [8, 16, 30, 42, 32]),
        ("大作业题目", md_table_to_rows(lines, "| 题目 | 技术主线 |"), [28, 22, 44, 44]),
        ("评分标准", md_table_to_rows(lines, "| 评分项 | 比例 |"), [22, 12, 60]),
    ]

    for idx, (title, rows, widths) in enumerate(sheets):
        ws = wb.active if idx == 0 else wb.create_sheet()
        ws.title = title
        for row in rows:
            ws.append(row)
        style_sheet(ws, widths)

    wb.save(COURSE_XLSX)
    return COURSE_XLSX


def main() -> None:
    print(build_word())
    print(build_excel())


if __name__ == "__main__":
    main()

