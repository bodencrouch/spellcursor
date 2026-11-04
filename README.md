# Lens

Lens is a floating KDE Plasma workspace for power users: select messages, keep private notes, and retrieve context across conversations. Drag its compact wand handle onto a message: the handle wraps the message in a glowing selection border. Painting and animation use Qt's software renderer and support reduced motion.

Lens reads Discord's exposed operating-system accessibility tree. It does not use account tokens, DevTools, JavaScript injection or private network APIs. Accessibility branding does not itself establish compliance with another app's terms; this project makes no such guarantee.

## Install and run

```sh
chmod +x Lens-0.1.0-x86_64.AppImage
./Lens-0.1.0-x86_64.AppImage
```

The Linux x86_64 AppImage bundles Python, Qt/PySide6, AT-SPI bindings, Tesseract and English OCR data. Application code uses QtPy; the AppImage selects PySide6, while source installations can select PySide6, PyQt6 or PyQt5. The original accessibility target is KDE Plasma Wayland with XWayland and an operating-system accessibility bus. Recent candidates were built and directly checked on Debian 13 X11; the bundled Python requires at least glibc 2.38, and other dependencies may require newer. Cross-distribution compatibility is not established. On KDE Wayland the overlay uses XWayland for screen placement and input masks; explicit `QT_QPA_PLATFORM` overrides remain available.

Discord must expose its accessibility tree. This may require launching it with `--force-renderer-accessibility` and enabling the desktop accessibility bus. When capture is enabled, Lens can continue reading Discord's showing, non-minimized accessibility tree while Discord is behind another app. It still cannot see hidden or unloaded messages, and reports unavailable capture instead of inventing identities.

For source use, install Python 3.11+, QtPy and one Qt binding (`pip install -e '.[pyside6]'`, `'.[pyqt6]'` or `'.[pyqt5]'`), plus PyGObject/AT-SPI, Tesseract and English OCR data, then run `scripts/run-lens`. Set `QT_API=pyside6`, `pyqt6` or `pyqt5` to choose a binding when multiple are installed. Set `LENS_PYTHON` to choose an interpreter when `.venv` is absent. The AppImage build currently targets PySide6: `PYTHONNOUSERSITE=1 .venv/bin/python scripts/build-appimage.py`.

## Selection and history

Discord accessibility backup starts automatically on first use and resumes on later launches unless you paused it. Right-click the wand or use Lens in the KDE system tray to turn off **Discord → Record Visible Messages**; the tray tooltip reports whether backup is active. The same controls include **Discord → Select Messages** to focus keyboard selection. Lens only reads rows exposed by Discord's showing conversation through the operating-system accessibility tree. Capture can continue while Discord is behind another app and while Lens has focus; hidden, minimized or unloaded rows remain unavailable. Edits are retained when observed, but messages that appear and disappear between observations, before Lens starts, or while capture is paused cannot be recovered. This is a best-effort local observation history, not a complete server-side backup.

- Drag the wand onto a message to select it. Drag a selection's top or bottom handle to preview and extend that run. The catch tolerates small pointer movements outside a message. Pull away and drop to unwrap; Escape cancels an unfinished drag. While dragging across apps, Lens probes accessible controls under the pointer; dropping on a recognized control offers its available actions and keeps the message selection pinned.
- Ctrl+click toggles a message; Shift+click selects a range; Ctrl+Shift adds a range. These actions apply while Lens selection mode is active.
- Arrow keys and Home/End move selection; Ctrl+arrows move focus; Space selects; Ctrl+A selects known observed rows; Ctrl+C copies selected text.
- Escape clears the selection and returns clicks through the overlay to Discord. Right-click a border for the Discord commands. **Settings → Reduce Motion** controls animation.
- **Magnify** enlarges captured text inside the glowing wrap; **Reading focus** dims other visible messages. Focus a selection edge and use Up/Down to resize with the keyboard.
- **Export selected** writes TXT, escaped HTML, CSV or JSON. JSON and CSV preserve exposed message-row details alongside captured text, author and timestamp; TXT and HTML are text-only. The history window can export individual observed versions, import a Lens JSON archive or make a consistent SQLite backup.
- **Screen Capture → Capture Screenshot…** offers local OCR, crop copying, zoom and a reading focus strip when an app does not expose accessible messages. You can save reviewed OCR rows to **Notes & tags** and search or annotate them later. They remain screenshot-and-crop-scoped rows, not verified app message IDs. Choosing **Save selected + crop for Notes & tags** also retains the user-selected crop in the private local journal; full archive, Notes JSON and SQLite backup include those pixels. Crops up to 64 MiB and 100 megapixels are accepted. The crop may contain surrounding material within the selected region. Journal files are local and unencrypted.
- **Settings → Actions and Shortcuts…** lets you hide or reorder commands within extension menus and assign Lens-window shortcuts. The first extension format is versioned JSON metadata with allowlisted Lens workflows; it does not load extension code. See [the extension guide](docs/EXTENSIONS.md) for the manifest and compatibility rules.

