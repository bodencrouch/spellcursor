---
title: Lens Desktop Selection Widget - Plan
type: feat
date: 2026-09-16
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---
# Lens Desktop Selection Widget - Plan

## Goal Capsule

- Objective: People can collect and copy selected visible conversation content with less precise dragging and fewer repeated actions.
- Means: Native Qt desktop controller, user-triggered screenshots, adjustable snapshot selection and local OCR (KTD1–KTD3).
- Authority: The Product Contract governs behavior; technical decisions and units implement it.
- Execution: Four dependent implementation units, native subagents with separate reviews, local branch delivery. The controller owns integration and verification.
- Stop conditions: Do not replace snapshot selection with account automation, claim hidden data fidelity, or publish externally. Report a unavailable live desktop or consent step as a verification limit rather than substituting fixture proof.
- Delivery: Working KDE-first application, launch instructions, tests, visual evidence, and roadmap. Other desktop platforms remain future work.

---

## Product Contract

### Summary

Lens is a floating desktop companion for selecting, reading, and copying content across apps. The first release supports user-directed snapshot capture on KDE Plasma, with Discord as the target workflow. It offers adjustable selection, local text recognition, review, and copying without accessing an account.

### Problem Frame

Selecting multiple chat messages repeatedly requires fine pointer movement and loses context when copied. The user wants a small movable desktop utility that reduces this effort and feels like a familiar desktop gadget. Pixel capture cannot retrieve information an app does not display, so the product must preserve the source image and distinguish recognized text from original message data.

### Requirements

**Capture and selection**

- R1. Run independently of Discord without tokens, DevTools, injection, private APIs, or automated account actions.
- R2. Offer a compact draggable floating controller and an explicit Capture action on KDE Plasma Wayland. Capture opens a clearly labeled frozen snapshot selection view; it must not imply a live message attachment.
- R3. Let the user draw a selection and resize its edges with forgiving handles, with keyboard nudges and a click-based alternative to dragging.
- R4. Recognize selected pixels locally and show selectable text rows with their source bounds. Rows are recognized lines or blocks, never guaranteed Discord message objects.
- R5. Shift-click extends a contiguous range from an anchor and Ctrl-click toggles rows inside Lens. Provide equivalent buttons and keyboard selection, and keep these modifiers local to Lens so Discord/system shortcuts remain unchanged.
- R6. Allow users to scroll the source app themselves and append a new explicit capture to their collection. Preserve capture order and expose duplicates for manual removal rather than silently deleting repeated text.

**Review and export**

- R7. Provide editable review text and copy plain text, escaped HTML, or the selected source image. Never imply that image crops are original attachments or that OCR is complete metadata.
- R8. Preserve the existing collection if capture is cancelled or fails. Prevent stale OCR results from replacing a later selection or a cleared collection.
- R9. Keep captured content in memory except private temporary OCR inputs that are removed after work. Do not send content over the network, log it, or retain it after Clear/exit; document OS screenshot and clipboard retention separately.

**Accessibility and presentation**

- R10. Include magnification, an adjustable reading focus strip, and a pinned crop view as useful reading tools. Controls have names, visible focus, keyboard access, and do not rely on color alone.
- R11. Use a compact glass-inspired graphite and cyan design with readable opaque surfaces, rounded geometry, and large targets. Avoid blur-dependent contrast or unnecessary animation.
- R12. Supply installation and launch instructions, capture limitations, and an app/platform roadmap covering WhatsApp, Facebook Messenger, Matrix, Windows, macOS, and GNOME. Public copy describes actual utility and makes no claim that branding establishes ToS compliance.

### Key Flows

- F1. Launch controller → request capture → compositor permission/selection → frozen snapshot → draw/resize region → recognize text → review rows → edit/copy.
- F2. Keep collection → return to source and manually scroll → add capture → select next region → append reviewed rows → remove duplicates manually → copy combined text.
- F3. Cancel or deny capture → return to controller with collection intact. Clear → invalidate in-flight work → remove owned content → return to idle.

### Acceptance Examples

- AE1. Selecting three lines and Shift-clicking the last selects the entire intervening range; Ctrl-clicking the middle removes only that row. Covers R3–R5.
- AE2. Cancelling a second screenshot leaves the first collection and edited text intact. Covers R6, R8.
- AE3. Text containing angle brackets and ampersands copies without creating active HTML; image export contains the source crop without selection decorations. Covers R7.
- AE4. Clearing while OCR runs prevents late callbacks from reintroducing content. Covers R8, R9.
- AE5. A source app that exposes no accessibility tree remains usable through explicit screenshot selection, with no inferred hidden fields. Covers R1, R2, R4.

