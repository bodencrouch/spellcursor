import os, sys, unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'))
from qtpy.QtCore import Qt, QRect, QPoint
from qtpy.QtGui import QImage
from qtpy.QtWidgets import QApplication
from floating_extension_spellcursor import FloatingSpellcursor, BenignTarget

class FloatingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.target=BenignTarget();self.target.show();self.spellcursor=FloatingSpellcursor(self.target)
        self.addCleanup(self.close_safe,self.target);self.addCleanup(self.close_safe,self.spellcursor)
    @staticmethod
    def close_safe(widget):
        try:widget.close()
        except RuntimeError:pass
    def test_overlay_is_native_translucent_and_frameless(self):
        self.assertTrue(self.spellcursor.testAttribute(Qt.WA_TranslucentBackground))
        self.assertTrue(self.spellcursor.windowFlags() & Qt.FramelessWindowHint)
        self.assertFalse(self.spellcursor.popup.isVisible())
    def test_capture_outside_target_is_rejected(self):
        self.spellcursor.move(self.target.mapToGlobal(QPoint(-1000,-1000)))
        self.spellcursor.capture_target()
        self.assertFalse(self.spellcursor.busy)
        self.assertIn('inside the visible sample target',self.spellcursor.status.text())
    def test_copy_only_selected_lines(self):
        self.spellcursor.rows.addItems(['exclude','include','exclude too'])
        self.spellcursor.rows.item(1).setSelected(True);self.spellcursor.copy_selected()
        self.assertEqual(QApplication.clipboard().text(),'include')
    def test_magnification_uses_actual_pixels(self):
        image=QImage(40,20,QImage.Format_RGB32);image.fill(0xffffff)
        self.spellcursor.last_capture=image;self.spellcursor.show_zoom()
        self.assertEqual(self.spellcursor.zoom_pixels.pixmap().width(),80)
        self.assertEqual(self.spellcursor.zoom_pixels.pixmap().height(),40)
    def test_new_capture_clears_previous_text(self):
        self.spellcursor.rows.addItem('old');self.spellcursor.result.setPlainText('old')
        self.spellcursor.move(self.target.mapToGlobal(QPoint(-1000,-1000)))
        self.spellcursor.capture_target()
        self.assertEqual(self.spellcursor.rows.count(),0)
        self.assertEqual(self.spellcursor.result.toPlainText(),'')
    def seed_previous(self):
        image=QImage(40,20,QImage.Format_RGB32);image.fill(0xffffff)
        self.spellcursor.last_capture=image;self.spellcursor.zoom_button.setEnabled(True)
        self.spellcursor.show_zoom();self.spellcursor.rows.addItem('old');self.spellcursor.result.setPlainText('old')
    def assert_retired(self):
        self.assertIsNone(self.spellcursor.last_capture)
        self.assertFalse(self.spellcursor.zoom_button.isEnabled())
        self.assertFalse(self.spellcursor.zoom_popup.isVisible())
        self.assertTrue(self.spellcursor.zoom_pixels.pixmap() is None or self.spellcursor.zoom_pixels.pixmap().isNull())
        self.assertEqual(self.spellcursor.rows.count(),0)
        self.assertEqual(self.spellcursor.result.toPlainText(),'')
    def arm(self):
        from unittest.mock import patch
        self.spellcursor.move(self.target.mapToGlobal(QPoint(10,0)));self.spellcursor.show();self.app.processEvents()
        with patch('floating_extension_spellcursor.QTimer.singleShot'):
            self.spellcursor.capture_target()
        self.assertTrue(self.spellcursor.busy)
        return self.spellcursor._pending_capture[0]
    def test_resize_retires_pixels_text_and_pending_ocr(self):
        self.spellcursor.show();self.app.processEvents();self.seed_previous()
        generation=self.spellcursor.model.generation
        self.spellcursor.resize(700,250);self.app.processEvents()
        self.assert_retired();self.assertGreater(self.spellcursor.model.generation,generation)
    def test_out_of_bounds_recapture_retires_zoom(self):
        self.seed_previous();self.spellcursor.move(self.target.mapToGlobal(QPoint(-1000,-1000)))
        self.spellcursor.capture_target();self.assert_retired()
    def test_ocr_failure_retires_all_outputs(self):
        self.seed_previous();self.spellcursor.failed(self.spellcursor.model.generation,'failed')
        self.assert_retired()
    def test_target_moves_during_delay_never_grabs(self):
        from unittest.mock import patch
        serial=self.arm();self.target.move(self.target.x()+20,self.target.y())
        with patch.object(self.spellcursor,'grab_target') as grab:self.spellcursor.capture_now(serial)
        grab.assert_not_called();self.assert_retired();self.assertFalse(self.spellcursor.busy)
        self.assertTrue(self.spellcursor.recognize_button.isEnabled())
    def test_target_resize_during_delay_never_grabs(self):
        from unittest.mock import patch
        serial=self.arm();self.target.resize(300,100)
        with patch.object(self.spellcursor,'grab_target') as grab:self.spellcursor.capture_now(serial)
        grab.assert_not_called();self.assert_retired()
    def test_target_hidden_during_delay_never_grabs(self):
        from unittest.mock import patch
        serial=self.arm();self.target.hide()
        with patch.object(self.spellcursor,'grab_target') as grab:self.spellcursor.capture_now(serial)
        grab.assert_not_called();self.assert_retired()
    def test_native_identity_change_during_delay_never_grabs(self):
        from unittest.mock import patch
        serial=self.arm();snapshot=self.spellcursor.target_snapshot()
        replacement=(snapshot[0],snapshot[1]+1,*snapshot[2:])
        with patch.object(self.spellcursor,'target_snapshot',return_value=replacement),patch.object(self.spellcursor,'grab_target') as grab:
            self.spellcursor.capture_now(serial)
        grab.assert_not_called();self.assert_retired()
    def test_old_timer_cannot_consume_new_request(self):
        from unittest.mock import patch
        old=self.arm();self.spellcursor.invalidate_capture();new=self.arm()
        self.assertNotEqual(old,new)
        with patch.object(self.spellcursor,'grab_target') as grab:self.spellcursor.capture_now(old)
        grab.assert_not_called();self.assertTrue(self.spellcursor.busy)
    def test_null_render_restores_controls_and_retires_pixels(self):
        from unittest.mock import patch
        from qtpy.QtGui import QPixmap
        serial=self.arm()
        with patch.object(self.spellcursor,'grab_target',return_value=QPixmap()):self.spellcursor.capture_now(serial)
        self.assert_retired();self.assertTrue(self.spellcursor.isVisible());self.assertFalse(self.spellcursor.busy)
        self.assertTrue(self.spellcursor.recognize_button.isEnabled())
    def test_render_routes_only_to_owned_widget(self):
        from unittest.mock import patch
        snapshot=self.spellcursor.target_snapshot()
        self.spellcursor.move(self.target.mapToGlobal(QPoint(10,0)));snapshot=self.spellcursor.target_snapshot()
        with patch.object(self.target,'grab',return_value='owned') as grab:
            self.assertEqual(self.spellcursor.grab_target(snapshot),'owned')
        grab.assert_called_once_with(snapshot[-1])
    def test_keyboard_move_and_resize(self):
        from qtpy.QtGui import QKeyEvent
        from qtpy.QtCore import QEvent
        x=self.spellcursor.x();w=self.spellcursor.width()
        self.spellcursor.keyPressEvent(QKeyEvent(QEvent.KeyPress,Qt.Key_Right,Qt.ShiftModifier))
        self.assertEqual(self.spellcursor.x(),x+10)
        self.spellcursor.keyPressEvent(QKeyEvent(QEvent.KeyPress,Qt.Key_Right,Qt.ControlModifier|Qt.ShiftModifier))
        self.assertEqual(self.spellcursor.width(),w+10)
    def test_failed_start_cancel_cleans_ocr_tempfile(self):
        from unittest.mock import patch
        from spellcursor.model import PixelRect
        from spellcursor.capture.ocr import TesseractOcr
        from qtpy.QtCore import QEventLoop,QTimer
        reader=TesseractOcr();image=QImage(40,20,QImage.Format_RGB32);image.fill(0xffffff)
        with patch('spellcursor.capture.ocr.shutil.which',return_value='/no-such-spellcursor-ocr-binary'):
            reader.recognize(image,'synthetic',PixelRect(0,0,40,20),1)
        paths=[Path(job[0].name) for job in reader._jobs.values()]
        reader.cancel();loop=QEventLoop();QTimer.singleShot(100,loop.quit);loop.exec()
        self.assertEqual(reader._jobs,{})
        self.assertTrue(all(not path.exists() for path in paths))
    def test_zero_native_id_during_delay_restores_controls(self):
        from unittest.mock import patch
        serial=self.arm()
        with patch.object(self.target,'effectiveWinId',return_value=0),patch.object(self.spellcursor,'grab_target') as grab:
            self.spellcursor.capture_now(serial)
        grab.assert_not_called();self.assert_retired()
        self.assertFalse(self.spellcursor.busy);self.assertTrue(self.spellcursor.isVisible())
        self.assertTrue(self.spellcursor.recognize_button.isEnabled())
    def test_render_exception_restores_controls(self):
        from unittest.mock import patch
        serial=self.arm()
        with patch.object(self.spellcursor,'grab_target',side_effect=RuntimeError('unavailable')):
            self.spellcursor.capture_now(serial)
        self.assert_retired();self.assertFalse(self.spellcursor.busy)
        self.assertTrue(self.spellcursor.isVisible());self.assertTrue(self.spellcursor.recognize_button.isEnabled())
    def test_small_display_consent_has_visible_cancel_and_disabled_run(self):
        from unittest.mock import patch,Mock
        from qtpy.QtCore import QTimer
        from qtpy.QtWidgets import QDialogButtonBox
        from spellcursor.extensions.isolated_worker import ReviewRequest
        screen=Mock();screen.availableGeometry.return_value=QRect(0,0,480,420)
        def inspect():
            dialog=self.app.activeModalWidget()
            self.assertLessEqual(dialog.width(),448);self.assertLessEqual(dialog.height(),372)
            buttons=dialog.findChild(QDialogButtonBox)
            self.assertFalse(buttons.button(QDialogButtonBox.Ok).isEnabled())
            cancel=buttons.button(QDialogButtonBox.Cancel)
            pos=cancel.mapTo(dialog,QPoint(0,0))
            self.assertTrue(dialog.rect().contains(QRect(pos,cancel.size())))
            dialog.reject()
        QTimer.singleShot(0,inspect)
        with patch.object(self.spellcursor,'screen',return_value=screen):
            self.assertIsNone(self.spellcursor.approve(ReviewRequest('digest','def run(context): return "ok"',('selection.read_text',))))

    def test_deleted_target_closes_overlay_and_queued_scrim_is_safe(self):
        from qtpy.QtCore import QCoreApplication,QEvent
        serial=self.arm()
        self.target.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
        self.assertIsNone(self.spellcursor.target);self.assertTrue(self.spellcursor._closed)
        self.spellcursor.sync_scrim();self.spellcursor.capture_now(serial)
        self.assertFalse(self.spellcursor.busy);self.assertFalse(self.spellcursor.scrim.isVisible())
    def test_target_move_after_result_retires_all_outputs(self):
        self.spellcursor.show();self.app.processEvents();self.seed_previous()
        self.target.move(self.target.x()+20,self.target.y());self.app.processEvents()
        self.assert_retired()
    def test_target_resize_after_result_retires_all_outputs(self):
        self.spellcursor.show();self.app.processEvents();self.seed_previous()
        self.target.resize(800,280);self.app.processEvents();self.assert_retired()
