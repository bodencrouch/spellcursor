"""Fake input/clock only; the optional transport suite replaces all bus I/O."""
import unittest
from threading import Event, Thread
from spellcursor.desktop_input import Capabilities, Capability, CoordinateSpace, InputBusy, UnsupportedInput
from spellcursor.pointer_planner import MotionRequest, Point, ScreenBounds, ReferencePlanner
from spellcursor.pointer_movement import PointerMovement, MovementState, MovementFailed
from spellcursor.linux_portal_input import PortalBackend, StreamRegion
from test_linux_portal_input import Fake
from test_portal_dbus import FakeBus, MessageType
from spellcursor.portal_dbus import DBusPortalTransport

SPACE = CoordinateSpace.DESKTOP_LOGICAL


class Clock:
    def __init__(self): self.now = 0.; self.on_sleep = None
    def monotonic(self): return self.now
    def sleep(self, seconds):
        self.now += max(seconds, 0.000001)
        if self.on_sleep: self.on_sleep()


class Backend:
    def __init__(self): self.moves = []; self.on_move = None; self.available = True
    def capabilities(self):
        return Capabilities(frozenset([Capability.POINTER]) if self.available else frozenset(),
                            frozenset([SPACE]))
    def move(self, point):
        self.moves.append(point)
        if self.on_move: self.on_move()


def request(start=(0, 0), end=(10, 10)):
    return MotionRequest(Point(*start), Point(*end), ScreenBounds(-100, -100, 100, 100), .04, .01)


