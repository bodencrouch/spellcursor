"""Platform-neutral, one-shot capture boundary. Importing never captures pixels.

All methods are called on the UI thread. Capability means an implementation
exists, not that this machine has permission or a working portal. Image-space
pixels must never be interpreted as desktop coordinates without a mapping.
"""
from __future__ import annotations

from dataclasses import dataclass
import sys
from typing import Any, Callable, Protocol


@dataclass(frozen=True)
class CaptureCapability:
    backend: str
    implemented: bool
    scope: str
    detail: str
    continuous: bool = False
    desktop_coordinates: bool = False


def platform_capability(platform: str | None = None) -> CaptureCapability:
    platform = sys.platform if platform is None else platform
    if platform.startswith("linux"):
        return CaptureCapability(
            "xdg-screenshot", True, "portal-returned-image",
            "One explicit screenshot request. Requires QtDBus and an available "
            "desktop Screenshot portal; permission and returned scope are determined "
            "by the portal. No continuous capture or desktop mapping.",
        )
    if platform == "darwin":
        return CaptureCapability(
            "qt-screen", True, "screen-image",
            "Explicit macOS screen snapshot via Qt. Requires macOS Screen Recording "
            "permission. No continuous capture or desktop mapping.",
        )
    if platform == "win32":
        return CaptureCapability(
            "qt-screen", True, "screen-image",
            "Explicit Windows screen snapshot via Qt. Captures the selected screen. "
            "No continuous capture or desktop mapping.",
        )
    return CaptureCapability(
        "unavailable", False, "none",
        "Native screen capture is not implemented on this platform. "
        "Use an explicitly opened local image instead.",
    )


@dataclass(frozen=True)
class CaptureFrame:
    image: Any
    request_id: int
    backend: str
    scope: str = "portal-returned-image"
    # Deliberately no global origin, target-window identity or DPR inference.


class CaptureOperation(Protocol):
    def start(self) -> None: ...
    def cancel(self) -> None: ...


Result = Callable[[str, Any], None]
Factory = Callable[[Result], CaptureOperation]


class CaptureSession:
    """One request per explicit UI action, with cancellation and stale rejection.

    `user_initiated` is a host contract, not a security boundary: bind request()
    only to an explicit capture command, never a startup hook or recurring timer.
    A new request or cancellation drops this session's previous image reference.
    The host must also clear its canvas/derived OCR on every non-ready event.
    """

    def __init__(self, factory: Factory, on_change: Callable[[str], None],
                 capability: CaptureCapability | None = None):
        self.capability = capability or platform_capability()
        self._factory = factory
        self._on_change = on_change
        self._operation: CaptureOperation | None = None
        self._serial = 0
        self._closed = False
        self.state = "idle"
        self.message = ""
        self.frame: CaptureFrame | None = None

    def request(self, *, user_initiated: bool = False) -> bool:
        if self._closed or self.state == "pending" or not user_initiated:
            return False
        self._serial += 1
        serial = self._serial
        self.frame = None
        if not self.capability.implemented:
            self.message = self.capability.detail
            self._notify("unavailable")
            return False
        self.message = "Waiting for the desktop screenshot request"
        self._notify("pending")
        if self._closed or serial != self._serial or self.state != "pending":
            return False
        operation = None
        try:
            operation = self._factory(lambda outcome, value=None: self._complete(serial, outcome, value))
            # Factory construction must not start capture or invoke callbacks.
            self._operation = operation
            operation.start()
        except Exception as error:
            self._complete(serial, "failed", str(error))
            if operation is not None:
                try:
                    operation.cancel()
                except Exception:
                    pass
        return True

    def cancel(self) -> None:
        if self._closed:
            return
        self._serial += 1  # Invalidate before cancel, which can emit synchronously.
        operation, self._operation = self._operation, None
        self.frame = None
        self.message = "Screenshot request cancelled"
        try:
            if operation is not None:
                operation.cancel()
        except Exception:
            # Local invalidation still holds if the remote Close call fails.
            self.message = "Cancelled locally; the desktop dialog may need closing"
        self._notify("cancelled")

    def close(self) -> None:
        if self._closed:
            return
        # Become terminal before backend cancellation or observer notification:
        # either can synchronously call request()/close() again.
        self._closed = True
        self._serial += 1
        operation, self._operation = self._operation, None
        self.frame = None
        self.state = "closed"
        self.message = "Screenshot session closed"
        try:
            if operation is not None:
                operation.cancel()
        except Exception:
            self.message = "Closed locally; the desktop dialog may need closing"
        self._notify("closed")

    def _complete(self, serial: int, outcome: str, value: Any) -> None:
        if self._closed or serial != self._serial or self.state != "pending":
            return
        self._operation = None
        if outcome == "image" and value is not None:
            self.frame = CaptureFrame(value, serial, self.capability.backend, self.capability.scope)
            self.message = "Frozen screenshot ready; select pixels before OCR"
            self._notify("ready")
        else:
            self.frame = None
            self.message = str(value or ("Screenshot request cancelled" if outcome == "cancelled" else "Screenshot request failed"))
            self._notify("cancelled" if outcome == "cancelled" else "failed")

    def _notify(self, state: str) -> None:
        self.state = state
        self._on_change(state)


