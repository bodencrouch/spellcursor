# Opt-in live X11 lenses

Normal startup → **Open accessibility Lens** offers two distinct live modes. Both open stopped. Opening the bundled extension grants no capture permission or pixels to extension packages.

## Screen-region magnifier

**Live X11 region magnifier** reads the visible root-screen rectangle after **Choose area**, **Start live** and fresh confirmation. Anything appearing there may be displayed, including unrelated private content. Move the viewer outside the rectangle: overlap stops capture to avoid recursive feedback. This mode does not read covered application content. Standalone launch remains `scripts/run-live-lens --x11` or `lens-live`.

## Named-window lens

**Live X11 named-window lens (includes covered content)** is a separate explicit mode, not a fallback. Source installs need `pip install -e '.[pyside6,linux-window]'` (or another supported Qt binding) and an active X11 compositor with XComposite 0.2+. The optional dependency is Python-Xlib 0.33.

Choose a specifically named normal application window, then drag a crop inside its outlined client area. Selection reads metadata only. The floating viewer is placed over the selected area. **Start live** names that window and asks whether to read its covered content; **No** is the default. The source remains that window, never whichever application is on top. Existing compositor storage excludes unrelated overlapping Lens windows, so the viewer can overlap its source without recursive screen capture.

This is privacy-sensitive: private content inside the approved source crop can be shown even when another window covers it. X11 is not a security isolation boundary and cannot promise protected-content behavior. Lens never changes X access controls, redirects windows, or falls back to root capture when this mode fails. It authenticates through the existing local X session, including existing FamilyWild Xauthority records unsupported by Python-Xlib's default matcher.

The backend binds the explicit window ID and identity (including title), watches client and ancestor geometry/lifecycle, and validates the compositor and pixel format. It names current backing storage for each frame rather than retaining a potentially stale pixmap across compositor redirection changes. Capability checks establish prerequisites only: the selected window must still have compatible redirected storage when capture begins and on each tick. Moving, resizing, minimizing, shading, closing, changing desktop, changing title or changing source identity stops capture and requires selection and approval again. Stacking changes alone do not change the source.

## Shared capture and review behavior

Both modes read at up to five frames per second and show a 2× copy with scrollbars. **Stop / clear**, focused Escape, hiding/minimizing/closing the viewer, capture errors and unsupported display changes stop capture and clear the displayed frame. Restart requires confirmation. There is no global Escape shortcut. Synchronous X calls can delay the UI/stop response if the server stalls.

Only the latest source image and magnified view are retained, with no saving, upload or history. **Freeze for OCR / extension review** copies the already-approved current frame, stops capture and opens frozen review. It performs no additional grab or automatic OCR. **Read** runs local OCR; the selected-text extension keeps its separate review/consent. Stop/clear, Escape, hide or close also retires frozen review. Memory is not securely erased and compositor/OS buffering is outside Lens's control.

## Limits

- Native Linux Qt xcb/X11 only, exactly one screen at 100% scale. Known Wayland, offscreen Qt and multiple screens fail closed.
- Fixed crop: minimum 16×16, maximum 2 megapixels, wholly inside the screen and named client when applicable. No cursor following, dragging the source while live or automatic reselection.
- Named-window mode supports only standard 24-bit TrueColor, 32-bpp little-endian pixels, eligible mapped normal clients with advertised identity and desktop, and a compatible compositor backing pixmap.
- This is a floating over-source viewer, not yet a transparent frameless lens with continuous live OCR or translation. Accessibility remains bundled; translation is separate.
- Portal/PipeWire streaming, high-DPI mapping, cursor inclusion, protected pixels, other platforms and trusted lock-state integration are not established. Stop before locking/changing session.

The host uses the backend-neutral `LiveCaptureSource` contract. Explicit `x11-region` and `x11-window` adapters advertise exclusion truthfully; unknown adapters fail closed.

## Verification

Authorized synthetic-window checks on the cloud X11 desktop verified updating counter pixels while Lens covered the source, with no recursive capture, and immediate stop/clear after source resize. This exercised the frame-backing implementation; the subsequent sibling-event invalidation guard received source review. Earlier AppImage checks verified screen-region capture/overlap stopping, local image loading, fullscreen review, local Tesseract OCR and freeze-to-review cleanup. No routine suite or new test files were used. These are narrow checks, not compositor or cross-platform certification.

Before starting capture on a real desktop, obtain approval for the specific source and scope, including covered content for named-window mode. Earlier screenshot consent is not stream consent. The in-app per-run warning remains required.

The e8560c8 AppImage also passed a named-window synthetic check: covered counter pixels changed, Freeze stopped capture, Stop/clear retired review and Quit closed Lens. The later fresh-pixmap/dead-selection hardening received source review and a focused inline UI check; native verification must be repeated on that newer artifact.
