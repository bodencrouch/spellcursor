"""Read only Discord's exposed accessibility tree; never interpret absence as deletion."""
from __future__ import annotations

import re
import time
import json
import subprocess
import sys

from PySide6.QtCore import QCoreApplication, QObject, QThread, QTimer, Signal, Slot

_ROW = re.compile(r"chat-messages-(\d+)-(\d+)\Z")
# Parentless threads stay alive after a panel closes, until their bounded read exits.
_RUNNING: set[QThread] = set()


class _Limit(Exception):
    pass


def read_snapshot(*, application=None, max_nodes=6000, timeout=3.0, cancelled=None, allow_inactive=False, _visible_nodes=None):
    """Return visible, exactly identified rows. Incomplete reads retain no deletion meaning.

    ``application`` accepts an AT-SPI-shaped tree for deterministic offline checks.
    The time budget is checked between calls; each native call has a 500 ms timeout.
    """
    result = {'scope': '', 'messages': [], 'window': None,
              'status': 'Discord accessibility is unavailable', 'complete': False}
    deadline = time.monotonic() + timeout
    remaining = max_nodes
    coord = 0
    atspi = None

    def check():
        if time.monotonic() >= deadline or (cancelled and cancelled()):
            raise _Limit()

    def call(method, *args):
        check()
        value = method(*args)
        check()
        return value

    def children(node):
        count = call(node.get_child_count)
        if count < 0 or count > remaining:
            raise _Limit()
        for index in range(count):
            yield call(node.get_child_at_index, index)

    def visit(node):
        nonlocal remaining
        check()
        remaining -= 1
        if remaining < 0 or node is None:
            raise _Limit()
        attrs = call(node.get_attributes) or {}
        if not isinstance(attrs, dict):
            attrs = dict(item.split(':', 1) for item in attrs if ':' in item)
        return attrs.get('id', '')

    def bounds(node):
        component = call(node.get_component_iface)
        if component is None:
            return None
        rect = call(component.get_extents, coord)
        if rect.width <= 0 or rect.height <= 0:
            return None
        return [rect.x, rect.y, rect.width, rect.height]

    def text_content(node):
        """Prefer accessible text; otherwise concatenate leaf names once, in tree order."""
        iface = call(node.get_text_iface)
        if iface is not None:
            count = call(iface.get_character_count)
            if count > 100_000:
                raise _Limit()
            value = call(atspi.Text.get_text, iface, 0, count) if atspi else call(iface.get_text, 0, count)
            if value:
                return value
        child_nodes = list(children(node))
        if not child_nodes:
            return call(node.get_name) or ''
        parts = []
        for child in child_nodes:
            visit(child)
            value = text_content(child)
            if value:
                parts.append(value)
        return ''.join(parts)

    def row_content(node, message_id):
        fields = {'text': '', 'author': '', 'source_time': ''}
        stack = list(reversed(list(children(node))))
        while stack:
            child = stack.pop()
            ident = visit(child)
            field = None
            if ident == f'message-content-{message_id}':
                field = 'text'
            elif ident == f'message-username-{message_id}':
                field = 'author'
            elif ident == f'message-timestamp-{message_id}':
                field = 'source_time'
            if field:
                fields[field] = text_content(child)
            else:
                stack.extend(reversed(list(children(child))))
        return fields

    def clipped(a, b):
        if a is None or b is None:
            return a or b
        x, y = max(a[0], b[0]), max(a[1], b[1])
        return [x, y, max(0, min(a[0] + a[2], b[0] + b[2]) - x),
                max(0, min(a[1] + a[3], b[1] + b[3]) - y)]

    try:
        if application is None:
            import gi
            gi.require_version('Atspi', '2.0')
            from gi.repository import Atspi
            Atspi.set_timeout(500, 500)
            atspi = Atspi
            coord = Atspi.CoordType.SCREEN
            desktop = call(Atspi.get_desktop, 0)
            for app in children(desktop):
                visit(app)
                if call(app.get_name).casefold() == 'discord':
                    application = app
                    break
            if application is None:
                result['status'] = 'Discord was not found in accessibility'
                return result
        stack = [(application, None, None)]
        seen = set()
        while stack:
            node, window, viewport = stack.pop()
            ident = visit(node)
            role = call(node.get_role_name)
            if role in ('frame', 'window', 'dialog'):
                if atspi is not None:
                    states = call(node.get_state_set)
                    if ((not allow_inactive and not states.contains(atspi.StateType.ACTIVE))
                            or not states.contains(atspi.StateType.SHOWING)
                            or states.contains(atspi.StateType.ICONIFIED)):
                        continue
                window = bounds(node)
                viewport = window
            elif role in ('scroll pane', 'list', 'section', 'panel', 'landmark'):
                viewport = clipped(viewport, bounds(node))
            match = _ROW.fullmatch(ident)
            if match:
                if atspi is not None and not call(node.get_state_set).contains(atspi.StateType.SHOWING):
                    continue
                row_bounds = bounds(node)
                if row_bounds is None:
                    continue
                rect = clipped(row_bounds, viewport)
                if window is None or rect is None or rect[2] <= 0 or rect[3] <= 0:
                    continue
                channel_id, message_id = match.groups()
                scope = f'discord:{channel_id}'
                if result['scope'] and result['scope'] != scope:
                    result['status'] = 'Multiple Discord channels are exposed; select one window'
                    result['scope'], result['messages'], result['window'] = '', [], None
                    return result
                result['scope'], result['window'] = scope, window
                if message_id not in seen:
                    fields = row_content(node, message_id)
                    result['messages'].append({'id': message_id, **fields, 'bounds': rect})
                    seen.add(message_id)
                    if _visible_nodes is not None:
                        _visible_nodes.append(node)
                continue
            stack.extend((child, window, viewport) for child in reversed(list(children(node))))
        result['complete'] = True
        result['status'] = 'Reading visible Discord messages' if result['scope'] else 'Discord is not foreground or has no visible message rows'
    except _Limit:
        result['status'] = 'Discord accessibility read was truncated; retrying'
    except (ImportError, ValueError):
        result['status'] = 'AT-SPI support is unavailable; screenshot capture remains available'
    except Exception:
        # Remote errors can contain names or message contents. Never forward them.
        result['status'] = 'Discord accessibility read failed; retrying'
    return result


