# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release"
DOCS = ROOT / "docs"
SOURCE_ZIP = RELEASE / "Ginger_DGX_RainClassroom_Source_20260801.zip"
FULL_ZIP = RELEASE / "Ginger_DGX_RainClassroom_Full_Deliverables_20260801.zip"
PORTABLE_ZIP = RELEASE / "Ginger_DGX_RainClassroom_Portable_20260801.zip"
INSTALLER = RELEASE / "Ginger_DGX_RainClassroom_20260801_v2_Installer.exe"
SUMS = RELEASE / "SHA256SUMS_RAINCLASSROOM_20260801.txt"


def excluded(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    excluded_parts = {".git", "release", "__pycache__", ".pytest_cache"}
    if any(part in excluded_parts or part.startswith("build-") or part.endswith("-cache") for part in rel.parts):
        return True
    if rel.parts[:2] == ("installer", "exe_wrapper") and ("payload" in rel.parts or path.name == "payload.zip"):
        return True
    if path.name.startswith("release_build_") and path.suffix == ".log":
        return True
    return False


def build_source_zip() -> None:
    with zipfile.ZipFile(SOURCE_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
        for path in ROOT.rglob("*"):
            if path.is_file() and not excluded(path):
                archive.write(path, path.relative_to(ROOT).as_posix())


def build_full_zip() -> None:
    required = [PORTABLE_ZIP, INSTALLER, SOURCE_ZIP]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing release artifacts: " + ", ".join(missing))

    with zipfile.ZipFile(FULL_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in required:
            archive.write(path, f"packages/{path.name}")
        archive.write(ROOT / "README_INTEGRATED_20260731.md", "README.md")
        for path in DOCS.rglob("*"):
            if path.is_file() and path.suffix.lower() in {".md", ".docx", ".xlsx", ".txt"}:
                archive.write(path, f"docs/{path.relative_to(DOCS).as_posix()}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sums() -> None:
    artifacts = [PORTABLE_ZIP, INSTALLER, SOURCE_ZIP, FULL_ZIP]
    lines = [f"{sha256(path)}  {path.name}" for path in artifacts]
    SUMS.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    RELEASE.mkdir(parents=True, exist_ok=True)
    build_source_zip()
    build_full_zip()
    write_sums()
    for path in [SOURCE_ZIP, FULL_ZIP, SUMS]:
        print(path)


if __name__ == "__main__":
    main()
