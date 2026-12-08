"""Read exposed accessibility trees with bundled policies; absence is not deletion."""
from __future__ import annotations

import time
import json
import subprocess
import sys
from dataclasses import dataclass

from qtpy.QtCore import QCoreApplication, QObject, QThread, QTimer, Signal, Slot

DEFAULT_READ_TIMEOUT = 3.0
MAX_READ_TIMEOUT = 12.0


@dataclass(frozen=True, slots=True)
class AccessibilityCapability:
    """Explicit platform capability descriptor for live accessibility-tree capture."""

    platform: str
    backend: str
    implemented: bool
    detail: str


def platform_accessibility_capability(platform: str | None = None) -> AccessibilityCapability:
    """Report whether live accessibility-tree capture is supported on ``platform``."""
    target = (platform or sys.platform).casefold()
    if target.startswith("linux"):
        return AccessibilityCapability(
            platform="linux",
            backend="at-spi2",
            implemented=True,
            detail="Linux AT-SPI2 live accessibility-tree capture is supported when an explicit provider is enabled.",
        )
    if target == "darwin":
        return AccessibilityCapability(
            platform="macos",
            backend="unavailable",
            implemented=False,
            detail="Live AT-SPI2 accessibility capture is Linux-only; frozen screen snapshots, OCR, and notes work natively on macOS.",
        )
    if target.startswith("win"):
        return AccessibilityCapability(
            platform="windows",
            backend="unavailable",
            implemented=False,
            detail="Live AT-SPI2 accessibility capture is Linux-only; frozen screen snapshots, OCR, and notes work natively on Windows.",
        )
    return AccessibilityCapability(
        platform=target or "unknown",
        backend="unavailable",
        implemented=False,
        detail="Live accessibility-tree capture is not implemented for this platform.",
    )

# Parentless threads stay alive after a panel closes, until their bounded read exits.
_RUNNING: set[QThread] = set()


class _Limit(Exception):
    pass


class _BusUnavailable(Exception):
    pass


# Public types retain their historical import path for existing callers.
from spellcursor.extensions.message_adapters import MessageIdentity, MessageAdapter
from spellcursor.extensions.message_adapters import DeclarativeMessageAdapter, validate_message_adapter

_ADAPTERS: dict[str, MessageAdapter] = {}


def register_adapter(adapter: MessageAdapter):
    """Register an in-process adapter implementation under a stable key."""
    validate_message_adapter(adapter)
    if adapter.key in _ADAPTERS and _ADAPTERS[adapter.key] is not adapter:
        raise ValueError(f'accessibility adapter already registered: {adapter.key}')
    _ADAPTERS[adapter.key] = adapter


def _resolve_adapter(adapter):
    if adapter is None:
        raise ValueError('message source has not been selected')
    if not isinstance(adapter, str):
        validate_message_adapter(adapter)
        return adapter
    try:
        return _ADAPTERS[adapter]
    except KeyError as error:
        raise ValueError('accessibility adapter is unavailable') from error


