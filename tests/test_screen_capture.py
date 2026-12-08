"""Capture boundary tests. No Qt, screen, desktop bus or screenshots involved."""
import sys
import types
import unittest
from unittest.mock import patch
from spellcursor.capture.screen_capture import CaptureSession, PortalScreenshotOperation, platform_capability


class FakeOperation:
    def __init__(self, callback):
        self.callback = callback
        self.started = self.cancelled = 0
        self.error = None

    def start(self):
        self.started += 1
        if self.error:
            raise self.error

    def cancel(self):
        self.cancelled += 1
        self.callback("cancelled")


class CaptureSessionTests(unittest.TestCase):
    def setUp(self):
        self.operations = []
        self.events = []
        def factory(callback):
            operation = FakeOperation(callback)
            self.operations.append(operation)
            return operation
        self.session = CaptureSession(factory, self.events.append, platform_capability("linux"))

    def request(self):
        self.assertTrue(self.session.request(user_initiated=True))
        return self.operations[-1]

    def test_import_and_construction_do_not_request(self):
        self.assertEqual(self.operations, [])
        self.assertEqual(self.session.state, "idle")

    def test_requires_explicit_initiation(self):
        self.assertFalse(self.session.request())
        self.assertEqual(self.operations, [])

    def test_single_outstanding_request(self):
        operation = self.request()
        self.assertFalse(self.session.request(user_initiated=True))
        self.assertEqual(operation.started, 1)
        self.assertEqual(len(self.operations), 1)

    def test_result_has_honest_provenance(self):
        image = object()
        self.request().callback("image", image)
        self.assertEqual(self.session.state, "ready")
        self.assertIs(self.session.frame.image, image)
        self.assertEqual(self.session.frame.scope, "portal-returned-image")
        self.assertFalse(self.session.capability.desktop_coordinates)
        self.assertFalse(self.session.capability.continuous)

    def test_cancel_clears_and_ignores_late_pixels(self):
        operation = self.request()
        self.session.cancel()
        operation.callback("image", object())
        self.assertEqual(self.session.state, "cancelled")
        self.assertIsNone(self.session.frame)
        self.assertEqual(operation.cancelled, 1)

    def test_old_result_does_not_consume_new_request(self):
        first = self.request()
        self.session.cancel()
        second = self.request()
        first.callback("image", object())
        self.assertEqual(self.session.state, "pending")
        image = object()
        second.callback("image", image)
        self.assertIs(self.session.frame.image, image)

    def test_recapture_drops_previous_image(self):
        self.request().callback("image", object())
        self.request()
        self.assertIsNone(self.session.frame)

    def test_denial_has_no_retry_or_fallback(self):
        self.request().callback("failed", "Denied")
        self.assertEqual(self.session.state, "failed")
        self.assertEqual(self.session.message, "Denied")
        self.assertEqual(len(self.operations), 1)

    def test_duplicate_result_is_ignored(self):
        operation = self.request()
        image = object()
        operation.callback("image", image)
        operation.callback("failed", "late")
        self.assertIs(self.session.frame.image, image)
        self.assertEqual(self.events, ["pending", "ready"])

    def test_empty_image_result_fails(self):
        self.request().callback("image", None)
        self.assertEqual(self.session.state, "failed")

    def test_close_cancels_and_is_terminal(self):
        operation = self.request()
        self.session.close()
        self.session.close()
        self.assertFalse(self.session.request(user_initiated=True))
        operation.callback("image", object())
        self.assertEqual(self.session.state, "closed")
        self.assertEqual(operation.cancelled, 1)

    def test_close_observer_cannot_start_new_operation(self):
        operation = self.request()
        attempts = []
        def observer(state):
            attempts.append(self.session.request(user_initiated=True))
            self.session.close()
        self.session._on_change = observer
        self.session.close()
        self.assertEqual(attempts, [False])
        self.assertEqual(len(self.operations), 1)
        self.assertEqual(operation.cancelled, 1)
        self.assertIsNone(self.session._operation)
        self.assertEqual(self.session.state, "closed")

    def test_backend_cancel_cannot_reenter_closed_session(self):
        operation = self.request()
        attempts = []
        def cancel():
            attempts.append(self.session.request(user_initiated=True))
            operation.callback("image", object())
        operation.cancel = cancel
        self.session.close()
        self.assertEqual(attempts, [False])
        self.assertEqual(self.session.state, "closed")
        self.assertIsNone(self.session.frame)
        self.assertEqual(len(self.operations), 1)

    def test_close_remains_terminal_when_backend_cancel_raises(self):
        operation = self.request()
        operation.cancel = lambda: (_ for _ in ()).throw(RuntimeError("bus gone"))
        self.session.close()
        self.assertFalse(self.session.request(user_initiated=True))
        self.assertEqual(self.session.state, "closed")
        self.assertIsNone(self.session.frame)
        self.assertIn("dialog may need closing", self.session.message)

    def test_unsupported_platform_never_calls_factory(self):
        for platform in ("unknown", "plan9"):
            session = CaptureSession(lambda _: self.fail("must not create backend"), lambda _: None, platform_capability(platform))
            self.assertFalse(session.request(user_initiated=True))
            self.assertEqual(session.state, "unavailable")

    def test_factory_error_reported(self):
        def factory(_):
            raise ImportError("Qt missing")
        self.session._factory = factory
        self.request_without_operation()
        self.assertEqual(self.session.state, "failed")
        self.assertEqual(self.session.message, "Qt missing")

    def request_without_operation(self):
        self.assertTrue(self.session.request(user_initiated=True))

    def test_start_error_cleans_up_without_masking_error(self):
        operation = FakeOperation(lambda *args: None)
        operation.error = RuntimeError("No portal")
        self.session._factory = lambda callback: (setattr(operation, 'callback', callback) or operation)
        self.request_without_operation()
        self.assertEqual(self.session.state, "failed")
        self.assertEqual(self.session.message, "No portal")
        self.assertEqual(operation.cancelled, 1)

    def test_cancel_error_still_invalidates(self):
        operation = self.request()
        operation.cancel = lambda: (_ for _ in ()).throw(RuntimeError("bus gone"))
        self.session.cancel()
        operation.callback("image", object())
        self.assertEqual(self.session.state, "cancelled")
        self.assertIn("dialog may need closing", self.session.message)

    def test_observer_can_close_before_backend_creation(self):
        self.session._on_change = lambda state: self.session.close() if state == "pending" else None
        self.assertFalse(self.session.request(user_initiated=True))
        self.assertEqual(self.operations, [])