Selected exports retain the version captured when you selected each message. Deselect and select again to capture its latest observed version; later edits remain independently available in Local history. Filtering history preserves hidden selected versions in exports. The explicit **JSON with Private Notes…** option also packages notes, analysis, focus, parked thoughts, tags, the observed revisions for those selected message identities, and any older captured version used as the note's evidence basis. **JSON with Notes and Source Images…** additionally includes saved screenshot crop pixels; a crop can contain nearby, unselected content. Ordinary TXT, HTML, CSV and JSON exports never include private notes or source crops.

Selections use exposed channel/message IDs and remain stored when rows leave the accessibility tree. When the same IDs reappear, their selection returns. Different observed text or metadata adds a version; unchanged observations do not add duplicates. An A → B → A sequence retains all three observed versions. Nothing disappearing from a viewport is treated as a deletion.

History lives in the user-local Qt application data directory, normally `~/.local/share/Lens/observations.sqlite3`, with owner-only file permissions. It is unencrypted local data. Pause stops new capture and preserves existing history. **Erase all local Lens history** in Local history pauses capture and atomically removes captured messages and revisions, annotations, tags, selections, capture records and saved OCR crops; export anything you want to keep first. Erasing does not remove copies already retained by system clipboard managers.

## Message notes and tags

Choose **Notes** beside a wrapped selection, or press **Ctrl+N** while Lens has keyboard focus. It opens the focused selected message, falling back to the first selected message. Right-click the wand or use the tray for **Discord → Notes and Tags…**, including messages that have scrolled away. Local history also offers **Message notes** for an individual captured version.

Each note keeps its conversation/message identity and original captured text. Later observed edits do not silently change that evidence. Separate fields hold **Notes**, **Analysis** (your interpretation), **Current focus** (one thing to resolve), and **Parked thoughts** (private reasoning to revisit). Comma-separated tags group notes across conversations. Search includes message text, author, notes, analysis, focus and parked thoughts; the tag filter matches a whole tag.

Save is explicit. Closing an unsaved native draft offers Save, Discard or Cancel; a failed or conflicting save preserves the draft. Simultaneous editors cannot silently overwrite a newer saved note. Notes use the same unencrypted, owner-only SQLite journal as history, survive restarts, and are included in database backups and full workspace JSON exports. Selected-message exports include captured accessible details when present; private notes and source crops require choosing their clearly labeled JSON export options.

**Export notes** produces portable `lens-notes-v1` JSON, including captured text and every private field. Native and prototype can import this format; matching notes are skipped, while conflicting notes reject the import without replacing existing work. The prototype uses browser site storage, separate from desktop storage; export/import transfers notes between them. Clearing site data removes prototype notes. Prototype saving requires Web Locks (a secure browser context, including localhost) to protect concurrent tabs; unsupported contexts keep the draft unsaved. Its file picker limits an individual import to 10 MB; browser storage quota also applies. Back up exports privately.

Stable restoration requires the source app to expose stable conversation and message IDs. Notes cannot recover messages or edits that Lens never observed.

## Capture boundaries

This is a backup of **observations**, not a complete server archive. A Discord observation stores exposed channel/message IDs, visible message-body and accessory text (including exposed embed cards), author and timestamp labels, plus visible accessible role/name/description/text for supported child controls such as links, images and reactions when the app exposes those fields. Child-detail capture is capped at 128 items and 64 KiB per message; its `truncated` flag shows when those limits were reached. Lens does not retrieve link destinations, hidden values or original attachment files. Hidden channels, messages never exposed, edits made entirely between reads and earlier edit history are unavailable. Accessibility reads run in a bounded helper process so a native reader crash cannot crash the overlay. Reads are spaced 750 ms after each completed scan; a slow accessibility tree increases that gap. Scrolling reveals more messages to capture. A blank accessible text field can represent a message containing only media; Lens does not reconstruct that media. The stored timestamp is the accessible label, which can omit precision.

Focus changes, disabled accessibility, source layout changes, permissions and storage failures can interrupt capture. The Local history window reports the latest capture status, last check, completeness and last time message rows were exposed. Full workspace JSON and SQLite backups retain bounded capture-session records, including pauses, unavailable or partial trees, and sessions interrupted by a crash or forced exit. These records contain status and scope metadata, not message content; the journal keeps at most 500 session records, while observations and annotations have no automatic retention limit. Before writing captured rows to the main journal, Lens commits them to a separate owner-only pending-observation SQLite queue in the same local app-data directory. The queue holds at most 10,000 rows or 64 MiB; if it fills or cannot be written, Lens pauses capture and visibly reports that the latest snapshot was not queued. Pending rows replay at the next launch or when capture resumes, and are removed only after the journal accepts them. If the journal is unavailable, Lens reports the count retained in the queue and lets you close; it retries on the next launch. This queue is still unencrypted local data, and it cannot preserve a snapshot if the queue itself is unavailable or full.

