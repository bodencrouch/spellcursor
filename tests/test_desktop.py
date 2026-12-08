import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from qtpy.QtCore import QObject, Signal, Qt, QRectF, QPointF
from qtpy.QtWidgets import QApplication, QMessageBox
from qtpy.QtGui import QCloseEvent, QCursor, QImage, QPainter
from qtpy.QtTest import QTest
from spellcursor.ui.desktop import DesktopSpellcursor
from spellcursor.storage.journal import Journal

APP = QApplication.instance() or QApplication([])

class Source(QObject):
    snapshot_ready = Signal(object)
    failed = Signal(str)
    def start(self): pass
    def stop(self): pass
    def request_scroll(self, direction): pass


class _TestProvider:
    key = 'example-chat'
    display_name = 'ExampleChat'
    source_name = 'example-chat-accessibility'
    identity_name = 'example-message-id'

def test_deleting_animating_surface_disconnects_mask_callback(tmp_path, monkeypatch):
    import sys
    import traceback
    from qtpy.QtCore import QCoreApplication, QEvent
    failures = []
    monkeypatch.setattr(sys, 'excepthook', lambda *error: failures.append(''.join(traceback.format_exception(*error))))
    journal = Journal(tmp_path / 'deleted.sqlite3')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    surface.animation.setDuration(10000)
    surface.animation.setStartValue(QRectF(10, 10, 46, 46))
    surface.animation.setEndValue(QRectF(20, 20, 46, 46))
    surface.animation.start()
    # Stop/release ordinary resources, then exercise destruction with an active
    # child animation. Its stateChanged signal must not call a deleted widget.
    surface.close()
    surface.animation.start()
    surface.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    APP.processEvents()
    assert failures == []
    journal.close()

def test_live_backup_selection_and_unload(tmp_path):
    journal = Journal(tmp_path / 'live.sqlite3')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    scope = 'example-chat:123'
    def snapshot(text='Original', messages=True):
        return dict(scope=scope, messages=[dict(id='100', text=text, author='A', source_time='10:00', bounds=[50,50,200,80])] if messages else [], window=[0,0,800,600], status='Ready', complete=True)
    surface.accept_snapshot(snapshot())
    surface.set_selected(['100'])
    surface.accept_snapshot(snapshot(messages=False))
    assert surface.selected_ids == ('100',)
    assert surface.selected_records()[0]['text'] == 'Original'
    surface.accept_snapshot(snapshot('Edited'))
    assert [r['text'] for r in journal.observations(scope, '100')] == ['Original','Edited']
    assert surface.selected_records()[0]['text'] == 'Original'
    surface.magnify.setChecked(True)
    assert 'Original' in surface.magnified_text.toPlainText()
    assert 'Edited' not in surface.magnified_text.toPlainText()
    assert journal.selected(scope) == ['100']
    surface.accept_snapshot(dict(scope='example-chat:456',messages=[],window=None,status='Empty',complete=True))
    assert not surface.selected_ids
    surface.accept_snapshot(snapshot())
    assert surface.selected_ids == ('100',)
    surface.close()
    journal.close()

def test_desktop_coordinates_stay_one_to_one_and_actions_work(tmp_path):
    journal = Journal(tmp_path / 'geometry.sqlite3')
    unconfigured = DesktopSpellcursor(journal=journal, source=Source())
    assert unconfigured.start_capture() is False
    unconfigured.close()

    surface = DesktopSpellcursor(journal=journal, source=Source(), provider=_TestProvider())
    surface.start_capture()
    surface.resize(700, 400)  # A compositor can reserve taskbar space.
    surface.accept_snapshot(dict(scope='sample',complete=True,messages=[
        dict(id='1',text='First',bounds=[50,50,300,60]),
        dict(id='2',text='Second',bounds=[50,120,300,60])]))
    assert surface.screen_rect(surface.targets[0]['bounds']) == QRectF(50,50,300,60)
    assert surface.source_point(QPointF(100,100)) == QPointF(100,100)
    surface.set_selected(['1','2'])
    assert surface.run_rect([0,1]) == QRectF(46,47,308,136)
    assert not surface.toolbar.isHidden()
    surface.set_selected(['1'])
    QTest.keyClick(surface.handles[1], Qt.Key_Down)
    assert surface.selected_ids == ('1','2')
    from qtpy.QtCore import QEvent
    edge = surface.handles[1]
    QTest.mousePress(edge, Qt.LeftButton)
    assert surface._drag
    APP.sendEvent(edge, QEvent(QEvent.UngrabMouse))
    assert surface._drag is None
    assert surface.selected_ids == ('1','2')
    surface.magnify.setChecked(True)
    assert surface.magnified_text.toPlainText() == 'First\n\nSecond'
    assert surface.run_rect([0,1]).contains(QRectF(surface.magnified_text.geometry()))
    surface.reading.setChecked(True)
    assert not surface.shade.isHidden()
    surface.pause_capture()
    assert not surface.targets and surface.shade.isHidden() and surface.toolbar.isHidden()
    assert surface.selected_ids == ('1','2')
    assert [record['text'] for record in surface.selected_records()] == ['First','Second']
    menu = surface.build_menu()
    assert any('About Spellcursor' in action.text() for action in menu.actions())
    surface.start_capture()
    assert surface.running
    surface.pause_capture()
    assert not surface.running
    surface.close()
    journal.close()