class PortalScreenshotOperation:
    """Lazy adapter for existing asynchronous Qt portal code, no fallback.

    Create and start on the Qt GUI thread. Request interactive UI as a hint;
    the portal may return a full desktop, not just the floating spellcursor region.
    """

    def __init__(self, result: Result, *, parent=None, parent_window: str = ""):
        self._result = result
        self._parent = parent
        self._parent_window = parent_window
        self._capture = None
        self._finished = False

    def start(self) -> None:
        if self._finished or self._capture is not None:
            raise RuntimeError("Screenshot operations are single-use")
        from spellcursor.capture.portal import PortalCapture
        capture = self._capture = PortalCapture(parent=self._parent)
        capture.image_ready.connect(lambda image: self._finish("image", image))
        capture.cancelled.connect(lambda: self._finish("cancelled", None))
        capture.failed.connect(lambda message: self._finish("failed", message))
        capture.cleanup_finished.connect(self._cleanup_finished)
        capture.capture(self._parent_window)

    def cancel(self) -> None:
        if self._finished:
            return
        capture = self._capture
        try:
            if capture is not None:
                capture.cancel()
        finally:
            self._finish("cancelled", None)
        if capture is not None:
            # Local invalidation is immediate, but asynchronous Close cannot
            # promise the desktop chooser has gone away (including on exit).
            raise RuntimeError("Cancelled locally; the desktop dialog may need closing")

    def _finish(self, outcome: str, value: Any) -> None:
        if self._finished:
            return
        self._finished = True
        self._result(outcome, value)

    def _cleanup_finished(self) -> None:
        capture, self._capture = self._capture, None
        if capture is not None:
            capture.deleteLater()


def x11_capability() -> CaptureCapability:
    """Read-only eligibility check. Never capture or replace a denied portal."""
    import os
    try:
        from qtpy.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        eligible = (sys.platform.startswith('linux') and app is not None
                    and app.platformName() == 'xcb'
                    and os.environ.get('XDG_SESSION_TYPE', '').lower() != 'wayland'
                    and not os.environ.get('WAYLAND_DISPLAY')
                    and len(app.screens()) == 1)
    except (ImportError, RuntimeError):
        eligible = False
    return CaptureCapability(
        'x11-full-desktop', eligible, 'full-x11-screen',
        'Explicit full-desktop screenshot through X11, without a system picker. '
        'Captures all visible content on the one connected screen. No continuous capture.'
        if eligible else 'X11 capture requires a native xcb/X11 session with exactly one screen. '
        'Wayland, offscreen and multiple-screen sessions are not supported by this backend.',
    )


