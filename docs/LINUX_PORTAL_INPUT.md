# Experimental Linux portal adapter scaffold

This is **not a working real-OS input backend**. It implements a mock-tested
adapter and session policy around a trusted, injected PortalTransport protocol.
There is no concrete D-Bus transport or libei binding. No real desktop session,
permission dialog, or input was exercised. Nothing was published.

## What is implemented

- Compatible with `lens.desktop_input.Backend` and `InputSession` without changing
  the contract. Import and construction do not connect, prompt or inject.
- One-shot CreateSession / SelectDevices / optional SelectSources / Start
  orchestration; actual granted devices determine capabilities.
- Explicit caller permission preconditions before starting a portal dialog;
  pointer setup additionally requires authorization for screen sharing. These
  boolean preconditions do not replace product authorization or portal consent.
- Keyboard-only mode avoids screen capture. Only named XKB-keysyms/chords are
  supported, not literal Unicode text, layout-independent physical keys,
  accessibility activation or clipboard fallback.
- Absolute pointer mode requires a host-verified immutable desktop-logical to
  stream-local mapping. Node IDs must belong to this session. No scale guessing,
  physical coordinates, monitor choice, gap clamping, or ambiguous point dispatch.
- Held key/button tracking before dispatch, idempotent releases, reverse cleanup,
  session closure and disconnect attempts even after cleanup errors. Closed,
  revoked and never-started adapters reject input. No automatic retry/re-prompt.
- Failed input edges block subsequent movement until all owned uncertain holds
  have been released. Release recovery and close remain available.
- No persistent restore token and no persistence request. EIS is never connected.

## Integration

The three new files are `src/lens/linux_portal_input.py`,
`tests/test_linux_portal_input.py`, and this document. The other source/test files
are unchanged local copies from the input-contract workspace, only for running
checks. Do not replace or republish the existing input contract as part of this
change. Run `PYTHONPATH=src python -m unittest discover -s tests -v` and
`python -m compileall -q src tests` here. 53 tests passed, including 17 new tests;
these are mocks and pure contract checks, not the full Lens Qt test suite.

A production host must supply a concrete transport, call `start` only following
explicit applicable permission, bind verified regions if using pointer input,
then construct `InputSession`. The host must call `close` in a finally block.
One owner/thread only; no concurrent direct calls or shared transport. The host
must invalidate the session when layout/scaling changes. Session closure,
D-Bus disconnect and revocation must be processed before more input dispatch.

### Missing concrete transport requirements

1. Use the persistent user-session D-Bus connection and the documented portal
   bus/object names. Marshal exact D-Bus variants/signatures; generate unique
   request/session tokens. Subscribe to the predicted Request.Response path
   before initiating requests and account for a different returned path.
2. Await Response success rather than treating the initial request handle as
   authorization. Reject cancellations, denials, malformed replies and errors;
   bound waits and cancel pending Request objects on timeout/interruption.
   Handle late CreateSession responses so no orphan session remains.
3. Observe Session.Closed and bus loss across setup and active use, preserving
   one-shot invalidation. Close session and disconnect on termination. Never
   automatically repeat input with uncertain outcome.
4. Deliver Notify methods with correct signature, exactly once. This adapter
   exclusively uses that documented route, not ConnectToEIS. If implementing
   the recommended EIS route instead, use a separate transport/backend with
   libei seat/device/resume lifecycle and frame handling; do not mix routes.
5. Independently verify actual compositor handling of injected versus physically
   held keys/buttons and session-destruction release behavior. This scaffold
   does not solve physical/injected modifier conflicts or signal-safe cleanup.
6. Add an emergency stop, cross-process exclusive ownership, bounded IPC, trusted
   host authorization, layout invalidation, focus/target checks and KDE integration
   tests before exposing this through an extension or shipping as production.

## Exact environment blocker

Read-only dependency/environment probes found no `gi`, `dbus_next`, `dbus`,
`PySide6` or `PyQt6`; `ctypes.util.find_library('ei')` returned None.
`WAYLAND_DISPLAY`, `XDG_SESSION_TYPE` and `DBUS_SESSION_BUS_ADDRESS` were unset.
This executor cannot establish or verify a KDE Wayland portal session. No failed
or denied real-input attempt exists: live actions were deliberately never run.
Dependency installation alone would not supply the missing compositor/session.

## Primary references consulted

- [XDG RemoteDesktop](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html)
- [Portal Request](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Request.html)
- [Portal Session](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Session.html)
- [libei documentation](https://libinput.pages.freedesktop.org/libei/)

The portal specifies a user-mediated session and device grants. Its absolute
pointer method uses stream-local logical coordinates. Notify methods remain a
supported route; EIS is recommended and, once connected, must be used exclusively.
No KDE-version-specific support claim is made from these general portal docs.