def _open_accessibility_bus():
    """Preflight the AT-SPI socket before libatspi can abort on a broken bus."""
    if not sys.platform.startswith("linux"):
        raise _BusUnavailable("AT-SPI2 is only available on Linux")
    try:
        import gi
        gi.require_version('Gio', '2.0')
        from gi.repository import Gio, GLib
        session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        address = session.call_sync('org.a11y.Bus', '/org/a11y/bus',
            'org.a11y.Bus', 'GetAddress', None, GLib.VariantType.new('(s)'),
            Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
        flags = (Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                 | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION)
        return Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
    except Exception as error:
        # Keep native/remote error details private and turn startup failures into
        # the same explicit fallback used when the accessibility service is absent.
        raise _BusUnavailable from error


def read_snapshot(*, application=None, adapter=None, process_id=None, max_nodes=6000,
                  timeout=DEFAULT_READ_TIMEOUT, cancelled=None, allow_inactive=False,
                  _visible_nodes=None):
    """Return visible, exactly identified rows. Incomplete reads retain no deletion meaning.

    ``application`` accepts an AT-SPI-shaped tree for deterministic offline checks.
    ``process_id`` selects one matching app process when a client has multiple roots.
    The time budget is checked between calls; each native call has a 500 ms timeout.
    """
    try:
        adapter = _resolve_adapter(adapter)
    except ValueError:
        return {'scope': '', 'messages': [], 'window': None,
                'status': 'Accessibility adapter is unavailable', 'complete': False}
    result = {'scope': '', 'messages': [], 'window': None,
              'status': f'{adapter.display_name} accessibility is unavailable', 'complete': False}
    if process_id is not None and (type(process_id) is not int or process_id < 1):
        result['status'] = 'Invalid accessibility process filter'
        return result
    detail_roles = {'button', 'push button', 'link', 'hyperlink', 'image', 'graphic',
                    'check box', 'radio button', 'toggle button', 'menu item',
                    'label', 'text', 'heading', 'list item'}
    deadline = time.monotonic() + timeout
    remaining = max_nodes
    coord = 0
    atspi = None
    atspi_bus = None
    visible_window_seen = False
    active_visible_window_seen = False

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

    def is_showing(node):
        if atspi is None:
            return True
        return call(node.get_state_set).contains(atspi.StateType.SHOWING)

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

    def text_content(node, depth=0):
        """Resolve exposed hypertext anchors without reading hidden descendants."""
        if depth > 32:
            raise _Limit()
        if not is_showing(node):
            return ''
        iface = call(node.get_text_iface)
        if iface is not None:
            count = call(iface.get_character_count)
            if count > 100_000:
                raise _Limit()
            value = call(atspi.Text.get_text, iface, 0, count) if atspi else call(iface.get_text, 0, count)
            if value:
                if '\ufffc' in value:
                    getter = getattr(node, 'get_hypertext_iface', None)
                    hypertext = call(getter) if getter else None
                    parts, start = [], 0
                    for offset, character in enumerate(value):
                        if character != '\ufffc':
                            continue
                        parts.append(value[start:offset])
                        if hypertext is not None:
                            index = (call(atspi.Hypertext.get_link_index, hypertext, offset)
                                     if atspi else call(hypertext.get_link_index, offset))
                            if index >= 0:
                                link = (call(atspi.Hypertext.get_link, hypertext, index)
                                        if atspi else call(hypertext.get_link, index))
                                embedded = call(link.get_object, 0) if link else None
                                if embedded is not None and embedded != node:
                                    visit(embedded)
                                    content = text_content(embedded, depth + 1)
                                    if content:
                                        role = call(embedded.get_role_name)
                                        block = role in ('section', 'article', 'heading', 'paragraph', 'panel')
                                        parts.append('\n' + content + '\n' if block else content)
                        start = offset + 1
                    parts.append(value[start:])
                    value = ''.join(parts)
                    if len(value) > 100_000:
                        raise _Limit()
                return value
        child_nodes = list(children(node))
        if not child_nodes:
            return call(node.get_name) or ''
        parts = []
        for child in child_nodes:
            visit(child)
            value = text_content(child, depth + 1)
            if value:
                parts.append(value)
        return ''.join(parts)

    def row_content(node, message_id):
        fields = {'text': '', 'author': '', 'source_time': ''}
        text_parts = []
        details = []
        detail_keys = set()
        details_complete = True
        stack = [(child, False) for child in reversed(list(children(node)))]
        while stack:
            child, inside_field = stack.pop()
            ident = visit(child)
            if not is_showing(child):
                continue
            # Text is extracted once per mapped region; its descendants still
            # contribute bounded link/image/control details to structured exports.
            field = None if inside_field else adapter.content_field(ident, message_id)
            if field:
                value = text_content(child)
                if field == 'text':
                    if value.strip():
                        text_parts.append(value)
                    if sum(map(len, text_parts)) > 100_000:
                        raise _Limit()
                else:
                    fields[field] = value
            else:
                role = call(child.get_role_name) or ''
                if role in detail_roles:
                    name = call(child.get_name) or ''
                    description_method = getattr(child, 'get_description', None)
                    description = call(description_method) or '' if description_method else ''
                    text = ''
                    text_iface = call(child.get_text_iface)
                    if text_iface is not None:
                        count = call(text_iface.get_character_count)
                        if count > 2_000:
                            details_complete = False
                        length = min(count, 2_000)
                        text = (call(atspi.Text.get_text, text_iface, 0, length)
                                if atspi else call(text_iface.get_text, 0, length)) or ''
                    values = []
                    for value, limit in ((role,80),(name,500),(description,1000),(text,2000)):
                        value = ' '.join(str(value).split())
                        if len(value) > limit:
                            details_complete = False
                            value = value[:limit]
                        values.append(value)
                    role,name,description,text = values
                    key = (role,name,description,text)
                    if (name or description or text) and key not in detail_keys:
                        item = dict(role=role,name=name,description=description,text=text)
                        candidate = [*details, item]
                        within_byte_limit = len(json.dumps(
                            {'items': candidate, 'truncated': False},
                            ensure_ascii=False, separators=(',', ':')).encode('utf-8')) <= 65536
                        if len(details) < 128 and within_byte_limit:
                            details.append(item)
                            detail_keys.add(key)
                        else:
                            details_complete = False
            stack.extend((descendant, inside_field or bool(field))
                         for descendant in reversed(list(children(child))))
        fields['text'] = '\n'.join(text_parts)
        fields['accessible_details'] = dict(items=details, truncated=not details_complete)
        return fields

    def clipped(a, b):
        if a is None or b is None:
            return a or b
        x, y = max(a[0], b[0]), max(a[1], b[1])
        return [x, y, max(0, min(a[0] + a[2], b[0] + b[2]) - x),
                max(0, min(a[1] + a[3], b[1] + b[3]) - y)]

    try:
        if application is None:
            atspi_bus = _open_accessibility_bus()
            import gi
            gi.require_version('Atspi', '2.0')
            from gi.repository import Atspi
            Atspi.set_timeout(500, 500)
            atspi = Atspi
            coord = Atspi.CoordType.SCREEN
            desktop = call(Atspi.get_desktop, 0)
            for app in children(desktop):
                visit(app)
                if (adapter.matches_application(call(app.get_name) or '')
                        and (process_id is None or call(app.get_process_id) == process_id)):
                    application = app
                    break
            if application is None:
                result['status'] = (f'{adapter.display_name} process was not found in accessibility'
                                    if process_id is not None else
                                    f'{adapter.display_name} was not found in accessibility')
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
                    showing = states.contains(atspi.StateType.SHOWING)
                    iconified = states.contains(atspi.StateType.ICONIFIED)
                    active = states.contains(atspi.StateType.ACTIVE)
                    visible_window_seen |= showing and not iconified
                    active_visible_window_seen |= showing and not iconified and active
                    if ((not allow_inactive and not active) or not showing or iconified):
                        continue
                else:
                    # Injected accessibility-shaped trees have no native window
                    # state; their frame is the fixture's visible scan surface.
                    visible_window_seen = True
                    active_visible_window_seen = True
                window = bounds(node)
                viewport = window
            elif role in getattr(adapter, 'viewport_roles', ('scroll pane', 'list', 'section', 'panel', 'landmark')):
                viewport = clipped(viewport, bounds(node))
            identity = adapter.row_identity(ident)
            if identity is not None:
                if atspi is not None and not call(node.get_state_set).contains(atspi.StateType.SHOWING):
                    continue
                row_bounds = bounds(node)
                if row_bounds is None:
                    continue
                rect = clipped(row_bounds, viewport)
                if window is None or rect is None or rect[2] <= 0 or rect[3] <= 0:
                    continue
                scope, message_id = identity.scope, identity.message_id
                if result['scope'] and result['scope'] != scope:
                    result['status'] = f'Multiple {adapter.display_name} conversations are exposed; select one window'
                    result['scope'], result['messages'], result['window'] = '', [], None
                    return result
                result['scope'], result['window'] = scope, window
                if message_id not in seen:
                    fields = row_content(node, message_id)
                    result['messages'].append({'id': message_id, **fields, 'bounds': rect,
                        'source': adapter.source_name, 'identity': adapter.identity_name})
                    seen.add(message_id)
                    if _visible_nodes is not None:
                        _visible_nodes.append(node)
                continue
            stack.extend((child, window, viewport) for child in reversed(list(children(node))))
        result['complete'] = True
        if result['scope']:
            result['status'] = f'Reading visible {adapter.display_name} messages'
        elif not visible_window_seen:
            result['status'] = f'{adapter.display_name} has no visible window'
        elif not allow_inactive and not active_visible_window_seen:
            result['status'] = f'{adapter.display_name} is not foreground'
        else:
            result['status'] = f'No visible {adapter.display_name} message rows are exposed'
    except _Limit:
        result['status'] = f'{adapter.display_name} accessibility read was truncated; retrying'
    except _BusUnavailable:
        result['status'] = 'AT-SPI bus is unavailable; screenshot capture remains available'
    except (ImportError, ValueError):
        result['status'] = 'AT-SPI support is unavailable; screenshot capture remains available'
    except Exception:
        # Remote errors can contain names or message contents. Never forward them.
        result['status'] = f'{adapter.display_name} accessibility read failed; retrying'
    finally:
        if atspi_bus is not None:
            try:
                atspi_bus.close_sync(None)
            except Exception:
                pass
    return result


def scroll_messages(direction, *, adapter=None, process_id=None, cancelled=None,
                    allow_inactive=False, timeout=DEFAULT_READ_TIMEOUT):
    """Move one exposed edge row using AT-SPI's native component operation."""
    if direction not in ('up', 'down'):
        raise ValueError('Scroll direction must be up or down')
    nodes = []
    result = read_snapshot(adapter=adapter, process_id=process_id, cancelled=cancelled,
                           allow_inactive=allow_inactive, timeout=timeout,
                           _visible_nodes=nodes)
    if not result['complete'] or not nodes or (cancelled and cancelled()):
        return False
    try:
        from gi.repository import Atspi
        node = nodes[-1] if direction == 'down' else nodes[0]
        edge = Atspi.ScrollType.TOP_EDGE if direction == 'down' else Atspi.ScrollType.BOTTOM_EDGE
        return bool(Atspi.Component.scroll_to(node, edge))
    except Exception:
        return False


def read_element_at_point(x, y, *, timeout=2.4):
    """Read a visible, named accessibility element under a screen point, without its value."""
    deadline = time.monotonic() + timeout
    atspi_bus = None
    try:
        atspi_bus = _open_accessibility_bus()
        import gi
        gi.require_version('Atspi', '2.0')
        from gi.repository import Atspi
        Atspi.set_timeout(250, 250)

        def call(method, *args):
            if time.monotonic() >= deadline:
                raise _Limit()
            value = method(*args)
            if time.monotonic() >= deadline:
                raise _Limit()
            return value

        def child_nodes(node):
            count = call(node.get_child_count)
            if count < 0 or count > 6000:
                raise _Limit()
            nodes = []
            for index in range(count):
                try:
                    child = call(node.get_child_at_index, index)
                except _Limit:
                    raise
                except Exception:
                    # AT-SPI providers can return stale/null children while
                    # another application is rebuilding its accessible tree.
                    continue
                if child is not None:
                    nodes.append(child)
            return nodes

        actionable = {'button', 'push button', 'link', 'check box', 'radio button',
                      'toggle button', 'menu item', 'tab', 'combo box', 'entry',
                      'text', 'slider', 'spin button', 'list item', 'tree item'}
        desktop = call(Atspi.get_desktop, 0)
        windows = []
        for app in child_nodes(desktop):
            try:
                if (call(app.get_name) or '').casefold() == 'spellcursor':
                    continue
                app_windows = child_nodes(app)
            except _Limit:
                raise
            except Exception:
                continue
            for window in app_windows:
                try:
                    if call(window.get_role_name) not in ('frame', 'window', 'dialog'):
                        continue
                    states = call(window.get_state_set)
                    if (not states.contains(Atspi.StateType.SHOWING)
                            or states.contains(Atspi.StateType.ICONIFIED)):
                        continue
                    component = call(window.get_component_iface)
                    if component is None:
                        continue
                    box = call(component.get_extents, Atspi.CoordType.SCREEN)
                    if box.width <= 0 or box.height <= 0:
                        continue
                    windows.append((states.contains(Atspi.StateType.ACTIVE),
                                    window, component, box))
                except _Limit:
                    raise
                except Exception:
                    # A window may disappear or invalidate its provider while
                    # the desktop tree is being enumerated. Keep scanning the
                    # remaining windows instead of losing the whole probe.
                    continue

        # The pointer is normally over the active app during a cross-app drag.
        # Probe it first so unrelated or stale application trees do not consume
        # the short point-read budget before reaching the actual target.
        windows.sort(key=lambda entry: entry[0], reverse=True)
        candidates = []
        for active, window, component, box in windows:
            if not (box.x <= x < box.x+box.width and box.y <= y < box.y+box.height):
                continue
            try:
                node = call(Atspi.Component.get_accessible_at_point,
                            component, x, y, Atspi.CoordType.SCREEN)
                if node is None:
                    continue
                chain = []
                current = node
                for _ in range(8):
                    if current is None:
                        break
                    chain.append(current)
                    if current == window:
                        break
                    current = call(current.get_parent)
                target = next((item for item in chain
                               if call(item.get_role_name) in actionable), None)
                if target is None:
                    # Some providers return a container instead of its deepest
                    # child; resolve only that small subtree at the same point.
                    stack = [(node, 0)]
                    matches = []
                    visited = 0
                    while stack and visited < 128:
                        current, depth = stack.pop()
                        visited += 1
                        current_role = call(current.get_role_name) or ''
                        current_component = call(current.get_component_iface)
                        current_box = (call(current_component.get_extents, Atspi.CoordType.SCREEN)
                                       if current_component else None)
                        contains_point = (current_box is not None and current_box.width > 0
                            and current_box.height > 0 and current_box.x <= x < current_box.x+current_box.width
                            and current_box.y <= y < current_box.y+current_box.height)
                        if current_role in actionable and contains_point:
                            current_name = ' '.join((call(current.get_name) or '').split())[:240]
                            current_description = ' '.join((call(current.get_description) or '').split())[:500]
                            if current_name or current_description:
                                area = current_box.width * current_box.height
                                matches.append((depth, -area, current))
                        if depth < 8:
                            try:
                                stack.extend((child, depth+1)
                                             for child in child_nodes(current))
                            except _Limit:
                                raise
                            except Exception:
                                continue
                    target = max(matches, default=(0, 0, None))[2]
                    if target is None:
                        continue
                role = call(target.get_role_name) or ''
                name = call(target.get_name) or ''
                description = call(target.get_description) or ''
                if not name and role in {'text', 'label', 'heading', 'list item', 'tree item'}:
                    text = call(target.get_text_iface)
                    if text is not None:
                        length = min(500, call(text.get_character_count))
                        name = call(Atspi.Text.get_text, text, 0, length) or ''
                name = ' '.join(name.split())[:240]
                description = ' '.join(description.split())[:500]
                if not name and not description:
                    continue
                target_component = call(target.get_component_iface)
                bounds = (call(target_component.get_extents, Atspi.CoordType.SCREEN)
                          if target_component else None)
                if bounds is None or bounds.width <= 0 or bounds.height <= 0:
                    continue
                record = {'role': role[:80], 'name': name, 'description': description,
                          'bounds': [bounds.x, bounds.y, bounds.width, bounds.height]}
                if active:
                    return record
                try:
                    z = call(Atspi.Component.get_mdi_z_order, component)
                except _Limit:
                    raise
                except Exception:
                    z = 0
                candidates.append((z, record))
            except _Limit:
                raise
            except Exception:
                continue
        return max(candidates, key=lambda item: item[0])[1] if candidates else None
    except Exception:
        return None
    finally:
        if atspi_bus is not None:
            try:
                atspi_bus.close_sync(None)
            except Exception:
                pass


class _ReadThread(QThread):
    snapshot = Signal(object)

    def __init__(self, reader, direction=None, allow_inactive=False, adapter=None,
                 scan_timeout=DEFAULT_READ_TIMEOUT):
        super().__init__()
        self.reader = reader
        self.direction = direction
        self.allow_inactive = allow_inactive
        self.adapter = adapter
        self.scan_timeout = scan_timeout
        self.point = None

    def run(self):
        try:
            if self.reader is read_element_at_point:
                self.snapshot.emit(_isolated_element(self.point, self.isInterruptionRequested))
                return
            if self.reader is read_snapshot:
                self.snapshot.emit(_isolated_snapshot(self.isInterruptionRequested,
                    self.allow_inactive, self.direction, self.adapter, self.scan_timeout))
                return
            if self.direction and not scroll_messages(self.direction, adapter=self.adapter,
                    cancelled=self.isInterruptionRequested, allow_inactive=self.allow_inactive):
                name = self.adapter if not isinstance(self.adapter, str) else _ADAPTERS.get(self.adapter)
                label = name.display_name if name else 'Accessibility'
                self.snapshot.emit({'scope': '', 'messages': [], 'window': None,
                                    'status': f'{label} accessibility scrolling is unavailable', 'complete': False})
                return
            self.snapshot.emit(self.reader(cancelled=self.isInterruptionRequested, allow_inactive=self.allow_inactive))
        except Exception:
            name = self.adapter if not isinstance(self.adapter, str) else _ADAPTERS.get(self.adapter)
            label = name.display_name if name else 'Accessibility'
            self.snapshot.emit({'scope': '', 'messages': [], 'window': None,
                                'status': f'{label} accessibility read failed; retrying', 'complete': False})


def _isolated_snapshot(cancelled, allow_inactive, direction, adapter=None,
                       timeout=DEFAULT_READ_TIMEOUT):
    # libatspi owns native caches; keep them off Qt worker threads and outside
    # the UI process. A failed read must never corrupt the overlay or journal.
    command = ([sys.executable] if getattr(sys, 'frozen', False)
               else [sys.executable, '-m', 'spellcursor.capture.accessibility'])
    resolved = _resolve_adapter(adapter)
    if not callable(getattr(resolved, 'to_declaration', None)):
        raise ValueError('isolated capture requires a declarative message provider')
    declaration = DeclarativeMessageAdapter(resolved.to_declaration()).to_declaration()
    payload = json.dumps(declaration).encode('utf-8')
    command.extend(['--capture-worker', '--provider-spec', '--adapter', resolved.key])
    command.extend(['--timeout', str(timeout)])
    if allow_inactive:
        command.append('--allow-inactive')
    if direction:
        command.append('--scroll-'+direction)
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + timeout + 6
    try:
        while not cancelled() and time.monotonic() < deadline:
            try:
                try:
                    output, _ = process.communicate(input=payload, timeout=.1)
                finally:
                    payload = None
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


def _isolated_element(point, cancelled):
    command = ([sys.executable] if getattr(sys, 'frozen', False)
               else [sys.executable, '-m', 'spellcursor.capture.accessibility'])
    command.extend(['--capture-worker', '--recognize-at', str(point[0]), str(point[1])])
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    deadline = time.monotonic()+4.5
    try:
        while not cancelled() and time.monotonic() < deadline:
            try:
                output, _ = process.communicate(timeout=.1)
                if process.returncode != 0:
                    return None
                result = json.loads(output)
                if result is None:
                    return None
                if (not isinstance(result, dict) or set(result) != {'role','name','description','bounds'}
                        or not all(isinstance(result[key], str) for key in ('role','name','description'))
                        or not isinstance(result['bounds'], list) or len(result['bounds']) != 4
                        or not all(isinstance(value, int) for value in result['bounds'])):
                    return None
                return result
            except subprocess.TimeoutExpired:
                continue
        return None
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()


def capture_worker():
    if '--recognize-at' in sys.argv:
        index = sys.argv.index('--recognize-at')
        try:
            result = read_element_at_point(int(sys.argv[index+1]), int(sys.argv[index+2]))
        except (IndexError, ValueError):
            result = None
        print(json.dumps(result), flush=True)
        return 0
    allow_inactive = '--allow-inactive' in sys.argv
    timeout = DEFAULT_READ_TIMEOUT
    if '--timeout' in sys.argv:
        index = sys.argv.index('--timeout')
        try:
            timeout = min(MAX_READ_TIMEOUT, max(0.0, float(sys.argv[index + 1])))
        except (IndexError, ValueError):
            timeout = DEFAULT_READ_TIMEOUT
    adapter = None
    if '--adapter' in sys.argv:
        index = sys.argv.index('--adapter')
        if index + 1 < len(sys.argv):
            adapter = sys.argv[index+1]
    if '--provider-spec' in sys.argv:
        try:
            raw = sys.stdin.buffer.read(65537)
            if len(raw) > 65536:
                raise ValueError('provider declaration exceeds its limit')
            provider = DeclarativeMessageAdapter(json.loads(raw))
            if adapter != provider.key:
                raise ValueError('provider identity does not match the requested source')
            adapter = provider
        except (TypeError, ValueError, UnicodeError):
            print(json.dumps({'scope':'', 'messages':[], 'window':None,
                'status':'Invalid message provider declaration', 'complete':False}), flush=True)
            return 2
    process_id = None
    if '--pid' in sys.argv:
        index = sys.argv.index('--pid')
        try:
            process_id = int(sys.argv[index + 1])
            if process_id < 1:
                raise ValueError
        except (IndexError, ValueError):
            print(json.dumps({'scope':'', 'messages':[], 'window':None,
                'status':'Invalid accessibility process filter', 'complete':False}), flush=True)
            return 2
    direction = 'up' if '--scroll-up' in sys.argv else 'down' if '--scroll-down' in sys.argv else None
    if direction and not scroll_messages(direction, adapter=adapter, process_id=process_id,
            allow_inactive=allow_inactive, timeout=timeout):
        resolved = adapter if not isinstance(adapter, str) else _ADAPTERS.get(adapter)
        label = resolved.display_name if resolved else 'Accessibility'
        snapshot = {'scope':'', 'messages':[], 'window':None,
                    'status':f'{label} accessibility scrolling is unavailable', 'complete':False}
    else:
        snapshot = read_snapshot(adapter=adapter, allow_inactive=allow_inactive,
                                 process_id=process_id, timeout=timeout)
    print(json.dumps(snapshot), flush=True)
    return 0


def _join_reads():
    for thread in tuple(_RUNNING):
        thread.requestInterruption()
        thread.wait()


class AccessibilityCapture(QObject):
    snapshot_ready = Signal(object)
    element_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, *, parent=None, interval_ms=750, reader=read_snapshot,
                 adapter=None, scan_timeout=DEFAULT_READ_TIMEOUT):
        super().__init__(parent)
        self.allow_inactive = False
        self._reader = reader
        self._adapter = adapter
        self._scan_timeout = min(MAX_READ_TIMEOUT, max(DEFAULT_READ_TIMEOUT, scan_timeout))
        self._interval_ms = interval_ms
        self._active = False
        self._thread = None
        self._scroll = None
        self._discard_current = False
        self._probe_thread = None
        self._probe_point = None
        self._probe_generation = 0
        self._probe_timer = QTimer(self, interval=60, singleShot=True)
        self._probe_timer.timeout.connect(self._probe)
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
        self.cancel_element_probe()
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

    def request_element(self, point):
        self._probe_point = (int(point.x()), int(point.y())) if hasattr(point, 'x') else (int(point[0]), int(point[1]))
        if self._probe_thread is None:
            self._probe_timer.start()

    def cancel_element_probe(self):
        self._probe_generation += 1
        self._probe_point = None
        self._probe_timer.stop()
        if self._probe_thread is not None:
            self._probe_thread.requestInterruption()

    @Slot()
    def _probe(self):
        if self._probe_thread is not None or self._probe_point is None:
            return
        point, generation = self._probe_point, self._probe_generation
        self._probe_point = None
        thread = _ReadThread(read_element_at_point)
        thread.point = point
        self._probe_thread = thread
        _RUNNING.add(thread)
        thread.snapshot.connect(lambda result, p=point, g=generation: self._probe_received(p, g, result))
        thread.finished.connect(lambda t=thread: self._probe_finished(t))
        self.destroyed.connect(thread.requestInterruption)
        thread.start()

    def _probe_received(self, point, generation, result):
        if generation == self._probe_generation:
            self.element_ready.emit({'point': point, **result} if result else None)

    def _probe_finished(self, thread):
        _RUNNING.discard(thread)
        thread.deleteLater()
        if self._probe_thread is thread:
            self._probe_thread = None
        if self._probe_point is not None:
            self._probe_timer.start()

    @Slot()
    def _poll(self):
        if not self._active or self._thread is not None:
            return
        allow_inactive = self.allow_inactive() if callable(self.allow_inactive) else self.allow_inactive
        thread = _ReadThread(self._reader, self._scroll, bool(allow_inactive),
                             self._adapter, self._scan_timeout)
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
            if 'accessibility read was truncated' in snapshot.get('status', '').casefold():
                self._scan_timeout = min(MAX_READ_TIMEOUT, self._scan_timeout * 2)
            elif snapshot.get('complete'):
                self._scan_timeout = DEFAULT_READ_TIMEOUT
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

