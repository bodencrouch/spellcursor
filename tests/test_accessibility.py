from types import SimpleNamespace

from spellcursor.capture.accessibility import read_snapshot
from spellcursor.extensions.message_adapters import DeclarativeMessageAdapter

EXAMPLE_ADAPTER = DeclarativeMessageAdapter({
    'version': 1,
    'key': 'example-chat',
    'display_name': 'ExampleChat',
    'source_name': 'example-chat-accessibility',
    'identity_name': 'exposed-channel-message-id',
    'application_names': ['ExampleChat'],
    'row_prefix': 'chat-messages-',
    'row_separator': '-',
    'component_kinds': ['digits', 'digits'],
    'conversation_component': 0,
    'message_component': 1,
    'field_prefixes': {
        'text': ['message-content-', 'message-accessories-'],
        'author': 'message-username-',
        'source_time': 'message-timestamp-',
    },
    'viewport_roles': ['scroll pane', 'list', 'section', 'panel', 'landmark'],
})


class Node:
    def __init__(self, ident='', children=(), text='', bounds=(0, 0, 100, 100), name='', role='section'):
        self.ident, self.children, self.text = ident, list(children), text
        self.bounds, self.name, self.role = bounds, name, role
    def get_attributes(self): return {'id': self.ident}
    def get_child_count(self): return len(self.children)
    def get_child_at_index(self, index): return self.children[index]
    def get_name(self): return self.name
    def get_role_name(self): return self.role
    def get_component_iface(self): return self
    def get_extents(self, _coord): return SimpleNamespace(**dict(zip(('x','y','width','height'), self.bounds)))
    def get_text_iface(self): return self if self.text else None
    def get_character_count(self): return len(self.text)
    def get_text(self, _start, _end): return self.text


def tree():
    rows = [Node('chat-messages-123-456', [Node('message-content-456', text='same')]),
            Node('chat-messages-123-457', [Node('message-content-457', text='same')]),
            Node('chat-messages-123-458', bounds=(200, 200, 20, 20))]
    return Node(children=[Node(children=rows, role='frame')], name='ExampleChat')


def test_exact_ids_duplicate_text_and_visible_bounds():
    result = read_snapshot(application=tree(), adapter=EXAMPLE_ADAPTER)
    assert result['complete'] is True
    assert result['scope'] == 'example-chat:123'
    assert [(m['id'], m['text']) for m in result['messages']] == [('456', 'same'), ('457', 'same')]
    assert all(m['author'] == m['source_time'] == '' for m in result['messages'])


def test_limits_and_errors_never_claim_complete():
    assert read_snapshot(application=tree(), adapter=EXAMPLE_ADAPTER, max_nodes=1)['complete'] is False
    assert read_snapshot(application=tree(), adapter=EXAMPLE_ADAPTER, timeout=0)['complete'] is False
    broken = tree()
    def fail(): raise RuntimeError('private contents')
    broken.get_child_count = fail
    result = read_snapshot(application=broken, adapter=EXAMPLE_ADAPTER)
    assert not result['complete']
    assert 'private' not in result['status']


def test_scroll_viewport_clips_partial_rows_and_rejects_outside_rows():
    first = Node('chat-messages-123-456', [Node('message-content-456', text='body')], bounds=(0, 10, 80, 30))
    outside = Node('chat-messages-123-457', bounds=(0, 70, 80, 10))
    app = Node(children=[Node(children=[Node(children=[first, outside], bounds=(0, 20, 90, 40), role='panel')], role='frame')])
    result = read_snapshot(application=app, adapter=EXAMPLE_ADAPTER)
    assert result['complete']
    assert [m['id'] for m in result['messages']] == ['456']
    assert result['messages'][0]['bounds'] == [0, 20, 80, 20]


def test_body_leaf_names_are_not_deduplicated_or_replaced_by_row_label():
    content = Node('message-content-456', [Node(name='echo'), Node(name='echo')])
    app = Node(children=[Node(children=[Node('chat-messages-123-456', [content], name='irrelevant row label')], role='frame')])
    assert read_snapshot(application=app, adapter=EXAMPLE_ADAPTER)['messages'][0]['text'] == 'echoecho'


def test_multiple_scopes_fail_closed():
    app = tree()
    app.children[0].children.append(Node('chat-messages-124-459'))
    result = read_snapshot(application=app, adapter=EXAMPLE_ADAPTER)
    assert not result['complete']
    assert result['scope'] == '' and result['messages'] == []


def test_worker_stop_restart_serializes_and_discards_old_result():
    import threading
    import time
    from qtpy.QtCore import QCoreApplication
    from qtpy.QtTest import QTest
    from spellcursor.capture.accessibility import AccessibilityCapture, _RUNNING
    app = QCoreApplication.instance() or QCoreApplication([])
    entered, release = threading.Event(), threading.Event()
    calls = []
    def reader(*, cancelled, allow_inactive=False):
        calls.append(1)
        entered.set()
        release.wait(1)
        return {'scope': '', 'messages': [], 'window': None, 'status': 'ok', 'complete': True}
    capture = AccessibilityCapture(reader=reader, interval_ms=1000)
    received = []
    capture.snapshot_ready.connect(received.append)
    capture.start()
    assert entered.wait(1)
    capture.start()
    capture.stop()
    capture.start()
    assert len(calls) == 1
    release.set()
    deadline = time.monotonic() + 1
    while capture._thread is not None and time.monotonic() < deadline:
        QTest.qWait(10)
    assert received == []
    capture._poll()
    deadline = time.monotonic() + 1
    while not received and time.monotonic() < deadline:
        QTest.qWait(10)
    capture.stop()
    assert len(calls) == 2 and len(received) == 1
    deadline = time.monotonic() + 1
    while _RUNNING and time.monotonic() < deadline:
        QTest.qWait(10)
    assert not _RUNNING


