"""Optional, one-shot XDG RemoteDesktop Notify transport (no EIS).

Import and construction are inert. The first request connects to the session bus.
All D-Bus work runs on a private loop; only one caller may use the public API.
"""
import asyncio
import math
from concurrent.futures import TimeoutError as FutureTimeoutError
from threading import Event, Lock, Thread
from uuid import uuid4

from .linux_portal_input import PortalUnavailable

DEST = 'org.freedesktop.portal.Desktop'
ROOT = '/org/freedesktop/portal/desktop'
PREFIX = 'org.freedesktop.portal.'
DBUS = 'org.freedesktop.DBus'
REQUESTS = {('RemoteDesktop', 'CreateSession'): 'a{sv}',
            ('RemoteDesktop', 'SelectDevices'): 'oa{sv}',
            ('ScreenCast', 'SelectSources'): 'oa{sv}',
            ('RemoteDesktop', 'Start'): 'osa{sv}'}
NOTIFY = {'NotifyPointerMotionAbsolute': 'oa{sv}udd',
          'NotifyPointerButton': 'oa{sv}iu',
          'NotifyKeyboardKeysym': 'oa{sv}iu'}


def _dependencies():
    try:
        from dbus_fast import Message, MessageType, Variant
        from dbus_fast.aio import MessageBus
    except ImportError as error:
        raise PortalUnavailable('Install the optional linux-portal extra (dbus-fast)') from error
    return Message, MessageType, Variant, MessageBus


class DBusPortalTransport:
    """Exclusively owned transport. Always disconnect in a finally block.

    The timeout bounds each bus call and each user-interaction response wait.
    A failed request permanently disconnects, closing even late-created sessions.
    No reconnect, input retry, restore token, or implicit backend fallback.
    """
    def __init__(self, *, timeout=60.0, _bus_factory=None):
        if isinstance(timeout, bool) or not isinstance(timeout, (float, int)) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError('timeout must be finite positive seconds')
        self._timeout = timeout
        self._factory = _bus_factory  # Private test seam; never supplied by untrusted callers.
        self._loop = None
        self._thread = None
        self._core = None
        self._lock = Lock()
        self._ended = False
        self._cancelled = Event()

    def request_cancel(self):
        """Request permanent cancellation without waiting or touching the bus.

        Safe from another thread, including before the first request. The
        serialized caller performs teardown; this signal does not confirm
        that cleanup has finished or that a remote dialog has disappeared.
        An idle owner must still call disconnect() in its finally block.
        """
        self._cancelled.set()

    def _run(self, operation, *args):
        if not self._lock.acquire(blocking=False):
            raise PortalUnavailable('Concurrent transport use is forbidden')
        try:
            if self._ended or self._cancelled.is_set():
                self._disconnect_locked()
                raise PortalUnavailable('Transport is permanently disconnected')
            if self._loop is None:
                deps = _dependencies()
                self._loop = asyncio.new_event_loop()
                self._core = _Core(self._timeout, self._factory, deps, self._cancelled)
                self._thread = Thread(target=self._loop.run_forever, daemon=True, name='spellcursor-portal')
                self._thread.start()
            future = asyncio.run_coroutine_threadsafe(self._core.execute(operation, args), self._loop)
            try:
                cancellation_sent = False
                while True:
                    if self._cancelled.is_set() and not cancellation_sent:
                        self._loop.call_soon_threadsafe(self._core.cancel_pending)
                        cancellation_sent = True
                    try:
                        result = future.result(timeout=0.05)
                        break
                    except FutureTimeoutError:
                        # A completed operation may itself have timed out.
                        if future.done():
                            result = future.result()
                            break
                if self._cancelled.is_set():
                    raise PortalUnavailable('Transport cancellation requested')
                return result
            except BaseException as error:
                # Cancellation/KeyboardInterrupt must not leave an unobserved request.
                future.cancel()
                cleanup = asyncio.run_coroutine_threadsafe(self._core.shutdown(), self._loop)
                try:
                    cleanup.result(timeout=self._timeout + 1)
                finally:
                    if self._cancelled.is_set():
                        self._disconnect_locked()
                if self._cancelled.is_set():
                    raise PortalUnavailable('Transport cancellation requested') from error
                raise
        finally:
            self._lock.release()

    def request(self, interface, method, *args):
        return self._run('request', interface, method, args)

    def watch_closed(self, session, on_closed):
        return self._run('watch', session, on_closed)

    def notify(self, method, session, options, *args):
        return self._run('notify', method, session, options, args)

    def close(self, session):
        if not self._ended and self._core is not None:
            return self._run('close', session)

    def disconnect(self):
        # Own the same gate for the entire teardown. A concurrent caller must
        # not stop a loop whose request is still waiting on a response.
        if not self._lock.acquire(blocking=False):
            raise PortalUnavailable('Concurrent transport use is forbidden')
        try:
            self._disconnect_locked()
        finally:
            self._lock.release()

    def _disconnect_locked(self):
        # Only the serialized owner may tear down or stop the private loop.
        if self._ended:
            return
        try:
            if self._core is not None:
                future = asyncio.run_coroutine_threadsafe(self._core.shutdown(), self._loop)
                future.result(timeout=self._timeout + 1)
        finally:
            self._ended = True
            if self._loop is not None:
                self._loop.call_soon_threadsafe(self._loop.stop)
                self._thread.join(timeout=self._timeout + 1)
                if self._thread.is_alive():
                    raise PortalUnavailable('Transport worker failed to stop')
                self._loop.close()


