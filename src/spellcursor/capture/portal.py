# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Asynchronous, user-approved screenshot capture through XDG Desktop Portal."""

from __future__ import annotations

from spellcursor.capture.qt_dbus import completed_reply

import os
import re
import stat
import uuid
import weakref
from urllib.parse import unquote, urlparse

from qtpy.QtCore import QByteArray, QBuffer, QIODevice, QObject, QTimer, Signal, Slot
from qtpy.QtGui import QImage, QImageReader

try:
    from qtpy.QtDBus import (QDBusConnection, QDBusMessage,
                            QDBusPendingCallWatcher)
except ImportError:  # QtDBus is optional on platforms without XDG Desktop Portal.
    QDBusConnection = QDBusMessage = QDBusPendingCallWatcher = None


_PORTAL = "org.freedesktop.portal.Desktop"
_ROOT = "/org/freedesktop/portal/desktop"
# Strong ownership is deliberately independent of widgets and adapter callbacks.
# Only one request may be live or draining in this process.
_active_capture = None
_cleanup_uncertain = False
_METHOD_TIMEOUT_MS = 120_000
_CONTROL_TIMEOUT_MS = 5_000


class _PortalRequest(QObject):
    def __init__(self, owner, path: str, timeout_ms: int) -> None:
        super().__init__(owner)
        self._owner = weakref.ref(owner)
        self.path = path
        self.service = ""
        self.watcher = None
        self.closes = set()
        self.terminal = False
        self.connected = False
        self.submitted = False
        self.validated = False
        self.response_value = None
        self.dispatching = False
        self.timer = QTimer(self, singleShot=True, interval=timeout_ms)
        self.timer.timeout.connect(self.timed_out)

    @Slot()
    def timed_out(self) -> None:
        owner = self._owner()
        if owner is not None:
            owner._terminate(self, "failed", "Screenshot request timed out; the desktop dialog may need closing")

    @Slot("uint", "QVariantMap")
    def response(self, code: int, results: dict) -> None:
        owner = self._owner()
        if owner is not None:
            owner._response(self, code, results)