def test_failed_observation_stays_pending_until_retry(tmp_path, monkeypatch):
    journal = Journal(tmp_path / 'retry.sqlite3')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    observe = journal.observe
    def fail(**record):
        raise OSError('Storage unavailable')
    monkeypatch.setattr(journal, 'observe', fail)
    surface.accept_snapshot(dict(scope='sample',complete=True,messages=[dict(id='1',text='Keep this',bounds=[50,50,300,60])]))
    assert not surface.running and len(surface._pending_observations) == 1
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: None)
    event = QCloseEvent()
    surface.closeEvent(event)
    assert event.isAccepted()
    # Closing is safe because the failed write remains in the durable queue.
    # A closed host's SQLite spool must never be reused for retry.
    from spellcursor.storage.spool import ObservationSpool
    queued = ObservationSpool(surface._spool_path)
    assert len(queued) == 1
    queued.close()
    monkeypatch.setattr(journal, 'observe', observe)
    surface = DesktopSpellcursor(journal=journal, source=Source(), provider=_TestProvider())
    surface.start_capture()
    assert surface.running and not surface._pending_observations
    assert journal.latest('sample',['1'])[0]['text'] == 'Keep this'
    surface.close()
    journal.close()

def test_explicit_pause_discards_late_snapshot_until_restart(tmp_path):
    journal = Journal(tmp_path / 'paused.sqlite3')
    surface = DesktopSpellcursor(journal=journal, source=Source(), provider=_TestProvider())
    snapshot = dict(scope='sample', complete=True, messages=[
        dict(id='1', text='Late snapshot', bounds=[50,50,300,60])])
    surface.pause_capture()
    surface.accept_snapshot(snapshot)
    assert not surface.targets
    assert journal.latest('sample', ['1']) == []
    surface.pause_capture()  # Repeated pause remains inert.
    surface.start_capture()
    surface.accept_snapshot(snapshot)
    assert surface.targets
    assert journal.latest('sample', ['1'])[0]['text'] == 'Late snapshot'
    surface.close()
    journal.close()

def test_startup_storage_failure_explains_failure_without_capture(monkeypatch):
    import sys
    import sqlite3
    import spellcursor.app as app_module
    import spellcursor.ui.desktop as desktop_module
    messages = []
    def fail(*args, **kwargs):
        raise sqlite3.DatabaseError('Invalid local database')
    monkeypatch.setattr(desktop_module, 'DesktopSpellcursor', fail)
    monkeypatch.setattr(QMessageBox, 'critical', lambda *args: messages.append(args[2]))
    monkeypatch.setattr(sys, 'argv', ['spellcursor'])
    assert app_module.main() == 1
    assert len(messages) == 1 and 'Capture has not started' in messages[0]


def test_cancelled_drag_does_not_move_handle_and_free_drop_stays_reachable(tmp_path):
    journal = Journal(tmp_path / 'drag.sqlite3')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    surface.resize(700, 400)
    surface.show()
    surface.place_handle(QPointF(500, 300))
    original = QPointF(surface.handle_position)
    QTest.mousePress(surface, Qt.LeftButton, pos=surface.handle_rect().center().toPoint())
    QTest.mouseMove(surface, QPointF(200, 200).toPoint())
    QTest.keyClick(surface, Qt.Key_Escape)
    QTest.mouseRelease(surface, Qt.LeftButton, pos=QPointF(200, 200).toPoint())
    assert surface.handle_position == original
    surface.place_handle(QPointF(9999, -500))
    assert surface.rect().contains(surface.handle_rect().toAlignedRect())
    surface.magnify.setChecked(True)
    surface.reading.setChecked(True)
    QTest.keyClick(surface, Qt.Key_Escape)
    assert not surface.magnify.isChecked() and not surface.reading.isChecked()
    surface.close()
    journal.close()


