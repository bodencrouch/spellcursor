"""Real Qt mouse event coverage for the lightweight overlay's direct selection."""
import os
import sys
import unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples'))
from qtpy.QtCore import Qt, QEvent, QPoint, QPointF, QRect
from qtpy.QtGui import QMouseEvent, QKeyEvent
from qtpy.QtWidgets import QApplication
from floating_extension_lens import FloatingLens, BenignTarget


class OverlayGestureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.target = BenignTarget()
        self.target.show()
        self.lens = FloatingLens(self.target)
        self.lens.move(self.target.mapToGlobal(QPoint(10, 0)))
        self.lens.show()
        self.app.processEvents()
        self.addCleanup(self.target.close)
        self.addCleanup(self.lens.close)

    def send_mouse(self, kind, global_pos, button, buttons):
        local = self.lens.mapFromGlobal(global_pos)
        event = QMouseEvent(kind, QPointF(local), QPointF(global_pos),
                            button, buttons, Qt.NoModifier)
        QApplication.sendEvent(self.lens, event)
        self.app.processEvents()

    def start(self, local):
        global_pos = self.lens.mapToGlobal(local)
        self.send_mouse(QEvent.MouseButtonPress, global_pos, Qt.LeftButton, Qt.LeftButton)
        return global_pos

    def move(self, global_pos):
        self.send_mouse(QEvent.MouseMove, global_pos, Qt.NoButton, Qt.LeftButton)

    def release(self, global_pos):
        self.send_mouse(QEvent.MouseButtonRelease, global_pos, Qt.LeftButton, Qt.NoButton)

    def test_brackets_and_interior_are_direct_hit_targets(self):
        r = self.lens.region()
        for name, point in [('nw', r.topLeft()), ('ne', r.topRight()),
                            ('sw', r.bottomLeft()), ('se', r.bottomRight())]:
            self.assertEqual(self.lens.region_hit(point), name)
        self.assertEqual(self.lens.region_hit(r.center()), 'move')
        self.assertIsNone(self.lens.region_hit(QPoint(300, 0)))

    def test_interior_drag_moves_without_resizing_and_retires_text(self):
        initial = QRect(self.lens.geometry())
        self.lens.rows.addItem('stale text')
        start = self.start(self.lens.region().center())
        self.move(start + QPoint(30, 20))
        self.release(start + QPoint(30, 20))
        self.assertEqual(self.lens.pos(), initial.topLeft() + QPoint(30, 20))
        self.assertEqual(self.lens.size(), initial.size())
        self.assertEqual(self.lens.rows.count(), 0)
        self.assertIsNone(self.lens._region_drag)

    def test_each_corner_resizes_while_opposite_corner_stays_fixed(self):
        initial = QRect(self.lens.geometry())
        for corner, opposite, delta in [('topLeft', 'bottomRight', QPoint(-25, -20)),
                                        ('topRight', 'bottomLeft', QPoint(25, -20)),
                                        ('bottomLeft', 'topRight', QPoint(-25, 20)),
                                        ('bottomRight', 'topLeft', QPoint(25, 20))]:
            with self.subTest(corner=corner):
                self.lens.setGeometry(initial)
                self.app.processEvents()
                start = self.start(getattr(self.lens.region(), corner)())
                self.move(start + delta)
                self.release(start + delta)
                self.assertEqual(getattr(self.lens.geometry(), opposite)(), getattr(initial, opposite)())
                self.assertEqual(self.lens.width(), initial.width() + 25)
                self.assertEqual(self.lens.height(), initial.height() + 20)

    def test_corner_cannot_invert_selection(self):
        initial = QRect(self.lens.geometry())
        start = self.start(self.lens.region().topLeft())
        self.move(start + QPoint(2000, 2000))
        self.release(start + QPoint(2000, 2000))
        self.assertEqual(self.lens.geometry().bottomRight(), initial.bottomRight())
        self.assertEqual(self.lens.size(), self.lens.minimumSize())

    def test_escape_cancels_active_drag_without_closing_overlay(self):
        initial = QRect(self.lens.geometry())
        start = self.start(self.lens.region().bottomRight())
        self.move(start + QPoint(30, 20))
        QApplication.sendEvent(self.lens, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertEqual(self.lens.geometry(), initial)
        self.assertTrue(self.lens.isVisible())
        self.assertIsNone(self.lens._region_drag)
        self.move(start + QPoint(80, 60))
        self.assertEqual(self.lens.geometry(), initial)

    def test_new_drag_does_not_reuse_previous_origin(self):
        initial = self.lens.pos()
        for delta in (QPoint(10, 5), QPoint(-3, -2)):
            start = self.start(self.lens.region().center())
            self.move(start + delta)
            self.release(start + delta)
        self.assertEqual(self.lens.pos(), initial + QPoint(7, 3))

    def test_right_button_does_not_start_gesture(self):
        point = self.lens.mapToGlobal(self.lens.region().center())
        self.send_mouse(QEvent.MouseButtonPress, point, Qt.RightButton, Qt.RightButton)
        self.assertIsNone(self.lens._region_drag)

    def test_mouse_tracking_provides_corner_cursor(self):
        point = self.lens.mapToGlobal(self.lens.region().topLeft())
        self.send_mouse(QEvent.MouseMove, point, Qt.NoButton, Qt.NoButton)
        self.assertEqual(self.lens.cursor().shape(), Qt.SizeFDiagCursor)

    def test_interrupted_grab_cannot_resume_old_gesture(self):
        for kind in (QEvent.UngrabMouse, QEvent.WindowDeactivate):
            with self.subTest(kind=kind):
                start = self.start(self.lens.region().center())
                self.move(start + QPoint(10, 10))
                initial = QRect(self.lens.geometry())
                QApplication.sendEvent(self.lens, QEvent(kind))
                self.assertIsNone(self.lens._region_drag)
                self.move(start + QPoint(80, 80))
                self.assertEqual(self.lens.geometry(), initial)

    def test_target_change_interrupts_gesture(self):
        self.start(self.lens.region().center())
        self.target.hide()
        self.app.processEvents()
        self.assertIsNone(self.lens._region_drag)

    def test_missing_release_is_retired_on_unpressed_move(self):
        start = self.start(self.lens.region().center())
        self.send_mouse(QEvent.MouseMove, start, Qt.NoButton, Qt.NoButton)
        self.assertIsNone(self.lens._region_drag)