class MovementTests(unittest.TestCase):
    def setup_motion(self, backend=None, req=None):
        b, c = backend or Backend(), Clock()
        m = PointerMovement(b, req or request(), space=SPACE, clock=c)
        return m, b, c

    def test_exact_endpoint_and_idempotent_terminal_run(self):
        m, b, c = self.setup_motion()
        self.assertEqual(b.moves, [])
        result = m.run()
        self.assertEqual(result.state, MovementState.COMPLETED)
        self.assertEqual(result.returned_indices, (0, 1, 2, 3, 4))
        self.assertEqual((b.moves[-1].x, b.moves[-1].y), (10, 10))
        self.assertEqual(m.run(), result)
        self.assertEqual(len(b.moves), 5)

    def test_cancel_before_run(self):
        m, b, c = self.setup_motion(); m.cancel()
        self.assertEqual(m.run().state, MovementState.CANCELLED)
        self.assertEqual(b.moves, [])

    def test_takeover_during_wait(self):
        m, b, c = self.setup_motion(); c.on_sleep = m.user_takeover
        self.assertEqual(m.run().state, MovementState.USER_TAKEOVER)
        self.assertEqual(len(b.moves), 1)

    def test_reentrant_stop_and_no_endpoint(self):
        m, b, c = self.setup_motion(); b.on_move = m.cancel
        result = m.run()
        self.assertEqual(result.state, MovementState.CANCELLED)
        self.assertEqual(result.returned_indices, (0,))

    def test_stop_at_endpoint_does_not_erase_delivered_sample(self):
        m, b, c = self.setup_motion()
        b.on_move = lambda: m.user_takeover() if len(b.moves) == 5 else None
        result = m.run()
        self.assertEqual(result.state, MovementState.USER_TAKEOVER)
        self.assertEqual(result.returned_indices[-1], 4)

    def test_delayed_clock_drops_stale_samples(self):
        m, b, c = self.setup_motion(); c.on_sleep = lambda: setattr(c, 'now', .1)
        self.assertEqual(m.run().returned_indices, (0, 4))

    def test_failure_exact_sample_and_cause_no_retry(self):
        m, b, c = self.setup_motion(); error = RuntimeError('injected then failed')
        def fail():
            if len(b.moves) == 3: raise error
        b.on_move = fail
        with self.assertRaises(MovementFailed) as caught: m.run()
        r = caught.exception.report
        self.assertIs(caught.exception.__cause__, error)
        self.assertEqual((r.returned_indices, r.failed_index, r.uncertain_index), ((0, 1), 2, 2))
        self.assertEqual(r.failure_phase, 'move')
        self.assertEqual(m.run(), r)
        self.assertEqual(len(b.moves), 3)

    def test_capability_loss_has_no_uncertain_delivery(self):
        m, b, c = self.setup_motion(); c.on_sleep = lambda: setattr(b, 'available', False)
        with self.assertRaises(MovementFailed) as caught: m.run()
        r = caught.exception.report
        self.assertEqual((r.failure_phase, r.failed_index, r.uncertain_index), ('capabilities', 1, None))
        self.assertEqual(len(b.moves), 1)

    def test_reentrant_stop_from_capabilities_prevents_delivery(self):
        for method, expected in [('cancel', MovementState.CANCELLED),
                                 ('user_takeover', MovementState.USER_TAKEOVER)]:
            with self.subTest(method=method):
                m, b, c = self.setup_motion()
                original = b.capabilities
                def stop_then_capabilities():
                    getattr(m, method)()
                    return original()
                b.capabilities = stop_then_capabilities
                result = m.run()
                self.assertEqual(result.state, expected)
                self.assertEqual(result.returned_indices, ())
                self.assertEqual(b.moves, [])

    def test_clock_regression_fails_closed(self):
        m, b, c = self.setup_motion(); c.on_sleep = lambda: setattr(c, 'now', -1)
        with self.assertRaises(MovementFailed) as caught: m.run()
        self.assertEqual(caught.exception.report.failure_phase, 'clock')
        self.assertIsNone(caught.exception.report.uncertain_index)
        self.assertEqual(len(b.moves), 1)

    def test_clock_nan_fails_before_input(self):
        m, b, c = self.setup_motion(); c.now = float('nan')
        with self.assertRaises(MovementFailed): m.run()
        self.assertEqual(b.moves, [])

    def test_reentrant_clock_stop_at_or_after_endpoint(self):
        for method, expected in [('cancel', MovementState.CANCELLED),
                                 ('user_takeover', MovementState.USER_TAKEOVER)]:
            for at in (0., .04, 1.):
                with self.subTest(method=method, at=at):
                    m, b, c = self.setup_motion()
                    count = 0
                    def read():
                        nonlocal count
                        count += 1
                        if count == 2:
                            getattr(m, method)()
                            return at
                        return 0.
                    c.monotonic = read
                    result = m.run()
                    self.assertEqual(result.state, expected)
                    self.assertEqual(b.moves, [])
                    self.assertIsNone(result.failure_phase)

    def test_wrong_coordinate_space_rejected_before_input(self):
        b = Backend()
        with self.assertRaises(UnsupportedInput):
            PointerMovement(b, request(), space=CoordinateSpace.DESKTOP_PHYSICAL)
        self.assertEqual(b.moves, [])

    def test_planner_cannot_substitute_request(self):
        class Other:
            def plan(self, req): return ReferencePlanner().plan(request(end=(1, 1)))
        with self.assertRaises(ValueError): PointerMovement(Backend(), request(), space=SPACE, planner=Other())

    def test_concurrent_stop_waits_for_inflight_and_blocks_next(self):
        m, b, c = self.setup_motion()
        entered, release, stopping, stopped = Event(), Event(), Event(), Event()
        b.on_move = lambda: (entered.set(), release.wait(2))
        runner = Thread(target=m.run); runner.start()
        self.assertTrue(entered.wait(1))
        with self.assertRaises(InputBusy): m.run()
        def stop(): stopping.set(); m.cancel(); stopped.set()
        stopper = Thread(target=stop); stopper.start()
        self.assertTrue(stopping.wait(1)); self.assertFalse(stopped.wait(.02))
        # Block the fake clock until cancellation owns the gate, avoiding
        # scheduler-dependent assumptions about lock acquisition fairness.
        c.on_sleep = lambda: stopped.wait(1)
        release.set(); runner.join(2); stopper.join(2)
        self.assertFalse(runner.is_alive()); self.assertFalse(stopper.is_alive())
        self.assertEqual(len(b.moves), 1)
        self.assertEqual(m.report.state, MovementState.CANCELLED)

    def portal(self):
        t = Fake(); b = PortalBackend(t)
        b.start(permission_to_prompt=True, pointer=True, permission_to_share_screen=True)
        b.bind_regions((StreamRegion(42, -100, 20, 100, 80),))
        return t, b

    def test_portal_local_coordinates(self):
        t, b = self.portal(); m, _, _ = self.setup_motion(b, request((-99, 21), (-1, 99)))
        m.run()
        calls = [x for x in t.calls if x[0] == 'NotifyPointerMotionAbsolute']
        self.assertEqual(calls[0], ('NotifyPointerMotionAbsolute', 42, 1, 1))
        self.assertEqual(calls[-1], ('NotifyPointerMotionAbsolute', 42, 99, 79))

    def test_portal_half_open_edge_rejected_before_any_delivery(self):
        t, b = self.portal(); before = len(t.calls)
        with self.assertRaises(UnsupportedInput): self.setup_motion(b, request((-99, 21), (0, 99)))
        self.assertEqual(len(t.calls), before)

    def test_portal_revocation_stops_delivery(self):
        t, b = self.portal(); m, _, c = self.setup_motion(b, request((-99, 21), (-1, 99)))
        c.on_sleep = t.callback
        with self.assertRaises(MovementFailed) as caught: m.run()
        self.assertEqual(caught.exception.report.returned_indices, (0,))
        self.assertIsNone(caught.exception.report.uncertain_index)

    def test_portal_interior_gap_rejected_before_first_delivery(self):
        class TwoStreams(Fake):
            def request(self, interface, method, *args):
                result = super().request(interface, method, *args)
                if method == 'Start': result['streams'] = [(42, {}), (43, {})]
                return result
        t = TwoStreams(); b = PortalBackend(t)
        b.start(permission_to_prompt=True, pointer=True, permission_to_share_screen=True)
        b.bind_regions((StreamRegion(42, -100, 0, 90, 100), StreamRegion(43, 10, 0, 90, 100)))
        before = len(t.calls)
        with self.assertRaises(UnsupportedInput): self.setup_motion(b, request((-90, 50), (90, 50)))
        self.assertEqual(len(t.calls), before)

    def test_cancel_during_failed_move_preserves_uncertainty(self):
        m, b, c = self.setup_motion()
        def fail():
            m.cancel()
            raise RuntimeError('delivery unknown')
        b.on_move = fail
        with self.assertRaises(MovementFailed) as caught: m.run()
        self.assertEqual(caught.exception.report.state, MovementState.FAILED)
        self.assertEqual(caught.exception.report.uncertain_index, 0)
        self.assertEqual(caught.exception.report.returned_indices, ())

    @unittest.skipIf(MessageType is None, 'optional dbus-fast not installed')
    def test_complete_stack_uses_fake_bus_only(self):
        buses = []
        def factory():
            bus = FakeBus(); buses.append(bus); return bus
        t = DBusPortalTransport(timeout=.1, _bus_factory=factory)
        b = PortalBackend(t); self.addCleanup(b.close)
        b.start(permission_to_prompt=True, pointer=True, permission_to_share_screen=True)
        b.bind_regions((StreamRegion(42, -100, 20, 100, 80),))
        m, _, _ = self.setup_motion(b, request((-99, 21), (-1, 99)))
        self.assertEqual(m.run().state, MovementState.COMPLETED)
        calls = [x for x in buses[0].calls if x.member == 'NotifyPointerMotionAbsolute']
        self.assertEqual(len(calls), 5)
        self.assertEqual(calls[-1].signature, 'oa{sv}udd')
        self.assertEqual(calls[-1].body[2:], [42, 99, 79])
        self.assertNotIn('ConnectToEIS', [x.member for x in buses[0].calls])

    @unittest.skipIf(MessageType is None, 'optional dbus-fast not installed')
    def test_full_stack_failed_notify_is_uncertain_and_not_retried(self):
        buses = []
        def factory():
            bus = FakeBus(); buses.append(bus); return bus
        t = DBusPortalTransport(timeout=.1, _bus_factory=factory)
        b = PortalBackend(t); self.addCleanup(b.close)
        b.start(permission_to_prompt=True, pointer=True, permission_to_share_screen=True)
        b.bind_regions((StreamRegion(42, -100, 20, 100, 80),))
        m, _, c = self.setup_motion(b, request((-99, 21), (-1, 99)))
        c.on_sleep = lambda: setattr(buses[0], 'fail_notify', True)
        with self.assertRaises(MovementFailed) as caught: m.run()
        self.assertEqual(caught.exception.report.returned_indices, (0,))
        self.assertEqual(caught.exception.report.uncertain_index, 1)
        self.assertTrue(buses[0].disconnected)
        m.run()
        calls = [x for x in buses[0].calls if x.member == 'NotifyPointerMotionAbsolute']
        self.assertEqual(len(calls), 2)


if __name__ == '__main__': unittest.main()