def test_selection_write_failure_restores_visible_selection_and_scope_loading(tmp_path, monkeypatch):
    journal = Journal(tmp_path / 'selection-failure.sqlite')
    surface = DesktopSpellcursor(journal=journal, source=Source(), provider=_TestProvider())
    def snapshot(scope):
        return dict(scope=scope,complete=True,messages=[dict(id='1',text='One',bounds=[50,50,200,60]),dict(id='2',text='Two',bounds=[50,120,200,60])])
    surface.accept_snapshot(snapshot('room'))
    surface.set_selected(['1'])
    original = journal.set_selected
    def fail(*args): raise OSError('Disk full')
    monkeypatch.setattr(journal, 'set_selected', fail)
    surface.set_selected(['2'])
    assert surface.selected_ids == ('1',)
    assert surface.selected_records()[0]['text'] == 'One'
    surface.accept_snapshot(snapshot('other'))
    assert not surface._loading and not surface.running
    monkeypatch.setattr(journal, 'set_selected', original)
    surface.start_capture()
    surface.accept_snapshot(snapshot('other'))
    surface.set_selected(['2'])
    assert journal.selected('other') == ['2']
    surface.close();journal.close()


def test_click_jitter_opens_menu_without_clearing_offscreen_selection(tmp_path, monkeypatch):
    journal=Journal(tmp_path/'jitter.sqlite')
    surface=DesktopSpellcursor(journal=journal,source=Source())
    surface.scope='room';journal.observe('room','1','Keep me');surface.set_selected(['1'])
    surface.resize(700,400);surface.show();surface.place_handle(QPointF(500,300))
    opened=[];monkeypatch.setattr(surface,'menu',lambda point:opened.append(True))
    point=surface.handle_rect().center().toPoint()
    QTest.mousePress(surface,Qt.LeftButton,pos=point)
    QTest.mouseMove(surface,point+QPointF(1,1).toPoint())
    QTest.mouseRelease(surface,Qt.LeftButton,pos=point+QPointF(1,1).toPoint())
    assert opened==[] and surface.selected_ids==('1',)
    surface.close();journal.close()


def test_edge_keyboard_focus_follows_message_when_earlier_run_remounts(tmp_path):
    journal = Journal(tmp_path / 'edge-focus.sqlite')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    surface.resize(700, 600)
    surface.show()
    surface.activateWindow()
    def snapshot(ids):
        surface.accept_snapshot(dict(scope='room', complete=True, messages=[
            dict(id=str(i), text=str(i), bounds=[50, 30 + row*70, 300, 60])
            for row, i in enumerate(ids)]))
        APP.processEvents()
    snapshot([1, 2, 3, 4, 5])
    surface.set_selected(['1', '3'])
    snapshot([2, 3, 4, 5])
    surface.handles[1].setFocus()
    APP.processEvents()
    assert APP.focusWidget().edge_key == ('3', 'end')
    snapshot([1, 2, 3, 4, 5])
    focused = APP.focusWidget()
    assert focused is surface.handles[3]
    assert focused.edge_key == ('3', 'end')
    QTest.keyClick(focused, Qt.Key_Down)
    assert surface.selected_ids == ('1', '3', '4')
    assert APP.focusWidget().edge_key == ('4', 'end')
    QTest.keyClick(APP.focusWidget(), Qt.Key_Down)
    assert surface.selected_ids == ('1', '3', '4', '5')
    assert APP.focusWidget().edge_key == ('5', 'end')
    snapshot([1, 2])
    assert APP.focusWidget() is surface
    surface.close()
    journal.close()