def test_deleted_owner_does_not_destroy_running_worker():
    import threading
    import time
    from qtpy.QtCore import QCoreApplication
    from qtpy.QtTest import QTest
    from shiboken6 import delete
    from spellcursor.capture.accessibility import AccessibilityCapture, _RUNNING
    app = QCoreApplication.instance() or QCoreApplication([])
    entered = threading.Event()
    def reader(*, cancelled, allow_inactive=False):
        entered.set()
        deadline = time.monotonic() + 1
        while not cancelled() and time.monotonic() < deadline:
            time.sleep(.005)
        return {'scope': '', 'messages': [], 'window': None, 'status': 'stopped', 'complete': False}
    capture = AccessibilityCapture(reader=reader)
    capture.start()
    assert entered.wait(1)
    delete(capture)
    deadline = time.monotonic() + 1
    while _RUNNING and time.monotonic() < deadline:
        QTest.qWait(10)
    assert not _RUNNING


def test_allow_inactive_keeps_showing_guard(monkeypatch):
    import sys
    import spellcursor.capture.accessibility as accessibility
    app = tree()
    visible = { 'showing' }
    states = SimpleNamespace(contains=lambda state: state in visible)
    def add_states(node):
        node.get_state_set = lambda: states
        for child in node.children:
            add_states(child)
    add_states(app)
    atspi = SimpleNamespace(set_timeout=lambda *_: None, get_desktop=lambda _: Node(children=[app]),
                            CoordType=SimpleNamespace(SCREEN=0),
                            StateType=SimpleNamespace(ACTIVE='active', SHOWING='showing', ICONIFIED='iconified'),
                            Text=SimpleNamespace(get_text=lambda node, start, end: node.get_text(start, end)))
    monkeypatch.setitem(sys.modules, 'gi', SimpleNamespace(require_version=lambda *_: None))
    monkeypatch.setitem(sys.modules, 'gi.repository', SimpleNamespace(Atspi=atspi))
    class Bus:
        def close_sync(self, *_): pass
    monkeypatch.setattr(accessibility, '_open_accessibility_bus', lambda: Bus())
    assert read_snapshot(adapter=EXAMPLE_ADAPTER)['messages'] == []
    assert len(read_snapshot(adapter=EXAMPLE_ADAPTER, allow_inactive=True)['messages']) == 2
    visible.add('iconified')
    assert read_snapshot(adapter=EXAMPLE_ADAPTER, allow_inactive=True)['messages'] == []
    visible.clear()
    assert read_snapshot(adapter=EXAMPLE_ADAPTER, allow_inactive=True)['messages'] == []


def test_allow_inactive_callback_is_sampled_on_owner_thread():
    import time
    from qtpy.QtCore import QCoreApplication, QThread
    from qtpy.QtTest import QTest
    from spellcursor.capture.accessibility import AccessibilityCapture, _RUNNING
    app = QCoreApplication.instance() or QCoreApplication([])
    sampled, values = [], []
    def reader(*, cancelled, allow_inactive):
        values.append(allow_inactive)
        return {'scope': '', 'messages': [], 'window': None, 'status': 'ok', 'complete': True}
    capture = AccessibilityCapture(reader=reader)
    capture.allow_inactive = lambda: sampled.append(QThread.currentThread() == capture.thread()) or True
    capture.start()
    deadline = time.monotonic() + 1
    while _RUNNING and time.monotonic() < deadline:
        QTest.qWait(10)
    capture.stop()
    assert sampled == [True] and values == [True]


def test_cancelled_native_helper_is_reaped(monkeypatch):
    import subprocess
    import sys
    import pytest
    import spellcursor.capture.accessibility as module
    original = subprocess.Popen
    children = []
    def launch(*args, **kwargs):
        child = original([sys.executable, '-c', 'import time; time.sleep(60)'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        children.append(child)
        return child
    monkeypatch.setattr(module.subprocess, 'Popen', launch)
    with pytest.raises(TimeoutError):
        module._isolated_snapshot(lambda: True, False, None, adapter=EXAMPLE_ADAPTER)
    assert len(children) == 1 and children[0].poll() is not None


def test_native_helper_response_failures_reap_and_recover(monkeypatch):
    import json
    import subprocess
    import sys
    import pytest
    import spellcursor.capture.accessibility as module
    original = subprocess.Popen
    snapshot = dict(scope='example-chat:123', messages=[dict(id='456', text='Captured')],
                    window=None, status='ok', complete=True)
    responses = [('private failure', 1), ('not json', 0), ('[]', 0),
                 (json.dumps(snapshot), 0)]
    children, commands = [], []
    def launch(command, **kwargs):
        commands.append(command)
        output, code = responses.pop(0)
        child = original([sys.executable, '-c',
                          'import sys; print(sys.argv[1]); sys.exit(int(sys.argv[2]))',
                          output, str(code)], **kwargs)
        children.append(child)
        return child
    monkeypatch.setattr(module.subprocess, 'Popen', launch)
    for error in (RuntimeError, ValueError, ValueError):
        with pytest.raises(error):
            module._isolated_snapshot(lambda: False, True, 'up', adapter=EXAMPLE_ADAPTER)
        assert children[-1].poll() is not None
    assert module._isolated_snapshot(lambda: False, True, 'up', adapter=EXAMPLE_ADAPTER) == snapshot
    assert all(child.poll() is not None for child in children)
    for command in commands:
        assert command[command.index('--capture-worker'):] == [
            '--capture-worker', '--provider-spec', '--adapter', 'example-chat',
            '--timeout', str(module.DEFAULT_READ_TIMEOUT),
            '--allow-inactive', '--scroll-up']
