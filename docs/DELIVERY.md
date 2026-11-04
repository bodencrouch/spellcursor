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

Storage is additive to the existing owner-only SQLite journal. Full workspace JSON schema 2 and SQLite backups include annotations; selected-message exports retain schema 1 and exclude private notes. Native/prototype portable notes use lens-notes-v2: every note basis retains its capture source, identity quality, and observation timestamp, with saved OCR crops included only when present. The importer continues to accept legacy lens-notes-v1 archives, which lack those provenance fields. Idempotent imports skip matching notes; conflicts roll back without replacing existing data. Native editor saves compare the previous saved revision under a database transaction. Browser saves/imports compare and write under an exclusive Web Lock, preserving a draft on conflict or unavailable storage. Browser Web Locks requires a secure context (localhost works), and its file picker accepts up to 10 MB per import.

Verification: 93 native tests passed. Node selection/export/archive checks and notes checks passed, including serialized concurrent saves, missing locks and quota failures. An actual Python → JavaScript → Python portable roundtrip preserved captured evidence and Unicode tags. Native parent-close Cancel, failed Save and Discard paths retained drafts or existing saved notes as appropriate; long imported focus/tag fields survived an unrelated edit. The 1,000-row notes page loaded in 0.156 seconds on the local journal in a synthetic check; that is not a general performance guarantee. No project lint/typecheck command is configured.

Browser checks saved all fields, reloaded, filtered by exact tag and reopened the note. An isolated loopback origin also verified Ctrl+N and a real Web Locks save/reload. Download was requested, but the in-app browser download event timed out; filesystem download delivery was not verified. The JSON roundtrip was verified independently. Evidence: evidence/prototype-message-notes.png, evidence/prototype-notes-library.png and evidence/prototype-notes-locked-save.png. evidence/native-message-notes.png is an offscreen software render of a synthetic editor, not live Discord/compositor evidence. The floating wrap continues using the shared appearance asset; expanded notes use their platform's dialog controls.

The bundled binary and actual AppImage software/offscreen self-tests passed; archive inspection confirms lens.notes is bundled. Built with an isolated PyInstaller environment on the internal drive because external-drive I/O stalled the project environment and an unrelated user-site pathlib backport conflicted with PyInstaller. No existing Python environment was changed.

AppImage SHA-256: eb525a8406096b9f31686e128ed826f7ffc74897d482bb02a84f07cf426ab899. The previous installed artifact is retained at dist/rollback/lens-2026-10-09-before-notes.appimage. New installation and completed review receipt are recorded below.


Review: actual ce-code-review completed with status complete, Ready to merge and no open actionable findings. Durable receipt: build/review/20261009-notes-54af8e15/review.json. Eight local reviewers plus an adversarial fallback were used; both external peer routes failed before sending a prompt. The adversarial pass found the prototype cross-tab write race; an independent validator confirmed the final lock fix. Simplification reused the existing journal and retained bounded queries after measurement; closed collection editors now release their Qt objects. A follow-up 1,002-note check verified Load more, search beyond the first page, filter reset and exact tags across conversations.

Installed artifact: /home/brunner56/AppImages/lens.appimage, atomically replaced after checksum verification with the previous artifact preserved as rollback. Release output: dist/Lens-0.1.0-x86_64.AppImage. Launched through Gear Lever's registered lens.desktop entry; the new process and its Lens message wrap window were verified on the accessibility bus. The installed AppImage's software/offscreen self-test also passed. Native and browser storage remain separate and portable JSON provides explicit transfer.


## Capture-scoped snapshot notes — 2026-10-09

The frozen-snapshot review can save selected, user-reviewed OCR rows into the same local Notes & tags journal used by the Plasma overlay. Each item is keyed to its screenshot and exact crop plus OCR row ordinal, with source `screenshot-ocr` and identity basis `screenshot-crop-row`. The note editor and library display that provenance explicitly. This is not a verified app message identity; re-capturing creates a new capture scope, and source screenshot pixels are not persisted. Saving one selection is a single database transaction, creates empty annotations only when none exist, and does not replace a user's saved notes on repeat.

Verification: 95 native tests pass under Qt offscreen. Inline headless interaction smokes checked crop-specific identity, OCR source, identity label, annotation basis, transaction rollback, idempotent revisions and preservation of existing notes. The unpacked PyInstaller executable on internal NVMe passed `--self-test`. A fresh AppImage was packaged at `/home/brunner56/AppImages/lens-kde-snapshot-notes-20261009.appimage` (120,498,680 bytes); its runtime self-test timed out before returning because reads from the MyBook-backed AppImages path blocked in kernel storage I/O. Gear Lever's documented `--integrate` CLI was also attempted under Xvfb, but its Flatpak process timed out in `blk_mq_get_tag`; the candidate remains unintegrated and unverified through Gear Lever. The existing installed AppImage was not replaced. A 57,671,680-byte incomplete internal-drive copy is preserved as `/home/brunner56/lens-kde-snapshot-notes-20261009.partial` after its bounded copy also stalled; it is not an AppImage candidate.

Atomic batch-save follow-up: the complete offscreen suite again passed (95 tests), and an in-memory SQLite smoke verified whole-selection rollback on injected failure, repeat-save idempotency, and preservation of existing annotations. AppImage `/home/brunner56/AppImages/lens-kde-snapshot-atomic-20261009.appimage` passed its own `--self-test`; SHA-256 `18939d0cc0ec8ef505c4cce542967213402b018eae379f7ae4d28fadd2f8b65c`. The verified candidate atomically replaced the Gear Lever-registered `/home/brunner56/AppImages/lens.appimage`; its SHA-256 matches the candidate. The prior installed artifact was preserved at `dist/rollback/lens-2026-10-09-before-atomic-ocr.appimage` with its original SHA-256. Gear Lever's installed-app inventory still named the registered Lens path, and launching its generated `lens.desktop` entry under Xvfb displayed `Lens · Message wrap`; `xdotool` closed the verification instance. This verifies the registered entry and UI startup, not live Discord capture.

## Cross-app wand probe and headless candidate — 2026-10-09

AT-SPI point recognition now descends from container hit-test results to the smallest actionable accessible child containing the pointer. It returns the target role, accessible name, description and screen bounds; it does not invoke the target. A private D-Bus/Xvfb GTK fixture recognized a synthetic button through both the normal probe and the isolated production worker. This proves the synthetic AT-SPI path only, not browser or live Discord recognition.

The candidate `/home/brunner56/AppImages/lens-kde-wand-crossapp-20261009.appimage` was built from the active KDE worktree, reports Lens 0.1.0 and passes the software/offscreen self-test. SHA-256: `70d80b0703de2c1ab0ebb14a65f210e810bf1f6175d4deee44514b7ff8e88f8a`. The pre-existing `/home/brunner56/AppImages/lens.appimage` was left unchanged.