def test_toolbar_uses_prototype_reveal_and_active_run(tmp_path):
    journal = Journal(tmp_path/'toolbar-parity.sqlite')
    surface = DesktopSpellcursor(journal=journal,source=Source())
    surface.resize(700,600);surface.show()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[
        dict(id=str(i),text=f'Message {i}',bounds=[50,30+i*80,400,60]) for i in range(5)]))
    surface._anchor='0';surface._focus=1
    surface.set_selected(['0','2','4'])
    assert surface.active_run()==[0]
    assert surface.toolbar.graphicsEffect().opacity()==0
    assert surface._toolbar_delay.interval()==100
    assert surface._toolbar_fade.duration()==160
    for _ in range(40):
        if surface.toolbar.graphicsEffect().opacity()==1:
            break
        QTest.qWait(25)
    assert surface.toolbar.graphicsEffect().opacity()==1
    assert surface.toolbar.height()==33
    surface.set_selected([])
    surface.reduced_motion=True
    surface.set_selected(['2'])
    assert surface.toolbar.graphicsEffect().opacity()==1
    surface.close();journal.close()


def test_morph_mask_tracks_shape_and_reading_preserves_documents(tmp_path):
    journal = Journal(tmp_path/'morph-mask.sqlite')
    surface = DesktopSpellcursor(journal=journal,source=Source())
    surface.show()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[
        dict(id='1',text='Captured text',bounds=[50,300,400,60])]))
    surface.set_selected(['1'])
    assert surface.mask().contains(surface.active_rect().center().toPoint())
    surface.magnify.setChecked(True)
    document = surface.reader_document([0])
    surface.refresh_reading()
    assert surface.reader_document([0]) is document
    surface.close();journal.close()


def test_free_drop_keeps_circle_at_drop_location(tmp_path):
    journal = Journal(tmp_path/'free-drop.sqlite')
    surface = DesktopSpellcursor(journal=journal,source=Source())
    surface.reduced_motion=True
    surface.resize(700,600);surface.show()
    surface.place_handle(QPointF(80,80))
    QTest.mousePress(surface,Qt.LeftButton,pos=QPointF(103,103).toPoint())
    QTest.mouseMove(surface,QPointF(303,253).toPoint())
    QTest.mouseRelease(surface,Qt.LeftButton,pos=QPointF(303,253).toPoint())
    assert surface.active_rect()==surface.handle_rect()
    assert surface.active_rect().center()==QPointF(303,253)
    surface.close();journal.close()


def test_dragging_across_unrecognized_space_preserves_saved_selection(tmp_path):
    journal=Journal(tmp_path/'cross-window-drag.sqlite')
    surface=DesktopSpellcursor(journal=journal,source=Source())
    surface.reduced_motion=True;surface.resize(700,600);surface.show()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[
        dict(id='1',text='Pinned',bounds=[50,80,240,60]),
        dict(id='2',text='Provisional',bounds=[50,160,240,60])]))
    surface.set_selected(['1'])
    assert journal.selected('room')==['1']
    start=QPointF(surface.active_rect().left()+5,surface.active_rect().top()+1).toPoint()
    target=surface.screen_rect(surface.targets[1]['bounds']).center().toPoint()
    outside=QPointF(650,520).toPoint()
    QTest.mousePress(surface,Qt.LeftButton,pos=start)
    QTest.mouseMove(surface,target)
    assert surface.provisional_selection_ids()=={'2'}
    assert surface.selected_ids==('1',)
    assert journal.selected('room')==['1']
    QTest.mouseMove(surface,outside)
    QTest.mouseRelease(surface,Qt.LeftButton,pos=outside)
    assert surface.selected_ids==('1',)
    assert journal.selected('room')==['1']
    surface.close();journal.close()


