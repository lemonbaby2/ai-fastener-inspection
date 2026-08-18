from __future__ import annotations

import json
import zipfile
from pathlib import Path

from docx import Document
from pptx import Presentation


INPUT_DIR = Path(r"E:\师兄的项目\app验收")
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "release" / "20260805-rplidar-jetson-v6" / "course_analysis"


def analyze_docx(path: Path) -> dict:
    document = Document(path)
    paragraphs = [
        {"index": index, "style": paragraph.style.name, "text": paragraph.text.strip()}
        for index, paragraph in enumerate(document.paragraphs)
        if paragraph.text.strip()
    ]
    tables = []
    for table_index, table in enumerate(document.tables):
        tables.append({
            "index": table_index,
            "rows": [[cell.text.strip() for cell in row.cells] for row in table.rows],
        })
    with zipfile.ZipFile(path) as archive:
        media = [name for name in archive.namelist() if name.startswith("word/media/")]
    return {
        "path": str(path),
        "paragraph_count": len(document.paragraphs),
        "nonempty_paragraphs": paragraphs,
        "table_count": len(document.tables),
        "tables": tables,
        "inline_shape_count": len(document.inline_shapes),
        "embedded_media": media,
    }


def analyze_pptx(path: Path) -> dict:
    presentation = Presentation(path)
    slides = []
    for index, slide in enumerate(presentation.slides, 1):
        texts = []
        pictures = 0
        tables = 0
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                text = shape.text.strip()
                if text:
                    texts.append(text)
            if shape.shape_type == 13:
                pictures += 1
            if getattr(shape, "has_table", False):
                tables += 1
        slides.append({"slide": index, "texts": texts, "picture_count": pictures, "table_count": tables})
    return {"path": str(path), "slide_count": len(presentation.slides), "slides": slides}


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    requested = [
        INPUT_DIR / "Ginger_Jetson_教师端使用说明书_角色分权版_2026-08-05.docx",
        INPUT_DIR / "Ginger_Jetson_学生端使用说明书_角色分权版_2026-08-05 (1).docx",
    ]
    result = {
        "documents": [analyze_docx(path) for path in requested if path.is_file()],
        "requested_pptx": str(INPUT_DIR / "第一章-机器人与平台基础.pptx"),
        "requested_pptx_present": (INPUT_DIR / "第一章-机器人与平台基础.pptx").is_file(),
        "available_pptx": [analyze_pptx(path) for path in sorted(INPUT_DIR.rglob("*.pptx"))],
    }
    output = OUTPUT_DIR / "course_input_analysis.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