The host `--check-capture` attempt timed out before returning a status; no live Discord message capture is claimed. A headless Gear Lever launch accepted the candidate path but did not produce a window: the Gear Lever process waited in storage I/O while its installed Flatpak files reside on the external MyBook volume. The new candidate has not been installed or verified through Gear Lever. These checks used a synthetic target and contain no conversation text.

Follow-up headless verification: the candidate's `--self-test` passed again. The complete Qt offscreen suite passed (95 tests). Under Xvfb/X11, the cross-app drop regression passed as part of a 93-pass run and confirmed that a recognized foreign control opens its action menu while the saved message selection remains selected. Two other UI tests failed in bare Xvfb: one requires a window manager to deliver focus to a Qt tool window, and one assumed a screen taller than Xvfb's default 480 pixels; both pass under Qt's offscreen plugin. A 1920×1080 Xvfb rerun removed the screen-size failure but still cannot supply window-manager focus. Gear Lever's Flatpak launch again stalled in uninterruptible external-storage I/O before a window appeared; no Gear Lever installation or launch is claimed. The installed `lens.appimage` remains unchanged.

## Wand affordance and cross-app handoff — 2026-10-09

The collapsed handle now has a restrained wand silhouette with one warm tip and collar detail. Native painting and the browser prototype consume the same appearance setting; the feedback remains QPainter/CSS software rendering. During a moved drag, Qt tool-window deactivation no longer resets the interaction. A pinned message selection remains committed while the wand probes accessible controls in another app; dropping on a recognized control opens its available actions without replacing the message selection.

Verification: the complete offscreen Qt suite passed (95 tests), the browser selection/journal checks passed, and an inline offscreen interaction check simulated window deactivation, a recognized browser control and drop while asserting the saved message selection remained unchanged. The rebuilt candidate `/home/brunner56/AppImages/lens-kde-wand-final-20261009.appimage` passed `--self-test` and reports `Lens 0.1.0`; its SHA-256 is `2cfde38b23289be5efdd32f4fb9b5a053eb597ae488b45ca402c2aaf7481489f`. The registered `/home/brunner56/AppImages/lens.appimage` was atomically updated after preserving the prior build as `dist/rollback/lens-2026-10-09-before-point-probe.appimage`; its checksum matches the final candidate. The earlier artifact remains at `dist/rollback/lens-2026-10-09-before-wand-crossapp.appimage`. The existing Gear Lever-generated `lens.desktop` launched the packaged window under Xvfb (`Lens · Message wrap`).

The packaged `--check-capture` exits with the explicit screenshot fallback status and zero exposed Discord rows; cross-app point recognition now preflights the same bus and returns no target cleanly when it is unavailable. Cross-app recognition was verified with a synthetic AT-SPI target; actual browser element recognition and live Discord message capture were not verified in this run.

## Background observation while capture is enabled — 2026-10-09

When Discord capture is active, the observer accepts Discord's showing, non-minimized accessibility window while another app is foreground. Pausing capture disallows inactive reads; focus-based selection still works while capture is off. This adds background observation of rows Discord continues to expose, without scrolling, hidden-window traversal, or message-history APIs.

Verification at that stage: an inline Qt offscreen check confirmed inactive reads are denied before capture, allowed during capture and denied again after pause. Existing fake-tree accessibility checks cover inactive windows while retaining the showing/non-iconified guard. Live capture remains unverified: the current session can query the accessibility-bus address over the user D-Bus, but a direct connection to the advertised AT-SPI socket returns `Connection refused`, and Lens reports the bus unavailable.

## Cross-app handoff continuation — 2026-10-09

The public instructions now call the resting affordance a wand handle, matching the native and prototype rendering. A headless Qt interaction smoke also sent window-deactivation and mouse-ungrab events during a moved drag, then simulated a recognized browser button and release. The recognized control's options opened while both the visible and persisted Discord selection remained unchanged. This uses a synthetic target; it does not establish live browser recognition.

The complete Qt offscreen suite passed (95 tests), the prototype Node selection/journal checks passed, and the registered AppImage and NVMe self-test copy matched at SHA-256 `a64b52e487fc4546c6c0f2e2bf681818e3ac6fae030d59183bf1d23609ad3072`; the AppImage `--self-test` passed. The Gear Lever desktop entry still targets the registered AppImage. A prior Xvfb launch through that generated entry displayed the byte-identical NVMe copy because direct reads from the MyBook-backed AppImages path stalled. This is not a live Plasma/Discord capture proof.

## Accessible row details and export schema — 2026-10-09

Discord rows now retain the visible accessible role, name, description and text of supported child controls when exposed, including links, images and reaction controls. Details are bounded to 128 items and 64 KiB per message; overflow is exposed through a `truncated` flag. The collector does not read control values or invoke controls. Details are stored by observation version in a companion SQLite table, leaving the established observations table unchanged. Full workspace exports now use schema 3; schema 1 and 2 archives and existing 9-column SQLite journals remain readable. Selected JSON advances to schema 2 only when row details are present; CSV adds `accessible_details` only when needed. TXT and HTML remain text-only views.

Inline offscreen verification exercised a synthetic accessibility row containing body, author, timestamp, reaction, image and link nodes; passed details through the parser, DesktopLens observation queue, pinned selected record, JSON/CSV export and schema-3 archive restore; opened a legacy SQLite journal without changing its observation columns; and imported schema-1 and schema-2 archives. All assertions passed. This verifies the parser/storage/export path with synthetic nodes, not the shape of live Discord's row children. Live access remains unavailable because the session's advertised AT-SPI socket refuses connections.

## Integrated wand release verification — 2026-10-09

The rebuilt KDE AppImage is installed at `/home/brunner56/AppImages/lens.appimage`, the path registered by Gear Lever. The prior installed build is retained at `/home/brunner56/.cache/lens-before-accessible-details-20261009.appimage`. The new artifact's SHA-256 is `0a3d8bfe14726fa8a7fce296ce3feeec8a72824410d21087fdb9e4b4f151c4b8` and its bundled `--self-test` passes. Launching the registered Gear Lever desktop entry under Xvfb opened `Lens · Message wrap`.

An inline Xvfb interaction check dragged a selected message edge to a synthetic recognized browser control, then dropped it. The control actions opened while the message remained selected in both the overlay state and journal. This proves the handoff and selection-preservation path for a synthetic AT-SPI result; actual browser recognition and live Discord capture remain unverified because the advertised AT-SPI socket refuses connections. Source syntax compilation and `git diff --check` pass. No pytest suite was run in this inline-only verification pass.

