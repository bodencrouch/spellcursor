"""Asynchronous, user-approved screenshot capture through XDG Desktop Portal."""

from __future__ import annotations

import re
import uuid
import weakref
from pathlib import Path
from urllib.parse import unquote, urlparse

from qtpy.QtCore import QObject, QTimer, Signal, Slot
from qtpy.QtGui import QImage, QImageReader

try:
    from qtpy.QtDBus import QDBusConnection, QDBusInterface, QDBusPendingCallWatcher
except ImportError:  # QtDBus is optional on platforms without XDG Desktop Portal.
    QDBusConnection = QDBusInterface = QDBusPendingCallWatcher = None


class _PortalRequest(QObject):
    def __init__(self, owner, path: str, timeout_ms: int) -> None:
        super().__init__(owner)
        self._owner = weakref.ref(owner)
        self.path = path
        self.watcher = None
        self.timer = QTimer(self, singleShot=True, interval=timeout_ms)
        self.timer.timeout.connect(self.timed_out)

    @Slot()
    def timed_out(self) -> None:
        owner = self._owner()
        if owner is not None:
            owner._timed_out(self)

    def watcher_finished(self, watcher) -> None:
        owner = self._owner()
        if owner is not None:
            owner._call_finished(self, watcher)

    @Slot("uint", "QVariantMap")
    def response(self, code: int, results: dict) -> None:
        owner = self._owner()
        if owner is not None:
            owner._response(self, code, results)


class PortalCapture(QObject):
    image_ready = Signal(QImage)
    cancelled = Signal()
    failed = Signal(str)

    def __init__(self, *, timeout_ms: int = 60_000, bus=None, parent=None) -> None:
        super().__init__(parent)
        self._bus = bus or (QDBusConnection.sessionBus() if QDBusConnection else None)
        self._timeout_ms = timeout_ms
        self._operation: _PortalRequest | None = None

    def capture(self, parent_window: str = "") -> None:
        if self._operation is not None:
            return
        if QDBusConnection is None:
            self.failed.emit("Screenshot portal is unavailable in this Qt backend")
            return
        if not self._bus.isConnected():
            self.failed.emit("Screenshot portal is unavailable")
            return
        token = f"lens_{uuid.uuid4().hex}"
        sender = re.sub(r"[^A-Za-z0-9_]", "_", self._bus.baseService().lstrip(":"))
        operation = _PortalRequest(self, f"/org/freedesktop/portal/desktop/request/{sender}/{token}", self._timeout_ms)
        self._operation = operation
        connected = self._connect(operation)
        interface = QDBusInterface("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                                   "org.freedesktop.portal.Screenshot", self._bus)
        if not connected or not interface.isValid():
            self._finish(operation, "failed", "Screenshot portal is unavailable")
            return
        call = interface.asyncCallWithArgumentList(
            "Screenshot", [parent_window, {"handle_token": token, "interactive": True}],
        )
        operation.watcher = QDBusPendingCallWatcher(call, operation)
        operation.watcher.finished.connect(operation.watcher_finished)
        operation.timer.start()

    def cancel(self) -> None:
        operation = self._operation
        if operation is None:
            return
        self._close(operation)
        self._finish(operation, "cancelled")

    def _connect(self, operation: _PortalRequest) -> bool:
        return self._bus.connect("org.freedesktop.portal.Desktop", operation.path,
                                 "org.freedesktop.portal.Request", "Response", operation,
                                 "1response(uint,QVariantMap)")

    def _disconnect(self, operation: _PortalRequest) -> None:
        self._bus.disconnect("org.freedesktop.portal.Desktop", operation.path,
                             "org.freedesktop.portal.Request", "Response", operation,
                             "1response(uint,QVariantMap)")

    def _close(self, operation: _PortalRequest) -> None:
        QDBusInterface("org.freedesktop.portal.Desktop", operation.path,
                       "org.freedesktop.portal.Request", self._bus).asyncCall("Close")

    def _timed_out(self, operation: _PortalRequest) -> None:
        if operation is not self._operation:
            return
        self._close(operation)
        self._finish(operation, "failed", "Screenshot request timed out")

    def _call_finished(self, operation: _PortalRequest, watcher) -> None:
        if operation is not self._operation:
            watcher.deleteLater()
            return
        if watcher.isError():
            self._finish(operation, "failed", f"Screenshot request failed: {watcher.error().message()}")
        else:
            arguments = watcher.reply().arguments()
            returned_path = arguments[0].path() if arguments and hasattr(arguments[0], "path") else ""
            if not returned_path.startswith("/org/freedesktop/portal/desktop/request/"):
                self._finish(operation, "failed", "Screenshot portal returned an invalid request handle")
            elif returned_path != operation.path:
                self._disconnect(operation)
                operation.path = returned_path
                if not self._connect(operation):
                    self._finish(operation, "failed", "Screenshot portal response could not be monitored")
        watcher.deleteLater()
        operation.watcher = None

    def _response(self, operation: _PortalRequest, response: int, results: dict) -> None:
        if operation is not self._operation:
            return
        if response != 0:
            self._finish(operation, "cancelled" if response == 1 else "failed", "Screenshot request was denied")
            return
        try:
            image = load_local_image(results.get("uri", ""))
        except ValueError as error:
            self._finish(operation, "failed", str(error))
            return
        self._finish(operation, "image", image)

    def _finish(self, operation: _PortalRequest, result: str, value=None) -> None:
        if operation is not self._operation:
            return
        self._operation = None
        operation.timer.stop()
        self._disconnect(operation)
        operation.deleteLater()
        if result == "image":
            self.image_ready.emit(value)
        elif result == "cancelled":
            self.cancelled.emit()
        else:
            self.failed.emit(value)


def load_local_image(uri: str, *, max_pixels: int = 100_000_000) -> QImage:
    parsed = urlparse(str(uri))
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
        raise ValueError("Screenshot portal returned a non-local image URI")
    path = Path(unquote(parsed.path))
    reader = QImageReader(str(path))
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > max_pixels:
        raise ValueError("Screenshot image has invalid dimensions")
    image = reader.read()
    if image.isNull():
        raise ValueError(f"Screenshot image could not be decoded: {reader.errorString()}")
    return image
