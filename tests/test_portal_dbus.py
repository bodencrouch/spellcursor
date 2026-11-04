"""Wire-level mocks only. Never opens a bus or sends operating-system input."""
import asyncio
import unittest
from threading import Event, Thread
from types import SimpleNamespace
from spellcursor.portal_dbus import DBusPortalTransport, DEST, ROOT, PREFIX, DBUS
from spellcursor.linux_portal_input import PortalBackend, PortalUnavailable, StreamRegion
from spellcursor.desktop_input import Capability, CoordinateSpace, Point
try:
    from dbus_fast import MessageType, Variant
except ImportError:
    MessageType = Variant = None


class FakeBus:
    unique_name = ':1.42'

    def __init__(self):
        self.calls = []
        self.handler = None
        self.finished = asyncio.get_running_loop().create_future()
        self.delayed = False
        self.drop_on_request = False
        self.denied = False
        self.no_response = False
        self.alternate = False
        self.early_close = False
        self.devices = 3
        self.streams = [[42, {}]]
        self.fail_notify = False
        self.disconnected = False
        self.owner = ':1.2'

    async def connect(self): return self
    def add_message_handler(self, handler): self.handler = handler
    async def wait_for_disconnect(self): await self.finished
    def disconnect(self):
        self.disconnected = True
        if not self.finished.done(): self.finished.set_result(None)
    def signal(self, path, interface, member, signature, body, sender=':1.2'):
        self.handler(SimpleNamespace(message_type=MessageType.SIGNAL, path=path,
            interface=interface, member=member, signature=signature, body=body, sender=sender))

    async def call(self, message):
        # Verify every signature/body with the actual dbus-fast marshaller.
        message._marshall(False)
        self.calls.append(message)
        result = SimpleNamespace(message_type=MessageType.METHOD_RETURN, body=[], signature='')
        if message.member == 'GetNameOwner': result.body = [self.owner]
        if message.member in ('CreateSession', 'SelectDevices', 'SelectSources', 'Start'):
            options = message.body[-1]
            path = ROOT + '/request/1_42/' + options['handle_token'].value
            if self.alternate: path += '_alternate'
            data = {}
            if message.member == 'CreateSession':
                self.session = ROOT + '/session/1_42/' + options['session_handle_token'].value
                data = {'session_handle': Variant('s', self.session)}
                if self.early_close:
                    self.signal(self.session, PREFIX+'Session', 'Closed', 'a{sv}', [{}])
            elif message.member == 'Start':
                data = {'devices': Variant('u', self.devices), 'streams': Variant('a(ua{sv})', self.streams)}
            result.body, result.signature = [path], 'o'
            if self.drop_on_request:
                self.disconnect()
            elif not self.no_response:
                args = (path, PREFIX+'Request', 'Response', 'ua{sv}', [1 if self.denied else 0, data])
                if self.delayed:
                    asyncio.get_running_loop().call_later(0.001, self.signal, *args)
                else:
                    self.signal(*args)
        if message.member.startswith('Notify') and self.fail_notify:
            result.message_type = MessageType.ERROR
        return result


