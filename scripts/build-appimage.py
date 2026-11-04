#!/usr/bin/env python3
"""Build Lens.AppImage with the prepared project virtual environment."""
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(os.environ.get("LENS_BUILD_DIR", ROOT / "build" / "appimage")).expanduser().resolve()
APPDIR = BUILD / "Lens.AppDir"
DIST = APPDIR / "usr" / "lib"
OUTPUT = Path(os.environ.get(
    "LENS_APPIMAGE_OUTPUT", ROOT / "dist" / "Lens-0.1.0-x86_64.AppImage"
)).expanduser().resolve()
PYTHON = Path(os.environ.get("LENS_PYTHON", ROOT / ".venv/bin/python")).expanduser().absolute()
APPIMAGETOOL = Path(os.environ.get(
    "LENS_APPIMAGETOOL", ROOT / "build/tools/appimagetool.AppImage"
)).expanduser().resolve()

TESSDATA = Path(os.environ.get(
    "LENS_TESSDATA_DIR", "/usr/share/tesseract/tessdata"
)).expanduser().resolve()
RUNTIME = os.environ.get("LENS_APPIMAGE_RUNTIME")


def run(*args, env=None):
    subprocess.run(args, cwd=ROOT, env=env, check=True)


def build_icon(env):
    # appimagetool needs a raster icon for .DirIcon, even with lens.svg present.
    # Render with the build interpreter; do not change the packaged Qt platform.
    run(str(PYTHON), "-c", """
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication([])
renderer = QSvgRenderer(sys.argv[1])
if not renderer.isValid():
    raise RuntimeError(f"Invalid Lens SVG icon: {sys.argv[1]}")
image = QImage(256, 256, QImage.Format.Format_ARGB32_Premultiplied)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
if not painter.isActive():
    raise RuntimeError("Could not paint the Lens AppImage icon")
try:
    renderer.render(painter)
finally:
    painter.end()
if not image.save(sys.argv[2], "PNG"):
    raise RuntimeError(f"Could not save Lens PNG icon: {sys.argv[2]}")
""", str(ROOT / "packaging/lens.svg"), str(APPDIR / "lens.png"),
        env={**env, "QT_QPA_PLATFORM": "offscreen"})
    shutil.copy2(APPDIR / "lens.png", APPDIR / ".DirIcon")


