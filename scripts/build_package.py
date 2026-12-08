"""Build the downloadable skill from this checkout, with an explicit file list."""
import argparse
import os
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def build(output):
    files = [ROOT / name for name in (
        "SKILL.md", "README.md", "NOTICE.md",
        "scripts/ask.py", "scripts/search.py", "scripts/doctor.py", "scripts/editor-ports.ps1",
        "检查环境.ps1", "data/library-manifest.json", "data/library.sqlite3.gz",
        "scripts/library.py", "scripts/scan_editor.py",
        "scripts/validate_gui_params.py", "scripts/blueprint.py",
        "scripts/workflow.py", "scripts/acceptance.py", "scripts/collect_evidence.py", "scripts/create_gui_trigger.py", "scripts/check_bag48_source.ps1")]
    for folder in ("references", "assets/bag48-gui"):
        files.extend(p for p in (ROOT / folder).rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts
                     and p != ROOT / "references/execution-review-20261125.md")
    files = sorted(set(files))
    for path in files:
        if not path.is_file():
            raise FileNotFoundError(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".zip", delete=False) as temp:
        staged = Path(temp.name)
    try:
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                name = "kkwe-trigger-coach-lite/" + path.relative_to(ROOT).as_posix()
                entry = zipfile.ZipInfo(name, date_time=(2026, 11, 19, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                content = path.read_bytes()
                if path == ROOT / "SKILL.md":
                    content = content.replace(b"name: kkwe-trigger-coach", b"name: kkwe-trigger-coach-lite", 1)
                archive.writestr(entry, content)
        with zipfile.ZipFile(staged) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError("Invalid archive member: " + bad)
        os.replace(staged, output)
    finally:
        staged.unlink(missing_ok=True)
    print(str(output))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data/kkwe-trigger-coach-lite.zip")
    args = parser.parse_args()
    build(args.output.resolve())
