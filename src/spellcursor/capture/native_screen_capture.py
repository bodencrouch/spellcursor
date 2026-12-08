"""An explicit Qt 6 screen stream, stopped after one bounded image.

Import and construction are inert. Create, start and cancel on the GUI thread.
Eligibility is not a permission check or a promise that a capture backend works.
Spellcursor uses no audio, recorder, saved frames/tokens, fallback, or desktop mapping.
System permission retention remains controlled by Qt and the operating system.
"""
from __future__ import annotations

import math
import os
import sys

from spellcursor.capture.screen_capture import CaptureCapability, Result


_MAX_DIMENSION = 16_384
_MAX_PIXELS = 32_000_000


def _qt6_application():
    # Do not import QtMultimedia on a Qt 5 installation. In particular, merely
    # importing this module must not change the binding selected by the host.
    from qtpy import PYQT6, PYSIDE6
    if not (PYQT6 or PYSIDE6):
        raise RuntimeError("Native snapshots require a Qt 6 binding; the current binding is Qt 5.")
    from qtpy.QtCore import qVersion
    from qtpy.QtGui import QGuiApplication
    version = tuple(int(part) for part in qVersion().split(".")[:3])
    if version < (6, 5, 2):
        raise RuntimeError("Native snapshots require Qt 6.5.2 or newer.")
    app = QGuiApplication.instance()
    if app is None or not isinstance(app, QGuiApplication):
        raise RuntimeError("Native snapshots require a running Qt GUI application.")
    return app


def _platform_uses_picker(app) -> bool:
    return sys.platform.startswith("linux") and app.platformName().startswith("wayland")


def native_uses_portal_picker() -> bool:
    """Whether Qt would use an OS source chooser; eligibility is checked separately."""
    try:
        return _platform_uses_picker(_qt6_application())
    except (ImportError, RuntimeError, ValueError, AttributeError):
        return False


def native_screen_capability() -> CaptureCapability:
    """Inspect API/platform eligibility without creating or starting any capture."""
    portal = False
    try:
        app = _qt6_application()
        platform = app.platformName()
        portal = _platform_uses_picker(app)
        if portal:
            # Qt's pending ScreenCast request is not reliably closed by stop()
            # or destruction. Late OS approval can create an unclosed session.
            # Keep this path unavailable until that lifecycle is controllable.
            raise RuntimeError(
                "Native Wayland snapshots are disabled because Qt cannot confirm "
                "closure of a pending screen chooser on cancellation. "
                "Use Desktop portal (system-managed screenshot) instead.")
        if sys.platform.startswith("linux"):
            if platform == "xcb":
                if (os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
                        or os.environ.get("WAYLAND_DISPLAY")
                        or os.environ.get("WAYLAND_SOCKET")):
                    raise RuntimeError(
                        "Native snapshots cannot use xcb/XWayland in a Wayland session. "
                        "Use Desktop portal (system-managed screenshot) instead.")
                # Even QT_SCREEN_CAPTURE_BACKEND=x11 can fall through to
                # PipeWire when Qt was built without xlib. The public API does
                # not expose the actual backend before capture starts.
                raise RuntimeError(
                    "Native Linux snapshots are disabled because Qt can silently "
                    "select another capture backend. Source selection and cancellation "
                    "cannot yet be verified. Choose Desktop portal or Full X11 desktop "
                    "as a separate, explicit capture method.")
            elif not portal:
                raise RuntimeError("Native snapshots require the native X11 or Wayland Qt platform.")
        elif sys.platform == "darwin":
            if platform != "cocoa":
                raise RuntimeError("Native snapshots on macOS require the Cocoa Qt platform.")
        elif sys.platform == "win32":
            if platform != "windows":
                raise RuntimeError("Native snapshots on Windows require the Windows Qt platform.")
        else:
            raise RuntimeError("Native snapshots are implemented only for desktop Linux, macOS and Windows.")
        if os.environ.get("QT_MEDIA_BACKEND", "") not in ("", "ffmpeg"):
            raise RuntimeError(
                "Native snapshots require Qt's FFmpeg multimedia backend. "
                "The conflicting QT_MEDIA_BACKEND override is unchanged.")
        if os.environ.get("QT_SCREEN_CAPTURE_BACKEND", ""):
            raise RuntimeError(
                "Native snapshots cannot verify the chosen source with a "
                "QT_SCREEN_CAPTURE_BACKEND override. The override is unchanged.")
        # Class imports alone do not instantiate a device or open a stream.
        from qtpy.QtMultimedia import QMediaCaptureSession, QScreenCapture, QVideoFrame, QVideoSink
        if not all((hasattr(QMediaCaptureSession, "setScreenCapture"),
                    hasattr(QMediaCaptureSession, "setVideoSink"),
                    hasattr(QScreenCapture, "start"),
                    hasattr(QScreenCapture, "stop"),
                    hasattr(QVideoFrame, "toImage"),
                    hasattr(QVideoSink, "setVideoFrame"))):
            raise RuntimeError("The selected Qt 6 installation lacks the native screen snapshot APIs.")
        if not portal and not app.screens():
            raise RuntimeError("No native screen is available to select.")
    except (ImportError, RuntimeError, ValueError, AttributeError, OSError) as error:
        return CaptureCapability("native-screen", False, "none", str(error))
    return CaptureCapability(
        "native-screen", True,
        "portal-selected-image" if portal else "selected-screen-image",
        ("The system chooser selects the source. " if portal else
         "Choose one full screen explicitly. ")
        + "Qt temporarily opens a screen stream, copies one frame and stops. "
        "Eligibility only: FFmpeg, system permissions and capture services must work at runtime. "
        "No audio, saving or desktop-coordinate mapping.",
    )


