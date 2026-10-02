import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QObject, Signal, Qt, QRectF, QPointF
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QCloseEvent
from PySide6.QtTest import QTest
from spellcursor.desktop import DesktopSpellcursor
from spellcursor.journal import Journal

APP = QApplication.instance() or QApplication([])

class Source(QObject):
    snapshot_ready = Signal(object)
    failed = Signal(str)
    def start(self): pass
    def stop(self): pass
    def request_scroll(self, direction): pass

def test_live_backup_selection_and_unload(tmp_path):
    journal = Journal(tmp_path / 'live.sqlite3')
    surface = DesktopSpellcursor(journal=journal, source=Source())
    scope = 'discord:123'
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
    assert surface.magnified_text.toPlainText() == 'Original'
    assert journal.selected(scope) == ['100']
    surface.accept_snapshot(dict(scope='discord:456',messages=[],window=None,status='Empty',complete=True))
    assert not surface.selected_ids
    surface.accept_snapshot(snapshot())
    assert surface.selected_ids == ('100',)
    surface.close()
    journal.close()

def test_desktop_coordinates_stay_one_to_one_and_actions_work(tmp_path):
    journal = Journal(tmp_path / 'geometry.sqlite3')
    surface = DesktopSpellcursor(journal=journal, source=Source())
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
    from PySide6.QtCore import QEvent
    edge = surface.handles[1]
    QTest.mousePress(edge, Qt.LeftButton)
    assert surface._drag
    APP.sendEvent(edge, QEvent(QEvent.UngrabMouse))
    assert surface._drag is None
    assert surface.selected_ids == ('1','2')
    surface.magnify.setChecked(True)
    assert surface.magnified_text.toPlainText() == 'First\n\nSecond'
    surface.reading.setChecked(True)
    assert not surface.shade.isHidden()
    surface.pause_capture()
    assert not surface.targets and surface.shade.isHidden() and surface.toolbar.isHidden()
    assert surface.selected_ids == ('1','2')
    assert [record['text'] for record in surface.selected_records()] == ['First','Second']
    menu = surface.build_menu()
    capture = menu.actions()[0]
    capture.trigger()
    assert surface.running
    capture.trigger()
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
    assert not event.isAccepted() and len(surface._pending_observations) == 1
    monkeypatch.setattr(journal, 'observe', observe)
    surface.start_capture()
    assert surface.running and not surface._pending_observations
    assert journal.latest('sample',['1'])[0]['text'] == 'Keep this'
    surface.close()
    journal.close()

def test_startup_storage_failure_explains_failure_without_capture(monkeypatch):
    import sys
    import sqlite3
    import spellcursor.app as app_module
    import spellcursor.desktop as desktop_module
    messages = []
    def fail():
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
    surface = DesktopSpellcursor(journal=journal, source=Source())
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
    assert opened==[True] and surface.selected_ids==('1',)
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
