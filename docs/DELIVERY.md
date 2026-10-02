# Lens delivery evidence

## Scope

KDE Plasma / Discord independent accessibility overlay and matching local
interaction prototype. Other desktops and messaging applications remain roadmap
items. Existing canonical-checkout changes are outside this feature worktree.

## October 2 continuation

The approved circle-to-border interaction is retained. Native dragging now uses
the prototype's 3-pixel acquisition / 30-pixel release tolerance, previews the
whole resized run, and restores state after Escape, app deactivation or lost
edge-handle capture. Free drops stay within the desktop, and resting position
is saved. KDE's system tray exposes the same controls as the floating widget.

Selected exports retain captured versions while subsequent edits continue into
history. Hidden history selections remain part of exports. Failed selection
writes restore the saved selection, keeping highlights and exports consistent.
The magnified reader displays the same captured text as selected exports. The prototype now
uses durable live observation heads for both saving and viewport deduplication,
so a future-dated import cannot mask a later live edit.

Verification uses synthetic content unless explicitly identified as live:

- Source suite: **71 passed**. Includes stable edge focus across remounts,
  repeated keyboard resizing, failed-save rollback, lost mouse capture and real
  helper subprocess failure/recovery/reaping.
- Source `--self-test`: passed, including original selected content plus later
  edit history, database reopen, clipboard and OCR.
- Prototype Node checks cover selection, 2,000 logical rows, exact exports,
  version history, archive partitions, transaction queue and imported heads.
- Browser check: selected two rows, navigated to row 1,999 (both selected rows
  unmounted), exported their exact JSON, then returned and saw selection restored.
- Installed September 20 AppImage hash was verified unchanged at continuation:
  `e10417f567a5d6b4026c52e533a49ea18dac261ace04dd9747501ef84a314231`.
- Gear Lever Launch action was invoked; the same host launcher command was then
  exercised through its Flatpak environment and Lens appeared in the accessibility
  application tree. This is launcher-path evidence, not a claim that the first
  UI action independently launched the process.
- Current Discord accessibility exposes a settings/dialog view and no message
  IDs. Current live capture reports zero rows. It is not a new live message
  capture proof; the September 20 packaged check saved seven exposed messages
  and matched their text in a temporary archive.

## Interaction references

[AssistiveTouch](https://support.apple.com/en-us/111794) informs the movable,
unobtrusive control and dismissible actions.
[Windows Magnifier](https://support.microsoft.com/en-us/accessibility/windows/magnifier/use-magnifier-to-make-things-on-the-screen-easier-to-see)
informs keyboard access and predictable exit. Lens's magnetic wrapping itself
comes from the approved prototype, not a claimed feature of these applications.

## Release receipt

- Final source suite: **71 passed**; prototype checks and source self-test passed.
- Built and installed AppImage self-tests both passed with software/offscreen Qt.
- Installed: `/home/brunner56/AppImages/lens.appimage` (120,482,296 bytes).
- SHA-256: `d40f5038e9a3b9491d78a2f579360520e0da4efa19566a7fa190bffac1ca9c03`.
  Installed and build artifacts match byte-for-byte.
- Previous installed build preserved at `dist/rollback/lens-2026-09-20.appimage`;
  the earlier rollback also remains intact.
- Exactly one Lens desktop entry references the installed AppImage. Launched
  through Gear Lever's Flatpak host `gtk-launch lens.desktop` path; exit status 0.
  The updated Lens process (4002718 at verification) exposed its top-level window
  in AT-SPI and ran from the newly mounted AppImage.
- Prototype remains served at `http://localhost:33287/`.
- Actual `ce-code-review` run `20261002-090425-c348a5c9` completed: seven local
  reviewers, Claude peer, merged findings, validation and report. Receipt:
  `build/review/20261002-090425-c348a5c9/review.json` (local build artifact).
  Its two confirmed P2 findings are resolved: helper failure/response recovery
  tests and stable message/side keyboard edge focus. Targeted regressions and
  the final complete source suite passed after those changes.

The final reuse, quality and efficiency simplification reviews completed without
source changes. Optional consolidation and unmeasured batching suggestions were
deferred to preserve the verified behavior and migration semantics.

The capture reader remains subject to the observation boundaries in README.
No fresh live Discord conversation capture is claimed for October 2: Discord
currently exposes settings, not message rows. The earlier seven-message live
capture and compositor interaction evidence remains separately dated above.
Native visual evidence is in `evidence/native-wrap.png`; current prototype
browser evidence is in `evidence/prototype-wrap.jpg`.
