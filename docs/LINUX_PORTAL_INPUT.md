# Experimental Linux portal input

The adapter now includes an **optional concrete D-Bus Notify transport**, with
wire-level fake-bus tests. It is not live-validated or production-ready. No real
Wayland session, permission dialog, screen capture, or input was exercised.
Nothing has been published.

## Integration

Install the project with the optional `linux-portal` extra (`dbus-fast>=3.1.2,<4`).
The dependency is loaded only when the first request starts. Importing or
constructing either class does not connect, prompt, or inject input.

```python
from lens.linux_portal_input import PortalBackend
from lens.portal_dbus import DBusPortalTransport
from lens.desktop_input import InputSession

backend = PortalBackend(DBusPortalTransport(timeout=60))
try:
    # Only after the host obtains applicable permission to open the portal.
    backend.start(permission_to_prompt=True)
    session = InputSession(backend)
    # Perform only separately authorized, target-verified operations here.
finally:
    backend.close()
```

The boolean permission arguments are caller attestations, not an authorization
system. A host must enforce authorization before invoking this example. Keyboard
mode does not request screen sharing. Pointer mode additionally requires
`pointer=True, permission_to_share_screen=True`, followed by `bind_regions`
with host-verified `StreamRegion` mappings before constructing `InputSession`.
The mapping must use stream node IDs returned by this session and desktop logical
origins/dimensions, never guessed screenshot pixels. End and recreate the session
when display layout/scaling changes. Overlaps, gaps and physical coordinates are
not implicitly converted.

## Transport lifecycle and safeguards

- Lazy persistent session-bus connection, private asyncio worker, one serialized
  caller. All bus calls, signal processing and input eligibility checks run on
  that worker. Session closure callbacks may therefore run on that worker; the
  bundled backend callback only invalidates local state. Do not use reentrant
  callbacks or concurrently call the transport/backend.
- Official CreateSession → SelectDevices → optional ScreenCast.SelectSources →
  RemoteDesktop.Start flow. Only a successful Request.Response establishes the
  result, not the initial request handle. Capability/device grants come from
  Start and are intersected with requested devices. Notify checks grants again.
  SelectDevices requires an explicit keyboard/pointer bitmask; omitted portal
  defaults are deliberately not supported.
- Cryptographically random request/session tokens. Signal matches are installed
  before requests, cover early responses and alternate returned request handles,
  and verify the portal's pinned unique bus owner. Session handles must match the
  generated session token. Early Session.Closed is retained before registration.
- Each bus call and response wait has a finite timeout (not a single end-to-end
  timeout). On request failure/cancellation, Request.Close is attempted and the
  owned connection is disconnected. The portal specification treats client
  disappearance as closing its sessions, including a late CreateSession. No
  orphan session is deliberately retained and no response is treated as consent
  after timeout. Session cleanup depends on compositor/portal conformance.
- Session.Closed, portal owner replacement, bus loss and malformed input replies
  invalidate the session. Notify errors disconnect and are never retried. An
  error may follow actual delivery: it does not prove no input occurred. Closing
  attempts release of owned holds, then Session.Close, then disconnection.
- Only three Notify methods are exposed, with exact signatures and marshalling:
  absolute pointer motion, Linux pointer buttons, and XKB keysyms. No EIS
  connection, restore token, persistence, literal text, clipboard, accessibility,
  hidden fallback, or automatic re-prompt. XKB keysyms are not layout-independent
  physical keys. Physical versus injected modifier interaction remains untested.
- Raw transport is an internal trusted integration boundary, not a security API.
  Application code should use PortalBackend plus InputSession, which validate
  coordinates, keys, buttons, durations and paired press/release ownership.

## Tests and artifact scope

Changed/new integration files:
- `src/lens/portal_dbus.py`
- `src/lens/linux_portal_input.py` (module description only)
- `tests/test_portal_dbus.py`
- `pyproject.toml` (`linux-portal` optional dependency only versus input workspace)
- `docs/LINUX_PORTAL_INPUT.md`

The other source/test files are unchanged scaffold dependencies copied only to
run the checks, not a complete Lens checkout. Do not replace the existing input
contract or other project files with this partial workspace.

Run after installing the extra:

```sh
PYTHONPATH=src python -W error -m unittest discover -s tests -v
python -m compileall -q src tests
```

72 tests passed with dbus-fast 3.1.2, including 19 new fake-bus tests. These use
actual dbus-fast message marshalling but replace all transport I/O with an
in-memory bus. Coverage includes delayed/early responses, alternate handles,
signatures, stream mapping, grant restrictions, cancellation, timeout cleanup,
early closure, forged signals, owner/bus loss, idempotent shutdown, concurrent teardown rejection and no retries.
Without the optional package, 53 tests pass and 19 transport tests are skipped.
This is not the full Lens Qt test suite or a real D-Bus/compositor integration
suite. No tests connected to a real user bus or injected OS input.

## Remaining validation and deployment gates

This executor has no compositor/session configuration (`WAYLAND_DISPLAY`,
`XDG_SESSION_TYPE`, `DBUS_SESSION_BUS_ADDRESS` unset). Installing the Python
package does not supply a KDE Wayland session. No live-input action was attempted
or denied. Real portal version compatibility, permission cancellation UX,
compositor release-on-disconnect behavior, focus/target handling, scaling and
physical modifier conflicts still need explicit authorized integration testing.
The host also needs an emergency stop, cross-process ownership and trusted
operation-level authorization before exposing this through an extension.
No KDE-version-specific or production support claim is made.

## Protocol references

- [RemoteDesktop](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html)
- [Request](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Request.html)
- [Session](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Session.html)

The current portal reference recommends EIS. Its Notify route remains documented
and must not be mixed with an EIS-connected session; this adapter uses Notify only.
