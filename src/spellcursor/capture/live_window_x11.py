"""Explicit XComposite client-window crops; no root capture or redirection.

Python-Xlib is optional and imported lazily. All entry points run on the Qt GUI
thread. Selection reads metadata only; pixels require fresh per-run approval.
"""
from __future__ import annotations

import os
import re
import sys
import threading
from pathlib import Path

from qtpy.QtCore import QObject, QRect, QTimer, Signal
from qtpy.QtGui import QGuiApplication, QImage, QPixmap

from spellcursor.capture.screen_capture import CaptureCapability, x11_capability

_CONNECT_LOCK = threading.RLock()


def _connect():
    from Xlib import display, error, xauth
    # Python-Xlib 0.33 omits Xauthority FamilyWild. Honor that normal auth
    # record only for this local display, without writing credentials/settings.
    # The wrapper exists only during connection and only on this thread.
    name = os.environ.get('DISPLAY', '')
    match = re.fullmatch(r'(?:unix/)?(?:unix)?:([0-9]+)(?:\.([0-9]+))?', name)
    if not match:
        raise RuntimeError('Window capture requires a local Unix X11 display.')
    number = int(match.group(1))
    owner = threading.get_ident()
    with _CONNECT_LOCK:
        original = xauth.Xauthority.get_best_auth

        def compatible(auth, family, address, dispno,
                       types=(b'MIT-MAGIC-COOKIE-1',)):
            try:
                return original(auth, family, address, dispno, types)
            except error.XNoAuthError:
                if (threading.get_ident() == owner and
                        family == xauth.FamilyLocal and int(dispno) == number):
                    for scheme in types:
                        for fam, _addr, num, kind, data in auth.entries:
                            if (fam == 65535 and num == str(number).encode('ascii')
                                    and kind == scheme):
                                return kind, data
                raise

        xauth.Xauthority.get_best_auth = compatible
        try:
            # Explicit unix transport prevents Python-Xlib's TCP fallback.
            return display.Display('unix/:' + str(number) + '.' + str(int(match.group(2) or 0)))
        finally:
            xauth.Xauthority.get_best_auth = original


def _eligibility():
    result = x11_capability()
    if not result.implemented:
        raise RuntimeError(result.detail)
    if sys.byteorder != 'little' or QGuiApplication.screens()[0].devicePixelRatio() != 1:
        raise RuntimeError('Window capture requires little-endian pixels and 100% screen scale.')


def _compositor(d):
    if d.screen_count() != 1 or d.get_default_screen() != 0:
        raise RuntimeError('Window capture requires exactly one X11 screen.')
    if not d.has_extension('Composite'):
        raise RuntimeError('XComposite is unavailable.')
    version = d.composite_query_version()
    if (version.major_version, version.minor_version) < (0, 2):
        raise RuntimeError('XComposite 0.2 or newer is required.')
    owner = d.get_selection_owner(d.intern_atom('_NET_WM_CM_S0'))
    if not owner:
        raise RuntimeError('An active X11 compositor is required; Spellcursor never redirects windows.')
    return owner.id


def _property(d, window, name, kind=None):
    from Xlib import X
    value = window.get_full_property(d.intern_atom(name), X.AnyPropertyType if kind is None else kind)
    return None if value is None else value.value


