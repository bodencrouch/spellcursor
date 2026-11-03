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
from floating_extension_spellcursor import FloatingSpellcursor, BenignTarget


class OverlayGestureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.target = BenignTarget()
        self.target.show()
        self.spellcursor = FloatingSpellcursor(self.target)
        self.spellcursor.move(self.target.mapToGlobal(QPoint(10, 0)))
        self.spellcursor.show()
        self.app.processEvents()
        self.addCleanup(self.target.close)
        self.addCleanup(self.spellcursor.close)

    def send_mouse(self, kind, global_pos, button, buttons):
        local = self.spellcursor.mapFromGlobal(global_pos)
        event = QMouseEvent(kind, QPointF(local), QPointF(global_pos),
                            button, buttons, Qt.NoModifier)
        QApplication.sendEvent(self.spellcursor, event)
        self.app.processEvents()

    def start(self, local):
        global_pos = self.spellcursor.mapToGlobal(local)
        self.send_mouse(QEvent.MouseButtonPress, global_pos, Qt.LeftButton, Qt.LeftButton)
        return global_pos

    def move(self, global_pos):
        self.send_mouse(QEvent.MouseMove, global_pos, Qt.NoButton, Qt.LeftButton)

    def release(self, global_pos):
        self.send_mouse(QEvent.MouseButtonRelease, global_pos, Qt.LeftButton, Qt.NoButton)

    def test_brackets_and_interior_are_direct_hit_targets(self):
        r = self.spellcursor.region()
        for name, point in [('nw', r.topLeft()), ('ne', r.topRight()),
                            ('sw', r.bottomLeft()), ('se', r.bottomRight())]:
            self.assertEqual(self.spellcursor.region_hit(point), name)
        self.assertEqual(self.spellcursor.region_hit(r.center()), 'move')
        self.assertIsNone(self.spellcursor.region_hit(QPoint(300, 0)))

    def test_interior_drag_moves_without_resizing_and_retires_text(self):
        initial = QRect(self.spellcursor.geometry())
        self.spellcursor.rows.addItem('stale text')
        start = self.start(self.spellcursor.region().center())
        self.move(start + QPoint(30, 20))
        self.release(start + QPoint(30, 20))
        self.assertEqual(self.spellcursor.pos(), initial.topLeft() + QPoint(30, 20))
        self.assertEqual(self.spellcursor.size(), initial.size())
        self.assertEqual(self.spellcursor.rows.count(), 0)
        self.assertIsNone(self.spellcursor._region_drag)

    def test_each_corner_resizes_while_opposite_corner_stays_fixed(self):
        initial = QRect(self.spellcursor.geometry())
        for corner, opposite, delta in [('topLeft', 'bottomRight', QPoint(-25, -20)),
                                        ('topRight', 'bottomLeft', QPoint(25, -20)),
                                        ('bottomLeft', 'topRight', QPoint(-25, 20)),
                                        ('bottomRight', 'topLeft', QPoint(25, 20))]:
            with self.subTest(corner=corner):
                self.spellcursor.setGeometry(initial)
                self.app.processEvents()
                start = self.start(getattr(self.spellcursor.region(), corner)())
                self.move(start + delta)
                self.release(start + delta)
                self.assertEqual(getattr(self.spellcursor.geometry(), opposite)(), getattr(initial, opposite)())
                self.assertEqual(self.spellcursor.width(), initial.width() + 25)
                self.assertEqual(self.spellcursor.height(), initial.height() + 20)

    def test_corner_cannot_invert_selection(self):
        initial = QRect(self.spellcursor.geometry())
        start = self.start(self.spellcursor.region().topLeft())
        self.move(start + QPoint(2000, 2000))
        self.release(start + QPoint(2000, 2000))
        self.assertEqual(self.spellcursor.geometry().bottomRight(), initial.bottomRight())
        self.assertEqual(self.spellcursor.size(), self.spellcursor.minimumSize())

    def test_escape_cancels_active_drag_without_closing_overlay(self):
        initial = QRect(self.spellcursor.geometry())
        start = self.start(self.spellcursor.region().bottomRight())
        self.move(start + QPoint(30, 20))
        QApplication.sendEvent(self.spellcursor, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertEqual(self.spellcursor.geometry(), initial)
        self.assertTrue(self.spellcursor.isVisible())
        self.assertIsNone(self.spellcursor._region_drag)
        self.move(start + QPoint(80, 60))
        self.assertEqual(self.spellcursor.geometry(), initial)

    def test_new_drag_does_not_reuse_previous_origin(self):
        initial = self.spellcursor.pos()
        for delta in (QPoint(10, 5), QPoint(-3, -2)):
            start = self.start(self.spellcursor.region().center())
            self.move(start + delta)
            self.release(start + delta)
        self.assertEqual(self.spellcursor.pos(), initial + QPoint(7, 3))

    def test_right_button_does_not_start_gesture(self):
        point = self.spellcursor.mapToGlobal(self.spellcursor.region().center())
        self.send_mouse(QEvent.MouseButtonPress, point, Qt.RightButton, Qt.RightButton)
        self.assertIsNone(self.spellcursor._region_drag)

    def test_mouse_tracking_provides_corner_cursor(self):
        point = self.spellcursor.mapToGlobal(self.spellcursor.region().topLeft())
        self.send_mouse(QEvent.MouseMove, point, Qt.NoButton, Qt.NoButton)
        self.assertEqual(self.spellcursor.cursor().shape(), Qt.SizeFDiagCursor)

    def test_interrupted_grab_cannot_resume_old_gesture(self):
        for kind in (QEvent.UngrabMouse, QEvent.WindowDeactivate):
            with self.subTest(kind=kind):
                start = self.start(self.spellcursor.region().center())
                self.move(start + QPoint(10, 10))
                initial = QRect(self.spellcursor.geometry())
                QApplication.sendEvent(self.spellcursor, QEvent(kind))
                self.assertIsNone(self.spellcursor._region_drag)
                self.move(start + QPoint(80, 80))
                self.assertEqual(self.spellcursor.geometry(), initial)

    def test_target_change_interrupts_gesture(self):
        self.start(self.spellcursor.region().center())
        self.target.hide()
        self.app.processEvents()
        self.assertIsNone(self.spellcursor._region_drag)

    def test_missing_release_is_retired_on_unpressed_move(self):
        start = self.start(self.spellcursor.region().center())
        self.send_mouse(QEvent.MouseMove, start, Qt.NoButton, Qt.NoButton)
        self.assertIsNone(self.spellcursor._region_drag)