def main():
    env = {k: v for k, v in os.environ.items() if not k.startswith("BASH_FUNC_")}
    env["PYTHONNOUSERSITE"] = "1"
    # The Linux AppImage currently ships PySide6. Source builds can select any
    # QtPy-supported binding independently with QT_API.
    env["QT_API"] = "pyside6"
    if not PYTHON.is_file() or not os.access(PYTHON, os.X_OK):
        raise RuntimeError(f"LENS_PYTHON is not an executable file: {PYTHON}")
    run(str(PYTHON), "-c",
        "import qtpy; assert qtpy.API_NAME == 'PySide6', f'AppImage requires PySide6, got {qtpy.API_NAME}'",
        env=env)
    run(str(PYTHON), "-c",
        "import gi; gi.require_version('Atspi', '2.0'); from gi.repository import Atspi; "
        "assert Atspi.CoordType.SCREEN is not None", env=env)
    if not APPIMAGETOOL.is_file() or not os.access(APPIMAGETOOL, os.X_OK):
        raise RuntimeError(f"LENS_APPIMAGETOOL is not an executable file: {APPIMAGETOOL}")
    if not TESSDATA.is_dir():
        raise RuntimeError(f"Tesseract language data missing; set LENS_TESSDATA_DIR: {TESSDATA}")
    if RUNTIME and not Path(RUNTIME).expanduser().is_file():
        raise RuntimeError("LENS_APPIMAGE_RUNTIME does not name a runtime file")
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir(parents=True)
    run(str(PYTHON), "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onedir", "--name", "lens", "--paths", "src",
        "--additional-hooks-dir", str(ROOT / "packaging/hooks"),
        "--add-binary", "/usr/bin/tesseract:.",
        "--add-data", f"{TESSDATA}:tessdata",
        "--add-data", f"{ROOT / 'src/lens/assets'}:lens/assets",
        "--add-data", f"{ROOT / 'src/lens_extensions/bundled'}:lens_extensions/bundled",
        "--add-data", f"{ROOT / 'src/lens_extensions/selected_text.py'}:lens_extensions",
        "--distpath", str(DIST), "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD), "packaging/lens-entry.py", env=env)
    # Independent onedir worker: the GUI bootloader is not a Python CLI.
    # Keep this bundle self-contained; do not merge its libraries into Lens's.
    run(str(PYTHON), "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onedir", "--console", "--name", "lens-extension-worker",
        "--distpath", str(DIST), "--workpath", str(BUILD / "worker-work"),
        "--specpath", str(BUILD), "src/lens/_extension_worker.py", env=env)
    run(str(PYTHON), "scripts/verify-frozen-worker.py",
        str(DIST / "lens-extension-worker" / "lens-extension-worker"),
        str(DIST / "lens" / "_internal/lens_extensions/selected_text.py"),
        str(ROOT / "src/lens_extensions/selected_text.py"), env=env)
    plugin_source = Path(os.environ.get("LENS_QT_PLUGIN_DIR", "")).expanduser()
    plugin_destination = APPDIR / "usr/lib/lens/_internal/PySide6/Qt/plugins"
    if plugin_source.is_dir():
        for family in ("platforms", "imageformats", "iconengines", "platformthemes",
                       "styles", "xcbglintegrations"):
            source = plugin_source / family
            if source.is_dir():
                shutil.copytree(source, plugin_destination / family, dirs_exist_ok=True)
    qt_library_source = Path(os.environ.get("LENS_QT_LIBRARY_DIR", "")).expanduser()
    internal = APPDIR / "usr/lib/lens/_internal"
    if qt_library_source.is_dir():
        library = qt_library_source / "libQt6XcbQpa.so.6"
        destination = internal / library.name
        if library.is_file() and not destination.exists() and not destination.is_symlink():
            shutil.copy2(library, destination)
    platform_plugins = list((plugin_destination / "platforms").glob("*.so"))
    if not platform_plugins:
        raise RuntimeError(
            "PyInstaller collected no Qt platform plugins; set LENS_QT_PLUGIN_DIR "
            "to the plugin directory matching the selected PySide6 runtime"
        )
    if ((plugin_destination / "platforms/libqxcb.so").is_file()
            and not (internal / "libQt6XcbQpa.so.6").is_file()):
        raise RuntimeError(
            "The Qt XCB platform plugin is present without libQt6XcbQpa; set "
            "LENS_QT_LIBRARY_DIR to the matching Qt library directory"
        )
    (APPDIR / "usr/lib").mkdir(parents=True, exist_ok=True)
    for name in ("AppRun", "lens.desktop", "lens.svg"):
        shutil.copy2(ROOT / "packaging" / name, APPDIR / name)
    build_icon(env)
    (APPDIR / "AppRun").chmod(0o755)
    executable = APPDIR / "usr/lib/lens/lens"
    if not executable.is_file() or executable.stat().st_size == 0:
        raise RuntimeError("PyInstaller produced no Lens executable in the AppDir")
    output = OUTPUT
    output.parent.mkdir(exist_ok=True)
    output.unlink(missing_ok=True)
    env["ARCH"] = "x86_64"
    runtime_args = ["--runtime-file", str(Path(RUNTIME).expanduser().resolve())] if RUNTIME else []
    run(str(APPIMAGETOOL), "--appimage-extract-and-run",
        *runtime_args, str(APPDIR), str(output), env=env)
    print(output)


if __name__ == "__main__":
    main()