## Bundled selected-text action

In POSIX source/wheel installations, the frozen snapshot review includes a
default-available selected-text Python action. AppImage/frozen builds require the
bundled standalone worker and exact reviewable source; the action stays disabled
if either is missing. Select reviewed OCR rows and choose **Review selected-text extension…**.
Every run requires exact-source review and separate one-time code/data consent;
nothing executes automatically. Work runs in the background and is cancelled
when its selection changes. See [integration and limits](docs/SELECTED_TEXT_INTEGRATION.md).

## Verification and roadmap

`./Lens-0.1.0-x86_64.AppImage --self-test` checks bundled AT-SPI imports, the native journal, observed edits, selection retention, clipboard and local OCR using harmless generated content. It does not establish live Discord access. `--check-capture` reports live accessibility status and a row count without printing message content. History loads 1,000 rows at a time; filtering and full archive export still cover all saved observations. Run source checks with `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest`.

Windows, macOS, GNOME, WhatsApp, Facebook Messenger and Matrix support remain roadmap items. Their accessible identities, screen coordinates and capture permissions must be verified before claiming compatibility.

The matching interaction study is in `prototypes/message-wrap/`. Serve that directory locally and run `node prototypes/message-wrap/selection-check.cjs` for its selection and journal checks. Its sidebar is a test workbench; the native companion stays collapsed on the desktop.

The prototype and desktop overlay load the same `src/lens/assets/wrap.json` appearance contract: resting diameter, wrap radius, colors, acquisition/release margins, toolbar dimensions and animation timings. Magnify overlays captured text inside the wrap in both versions; it does not change the source app’s layout. Browser and software Qt rasterization can produce small differences in glow and fractional pixel rounding.

## Floating frozen-screenshot prototype

Run `scripts/run-frozen-lens` for a compact Lens control that explicitly requests
one screenshot, then places the draggable/resizable Lens over an owned frozen
review window. No capture starts on launch and nothing is continuously monitored.
See [the frozen overlay guide](docs/FROZEN_OVERLAY.md) for scope, source launch,
privacy boundaries and validation limits. This started as a separate source
prototype; the bundled integration below now exposes it through the regular app.


## Bundled accessibility Lens

Normal startup now includes **Screen Capture → Capture Tools…** in the wand/tray menu.
It is a shipped declarative extension using the public SDK and a host-owned UI
operation. Opening it does not take a screenshot: choose a capture method, then
use its explicit capture button. Existing Discord observation behavior remains
unchanged. The overlay implementation and manifest are included in source/wheel
installs, with no examples-directory dependency. See
[the bundled accessibility guide](docs/BUNDLED_ACCESSIBILITY.md).

## Live pixel lenses

**Screen Capture → Capture Tools…** offers a screen-region magnifier and a separate
**Live X11 named-window lens**. Both open stopped and require explicit per-run
confirmation. Named-window mode can read covered content from the specifically
selected application crop and can overlap it without recursive capture. It needs
a compatible XComposite compositor, one screen at 100% scale and the optional
`linux-window` dependency for source installs. It does not fall back to root
capture if unavailable. **Freeze for OCR / extension review** stops capture and
uses the current approved frame. See [scope and limits](docs/LIVE_X11.md).

This is a floating over-source pixel viewer, not yet transparent frameless live
OCR or language translation. The latter remains a separate extension concern.

## Native snapshot entry point

Run `lens --accessibility` (or the AppImage with `--accessibility`) to open the
bundled capture/OCR tools without the Discord workspace or forced XWayland.
The optional **Native screen snapshot** mode uses Qt6 Multimedia to take one
frame from an explicitly selected screen, then stops capture before frozen
review. Native Linux streaming is disabled until backend selection and pending portal
cancellation are reliable; use the existing Screenshot portal or X11 mode. See [requirements, consent and current
limits](docs/NATIVE_SCREEN_SNAPSHOT.md). Existing screenshot and local-image
paths remain available; this does not establish live Wayland overlay support.

The existing one-shot Screenshot portal keeps cancelled requests alive only for
bounded cleanup, rejects late results and limits decoded image size. Portal
interaction and returned scope depend on the desktop backend; an interactive
request is not a guaranteed picker. See [portal behavior and limits](docs/SCREENSHOT_PORTAL.md).

## Discord action package

Discord message notes, selected-message copy and JSON export are also exposed by
the shipped `lens.discord` declarative package, authored with the public SDK.
The package calls existing host operations and receives no message/note/export
data or Python execution grant. See [the extension boundary](docs/DISCORD_EXTENSION.md).

### Desktop input readiness

The workspace menu can inspect the running Linux desktop portal's advertised
input devices without opening a permission dialog or sending input. This is
read-only discovery, not a usable keyboard/pointer controller. See
[desktop input readiness](docs/DESKTOP_INPUT_UI.md) for the remaining integration
and consent requirements.
