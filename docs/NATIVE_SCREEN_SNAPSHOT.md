# Native screen snapshots

`lens --accessibility` opens only the bundled capture and frozen-review tools.
It does not start the Discord workspace or pixel capture, and does not force Qt
onto XWayland. Explicit Qt platform overrides remain respected. The normal
workspace launch keeps its existing behavior.

Choose **Native screen snapshot (Qt6; temporary stream)**, then **Capture one
native screen frame**. On eligible desktop platforms, Lens asks which full screen to read. Native
Linux streaming is disabled: Qt's pending ScreenCast picker cancellation
cannot guarantee that its portal session closes, and custom X11 builds may
silently select that portal backend. Use the existing one-shot Screenshot portal
or explicit X11 mode there instead. Visible private content and Lens itself may appear.
Cancel before approval if that scope is not appropriate.

Qt temporarily starts screen streaming. Lens takes the first valid bounded
frame, stops and detaches capture, then opens the existing frozen image review.
There is no continuous preview, audio, recording, automatic OCR, automatic retry
or fallback to another capture backend. Read performs local OCR only when asked.
The selected-text extension retains its separate source/code/text consent.

On native Wayland, the frozen selection is a child of the image review window,
so its outline and crop use one shared local coordinate system rather than
unsupported top-level window positioning. Its 2× zoom is limited to 16 megapixels
and 16,384 pixels per side; larger selections remain available for review/OCR
but require a smaller region for magnification.

The frame has image-local coordinates only. No source-window identity, global
position, DPI mapping or over-source placement is inferred from a Wayland stream.
Lens does not save pixels or restore tokens. Platform permission
retention and any compositor buffering are controlled by Qt and the OS.

Cancellation, errors, timeout, close and mode changes retire the operation and
reject late frames. The first image must be no larger than 16,384 pixels per
side and 32 megapixels. On a QScreen-based path, removal or geometry/DPI changes
invalidate the explicitly chosen source rather than silently choosing another.
Cancel remains visible while waiting. Qt/portal native calls can still delay
cleanup, and OS permission UI behavior requires platform-specific validation.

## Requirements and limits

- Qt6 with QScreenCapture, QMediaCaptureSession and QVideoSink, plus Qt's FFmpeg
  multimedia plugin. Existing Qt5/local-image and Screenshot-portal paths remain
  separate. Lens never silently changes Qt bindings or multimedia backends.
- Native Linux QScreenCapture remains disabled. Qt6.12 does not reliably close
  pending ScreenCast sessions on cancel, and its X11 backend selection may
  silently fall back to PipeWire even with an explicit backend override.
  A direct cloud X11 attempt failed in Qt's MIT-SHM image read; no fallback ran.
  Existing Screenshot portal, explicit X11 capture and local-image review
  work independently of this experimental streaming mode.
- API availability is eligibility, not proof of permission or backend support.
  The implementation has not been certified on Windows, macOS or Wayland.
- This adds a frozen review path, not live Wayland magnification or a finished
  cross-platform release.

References: [Qt QScreenCapture](https://doc.qt.io/qt-6/qscreencapture.html),
[QVideoSink](https://doc.qt.io/qt-6/qvideosink.html), and
[QVideoFrame](https://doc.qt.io/qt-6/qvideoframe.html).