class _Core:
    def __init__(self, timeout, factory, deps, cancelled=None):
        self.timeout = timeout
        self.cancelled = cancelled or Event()
        self.operation_task = None
        self.Message, self.MessageType, self.Variant, self.Bus = deps
        self.factory = factory
        self.bus = None
        self.owner = None
        self.dead = False
        self.sessions = set()
        self.closed = set()
        self.callbacks = {}
        self.responses = {}
        self.waiters = {}
        self.disconnect_task = None
        self.grants = {}
        self.requested = {}

    async def execute(self, operation, args):
        self.operation_task = asyncio.current_task()
        try:
            if self.cancelled.is_set():
                raise PortalUnavailable('Transport cancellation requested')
            return await getattr(self, operation)(*args)
        finally:
            self.operation_task = None

    def cancel_pending(self):
        # Called only on the private loop. Do not cancel the concurrent future:
        # its completion must mean the operation's finally blocks have run.
        if self.operation_task is not None and not self.operation_task.done():
            self.operation_task.cancel()

    def unwrap(self, value):
        if isinstance(value, self.Variant):
            return self.unwrap(value.value)
        if isinstance(value, dict):
            return {k: self.unwrap(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.unwrap(v) for v in value]
        return value

    def invalidate(self, session):
        self.closed.add(session)
        callback = self.callbacks.pop(session, None)
        if callback is not None:
            callback()

    def lost(self):
        self.dead = True
        if self.bus is not None:
            self.bus.disconnect()
        for session in tuple(self.sessions):
            self.invalidate(session)
        for future in self.waiters.values():
            if not future.done():
                future.set_exception(PortalUnavailable('Portal connection lost'))

    async def disconnected(self):
        try:
            await self.bus.wait_for_disconnect()
        except Exception:
            pass
        finally:
            self.lost()

    def signal(self, msg):
        if msg.message_type != self.MessageType.SIGNAL:
            return
        if msg.sender == DBUS and msg.interface == DBUS and msg.member == 'NameOwnerChanged' and msg.signature == 'sss' and len(msg.body) == 3 and msg.body[0] == DEST:
            if msg.body[1] == self.owner and msg.body[2] != self.owner:
                self.lost()
            return
        if msg.sender != self.owner:
            return
        if msg.interface == PREFIX + 'Session' and msg.member == 'Closed':
            # Record closure even before CreateSession has returned.
            self.invalidate(msg.path)
        elif msg.interface == PREFIX + 'Request' and msg.member == 'Response':
            # Broad subscription permits a different returned request path and
            # a response arriving before the method return. Bounded cache.
            if len(self.responses) >= 128:
                self.lost()
                return
            self.responses[msg.path] = msg
            future = self.waiters.get(msg.path)
            if future is not None and not future.done():
                future.set_result(msg)

    async def call(self, destination, path, interface, member, signature='', body=None):
        reply = await asyncio.wait_for(self.bus.call(self.Message(destination=destination,
            path=path, interface=interface, member=member, signature=signature, body=body or [])), self.timeout)
        if reply is None or reply.message_type != self.MessageType.METHOD_RETURN:
            raise PortalUnavailable(f'{interface}.{member} failed; input outcome may be uncertain')
        return reply

    async def connect(self):
        if self.dead:
            raise PortalUnavailable('Transport is permanently disconnected')
        if self.bus is not None:
            return
        self.bus = self.factory() if self.factory else self.Bus()
        await asyncio.wait_for(self.bus.connect(), self.timeout)
        self.disconnect_task = asyncio.create_task(self.disconnected())
        self.bus.add_message_handler(self.signal)
        # Start service without prompting; then pin its unique owner. Never trust
        # another client's broadcast Response/Closed signal.
        await self.call(DBUS, '/org/freedesktop/DBus', DBUS, 'StartServiceByName', 'su', [DEST, 0])
        await self.call(DBUS, '/org/freedesktop/DBus', DBUS, 'AddMatch', 's',
                        [f"type='signal',sender='{DBUS}',interface='{DBUS}',member='NameOwnerChanged',arg0='{DEST}'"])
        owner = await self.call(DBUS, '/org/freedesktop/DBus', DBUS, 'GetNameOwner', 's', [DEST])
        self.owner = owner.body[0]
        for interface in ('Request', 'Session'):
            await self.call(DBUS, '/org/freedesktop/DBus', DBUS, 'AddMatch', 's',
                [f"type='signal',sender='{self.owner}',interface='{PREFIX + interface}',path_namespace='{ROOT}'"])
        check = await self.call(DBUS, '/org/freedesktop/DBus', DBUS, 'GetNameOwner', 's', [DEST])
        if check.body != [self.owner] or self.dead:
            raise PortalUnavailable('Portal owner changed during connection')

    def active(self, session):
        if self.dead or session not in self.sessions or session in self.closed:
            raise PortalUnavailable('Session unavailable or revoked')

    async def request(self, interface, method, args):
        path = None
        try:
            signature = REQUESTS[(interface, method)]
            await self.connect()
            options = dict(args[-1])
            allowed = {'CreateSession': set(), 'SelectDevices': {'types'},
                       'SelectSources': {'types', 'multiple'}, 'Start': set()}[method]
            if set(options) - allowed:
                raise ValueError('Unsupported portal options')
            if method == 'SelectDevices' and (type(options.get('types')) is not int or options['types'] not in (1, 2, 3)):
                raise ValueError('Explicit keyboard/pointer device types are required')
            if method != 'CreateSession':
                self.active(args[0])
            token = 'lens_' + uuid4().hex
            options['handle_token'] = token
            if method == 'CreateSession':
                options['session_handle_token'] = 'lens_' + uuid4().hex
            variants = {k: self.Variant('b' if k == 'multiple' else 'u' if k == 'types' else 's', v)
                        for k, v in options.items()}
            sender = self.bus.unique_name[1:].replace('.', '_')
            path = ROOT + '/request/' + sender + '/' + token
            reply = await self.call(self.owner, ROOT, PREFIX + interface, method, signature, [*args[:-1], variants])
            if reply.signature != 'o' or len(reply.body) != 1 or not reply.body[0].startswith(ROOT + '/request/'):
                raise PortalUnavailable('Malformed request handle')
            path = reply.body[0]
            response = self.responses.pop(path, None)
            if response is None:
                future = asyncio.get_running_loop().create_future()
                self.waiters[path] = future
                response = await asyncio.wait_for(future, self.timeout)
                self.responses.pop(path, None)
            if self.dead or response.signature != 'ua{sv}' or len(response.body) != 2 or response.body[0] != 0:
                raise PortalUnavailable('Portal request cancelled, denied, or malformed')
            result = self.unwrap(response.body[1])
            if method == 'CreateSession':
                session = result.get('session_handle')
                expected = ROOT + '/session/' + sender + '/' + options['session_handle_token']
                if session != expected:
                    raise PortalUnavailable('Unexpected session handle')
                self.sessions.add(session)
                self.active(session)
            elif method == 'SelectDevices':
                self.requested[args[0]] = options['types']
            elif method == 'Start':
                devices = result.get('devices', 0)
                streams = result.get('streams', [])
                if type(devices) is not int or not 0 <= devices <= 7:
                    raise PortalUnavailable('Malformed devices grant')
                nodes = set()
                for stream in streams:
                    if not isinstance(stream, list) or len(stream) != 2 or type(stream[0]) is not int or not 0 < stream[0] < 2**32 or not isinstance(stream[1], dict):
                        raise PortalUnavailable('Malformed streams grant')
                    nodes.add(stream[0])
                self.grants[args[0]] = (devices & self.requested.get(args[0], 0), nodes)
            return result
        except BaseException:
            if path and self.bus is not None and not self.dead and not self.cancelled.is_set():
                try:
                    await self.call(self.owner, path, PREFIX + 'Request', 'Close')
                except Exception:
                    pass
            await self.shutdown()
            raise
        finally:
            if path:
                self.waiters.pop(path, None)
                self.responses.pop(path, None)

    async def watch(self, session, callback):
        if not callable(callback) or session not in self.sessions:
            raise ValueError('Unknown session or invalid callback')
        if self.dead or session in self.closed:
            callback()
        else:
            self.callbacks[session] = callback

    async def notify(self, method, session, options, args):
        self.active(session)
        if options or method not in NOTIFY:
            raise ValueError('Unsupported input method/options')
        devices, nodes = self.grants.get(session, (0, set()))
        bit = 1 if method == 'NotifyKeyboardKeysym' else 2
        if not devices & bit:
            raise PortalUnavailable('Device not granted')
        if method == 'NotifyPointerMotionAbsolute' and args[0] not in nodes:
            raise PortalUnavailable('Stream not granted')
        try:
            await self.call(self.owner, ROOT, PREFIX + 'RemoteDesktop', method, NOTIFY[method], [session, {}, *args])
        except BaseException:
            await self.shutdown()
            raise

    async def close(self, session):
        if session not in self.sessions:
            raise ValueError('Unknown session')
        if self.dead or session in self.closed:
            return
        self.invalidate(session)
        try:
            await self.call(self.owner, session, PREFIX + 'Session', 'Close')
        finally:
            self.grants.pop(session, None)

    async def shutdown(self):
        self.lost()
        if self.bus is not None:
            # Disappearance closes all sessions, including a late CreateSession.
            self.bus.disconnect()
        if self.disconnect_task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(self.disconnect_task), self.timeout)
            except (Exception, asyncio.CancelledError):
                self.disconnect_task.cancel()
                await asyncio.gather(self.disconnect_task, return_exceptions=True)