## Pinned-wrap continuity during foreign-app probes — 2026-10-09

When an edge drag leaves recognized message rows, Lens now paints every committed selected run as a pinned border while the wand probes the other app. This keeps the original message visibly wrapped during the handoff, including when the gesture began on a selection edge. The prototype and native overlay continue to share the same appearance contract.

An inline Xvfb render-and-drop check found 1,748 high-alpha pixels around the previously selected message during a synthetic browser-control probe; dropping opened the target actions and preserved the message selection in the journal. A fresh AppImage was built at `/home/brunner56/.cache/lens-kde-wand-selection-pin-20261009.appimage`, reports `Lens 0.1.0`, and passes `--self-test`. It was copied to Gear Lever's registered target `/home/brunner56/AppImages/lens.appimage`; both matched at SHA-256 `aa7e95f9f7639d963b35d24e893cf1254d2dd105ba41b8d0bc6f91ae32e5024e`. The prior installed image is preserved at `/home/brunner56/.cache/lens-before-selection-pin-20261009.appimage` (SHA-256 `0a3d8bfe14726fa8a7fce296ce3feeec8a72824410d21087fdb9e4b4f151c4b8`).

The headless Gear Lever entry successfully opened the prior build earlier in this run. Reopening the newly installed binary was attempted after replacement, but local NVMe I/O stalled a hash read in uninterruptible `D` state and the latest window launch could not be confirmed. The bundled self-test and synthetic headless interaction both pass; actual Discord and browser accessibility recognition remain unverified while the AT-SPI socket refuses connections.

Follow-up launch receipt: the registered `lens.desktop` entry was temporarily redirected to the NVMe candidate whose SHA-256 matched the installed target at replacement time. `gio launch` opened `Lens · Message wrap` under Xvfb. The desktop entry was restored and compared byte-for-byte afterward. The registered `/home/brunner56/AppImages/lens.appimage` resolves to the MyBook-backed path, so this avoids the stalled external read while exercising the identical packaged binary through Gear Lever's generated launch entry. A non-fatal `libpng error: Read Error` appeared during startup; the Lens window still opened. This verifies packaged window startup and Gear Lever-entry integration, not live Discord capture.

## Application adapter boundary — 2026-10-09

AT-SPI traversal now uses a small `MessageAdapter` protocol and `MessageIdentity` value. The registered Discord adapter retains the current exposed row/field IDs. Each emitted row carries adapter-defined source and identity labels into the existing DesktopLens journal path, and the isolated worker accepts an adapter key for lookup. This separates app-specific accessible semantics from shared bounds, limits, child metadata and incomplete-read behavior without inventing IDs for other apps.

An inline Xvfb smoke registered a synthetic Matrix-shaped adapter, parsed an exposed room/event identity and body/sender, and confirmed that DesktopLens persisted the adapter's source and identity unchanged. This proves the normalization and provenance seam only: it is not a Nheko runtime adapter or live Matrix tree verification. Discord remains the only shipped semantic adapter; live provider reads are still unavailable while the host AT-SPI socket refuses connections.

## AT-SPI recovery and adapter package follow-up — 2026-10-09

The earlier socket-refused diagnosis was rechecked. The user AT-SPI service was active but its advertised `bus_0` socket refused connections. Restarting only `at-spi-dbus-bus.service` restored a successful GIO connection to that socket. This repaired the host accessibility transport; it did not add or alter a message adapter.

Discord was restarted in an isolated Xvfb/X11 session with `--force-renderer-accessibility`, `--disable-gpu` and `--ozone-platform=x11`. Its window became visible, but the Lens `--check-capture` diagnostic reported `Discord is not foreground or has no visible message rows · 0 exposed rows`. The check emitted no message text and created no observations. This is not live-message capture proof; the account/session state and accessible tree contents remain unverified.

The adapter-registry AppImage (`caa94eb85e31b746c61e6ef5a005732093116e555154ab7777fd0d332a57efc4`) passes `--self-test` and opens under Xvfb from the NVMe cache. It was atomically installed at the path already registered by Gear Lever, with the exact prior target preserved as `/run/media/brunner56/MyBook/ssd_offload/home/brunner56/AppImages/.lens.appimage.before-adapter-20261009`. The registered file hash matches the candidate. Under the current MyBook I/O load, its installed-path self-test hit the bundled 20-second timeout, and the registered desktop `Exec` did not produce a detectable window during a bounded Xvfb launch. Therefore this install is hash-verified but its installed-path/Gear Lever runtime launch is not verified. The desktop entry itself remains unchanged.

Correction from a controlled rerun: the earlier no-window launch checks had removed Plasma's `WAYLAND_DISPLAY`, changing the Qt platform-selection path. With the session environment retained and Xvfb supplying the X11 `DISPLAY`, both the NVMe candidate and the installed MyBook target opened `Lens · Message wrap` at 640×480. The test used `DESKTOPINTEGRATION=1`, matching the registered entry's launch environment. Thus the installed executable and generated-entry `Exec` are verified to open headlessly. Invoking the entry with `gtk-launch` in a private D-Bus session did start the mounted AppImage process, but did not yield a detectable Xvfb window; no claim is made about Gear Lever's graphical Launch action. The installed-path `--self-test` timeout is still unresolved; the byte-identical NVMe copy passes.

Final live-tree check: Discord 1.0.161 was relaunched in the Plasma Wayland session with `--force-renderer-accessibility`. Lens `--check-capture` reported `Discord was not found in accessibility · 0 exposed rows`; shortly afterward the Discord process exited. The accessible desktop tree check was performed after that exit, so it does not establish which application roots were exposed while Discord was still running. No message text was printed, observed or stored; live capture remains unverified.

## Wizard wand app-switch handoff — 2026-10-09

The recognized-control badge now names the control, gives the release-for-options cue, and confirms that the pinned message selection stays put. The web prototype now rolls back transient drag preview state on app focus loss while preserving its committed selection. An inline Xvfb smoke using the packaged Qt 6.11.1 runtime simulated window deactivation, recognized a synthetic browser button, and dropped on it: the options callback ran, the selected message and journal selection were unchanged, and the pinned border remained visible. Python and prototype JavaScript syntax checks passed. This is a synthetic handoff check, not live browser or Discord recognition.

Initial packaging checks exposed the host mismatch (PySide 6.11.1 against system Qt 6.11.2) and missing dynamically loaded Qt platform libraries. The build script now accepts explicit Qt plugin/library directories and refuses to package without a platform plugin and its XCB support library. Using the matching Qt 6.11.1 runtime from the existing AppImage, the final candidate passes `--self-test`, opens `Lens · Message wrap` under Xvfb, and launches through `gtk-launch lens` in a private D-Bus/Xvfb session. Its SHA-256 is `9f9c4a5a85e8b0ec991b0b9d0e3840a00205ea93c22dd3670bef0d6785b8b506`.

