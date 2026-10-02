import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPointF, Qt, QAbstractAnimation
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from spellcursor.model import PixelRect
from spellcursor.wrap import WrapCanvas

APP = QApplication.instance() or QApplication([])

def canvas():
    w = WrapCanvas(reduced_motion=True)
    w.resize(400, 400)
    image = QImage(800, 400, QImage.Format_RGB32)
    image.fill(Qt.white)
    targets = [dict(id=str(i), bounds=PixelRect(40, i*70+10, 700, 50), text=f'Row {i}') for i in range(5)]
    w.set_source(image, targets)
    w.show()
    APP.processEvents()
    return w, image, targets

def click(w, i, modifiers=Qt.NoModifier):
    QTest.mouseClick(w, Qt.LeftButton, modifiers, w.screen_rect(w.targets[i]['bounds']).center().toPoint())

def test_selection_keyboard_cancel_and_retained_ids():
    w, image, targets = canvas()
    click(w, 1)
    click(w, 3, Qt.ControlModifier)
    assert w.selected_ids == ('1', '3')
    click(w, 4, Qt.ShiftModifier)
    assert w.selected_ids == ('3', '4')
    click(w, 1, Qt.ControlModifier | Qt.ShiftModifier)
    assert w.selected_ids == ('1', '2', '3', '4')
    QTest.keyClick(w, Qt.Key_Home, Qt.ControlModifier)
    assert w.selected_ids == ('1', '2', '3', '4')
    QTest.keyClick(w, Qt.Key_Space, Qt.ControlModifier)
    assert w.selected_ids == ('0', '1', '2', '3', '4')
    w.set_selected(['1', '4'])
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[2]['bounds']).center().toPoint())
    QTest.keyClick(w, Qt.Key_Escape)
    QTest.mouseRelease(w, Qt.LeftButton, pos=w.screen_rect(targets[2]['bounds']).center().toPoint())
    assert w.selected_ids == ('1', '4')
    w.set_source(image, targets[:2])
    assert w.selected_ids == ('1', '4')
    w.set_source(image, targets)
    assert w.selected_ids == ('1', '4')
    assert len(w.selected_runs()) == 2
    assert w.source_point(QPointF(200, 200)) == QPointF(400, 200)
    assert w.screen_rect(PixelRect(0, 0, 800, 400)).top() == 100
    w.close()

def test_handle_select_and_edge_extend_retains_other_run():
    w, image, targets = canvas()
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[1]['bounds']).center().toPoint())
    QTest.mouseRelease(w, Qt.LeftButton, pos=w.screen_rect(targets[1]['bounds']).center().toPoint())
    assert w.selected_ids == ('1',)
    w.set_selected(['1', '4'])
    handles = w.edge_handles()
    rect, start, end, side = next(h for h in handles if h[1] == 1 and h[3] == 'end')
    QTest.mousePress(w, Qt.LeftButton, pos=rect.center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[2]['bounds']).center().toPoint())
    QTest.mouseRelease(w, Qt.LeftButton, pos=w.screen_rect(targets[2]['bounds']).center().toPoint())
    assert w.selected_ids == ('1', '2', '4')
    w.close()

def test_signals_accessibility_and_animation_finish():
    w, image, targets = canvas()
    copied, activated, changed = [], [], []
    w.copy_requested.connect(lambda: copied.append(True))
    w.activated.connect(activated.append)
    w.selection_changed.connect(changed.append)
    QTest.keyClick(w, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(w, Qt.Key_C, Qt.ControlModifier)
    QTest.keyClick(w, Qt.Key_End, Qt.ControlModifier)
    QTest.keyClick(w, Qt.Key_Return)
    assert copied == [True] and activated == ['4']
    assert changed[-1] == ('4',)
    assert 'Row 4' in w.accessibleDescription()
    assert w.accessibleName() and w.focusPolicy() == Qt.StrongFocus
    w.reduced_motion = False
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[2]['bounds']).center().toPoint())
    for _ in range(50):
        if w.animation.state() == QAbstractAnimation.State.Stopped:
            break
        QTest.qWait(20)
    assert w._preview == w.run_rect([2])
    QTest.mouseRelease(w, Qt.LeftButton, pos=w.screen_rect(targets[2]['bounds']).center().toPoint())
    assert w.selected_ids == ('2',)
    w.close()

def test_anchor_survives_refresh_and_offscreen_rows():
    w, image, targets = canvas()
    click(w, 0)
    click(w, 2, Qt.ShiftModifier)
    w.set_source(image, targets)
    click(w, 4, Qt.ShiftModifier)
    assert w.selected_ids == ('0', '1', '2', '3', '4')
    w.set_source(image, targets[3:])
    click(w, 0, Qt.ShiftModifier)
    assert w.selected_ids == ('0', '1', '2', '3')
    assert w._anchor == '0'
    w.close()


def test_drag_catch_holds_near_edge_and_range_previews_before_commit():
    w, _, targets = canvas()
    w.set_selected(['1', '4'])
    edge = next(h[0] for h in w.edge_handles() if h[1] == 1 and h[3] == 'end')
    QTest.mousePress(w, Qt.LeftButton, pos=edge.center().toPoint())
    end = w.screen_rect(targets[2]['bounds']).center().toPoint()
    QTest.mouseMove(w, end)
    assert w._preview == w.run_rect([1, 2])
    assert w.selected_ids == ('1', '4')  # A provisional drag is not a saved selection.
    QTest.mouseRelease(w, Qt.LeftButton, pos=end)
    assert w.selected_ids == ('1', '2', '4')
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    row = w.screen_rect(targets[0]['bounds'])
    QTest.mouseMove(w, row.center().toPoint())
    held = QPointF(row.right()+15, row.center().y()).toPoint()
    QTest.mouseMove(w, held)
    assert w._preview == w.run_rect([0])
    QTest.mouseRelease(w, Qt.LeftButton, pos=held)
    assert w.selected_ids == ('0',)
    w.close()


def test_free_drop_and_interrupted_drag_restore_expected_state():
    from PySide6.QtCore import QEvent
    w, _, targets = canvas()
    w.set_selected(['1', '4'])
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[0]['bounds']).center().toPoint())
    APP.sendEvent(w, QEvent(QEvent.WindowDeactivate))
    assert w._drag is None and w._preview.isEmpty()
    assert w.selected_ids == ('1', '4')
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    outside = QPointF(390, 390).toPoint()
    QTest.mouseMove(w, outside)
    QTest.mouseRelease(w, Qt.LeftButton, pos=outside)
    assert w.selected_ids == ()
    w.close()
