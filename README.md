# Lens

Lens is a floating KDE Plasma workspace for power users: select messages, keep private notes, and retrieve context across conversations. Drag its small circle onto a message: the circle becomes a glowing selection border. Painting and animation use Qt's software renderer and support reduced motion.

Lens reads Discord's exposed operating-system accessibility tree. It does not use account tokens, DevTools, JavaScript injection or private network APIs. Accessibility branding does not itself establish compliance with another app's terms; this project makes no such guarantee.

## Install and run

```sh
chmod +x Lens-0.1.0-x86_64.AppImage
./Lens-0.1.0-x86_64.AppImage
```

The Fedora 44 x86_64 build bundles Python, Qt/PySide6, AT-SPI bindings, Tesseract and English OCR data. The target is KDE Plasma Wayland with XWayland and an operating-system accessibility bus. Compatibility with other distributions is not established. On KDE Wayland the overlay uses XWayland for screen placement and input masks; explicit `QT_QPA_PLATFORM` overrides remain available.

Discord must expose its accessibility tree. This may require launching it with `--force-renderer-accessibility` and enabling the desktop accessibility bus. Lens reports unavailable capture instead of inventing message identities.

For source use, install Python 3.11+, PySide6, PyGObject/AT-SPI, Tesseract and English OCR data, then run `scripts/run-lens`. Set `LENS_PYTHON` to choose an interpreter when `.venv` is absent. Build with `PYTHONNOUSERSITE=1 .venv/bin/python scripts/build-appimage.py`.

## Selection and history

Right-click the circle for **Start Discord capture + backup**. The same controls are available from Lens in the KDE system tray, including **Select messages** to focus keyboard selection. Capture starts disabled on first use; an enabled capture resumes next time Lens opens. Only exposed messages in the foreground Discord conversation are read. Lens continues reading while its own selection surface has focus.

- Drag the circle onto a message to select it. Drag a selection's top or bottom handle to preview and extend that run. The catch tolerates small pointer movements outside a message. Pull away and drop to unwrap; Escape or switching apps cancels an unfinished drag.
- Ctrl+click toggles a message; Shift+click selects a range; Ctrl+Shift adds a range. These actions apply while Lens selection mode is active.
- Arrow keys and Home/End move selection; Ctrl+arrows move focus; Space selects; Ctrl+A selects known observed rows; Ctrl+C copies selected text.
- Escape clears the selection and returns clicks through the overlay to Discord. Right-click a border for **Select messages**, exports, history, pause and reduced motion.
- **Magnify** enlarges captured text inside the glowing wrap; **Reading focus** dims other visible messages. Focus a selection edge and use Up/Down to resize with the keyboard.
- **Export selected** writes TXT, escaped HTML, CSV or JSON. JSON retains all captured metadata. The history window can export individual observed versions, import a Lens JSON archive or make a consistent SQLite backup.
- **Capture a frozen snapshot** offers local OCR, crop copying, zoom and a reading focus strip when an app does not expose accessible messages. The snapshot collection is separate from the durable message history.

Selected exports retain the version captured when you selected each message. Deselect and select again to capture its latest observed version; later edits remain independently available in Local history. Filtering history preserves hidden selected versions in exports.

Selections use exposed channel/message IDs and remain stored when rows leave the accessibility tree. When the same IDs reappear, their selection returns. Different observed text or metadata adds a version; unchanged observations do not add duplicates. An A → B → A sequence retains all three observed versions. Nothing disappearing from a viewport is treated as a deletion.

History lives in the user-local Qt application data directory, normally `~/.local/share/Lens/observations.sqlite3`, with owner-only file permissions. It is unencrypted local data. Pause stops new capture and preserves existing history. System clipboard managers may retain copied content.

## Message notes and tags

Choose **Notes** beside a wrapped selection, or press **Ctrl+N** while Lens has keyboard focus. It opens the focused selected message, falling back to the first selected message. Right-click the circle or use the tray for **Notes & tags**, including messages that have scrolled away. Local history also offers **Message notes** for an individual captured version.

Each note keeps its conversation/message identity and original captured text. Later observed edits do not silently change that evidence. Separate fields hold **Notes**, **Analysis** (your interpretation), **Current focus** (one thing to resolve), and **Parked thoughts** (private reasoning to revisit). Comma-separated tags group notes across conversations. Search includes message text, author, notes, analysis, focus and parked thoughts; the tag filter matches a whole tag.

Save is explicit. Closing an unsaved native draft offers Save, Discard or Cancel; a failed or conflicting save preserves the draft. Simultaneous editors cannot silently overwrite a newer saved note. Notes use the same unencrypted, owner-only SQLite journal as history, survive restarts, and are included in database backups and full workspace JSON exports (schema 2). Selected-message exports keep their existing schema and do not include private notes.

**Export notes** produces portable `lens-notes-v1` JSON, including captured text and every private field. Native and prototype can import this format; matching notes are skipped, while conflicting notes reject the import without replacing existing work. The prototype uses browser site storage, separate from desktop storage; export/import transfers notes between them. Clearing site data removes prototype notes. Prototype saving requires Web Locks (a secure browser context, including localhost) to protect concurrent tabs; unsupported contexts keep the draft unsaved. Its file picker limits an individual import to 10 MB; browser storage quota also applies. Back up exports privately.

Stable restoration requires the source app to expose stable conversation and message IDs. Notes cannot recover messages or edits that Lens never observed.

## Capture boundaries

This is a backup of **observations**, not a complete server archive. Hidden channels, messages never exposed, edits made entirely between reads, earlier edit history and original attachment files are unavailable. Accessibility reads run in a bounded helper process so a native reader crash cannot crash the overlay. Reads are spaced 750 ms after each completed scan; a slow accessibility tree increases that gap. Scrolling reveals more messages to capture. A blank accessible text field can represent a message containing only media; Lens does not reconstruct that media. The stored timestamp is the accessible label, which can omit precision.

Focus changes, disabled accessibility, source layout changes, permissions and storage failures can interrupt capture. Storage failure pauses capture and retains the failed pending observations in memory for retry; do not terminate the process before saving them. No automatic deletion or retention limit is applied to the local archive.

## Verification and roadmap

`./Lens-0.1.0-x86_64.AppImage --self-test` checks bundled AT-SPI imports, the native journal, observed edits, selection retention, clipboard and local OCR using harmless generated content. It does not establish live Discord access. `--check-capture` reports live accessibility status and a row count without printing message content. History loads 1,000 rows at a time; filtering and full archive export still cover all saved observations. Run source checks with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest`.

Windows, macOS, GNOME, WhatsApp, Facebook Messenger and Matrix support remain roadmap items. Their accessible identities, screen coordinates and capture permissions must be verified before claiming compatibility.

The matching interaction study is in `prototypes/message-wrap/`. Serve that directory locally and run `node prototypes/message-wrap/selection-check.cjs` for its selection and journal checks. Its sidebar is a test workbench; the native companion stays collapsed on the desktop.

The prototype and desktop overlay load the same `src/lens/assets/wrap.json` appearance contract: resting diameter, wrap radius, colors, acquisition/release margins, toolbar dimensions and animation timings. Magnify overlays captured text inside the wrap in both versions; it does not change the source app’s layout. Browser and software Qt rasterization can produce small differences in glow and fractional pixel rounding.