def scroll_messages(direction, *, cancelled=None, allow_inactive=False):
    """Move one exposed edge row using AT-SPI's native component operation."""
    if direction not in ('up', 'down'):
        raise ValueError('Scroll direction must be up or down')
    nodes = []
    result = read_snapshot(cancelled=cancelled, allow_inactive=allow_inactive, _visible_nodes=nodes)
    if not result['complete'] or not nodes or (cancelled and cancelled()):
        return False
    try:
        from gi.repository import Atspi
        node = nodes[-1] if direction == 'down' else nodes[0]
        edge = Atspi.ScrollType.TOP_EDGE if direction == 'down' else Atspi.ScrollType.BOTTOM_EDGE
        return bool(Atspi.Component.scroll_to(node, edge))
    except Exception:
        return False


class _ReadThread(QThread):
    snapshot = Signal(object)

    def __init__(self, reader, direction=None, allow_inactive=False):
        super().__init__()
        self.reader = reader
        self.direction = direction
        self.allow_inactive = allow_inactive

    def run(self):
        try:
            if self.reader is read_snapshot:
                self.snapshot.emit(_isolated_snapshot(self.isInterruptionRequested,
                    self.allow_inactive, self.direction))
                return
            if self.direction and not scroll_messages(self.direction, cancelled=self.isInterruptionRequested, allow_inactive=self.allow_inactive):
                self.snapshot.emit({'scope': '', 'messages': [], 'window': None,
                                    'status': 'Discord accessibility scrolling is unavailable', 'complete': False})
                return
            self.snapshot.emit(self.reader(cancelled=self.isInterruptionRequested, allow_inactive=self.allow_inactive))
        except Exception:
            self.snapshot.emit({'scope': '', 'messages': [], 'window': None,
                                'status': 'Discord accessibility read failed; retrying', 'complete': False})


