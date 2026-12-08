"""Qt host tests use generated pixels and local Tesseract, never screen capture."""
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from qtpy.QtCore import QEventLoop, QTimer
    from qtpy.QtGui import QFont, QImage, QPainter
    from qtpy.QtWidgets import QApplication, QCheckBox, QDialog, QDialogButtonBox
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(QT_AVAILABLE, "Requires qtpy and a Qt binding")
class SnapshotHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        spec = importlib.util.spec_from_file_location("snapshot_extension_host", ROOT / "examples/snapshot_extension_host.py")
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def setUp(self):
        self.host = self.module.SnapshotExtensionHost()
        self.addCleanup(self.host.close)

    def test_actual_canvas_pixel_zoom_does_not_change_source_image(self):
        image = QImage(500, 200, QImage.Format_RGB32)
        image.fill(0xffffff)
        self.host.canvas.set_image(image)
        self.host.zoom.setCurrentIndex(2)
        self.assertEqual(self.host.canvas.zoom, 2)
        self.assertEqual(self.host.canvas.image.size(), image.size())
        self.assertGreater(self.host.canvas.minimumWidth(), 240)

    def test_crop_change_clears_results_and_rejects_stale_ocr(self):
        old = self.host.model.generation
        self.host.result.setPlainText("old private result")
        self.host.invalidate(None)
        self.host.recognized(old, [])
        self.assertEqual(self.host.result.toPlainText(), "")
        self.assertEqual(self.host.rows.count(), 0)

    def test_run_without_selection_does_not_prompt_or_execute(self):
        with patch.object(self.module, "run_extension") as runner:
            self.host.run_selected()
        runner.assert_not_called()

    def test_selected_rows_only_and_literal_result(self):
        from spellcursor.extensions.isolated_worker import Approval
        self.host.rows.addItems(["do not share", "<b>selected</b>", "also private"])
        self.host.rows.item(1).setSelected(True)
        with patch.object(self.host, "approve", lambda request: Approval(
                request.source_sha256, True, frozenset({"selection.read_text"}))):
            self.host.run_selected()
        self.assertEqual(self.host.result.toPlainText(), "<b>selected</b>")

    def test_consent_dialog_starts_unchecked_and_cancel_denies(self):
        from spellcursor.extensions.isolated_worker import ReviewRequest
        def cancel():
            dialog = self.app.activeModalWidget()
            self.assertIsInstance(dialog, QDialog)
            self.assertTrue(all(not box.isChecked() for box in dialog.findChildren(QCheckBox)))
            buttons = dialog.findChild(QDialogButtonBox)
            self.assertFalse(buttons.button(QDialogButtonBox.Ok).isEnabled())
            dialog.reject()
        QTimer.singleShot(0, cancel)
        answer = self.host.approve(ReviewRequest("digest", "def run(context): return 'ok'", ("selection.read_text",)))
        self.assertIsNone(answer)

    def test_file_dialog_cancel_preserves_current_image(self):
        image = QImage(400, 100, QImage.Format_RGB32)
        image.fill(0xffffff)
        self.host.canvas.set_image(image)
        with patch.object(self.module.QFileDialog, "getOpenFileName", return_value=("", "")):
            self.host.open_image()
        self.assertEqual(self.host.canvas.image.size(), image.size())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "Requires POSIX named pipes")
    def test_fifo_rejected_before_image_decoder(self):
        with tempfile.TemporaryDirectory() as directory:
            fifo = Path(directory) / "image.png"
            os.mkfifo(fifo)
            with patch.object(self.module.QFileDialog, "getOpenFileName", return_value=(str(fifo), "")), \
                    patch.object(self.module, "QImageReader") as reader:
                self.host.open_image()
            reader.assert_not_called()
            self.assertIn("regular file", self.host.status.text())

    def test_regular_image_loaded_from_bounded_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "image.png"
            image = QImage(400, 100, QImage.Format_RGB32)
            image.fill(0xffffff)
            self.assertTrue(image.save(str(path), "PNG"))
            with patch.object(self.module.QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                self.host.open_image()
            self.assertEqual(self.host.canvas.image.size(), image.size())

    def test_run_denial_clears_previous_result(self):
        self.host.rows.addItem("private")
        self.host.rows.item(0).setSelected(True)
        self.host.result.setPlainText("old result")
        with patch.object(self.host, "approve", return_value=None):
            self.host.run_selected()
        self.assertEqual(self.host.result.toPlainText(), "")
        self.assertEqual(self.host.status.text(), "Extension: denied")

    @unittest.skipUnless(shutil.which("tesseract"), "Requires local Tesseract")
    def test_real_tesseract_pixels_to_extension_end_to_end(self):
        from spellcursor.extensions.isolated_worker import Approval
        image = QImage(900, 240, QImage.Format_RGB32)
        image.fill(0xffffff)
        painter = QPainter(image)
        painter.setPen(0x000000)
        painter.setFont(QFont("DejaVu Sans", 36))
        painter.drawText(40, 120, "Spellcursor synthetic OCR sample")
        painter.end()
        self.host.canvas.set_image(image)
        loop = QEventLoop()
        self.host.ocr.recognized.connect(lambda *_: loop.quit())
        self.host.ocr.failed.connect(lambda *_: loop.quit())
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(10000)
        self.host.recognize()
        loop.exec()
        self.assertGreater(self.host.rows.count(), 0, self.host.status.text())
        self.host.rows.selectAll()
        with patch.object(self.host, "approve", lambda request: Approval(
                request.source_sha256, True, frozenset({"selection.read_text"}))):
            self.host.run_selected()
        self.assertIn("synthetic", self.host.result.toPlainText().lower())


if __name__ == "__main__":
    unittest.main()
