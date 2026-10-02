# Native delivery work

Source: current conversation and accepted message-wrap prototype, followed by
the request to complete remaining work using ce-work. Existing September 17
native panel design is superseded by the accepted compact wrap interaction.

Baseline: branch codex/kde-accessibility-widget, HEAD
91d776b9831569136d1ee0ad7597fdae8d9180f3, clean tracked/untracked status; no
remote configured. Engine: native inline/subagents, no external-model route.
Canonical writes use this existing isolated feature worktree. No public PR.

## Work and completion evidence

- Native durable journal and exact-format exports; real disk restart and
  atomic import/backup verification. Worker owns journal.py/test_journal.py.
- Integrate native capture observations, backup controls/history/export and
  selected-message actions. Preserve uncertain identity without false edits.
- Compact wrap interaction and native capture feasibility. Live Discord must
  be verified separately from synthetic or OCR data; no hidden auth/injection.
- Review, local verification, AppImage build, installed artifact verification,
  Gear Lever launch. Report every unmet runtime requirement explicitly.

Initial integration constraint: Discord ran without an exposed AT-SPI app.
After the user explicitly authorized a restart, enabling org.a11y.Status and
restarting Discord with --force-renderer-accessibility exposed stable
chat-messages channel/message IDs. No injection or credential access was used.

Automatic backup defaults off on first use. Capture observes the foreground
Discord conversation, continuing while Lens's selection surface has focus.
No private source data belongs in commits, fixtures, logs, or documentation
screenshots. The live verification used temporary storage and printed counts.

## Verification recorded during implementation

- 50 source tests passed; bundled AppImage self-test passed native AT-SPI
  imports, observation versions, selection unload retention, clipboard, disk
  reopen, Qt and local OCR.
- Physical xdotool input on the KDE/XWayland surface, with QT_OPENGL=software:
  drag to first row, Ctrl+click disjoint row, Shift+click range, correct clipboard
  and persisted selection. This used harmless fixture content.
- Live Discord: seven accessible rows, selected export matched captured text,
  and simulated unload/remount retained selected records. This does not prove
  a full physical scroll through historical messages or capture of unseen edits.
- Three simplify reviewers completed. Removed unused drag state and nested
  ternaries; pending save queue uses deque. Broad database/UI optimization
  proposals require measured scale and must preserve observed-range semantics.
- AppImage builds and passes its expanded self-test; installed artifact and
  Gear Lever acceptance remain pending final review fixes.

## Operational validation

Owner: this implementation run. Observe native capture, selected export and
the installed launch through completion. Backup errors must pause capture and
retain pending data; unexpected private content in logs, wrong source alignment,
lost observed versions or inability to launch are rollback triggers. Preserve
the prior installed AppImage outside the application directory before replacing
it. There is no remote service or production monitoring system in this project.
