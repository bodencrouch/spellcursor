# Screen capture boundary

## Implemented in this patch

`lens.screen_capture` provides a UI-independent capability descriptor and a
single-request lifecycle (`CaptureSession`). The Qt adapter delegates to Lens's
existing asynchronous `PortalCapture`, requesting the Linux XDG Screenshot
portal with `interactive=True`. Construction, capability inspection, import,
and launch do not request screenshots. The example starts a request only from
**Request desktop screenshot…**. Cancel and close retire the request before
calling the backend; late pixels cannot revive it. Close becomes terminal before backend or observer
callbacks, so reentrant requests cannot create an uncancelled operation. Failed or denied requests
never retry and never fall back to direct screen grabbing.

`examples/portal_snapshot_host.py` is a separate, explicit snapshot-review host.
It reuses the existing local OCR, pixel crop/zoom and separately consented
selected-text extension workflow. New capture, cancellation and close clear the
previous displayed image and derived OCR. While a portal request is pending,
local-file switching and repeated capture clicks are disabled. Switching to a
local image also retires the portal frame. No capture is connected to launch,
an interval, overlay movement, an extension, or the synthetic demo's Read button.

This is a **one-shot real-screen capture adapter**, not continuous capture, and
it has **not been exercised against a real desktop in this change**. The
original `floating_extension_lens.py` remains an owned-widget-only demo. Its
`QWidget.grab` must not be advertised as arbitrary-window capture.

## Privacy and coordinates

The Screenshot portal's `interactive` option is a customization **hint**, not a
guarantee of a particular dialog, a cropped region, or fresh permission UI on
every request. The returned image can contain the whole desktop and surrounding
private material. This warning is shown before requesting capture. There is no
claim of target-window isolation. The OS/backend controls the actual screenshot
scope. The image is held in memory by this host, and OCR/extension processing is
explicit; this code does not add persistence, upload or automatic OCR. The
underlying portal may create its own screenshot file, which this patch does not
delete or make retention guarantees about.

The portal returns an image URI, not reliable desktop geometry. Frames carry
request identity, backend identity and image scope, but deliberately no invented
global origin or device-pixel-ratio mapping. Review/crop coordinates are
**image-local pixels**. Never silently crop using a floating lens's global
rectangle. Multi-monitor origin, fractional scale, rotation, occlusion, and
window identity need verified native mappings before that can be implemented.

The `user_initiated` flag is an internal host contract, not a sandbox or security
boundary. Bind it only to an explicit UI command. Each platform adapter must
preserve cancellation, no silent fallback, truthful scope, bounded decoding,
and stale-request rejection. All session and adapter calls run on the Qt UI
thread. Factory construction must not start capture or invoke result callbacks.

## Platform support

- Linux: XDG Screenshot adapter implemented, contingent on the QtDBus binding,
  a session bus, a functioning desktop portal implementation, and its permission
  policy. `implemented=True` is not an availability/permission probe. Existing
  `PortalCapture` performs runtime checks when explicitly invoked.
- Windows/macOS/other: capability is unavailable. No native backend is claimed,
  no direct Qt screen-grab fallback is attempted. Local-image review remains.
- Continuous streams: unimplemented everywhere. Linux ScreenCast/PipeWire and
  native Windows/macOS stream implementations are future adapters, requiring
  explicit source selection and verified mapping before overlay integration.

## Run and validation

With the starter's existing QtPy, Qt binding and OCR prerequisites available:

```sh
PYTHONPATH=src:examples python examples/portal_snapshot_host.py
```

Launch only shows the review host. Clicking **Request desktop screenshot…** is
an actual capture request and should only be done when the user intends it.
No such request was made during development or testing of this patch.

Dependency-free controller and adapter-contract tests use fakes, including a
fake `lens.capture` module, and never connect to the desktop bus:

```sh
PYTHONPATH=src python -m unittest discover -s tests -p test_screen_capture.py -v
python -m compileall -q src/lens/screen_capture.py examples/portal_snapshot_host.py
```

2026-11-03: 23 dependency-free lifecycle/adapter tests passed. Five additional
offscreen Qt host tests verify generated-image delivery, no automatic OCR,
clearing retained pixels/results, cancel/close, stale callbacks, and failure UI.
All 28 new tests pass under both PySide6 and PyQt5. The complete starter suite
under PySide6 passes: 336 tests plus 93 subtests. Python compilation passes.
Existing Qt/pytest dependencies were reused from `/tmp/lens-test-deps`; no
packages were installed. A full PyQt5 run cannot collect the existing
`tests/test_ui.py` because that binding does not export QAccessible, so no full
PyQt5-suite pass is claimed. Pytest reports one external anyio deprecation
warning. Neither native permission-dialog behavior, actual desktop image
delivery, nor Windows/macOS behavior has been validated.

For this pre-provisioned test environment, prefix the test command with
`QT_API=pyside6 QT_QPA_PLATFORM=offscreen` and append `/tmp/lens-test-deps` to
`PYTHONPATH`. Tests use generated pixels or fakes, not live capture.

Reference: [XDG Screenshot portal specification](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Screenshot.html).
The existing adapter uses the version-2 interactive option rather than assuming
version-3 target-selection capabilities are present.

## Explicit X11 addition

`X11ScreenshotOperation` is an opt-in one-shot full-screen backend for native
single-screen Linux xcb/X11 sessions. `scripts/run-frozen-lens --x11` selects it
explicitly; it is never a portal fallback. There is no system permission picker.
The UI warns before the capture button is used that all visible desktop content
is included. Wayland/offscreen/multiple-screen sessions are refused. Capture
remains frozen and image-local, and nothing captures on launch. This later
addition received quick inline checks, compilation and a native cloud Xfce
capture, not a fresh full-suite run.
