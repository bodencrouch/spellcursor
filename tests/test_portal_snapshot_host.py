"""Offscreen UI with generated image callbacks; never invokes a real portal."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from qtpy.QtWidgets import QApplication
    from qtpy.QtGui import QImage
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False


@unittest.skipUnless(QT_AVAILABLE, "Requires Qt")
class PortalHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        examples = Path(__file__).resolve().parents[1] / "examples"
        sys.path.insert(0, str(examples))
        spec = importlib.util.spec_from_file_location("portal_snapshot_host", examples / "portal_snapshot_host.py")
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def setUp(self):
        self.operations = []
        outer = self
        class Fake:
            def __init__(self, callback, **kwargs):
                self.callback = callback
                self.started = False
                outer.operations.append(self)
            def start(self):
                self.started = True
            def cancel(self):
                self.callback("cancelled", None)
        self.patch = patch.object(self.module, "PortalScreenshotOperation", Fake)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.host = self.module.PortalSnapshotHost()
        self.addCleanup(self.host.close)

    def image(self):
        image = QImage(30, 20, QImage.Format_RGB32)
        image.fill(0xffffff)
        return image

    def test_launch_never_requests_and_click_is_explicit(self):
        self.assertEqual(self.operations, [])
        self.host.capture_button.click()
        self.assertTrue(self.operations[0].started)
        self.assertFalse(self.host.capture_button.isEnabled())
        self.assertFalse(self.host.open_button.isEnabled())
        self.assertTrue(self.host.cancel_button.isEnabled())

    def test_ready_uses_image_local_frame_and_ocr_stays_explicit(self):
        with patch.object(self.host.ocr, "recognize") as recognize:
            self.host.capture_button.click()
            self.operations[0].callback("image", self.image())
            self.assertEqual(self.host.canvas.image.width(), 30)
            self.assertTrue(self.host.recognize_button.isEnabled())
            recognize.assert_not_called()
        self.assertEqual(self.host.capture_id, "portal-snapshot-1")

    def test_recapture_and_cancel_clear_pixels_and_derived_text(self):
        self.host.capture_button.click()
        self.operations[0].callback("image", self.image())
        self.host.rows.addItem("stale OCR")
        self.host.result.setPlainText("stale result")
        self.host.capture_button.click()
        self.assertTrue(self.host.canvas.image.isNull())
        self.assertEqual(self.host.rows.count(), 0)
        self.assertEqual(self.host.result.toPlainText(), "")
        second = self.operations[-1]
        self.host.cancel_button.click()
        second.callback("image", self.image())
        self.assertTrue(self.host.canvas.image.isNull())
        self.assertTrue(self.host.capture_button.isEnabled())
        self.assertFalse(self.host.recognize_button.isEnabled())

    def test_close_discards_late_image(self):
        self.host.capture_button.click()
        self.host.close()
        self.operations[0].callback("image", self.image())
        self.assertEqual(self.host.session.state, "closed")
        self.assertTrue(self.host.canvas.image.isNull())

    def test_failed_request_restores_controls_without_retry(self):
        self.host.capture_button.click()
        self.operations[0].callback("failed", "Permission denied")
        self.assertTrue(self.host.open_button.isEnabled())
        self.assertTrue(self.host.capture_button.isEnabled())
        self.assertFalse(self.host.cancel_button.isEnabled())
        self.assertIn("Permission denied", self.host.status.text())
        self.assertEqual(len(self.operations), 1)


if __name__ == "__main__":
    unittest.main()
