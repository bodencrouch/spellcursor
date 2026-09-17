from pathlib import Path
import gc

import pytest
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from spellcursor.capture import PortalCapture, _PortalRequest, load_local_image

APP = QApplication.instance() or QApplication([])


class FakeBus:
    def disconnect(self, *_args):
        return True


class DisconnectedBus:
    def isConnected(self):
        return False


def active_capture():
    capture = PortalCapture(bus=FakeBus())
    operation = _PortalRequest(capture, "/request", 60_000)
    capture._operation = operation
    return capture, operation


def test_local_image_accepts_file_uri_and_rejects_remote_or_malformed(tmp_path: Path) -> None:
    path = tmp_path / "screen.png"
    assert QImage(8, 6, QImage.Format_RGB32).save(str(path))
    assert load_local_image(path.as_uri()).size().toTuple() == (8, 6)
    with pytest.raises(ValueError, match="non-local"):
        load_local_image("https://example.test/screen.png")
    broken = tmp_path / "broken.png"
    broken.write_text("not pixels")
    with pytest.raises(ValueError, match="invalid dimensions"):
        load_local_image(broken.as_uri())


def test_success_cancel_failure_and_late_response_terminate_once(tmp_path: Path) -> None:
    path = tmp_path / "screen.png"
    assert QImage(3, 2, QImage.Format_RGB32).save(str(path))

    capture, operation = active_capture()
    events = []
    capture.image_ready.connect(lambda image: events.append(("image", image.width())))
    capture.cancelled.connect(lambda: events.append(("cancel", None)))
    capture.failed.connect(lambda error: events.append(("error", error)))
    capture._response(operation, 0, {"uri": path.as_uri()})
    capture._response(operation, 2, {})
    assert events == [("image", 3)]

    capture, operation = active_capture()
    capture.cancelled.connect(lambda: events.append(("cancel", None)))
    capture._finish(operation, "cancelled")
    capture._finish(operation, "failed", "late timeout")
    assert events[-1] == ("cancel", None)
    assert events.count(("cancel", None)) == 1

    capture, operation = active_capture()
    errors = []
    capture.failed.connect(errors.append)
    capture._finish(operation, "failed", "Screenshot request timed out")
    capture._finish(operation, "failed", "late bus error")
    assert errors == ["Screenshot request timed out"]


def test_clear_equivalent_cancel_drops_late_image(tmp_path: Path) -> None:
    path = tmp_path / "screen.png"
    assert QImage(2, 2, QImage.Format_RGB32).save(str(path))
    capture, operation = active_capture()
    images = []
    capture.image_ready.connect(images.append)
    capture._finish(operation, "cancelled")
    capture._response(operation, 0, {"uri": path.as_uri()})
    assert images == []


def test_cancel_restart_rejects_old_response_and_timeout(tmp_path: Path) -> None:
    path = tmp_path / "old.png"
    assert QImage(2, 2, QImage.Format_RGB32).save(str(path))
    capture, old = active_capture()
    events = []
    capture.image_ready.connect(lambda _image: events.append("image"))
    capture.failed.connect(lambda _message: events.append("failed"))
    capture._finish(old, "cancelled")
    current = _PortalRequest(capture, "/new-request", 60_000)
    capture._operation = current

    capture._response(old, 0, {"uri": path.as_uri()})
    capture._timed_out(old)

    assert capture._operation is current
    assert events == []


def test_timeout_closes_active_portal_request(monkeypatch) -> None:
    capture, operation = active_capture()
    closed = []
    errors = []
    monkeypatch.setattr(capture, "_close", lambda request: closed.append(request))
    capture.failed.connect(errors.append)
    capture._timed_out(operation)
    capture._timed_out(operation)
    assert closed == [operation]
    assert errors == ["Screenshot request timed out"]


def test_missing_session_bus_fails_once() -> None:
    capture = PortalCapture(bus=DisconnectedBus())
    errors = []
    capture.failed.connect(errors.append)
    capture.capture()
    assert errors == ["Screenshot portal is unavailable"]


def test_finished_request_receivers_survive_full_deferred_delete_drain() -> None:
    for index in range(20):
        capture, operation = active_capture()
        capture._finish(operation, "cancelled")
        del operation, capture
    gc.collect()
    QTest.qWait(20)
    APP.processEvents()
