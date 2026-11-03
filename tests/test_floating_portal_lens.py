"""Frozen integration tests: generated pixels and fake portal only."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples'))
from qtpy.QtCore import QPoint, QRectF
from qtpy.QtGui import QImage, QColor
from qtpy.QtWidgets import QApplication
from floating_portal_lens import FrozenImageTarget, FloatingPortalLens


class FrozenIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.operations = []
        outer = self
        class Operation:
            def __init__(self, callback):
                self.callback = callback
                self.started = False
                self.cancelled = False
                outer.operations.append(self)
            def start(self): self.started = True
            def cancel(self):
                self.cancelled = True
                self.callback('cancelled', None)
        self.control = FloatingPortalLens(Operation)
        self.addCleanup(self.control.close)

    def image(self):
        image = QImage(800, 600, QImage.Format_RGB32)
        image.fill(QColor('#1456ab'))
        image.setPixelColor(0, 0, QColor('#ff0000'))
        return image

    def deliver(self):
        self.control.capture_button.click()
        self.operations[-1].callback('image', self.image())
        self.app.processEvents()
        return self.control.lens

    def test_control_privacy_and_status_contrast_on_light_palette(self):
        from qtpy.QtCore import Qt
        from qtpy.QtGui import QPalette
        palette = self.control.palette()
        palette.setColor(QPalette.Window, QColor('#ffffff'))
        palette.setColor(QPalette.WindowText, QColor('#202020'))
        self.control.setPalette(palette)
        self.control.ensurePolished()
        self.control.show()
        self.app.processEvents()
        # QWidget.render paints only this owned offscreen widget, not a screen.
        rendered = QImage(self.control.size(), QImage.Format_ARGB32)
        rendered.fill(QColor('#ffffff'))
        self.control.render(rendered)
        self.assertTrue(self.control.testAttribute(Qt.WA_StyledBackground))
        self.assertEqual(rendered.pixelColor(3, 3).name(), '#17222f')
        warning = self.control.privacy_warning
        self.assertTrue(warning.isVisible())
        self.assertIn('whole desktop and private content', warning.text())
        def luminance(color):
            channels = [color.redF(), color.greenF(), color.blueF()]
            linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
            return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
        for label, foreground, background in ((warning, '#57390a', '#fff3dc'),
                                               (self.control.status, '#f2f5fa', '#17222f')):
            self.assertEqual(label.palette().color(QPalette.WindowText).name(), foreground)
            self.assertEqual(label.palette().color(QPalette.Window).name(), background)
            values = sorted([luminance(QColor(foreground)), luminance(QColor(background))])
            self.assertGreater((values[1] + 0.05) / (values[0] + 0.05), 7)
        self.assertEqual(self.operations, [])

    def test_launch_never_captures_and_repeated_click_is_ignored(self):
        self.assertEqual(self.operations, [])
        self.control.capture_button.click()
        self.control.capture_button.click()
        self.assertEqual(len(self.operations), 1)
        self.assertTrue(self.operations[0].started)
        self.assertIsNone(self.control.lens)

    def test_delivered_image_opens_frozen_overlay_without_ocr(self):
        with patch('lens.ocr.TesseractOcr.recognize') as recognize:
            lens = self.deliver()
            recognize.assert_not_called()
        self.assertTrue(lens.isVisible())
        self.assertIn('FROZEN', self.control.target.windowTitle())
        self.assertIn('frozen', lens.recognize_button.text().lower())
        self.assertIsNone(lens.last_capture)
        self.assertFalse(lens.action.run_button.isEnabled())

    def test_read_copies_original_pixels_not_widget_or_screen(self):
        lens = self.deliver()
        with patch.object(self.control.target, 'grab', side_effect=AssertionError('no widget grab')):
            with patch.object(lens.ocr, 'recognize') as recognize:
                lens.capture_target()
                self.assertEqual(recognize.call_count, 1)
                image, capture_id, bounds, generation = recognize.call_args.args
                expected = self.control.target.image.copy(bounds.x, bounds.y, bounds.width, bounds.height)
                self.assertEqual(image, expected)
                self.assertEqual(capture_id, 'portal-frozen-1')
                self.assertGreater(bounds.width, 0)
                self.assertEqual(image.width(), bounds.width)

    def test_mapping_is_image_local_and_dpr_is_not_inferred(self):
        target = FrozenImageTarget(self.image())
        self.addCleanup(target.close)
        target.resize(1024, 768)
        bounds = target.source_bounds(target.image_rect())
        self.assertEqual((bounds.x, bounds.y, bounds.width, bounds.height), (0, 0, 800, 600))
        self.assertIsNone(target.source_bounds(QRectF(0, 0, 1, 1)))
        rect = target.image_rect()
        half = QRectF(rect.x(), rect.y(), rect.width() / 2, rect.height() / 2)
        bounds = target.source_bounds(half)
        self.assertEqual((bounds.x, bounds.y, bounds.width, bounds.height), (0, 0, 400, 300))

    def test_selection_outside_image_never_reads(self):
        lens = self.deliver()
        lens.move(self.control.target.mapToGlobal(QPoint(-1000, -1000)))
        with patch.object(lens.ocr, 'recognize') as recognize:
            lens.capture_target()
            recognize.assert_not_called()
        self.assertIsNone(lens.last_capture)

    def test_cancelled_request_late_frame_cannot_open_review(self):
        self.control.capture_button.click()
        operation = self.operations[-1]
        self.control.cancel_button.click()
        operation.callback('image', self.image())
        self.assertIsNone(self.control.target)
        self.assertIsNone(self.control.lens)

    def test_recapture_retires_pixels_ocr_and_extension_before_request(self):
        lens = self.deliver()
        target = self.control.target
        with patch.object(lens.ocr, 'recognize'):
            lens.capture_target()
        lens.rows.addItem('old text')
        lens.rows.item(0).setSelected(True)
        lens.action.result.setPlainText('old result')
        job = Mock()
        lens.action._job = job
        self.control.request_capture()
        self.assertTrue(target.image.isNull())
        self.assertTrue(lens._closed)
        self.assertIsNone(lens.last_capture)
        self.assertEqual(lens.action.result.toPlainText(), '')
        job.cancel.assert_called()
        self.assertIsNone(self.control.target)
        self.assertEqual(self.control.session.state, 'pending')

    def test_review_window_close_releases_session_frame(self):
        lens = self.deliver()
        target = self.control.target
        target.close()
        self.assertIsNone(self.control.session.frame)
        self.assertIsNone(self.control.target)
        self.assertTrue(target.image.isNull())
        self.assertTrue(lens._closed)

    def test_overlay_close_releases_review_and_session_pixels(self):
        lens = self.deliver()
        target = self.control.target
        lens.close()
        self.assertIsNone(self.control.session.frame)
        self.assertIsNone(self.control.target)
        self.assertIsNone(self.control.lens)
        self.assertTrue(target.image.isNull())

    def test_extreme_aspect_images_start_with_readable_region_and_pan(self):
        for width, height in ((100, 3000), (3000, 100)):
            with self.subTest(size=(width, height)):
                self.control.request_capture()
                image = QImage(width, height, QImage.Format_RGB32)
                image.fill(0xffffff)
                self.operations[-1].callback('image', image)
                self.app.processEvents()
                lens, target = self.control.lens, self.control.target
                with patch.object(lens.ocr, 'recognize') as recognize:
                    lens.capture_target()
                    self.assertEqual(recognize.call_count, 1)
                bar = target.vertical if height > width else target.horizontal
                self.assertGreater(bar.maximum(), 0)
                first = lens.capture_bounds
                bar.setValue(bar.maximum())
                self.assertIsNone(lens.last_capture)
                with patch.object(lens.ocr, 'recognize') as recognize:
                    lens.capture_target()
                    self.assertEqual(recognize.call_count, 1)
                self.assertNotEqual(lens.capture_bounds, first)

    def test_generated_text_flows_through_frozen_selection_to_actual_ocr(self):
        import shutil
        from qtpy.QtCore import QEventLoop, QTimer
        from qtpy.QtGui import QPainter, QFont
        if not shutil.which('tesseract'):
            self.skipTest('Tesseract unavailable')
        image = QImage(800, 400, QImage.Format_RGB32)
        image.fill(0xffffff)
        painter = QPainter(image)
        font = QFont('DejaVu Sans')
        font.setPixelSize(28)
        painter.setFont(font)
        painter.setPen(QColor('black'))
        painter.drawText(24, 70, 'Frozen Lens test')
        painter.end()
        self.control.request_capture()
        self.operations[-1].callback('image', image)
        self.app.processEvents()
        lens = self.control.lens
        loop = QEventLoop()
        lens.ocr.recognized.connect(loop.quit)
        lens.ocr.failed.connect(loop.quit)
        QTimer.singleShot(5000, loop.quit)
        lens.capture_target()
        loop.exec()
        text = ' '.join(lens.rows.item(i).text() for i in range(lens.rows.count()))
        self.assertIn('Frozen Lens test', text)
        self.assertFalse(lens.action.run_button.isEnabled())

    def test_real_ocr_immediate_recapture_and_close_survives_process_exit(self):
        import shutil, subprocess, textwrap
        if not shutil.which('tesseract'):
            self.skipTest('Tesseract unavailable')
        code = textwrap.dedent("""
            from qtpy.QtWidgets import QApplication
            from qtpy.QtGui import QImage
            from qtpy.QtCore import QEventLoop, QTimer
            from floating_portal_lens import FloatingPortalLens
            from lens.ocr import _RETIRED_READERS
            app = QApplication([])
            operations = []
            class Operation:
                def __init__(self, callback):
                    self.callback = callback
                    operations.append(self)
                def start(self): pass
                def cancel(self): self.callback('cancelled', None)
            control = FloatingPortalLens(Operation)
            for _ in range(8):
                control.request_capture()
                image = QImage(1200, 900, QImage.Format_RGB32)
                image.fill(0xffffff)
                operations[-1].callback('image', image)
                app.processEvents()
                control.lens.capture_target()
                control.request_capture()
                app.processEvents()
            control.close()
            loop = QEventLoop()
            QTimer.singleShot(1000, loop.quit)
            loop.exec()
            assert not _RETIRED_READERS, len(_RETIRED_READERS)
            app.processEvents()
        """)
        result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                                env=os.environ.copy(), timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('QProcess: Destroyed while process', result.stderr)

    def test_controller_close_during_capture_is_terminal(self):
        self.control.capture_button.click()
        operation = self.operations[-1]
        self.control.close()
        operation.callback('image', self.image())
        self.assertTrue(operation.cancelled)
        self.assertEqual(self.control.session.state, 'closed')
        self.assertIsNone(self.control.target)

    def test_late_ocr_after_movement_does_not_restore_rows(self):
        from lens.model import RecognizedRow, PixelRect
        lens = self.deliver()
        with patch.object(lens.ocr, 'recognize'):
            lens.capture_target()
        generation = lens.model.generation
        lens.move(lens.pos() + QPoint(3, 3))
        self.app.processEvents()
        lens.recognized(generation, [RecognizedRow(lens.capture_id, 1, 'stale', PixelRect(0, 0, 10, 10))])
        self.assertEqual(lens.rows.count(), 0)
        self.assertFalse(lens.popup.isVisible())

    def test_review_resize_invalidates_derived_pixels(self):
        lens = self.deliver()
        with patch.object(lens.ocr, 'recognize'):
            lens.capture_target()
        self.assertIsNotNone(lens.last_capture)
        self.control.target.resize(1000, 700)
        self.app.processEvents()
        self.assertIsNone(lens.last_capture)
        self.assertIsNone(lens.capture_bounds)
        self.assertFalse(lens.zoom_button.isEnabled())

    def test_move_invalidates_extension_selection_and_pixels(self):
        lens = self.deliver()
        with patch.object(lens.ocr, 'recognize'):
            lens.capture_target()
        lens.rows.addItem('old text')
        lens.rows.item(0).setSelected(True)
        lens.action.result.setPlainText('old result')
        lens.move(lens.pos() + QPoint(2, 2))
        self.app.processEvents()
        self.assertIsNone(lens.last_capture)
        self.assertEqual(lens.action._text, '')
        self.assertEqual(lens.action.result.toPlainText(), '')


if __name__ == '__main__': unittest.main()
