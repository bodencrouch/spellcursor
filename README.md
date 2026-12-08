# Spellcursor

Spellcursor is a read-only local desktop cursor overlay utility written in Python and Qt for Linux (KDE Plasma, GNOME, Sway/wlroots, and X11), macOS, and Windows. It provides a floating handle and region selection surface for inspecting visible accessibility elements, reviewing frozen screen captures with local OCR, keeping local notes, and running opt-in local extensions. Spellcursor contains **no** OS pointer/keyboard input injection and bundles **no** third-party application adapters.

## Requirements

- Python 3.11+
- `qtpy` with `PySide6` (recommended; LGPL-3.0) or optional `PyQt6` / `PyQt5` (GPL-3.0)
- `spellcursor-sdk>=0.2.0` (`https://github.com/bodencrouch/spellcursor-sdk`)
- Optional: `tesseract` (with English traineddata) for local OCR, `PyGObject` (Linux AT-SPI2 accessibility tree inspection), `python-xlib` (Linux X11 live window tracking)

Note on display servers: On KDE Plasma Wayland sessions with XWayland (`DISPLAY`), `spellcursor` defaults to `QT_QPA_PLATFORM=xcb` for overlay positioning unless launched with `--accessibility` or an explicit `QT_QPA_PLATFORM`. GNOME Wayland, Sway/wlroots, macOS, and Windows use their native Qt platform plugins.

## Install and Run

```sh
pip install "git+https://github.com/bodencrouch/spellcursor-sdk.git"
pip install -e '.[pyside6]'
./scripts/run-spellcursor
```

Console entry points:

- `spellcursor`
- `spellcursor-accessibility`
- `spellcursor-live`

Accessibility message capture is paused by default and requires an explicitly installed message provider in **Settings -> Message Source**.

## Extensions

- **App-Agnostic Bundled Modules:** Spellcursor includes only app-agnostic bundled modules (`spellcursor.accessibility` and the host-internal `selected_text` action) under `spellcursor_extensions`.
- **Independent Community Extensions:** Spellcursor supports independent declarative JSON extensions built against the standalone open protocol SDK ([`bodencrouch/spellcursor-sdk`](https://github.com/bodencrouch/spellcursor-sdk)). Manifests and optional declarative `message_provider` blocks are validated against the SDK's `BUILTIN_ACTION_IDS` and `1.x` protocol schema without importing third-party Python code, whether placed locally under `<AppLocalDataLocation>/extensions/<id>/manifest.json` or packaged via `spellcursor.addons` entry points (`<package>/manifest.json`). User extensions cannot claim the `spellcursor.*` namespace.

## Non-Affiliation & Intended Use

Spellcursor is an independent local desktop utility not affiliated with, sponsored by, or endorsed by The Qt Company, Cloudflare Inc., Google LLC, or any third-party application or service. It is intended solely for read-only accessibility inspection, screen review, local annotation, and authorized UI tooling — never for bypassing CAPTCHAs, WAFs, bot-mitigation, or anti-cheat controls.

## Legal, Privacy & Security

- License: [GNU AGPL-3.0](LICENSE)
- Third-Party Notices: [NOTICE](NOTICE)
- Terms of Use: [TERMS.md](TERMS.md)
- Privacy Policy: [PRIVACY.md](PRIVACY.md)
- Security Policy: [SECURITY.md](SECURITY.md)

## Tests

```sh
QT_API=pyside6 QT_QPA_PLATFORM=offscreen pytest -q
```
