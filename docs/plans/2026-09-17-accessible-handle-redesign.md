# Accessible handle redesign

## Goal

Replace the radial puck and review-first launch with a compact, conventional
floating Lens controller. It must make movement obvious, use compositor-native
dragging on KDE Wayland, and expose the existing capture and reading tools in
progressive stages.

## Global constraints

- Keep snapshot capture explicit and honest. Lens does not attach to, inspect,
  or control another application's message objects.
- Reuse the existing portal capture, OCR, model, clipboard, magnification,
  reading-strip, pin, crop, selection, and export behavior. Add no dependency.
- Default UI is an opaque compact utility panel with real keyboard-focusable
  Qt controls: Capture screen, Open snapshot, Collection (N), Clear, Quit,
  and a visible Move Lens grip.
- The grip calls `QWindow.startSystemMove()` during the initiating press. On
  Wayland, a failed native move must not use `QWidget.move()` as a substitute.
- The full snapshot window must open on capture, initially show source and
  reading/crop controls, and reveal OCR and collection controls only when the
  user requests or creates relevant data.
- Preserve visible focus, named controls, 36px targets, desktop font sizing,
  and CPU-only opaque rendering. Do not retain the radial dial or add animated
  custom hit regions.

## Task 1: replace the launcher and stage the snapshot workspace

**Files:** `src/lens/app.py`, `src/lens/widgets.py`, `src/lens/theme.py`,
`tests/test_ui.py`.

Replace `LensDial` with a reusable visible `MoveHandle` plus native controls
in a compact normal utility window. Delete dial geometry, animation and
client-side Wayland movement. Reorganize `ReviewWindow` into Snapshot and
Collection views (native tabs or equally focusable disclosure controls), while
keeping the controller-facing attributes and existing data behavior. Keep
reading aids and precise crop controls available but initially collapsed.

**Acceptance:** an offscreen test proves a press on Move Lens dispatches the
native move request without capture; no test claims that offscreen movement is
a live Wayland result. Capture success opens Snapshot, OCR results do not force
Collection, and Collection remains explicit. Existing UI/OCR/copy/cancel tests
pass with updated selectors and no arbitrary old fixed-size assertions.

## Task 2: verify and package the redesigned application

**Files:** only necessary tests or verification documentation discovered in
Task 1, plus the generated AppImage outside git tracking.

Run the focused and full test suite, inspect both the compact controller and
the staged snapshot workspace through the actual Qt runtime, build the
AppImage, replace the installed Gear Lever integration, and launch it. Record
only observed runtime evidence; do not claim a headless/offscreen move proves
KDE compositor movement.

**Acceptance:** all tests pass, `--self-test` passes from the AppImage, Gear
Lever reports the replacement installed, and its launched process is observed.
