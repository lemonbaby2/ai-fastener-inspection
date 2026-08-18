#!/usr/bin/env python3
"""Convert the project Markdown notes into styled Word documents."""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "word"
SOURCES = [
    (ROOT / "docs" / "Ginger_DGX_52周强化学习与VLA科研进阶课程.md", "Ginger_DGX_52周强化学习与VLA科研进阶课程.docx"),
    (ROOT / "docs" / "部署验收与发行说明_2026-07-24.md", "部署验收与发行说明_2026-07-24.docx"),
    (ROOT / "desktop" / "README_windows.md", "Windows_10_App_安装说明.docx"),
    (ROOT / "docs" / "YOLO动态更新与状态桥诊断_2026-07-24.md", "YOLO动态更新与状态桥诊断_2026-07-24.docx"),
    (ROOT / "docs" / "3D相机_无线链路与DGX性能优化_2026-07-24.md", "3D相机_无线链路与DGX性能优化_2026-07-24.docx"),
]


def set_cell_shading(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = properties.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        properties.append(shading)
    shading.set(qn("w:fill"), fill)


def set_run_font(run, name: str = "Microsoft YaHei", size: float | None = None) -> None:
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)


def configure_document(document: Document) -> None:
    section = document.sections[0]
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.0)

    normal = document.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.25

    heading_sizes = {1: 20, 2: 15, 3: 12.5, 4: 11}
    for level, size in heading_sizes.items():
        style = document.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(18, 114, 95) if level <= 2 else RGBColor(23, 32, 29)
        style.paragraph_format.space_before = Pt(12 if level <= 2 else 8)
        style.paragraph_format.space_after = Pt(6)

    if "Code Block" not in [style.name for style in document.styles]:
        code_style = document.styles.add_style("Code Block", WD_STYLE_TYPE.PARAGRAPH)
        code_style.font.name = "Consolas"
        code_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        code_style.font.size = Pt(9)
        code_style.font.color.rgb = RGBColor(225, 237, 232)
        code_style.paragraph_format.left_indent = Cm(0.35)
        code_style.paragraph_format.right_indent = Cm(0.35)
        code_style.paragraph_format.space_before = Pt(3)
        code_style.paragraph_format.space_after = Pt(3)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run("Ginger + DGX 教学与科研笔记 · 2026-07-24")
    set_run_font(run, size=8)
    run.font.color.rgb = RGBColor(104, 115, 111)


def add_inline(paragraph, text: str) -> None:
    tokens = re.split(r"(\*\*.*?\*\*|`.*?`)", text)
    for token in tokens:
        if not token:
            continue
        if token.startswith("**") and token.endswith("**"):
            run = paragraph.add_run(token[2:-2])
            run.bold = True
            set_run_font(run)
        elif token.startswith("`") and token.endswith("`"):
            run = paragraph.add_run(token[1:-1])
            set_run_font(run, "Consolas", 9.5)
            run.font.color.rgb = RGBColor(40, 104, 169)
        else:
            run = paragraph.add_run(token)
            set_run_font(run)


def split_table_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def is_separator(line: str) -> bool:
    cells = split_table_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells)


def add_table(document: Document, rows: list[list[str]]) -> None:
    columns = max(len(row) for row in rows)
    table = document.add_table(rows=len(rows), cols=columns)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for row_index, values in enumerate(rows):
        for column_index in range(columns):
            cell = table.cell(row_index, column_index)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            value = values[column_index] if column_index < len(values) else ""
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            add_inline(paragraph, value)
            for run in paragraph.runs:
                set_run_font(run, size=8.5)
                if row_index == 0:
                    run.bold = True
                    run.font.color.rgb = RGBColor(255, 255, 255)
            if row_index == 0:
                set_cell_shading(cell, "12725F")
            elif row_index % 2 == 0:
                set_cell_shading(cell, "F2F5F3")
    document.add_paragraph().paragraph_format.space_after = Pt(0)


def add_code_block(document: Document, lines: list[str]) -> None:
    paragraph = document.add_paragraph(style="Code Block")
    properties = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), "1C2723")
    properties.append(shading)
    run = paragraph.add_run("\n".join(lines))
    set_run_font(run, "Consolas", 9)


