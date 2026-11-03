# Accessibility extension starter: frozen-pixel magnification and OCR

## What actually works

`examples/snapshot_extension_host.py` is a standalone, offline **host** using
Lens's real `SnapshotCanvas` and `TesseractOcr`. Open an image, magnify its pixels,
select a crop, run local OCR, review/select the recognized rows, and explicitly
approve passing that text to `examples/extensions/read_selected_text.py` in the
real trusted Python subprocess. Its result is displayed literally as plain text.
This is a real local-image pipeline, not fabricated OCR or enlarged text posing
as a screen magnifier.

The extension itself only extracts the approved text snapshot. Magnification
and OCR belong to the host, because runtime API 0.1 exposes only
`selection.read_text`. **This is not a live screen magnifier, desktop-integrated
extension, screenshot API, OCR API available to Python, or OS sandbox.** It is
an executable starter for the existing public contract and an integration
reference. It does not alter the runtime, SDK, manifest schema or Lens startup.

## Requirements and launch

Use a POSIX system, Python 3.11+, the repository's `qtpy` and a supported Qt
binding (for example its `pyside6` extra), and local Tesseract with English
language data. Use the project's normal setup. From a source checkout:

```sh
PYTHONPATH=src python examples/snapshot_extension_host.py
```

1. Click **Open local image** and select an image you intend to process locally.
   Nothing captures the screen. The file picker is cancellable. Opening an image
   initially selects its entire area; choose a smaller crop before OCR if needed.
2. Choose Fit, 150%, 200% or 300%. This reuses the existing canvas's viewport-
   relative zoom, not a guarantee of physical-screen 1:1 pixel scale.
3. Drag a crop. Arrow keys move it one source pixel, Shift+arrows ten; Escape
   clears it. No crop means OCR is disabled. Magnification doesn't alter the
   original pixels supplied to OCR.
4. Click **Recognize selected pixels locally**. Tesseract processes that crop.
   Missing Tesseract/language data or OCR failure is shown, not replaced by
   invented text. Recognition is asynchronous and crop changes invalidate old
   results. OCR may be wrong: review the rows before selecting any.
5. Select rows (Ctrl/Shift multi-selection) and click **Review and run**.
6. Review the exact Python source, SHA-256, unsandboxed warning and capability.
   Code execution and sharing text have distinct, initially unchecked choices.
   Cancel denies. Approving code but withholding text results in PermissionError.
7. The extension returns only the selected rows, in visual row order. The host
   displays plain text, never HTML or commands. Closing cancels active OCR.

No image is supplied to the extension. No clipboard, journal, network service,
manifest install, global shortcut, screen-recording prompt or saved grant is
used. Tesseract writes a temporary crop via Lens's existing implementation;
its lifecycle and cleanup remain owned by that component. No journal is opened.

## Minimal terminal run

The same extension runs without Qt through the existing CLI:

```sh
PYTHONPATH=src python -m lens.extension_runtime \
  examples/extensions/read_selected_text.py \
  --selection-file examples/extensions/synthetic_selection.txt
```

Review source and type `run unsandboxed Python`, then `share selected text` only
if you approve both. The CLI's output is JSON-escaped. Use the supplied synthetic
file first. The whole chosen input file is offered, not a desktop selection.
There is no automatic approval switch. Tests' synthetic approval callbacks must
never be copied into production host code.

## Public extension contract

```python
def run(context):
    return context.read_selection_text()
```

A trusted extension is one UTF-8 Python file defining `run(context)`, returning
plain text. Use standard-library imports only; the worker runs isolated from
installed packages and does not import the Lens UI. The context has immutable
`capabilities` and `read_selection_text()`. The latter requires the per-run
`selection.read_text` grant. The runtime handles source snapshotting, consent
digest matching, a fresh provider call after approval and result validation.

Limits: source 64 KiB, input 32 KiB, result 16 KiB; default worker wall timeout
5 seconds. The starter preserves Unicode and whitespace, limits its text body
to 15 KiB without splitting a UTF-8 code point, and discloses truncation. It does
not attempt grapheme-cluster segmentation. Empty input is explicitly labeled.
There is no persistent state, file access or networking in this extension.
That describes this source, **not a restriction on arbitrary Python**.

