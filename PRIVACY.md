# Privacy Policy — Spellcursor

Effective Date: December 6, 2026

## 1. Local-First, Zero-Telemetry Software

Spellcursor is an offline-capable, read-only local desktop application. It:
- collects **no** analytics, usage telemetry, crash dumps, or behavioral profiles;
- requires **no** user accounts and makes **no** network connections to remote application servers; and
- processes screen pixels, OCR text, and desktop accessibility metadata strictly on your local machine.

The upstream authors and maintainers do not operate remote storage servers and do not act as a data controller or processor (under GDPR, CCPA, or similar laws) for any data stored locally on your device.

## 2. Capture Controls & Explicit User Opt-In

- **Accessibility Message Capture:** Spellcursor bundles **no** third-party message providers. Accessibility-tree reading is **paused by default** on startup, and no message source (`messageProvider`) is preselected. Capture runs only if you supply a compatible message provider extension and explicitly enable capture via the application menu, tray, or CLI options.
- **Snapshots & Live X11 Preview:** Frozen snapshots and optional live X11 views are initiated only upon explicit user action and OS portal/desktop authorization. Live X11 preview frames remain in memory and are not automatically saved or uploaded.

## 3. Exact Local Storage Paths & Retention

All local persistence occurs solely on your machine in standard operating-system locations:

- **Application Data (`QStandardPaths.AppLocalDataLocation`):**
  - `observations.sqlite3` and `pending-observations.sqlite3` (user-selected or explicitly captured metadata/text, user notes, tags, and optional source-crop PNGs when explicitly saved via notes or export actions).
  - User-managed declarative extension manifests placed under `<AppLocalDataLocation>/extensions`.
  - **At-Rest Security Notice:** SQLite databases and exported files created by Spellcursor are stored **unencrypted** at rest using standard filesystem permissions. Users handling sensitive content should use full-disk or home-directory encryption provided by their operating system.
- **Preferences (`QSettings`):** Interface settings, action ordering/visibility, keyboard shortcuts, `captureEnabled`, and selected `messageProvider` persisted via Qt `QSettings` (for example `~/.config/Spellcursor` on Linux).
- **Transient Scratch & OS Files:** Local OCR invokes Tesseract using transient temporary files under `/tmp/spellcursor-ocr-*`. Explicit user exports, clipboard copies, or XDG Desktop Portal screenshot handoffs follow your operating system's standard file and clipboard retention behavior.

## 4. Inspection, Export & Deletion

You can export or clear stored observations and notes using the in-app **Erase** / archive controls, which delete rows from the local SQLite observation and note tables (`observations.sqlite3`), or manually remove `<AppLocalDataLocation>` and `QSettings` configuration files at any time. Using in-app **Erase** clears captured history while preserving your saved `QSettings` preferences.

## 5. Third-Party Extensions

If you install independent third-party extensions compatible with `spellcursor-sdk` or place custom manifests in `<AppLocalDataLocation>/extensions`, those extensions execute outside Spellcursor's control and are governed solely by their respective developers' privacy policies.