def _bounded_size(width: int, height: int) -> bool:
    return (0 < width <= _MAX_DIMENSION and 0 < height <= _MAX_DIMENSION
            and width * height <= _MAX_PIXELS)


class NativeScreenScreenshotOperation:
    """Single-use operation implementing the existing ``Result`` callback contract.

    Outside native Wayland, ``screen`` must be the exact QScreen selected by the
    user. A removed, replaced, moved, resized or rescaled screen fails closed,
    including changes to logical or physical DPI on either axis.
    Native Linux is currently disabled: the public Qt API cannot prove the actual
    backend, and its pending Wayland chooser cannot be reliably closed. No QScreen
    is ever set for a Wayland portal source.
    """

    def __init__(self, result: Result, screen=None, parent=None, timeout_ms: int = 60_000):
        if not callable(result):
            raise TypeError("A screenshot result callback is required")
        if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or not 0 < timeout_ms <= 60_000:
            raise ValueError("Native snapshot timeout must be between 1 and 60,000 milliseconds")
        self._result = result
        self._screen = screen
        self._parent = parent
        self._timeout_ms = timeout_ms
        self._started = False
        self._finished = False
        self._converting = False
        self._portal = False
        self._screen_signature = None
        self._app = None
        self._receiver = None
        self._capture = None
        self._session = None
        self._sink = None
        self._timer = None
        self._frame_type = None
        self._no_error = None
        self._connections = []

    def start(self) -> None:
        if self._started or self._finished:
            raise RuntimeError("Screenshot operations are single-use")
        self._started = True
        try:
            self._start()
        except Exception as error:
            if self._finished:
                raise  # Do not swallow an exception raised by the result callback.
            self._finish("failed", str(error))

    def _start(self) -> None:
        capability = native_screen_capability()
        if not capability.implemented:
            self._finish("failed", capability.detail)
            return
        from qtpy.QtCore import QObject, QThread, QTimer, Qt, Slot
        from qtpy.QtMultimedia import QMediaCaptureSession, QScreenCapture, QVideoFrame, QVideoSink
        app = self._app = _qt6_application()
        if QThread.currentThread() != app.thread():
            raise RuntimeError("Native screen snapshots must start on the Qt GUI thread.")
        self._portal = _platform_uses_picker(app)
        if self._portal:
            if self._screen is not None:
                raise RuntimeError("Wayland snapshots must select the source in the system chooser, not a QScreen.")
        else:
            self._screen_signature = self._current_screen_signature()

        class Receiver(QObject):
            # Keep a pending request alive until its timeout/cancel, even if a
            # caller drops its Python reference while Qt still owns the receiver.
            operation = None

            # Real QObject slots keep backend notifications on the GUI thread.
            @Slot(QVideoFrame)
            def frame(self, frame):
                owner = self.operation
                if owner is not None:
                    owner._receive_frame(frame)

            @Slot(QScreenCapture.Error, str)
            def error(self, code, message):
                owner = self.operation
                if owner is not None and code != owner._no_error:
                    owner._finish("failed", message or "Native screen capture failed.")

            @Slot()
            def timeout(self):
                owner = self.operation
                if owner is not None:
                    owner._finish("failed", "Native screen snapshot timed out.")

            @Slot()
            def cancel(self):
                owner = self.operation
                if owner is not None:
                    owner.cancel()

            @Slot()
            def source_changed(self):
                owner = self.operation
                if owner is not None and not owner._finished:
                    try:
                        owner._validate_screen()
                    except (RuntimeError, ValueError) as error:
                        owner._finish("failed", str(error))

            @Slot()
            def source_destroyed(self):
                owner = self.operation
                if owner is not None:
                    owner._finish("failed", "The selected screen was removed; choose a screen again.")

        receiver = self._receiver = Receiver(self._parent)
        receiver.operation = self
        self._frame_type = QVideoFrame
        self._no_error = QScreenCapture.Error.NoError
        capture = self._capture = QScreenCapture(receiver)
        session = self._session = QMediaCaptureSession(receiver)
        sink = self._sink = QVideoSink(receiver)
        timer = self._timer = QTimer(receiver)
        timer.setSingleShot(True)
        timer.setInterval(self._timeout_ms)
        self._connect(timer.timeout, receiver.timeout)
        self._connect(capture.errorOccurred, receiver.error)
        self._connect(sink.videoFrameChanged, receiver.frame, Qt.ConnectionType.QueuedConnection)
        self._connect(app.aboutToQuit, receiver.cancel)
        if self._parent is not None:
            self._connect(self._parent.destroyed, receiver.cancel)
        if not self._portal:
            self._connect(app.screenAdded, receiver.source_changed)
            self._connect(app.screenRemoved, receiver.source_changed)
            self._connect(self._screen.destroyed, receiver.source_destroyed)
            self._connect(self._screen.geometryChanged, receiver.source_changed)
            self._connect(self._screen.logicalDotsPerInchChanged, receiver.source_changed)
            self._connect(self._screen.physicalDotsPerInchChanged, receiver.source_changed)
            capture.setScreen(self._screen)
            if self._finished:
                return
            self._connect(capture.screenChanged, receiver.source_changed)
            self._validate_screen()
        session.setScreenCapture(capture)
        if self._finished:
            return
        session.setVideoSink(sink)
        if self._finished:
            return
        self._validate_screen()
        timer.start()
        capture.start()  # The only operation that starts capture; never retried.

    def _connect(self, signal, slot, connection_type=None) -> None:
        if connection_type is None:
            signal.connect(slot)
        else:
            signal.connect(slot, connection_type)
        self._connections.append((signal, slot))

    def _current_screen_signature(self):
        screen = self._screen
        screens = self._app.screens() if self._app is not None else []
        if screen is None or not any(item is screen for item in screens):
            raise RuntimeError("The explicitly selected screen is unavailable; choose a screen again.")
        if (sys.platform.startswith("linux") and self._app.platformName() == "xcb"
                and len(screens) != 1):
            raise RuntimeError("The X11 screen layout changed; native capture requires exactly one screen.")
        geometry = screen.geometry()
        dpr = float(screen.devicePixelRatio())
        dpi = (float(screen.logicalDotsPerInchX()), float(screen.logicalDotsPerInchY()),
               float(screen.physicalDotsPerInchX()), float(screen.physicalDotsPerInchY()))
        if (geometry.isEmpty()
                or any(not math.isfinite(value) or value <= 0 for value in (dpr, *dpi))):
            raise RuntimeError("The selected screen has invalid geometry, scale or DPI.")
        # Keep both axes: a change can leave Qt's average DPI unchanged.
        return (geometry.x(), geometry.y(), geometry.width(), geometry.height(), dpr, *dpi)

    def _validate_screen(self) -> None:
        if self._portal:
            return  # Never infer portal source identity or desktop coordinates.
        if self._current_screen_signature() != self._screen_signature:
            raise RuntimeError("The selected screen's geometry, scale or DPI changed; choose the screen again.")
        if self._capture is not None and self._capture.screen() is not self._screen:
            raise RuntimeError("The native capture source changed; no replacement screen will be captured.")

    def _receive_frame(self, frame) -> None:
        if self._finished or self._converting:
            return
        try:
            if not frame.isValid():
                return  # Empty notifications are not image results; the timeout remains active.
            self._converting = True
            self._validate_screen()
            if not _bounded_size(frame.width(), frame.height()):
                raise ValueError("Native frame exceeds 16,384 pixels per side or 32 megapixels.")
            image = frame.toImage()
            if self._finished:
                return
            if image.isNull() or not _bounded_size(image.width(), image.height()):
                raise ValueError("Native frame conversion returned an empty or oversized image.")
            # A detached copy must outlive both the video frame and capture backend.
            image = image.copy()
            if image.isNull() or not _bounded_size(image.width(), image.height()):
                raise ValueError("The native screen image could not be copied within the size limit.")
            self._validate_screen()
        except Exception as error:
            self._finish("failed", str(error))
            return
        self._finish("image", image)

    def cancel(self) -> None:
        self._finish("cancelled", None)

    def _finish(self, outcome: str, value) -> None:
        if self._finished:
            return
        # Invalidate before stop/detach: these actions can emit signals immediately.
        self._finished = True
        cleanup_errors = self._cleanup()
        if outcome == "image" and not cleanup_errors:
            try:
                self._validate_screen()
            except (RuntimeError, ValueError) as error:
                outcome, value = "failed", str(error)
        if cleanup_errors:
            outcome, value = "failed", "Native capture cleanup could not be confirmed: " + "; ".join(cleanup_errors)
        result, self._result = self._result, None
        self._screen = self._parent = self._app = None
        self._screen_signature = self._frame_type = self._no_error = None
        if result is not None:
            result(outcome, value)

    def _cleanup(self) -> list[str]:
        errors = []
        connections, self._connections = self._connections, []
        for signal, slot in connections:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass  # A destroyed sender already has no connection.
        timer, self._timer = self._timer, None
        capture, self._capture = self._capture, None
        session, self._session = self._session, None
        sink, self._sink = self._sink, None
        receiver, self._receiver = self._receiver, None
        if receiver is not None:
            receiver.operation = None

        def attempt(label, action):
            try:
                action()
            except Exception as error:
                errors.append(f"{label}: {error}")

        if timer is not None:
            attempt("timeout stop", timer.stop)
        if capture is not None:
            attempt("stream stop", capture.stop)
            try:
                if capture.isActive():
                    errors.append("the stream still reports itself active")
            except RuntimeError as error:
                errors.append(f"stream stop verification: {error}")
        if session is not None:
            attempt("source detach", lambda: session.setScreenCapture(None))
            attempt("sink detach", lambda: session.setVideoSink(None))
        if sink is not None:
            attempt("frame clear", lambda: sink.setVideoFrame(self._frame_type()))
        if receiver is not None:
            from qtpy.QtCore import QCoreApplication, QEvent
            # This dedicated receiver handles only this request. Drop queued
            # frame deliveries as well as the sink's current frame before publish.
            attempt("queued frame clear", lambda: QCoreApplication.removePostedEvents(receiver, QEvent.Type.MetaCall))
            attempt("capture object disposal", receiver.deleteLater)
        return errors
