"""Build the standalone sidecar runtime used by desktop bundles."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
WORK = ROOT / "build" / "pyinstaller"
TAURI_RESOURCES = ROOT.parent / "src-tauri" / "resources" / "sidecar"


def main() -> None:
    executable = "blox-sidecar.exe" if sys.platform == "win32" else "blox-sidecar"
    output = DIST / "blox-sidecar"
    if output.exists():
        shutil.rmtree(output)
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "blox-sidecar",
        "--distpath",
        str(DIST),
        "--workpath",
        str(WORK),
        "--specpath",
        str(WORK),
        "--paths",
        str(ROOT),
        "--collect-all",
        "pymupdf",
        "--collect-all",
        "keyring",
        "--collect-all",
        "uvicorn",
        "--collect-all",
        "aiosqlite",
        str(ROOT / "run.py"),
    ]
    subprocess.run(command, cwd=ROOT, check=True)
    if not (output / executable).is_file():
        raise SystemExit(f"PyInstaller did not create {output / executable}")
    TAURI_RESOURCES.mkdir(parents=True, exist_ok=True)
    for item in TAURI_RESOURCES.iterdir():
        if item.name == ".keep":
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
    shutil.copytree(output, TAURI_RESOURCES, dirs_exist_ok=True)
    print(f"Built desktop sidecar at {TAURI_RESOURCES}")


if __name__ == "__main__":
    main()
