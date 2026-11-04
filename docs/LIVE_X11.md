# Opt-in live X11 magnification

In normal Lens startup, choose **Open accessibility Lens**, select **Live X11 region magnifier**, then **Open live magnifier**. It opens stopped. The bundled UI operation grants no capture permission or pixels to extension packages. Standalone launch remains available through `scripts/run-live-lens --x11` or `lens-live`. The modules are included in the wheel; an AppImage at commit 4c14c02 was built and directly checked on a Debian 13 cloud desktop.

The compact always-on-top viewer opens stopped. **Choose area** displays a translucent drag selector without reading screen pixels. Escape cancels. Move the viewer outside the chosen rectangle, click **Start live**, and accept the explicit ongoing-capture warning. Only then does a timer read that X11 root-window rectangle at up to five frames per second. The viewer shows a 2× copy with scrollbars when necessary.

**Stop / clear**, Escape while Lens is focused, hiding/minimizing/closing the viewer, an invalid display change, a capture error, or moving the viewer over its source stops capture and clears the visible frame. Restart always requires the warning again. A region change never resumes automatically. There is no global Escape shortcut. Read calls are synchronous; a stalled X server can delay the UI/stop response until that call returns.

## Privacy boundary

This backend intentionally bypasses no portal denial: it is a distinct explicitly selected X11 mode and never an automatic fallback. X11 itself has no system permission picker. Every visible item entering the selected rectangle can be displayed, including unrelated private content. A rectangle is not tied to a particular application or window identity. It captures occluding windows and desktop pixels, not hidden application content. The application makes a region grab rather than first retaining a full-screen image. X11 is not a security isolation boundary and cannot guarantee protected-content behavior.

The viewer retains the latest source image and its magnified display, replaces both on each update, and clears their references on stop. It does not save, upload, or maintain a frame history. **Freeze for OCR / extension review** explicitly copies that already-approved source image, stops capture, and opens the existing frozen review. It performs no extra screen grab and no automatic OCR. Read runs local OCR; the selected-text extension still requires its separate source review and consent. Stop / clear, Escape, hiding or closing the live viewer also closes its frozen review and clears those pixels. Starting again or choosing another region retires the old review. Memory is not securely erased; OS/compositor buffering is outside its control. Screenshot pixels are not text available for selection/copy. No screen reads occur on construction, startup, selection, or consent dismissal.

## Intentional first-version limits

The host now consumes the small `LiveCaptureSource` contract in
`lens.live_capture`, rather than reaching into an X11 timer. Backend selection
is explicit and unknown backends fail closed; the default remains `x11-region`.
The contract exposes whether a source can exclude the Lens window from its
capture. X11 reports false, so overlap still stops capture. A future compositor
backend must actually implement exclusion before enabling an over-source lens;
this seam alone does not provide an over-source overlay or another platform.
The current viewer and its consent copy remain X11-specific.

- Native Linux Qt xcb/X11 only, exactly one screen, device scale 1.0. Known Wayland sessions, Qt offscreen and multiple monitors fail closed.
- Source minimum 16×16 and maximum 2 megapixels; no cursor following or source dragging while live. Select again to move the source.
- Separate floating viewer beside the source. This is live magnification, but not a transparent lens placed directly over the source. Overlap stops capture to avoid recursive feedback. A same-location transparent magnifier needs compositor-level exclusion/capture integration.
- Portal/PipeWire Wayland streaming, accessibility/text integration, high-DPI mapping, cursor inclusion and lock-screen integration are not established. Stop before locking or changing session; the app does not have a trusted lock-state signal.
- Blank or protected pixels may be returned by the display server and cannot reliably be distinguished from an intentionally blank region.

## Verification and consent still needed

Direct authorized cloud-desktop checks verified live source pixels, Stop / clear, and automatic stop/clear when the AppImage viewer overlapped its source. The same AppImage opened a local image, entered fullscreen review, and returned local Tesseract text. The freeze handoff received source review and quick inline PySide6 checks for pixel preservation, stopping capture, repeated review, Stop/Escape/hide/close cleanup. No routine suite or new test files were used. These narrow checks do not certify other compositors or platforms.

Before an assistant starts it on a real desktop, obtain approval for ongoing capture of the specifically chosen visible region at up to 5 fps until stopped, including any private material appearing there. One earlier single screenshot approval is not approval for this stream. The in-app per-run warning remains required.



## Over-source research boundary

XComposite named-window pixmaps could exclude unrelated Lens windows, but also
expose covered source content. Such a backend needs explicit named-window
selection and fresh consent, lifecycle invalidation, pixel-format validation,
and no root-screen fallback. A cloud native-terminal Python-Xlib probe was
rejected by X-server authentication before capability verification. No access
settings were changed and no XComposite backend is shipped by this change.