That candidate now occupies Gear Lever's existing registered AppImage path; the previous image is preserved at `/run/media/brunner56/MyBook/ssd_offload/home/brunner56/AppImages/.lens.appimage.before-wand-switch-20261009`. The installed image passes the offscreen self-test and its registered desktop entry opens the expected window headlessly. The synthetic handoff check does not establish live browser or Discord recognition. No test suite or test source file was created or run.

A headless Firefox page with a named button was also attempted as a real browser target. The isolated D-Bus session could not activate the AT-SPI registry, and the user's advertised `/run/user/1000/at-spi/bus_0` socket refused connections, so no browser tree was available to Lens. Real Firefox recognition remains unverified; the synthetic AT-SPI button is still the only cross-app point-probe evidence.

An inline headless journal workflow smoke used disposable SQLite files under `/dev/shm`: selecting a message pinned its captured version across an edit; notes and cross-conversation tags survived reopen; TXT, CSV, HTML and JSON selected-message exports retained the pinned version; full archive import/export, standalone notes import/export and a SQLite backup all reopened with the expected data. This validates the local persistence and export path with synthetic fixture records, not live Discord capture.

## Browser point recognition and installed wand build — 2026-10-09

The earlier AT-SPI socket refusal was repaired by restarting `at-spi-dbus-bus.service`. Firefox then appeared on the bus but exposed only an empty frame in the headless fixture, so it could not provide a point target. A controlled Chromium window was launched explicitly on Xvfb's X11 display with renderer accessibility enabled and the inherited Wayland display removed. Lens's packaged capture worker recognized the fixture's accessible button as `button / Packaged Lens fixture` at screen bounds `[18, 105, 123, 21]`; it did not invoke the button. This confirms packaged cross-app point recognition for an accessible browser control. It does not establish recognition on arbitrary websites or live Discord message capture.

The point traversal now skips null or vanished AT-SPI children instead of abandoning the complete scan. That case was observed while Chromium built its accessible tree; the failure had previously reduced the handoff probe to `None` even when the target was exposed. Headless packaged-worker verification passed after the fix.

The refreshed AppImage was built at `/home/brunner56/.cache/lens-null-child-fix-20261009.appimage`, passed `--self-test`, and was installed at `/home/brunner56/AppImages/lens.appimage`, the path used by Gear Lever's registered desktop entry. Candidate SHA-256: `ab25cd9cedb566214ef8ef3e9474d56140d0d7553b55e7c62f33d7d03a65c8ab`. The prior installed artifact is preserved at `/run/media/brunner56/MyBook/ssd_offload/home/brunner56/AppImages/.lens.appimage.before-null-childfix-20261009`. The installed image's self-test passed, and `gtk-launch lens` opened `Lens · Message wrap` under Xvfb through the registered entry. No full source test suite or test file was run or created for this follow-up.

## Discord Xvfb capture recheck — 2026-10-09

The host had no Discord process at the start of this check. Using the user's prior authorization to restart it for capture verification, Discord 1.0.161 was started on an isolated Xvfb X11 display with `--force-renderer-accessibility`; its X11 window was found and focused. The installed Lens diagnostic reported `Discord is not foreground or has no visible message rows · 0 exposed rows`. No message text was emitted or saved, and the isolated Discord process group was stopped after the check. This confirms the current headless launch did not expose message rows; it does not verify a signed-in conversation or live message capture.

## Persisted OCR source crops — 2026-10-09

Saving reviewed OCR rows to Notes & tags now stores the exact user-selected source crop as a PNG in the private SQLite journal, alongside the existing `screenshot-ocr` source and `screenshot-crop-row` identity. The note editor can reopen that image. Full archive schema 4 and Notes JSON schema v2 include the image, dimensions, SHA-256 and original OCR observation time; older archive and Notes schemas remain importable. SQLite backups carry the image BLOB. The explicit save action names the crop, and README explains that selected regions can include surrounding content and the local journal is unencrypted. Images above 64 MiB or 100 megapixels are rejected.

The application's inline `--self-test` exercised the actual save-selected-crop UI action, reopened the source image, and round-tripped the crop through full archives and Notes JSON while checking that the original observation time survived. It passed from source and the installed AppImage. The registered Gear Lever desktop entry opened `Lens · Message wrap` under Xvfb. The installed AppImage SHA-256 is `7ede7eaee28ab16e9f1d9b45cfc1cbee08f1cb1757322cfcda64522be912c7f8`; the previous installed image is preserved at `/run/media/brunner56/MyBook/ssd_offload/home/brunner56/AppImages/.lens.appimage.before-capture-evidence-final-20261009`. No standalone test files or test suites were created or run.

## Automatic local observation — 2026-10-09

Fresh Lens profiles now start Discord accessibility backup automatically. A previously saved pause remains respected across launches; the wand and tray action switches between **Pause capture** and **Start Discord capture + backup**, and the tray tooltip reports the state. Only showing, non-minimized rows exposed by Discord's OS accessibility tree are eligible. Edits are preserved when observed; messages outside the tree, while Lens is closed or paused, or that change and disappear between polls are unrecoverable. This is explicitly a best-effort local history, not a complete server-side backup.

An inline Xvfb Qt controller check proved that first-run construction starts capture and persists `captureEnabled=true`, pause stops the source and persists `false`, and a new controller leaves capture paused. The rebuilt candidate `/home/brunner56/.cache/lens-autobackup-20261009.appimage` passed `--self-test`; the installed AppImage passed the same check. The generated `lens.desktop` entry launched `Lens · Message wrap` under Xvfb and wrote `captureEnabled=true` in an isolated fresh profile. Installed SHA-256: `9e8b425cc4a5c89de8a6fd6d2db85fbdd7eaa857a4b7533cdac9818d4c01508c`. Previous installed image is preserved at `/home/brunner56/.cache/lens-before-autobackup-20261009.appimage`. No live Discord rows were exposed in this Xvfb session, so this verifies startup and preference behavior, not message capture.

## Capture coverage ledger — 2026-10-09

Every active Discord capture now has a local session record for start/end time, last accessibility check, last view with visible message rows, tree completeness, visible-row count, source and scope, and status. Status changes are checkpointed immediately and steady state at most every 15 seconds to avoid writing on every 750 ms poll. Normal pause/exit is recorded; a session left open by a crash or forced exit is marked interrupted on the next launch. Local history shows the latest checkpoint. Full workspace archives now include up to 500 session records (schema 5 without OCR crops, schema 6 with them); existing schema 1–4 archives remain importable. SQLite backups include the same ledger. It stores coverage metadata only, not message content.

