"""Experimental portal adapter with an optional DBusPortalTransport integration.

Import/construction cannot prompt or inject.
Only the portal Notify route is used; never attach an EIS-connected session here.
"""
from dataclasses import dataclass
import math
from types import MappingProxyType
from typing import Callable, Protocol
from .desktop_input import (Button, Capabilities, Capability, CoordinateSpace,
                            Point, UnsupportedInput)

# XKB keysyms, not character text or layout-independent physical key positions.
KEYSYMS = MappingProxyType({"ctrl": 0xffe3, "shift": 0xffe1, "alt": 0xffe9,
    "super": 0xffeb, "enter": 0xff0d, "escape": 0xff1b, "tab": 0xff09,
    "backspace": 0xff08, "delete": 0xffff, "left": 0xff51, "up": 0xff52,
    "right": 0xff53, "down": 0xff54, **{chr(n): n for n in range(97, 123)},
    **{str(n): ord(str(n)) for n in range(10)}})
BUTTONS = MappingProxyType({Button.LEFT: 272, Button.RIGHT: 273, Button.MIDDLE: 274})

class PortalUnavailable(RuntimeError):
    pass

class PortalTransport(Protocol):
    """Trusted, exclusively owned integration boundary, NOT an implementation.

    request returns unwrapped results only after Request.Response success; raises
    on denial/cancellation/error. It must subscribe before calls, enforce bounded
    waits, close pending requests on timeout/interruption, retain a persistent bus
    connection, and clean up a late CreateSession response. Session Closed and
    bus disconnect must invoke on_closed synchronously before more input can run.
    No ConnectToEIS call is permitted. Never automatically retry input.
    """
    def request(self, interface: str, method: str, *args) -> dict: ...
    def watch_closed(self, session: str, on_closed: Callable[[], None]) -> None: ...
    def notify(self, method: str, session: str, options: dict, *args) -> None: ...
    def close(self, session: str) -> None: ...
    def disconnect(self) -> None: ...

@dataclass(frozen=True)
class StreamRegion:
    """Verified host mapping, not guessed from screenshot pixels or stream size.

    x/y are desktop logical origin, width/height are stream logical dimensions.
    Must be refreshed by ending/recreating the adapter after display changes.
    """
    node_id: int
    x: float
    y: float
    width: float
    height: float

    def __post_init__(self):
        if type(self.node_id) is not int or not 0 < self.node_id < 2**32:
            raise ValueError("Invalid PipeWire node ID")
        for v in (self.x, self.y, self.width, self.height):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError("Region values must be finite numbers")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Region size must be positive")

