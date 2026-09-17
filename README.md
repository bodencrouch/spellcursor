# Lens

Lens is a floating KDE Plasma companion for selecting visible screen pixels, recognizing text locally, reviewing it, and copying text, escaped HTML, or the selected source crop. It is independent of Discord: it uses the desktop screenshot portal and does not use account tokens, DevTools, injection, private APIs, or automated account actions.

## Install and run

The x86_64 AppImage bundles Python, Qt/PySide6, Tesseract, and English OCR data. Make it executable and run it:

```sh
chmod +x Lens-0.1.0-x86_64.AppImage
./Lens-0.1.0-x86_64.AppImage
```

This build is produced on Fedora 44 and depends on a compatible Linux kernel and glibc; it is not claimed to run on every distribution. KDE Plasma Wayland with a working xdg-desktop-portal screenshot backend is the tested target.

For source use, install Python 3.11+, PySide6, Tesseract, and English language data, then run `scripts/run-lens`. Set `LENS_PYTHON` to choose an interpreter when `.venv` is absent. The launcher works from any current directory and reports missing dependencies. Build the AppImage with `PYTHONNOUSERSITE=1 .venv/bin/python scripts/build-appimage.py`.

## Use

Choose **Capture screen**, approve KDE's screenshot picker, then draw or enter a crop on the frozen snapshot. Arrow keys nudge one source pixel and Shift+arrow nudges ten. Recognize the crop, select rows with Shift/Ctrl or the labeled buttons, and add them to the collection. Manually scroll the source app and capture again to append; duplicates remain visible for manual removal.

The snapshot and recognized rows describe visible pixels, not Discord message objects. OCR can lose emoji, formatting, author boundaries, hidden fields, attachments, and edit history. Review text against the retained source crop. Lens keeps its collection in memory and removes its private OCR temporary files. The desktop portal may retain OS-managed screenshot files, and the system clipboard may retain copied content after Clear or exit.

`./Lens-0.1.0-x86_64.AppImage --self-test` creates harmless text in memory and checks bundled Qt, OCR, the controller path, and clipboard without capturing the desktop.
