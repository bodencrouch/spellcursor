#!/usr/bin/env python3
"""Build Spellcursor.AppImage with the prepared project virtual environment."""
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "appimage"
APPDIR = BUILD / "Spellcursor.AppDir"
DIST = BUILD / "dist"


def run(*args, env=None):
    subprocess.run(args, cwd=ROOT, env=env, check=True)


def main():
    env = {k: v for k, v in os.environ.items() if not k.startswith("BASH_FUNC_")}
    env["PYTHONNOUSERSITE"] = "1"
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir(parents=True)
    run(str(ROOT / ".venv/bin/python"), "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onedir", "--name", "spellcursor", "--paths", "src",
        "--add-binary", "/usr/bin/tesseract:.",
        "--add-data", "/usr/share/tesseract/tessdata:tessdata",
        "--add-data", "src/spellcursor/assets:spellcursor/assets",
        "--distpath", str(DIST), "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD), "packaging/spellcursor-entry.py", env=env)
    (APPDIR / "usr/lib").mkdir(parents=True)
    shutil.copytree(DIST / "spellcursor", APPDIR / "usr/lib/spellcursor", dirs_exist_ok=True)
    for name in ("AppRun", "spellcursor.desktop", "spellcursor.svg"):
        shutil.copy2(ROOT / "packaging" / name, APPDIR / name)
    (APPDIR / "AppRun").chmod(0o755)
    output = ROOT / "dist" / "Spellcursor-0.1.0-x86_64.AppImage"
    output.parent.mkdir(exist_ok=True)
    output.unlink(missing_ok=True)
    env["ARCH"] = "x86_64"
    run(str(ROOT / "build/tools/appimagetool.AppImage"), "--appimage-extract-and-run",
        str(APPDIR), str(output), env=env)
    print(output)


if __name__ == "__main__":
    main()