Inline SQLite checks verified unavailable/partial state, schema 5 restore, schema 6 restore together with an OCR crop, interruption detection, and SQLite backup. A headless Qt check verified that the history status reflects an incomplete tree and changes to paused. The rebuilt `/home/brunner56/.cache/lens-capture-ledger-20261009.appimage` and installed AppImage both pass `--self-test`. The registered `lens.desktop` entry opened `Lens · Message wrap` under Xvfb; its isolated fresh profile recorded capture enabled and created a session row. Installed SHA-256: `3a73a90087fd1a791f0799912efee669038aca99bbf5ecaaf9b08e0dc50b731c`. Previous installed image is preserved at `/home/brunner56/.cache/lens-before-capture-ledger-20261009.appimage`. No live Discord messages were exposed during this packaged check. Verification used inline commands only; no test files or suites were created or run.

## Wand finish and edge-to-app handoff — 2026-10-09

The shared native/prototype wand now uses a slim tapered wood-colored shaft, a warm metal tip and one quiet glint. When a drag reaches a named accessible control, the target receives the same brief catch pulse in the prototype and native overlay. Dragging a selection edge beyond the prototype conversation now preserves the committed run while probing the other app instead of stretching the range to the last mounted message; release opens only the recognized control's available actions.

Headless Xvfb Qt verification simulated window deactivation, recognition and release on a foreign button and confirmed that the selected message remained pinned in both the overlay and SQLite journal. Headless Chromium verified the prototype handoff from both the wand body and the top selection edge, including the catch class, options dialog and unchanged selected message. The AppImage at `/home/brunner56/.cache/lens-kde-wand-polish-20261009.appimage` reports Lens 0.1.0 and passes `--self-test`; SHA-256 `62e05facc2c102c3c6ebe0cfa5c8956bb76f0fa7af231b011b7b08282422289c`. That build now occupies the Gear Lever-registered path `/home/brunner56/AppImages/lens.appimage` with the same checksum; the previous image is preserved at `/home/brunner56/.cache/lens-before-wand-polish-20261009.appimage`. The installed image's self-test passes. A visible application window was not confirmed through the registered desktop entry in bare Xvfb, which has no window manager. No live Discord capture is implied by the synthetic handoff check.

## Live Discord identity recheck — 2026-10-09

The installed Discord client was opened with renderer accessibility enabled in an isolated Xvfb display and its existing profile. Raw host AT-SPI traversal completed over one Discord root and 695 nodes, but found zero `chat-messages-*`, `message-content-*`, author or timestamp IDs. Lens's source reader with a 15-second bound completed and reported no visible message rows; the packaged default diagnostic returned a truncated read and zero rows. The Bitwarden CLI reported `locked`, so no saved login was retrieved. No message text was printed or written to Lens's journal, and the isolated Discord process was stopped afterward.

This does not establish capture behavior for a signed-in, foreground DM conversation. The default three-second scan budget also truncates this 695-node client tree, so scan-budget tuning should be evaluated separately from identity availability.

## Adaptive accessibility reads and rebuilt release — 2026-10-09

Accessibility polling now starts with a three-second scan budget, doubles to six and twelve seconds only after a traversal is explicitly truncated, and resets after a complete read. The one-shot `--check-capture` diagnostic uses the twelve-second ceiling. Node limits, showing-window checks, exact-ID requirements and incomplete-read semantics are unchanged; a longer scan does not infer identities or claim rows the provider did not expose. An inline `AccessibilityCapture` check verified the 3→6→12 ceiling and reset, and a capture-worker CLI check verified normal, capped and malformed timeout values.

The AppImage builder now stages only the runtime Qt plugin families and the XCB support library, avoiding a broad system Qt copy that had expanded a candidate to 298 MB and collided with PyInstaller's existing library. The lean package is 125,676,024 bytes and passes `--version` plus the offscreen `--self-test`. The desktop launcher opened the packaged `Lens · Message wrap` window under Xvfb from both its installed `Exec` command and an isolated copy of the Gear Lever-generated entry pointing to the hash-identical NVMe candidate. The registered target hash is `da2cb8a6fe54c217452adb27e78c14453297bcd98f73b7b750fbd2c3df5fe0a2`; its previous exact image remains available at `/home/brunner56/.cache/lens-kde-wand-polish-20261009.appimage` (`62e05facc2c102c3c6ebe0cfa5c8956bb76f0fa7af231b011b7b08282422289c`). `gtk-launch` against the MyBook-backed installed target still did not yield a visible window during the bounded check; the NVMe candidate entry did. The installed-path GTK launch therefore remains unverified independently of the successful direct `Exec` launch.

The packaged 12-second diagnostic returned `Discord was not found in accessibility · 0 exposed rows` (exit 1) in the current session. No message content was printed or journaled. This reports unavailable identity access, not an empty conversation and not live Discord capture. Journal backup replacement now fsyncs its parent directory on POSIX; syntax and whitespace validation pass, but that durability path has not yet had a power-loss or filesystem-specific runtime test.

## Local-history erasure and resilient selection export

Local history now has a confirmed erase action. It pauses capture, drops queued observations, atomically removes observations and revisions, accessible details, annotations and tags, both selection stores, capture-session records and saved OCR crops, then refreshes the history and notes views. A capture callback already in flight is ignored until the user explicitly starts capture again. The UI warns that erased data cannot be recovered and recommends exporting or backing up first. An inline in-memory SQLite check confirmed all tables clear together and that an injected delete failure rolls the transaction back. An offscreen UI check confirmed cancel preserves content, confirmation clears it and pauses, late callbacks do not repopulate history, and a database failure leaves content intact. Selected-message copy/export now reports journal read or serialization failures in the overlay without changing clipboard contents or opening a save dialog.

Verification was inline and headless: the Lens self-test passed, `git diff --check` passed, and a QtPy source scan found no direct binding imports. The rebuilt PySide6 AppImage passes `--version` and `--self-test`; it is installed at the Gear Lever-registered `lens.desktop` target. The installed and candidate hashes match: `5d2cf930b55298ad6df61b7f1316fc7493f34a6afe70939468092a5c133d49f5` (128,457,208 bytes). An isolated Xvfb launch through `gtk-launch lens` displayed `Lens · Message wrap` at 640×480. The prior installed image is retained at `/home/brunner56/.cache/lens-before-erase-history-20261009.appimage` with SHA-256 `21adb35698dcd1b5981fa4d07960d58022e34a854e0c4174568614b505a40437`. The latest installed capture diagnostic could not reach the host AT-SPI bus, so live Discord message rows remain unverified.