@unittest.skipIf(MessageType is None, 'optional dbus-fast not installed')
class TransportTests(unittest.TestCase):
    def setUp(self):
        self.buses = []
        def factory():
            bus = FakeBus()
            self.buses.append(bus)
            return bus
        self.transport = DBusPortalTransport(timeout=0.05, _bus_factory=factory)
        self.addCleanup(self.transport.disconnect)

    def setup_backend(self, pointer=True):
        backend = PortalBackend(self.transport)
        self.addCleanup(backend.close)
        backend.start(permission_to_prompt=True, pointer=pointer, permission_to_share_screen=pointer)
        if pointer: backend.bind_regions((StreamRegion(42, -100, 50, 100, 100),))
        return backend

    def configure(self, **values):
        old = self.transport._factory
        def factory():
            bus = old()
            for key, value in values.items(): setattr(bus, key, value)
            return bus
        self.transport._factory = factory

    def test_inert_construction_and_permission_guard(self):
        backend = PortalBackend(self.transport)
        with self.assertRaises(PermissionError): backend.start()
        self.assertEqual(self.buses, [])

    def test_wire_signatures_and_stream_mapping(self):
        backend = self.setup_backend()
        backend.move(Point(-75, 80, CoordinateSpace.DESKTOP_LOGICAL))
        backend.key_down('a'); backend.key_up('a')
        messages = self.buses[0].calls
        motion = next(m for m in messages if m.member == 'NotifyPointerMotionAbsolute')
        self.assertEqual(motion.signature, 'oa{sv}udd')
        self.assertEqual(motion.body[2:], [42, 25, 30])
        key = next(m for m in messages if m.member == 'NotifyKeyboardKeysym')
        self.assertEqual(key.signature, 'oa{sv}iu')
        self.assertEqual(key.body[2:], [97, 1])
        first_request = next(i for i,m in enumerate(messages) if m.member == 'CreateSession')
        self.assertEqual(sum(m.member == 'AddMatch' for m in messages[:first_request]), 3)
        self.assertTrue(all(m.member != 'ConnectToEIS' for m in messages))

    def test_keyboard_only_does_not_select_sources(self):
        self.setup_backend(pointer=False)
        self.assertNotIn('SelectSources', [m.member for m in self.buses[0].calls])

    def test_alternate_handle_early_response(self):
        self.configure(alternate=True)
        self.setup_backend()

    def test_delayed_response(self):
        self.configure(delayed=True)
        self.setup_backend()

    def test_bus_loss_during_request(self):
        self.configure(drop_on_request=True)
        with self.assertRaises(PortalUnavailable): self.setup_backend()
        self.assertTrue(self.buses[0].disconnected)

    def test_concurrent_disconnect_does_not_stop_live_request(self):
        entered, release = Event(), Event()
        old = self.transport._factory
        def factory():
            bus = old()
            original = bus.call
            async def call(message):
                if message.member == 'CreateSession':
                    entered.set()
                    while not release.is_set():
                        await asyncio.sleep(0.001)
                return await original(message)
            bus.call = call
            return bus
        self.transport._factory = factory
        outcome = []
        def request():
            try:
                outcome.append(self.transport.request('RemoteDesktop', 'CreateSession', {}))
            except BaseException as error:
                outcome.append(error)
        worker = Thread(target=request)
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            with self.assertRaisesRegex(PortalUnavailable, 'Concurrent'):
                self.transport.disconnect()
            self.assertFalse(self.transport._ended)
            self.assertFalse(self.buses[0].disconnected)
        finally:
            release.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertIsInstance(outcome[0], dict)
        self.transport.disconnect()
        self.assertTrue(self.buses[0].disconnected)

    def test_select_devices_requires_explicit_types_before_dispatch(self):
        result = self.transport.request('RemoteDesktop', 'CreateSession', {})
        with self.assertRaisesRegex(ValueError, 'Explicit'):
            self.transport.request('RemoteDesktop', 'SelectDevices', result['session_handle'], {})
        self.assertNotIn('SelectDevices', [m.member for m in self.buses[0].calls])
        self.assertTrue(self.buses[0].disconnected)

    def test_actual_grants_gate_transport(self):
        self.configure(devices=1)
        backend = self.setup_backend(pointer=False)
        self.assertNotIn(Capability.POINTER, backend.capabilities().operations)
        with self.assertRaises(PortalUnavailable):
            self.transport.notify('NotifyPointerButton', self.buses[0].session, {}, 272, 1)
        self.assertFalse(any(m.member.startswith('Notify') for m in self.buses[0].calls))

    def test_wrong_stream_rejected(self):
        self.setup_backend()
        with self.assertRaises(PortalUnavailable):
            self.transport.notify('NotifyPointerMotionAbsolute', self.buses[0].session, {}, 99, 0., 0.)

    def test_denial_disconnects(self):
        self.configure(denied=True)
        with self.assertRaises(PortalUnavailable): self.setup_backend()
        self.assertTrue(self.buses[0].disconnected)

    def test_timeout_closes_request_and_disconnects(self):
        self.configure(no_response=True)
        with self.assertRaises(TimeoutError): self.setup_backend()
        self.assertTrue(self.buses[0].disconnected)
        self.assertTrue(any(m.interface == PREFIX+'Request' and m.member == 'Close' for m in self.buses[0].calls))

    def test_closure_before_create_reply(self):
        self.configure(early_close=True)
        with self.assertRaises(PortalUnavailable): self.setup_backend()
        self.assertTrue(self.buses[0].disconnected)

    def emit(self, callback):
        async def invoke(): callback(self.buses[0])
        asyncio.run_coroutine_threadsafe(invoke(), self.transport._loop).result()

    def test_revocation_blocks_further_input(self):
        backend = self.setup_backend()
        self.emit(lambda b: b.signal(b.session, PREFIX+'Session', 'Closed', 'a{sv}', [{}]))
        self.assertFalse(backend.capabilities().operations)
        with self.assertRaises(PortalUnavailable): backend.key_down('a')

    def test_spoofed_signal_ignored(self):
        backend = self.setup_backend()
        self.emit(lambda b: b.signal(b.session, PREFIX+'Session', 'Closed', 'a{sv}', [{}], ':1.666'))
        backend.key_down('a'); backend.key_up('a')

    def test_owner_loss_invalidates(self):
        backend = self.setup_backend()
        self.emit(lambda b: b.signal('/org/freedesktop/DBus', DBUS, 'NameOwnerChanged', 'sss', [DEST, ':1.2', ''], DBUS))
        with self.assertRaises(PortalUnavailable): backend.key_down('a')

    def test_disconnect_invalidates(self):
        backend = self.setup_backend()
        self.transport.disconnect()
        self.assertFalse(backend.capabilities().operations)
        with self.assertRaises(PortalUnavailable): backend.key_down('a')

    def test_notify_error_never_retries(self):
        backend = self.setup_backend()
        self.buses[0].fail_notify = True
        with self.assertRaises(PortalUnavailable): backend.key_down('a')
        with self.assertRaises(PortalUnavailable): backend.key_down('b')
        self.assertEqual(sum(m.member.startswith('Notify') for m in self.buses[0].calls), 1)
        self.assertTrue(self.buses[0].disconnected)

    def test_close_and_disconnect_idempotent(self):
        backend = self.setup_backend()
        backend.close(); backend.close()
        self.transport.disconnect(); self.transport.disconnect()
        self.assertEqual(sum(m.interface == PREFIX+'Session' and m.member == 'Close' for m in self.buses[0].calls), 1)


if __name__ == '__main__': unittest.main()