class Signal:
    def connect(self, callback):
        self.callback = callback
    def emit(self, *args):
        self.callback(*args)


class FakePortal:
    instances = []
    def __init__(self, parent=None):
        self.image_ready, self.cancelled, self.failed = Signal(), Signal(), Signal()
        self.cleanup_finished = Signal()
        self.calls = []
        self.deleted = False
        self.instances.append(self)
        orig_img, orig_can, orig_fail = self.image_ready.emit, self.cancelled.emit, self.failed.emit
        self.image_ready.emit = lambda *a: (orig_img(*a), self.cleanup_finished.emit())
        self.cancelled.emit = lambda *a: (orig_can(*a), self.cleanup_finished.emit())
        self.failed.emit = lambda *a: (orig_fail(*a), self.cleanup_finished.emit())
    def capture(self, parent_window):
        self.calls.append(parent_window)
    def cancel(self):
        self.cancelled.emit()
    def deleteLater(self):
        self.deleted = True


class PortalAdapterTests(unittest.TestCase):
    def setUp(self):
        self.results = []
        self.patch = patch.dict(sys.modules, {"spellcursor.capture.portal": types.SimpleNamespace(PortalCapture=FakePortal)})
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.operation = PortalScreenshotOperation(lambda *args: self.results.append(args), parent_window="x11:123")

    def test_start_is_explicit_and_single_use(self):
        self.assertIsNone(self.operation._capture)
        self.operation.start()
        self.assertEqual(self.operation._capture.calls, ["x11:123"])
        with self.assertRaises(RuntimeError):
            self.operation.start()

    def test_completion_releases_qt_object(self):
        self.operation.start()
        portal = self.operation._capture
        image = object()
        portal.image_ready.emit(image)
        portal.failed.emit("late")
        self.assertEqual(self.results, [("image", image)])
        self.assertTrue(portal.deleted)
        self.assertIsNone(self.operation._capture)

    def test_cancel_before_start_prevents_capture(self):
        self.operation.cancel()
        with self.assertRaises(RuntimeError):
            self.operation.start()
        self.assertEqual(self.results, [("cancelled", None)])

    def test_cancel_releases_and_ignores_late_image(self):
        self.operation.start()
        portal = self.operation._capture
        with self.assertRaisesRegex(RuntimeError, "dialog may need closing"):
            self.operation.cancel()
        portal.image_ready.emit(object())
        self.assertEqual(self.results, [("cancelled", None)])
        self.assertTrue(portal.deleted)


if __name__ == "__main__":
    unittest.main()