class PortalBackend:
    """One-shot session owner. Use only from one serialized owner thread.

    Capabilities are empty until start succeeds. Construct InputSession only after
    optional bind_regions. Closing/revocation permanently invalidates this object.
    """
    def __init__(self, transport: PortalTransport):
        self._transport = transport
        self._state = "new"
        self._session = None
        self._devices = 0
        self._streams = set()
        self._regions = ()
        self._held = []
        self._uncertain = False

    def start(self, *, permission_to_prompt: bool = False,
              pointer: bool = False, permission_to_share_screen: bool = False,
              parent_window: str = "") -> None:
        # These attestations are caller preconditions, not an authorization system.
        if permission_to_prompt is not True:
            raise PermissionError("Explicit permission is required before opening the portal")
        if type(pointer) is not bool or not isinstance(parent_window, str):
            raise TypeError("Invalid start options")
        if pointer and permission_to_share_screen is not True:
            raise PermissionError("Absolute pointer input also requires screen sharing permission")
        if self._state != "new":
            raise PortalUnavailable("Adapter cannot be restarted")
        self._state = "starting"
        try:
            result = self._transport.request("RemoteDesktop", "CreateSession", {})
            session = result["session_handle"]
            if not isinstance(session, str) or not session.startswith("/org/freedesktop/portal/desktop/session/"):
                raise PortalUnavailable("Invalid session handle")
            self._session = session
            self._transport.watch_closed(session, self._revoked)
            self._check_starting()
            self._transport.request("RemoteDesktop", "SelectDevices", session, {"types": 3 if pointer else 1})
            self._check_starting()
            if pointer:
                self._transport.request("ScreenCast", "SelectSources", session, {"types": 1, "multiple": True})
                self._check_starting()
            result = self._transport.request("RemoteDesktop", "Start", session, parent_window, {})
            self._check_starting()
            devices = result.get("devices", 0)
            if type(devices) is not int or devices < 0:
                raise PortalUnavailable("Invalid device grant")
            self._devices = devices & (3 if pointer else 1)
            if not self._devices:
                raise PortalUnavailable("No requested input devices granted")
            self._streams = {s[0] for s in result.get("streams", ()) if type(s[0]) is int}
            self._state = "active"
        except BaseException as primary:
            try:
                self.close()
            except BaseException as cleanup:
                raise BaseExceptionGroup("Portal setup and cleanup failed", [primary, cleanup])
            raise

    def _check_starting(self):
        if self._state != "starting":
            raise PortalUnavailable("Session revoked during setup")

    def _revoked(self):
        if self._state == "closed":
            return
        self._state = "revoked"
        self._devices = 0
        self._regions = ()

    def bind_regions(self, regions: tuple[StreamRegion, ...]) -> None:
        self._active()
        if not self._devices & 2:
            raise UnsupportedInput("Pointer permission not granted")
        if self._regions or not isinstance(regions, tuple) or not regions:
            raise ValueError("Bind a nonempty immutable mapping exactly once")
        if any(not isinstance(r, StreamRegion) or r.node_id not in self._streams for r in regions):
            raise ValueError("Region must match a stream returned by this session")
        if len({r.node_id for r in regions}) != len(regions):
            raise ValueError("Duplicate stream mapping")
        self._regions = regions

    def capabilities(self):
        if self._state != "active":
            return Capabilities()
        keyboard = bool(self._devices & 1)
        pointer = bool(self._devices & 2 and self._regions)
        return Capabilities(
            operations=frozenset(([Capability.KEY_CHORD] if keyboard else []) +
                                 ([Capability.POINTER] if pointer else [])),
            coordinate_spaces=frozenset([CoordinateSpace.DESKTOP_LOGICAL] if pointer else []),
            keys=frozenset(KEYSYMS if keyboard else ()),
            buttons=frozenset(BUTTONS if pointer else ()))

    def _active(self):
        if self._state != "active":
            raise PortalUnavailable("Portal session is not active; never retry input automatically")

    def validate_move(self, point: Point):
        """Read-only preflight; mapping/state must remain valid until delivery."""
        self._active()
        if self._uncertain:
            raise PortalUnavailable("Recover uncertain releases before moving the pointer")
        if not isinstance(point, Point) or point.space != CoordinateSpace.DESKTOP_LOGICAL:
            raise UnsupportedInput("Only explicitly mapped desktop logical points are supported")
        regions = [r for r in self._regions if r.x <= point.x < r.x + r.width and r.y <= point.y < r.y + r.height]
        if len(regions) != 1:
            raise UnsupportedInput("Point is unmapped or ambiguous")
        return regions[0]

    def move(self, point: Point):
        r = self.validate_move(point)
        self._transport.notify("NotifyPointerMotionAbsolute", self._session, {}, r.node_id, point.x-r.x, point.y-r.y)

    def _edge(self, kind, value, down):
        self._active()
        table, bit, method = (BUTTONS, 2, "NotifyPointerButton") if kind == "button" else (KEYSYMS, 1, "NotifyKeyboardKeysym")
        if value not in table or not self._devices & bit or (kind == "button" and not self._regions):
            raise UnsupportedInput("Input is not granted or supported")
        item = (kind, value)
        if down:
            if item in self._held:
                raise PortalUnavailable("Input already held or its state is uncertain")
            if self._held and self._uncertain:
                raise PortalUnavailable("Recover uncertain releases first")
            self._held.append(item)
        elif item not in self._held:
            return  # Idempotent; do not release unowned input.
        try:
            self._transport.notify(method, self._session, {}, table[value], int(down))
        except BaseException:
            self._uncertain = True
            raise
        if not down:
            self._held.remove(item)
            if not self._held:
                self._uncertain = False

    def button_down(self, button): self._edge("button", button, True)
    def button_up(self, button): self._edge("button", button, False)
    def key_down(self, key): self._edge("key", key, True)
    def key_up(self, key): self._edge("key", key, False)
    def type_text(self, text): raise UnsupportedInput("No literal text or clipboard fallback")
    def activate(self, target): raise UnsupportedInput("No accessibility fallback")

    def close(self):
        if self._state == "closed":
            return
        errors = []
        if self._state == "active":
            for kind, value in tuple(reversed(self._held)):
                try:
                    self._edge(kind, value, False)
                except BaseException as error:
                    errors.append(error)
        self._state = "closed"
        self._devices = 0
        self._regions = ()
        try:
            if self._session is not None:
                self._transport.close(self._session)
        except BaseException as error:
            errors.append(error)
        finally:
            try:
                self._transport.disconnect()
            except BaseException as error:
                errors.append(error)
        if errors:
            raise BaseExceptionGroup("Portal cleanup uncertain; session disabled", errors)
