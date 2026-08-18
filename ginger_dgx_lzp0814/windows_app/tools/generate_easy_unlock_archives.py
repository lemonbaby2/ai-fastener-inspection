from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
RELEASE = REPO / "release"
DOCS = ROOT / "docs"
BACKEND = REPO / "dgx_backend"
PORTABLE = RELEASE / "Ginger_DGX_OpenLab_OpenAccess_Portable_20260802_v4.zip"
INSTALLER = RELEASE / "Ginger_DGX_OpenLab_OpenAccess_20260802_v4_Installer.exe"
SOURCE = RELEASE / "Ginger_DGX_OpenLab_OpenAccess_Source_20260802_v4.zip"
FULL = RELEASE / "Ginger_DGX_OpenLab_OpenAccess_Full_Deliverables_20260802_v4.zip"
SUMS = RELEASE / "SHA256SUMS_OPENLAB_OPEN_ACCESS_20260802_v4.txt"


def excluded(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    return any(
        part in {".git", "release", "__pycache__", ".pytest_cache"}
        or part.startswith("build-")
        or part.endswith("-cache")
        for part in rel.parts
    ) or (rel.parts[:2] == ("installer", "exe_wrapper") and "payload" in rel.parts)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    required = [PORTABLE, INSTALLER]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing release artifacts: " + ", ".join(missing))

    with zipfile.ZipFile(SOURCE, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
        for path in ROOT.rglob("*"):
            if path.is_file() and not excluded(path):
                archive.write(path, f"windows_app/{path.relative_to(ROOT).as_posix()}")
        for relative in ("app.py", "tests/test_app.py", "orchestrator/task_orchestrator.py", "orchestrator/commands.json"):
            path = BACKEND / relative
            archive.write(path, f"dgx_backend/{relative}")

    with zipfile.ZipFile(FULL, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in (PORTABLE, INSTALLER, SOURCE):
            archive.write(path, f"packages/{path.name}")
        archive.write(ROOT / "README_INTEGRATED_20260731.md", "README.md")
        for path in DOCS.rglob("*"):
            if path.is_file() and path.suffix.lower() in {".md", ".docx", ".xlsx", ".txt"}:
                archive.write(path, f"docs/{path.relative_to(DOCS).as_posix()}")

    artifacts = [PORTABLE, INSTALLER, SOURCE, FULL]
    SUMS.write_text("\n".join(f"{sha256(path)}  {path.name}" for path in artifacts) + "\n", encoding="utf-8")
    for path in [SOURCE, FULL, SUMS]:
        print(path)


if __name__ == "__main__":
    main()