def test_drop_on_recognized_foreign_element_preserves_message_selection(tmp_path, monkeypatch):
    journal=Journal(tmp_path/'cross-app-drop.sqlite')
    surface=DesktopSpellcursor(journal=journal,source=Source())
    surface.reduced_motion=True;surface.resize(700,400);surface.show()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[
        dict(id='1',text='Pinned message',bounds=[50,80,240,60]),
        dict(id='2',text='Another message',bounds=[50,160,240,60])]))
    surface.set_selected(['1'])
    selected_before=journal.selected('room')
    point=QPointF(450,220)
    target={'role':'button','name':'Open settings','description':'Settings button',
            'bounds':[450,220,120,40]}
    shown=[]
    monkeypatch.setattr(surface,'show_element_actions',lambda element,position: shown.append((element,position)))
    start=surface.active_rect().center().toPoint()
    QTest.mousePress(surface,Qt.LeftButton,pos=start)
    QTest.mouseMove(surface,point.toPoint())
    QCursor.setPos(surface.mapToGlobal(point.toPoint()))
    surface.accept_element(target)
    assert surface._generic_target == target
    assert surface.selected_ids == ('1',)
    assert journal.selected('room') == selected_before == ['1']
    rendered=QImage(surface.size(),QImage.Format_ARGB32_Premultiplied)
    rendered.fill(Qt.transparent)
    painter=QPainter(rendered);surface.render(painter,QPointF(0,0).toPoint());painter.end()
    pinned=surface.run_rect([0])
    pin_alpha=max(rendered.pixelColor(x,y).alpha()
                  for x in range(max(0,round(pinned.left())-3),
                                 min(rendered.width(),round(pinned.right())+4))
                  for y in range(max(0,round(pinned.top())-3),
                                 min(rendered.height(),round(pinned.bottom())+4)))
    assert pin_alpha >= 160, 'the saved message wrap stays visible while probing another app'
    QTest.mouseRelease(surface,Qt.LeftButton,pos=point.toPoint())
    assert surface.selected_ids == ('1',)
    assert journal.selected('room') == selected_before
    assert shown and shown[0][0] == target
    surface.close();journal.close()


def test_stationary_edge_click_preserves_pinned_selection(tmp_path):
    journal=Journal(tmp_path/'edge-click.sqlite')
    surface=DesktopSpellcursor(journal=journal,source=Source())
    surface.reduced_motion=True;surface.show()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[
        dict(id='1',text='One',bounds=[50,80,400,60]),
        dict(id='2',text='Two',bounds=[50,150,400,60])]))
    surface.set_selected(['1','2'])
    QTest.mouseClick(surface.handles[0],Qt.LeftButton)
    assert surface.selected_ids==('1','2')
    assert journal.selected('room')==['1','2']
    surface.close();journal.close()


def test_magnify_toggle_detaches_documents_before_deferred_delete(tmp_path):
    from qtpy.QtCore import QCoreApplication, QEvent
    journal=Journal(tmp_path/'reader-lifetime.sqlite')
    surface=DesktopSpellcursor(journal=journal,source=Source())
    surface.reduced_motion=True;surface.show()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[
        dict(id=str(i),text=f'Text {i}',bounds=[50,80+i*70,400,60]) for i in range(3)]))
    surface.set_selected(['0','2']);surface.magnify.setChecked(True)
    surface.magnify.setChecked(False)
    QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
    surface.magnify.setChecked(True)
    assert [r.toPlainText() for r in surface._readers]==['Text 0','Text 2']
    surface.handles[0].setFocus(Qt.TabFocusReason)
    APP.processEvents()
    assert surface.handles[0].property('focusVisible')
    surface.close();journal.close()


def test_bottom_magnify_never_shrinks_source_wrap(tmp_path):
    journal=Journal(tmp_path/'bottom-reader.sqlite')
    surface=DesktopSpellcursor(journal=journal,source=Source())
    surface.reduced_motion=True;surface.resize(700,600);surface.show()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[
        dict(id='1',text='Long captured text '*30,bounds=[50,560,400,35])]))
    surface.set_selected(['1'])
    original=surface.run_rect([0])
    surface.magnify.setChecked(True)
    assert surface.run_rect([0]).contains(original)
    surface.close();journal.close()


def test_notes_action_uses_pinned_message_and_survives_unload(tmp_path):
    journal=Journal(tmp_path/'notes-action.sqlite')
    surface=DesktopSpellcursor(journal=journal,source=Source());surface.reduced_motion=True
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[dict(id='1',text='Original',bounds=[50,80,400,60])]))
    surface.set_selected(['1'])
    surface.note_button.click()
    assert surface.note_editor.basis['text']=='Original'
    surface.note_editor.notes.setPlainText('Remember this');assert surface.note_editor.save()
    surface.note_editor.close()
    surface.accept_snapshot(dict(scope='room',complete=True,messages=[]))
    surface.show_notes()
    assert surface.notes_window.records.count()==1
    surface.notes_window.records.setCurrentRow(0);surface.notes_window.open_current()
    assert surface.notes_window.editor.notes.toPlainText()=='Remember this'
    surface.close();journal.close()
