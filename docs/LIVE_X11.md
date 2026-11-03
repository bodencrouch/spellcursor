# Opt-in live X11 magnification

In normal Lens startup, choose **Open accessibility Lens**, select **Live X11 region magnifier**, then **Open live magnifier**. It opens stopped. The bundled UI operation grants no capture permission or pixels to extension packages. Standalone launch remains available through `scripts/run-live-lens --x11` or `lens-live`. The modules are included in the wheel; a real AppImage build is not verified.

The compact always-on-top viewer opens stopped. **Choose area** displays a translucent drag selector without reading screen pixels. Escape cancels. Move the viewer outside the chosen rectangle, click **Start live**, and accept the explicit ongoing-capture warning. Only then does a timer read that X11 root-window rectangle at up to five frames per second. The viewer shows a 2× copy with scrollbars when necessary.

**Stop / clear**, Escape while Lens is focused, hiding/minimizing/closing the viewer, an invalid display change, a capture error, or moving the viewer over its source stops capture and clears the visible frame. Restart always requires the warning again. A region change never resumes automatically. There is no global Escape shortcut. Read calls are synchronous; a stalled X server can delay the UI/stop response until that call returns.

## Privacy boundary

This backend intentionally bypasses no portal denial: it is a distinct explicitly selected X11 mode and never an automatic fallback. X11 itself has no system permission picker. Every visible item entering the selected rectangle can be displayed, including unrelated private content. A rectangle is not tied to a particular application or window identity. It captures occluding windows and desktop pixels, not hidden application content. The application makes a region grab rather than first retaining a full-screen image. X11 is not a security isolation boundary and cannot guarantee protected-content behavior.

The code retains only the current displayed magnified frame, replaces it on each update, and clears its references on stop. It does not save, upload, OCR, run extensions, or maintain a frame history. Memory is not securely erased; OS/compositor buffering is outside its control. Screenshot pixels are not text available for selection/copy. No screen reads occur on construction, startup, selection, or consent dismissal.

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

The prior brief authorized cloud X11 run showed a 2× frame and stop/clear, but multiple changing frames were not independently observed. This bundled integration used only quick inline checks and compilation, with capture methods forbidden during checks; no automated test files/suites or additional capture. Switching to another mode or closing the accessibility control stops/clears the embedded live viewer. Closing the viewer does not quit the main Discord Lens app. Multi-frame freshness and broader compositor behavior remain unverified.

Before an assistant starts it on a real desktop, obtain approval for ongoing capture of the specifically chosen visible region at up to 5 fps until stopped, including any private material appearing there. One earlier single screenshot approval is not approval for this stream. The in-app per-run warning remains required.

