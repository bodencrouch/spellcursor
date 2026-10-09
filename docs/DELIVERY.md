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

## Prototype parity correction — 2026-10-02

The floating interaction uses one appearance asset, `src/lens/assets/wrap.json`, served directly to the prototype and bundled with the desktop AppImage. The synthetic conversation and prototype workbench are test fixtures, not desktop overlay panels. Both reading tools place captured text inside the wrap rather than altering the source conversation.

Corrected differences include active-run choice, morph origin/radius/dot fade, immediate free dragging, catch/closure timing, drag modifier behavior, edge anchor preservation, compact toolbar sizing/reveal, provisional reading focus, blank-area clearing and stationary circle behavior. The desktop's global workspace stylesheet no longer inflates overlay buttons. Animated native input masks track the moving shape; a free drop keeps its circle at the new resting position.

Verification: 84 native tests passed; Node selection, logical export, persistence and archive checks passed; source and bundled AppImage self-tests passed with software/offscreen rendering. No project lint or typecheck command is configured.

Paired fixture measurements (Noto Sans): prototype action strip 231.36 × 33.05px, native 231 × 33px. For the same 675 × 90px source message, wrap widths both 683px and reading widths both 657px. Magnified wrap heights are 117px in the browser and 118px in Qt due to line-height/pixel rounding. Native glow uses CPU QPainter layers; browser blur and Qt rasterization are not pixel-identical. Native source viewport constraints depend on the bounds supplied by accessibility.

`docs/evidence/prototype-parity-magnify.jpg` is a browser screenshot of synthetic Maya text. `docs/evidence/native-parity-magnify.png` is an offscreen software render of the same native captured-text fixture, not live Discord or compositor drag proof. Its opacity effect was disabled only for QWidget.render after reaching full opacity, because Qt does not render nested opacity effects through that diagnostic path.

Simplification: applied shared provisional selection calculation, one owner for reader visibility and unchanged-document retention; skipped protected-member easing reuse as low value. Preserved browser reader markup and scroll position on geometry updates. Review and installed artifact details follow below.

Review fixes also preserve durable selections on stationary edge clicks, detach Qt readers before deleting cached documents, and expose keyboard focus outlines on selection handles and toolbar buttons. Regression coverage includes deferred document deletion across a Magnify off/on cycle with disjoint selections.

The completed review receipt is `build/review/20261002-100435-52613f0f/review.json` (`status: complete`, `Ready to merge`, no remaining actionable findings). It includes local correctness, maintainability, testing, performance and frontend timing review, an independent Claude peer, and discriminating validators for document lifetime and keyboard focus. The source also verifies that active selection handles follow the border during its morph. Bottom-adjacent source viewport clipping and differences in browser/Qt rasterization remain platform comparison checks; the offscreen fixture does not establish compositor-level pixel equivalence.

Caller follow-up resolved the review advisories: Magnify now preserves at least the original wrap height at the screen bottom (native regression plus matching browser guard), and toolbar fade verification uses a bounded poll with explicit delay/duration assertions. The served browser fetched the shared appearance asset, selected Maya and displayed the Magnify reader inside its wrap. Source-viewport clipping outside this fixture remains a platform comparison limit.

Final AppImage installed at `/home/brunner56/AppImages/lens.appimage`, SHA-256 `244dcaf0b76e4548f8f40015e96b9594cec45da1be5c61d9277339df695fbdfb`. Relaunched through Gear Lever’s registered `lens.desktop` entry; rollback retained at `dist/rollback/lens-2026-10-02-before-parity.appimage`.


## Persistent message notes — 2026-10-09

The wrapped selection now offers Notes; Ctrl+N works while Lens has focus. Notes & tags is available from the circle/tray and Local history can open notes for a captured version. Notes retain their original captured evidence across later message edits and viewport unloading. Separate manual Notes, Analysis, Current focus and Parked thoughts fields share searchable tags across conversations. Public positioning is a power-user communication workspace; optional drafting assistance remains the final roadmap goal.

Storage is additive to the existing owner-only SQLite journal. Full workspace JSON schema 2 and SQLite backups include annotations; selected-message exports retain schema 1 and exclude private notes. Native/prototype portable notes use lens-notes-v1. Idempotent imports skip matching notes; conflicts roll back without replacing existing data. Native editor saves compare the previous saved revision under a database transaction. Browser saves/imports compare and write under an exclusive Web Lock, preserving a draft on conflict or unavailable storage. Browser Web Locks requires a secure context (localhost works), and its file picker accepts up to 10 MB per import.

Verification: 93 native tests passed. Node selection/export/archive checks and notes checks passed, including serialized concurrent saves, missing locks and quota failures. An actual Python → JavaScript → Python portable roundtrip preserved captured evidence and Unicode tags. Native parent-close Cancel, failed Save and Discard paths retained drafts or existing saved notes as appropriate; long imported focus/tag fields survived an unrelated edit. The 1,000-row notes page loaded in 0.156 seconds on the local journal in a synthetic check; that is not a general performance guarantee. No project lint/typecheck command is configured.

Browser checks saved all fields, reloaded, filtered by exact tag and reopened the note. An isolated loopback origin also verified Ctrl+N and a real Web Locks save/reload. Download was requested, but the in-app browser download event timed out; filesystem download delivery was not verified. The JSON roundtrip was verified independently. Evidence: evidence/prototype-message-notes.png, evidence/prototype-notes-library.png and evidence/prototype-notes-locked-save.png. evidence/native-message-notes.png is an offscreen software render of a synthetic editor, not live Discord/compositor evidence. The floating wrap continues using the shared appearance asset; expanded notes use their platform's dialog controls.

The bundled binary and actual AppImage software/offscreen self-tests passed; archive inspection confirms lens.notes is bundled. Built with an isolated PyInstaller environment on the internal drive because external-drive I/O stalled the project environment and an unrelated user-site pathlib backport conflicted with PyInstaller. No existing Python environment was changed.

AppImage SHA-256: eb525a8406096b9f31686e128ed826f7ffc74897d482bb02a84f07cf426ab899. The previous installed artifact is retained at dist/rollback/lens-2026-10-09-before-notes.appimage. New installation and completed review receipt are recorded below.


Review: actual ce-code-review completed with status complete, Ready to merge and no open actionable findings. Durable receipt: build/review/20261009-notes-54af8e15/review.json. Eight local reviewers plus an adversarial fallback were used; both external peer routes failed before sending a prompt. The adversarial pass found the prototype cross-tab write race; an independent validator confirmed the final lock fix. Simplification reused the existing journal and retained bounded queries after measurement; closed collection editors now release their Qt objects. A follow-up 1,002-note check verified Load more, search beyond the first page, filter reset and exact tags across conversations.

Installed artifact: /home/brunner56/AppImages/lens.appimage, atomically replaced after checksum verification with the previous artifact preserved as rollback. Release output: dist/Lens-0.1.0-x86_64.AppImage. Launched through Gear Lever's registered lens.desktop entry; the new process and its Lens message wrap window were verified on the accessibility bus. The installed AppImage's software/offscreen self-test also passed. Native and browser storage remain separate and portable JSON provides explicit transfer.