class PortalCapture(QObject):
    image_ready = Signal(QImage)
    cancelled = Signal()
    failed = Signal(str)
    # Local resources have drained. This does not assert remote dismissal.
    cleanup_finished = Signal()

    def __init__(self, *, timeout_ms: int = 60_000, bus=None, parent=None) -> None:
        # A widget must never delete the pending Screenshot watcher.
        super().__init__(None)
        self._bus = bus or (QDBusConnection.sessionBus() if QDBusConnection else None)
        self._timeout_ms = timeout_ms
        self._operation: _PortalRequest | None = None
        if parent is not None:
            parent.destroyed.connect(self.cancel)

    def capture(self, parent_window: str = "") -> None:
        global _active_capture
        if self._operation is not None:
            return
        if _active_capture is not None or _cleanup_uncertain:
            self.failed.emit("Screenshot portal is still draining or its cleanup is unconfirmed; close any desktop dialog and restart Spellcursor")
            self.cleanup_finished.emit()
            return
        if QDBusConnection is None or not self._bus.isConnected():
            self.failed.emit("Screenshot portal is unavailable in this Qt backend")
            self.cleanup_finished.emit()
            return
        token = f"spellcursor_{uuid.uuid4().hex}"
        sender = re.sub(r"[^A-Za-z0-9_]", "_", self._bus.baseService().lstrip(":"))
        operation = _PortalRequest(self, f"{_ROOT}/request/{sender}/{token}", self._timeout_ms)
        self._operation = operation
        _active_capture = self
        operation.timer.start()
        # Activate first, then pin one unique owner. Never adopt a replacement.
        try:
            # Peer.Ping activates the well-known service without binding-
            # specific uint marshalling or a synchronous introspection call.
            self._request_call(operation, _PORTAL, _ROOT,
                               "org.freedesktop.DBus.Peer", "Ping", [],
                               _CONTROL_TIMEOUT_MS,
                               lambda watcher: self._activated(operation, watcher, token, parent_window))
        except Exception as error:
            self._terminate(operation, "failed", f"Screenshot portal activation failed: {error}")

    def _request_call(self, operation, service, path, interface, method, arguments, timeout, callback):
        message = QDBusMessage.createMethodCall(service, path, interface, method)
        message.setAutoStartService(True)
        message.setArguments(arguments)
        watcher = QDBusPendingCallWatcher(self._bus.asyncCall(message, timeout), operation)
        operation.watcher = watcher
        def finished(done):
            if operation.watcher is not done:
                return
            operation.watcher = None
            operation.dispatching = True
            try:
                callback(completed_reply(done))
            except Exception as error:
                self._terminate(operation, "failed", f"Screenshot portal failed: {error}")
            finally:
                operation.dispatching = False
                done.deleteLater()
                self._maybe_cleanup(operation)
        watcher.finished.connect(finished)

    def _activated(self, operation, watcher, token, parent_window):
        if operation.terminal:
            return
        if watcher.isError():
            self._terminate(operation, "failed", "Screenshot portal could not be activated")
            return
        self._request_call(operation, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                           "org.freedesktop.DBus", "GetNameOwner", [_PORTAL],
                           _CONTROL_TIMEOUT_MS,
                           lambda done: self._owner_ready(operation, done, token, parent_window))

    def _owner_ready(self, operation, watcher, token, parent_window):
        if operation.terminal:
            return
        args = watcher.reply().arguments() if not watcher.isError() else []
        service = args[0] if len(args) == 1 else ""
        if not isinstance(service, str) or not re.fullmatch(r":[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+", service):
            self._terminate(operation, "failed", "Screenshot portal owner could not be verified")
            return
        operation.service = service
        operation.connected = self._bus.connect(service, operation.path,
                                                "org.freedesktop.portal.Request", "Response", operation,
                                                "1response(uint,QVariantMap)")
        if not operation.connected:
            self._terminate(operation, "failed", "Screenshot portal response could not be monitored")
            return
        operation.submitted = True
        self._request_call(operation, service, _ROOT, "org.freedesktop.portal.Screenshot",
                           "Screenshot", [parent_window, {"handle_token": token, "interactive": True}],
                           _METHOD_TIMEOUT_MS, lambda done: self._call_finished(operation, done))

    @Slot()
    def cancel(self) -> None:
        if self._operation is not None:
            self._terminate(self._operation, "cancelled")

    def _disconnect(self, operation) -> None:
        if operation.connected:
            self._bus.disconnect(operation.service, operation.path,
                                 "org.freedesktop.portal.Request", "Response", operation,
                                 "1response(uint,QVariantMap)")
            operation.connected = False

    def _safe_handle(self, operation, path):
        prefix = operation.path.rsplit("/", 1)[0] + "/"
        return isinstance(path, str) and path.startswith(prefix) and bool(re.fullmatch(r"[A-Za-z0-9_]+", path[len(prefix):]))

    def _close(self, operation, path, *, final=False) -> None:
        global _cleanup_uncertain
        if not operation.submitted or not self._safe_handle(operation, path):
            return
        try:
            message = QDBusMessage.createMethodCall(operation.service, path, "org.freedesktop.portal.Request", "Close")
            watcher = QDBusPendingCallWatcher(self._bus.asyncCall(message, _CONTROL_TIMEOUT_MS), operation)
            operation.closes.add(watcher)
            def finished(done):
                global _cleanup_uncertain
                operation.closes.discard(done)
                # An early UnknownObject is expected when Screenshot has not
                # returned yet. Only the post-reply Close determines cleanup.
                if final and completed_reply(done).isError():
                    _cleanup_uncertain = True
                done.deleteLater()
                self._maybe_cleanup(operation)
            watcher.finished.connect(finished)
        except Exception:
            if final:
                _cleanup_uncertain = True

    def _call_finished(self, operation, watcher) -> None:
        global _cleanup_uncertain
        if watcher.isError():
            # NoReply/disconnect can mean the remote request was created even
            # though its reply is lost. Do not permit accumulating new requests.
            _cleanup_uncertain = True
            self._terminate(operation, "failed", "Screenshot request failed; remote cleanup is unconfirmed")
            self._close(operation, operation.path, final=True)
            return
        arguments = watcher.reply().arguments()
        returned_path = arguments[0].path() if len(arguments) == 1 and hasattr(arguments[0], "path") else ""
        if operation.terminal:
            # Close again even for the predicted path: the earlier Close may
            # have arrived before the portal registered its request object.
            self._close(operation, operation.path, final=True)
            if returned_path != operation.path and self._safe_handle(operation, returned_path):
                self._close(operation, returned_path, final=True)
            elif returned_path != operation.path:
                _cleanup_uncertain = True
            return
        if returned_path != operation.path:
            self._terminate(operation, "failed", "Screenshot portal returned an unexpected request handle")
            if self._safe_handle(operation, returned_path):
                self._close(operation, returned_path, final=True)
            else:
                _cleanup_uncertain = True
            return
        operation.validated = True
        if operation.response_value is not None:
            code, results = operation.response_value
            operation.response_value = None
            self._response(operation, code, results)

    def _response(self, operation, response, results) -> None:
        if operation is not self._operation or operation.terminal:
            return
        if not operation.validated:
            # Response may beat the method reply, but cannot authorize decoding
            # until the returned handle has been checked.
            if operation.response_value is None:
                operation.response_value = (response, results)
            return
        if response != 0:
            self._terminate(operation, "cancelled" if response == 1 else "failed", "Screenshot request was denied", close=False)
            return
        try:
            if not isinstance(results, dict):
                raise ValueError("Screenshot portal returned invalid image metadata")
            image = load_local_image(results.get("uri", ""))
        except (ValueError, TypeError, RuntimeError, MemoryError) as error:
            self._terminate(operation, "failed", str(error), close=False)
            return
        self._terminate(operation, "image", image, close=False)

    def _terminate(self, operation, result, value=None, *, close=True) -> None:
        if operation is not self._operation or operation.terminal:
            return
        operation.terminal = True
        operation.response_value = None
        operation.timer.stop()
        self._disconnect(operation)
        if close:
            self._close(operation, operation.path, final=operation.watcher is None)
        # Invalidate before user callbacks; the transport watcher stays alive.
        if result == "image":
            self.image_ready.emit(value)
        elif result == "cancelled":
            self.cancelled.emit()
        else:
            self.failed.emit(value)
        self._maybe_cleanup(operation)

    def _maybe_cleanup(self, operation) -> None:
        global _active_capture
        if (operation is not self._operation or not operation.terminal
                or operation.dispatching or operation.watcher is not None or operation.closes):
            return
        self._operation = None
        operation.deleteLater()
        if _active_capture is self:
            _active_capture = None
        self.cleanup_finished.emit()