class X11ScreenshotOperation:
    """Explicit single-screen X11 root capture. Never selected as a fallback."""
    def __init__(self, result: Result, *, delay_ms: int = 200):
        self._result = result
        self._delay_ms = delay_ms
        self._started = False
        self._finished = False

    def start(self) -> None:
        if self._started or self._finished:
            raise RuntimeError('Screenshot operations are single-use')
        self._started = True
        from qtpy.QtCore import QTimer
        capability = x11_capability()
        if not capability.implemented:
            self._finish('failed', capability.detail)
            return
        # Lets the explicitly initiated host hide its own control first.
        QTimer.singleShot(self._delay_ms, self._capture)

    def _capture(self) -> None:
        if self._finished:
            return
        capability = x11_capability()
        if not capability.implemented:
            self._finish('failed', capability.detail)
            return
        from qtpy.QtGui import QGuiApplication
        try:
            screen = QGuiApplication.screens()[0]
            size = screen.size()
            if size.width() * size.height() * screen.devicePixelRatio() ** 2 > 100_000_000:
                raise ValueError('Desktop exceeds the screenshot pixel limit')
            # Window zero means the full X11 screen, not a confidential window.
            image = screen.grabWindow(0).toImage()
            if image.isNull():
                raise ValueError('X11 returned an empty desktop screenshot')
            self._finish('image', image)
        except (RuntimeError, ValueError) as error:
            self._finish('failed', str(error))

    def cancel(self) -> None:
        self._finish('cancelled', None)

    def _finish(self, outcome: str, value: Any) -> None:
        if self._finished:
            return
        self._finished = True
        self._result(outcome, value)


def qt_screen_capability(platform: str | None = None) -> CaptureCapability:
    """Universal Qt screen-grab eligibility for macOS, Windows, and compatible desktop sessions."""
    platform = sys.platform if platform is None else platform
    try:
        from qtpy.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        screens = list(app.screens()) if app is not None else []
        eligible = app is not None and bool(screens)
    except (ImportError, RuntimeError):
        eligible = False
    return CaptureCapability(
        "qt-screen",
        eligible,
        "screen-image",
        "Explicit single-frame screen snapshot through Qt for macOS, Windows, or X11. "
        "No continuous capture or desktop coordinate mapping."
        if eligible else "No active Qt display screen is available for screen snapshot capture.",
    )


class QtScreenSnapshotOperation:
    """Cross-platform one-shot Qt screen snapshot (macOS, Windows, and X11)."""

    def __init__(self, result: Result, *, screen_index: int = 0, delay_ms: int = 150):
        self._result = result
        self._screen_index = screen_index
        self._delay_ms = delay_ms
        self._started = False
        self._finished = False
        self._timer = None

    def start(self) -> None:
        if self._started or self._finished:
            raise RuntimeError("Screenshot operations are single-use")
        self._started = True
        capability = qt_screen_capability()
        if not capability.implemented:
            self._finish("failed", capability.detail)
            return
        from qtpy.QtCore import QTimer
        timer = self._timer = QTimer(singleShot=True, interval=self._delay_ms)
        timer.timeout.connect(self._capture)
        timer.start()

    def _capture(self) -> None:
        if self._finished:
            return
        from qtpy.QtGui import QGuiApplication
        try:
            screens = list(QGuiApplication.screens())
            if not screens or not 0 <= self._screen_index < len(screens):
                raise ValueError("Selected display screen is unavailable")
            screen = screens[self._screen_index]
            size = screen.size()
            if size.width() <= 0 or size.height() <= 0 or size.width() * size.height() * screen.devicePixelRatio() ** 2 > 100_000_000:
                raise ValueError("Screen exceeds the supported screenshot pixel limit")
            image = screen.grabWindow(0).toImage()
            if image.isNull():
                raise ValueError("Qt returned an empty screen snapshot")
            self._finish("image", image)
        except (RuntimeError, ValueError) as error:
            self._finish("failed", str(error))

    def cancel(self) -> None:
        self._finish("cancelled", None)

    def _finish(self, outcome: str, value: Any) -> None:
        if self._finished:
            return
        self._finished = True
        timer, self._timer = self._timer, None
        if timer is not None:
            timer.stop()
            timer.deleteLater()
        self._result(outcome, value)