def _isolated_snapshot(cancelled, allow_inactive, direction):
    # libatspi owns native caches; keep them off Qt worker threads and outside
    # the UI process. A failed read must never corrupt the overlay or journal.
    command = ([sys.executable] if getattr(sys, 'frozen', False)
               else [sys.executable, '-m', 'spellcursor.accessibility'])
    command.append('--capture-worker')
    if allow_inactive:
        command.append('--allow-inactive')
    if direction:
        command.append('--scroll-'+direction)
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    deadline = time.monotonic()+8
    try:
        while not cancelled() and time.monotonic() < deadline:
            try:
                output, _ = process.communicate(timeout=.1)
                if process.returncode != 0:
                    raise RuntimeError('Capture helper failed')
                snapshot = json.loads(output)
                if (not isinstance(snapshot, dict)
                        or set(snapshot) != {'scope','messages','window','status','complete'}
                        or not isinstance(snapshot['messages'], list)
                        or not isinstance(snapshot['complete'], bool)):
                    raise ValueError('Invalid capture response')
                return snapshot
            except subprocess.TimeoutExpired:
                continue
        raise TimeoutError('Capture cancelled or timed out')
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()


def capture_worker():
    allow_inactive = '--allow-inactive' in sys.argv
    direction = 'up' if '--scroll-up' in sys.argv else 'down' if '--scroll-down' in sys.argv else None
    if direction and not scroll_messages(direction, allow_inactive=allow_inactive):
        snapshot = {'scope':'', 'messages':[], 'window':None,
                    'status':'Discord accessibility scrolling is unavailable', 'complete':False}
    else:
        snapshot = read_snapshot(allow_inactive=allow_inactive)
    print(json.dumps(snapshot), flush=True)
    return 0


def _join_reads():
    for thread in tuple(_RUNNING):
        thread.requestInterruption()
        thread.wait()


class AccessibilityCapture(QObject):
    snapshot_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, *, parent=None, interval_ms=750, reader=read_snapshot):
        super().__init__(parent)
        self.allow_inactive = False
        self._reader = reader
        self._interval_ms = interval_ms
        self._active = False
        self._thread = None
        self._scroll = None
        self._discard_current = False
        self._timer = QTimer(self, interval=interval_ms, singleShot=True)
        self._timer.timeout.connect(self._poll)
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(_join_reads)

    def start(self):
        self._active = True
        self._poll()

    def stop(self):
        self._active = False
        self._scroll = None
        self._discard_current = True
        self._timer.stop()
        if self._thread is not None:
            self._thread.requestInterruption()

    def request_scroll(self, direction):
        if direction not in ('up', 'down'):
            raise ValueError('Scroll direction must be up or down')
        if self._active:
            self._scroll = direction
            self._timer.stop()
            self._poll()

    @Slot()
    def _poll(self):
        if not self._active or self._thread is not None:
            return
        allow_inactive = self.allow_inactive() if callable(self.allow_inactive) else self.allow_inactive
        thread = _ReadThread(self._reader, self._scroll, bool(allow_inactive))
        self._scroll = None
        self._thread = thread
        self._discard_current = False
        _RUNNING.add(thread)
        thread.snapshot.connect(self._received)
        thread.finished.connect(self._finished)
        thread.finished.connect(lambda: _RUNNING.discard(thread))
        thread.finished.connect(thread.deleteLater)
        self.destroyed.connect(thread.requestInterruption)
        thread.start()

    @Slot(object)
    def _received(self, snapshot):
        if self._active and not self._discard_current:
            self.snapshot_ready.emit(snapshot)
            if not snapshot['complete']:
                self.failed.emit(snapshot['status'])

    @Slot()
    def _finished(self):
        self._thread = None
        if self._active:
            self._timer.start(0 if self._scroll else self._interval_ms)


if __name__ == '__main__' and '--capture-worker' in sys.argv:
    raise SystemExit(capture_worker())
