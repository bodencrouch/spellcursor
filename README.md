# Spellcursor

Spellcursor is a read-only local desktop cursor overlay utility for Linux written in Python and Qt. It provides a floating handle and region selection surface for inspecting visible accessibility elements, reviewing frozen screen captures with local OCR, keeping local notes, and running opt-in local extensions. Spellcursor contains **no** OS pointer/keyboard input injection and bundles **no** third-party application adapters.

## Requirements

- Python 3.11+
- `qtpy` with `PySide6` (recommended; LGPL-3.0) or optional `PyQt6` / `PyQt5` (GPL-3.0)
- Optional: `tesseract` (with English traineddata) for local OCR, `PyGObject` (AT-SPI), `python-xlib`, `spellcursor-sdk`

Note on display servers: On Wayland sessions, `spellcursor` defaults to XWayland (`QT_QPA_PLATFORM=xcb`) for overlay positioning unless launched with `--accessibility`.

## Install and Run

```sh
pip install -e '.[pyside6]'
./scripts/run-spellcursor
```

Console entry points:

- `spellcursor`
- `spellcursor-accessibility`
- `spellcursor-live`

Accessibility message capture is paused by default and requires an explicitly installed message provider in **Settings -> Message Source**.

## Extensions

- **App-Agnostic Bundled Modules:** Spellcursor includes only app-agnostic bundled modules (`spellcursor.accessibility` and the opt-in `selected_text` action) under `spellcursor_extensions`.
- **Independent Community Extensions:** Spellcursor supports independent third-party extensions built against the standalone open protocol SDK ([`bodencrouch/spellcursor-sdk`](https://github.com/bodencrouch/spellcursor-sdk)). Third-party planner packages are discovered via standard Python entry points (`spellcursor.planners`) without executing code until explicitly loaded (`allowed_distributions` allowlist supported), and user declarative manifests may be placed locally under `<AppLocalDataLocation>/extensions`.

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
