# Spellcursor

Spellcursor is a desktop cursor overlay utility for Linux written in Python and Qt. It provides a floating handle and region selection surface for inspecting visible on-screen elements, reviewing frozen screen captures with local OCR, keeping local notes, and running local extensions.

## Requirements

- Python 3.11+
- `qtpy` with `PySide6`, `PyQt6`, or `PyQt5`
- Optional: `tesseract` (with English traineddata) for local OCR, `PyGObject` (AT-SPI), `python-xlib`, `dbus-fast`

## Install and Run

```sh
pip install -e '.[pyside6]'
./scripts/run-spellcursor
```

Console entry points:

- `spellcursor`
- `spellcursor-accessibility`
- `spellcursor-live`

## Extensions

Bundled extensions include fluid cursor trajectory planning via `spellcursor_extensions.fluid_motion` (see [docs/FLUID_MOTION.md](docs/FLUID_MOTION.md)).

## Tests

```sh
QT_API=pyside6 QT_QPA_PLATFORM=offscreen pytest -q
```