### Scope Boundaries

Snapshot capture is the initial mechanism. Exact live cross-window message snapping, automatic scrolling, semantic AT-SPI integration, global shortcuts, and continuous PipeWire capture are later capability work, each requiring its own runtime evidence. Global hotkeys have no universally conflict-free default; local Shift/Ctrl interactions meet R5.

Other platforms and app-specific guarantees are roadmap items. This release does not promise complete conversation archives, hidden identifiers, original attachment retrieval, edit history, or background capture. It does not implement decorative accessibility features as cover for undisclosed behavior.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **PySide6 and Qt Widgets.** Native windows, accessible controls, image drawing, system dragging, and MIME clipboard fit the KDE-first workflow. The invoked UI-library catalog covers web primitives; native desktop overlays are outside it. No React wrapper or web dependency is needed. Governs R2, R3, R10, R11. [Qt for Python](https://doc.qt.io/qtforpython-6/).
- KTD2. **Screenshot portal first.** Use the session-bus Screenshot interface asynchronously with request tokens and response subscription before requesting capture. Prefer the broadly supported interactive option; only use newer target options after capability detection. Handle cancellation, missing backend, timeout, and late replies. Do not silently fall back to unrestricted capture. Governs R1, R2, R8. [Screenshot portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Screenshot.html).
- KTD3. **Owned snapshot canvas and local Tesseract.** Display the captured image inside Lens, map canvas coordinates back to source pixels, clamp crops, and preserve the original pixels. Tesseract TSV produces reviewable text rows and bounds; crop/recognition is asynchronous and generation-tagged. A pure geometry/selection/export model keeps testing independent of the GUI. Governs R3–R9. [Tesseract output formats](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html).
- KTD4. **Best-effort floating controller.** Request always-on-top and use Qt system move for its handle; maximize the owned selection window rather than forcing screen coordinates. Do not promise arbitrary top-level positioning under Wayland. Governs R2. [Qt application windows](https://doc.qt.io/qt-6/application-windows.html), [system move](https://doc.qt.io/qt-6/qwindow.html#startSystemMove).
- KTD5. **User-reviewed collection.** Selected rows append by explicit action; preview editing is an explicit export override that is reset only after confirmation or an explicit replace action. Each capture retains its source crop until removed or cleared; text export preserves order. HTML escapes user text and uses plain structural markup. Image copy is current crop, not a misleading image of the entire combined collection. Governs R6–R9. [Qt MIME data](https://doc.qt.io/qt-6/qmimedata.html).
- KTD6. **No installed-session changes for validation.** Use the installed system Python first, since Homebrew Python cannot assume RPM module availability. Runtime diagnostics report dependencies without exposing messages. Tests distinguish fixture GUI/OCR integration, session portal integration, and real Discord acceptance. Governs R9, R12.

### Design Specification

Goal: select and copy with fewer precise movements. Success means the controller stays small, the next action is visible, and export scope is clear.

Format: approximately 300×180 logical pixels for the idle controller; a resizable review window with a large image canvas and a 300–380 pixel side panel, stacking gracefully at narrow widths. Safe padding is 16 pixels, spacing follows a 4/8/12/16/24 scale, and primary targets are at least 36 pixels.

Hierarchy: Lens title and move handle → Capture screen → current collection count → reading tools. In review: Frozen snapshot badge → canvas → Recognize selection → recognized rows → Add selected → editable collection → Copy text / Copy HTML / Copy image / Clear. Escape cancels selection, not the underlying app.

Type: system sans, 14-pixel body, 12-pixel secondary text, 20-pixel title, medium-weight buttons. Color: graphite #171D26, surface #232D3A, near-white #EDF5FA, cyan #6ED8ED. Cyan marks selection and focus; borders and labels also communicate state. Opaque high-contrast content surfaces preserve readability when translucency is unavailable.

Selection alternatives: provide labeled Left, Top, Width and Height numeric inputs in source pixels, clamped to the image. Arrow keys on the focused canvas move the crop one source pixel; Shift+arrow moves ten. Native row selection supplies arrows, Space toggle and Shift range; visible Select all, Extend to focused row and Toggle focused row buttons provide pointer equivalents. A collection list exposes Remove selected entries and preserves other entries; removing while a text override is active requires an explicit discard-edits decision.

State copy: “Capture screen”, “Frozen snapshot”, “Recognize selection”, “Review text”, “Add selected”, “Copy text”, “Copy HTML”, “Copy image”, “Clear collection”, “Capture cancelled”, “Text recognition unavailable”. No marketing claims, hidden capture, or fake message counts.

### High-Level Technical Design

```mermaid
flowchart TB
  P[Controller and review windows] --> C[Portal capture service]
  C --> S[Source image in memory]
  S --> V[Snapshot canvas]
  V --> G[Clamped pixel crop]
  G --> O[Local OCR worker]
  O --> R[Recognized rows and bounds]
  R --> M[Review collection model]
  M --> E[Escaped text and HTML export]
  G --> I[Image clipboard export]
```

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> Capturing: explicit request
  Capturing --> Reviewing: image arrives
  Capturing --> Idle: cancel or error
  Reviewing --> Recognizing: selected crop
  Recognizing --> Reviewing: current result or error
  Reviewing --> Capturing: add capture
  Reviewing --> Idle: clear
  Recognizing --> Idle: clear invalidates result
```

```mermaid
sequenceDiagram
  actor User
  participant UI as Lens
  participant Portal as KDE portal
  participant OCR as Local OCR
  User->>UI: Capture
  UI->>Portal: Subscribe then request screenshot
  Portal->>User: Select and approve capture
  Portal-->>UI: Request response with image URI
  User->>UI: Select crop
  UI->>OCR: Pixels and generation
  OCR-->>UI: Recognized rows and generation
  UI->>UI: Discard stale results
  User->>UI: Review and copy
```

### Risks and Dependencies

The host currently has KDE Wayland, Qt/PySide6 6.11.1, Tesseract 5.5.3, English data, and system Python 3.14.7. Installed modules and a running portal are prerequisites, not capture proof. A portable Python package targets Python 3.11+ and documents distribution packages for native dependencies.

The running Screenshot interface reports version 2 with AvailableTargets=0, so interactive capture is the baseline. Screenshot permissions may require a user interaction unavailable to headless tests. Report that exact step if blocked. Do not relabel a synthetic image test as live Discord capture. Fractional scaling and multi-monitor source images require source-pixel mapping tests. OCR can lose emoji, formatting, and message boundaries; the source crop remains the fidelity reference.

Portal screenshot files are owned by the desktop service: read only local-file responses, do not indiscriminately delete their paths, and document that OS-managed files may remain. Owned OCR temporary files use private directories and clean up on success/failure. The system clipboard may retain copied data after Lens clears its memory.

### Alternatives

Electron would still require compositor-mediated capture and adds a browser runtime without solving cross-window positioning. Continuous ScreenCast/PipeWire adds ongoing session lifecycle for a first release that only needs discrete captures. AT-SPI is promising for later semantic text but installed bindings do not establish Discord support. These choices can remain separate adapters without committing storage or transport contracts, so a development bake-off is unnecessary.

---

## Implementation Units

### U1. Build selection and collection model

**Goal:** Define source geometry, recognized rows, range/toggle selection, collection editing, and safe exports.

**Requirements:** R3–R9, AE1–AE4; KTD3, KTD5.

**Dependencies:** None.

**Files:** `pyproject.toml`, `src/lens/__init__.py`, `src/lens/model.py`, `tests/test_model.py`, `.gitignore`.

**Approach:** Keep the model independent of Qt. Represent normalized pixel rectangles and immutable recognized rows with stable per-capture keys. Track selection anchor, collection entries, explicit edited-text state, and invalidation generation. Empty selection exports nothing; collection mutation cannot silently overwrite edits.

**Test scenarios:**
- Clamp reversed/out-of-bounds rectangles; reject zero-area crop.
- Extend range upward and downward, toggle a row, and maintain an anchor after toggling.
- Preserve duplicate text across two captures and export in explicit collection order.
- Escape HTML special characters and invalidate stale generations after Clear.

**Verification:** Focused model tests prove geometry and exported content without GUI dependencies.

### U2. Add portal capture and local OCR services

**Goal:** Acquire a user-approved source image and recognize a selected crop without blocking the UI.

**Requirements:** R1, R2, R4, R8, R9, AE2, AE4, AE5; KTD2, KTD3, KTD6.

**Dependencies:** U1.

**Files:** `src/lens/capture.py`, `src/lens/ocr.py`, `tests/test_capture.py`, `tests/test_ocr.py`, `pyproject.toml`.

**Approach:** Implement asynchronous portal request ownership, cancellation and bounded timeouts. Accept only local file URIs and validate decode/size before use. Keep callbacks on the GUI boundary. OCR invokes Tesseract without a shell, handles absent executables/language data, parses TSV conservatively, and returns source-relative bounds. Clear/cancel drops late results; temporary pixels are cleaned after process exit.

**Test scenarios:**
- Portal success, cancellation, malformed URI, missing service, and timeout terminate exactly once.
- Clear while awaiting response cannot load a new image into a cleared session.
- Real Tesseract recognizes a generated known-text crop; missing binary and failing process yield useful errors.
- TSV handles blank rows, embedded tabs, low confidence, and bounds offset.

**Verification:** Service contract tests plus actual local OCR round trip; a separate live portal check is required for platform acceptance.

### U3. Implement native controller and review workspace

**Goal:** Deliver the complete usable desktop interaction.

**Requirements:** R2–R11, F1–F3, AE1–AE5; KTD1–KTD6.

**Dependencies:** U1, U2.

**Files:** `src/lens/__main__.py`, `src/lens/app.py`, `src/lens/widgets.py`, `src/lens/theme.py`, `tests/test_ui.py`, `pyproject.toml`.

**Approach:** Apply the Design Specification to native Qt controls. Connect capture, crop, recognition, row selection, editable collection and clipboard into one path. Add magnification, reading focus strip, pinned crop view, local keyboard shortcuts and non-drag controls. Hide Lens-owned windows before requesting a source capture and restore on every terminal response. Bound image/crop lifetime and prevent stale callbacks. Retain collection on capture cancellation. Use a synthetic-image test boundary for repeatable offline verification without adding a public import workflow.

**Test scenarios:**
- Drive real widget events to draw/resize a crop, extend/toggle rows, append captures, edit, and copy.
- Activate each Copy action and verify its clipboard text, HTML and image payload with real Qt objects. Remove one repeated collection entry and preserve the other.
- Cancellation/error preserves collection; Clear invalidates delayed OCR.
- At narrow and large window sizes, controls remain reachable; high-DPI canvas transforms preserve crop pixels.
- Open/close pinned crop and Clear remove retained content while preserving system clipboard semantics.

**Verification:** Qt event-driven integration tests, screenshots inspected at two window sizes, and launch on the actual KDE session. Fixture evidence must be labeled.

### U4. Package, document and prove the KDE route

**Goal:** Make Lens launchable and record exactly which live behaviors work.

**Requirements:** R1–R12, F1–F3; KTD6.

**Dependencies:** U1, U2, U3.

**Files:** `README.md`, `docs/ROADMAP.md`, `docs/VERIFICATION.md`, `scripts/run-lens`, `packaging/lens.desktop`, `tests/test_launch.py`; earlier files only for demonstrated integration defects.

**Approach:** Provide a launch script that chooses the project virtual environment or an explicitly configured/system interpreter with required imports. Document setup, controls, capture scope, OCR limits and retention. Record verification commands and outcomes without private conversation contents. Use synthetic source text for shareable images and a separate redacted live acceptance record.

**Test scenarios:**
- Launch help and dependency diagnostics from outside the project directory.
- Missing native/OCR dependencies produce actionable instructions.
- Real KDE capture → selected crop → recognition → copied text with independently checked clipboard, or an exact live blocker.

**Verification:** Full test suite, launch smoke, visual inspection, dependency checks, and a live desktop acceptance attempt. External publication is not part of this unit.

---

## Verification Contract

The implementation defines repeatable test commands in packaging. Use system Python when consuming Fedora-installed PySide6. Model, service, and GUI suites cover the unit scenarios; GUI tests may use Qt offscreen for deterministic events. At least one integration route uses real Tesseract and real Qt clipboard MIME construction.

Desktop acceptance is separate: show the actual controller on KDE, request capture, select a known visible source region, recognize, copy, and check the result. Discord-specific acceptance requires visible Discord content captured through that route; if permission or access blocks it, document the precise boundary and do not call Discord support verified. Avoid capturing private chat content into test fixtures, logs or committed screenshots.

Inspect rendered native screenshots at compact and expanded widths. Complete task reviews and a final branch review, correct material findings, and preserve local evidence. No release validation command exists yet; public release and cross-platform packaging are not applicable to this delivery.

---

## Definition of Done

All four units are implemented, meaningful tests pass, and the app launches through documented instructions. Selection, review, local OCR and copying are demonstrated through real Qt objects. Platform and Discord evidence are separately recorded as passed or specifically blocked, with no substitution of fixture proof for live acceptance. Documentation exposes snapshot/OCR limitations and roadmap status. No abandoned experimental code remains. Changes are committed on the isolated feature branch; no push, PR, or merge is required.
