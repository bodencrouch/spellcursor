# Verification

Verification is split so fixture OCR is not presented as live desktop capture.

## Repeatable checks

```sh
/usr/bin/python3 -m pytest -q
(cd /tmp && /absolute/path/to/scripts/run-lens --help)
PYTHONNOUSERSITE=1 .venv/bin/python scripts/build-appimage.py
./dist/Lens-0.1.0-x86_64.AppImage --version
QT_QPA_PLATFORM=offscreen ./dist/Lens-0.1.0-x86_64.AppImage --self-test
sha256sum dist/Lens-0.1.0-x86_64.AppImage
```

The self-test generates text in memory, passes it through the real Qt controller and bundled Tesseract, copies the recognized result, and checks the Qt clipboard. It does not test the KDE portal or Discord.

## Live acceptance

Record the KDE picker result separately: portal permission, screenshot delivery, user-selected crop, OCR review, and an independently checked clipboard. Cancellation or denial must leave the existing collection intact. No captured conversation content belongs in the report; use synthetic on-screen text or redact the record. A running portal or available D-Bus interface alone is not capture proof.

The AppImage is built on Fedora 44 x86_64. A successful launch there proves that bundle on that host, not universal Linux compatibility. Gear Lever installation and launch are separate acceptance steps and must be recorded only after the final artifact is handed to it.
