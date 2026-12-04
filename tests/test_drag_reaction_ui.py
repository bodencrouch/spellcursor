from test_desktop import Source, DesktopSpellcursor, Journal, QTest, QCursor, QImage, QPainter, QPointF, Qt


def test_drop_requires_left_release_at_the_recognized_point(tmp_path, monkeypatch):
    from qtpy.QtCore import QEvent
    from qtpy.QtGui import QMouseEvent
    journal = Journal(tmp_path / 'release.sqlite')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    surface.reduced_motion = True
    surface.resize(700, 400)
    surface.show()
    surface.accept_snapshot(dict(scope='room', complete=True, messages=[
        dict(id='1', text='Pinned', bounds=[50, 80, 240, 60])]))
    surface.set_selected(['1'])
    menus = []
    monkeypatch.setattr(surface, 'show_element_actions', lambda *args: menus.append(args))
    point = QPointF(450, 220).toPoint()
    global_point = surface.mapToGlobal(point)
    QTest.mousePress(surface, Qt.LeftButton, pos=surface.active_rect().center().toPoint())
    QTest.mouseMove(surface, point)
    QCursor.setPos(global_point)
    surface.accept_element(dict(role='button', name='Example', description='',
        bounds=[global_point.x()-5, global_point.y()-5, 120, 40],
        point=(global_point.x(), global_point.y())))
    assert surface._generic_target is not None
    drag, press = surface._drag, QPointF(surface._press)
    right_release = QMouseEvent(QEvent.MouseButtonRelease, QPointF(point),
        QPointF(global_point), Qt.RightButton, Qt.LeftButton, Qt.NoModifier)
    surface.mouseReleaseEvent(right_release)
    assert surface._drag is drag and surface._press == press
    assert surface._generic_target is not None and menus == []
    # The new release is still inside the element, but its exact point was
    # never probed. It must not open an action menu based on the old result.
    release_point = point + QPointF(2, 0).toPoint()
    QTest.mouseRelease(surface, Qt.LeftButton, pos=release_point)
    assert menus == [] and surface._drag is None and surface._press is None
    assert surface.selected_ids == ('1',)
    rest = QPointF(surface.handle_position)
    QTest.mouseRelease(surface, Qt.LeftButton, pos=point)
    assert surface.handle_position == rest and menus == []
    surface.close()
    journal.close()


def test_extension_drag_feedback_repeated_cancel_and_malformed_target(tmp_path, monkeypatch):
    from test_drag_reactions import catalog
    journal = Journal(tmp_path / 'reaction.sqlite')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    surface.extension_catalog = catalog(tmp_path, target_roles=['button'],
                                        reaction_label='Release for local notes')
    surface.reduced_motion = True
    surface.resize(700, 400)
    surface.show()
    surface.accept_snapshot(dict(scope='room', complete=True, messages=[
        dict(id='1', text='Pinned', bounds=[50, 80, 240, 60])]))
    surface.set_selected(['1'])
    calls = []
    monkeypatch.setattr(surface, '_run_extension_action', lambda action: calls.append(action))
    point = QPointF(450, 220).toPoint()
    global_point = surface.mapToGlobal(point)
    target = dict(role='button', name='Example', description='',
                  bounds=[global_point.x()-5, global_point.y()-5, 120, 40])
    for _ in range(2):
        QTest.mousePress(surface, Qt.LeftButton, pos=surface.active_rect().center().toPoint())
        QTest.mouseMove(surface, point)
        QCursor.setPos(global_point)
        surface.accept_element(target)
        assert len(surface._element_reactions(surface._generic_target)) == 1
        assert 'Release for local notes' in surface._status
        assert 'Release for local notes' in surface.accessibleDescription()
        surface._restore_drag_baseline()
        assert 'Release for local notes' in surface.accessibleDescription()
        stale = dict(target, point=(global_point.x()-1, global_point.y()))
        surface.accept_element(stale)
        assert surface._generic_target is None
        assert 'Release for local notes' not in surface.accessibleDescription()
        surface.accept_element(dict(target, point=(global_point.x(), global_point.y())))
        assert surface._generic_target is not None
        assert surface.selected_ids == ('1',)
        assert not calls, 'drag feedback must never execute an extension workflow'
        image = QImage(surface.size(), QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        surface.render(painter, QPointF(0, 0).toPoint())
        painter.end()
        assert not image.isNull()
        surface.accept_element(dict(target, bounds=['bad', 0, 20, 20]))
        assert surface._generic_target is None
        surface.accept_element(target)
        QTest.keyClick(surface, Qt.Key_Escape)
        assert surface._generic_target is None
        assert surface._drag is None
        assert journal.selected('room') == ['1']
    from spellcursor.desktop import QMenu
    menus = []
    from qtpy.QtCore import QTimer, QCoreApplication, QEvent
    def dismiss_menu():
        menu = surface.findChildren(QMenu)[-1]
        menus.append(menu)
        menu.close()
    QTimer.singleShot(0, dismiss_menu)
    surface.show_element_actions(target, global_point)
    assert not calls, 'opening the drop menu does not run a workflow'
    extension_action = menus[0].actions()[-1]
    assert 'example.controls' in extension_action.text()
    extension_action.trigger()
    assert len(calls) == 1
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not surface.findChildren(QMenu)
    QTimer.singleShot(0, dismiss_menu)
    surface.show_element_actions(target, global_point)
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not surface.findChildren(QMenu), 'dismissed target menus must not accumulate'
    assert len(calls) == 1
    surface.close()
    journal.close()
