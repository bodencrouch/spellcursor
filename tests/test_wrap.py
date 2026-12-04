import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from qtpy.QtCore import QPointF, Qt, QAbstractAnimation
from qtpy.QtGui import QImage
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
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
    from qtpy.QtCore import QEvent
    w, _, targets = canvas()
    w.set_selected(['1', '4'])
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[0]['bounds']).center().toPoint())
    APP.sendEvent(w, QEvent(QEvent.WindowDeactivate))
    assert w._drag is not None and not w._preview.isEmpty()
    assert w.selected_ids == ('1', '4')
    w._cancel()
    assert w._drag is None and w._preview.isEmpty()
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    outside = QPointF(390, 390).toPoint()
    QTest.mouseMove(w, outside)
    QTest.mouseRelease(w, Qt.LeftButton, pos=outside)
    assert w.selected_ids == ('1', '4')
    w.close()


def test_lost_grab_preserves_normal_release_and_cancels_stolen_grab(monkeypatch):
    from qtpy.QtCore import QEvent
    from qtpy.QtWidgets import QWidget
    w, _, targets = canvas()
    w.set_selected(['1', '4'])
    destination = w.screen_rect(targets[2]['bounds']).center().toPoint()
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, destination)
    APP.sendEvent(w, QEvent(QEvent.UngrabMouse))
    assert w._drag is not None
    QTest.mouseRelease(w, Qt.LeftButton, pos=destination)
    assert not w._lost_grab_timer.isActive() and w._lost_grab_drag is None
    APP.processEvents()
    assert w.selected_ids == ('2',)

    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[0]['bounds']).center().toPoint())
    foreign = QWidget()
    with monkeypatch.context() as patch:
        patch.setattr(QApplication, 'mouseButtons', lambda: Qt.LeftButton)
        patch.setattr(QWidget, 'mouseGrabber', lambda: foreign)
        APP.sendEvent(w, QEvent(QEvent.UngrabMouse))
        APP.processEvents()
        assert w._drag is None
    assert w.selected_ids == ('2',) and w._preview.isEmpty()
    QTest.mouseRelease(w, Qt.LeftButton, pos=destination)
    foreign.close()
    w.close()


def test_border_press_morph_origin_and_active_run():
    w, _, _ = canvas()
    w.set_selected(['1', '3'])
    w._focus = 3
    assert w.active_run() == [3]
    edge = next(h[0] for h in w.edge_handles() if h[1] == 3 and h[3] == 'end')
    QTest.mousePress(w, Qt.LeftButton, pos=edge.center().toPoint())
    assert w._preview == w.run_rect([3])
    w._cancel()
    w.close()


def test_edge_resize_preserves_anchor_and_keyboard_cursor():
    w, _, _ = canvas()
    click(w, 1)
    click(w, 2, Qt.ShiftModifier)
    w.resize_run(1, 2, 'end', 3)
    assert w._anchor == '1' and w._focus == 3
    w.resize_run(1, 3, 'start', 0, move_cursor=False)
    assert w._anchor == '1' and w._focus == 3
    assert w.selected_ids == ('0', '1', '2', '3')
    w.close()


def test_actual_drag_replaces_with_modifiers_and_cancel_restores_cursor():
    w, _, targets = canvas()
    click(w, 1)
    click(w, 3, Qt.ControlModifier)
    before = (w._focus, w._anchor, QPointF(w.handle_position))
    QTest.mousePress(w, Qt.LeftButton, Qt.ControlModifier | Qt.ShiftModifier, w.handle_rect().center().toPoint())
    end = w.screen_rect(targets[2]['bounds']).center().toPoint()
    QTest.mouseMove(w, end)
    QTest.mouseRelease(w, Qt.LeftButton, Qt.ControlModifier | Qt.ShiftModifier, end)
    assert w.selected_ids == ('2',)
    click(w, 3)
    before = (w._focus, w._anchor, QPointF(w.handle_position))
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[0]['bounds']).center().toPoint())
    w._focus, w._anchor, w.handle_position = 0, '0', QPointF(80, 80)
    w._cancel()
    assert (w._focus, w._anchor, w.handle_position) == before
    w.close()


def test_free_pointer_moves_immediately_and_edge_has_no_catch():
    w, _, targets = canvas()
    w.reduced_motion = False
    QTest.mousePress(w, Qt.LeftButton, pos=w.handle_rect().center().toPoint())
    QTest.mouseMove(w, QPointF(390, 390).toPoint())
    assert w._preview.center() == QPointF(390, 390)
    w._cancel()
    w.set_selected(['1'])
    edge = next(h[0] for h in w.edge_handles() if h[3] == 'end')
    QTest.mousePress(w, Qt.LeftButton, pos=edge.center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[2]['bounds']).center().toPoint())
    assert w._feedback_kind != 'catch'
    w._cancel()
    w.close()


def test_committed_selection_morphs_from_circle_and_reselection_pulses():
    w, _, targets = canvas()
    w.reduced_motion = False
    click(w, 2)
    assert w.active_rect() == w.handle_rect()
    assert w.animation.endValue() == w.run_rect([2])
    w.animation.setCurrentTime(95)
    assert w._glyph_alpha == 0 and 0 < w._background_alpha < 255
    assert 14 < w._radius < 23
    w.animation.setCurrentTime(190)
    assert w.active_rect() == w.run_rect([2])
    assert w._radius == 14 and w._background_alpha == 0
    w.feedback.setCurrentTime(360)
    click(w, 2)
    assert w.feedback.state() == QAbstractAnimation.Running
    assert w._feedback_kind == 'closure'
    QTest.mousePress(w, Qt.LeftButton, pos=w.run_rect([2]).bottomLeft().toPoint())
    assert w._preview == w.run_rect([2])
    w._cancel()
    w.close()


def test_pointer_edge_updates_cursor_without_changing_anchor():
    w, _, targets = canvas()
    click(w, 1)
    click(w, 2, Qt.ShiftModifier)
    edge = next(h[0] for h in w.edge_handles() if h[3] == 'end')
    QTest.mousePress(w, Qt.LeftButton, pos=edge.center().toPoint())
    QTest.mouseMove(w, w.screen_rect(targets[4]['bounds']).center().toPoint())
    assert w._focus == 4 and w._anchor == '1'
    assert w.selected_ids == ('1', '2')
    w._cancel()
    assert w._focus == 2 and w._anchor == '1'
    w.close()


def test_active_handles_follow_committed_morph():
    w, _, _ = canvas()
    w.reduced_motion=False
    click(w,2)
    w.animation.setCurrentTime(95)
    rect=w.active_rect()
    start,end=w.edge_handles()
    assert start[0].center().x()==rect.center().x()
    assert start[0].center().y()==rect.top()
    assert end[0].center().y()==rect.bottom()
    w.close()