The host snapshots only selected OCR rows before the modal approval. It never
falls back to all rows, the clipboard or history. Runtime status/error is shown
without pretending success. For this small reference host the subprocess call
is synchronous after approval, so the UI can pause for up to the worker deadline.
A production integration should use a host job controller, cancellation and
stale-result guards rather than blocking the UI thread.

## Security and privacy

Trusted Python retains the user's privileges. It can access files, network and
programs outside this cooperative context. The runtime is **not a sandbox**;
cleared environment variables, a temporary working directory and process timeout
do not confine hostile code. Only approve reviewed code you trust, each run.
Consent controls only the data the host supplies. No permission is persisted.

The host snapshots a bounded regular file before decoding (pipes/devices are
rejected), and rejects files above 32 MiB, unknown image dimensions and images above
16 million pixels before decoding. These are practical input limits, not a
security guarantee for image codecs. Local OCR may reveal sensitive content in
the visible UI. Choose inputs and rows deliberately. Closing the host does not
prove all text has been securely erased from process memory.

## Relationship to the SDK and production Lens

The JSON authoring SDK describes built-in Lens actions; it cannot install or
execute this Python file. `lens.snapshot.capture` is an existing declarative
operation that opens the snapshot UI and starts capture. It does not return
pixels or OCR text to packages, and this starter never invokes it. Do not add
invented capability fields or executable entrypoints to the v1 manifest.

Verified source baseline:
`81ba61f7d909ab00de93b1c677cd5234a95f3652` on `codex/trusted-python-runtime` in
`bodencrouch/lens-accessibility-workspace`. Relevant implementation points:

- `src/lens/extension_runtime.py`: API 0.1, sole supported data capability,
  source-bound per-run approval, string-only response.
- `src/lens/widgets.py`: `SnapshotCanvas.set_zoom`, `selected_image`, crop input.
- `src/lens/ocr.py`: `TesseractOcr.recognize` and cancellation/generation signals.
- `src/lens/app.py`: `ReviewWindow` zoom controls and
  `LensController.recognize`/`recognized`, the existing native snapshot flow.

### Smallest production integration still required

Add a host-owned action in Lens's existing snapshot review UI to run a reviewed
Python source against the selected OCR rows. Reuse the existing zoom and OCR
controls; freeze the selected row text, obtain code/data consent, dispatch the
runner off the UI thread, and display its string result literally. Clear or
ignore pending results on crop/image replacement, cancel, close and newer runs.
The offline host demonstrates the data boundary without requiring a new grant.
This patch does **not** install that action into `LensController` or desktop
menus. Native accessibility/screen-reader acceptance remains separate work.

If Python must itself request magnification or OCR, API 0.1 cannot do that.
There is no worker-to-host RPC or typed action result. A separately reviewed,
versioned protocol must define bounded operations, crop/session identity,
request/response sequencing, permission UI, cancellation, stale-session handling
and host validation. Never reinterpret plain-text results as executable actions
or let extensions import private Qt/controller objects to bypass the contract.
Screen capture would also need an explicit user-facing capture flow and live
platform verification. It is intentionally absent here.

## Verification

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=src \
  python -m unittest discover -s tests -p 'test_extension_*.py' -v
QT_QPA_PLATFORM=offscreen PYTHONPATH=src \
  python -m unittest discover -s tests -p 'test_snapshot_extension_host.py' -v
```

The starter tests exercise the real worker, Unicode/bounds, empty text, code
denial and denied data grants. Host tests exercise actual pixel canvas zoom,
input cancellation, stale OCR rejection, empty selection, consent cancellation,
plain-text display and a generated image → actual local Tesseract → selected
rows → trusted worker → result end-to-end flow. GUI tests skip explicitly when
Qt is unavailable; the real OCR test skips only when Tesseract is absent.
Offscreen tests are not manual desktop/screen-reader validation, Windows runtime
support, live capture testing or sandbox certification. See the verification
record for exact tested environment and results.