def load_local_image(uri: str, *, max_pixels: int = 32_000_000) -> QImage:
    """Decode one bounded regular file, without reopening a mutable path.

    The portal owns any screenshot file it creates. Spellcursor neither deletes that
    file nor promises a hard decoder execution deadline on the GUI thread.
    """
    if not isinstance(uri, str) or not uri or len(uri) > 16_384:
        raise ValueError("Screenshot portal returned an invalid image URI")
    if type(max_pixels) is not int or not 0 < max_pixels <= 32_000_000:
        raise ValueError("Screenshot pixel limit must be between 1 and 32 megapixels")
    try:
        parsed = urlparse(uri)
        if (parsed.scheme != "file" or parsed.netloc not in ("", "localhost")
                or parsed.query or parsed.fragment):
            raise ValueError("Screenshot portal returned a non-local or ambiguous image URI")
        from urllib.request import url2pathname
        raw_path = unquote(parsed.path, errors="strict")
        if "\0" in raw_path:
            raise ValueError("Screenshot portal returned an invalid local image path")
        path = url2pathname(raw_path) if os.name == "nt" else raw_path
        if not os.path.isabs(path) or "\0" in path:
            raise ValueError("Screenshot portal returned an invalid local image path")
        limit = 64 * 1024 * 1024
        # Nonblocking open prevents a malicious FIFO from blocking before fstat on POSIX.
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
                raise ValueError("Screenshot must be a regular image file no larger than 64 MiB")
            data = source.read(limit + 1)
        if not data or len(data) > limit:
            raise ValueError("Screenshot file is empty or exceeds 64 MiB")
    except (OSError, UnicodeError) as error:
        raise ValueError("Screenshot image file could not be read") from error
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    if not buffer.open(QIODevice.ReadOnly):
        raise ValueError("Screenshot image buffer could not be opened")
    try:
        reader = QImageReader(buffer)
        if bytes(reader.format()).lower() not in (b"png", b"jpeg", b"bmp", b"webp", b"tiff"):
            raise ValueError("Screenshot portal returned an unsupported image format")
        size = reader.size()
        if (not size.isValid() or size.isEmpty() or max(size.width(), size.height()) > 16_384
                or size.width() * size.height() > max_pixels):
            raise ValueError("Screenshot exceeds 16,384 pixels per side or the pixel limit")
        reader.setAutoTransform(True)
        image = reader.read()
        if (image.isNull() or max(image.width(), image.height()) > 16_384
                or image.width() * image.height() > max_pixels
                or image.sizeInBytes() > 256 * 1024 * 1024):
            raise ValueError("Screenshot image is empty or exceeds the decoded size limit")
        return image
    finally:
        buffer.close()