## QtPy and local extension foundation — 2026-10-09

Application and test imports now use QtPy. Source verification passed with PySide6, PyQt6 and PyQt5: the app's inline `--self-test`, version launcher, and offscreen action-catalog/menu/settings smoke all passed for each binding. The QtPy import boundary is tested across the three bindings; AppImage packaging remains intentionally pinned to the PySide6 backend.

The native action menu now reads a shared action catalog, supports user hiding and ordering, and offers Lens-window shortcut remapping with collision and reserved-navigation checks. Local extension packages are bounded, versioned JSON manifests discovered from the Lens data directory. They can declare app/platform compatibility (omissions default to `unknown`) and contribute actions composed only from a Lens-owned allowlist. Invalid packages are isolated and reported; duplicate shortcuts are disabled. Multi-step workflows require explicit confirmation. No package code is loaded, and there is no public package directory, automatic updater, signer review or executable extension host yet. See [EXTENSIONS.md](EXTENSIONS.md).

Mature ecosystem research informed API-version checks, lazy declarative contributions, incremental permissions, compatibility evidence, and ongoing package review: [VS Code extension host](https://code.visualstudio.com/api/advanced-topics/extension-host), [VS Code extension manifests](https://code.visualstudio.com/api/references/extension-manifest), [Chrome permissions](https://developer.chrome.com/docs/extensions/develop/concepts/declare-permissions), and [Firefox signing and review](https://extensionworkshop.com/documentation/publish/signing-and-distribution-overview/).

The final PySide6 AppImage passes `--version` and `--self-test`. It is installed at the existing Gear Lever desktop-entry target; the packaged and installed SHA-256 values match: `21adb35698dcd1b5981fa4d07960d58022e34a854e0c4174568614b505a40437`. The prior installed image is retained at `/home/brunner56/.cache/lens-before-shortcut-conflict-fix-20261009.appimage` (`94d29c822363d7dcdc21fea73c7186db4de0310f8ccd53f224492fa46bcf7077`). An isolated Xvfb launch via `gtk-launch lens` displayed `Lens · Message wrap` at 640×480. A second isolated run loaded a synthetic local manifest, opened the wand menu, and Tesseract recognized the contributed action and settings entry. This turn did not verify live Discord rows or install a public extension distribution service.

## Installed-path runtime follow-up — 2026-10-09

The NVMe candidate and registered MyBook target reported the same SHA-256. A fresh offscreen `--self-test` invocation through the installed target did not return within 35 seconds (timeout exit 124), while the NVMe candidate's self-test passes. Together with the visible direct-`Exec` headless launch and the stalled `gtk-launch` read, this keeps the artifact contents verified but the MyBook-backed installed-path runtime unverified and intermittently unavailable on this host.

## Wizard wand cross-app selection preservation — 2026-10-09

The wand mark is now a slim tapered shaft with a brass tip and one restrained glint in both the KDE painter and browser prototype. When the pointer leaves exposed message rows during a drag, Lens restores the exact pre-drag message IDs, anchor, focus and keyboard-focus state immediately, then continues its OS accessibility point probe over the other application. Dropping on a recognized control opens the available metadata-copy actions without activating that control.

An inline offscreen Qt interaction check covered message preview, leaving the rows, successful foreign-control recognition and drop; the prior selection and saved journal state remained unchanged. The software painter rendered the wand. Headless Chromium rendered the prototype. The new AppImage passes `--version` and `--self-test`, opened its Lens window under Xvfb, and the Gear Lever-registered `lens.desktop` entry opened the installed image under Xvfb with an isolated temporary profile. Candidate and installed SHA-256: `616b57f43984e8b3fc75ffed516135de4aa2ba438b98ba2a5950185d861c4b9e` (125,676,024 bytes). The previous registered image is retained at `/home/brunner56/.cache/lens-adaptive-read-budget-lean-20261009.appimage` with SHA-256 `da2cb8a6fe54c217452adb27e78c14453297bcd98f73b7b750fbd2c3df5fe0a2`. These synthetic and packaged checks do not establish live Discord message capture or recognition of controls that an application does not expose through AT-SPI. No project test files or test suite were run.

## Cross-app handoff rebuild and verification — 2026-10-09

The bounded point reader prioritizes active AT-SPI windows and skips provider failures from unrelated windows. In an Xvfb session with an isolated AT-SPI bus and Chromium profile, an inline point probe returned the synthetic control's role, accessible name, description and screen bounds. A separate inline Qt interaction check selected one fixture message, recognized a foreign browser control, dropped the wand, and confirmed both the selected message ID and the journal's saved selection were unchanged while the control action menu received that target.

The AppImage was rebuilt, installed at the existing Gear Lever target, and verified with `--version` and `--self-test`; the build and installed hashes both equal `4e259b83f7e285d44d0fcb50f03078e68ecdd230759b32dc3e298fbdf115b981`. The prior image is preserved at `/home/brunner56/.cache/lens-wizard-crossapp-before-20261009-reader-fix.appimage` (125,676,024 bytes). Under Xvfb, `gtk-launch lens` started the installed AppImage process from the registered desktop entry; the check confirmed process launch but did not detect a titled window. The direct installed AppImage also remained running for the bounded headless UI smoke. No live Discord rows, live browser controls, KDE Wayland pointer handoff or other-client adapter were verified. No project test files or test suite were run.

## Selected exports with private annotation provenance

Selected-message export now has explicit JSON choices for private annotations and, separately, saved screenshot crops. The notes option carries notes, analysis, current focus, parked thoughts and tags for only selected message identities, along with their observed revisions. If a note is based on an older version than the selected one, the archive carries that version as a separate annotation basis dependency instead of presenting it as a selected message. The crop option adds the exact saved crop bytes and integrity metadata; its UI label and tooltip disclose that surrounding, unselected material may be present. Existing TXT, HTML, CSV and plain JSON exports remain free of notes and crop images. Import accepts the versioned schema 7 bundle and validates selected identities, revision/basis relationships and crop integrity before transactionally adding data.

Qt imports remain through `qtpy` throughout application modules. Binding-specific PySide6 references are limited to the AppImage build, whose bundled backend is deliberately PySide6; source builds still declare PySide6, PyQt6 and PyQt5 as optional QtPy backends. A Qt offscreen, in-memory SQLite check verified both visible private-data export choices, default export privacy, notes/revisions/older evidence-basis round-trip, exact crop bytes, and rejection plus transaction rollback for malformed dependencies and crop checksums. The application self-test and `git diff --check` passed; no test files or suites were created.

The rebuilt `/home/brunner56/.cache/lens-private-export-20261010.appimage` reports Lens 0.1.0 and passes its packaged self-test. SHA-256 `9a17bfdf81dc6e0272d5c34517b44f261de326cd19907a00ea951a2077ff617d` (128,465,400 bytes). It now occupies the Gear Lever-registered `/home/brunner56/AppImages/lens.appimage` path with a matching checksum. The exact previous image is preserved at `/home/brunner56/.cache/lens-before-private-export-20261010.appimage` (SHA-256 `5d2cf930b55298ad6df61b7f1316fc7493f34a6afe70939468092a5c133d49f5`). Launching the registered `lens.desktop` entry under Xvfb opened `Lens · Message wrap` at 640×480; a nonfatal libpng read warning appeared during desktop startup. This verifies packaged startup and the local entry, not live Discord capture.

## Non-activating selection arming — 2026-10-10

Starting selection from the tray or menu now arms Lens without calling `activateWindow()` or assigning keyboard focus. The selection-mode status remains visible, and the normal pointer interaction path can assign focus when the user actually works with the overlay. An inline Qt probe confirmed that arming leaves a synthetic active target window active; the bare Xvfb input check had no window manager, so compositor-level pointer focus behavior remains unverified.

The refreshed AppImage passed `--version` and its packaged `--self-test`; its SHA-256 is `f97ecff89a0f93fa92665f47dae44e3042c0002a12fa978a9f30edfe204da1b6` (128,465,400 bytes). The Gear Lever-registered path has the identical checksum, and the prior image remains at `/home/brunner56/.cache/lens-before-focus-preserve-20261010.appimage` (`cc96cdabd0bc37ced564f041c701e19723221854a098d8c1620414c964ad9cb9`). Launching the registered desktop entry under Xvfb displayed `Lens · Message wrap` at 640×480. These checks do not establish live Discord capture.

## AT-SPI transport recheck — 2026-10-10

With the approved user-service restart, `at-spi-dbus-bus.service` returned active and `org.a11y.Bus.GetAddress` returned the advertised socket successfully. The running Discord client was found by Lens, but `--check-capture` reported zero exposed visible message rows. No message text was emitted or stored. The transport is reachable again; live Discord message capture is still unverified because this client view does not expose message rows to the adapter.

The bounded tree audit saw one showing but inactive Discord frame and 675 accessible nodes. It found no Discord message-row/content/author/timestamp IDs; the exposed IDs included the `online-tab` view. Lens now distinguishes an inactive window from an active/visible window that exposes no supported message rows. The inactive-tolerant check reports `No visible Discord message rows are exposed`; the normal active-window read reports `Discord is not foreground`. The audit printed aggregate roles and redacted ID shapes only, not labels or message text.

The updated AppImage passed its packaged self-test and both source and packaged capture diagnostics returned those expected states. An inline accessibility-shaped fixture also confirmed a state-unknown frame reports missing message rows without asserting window visibility. The final AppImage SHA-256 is `0e55d06efd0809abc8c8afefb809f53f944ddae3ffa85aec3437ac2bbc1bffce` (128,465,400 bytes), matching the Gear Lever-registered `/home/brunner56/AppImages/lens.appimage`. The previous installed artifact is preserved at `/home/brunner56/.cache/lens-before-discord-status-fixture-20261010.appimage` (`545efc713a1cb1284d63ce00fe744c5ff8091c7041523a4c9807594aa91f564b`). Launching the registered entry under Xvfb displayed `Lens · Message wrap` at 640×480.

A later restart was needed because the AT-SPI socket again refused connections while systemd reported its service active. Restarting the bus restored socket connections. The prior Discord process did not exit on SIGTERM; systemd timed out, and the user-approved restart was completed by terminating that service group. The replacement process was visible to Lens during one immediate zero-row check, but exited about 36 seconds after launch and was absent from a later tree check. This transient run is not live-message capture proof; the stable capture target remains unresolved.

An isolated Xvfb/X11 run with `--force-renderer-accessibility --disable-gpu --ozone-platform=x11` reached a fully loaded, active Discord accessibility frame after about 33 seconds. The bounded traversal visited 424 nodes and found no known chat-row, message-content, author or timestamp identifiers. Lens's loaded-state `--check-capture` likewise reported zero exposed rows while the process remained alive. The probe printed no labels or message contents; a message-conversation view is still needed to verify the adapter against live rows.

A later isolated launch using the same flags remained at a two-node accessibility root and exposed no navigation controls when inspected. Lens reported `Discord has no visible window`; no input was sent. This confirms headless startup is intermittent, so UI navigation and any resulting capture check must wait for the populated accessibility tree rather than treating the splash surface as the application view.

## Headless native-client recheck — 2026-10-10

Discord 1.0.161 remained running for the bounded startup interval in Xvfb with
a fresh profile, software rendering, and `--ozone-platform=x11`. The isolated
session could not provide a stable Discord root on its private AT-SPI bus; its
user-systemd-backed registry activation was unavailable, so Lens returned no
message rows. The profile was unauthenticated. This verifies only native-client
startup in a headless display, not signed-in navigation, message recognition,
or export. No input was sent to Discord.

One initial wrapper invocation used the host's default Discord configuration
before the profile paths were isolated and exited through the client's
single-instance behavior. It is excluded from headless acceptance evidence.
Subsequent attempts used a temporary profile, cleared the inherited Wayland
display, and forced X11; no temporary client process remains.

For a stronger isolated check, Discord was then launched on Xvfb/X11 with the
normal user AT-SPI service and a fresh profile. Both the desktop client and the
headless client appeared as separate Discord roots. Lens's new optional
`--check-capture --pid PID` selector targeted the headless process while it was
alive and returned `No visible Discord message rows are exposed` (zero rows,
expected no-capture exit status 1). The tree had 29 nodes, 22 showing, and no
`chat-messages-*` row IDs. This proves process targeting and a complete empty
scan of the signed-out surface; message capture and export still require a
signed-in conversation that exposes those rows. No text was read or stored.

Extension discovery now bounds manifest reads to 256 KiB, package enumeration
to 256 entries per startup scan, and active contributed actions to 512. Inline
in-memory checks verified the manifest read cap, oversized-manifest rejection,
257-entry scan boundary, and catalog action limit without creating test files.

## Source-refresh AppImage candidate — 2026-10-10

Built the current worktree to the NVMe cache without clearing its existing
`build/appimage` output. Candidate:
`/home/brunner56/.cache/lens-current-20261010.appimage`, 128,465,400 bytes,
SHA-256 `e5ab1b464aaf4598d1418648fc200585113a83381baee13b3f984efb3db882fb`.
Its `--version` and `--help` commands passed, and the app opened visibly at
1280×800 in an isolated Xvfb session with a temporary profile.

Flatpak's Gear Lever CLI timed out during a bounded `--help` launch (exit 124),
and the existing registered image resolves to MyBook, where its bounded
checksum read timed out. To verify the launch path without replacing that
unreadable image, the Gear Lever-managed `lens.desktop` entry was temporarily
pointed at the NVMe candidate and launched with `gtk-launch` under Xvfb. It
opened at 1280×800; the original desktop entry was restored and compared
byte-for-byte with its backup. This verifies launch through the registered
entry, not a persistent Gear Lever integration of the candidate.

The packaged `--check-capture --pid PID` was also run while a fresh native
Discord process remained alive in Xvfb on the normal AT-SPI bus. It returned
`No visible Discord message rows are exposed` (zero rows, expected exit 1),
showing the packaged process selector reached the isolated signed-out client.
This does not verify signed-in message capture. No user input or message text
was read.

## Native-client headless retest — 2026-10-10

Repeated the packaged capture check against the installed Discord desktop
binary, without opening the web client or touching the user's running session.
The headless client was launched in Xvfb with isolated temporary `HOME`, XDG
config, and cache roots; Lens targeted its exact PID while it remained alive.
The signed-out client exposed zero message rows, as expected. The first
attempt with only a temporary `--user-data-dir` exited through Discord's
single-instance handling, so it was discarded; the stricter XDG isolation was
required. This remains process-targeting evidence only, not signed-in capture
or export evidence.

The native wrap now distinguishes selected messages currently visible from
selected messages that have left the exposed viewport. Status and accessible
descriptions report retained offscreen selections, and the same stable IDs
are wrapped again when they reappear. An inline Qt check removed a selected
target from the viewport and restored it, confirming selection retention and
wrap restoration without creating test files.

Extension actions now show publisher-declared app and platform compatibility
in both the action menu and **Actions and shortcuts**. Unknown declarations
are labeled **Compatibility unverified**; two compatible declarations read
**Declared compatible · unverified**. Tooltips expose each declaration and
state that Lens has not independently verified it. An inline Qt check passed
for unknown, declared-compatible, and filtered incompatible combinations.

## Offscreen-selection and extension-status AppImage — 2026-10-10

Built `/home/brunner56/.cache/lens-appimage-compat-20261010.appimage` in a
new NVMe-cache build directory, leaving the worktree's existing build output
intact. `--version` and the packaged `--self-test` passed. The exact Lens main
window opened at 1280×800 in Xvfb. SHA-256:
`d7207bbc9d83f5e1912f02615b45ddd148815eda28a4a57599e430ebc30d7b91`.
The launch used a temporary XDG copy of the Gear Lever-generated `lens.desktop`
entry redirected to this candidate. The exact previous Gear Lever-registered
image was copied to `/home/brunner56/.cache/lens-before-compat-20261010.appimage`
and verified against SHA-256
`0e55d06efd0809abc8c8afefb809f53f944ddae3ffa85aec3437ac2bbc1bffce`. The new
candidate's staged copy matched the SHA-256 above and atomically replaced
`/home/brunner56/AppImages/lens.appimage`. Launching through an isolated copy
of the unchanged desktop entry at that MyBook-backed path timed out after 75
seconds without a main window; the MyBook read path remains unreliable. The
NVMe candidate itself did open through the temporary launcher copy.

## Capture-coverage recovery — 2026-10-10

If Lens cannot create a coverage session or save a coverage checkpoint, it
continues observing exposed messages while visibly and accessibly identifying
the incomplete coverage interval. It retries every 15 seconds. Once the journal
is writable again, Lens starts or resumes a coverage session and records an
explicit checkpoint that the earlier interval may be incomplete. Message
history and coverage history remain separate: this recovery does not claim that
messages missed during an outage were observed. An inline Qt fault-injection
smoke passed for both a failed session start and an expired session: capture
kept running, accessible status identified the gap, and recovery stored the gap
checkpoint.

The rebuilt candidate is `/home/brunner56/.cache/lens-coverage-retry-20261010.appimage`
(SHA-256 `19bd0de3b30750dc7b8e9b955300585cc53dcb8ba06ccf2e2eff65e865641071`).
`--version` and the bundled `--self-test` passed. Its main window was detected
under Xvfb via a temporary copy of Gear Lever's generated desktop entry pointed
at this candidate; the persistent Gear Lever registration was left unchanged.
The exact candidate also targeted an isolated signed-out native Discord
instance in Xvfb. Lens reported `Discord accessibility read was truncated;
retrying · 0 exposed rows`. This is a zero-row result for that signed-out
instance, not evidence of signed-in conversation capture. No message text was
read or retained by the diagnostic, and the temporary profile was removed.

## Crash-recoverable observation queue — 2026-10-10

Captured message rows are now committed to a separate private SQLite spool
before Lens attempts the main journal write. Both the app-data directory and
spool database are forced to owner-only permissions. The queue is bounded to
10,000 rows and 64 MiB; if a whole visible batch cannot fit or the spool cannot
be read or written, Lens pauses capture and displays a specific degraded/full
warning. It does not claim the unqueued latest snapshot was retained. Journal
write failures leave already-spooled observations available for retry at the
next launch or when capture resumes. Rows are acknowledged individually only
after `Journal.observe` succeeds. A crash after the journal commit but before
queue acknowledgement replays the row; identical current state is coalesced by
the existing journal behavior, while changed values remain separate revisions.

Erase-all uses a SQLite attached-database transaction to delete both the
existing journal tables and spool rows together. It adds no journal tables or
schema fields; if either side fails, the transaction rolls back rather than
discarding queued observations. This relies on SQLite rollback-journal mode for
both files. The queue is unencrypted local data and cannot retain a batch if
the spool itself is unavailable or at capacity. Inline Python fault injection
verified owner-only modes, repeated-snapshot coalescing, A→B→A revision
preservation, a crash after journal commit before queue acknowledgement, queue
capacity rejection, and an injected journal-delete failure that left both the
queued row and existing journal row intact. Retrying the erase then cleared
both. An offscreen Qt smoke forced a journal-write failure after capture,
restarted Lens on the same temporary app-data directory, and verified the
spooled message replayed into the journal. No filesystem test suite was run.

The current generated desktop entry was also launched with `gtk-launch lens`
under Xvfb using isolated XDG roots. It exited successfully after a visible
Lens window was detected, and wrote only an empty isolated journal. The entry
points at the NVMe candidate with SHA-256 beginning `19bd0de3`; the exact
temporary profile was removed afterward. This verifies the registered launcher
path and window startup, not Gear Lever's CLI integration command. The Gear
Lever CLI operation remains blocked, and no signed-in Discord message rows
were exposed in this isolated check.