def _parents(pid):
    chain = set()
    while pid > 1 and pid not in chain:
        chain.add(pid)
        try:
            # Process metadata only; no command line or environment access.
            stat = Path('/proc/%d/stat' % pid).read_text()
            pid = int(stat.rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return chain


def _own_window_ids():
    return {int(w.winId()) for w in QGuiApplication.topLevelWindows()}


def _client_metadata(d, window):
    from Xlib import X, Xatom
    root = d.screen().root
    clients = _property(d, root, '_NET_CLIENT_LIST', Xatom.WINDOW)
    if clients is None or window.id not in clients or window.id in _own_window_ids():
        raise RuntimeError('Select a normal application client window other than Spellcursor.')
    attrs = window.get_attributes()
    if attrs.map_state != X.IsViewable or attrs.override_redirect:
        raise RuntimeError('The selected window is not viewable.')
    states = _property(d, window, '_NET_WM_STATE', Xatom.ATOM)
    unavailable_states = {d.intern_atom('_NET_WM_STATE_HIDDEN'),
                          d.intern_atom('_NET_WM_STATE_SHADED')}
    if states is not None and unavailable_states.intersection(int(s) for s in states):
        raise RuntimeError('The selected window is minimized or shaded.')
    desktop = _property(d, window, '_NET_WM_DESKTOP', Xatom.CARDINAL)
    current = _property(d, root, '_NET_CURRENT_DESKTOP', Xatom.CARDINAL)
    # EWMH 0xffffffff means all desktops. STICKY alone only fixes a window's
    # position while a virtual desktop scrolls; it does not imply all desktops.
    if desktop is None or len(desktop) != 1:
        raise RuntimeError('The selected window must advertise its desktop.')
    if int(desktop[0]) != 0xffffffff:
        if current is None or len(current) != 1 or int(desktop[0]) != int(current[0]):
            raise RuntimeError('The selected window is not on the current desktop.')
    types = _property(d, window, '_NET_WM_WINDOW_TYPE', Xatom.ATOM)
    normal = d.intern_atom('_NET_WM_WINDOW_TYPE_NORMAL')
    if types is not None and (len(types) != 1 or int(types[0]) != normal):
        raise RuntimeError('Only normal application client windows are supported.')
    pid_value = _property(d, window, '_NET_WM_PID', Xatom.CARDINAL)
    if pid_value is None or len(pid_value) != 1 or int(pid_value[0]) <= 1:
        raise RuntimeError('The application must advertise its process identity.')
    pid = int(pid_value[0])
    own_pid = os.getpid()
    if pid in _parents(own_pid) or own_pid in _parents(pid):
        raise RuntimeError('Spellcursor and its related process windows cannot be captured.')
    wm_class = tuple(window.get_wm_class() or ())
    if any('spellcursor' in str(part).lower() for part in wm_class):
        raise RuntimeError('Spellcursor windows cannot be captured.')
    title_value = _property(d, window, '_NET_WM_NAME', d.intern_atom('UTF8_STRING'))
    title = (bytes(title_value).decode('utf-8', 'replace') if title_value is not None
             else str(window.get_wm_name() or 'Untitled window'))
    title = ' '.join(title.split())[:512]
    if re.search(r'\bspellcursor\b', title, re.IGNORECASE):
        raise RuntimeError('Spellcursor windows cannot be captured.')
    return (pid, wm_class, title), title


def list_window_sources():
    """Return eligible mapped client IDs/titles; never read any pixels."""
    from Xlib import Xatom
    _eligibility()
    d = _connect()
    try:
        _compositor(d)
        ids = _property(d, d.screen().root, '_NET_CLIENT_LIST', Xatom.WINDOW)
        result = []
        for wid in ([] if ids is None else ids):
            try:
                window = d.create_resource_object('window', int(wid))
                _identity, title = _client_metadata(d, window)
                result.append({'id': int(wid), 'title': title})
            except Exception:
                # A client may vanish while the metadata-only picker is open.
                continue
        return result
    finally:
        d.close()


class LiveX11Window(QObject):
    excludes_overlay = True
    frame = Signal(object)
    stopped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self._tick)
        self._display = self._window = self._pixmap = self._backing = None
        self._errors = []
        self._watched = set()
        self._watched_geometry = {}
        self._ancestry = []
        self._identity = None
        self.window_id = None
        self.title = ''
        self.region = QRect()
        self.screen = None
        self.blocked = None
        self._serial = 0
        app = QGuiApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.close)

    def capability(self):
        d = None
        try:
            _eligibility()
            d = _connect()
            _compositor(d)
            supported, detail = True, ('Eligible for explicit XComposite window crops, up to 5 fps; '
                                       'the chosen window must already be redirected by the compositor. '
                                       'Overlapping windows are excluded. Moving, hiding, or renaming '
                                       'the source stops capture and requires a new selection.')
        except Exception as exc:
            supported, detail = False, 'Window capture unavailable: ' + str(exc)
        finally:
            if d is not None:
                d.close()
        return CaptureCapability('x11-window', supported, 'selected-window-rectangle',
                                 detail, continuous=True, desktop_coordinates=True)

    def is_active(self):
        return self.timer.isActive()

    @property
    def window_title(self):
        return self.title

    def describe_selection(self):
        return self.title or 'No application window selected'

    def _on_error(self, error, request):
        operation = type(request).__name__ if request is not None else 'X11 request'
        if operation == 'NameWindowPixmap' and type(error).__name__ == 'BadMatch':
            self._errors.append('The selected backing is no longer visible or is not redirected '
                                'by the compositor (possibly fullscreen or bypassing compositing). '
                                'Spellcursor will not redirect it.')
            return 1
        self._errors.append('%s: %s (major=%s, minor=%s)' % (
            operation, type(error).__name__,
            getattr(error, 'major_opcode', '?'), getattr(error, 'minor_opcode', '?')))
        return 1

    def _sync(self):
        self._display.sync()
        if self._errors:
            raise RuntimeError('X11 rejected the selected-window operation: ' + self._errors[0])

    def _drain(self):
        from Xlib import X
        self._sync()
        while self._display.pending_events():
            event = self._display.next_event()
            wid = getattr(getattr(event, 'window', None), 'id', None)
            if wid not in self._watched:
                # Watch siblings of every link above the selected client. Even
                # an overlap that maps and disappears between geometry reads
                # invalidates the frame pixels. Do not watch the app's own
                # child subtree or unrelated root-level desktop windows.
                ancestors = self._watched - {self.window_id}
                recipients = {getattr(getattr(event, field, None), 'id', None)
                              for field in ('event', 'parent')}
                if recipients.intersection(ancestors) and event.type in (
                        X.CreateNotify, X.MapNotify, X.UnmapNotify, X.DestroyNotify,
                        X.ReparentNotify, X.ConfigureNotify, X.CirculateNotify):
                    raise RuntimeError('Selected window frame children changed; select and approve again.')
                continue
            if event.type in (X.UnmapNotify, X.DestroyNotify, X.ReparentNotify, X.MapNotify):
                raise RuntimeError('Selected window changed; select it and approve again.')
            if event.type == X.ConfigureNotify:
                # Real events use parent-relative outer coordinates. ICCCM WM
                # synthetic events use root-relative outer coordinates. Ignore
                # only stacking-only notifications, never a move-away-and-back.
                physical, synthetic = self._watched_geometry[wid]
                expected = synthetic if event.send_event else physical
                observed = (event.x, event.y, event.width, event.height, event.border_width)
                if observed != expected:
                    raise RuntimeError('Selected window geometry changed; select it and approve again.')
            # CirculateNotify describes stacking only; it cannot change the
            # selected client's existing Composite backing pixels.

    def select_window(self, window_id, title=''):
        """Bind the explicit ID on a live connection, not focus or title lookup."""
        self.close()
        try:
            from Xlib import X
            _eligibility()
            self._display = d = _connect()
            d.set_error_handler(self._on_error)
            self._compositor_id = _compositor(d)
            self._window = d.create_resource_object('window', int(window_id))
            self._identity, actual_title = _client_metadata(d, self._window)
            self.window_id, self.title = int(window_id), actual_title
            current = self._window
            root = d.screen().root
            while current.id != root.id:
                if current.id in self._watched or len(self._watched) >= 64:
                    raise RuntimeError('Unsupported window ancestry.')
                self._watched.add(current.id)
                self._ancestry.append(current.id)
                self._backing = current
                mask = X.StructureNotifyMask
                if current.id != self.window_id:
                    mask |= X.SubstructureNotifyMask
                current.change_attributes(event_mask=mask)
                geometry = current.get_geometry()
                origin = root.translate_coords(current, 0, 0)
                physical = (geometry.x, geometry.y, geometry.width, geometry.height,
                            geometry.border_width)
                synthetic = (origin.x - geometry.border_width, origin.y - geometry.border_width,
                             geometry.width, geometry.height, geometry.border_width)
                self._watched_geometry[current.id] = (physical, synthetic)
                current = current.query_tree().parent
            self._sync()
            self._selection_geometry = self._window_geometry()
            self._backing_geometry = self._window_geometry(self._backing)
            self._drain()
            return QRect(self._selection_geometry)
        except Exception as exc:
            self._close_selection()
            raise ValueError('Window selection failed: ' + str(exc)) from exc

    def _window_geometry(self, window=None):
        from Xlib import X
        window = self._window if window is None else window
        attrs = window.get_attributes()
        geo = window.get_geometry()
        if attrs.map_state != X.IsViewable or geo.border_width != 0 or geo.depth != 24:
            raise RuntimeError('Window must remain viewable with 24-bit depth and no client border.')
        root = self._display.screen().root
        pos = root.translate_coords(window, 0, 0)
        if not pos.same_screen:
            raise RuntimeError('Window moved to another screen.')
        return QRect(pos.x, pos.y, geo.width, geo.height)

    def _validate(self):
        _eligibility()
        screens = QGuiApplication.screens()
        if (screens[0] is not self.screen or self.screen.geometry() != self._screen_geometry
                or _compositor(self._display) != self._compositor_id):
            raise RuntimeError('Display or compositor changed; select and approve again.')
        xscreen = self._display.screen()
        if (xscreen.width_in_pixels != self._screen_geometry.width()
                or xscreen.height_in_pixels != self._screen_geometry.height()):
            raise RuntimeError('X11 and Qt screen coordinates differ.')
        self._drain()
        identity, _title = _client_metadata(self._display, self._window)
        if identity != self._identity or self._window_geometry() != self._selection_geometry:
            raise RuntimeError('Selected window changed; select and approve again.')
        self._validate_backing()
        self._drain()

    def _validate_backing(self):
        from Xlib import X
        d = self._display
        root = d.screen().root
        if self._backing.id == root.id or self._window_geometry(self._backing) != self._backing_geometry:
            raise RuntimeError('Selected window backing changed.')
        if not self._backing_geometry.contains(self.region):
            raise RuntimeError('Crop is outside the selected window backing.')
        # A reparenting WM redirects the outer frame, not necessarily its client.
        # Prove that the approved client crop contains no unrelated frame child.
        for index, wid in enumerate(self._ancestry):
            window = d.create_resource_object('window', wid)
            tree = window.query_tree()
            expected_parent = self._ancestry[index + 1] if index + 1 < len(self._ancestry) else root.id
            if tree.parent.id != expected_parent:
                raise RuntimeError('Selected window ancestry changed.')
            if index == 0:
                continue  # Children of the selected application are its content.
            for child in tree.children:
                if child.id == self._ancestry[index - 1]:
                    continue
                attrs = child.get_attributes()
                if attrs.map_state != X.IsViewable or attrs.win_class == X.InputOnly:
                    continue
                geo = child.get_geometry()
                pos = root.translate_coords(child, 0, 0)
                bounds = QRect(pos.x - geo.border_width, pos.y - geo.border_width,
                               geo.width + 2 * geo.border_width, geo.height + 2 * geo.border_width)
                if bounds.intersects(self.region):
                    raise RuntimeError('Another frame child overlaps the selected client crop.')

    def _check_format(self):
        from Xlib import X
        d = self._display
        info = d.display.info
        formats = [f for f in info.pixmap_formats if f.depth == 24]
        attrs = self._backing.get_attributes()
        visuals = [v for depth in d.screen().allowed_depths if depth.depth == 24
                   for v in depth.visuals if v.visual_id == attrs.visual]
        if (info.image_byte_order != X.LSBFirst or len(formats) != 1
                or formats[0].bits_per_pixel != 32 or formats[0].scanline_pad != 32
                or len(visuals) != 1 or visuals[0].visual_class != X.TrueColor
                or (visuals[0].red_mask, visuals[0].green_mask, visuals[0].blue_mask)
                != (0xff0000, 0xff00, 0xff)):
            raise RuntimeError('Only standard 24-bit TrueColor / 32-bpp little-endian pixels are supported.')

    def start(self, region, *, explicitly_approved=False, blocked=None):
        self.stop('Stopped; pixels cleared')
        if not explicitly_approved:
            return False
        try:
            if self._window is None:
                raise RuntimeError('Select an application window first.')
            _eligibility()
            self.screen = QGuiApplication.screens()[0]
            self._screen_geometry = QRect(self.screen.geometry())
            self.region = QRect(region)
            if (self.region.width() < 16 or self.region.height() < 16
                    or self.region.width() * self.region.height() > 2_000_000
                    or not self._screen_geometry.contains(self.region)
                    or not self._selection_geometry.contains(self.region)):
                raise RuntimeError('Choose a 16px or larger crop wholly inside the selected window and screen (maximum 2 megapixels).')
            self.blocked = blocked
            self._validate()
            self._check_format()
            self._renew_pixmap()
            self._validate()
            self.timer.start()
            return True
        except Exception as exc:
            self._stop('Window capture stopped: ' + str(exc), clear_selection=True)
            return False

    def _renew_pixmap(self):
        # A named pixmap keeps old storage alive even after compositor
        # unredirection/re-redirection, which need not cause a geometry event.
        # Re-name the exact bound backing for every frame; never read an old
        # pixmap after a naming failure or try a different drawable.
        previous, self._pixmap = self._pixmap, None
        if previous is not None:
            previous.free(onerror=self._on_error)
            self._sync()
        rejected = []

        def naming_error(error, request):
            rejected.append(True)
            return self._on_error(error, request)

        candidate = self._backing.composite_name_window_pixmap(onerror=naming_error)
        try:
            self._sync()
        except Exception:
            if rejected:
                # The server explicitly refused creation. Release only the
                # local ID; FreePixmap would refer to a nonexistent resource.
                candidate.display.free_resource_id(candidate.id)
            # An uncertain connection outcome is cleaned by closing the display
            # in the failure handler, rather than retrying or guessing success.
            raise
        self._pixmap = candidate
        geo = self._pixmap.get_geometry()
        if (geo.depth != 24 or geo.width != self._backing_geometry.width()
                or geo.height != self._backing_geometry.height()):
            raise RuntimeError('Unexpected Composite pixmap geometry.')

    def stop(self, reason='Stopped; pixels cleared'):
        self._stop(reason)

    def _stop(self, reason, *, clear_selection=False):
        self._serial += 1
        self.timer.stop()
        pixmap, self._pixmap = self._pixmap, None
        if pixmap is not None:
            try:
                pixmap.free()
                self._display.sync()
            except Exception:
                pass
        self.region = QRect()
        self.screen = None
        self.blocked = None
        if clear_selection:
            self._close_selection()
        self.stopped.emit(reason)

    def close(self):
        """Dispose the selected connection when the owning UI is closed."""
        self._stop('Stopped; pixels cleared', clear_selection=True)

    def _close_selection(self):
        d, self._display = self._display, None
        self._window = self._backing = None
        self.window_id, self.title = None, ''
        self._identity = None
        self._watched.clear()
        self._watched_geometry.clear()
        self._ancestry.clear()
        self._errors.clear()
        if d is not None:
            try:
                d.close()
            except Exception:
                pass

    def _tick(self):
        if not self.is_active():
            return
        serial = self._serial
        try:
            from Xlib import X
            self._validate()
            if self.blocked and self.blocked(self.region):
                raise RuntimeError('The viewer is hidden or capture is blocked.')
            # A host callback can synchronously stop/restart the source.
            if serial != self._serial or not self.is_active():
                return
            self._validate()
            self._renew_pixmap()
            self._validate()
            local = self.region.translated(-self._backing_geometry.topLeft())
            reply = self._pixmap.get_image(local.x(), local.y(), local.width(),
                                          local.height(), X.ZPixmap, 0xffffff)
            self._validate()
            if reply.depth != 24 or len(reply.data) != local.width() * local.height() * 4:
                raise RuntimeError('Unexpected X11 image format or byte count.')
            image = QImage(reply.data, local.width(), local.height(), local.width() * 4,
                           QImage.Format_RGB32).copy()
            if image.isNull():
                raise RuntimeError('X11 returned an empty window image.')
            if serial == self._serial and self.is_active():
                self.frame.emit(QPixmap.fromImage(image))
        except Exception as exc:
            self._stop('Window capture stopped: ' + str(exc), clear_selection=True)
