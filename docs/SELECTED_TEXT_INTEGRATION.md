# Bundled selected-text action in native snapshot review

This patch integrates the existing trusted Python runtime into the real Lens
snapshot review window. The bundled action is available by default after OCR
rows are selected in supported POSIX source/wheel installations. It does not run
at startup or grant Python access by default. Frozen builds use a separate bundled worker executable and exact reviewable
Python source. The action is disabled if either is missing, and the runtime
rejects execution before consent when the worker is unavailable. There is no
system-Python fallback or GUI relaunch. Existing snapshot OCR and magnification
remain available. See [the runtime guide](TRUSTED_PYTHON_RUNTIME.md) for packaging
checks and limitations.
Existing desktop startup, the default Discord accessibility adapter, capture
settings, journal and JSON-only extension manifests are unchanged.

## Use

Open the existing frozen snapshot review, invoke the existing explicit capture
flow, run local OCR, and select reviewed rows. Choose **Review selected-text
extension…**. Review the exact source, SHA-256 and unsandboxed-code warning.
Code execution and sharing selected OCR text have separate unchecked choices.
Cancel denies execution. Denying the text grant does not give the extension
fallback access to pixels, the clipboard, history or unselected rows.

The shipped `lens_extensions.selected_text` source uses the public API 0.1
`run(context)` / `context.read_selection_text()` contract. It is shipped as
source for the normal exact-source review, not imported or automatically run by
the host. Results are displayed literally as plain text. Magnification, capture
and OCR remain host-owned existing features. Translation is not included.

## Execution and lifecycle

Execution runs in a background Qt job. The runtime snapshots source before
requesting consent on the GUI thread; the same source digest is approved and
executed. Each run freezes only the selected row text. Selection replacement,
crop/image changes, new OCR, new capture, closing the review, clearing and Cancel
invalidate the job and discard its output. Repeated Run clicks cannot start a
second job while one is current. Closing the app requests worker cancellation.

`run_extension` has an additive optional `cancelled` predicate. Cancellation is
checked before supplying text/launching the worker and polled during execution.
Cleanup kills the worker's process group on POSIX. This is best effort, not an
OS sandbox, side-effect rollback, or containment of code escaping that group.
All earlier source, data and output limits and fresh per-run approval remain.
No persistent code or data permission is stored.

## What this does not complete

This is a production **snapshot-to-selected-text runtime integration**, not the
requested general live-screen overlay. The separately reviewed floating overlay
still renders an owned synthetic QWidget and belongs in examples. It must not
replace the installed default or be described as confidential arbitrary-window
capture. No live desktop, compositor, screen-reader, Windows/macOS acceptance or
AppImage installation was performed for this patch. The public declarative SDK
still cannot return pixels/OCR data to arbitrary Python or invent new capability
grants. A reviewed live capture backend and separate platform validation remain
necessary for the complete lightweight overlay experience.
