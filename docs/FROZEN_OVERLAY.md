# Floating Lens on frozen screenshots

The full-screen review addition received source review, quick inline syntax
and image-fit checks, and a direct offscreen PyQt5 run with a synthetic image.
The Qt run exposed and fixed delayed fullscreen sizing before verifying
selection mapping, Escape return, close with a pending callback, and local
Tesseract recognition of "Lens ready". A later authorized Linux cloud-desktop check verified native fullscreen,
OCR, Escape restoration, live changing pixels, and Stop / clear. No new test
file or routine suite was created or run.

This bundled accessibility tool connects the reviewed floating Lens UI and
its drag/corner-resize gestures to the explicit Screenshot portal seam. It is
one integrated user-facing flow, not continuous desktop magnification:

1. In normal Lens startup, choose **Open accessibility Lens** from the wand/tray
   menu. Choose the capture method in the compact control. **No screenshot is
   taken by opening the action or choosing a method.** Standalone launch remains
   available through `scripts/run-frozen-lens` or `lens-accessibility`.
2. Click **Request screenshot…** only when you intend to capture. The warning
   remains visible: portal output may include the whole desktop and private
   content. Permission/customization is controlled by the desktop portal.
3. Lens opens the returned **FROZEN screenshot** in its own review window, with
   the floating selection on top. The original apps are not being monitored.
   Click **Full-screen overlay** to cover the current screen with that same
   frozen image and select/read on top of it. The image fits without cropping;
   differing image/screen aspect ratios leave margins. **Exit full screen**
   returns to the review window; Escape does the same from the review or Lens
   outline after any active drag or text popup is dismissed. Changing the view
   clears prior OCR and action results.
4. Drag inside the selection, drag its corners, or use the reviewed keyboard
   movement/resize controls. Extremely tall or wide images are enlarged enough
   for selection; visible scrollbars pan to other source pixels. Panning or
   resizing invalidates previous OCR and magnification.
5. **Read frozen pixels** copies the selected original-image pixels and invokes
   local Tesseract. It does not recapture the desktop or render a target widget.
   **2×** magnifies those captured source pixels. **Text** shows OCR rows to
   review/select, copy, or pass to the native selected-text action.
6. Running the action uses the existing background runtime, exact-source review
   and separate one-time code/data consent. The extension receives only the
   approved selected text, never pixels. Moving/resizing/panning/recapturing,
   changing selection, or closing cancels action work and discards its result.
7. Recapture clears the old image and derived data before a new portal request.
   Closing either the review window or overlay releases the frozen frame and
   returns to the control. Closing the control cancels everything and exits.

The Screenshot portal supplies no reliable global image geometry. This flow
therefore **does not claim pixel alignment with the original desktop**,
including in full-screen mode. Full screen is an owned frozen-image surface,
not live passthrough or compositor capture exclusion.
It maps the overlay's rectangle into the owned review window, then into the
original image, including scrollbar offsets. Selection must fit entirely
within the displayed image/viewport; no desktop origin, window identity,
monitor scale or screen bounds are inferred. Black margins are not OCR input.

The capture control paints its own dark background rather than relying on the
desktop palette. Its permanent privacy warning uses a contrasting pale panel
with dark text; warning and status color pairs exceed 7:1 contrast.

The image remains frozen even if another app changes behind it. The review
surface/title, selection status, action labels and magnifier title say so.
No image export/upload/persistence or automatic OCR was added. The portal may
create its own screenshot file; this code does not promise deletion of it.

## Launch and platform limits

Existing source prerequisites are unchanged: Python 3.11+, QtPy, a supported
Qt binding, local Tesseract/English data for OCR, and a working Linux Screenshot
portal/QtDBus for the capture action. `LENS_PYTHON` can select an existing Python
interpreter. No dependency is installed by the launcher.

Equivalent launch:

```sh
PYTHONPATH=src:examples python examples/floating_portal_lens.py
```

The same implementation is packaged in `lens` and available through the bundled
**Open accessibility Lens** action. It does not replace the Discord accessibility
workspace. Source/wheel inclusion is verified; a real AppImage build remains
unverified. Windows and
macOS capture remain unavailable. Existing frozen-worker and AT-SPI packaging
are preserved. Selected-text execution retains its existing availability gates.

## Explicit X11 mode when a portal is unavailable

On a native, single-screen Linux X11 desktop, run `scripts/run-frozen-lens --x11`
to explicitly choose **Capture full X11 desktop**. This mode uses existing Qt
libraries and needs no portal service. The permanent warning states that all
visible desktop content is captured without a system picker. It never starts
on launch and is never chosen automatically after a portal denial or failure.
Wayland, offscreen and multiple-screen sessions fail closed in this backend.

The control hides briefly only after the explicit capture button is pressed,
then opens the same frozen-image review. Source provenance identifies X11.
The 2× magnifier keeps original magnified pixels in a scroll area; its window
fits the current available screen instead of expanding beyond it.

A native cloud Xfce run confirmed one-shot X11 capture, dragging, OCR and
magnification. The subsequent magnifier-width fix was checked with inline
geometry checks, not another native run. The X11/magnifier follow-on used quick
inline checks and compilation only, not a new suite run.
Earlier full-suite counts describe the preceding portal-only candidate.

## Lifecycle and verification

Closing/replacing the overlay while Tesseract is starting can otherwise delete
its QProcess before asynchronous kill callbacks finish. OCR retirement now
detaches and retains the cancelled reader until jobs, temporary files and
native disposal finish. Application shutdown drains cancellation while Qt is
still available. The regression test runs actual Tesseract on generated pixels,
immediately recaptures eight times, then closes and exits in a subprocess.
It requires a clean process exit, no running-QProcess destruction warning and
no retained readers. This performs no desktop capture.

Tests cover generated-image delivery, original-pixel copying with widget grab
forbidden, mapping/letterboxing, extreme aspect ratios and panning, explicit
OCR, close/cancel/stale frames, stale OCR after movement, recapture clearing,
and extension cancellation. The original reviewed overlay/gesture tests are
included, along with the earlier OCR FailedToStart cleanup fix.

No live Screenshot portal request, desktop screenshot, native hit testing,
compositor pointer-grab acceptance, or mixed-monitor DPI transition was tested.
Offscreen gesture and scaling tests cannot establish those behaviors. Neither
user-computer access, installations, external publication nor account access
was used.


## Local image review (2026-11-04)

The accessibility control opens a local PNG, JPEG, BMP, WebP, or TIFF through
an explicit file picker, without requesting a screenshot. Live capture stops
before the picker. Cancel or an invalid image preserves the current review.
Input is limited to regular files up to 64 MiB, 16,384 pixels per side, and
32 megapixels. OCR runs only when Read is selected.

A direct cloud-desktop check opened an image through the real picker and
verified initial Lens placement after window-manager positioning. Review now
follows target move events as well as resize events. Inline checks also verified
cancel/error preservation and shutdown. These are narrow manual checks, not
cross-platform certification.