def append_markdown(document: Document, source: Path, skip_first_title: bool = False) -> str:
    lines = source.read_text(encoding="utf-8").splitlines()
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), source.stem)
    index = 0
    in_code = False
    code_lines: list[str] = []
    skipped_title = False
    while index < len(lines):
        line = lines[index].rstrip()
        if line.startswith("```"):
            if in_code:
                add_code_block(document, code_lines)
                code_lines = []
                in_code = False
            else:
                in_code = True
            index += 1
            continue
        if in_code:
            code_lines.append(line)
            index += 1
            continue
        if line.startswith("|") and index + 1 < len(lines) and is_separator(lines[index + 1]):
            rows = [split_table_row(line)]
            index += 2
            while index < len(lines) and lines[index].startswith("|"):
                rows.append(split_table_row(lines[index]))
                index += 1
            add_table(document, rows)
            continue
        image_match = re.match(r"^!\[(.*?)\]\((.*?)\)$", line.strip())
        if image_match:
            image_path = (source.parent / image_match.group(2)).resolve()
            if image_path.is_file():
                paragraph = document.add_paragraph()
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.add_run().add_picture(str(image_path), width=Cm(16.0))
                caption = document.add_paragraph()
                caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = caption.add_run(image_match.group(1))
                set_run_font(run, size=9)
                run.font.color.rgb = RGBColor(104, 115, 111)
            index += 1
            continue
        heading = re.match(r"^(#{1,4})\s+(.+)$", line)
        if heading:
            level = len(heading.group(1))
            if skip_first_title and level == 1 and not skipped_title:
                skipped_title = True
            else:
                paragraph = document.add_heading(level=min(level, 4))
                add_inline(paragraph, heading.group(2))
            index += 1
            continue
        bullet = re.match(r"^\s*-\s+(.+)$", line)
        numbered = re.match(r"^\s*\d+\.\s+(.+)$", line)
        if bullet or numbered:
            paragraph = document.add_paragraph(style="List Bullet" if bullet else "List Number")
            add_inline(paragraph, (bullet or numbered).group(1))
        elif line.strip():
            paragraph = document.add_paragraph()
            add_inline(paragraph, line.strip().replace("  ", " "))
        index += 1
    if code_lines:
        add_code_block(document, code_lines)
    return title


def add_cover(document: Document, title: str, subtitle: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Cm(5.0)
    run = paragraph.add_run(title)
    set_run_font(run, size=26)
    run.bold = True
    run.font.color.rgb = RGBColor(18, 114, 95)
    sub = document.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.paragraph_format.space_before = Cm(0.6)
    run = sub.add_run(subtitle)
    set_run_font(run, size=12)
    run.font.color.rgb = RGBColor(104, 115, 111)
    line = document.add_paragraph()
    line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    line.paragraph_format.space_before = Cm(6.0)
    run = line.add_run("Ginger + DGX · 2026-07-24")
    set_run_font(run, size=10)
    document.add_page_break()


def build_single(source: Path, filename: str) -> Path:
    document = Document()
    configure_document(document)
    title = next((line[2:].strip() for line in source.read_text(encoding="utf-8").splitlines() if line.startswith("# ")), source.stem)
    add_cover(document, title, "结构化 Word 学习笔记")
    append_markdown(document, source, skip_first_title=True)
    target = OUTPUT / filename
    document.save(target)
    return target


def build_combined() -> Path:
    document = Document()
    configure_document(document)
    add_cover(document, "Ginger + DGX 教学与科研笔记", "52 周强化学习与 VLA · 部署验收 · Windows 10 App · 视觉/无线/状态桥诊断")
    for source, _ in SOURCES:
        title = next((line[2:].strip() for line in source.read_text(encoding="utf-8").splitlines() if line.startswith("# ")), source.stem)
        document.add_heading(title, level=1)
        append_markdown(document, source, skip_first_title=True)
        if source != SOURCES[-1][0]:
            document.add_section(WD_SECTION.NEW_PAGE)
    target = OUTPUT / "Ginger_DGX_教学与科研笔记_合订版_2026-07-24.docx"
    document.save(target)
    return target


def main() -> int:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    targets = [build_single(source, filename) for source, filename in SOURCES]
    targets.append(build_combined())
    for target in targets:
        print(f"{target.name}\t{target.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
