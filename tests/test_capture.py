# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Failure-mode and lifecycle tests for PortalCapture and local image decoding."""

from __future__ import annotations

import gc
import os
from pathlib import Path

import pytest
from qtpy.QtGui import QImage
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

import spellcursor.capture.portal as capture_module
from spellcursor.capture.portal import PortalCapture, _PortalRequest, load_local_image

APP = QApplication.instance() or QApplication([])


class FakeBus:
    def disconnect(self, *_args):
        return True


class DisconnectedBus:
    def isConnected(self):
        return False


@pytest.fixture(autouse=True)
def _reset_portal_globals():
    capture_module._active_capture = None
    capture_module._cleanup_uncertain = False
    yield
    capture_module._active_capture = None
    capture_module._cleanup_uncertain = False


def active_capture():
    capture = PortalCapture(bus=FakeBus())
    operation = _PortalRequest(capture, "/request/1/spellcursor_abc", 60_000)
    operation.validated = True
    capture._operation = operation
    capture_module._active_capture = capture
    return capture, operation


def test_local_image_accepts_file_uri_and_rejects_remote_symlink_dir_or_malformed(tmp_path: Path) -> None:
    path = tmp_path / "screen.png"
    assert QImage(8, 6, QImage.Format_RGB32).save(str(path))
    assert load_local_image(path.as_uri()).size().toTuple() == (8, 6)

    for bad_uri in ("https://example.test/screen.png", "http://localhost/screen.png", "", "file:///tmp/x?q=1"):
        with pytest.raises(ValueError):
            load_local_image(bad_uri)

    broken = tmp_path / "broken.png"
    broken.write_text("not pixels", encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported image format"):
        load_local_image(broken.as_uri())

    subdir = tmp_path / "dir.png"
    subdir.mkdir()
    with pytest.raises(ValueError, match="regular image file|could not be read"):
        load_local_image(subdir.as_uri())

    too_big = tmp_path / "big.png"
    assert QImage(16, 16, QImage.Format_RGB32).save(str(too_big))
    with pytest.raises(ValueError, match="pixel limit"):
        load_local_image(too_big.as_uri(), max_pixels=100)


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
    cancel_events = []
    capture.cancelled.connect(lambda: cancel_events.append(("cancel", None)))
    capture.failed.connect(lambda msg: cancel_events.append(("error", msg)))
    capture.cancel()
    operation.timed_out()
    assert cancel_events == [("cancel", None)]

    capture, operation = active_capture()
    errors = []
    capture.failed.connect(errors.append)
    operation.timed_out()
    operation.timed_out()
    assert len(errors) == 1 and "timed out" in errors[0]


def test_unvalidated_response_cannot_emit_until_handle_validated(tmp_path: Path) -> None:
    path = tmp_path / "screen.png"
    assert QImage(2, 2, QImage.Format_RGB32).save(str(path))
    capture = PortalCapture(bus=FakeBus())
    operation = _PortalRequest(capture, "/request/1/spellcursor_unval", 60_000)
    capture._operation = operation
    capture_module._active_capture = capture
    images = []
    capture.image_ready.connect(images.append)

    capture._response(operation, 0, {"uri": path.as_uri()})
    assert images == []
    assert operation.response_value == (0, {"uri": path.as_uri()})


def test_cancel_drops_late_image_and_preserves_subsequent_request(tmp_path: Path) -> None:
    path = tmp_path / "screen.png"
    assert QImage(2, 2, QImage.Format_RGB32).save(str(path))
    capture, old = active_capture()
    events = []
    capture.image_ready.connect(lambda _image: events.append("image"))
    capture.failed.connect(lambda _message: events.append("failed"))
    capture.cancel()

    current = _PortalRequest(capture, "/request/1/spellcursor_new", 60_000)
    current.validated = True
    capture._operation = current

    capture._response(old, 0, {"uri": path.as_uri()})
    old.timed_out()

    assert capture._operation is current
    assert events == []


def test_timeout_triggers_close_for_submitted_request(monkeypatch) -> None:
    capture, operation = active_capture()
    operation.submitted = True
    closed = []
    errors = []
    monkeypatch.setattr(capture, "_close", lambda request, path, **kw: closed.append((request, path)))
    capture.failed.connect(errors.append)
    operation.timed_out()
    operation.timed_out()
    assert closed == [(operation, operation.path)]
    assert len(errors) == 1 and "timed out" in errors[0]


def test_missing_session_bus_fails_once() -> None:
    capture = PortalCapture(bus=DisconnectedBus())
    errors = []
    capture.failed.connect(errors.append)
    capture.capture()
    assert len(errors) == 1 and "unavailable" in errors[0].lower()


def test_finished_request_receivers_survive_full_deferred_delete_drain() -> None:
    for _ in range(20):
        capture, operation = active_capture()
        capture.cancel()
        del operation, capture
    gc.collect()
    QTest.qWait(20)
    APP.processEvents()
