import unittest
import inspect
import sys
from threading import Event, Thread

from spellcursor.desktop_input import (
    Button, Cancellation, Capabilities, Capability, CoordinateSpace, InputBusy,
    InputCancelled, InputSession, Point, RecoveryRequired, UnsupportedInput,
)


class FakeBackend:
    def __init__(self, capabilities=None):
        self.support = capabilities if capabilities is not None else Capabilities(
            frozenset(Capability), frozenset(CoordinateSpace),
            frozenset(('ctrl', 'shift', 'a')), frozenset(Button))
        self.events = []
        self.hook = lambda name, value: None
        self.pressed = set()

    def capabilities(self):
        return self.support

    def emit(self, name, value):
        self.events.append((name, value))
        if name.endswith('_down'):
            self.pressed.add((name.split('_')[0], value))
        elif name.endswith('_up'):
            self.pressed.discard((name.split('_')[0], value))
        self.hook(name, value)

    def move(self, value): self.emit('move', value)
    def button_down(self, value): self.emit('button_down', value)
    def button_up(self, value): self.emit('button_up', value)
    def key_down(self, value): self.emit('key_down', value)
    def key_up(self, value): self.emit('key_up', value)
    def type_text(self, value): self.emit('text', value)
    def activate(self, value): self.emit('activate', value)


class FakeClock:
    def __init__(self):
        self.sleeps = []
        self.hook = lambda: None

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.hook()


class InputTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeBackend()
        self.clock = FakeClock()
        self.session = InputSession(self.backend, clock=self.clock)
        self.point = Point(-10, 20.5, CoordinateSpace.DESKTOP_LOGICAL)

    def fail_on(self, *names, error=RuntimeError):
        def hook(name, value):
            if name in names:
                raise error(name)
        self.backend.hook = hook

    def test_negotiation_denies_before_effects(self):
        backend = FakeBackend(Capabilities())
        with self.assertRaises(UnsupportedInput):
            InputSession(backend, required=(Capability.POINTER,))
        self.assertEqual(backend.events, [])

    def test_supported_requirement(self):
        InputSession(self.backend, required=tuple(Capability))

    def test_invalid_requirement(self):
        with self.assertRaises(TypeError):
            InputSession(self.backend, required=('pointer',))

    def test_no_fallback_for_unsupported_operations(self):
        backend = FakeBackend(Capabilities())
        session = InputSession(backend)
        for operation in (lambda: session.click(self.point),
                          lambda: session.chord(('a',)),
                          lambda: session.text('a'),
                          lambda: session.activate('a')):
            with self.assertRaises(UnsupportedInput): operation()
        self.assertEqual(backend.events, [])

    def test_capabilities_freeze_collections(self):
        operations = {Capability.POINTER}
        caps = Capabilities(operations)
        operations.clear()
        self.assertEqual(caps.operations, frozenset((Capability.POINTER,)))

    def test_invalid_capabilities(self):
        for kwargs in ({'operations': ['pointer']}, {'keys': ['']},
                       {'buttons': ['left']}, {'coordinate_spaces': ['pixels']}):
            with self.assertRaises((TypeError, ValueError)): Capabilities(**kwargs)

    def test_coordinate_validation(self):
        for x, y, space in ((float('nan'), 0, self.point.space),
                            (0, float('inf'), self.point.space),
                            (True, 0, self.point.space), (0, 0, 'logical')):
            with self.assertRaises((TypeError, ValueError)): Point(x, y, space)

    def test_coordinate_space_no_implicit_scaling(self):
        backend = FakeBackend(Capabilities({Capability.POINTER},
            {CoordinateSpace.DESKTOP_PHYSICAL}, buttons={Button.LEFT}))
        with self.assertRaises(UnsupportedInput): InputSession(backend).click(self.point)
        self.assertEqual(backend.events, [])

    def test_click(self):
        self.session.click(self.point)
        self.assertEqual(self.backend.events, [('move', self.point),
            ('button_down', Button.LEFT), ('button_up', Button.LEFT)])
        self.assertFalse(self.backend.pressed)

    def test_click_validates_before_moving(self):
        for kwargs in ({'button': 'left'}, {'hold': -1}, {'hold': float('nan')},
                       {'hold': float('inf')}, {'hold': True}, {'hold': 61},
                       {'cancel': object()}):
            with self.assertRaises((TypeError, ValueError)): self.session.click(self.point, **kwargs)
        self.assertEqual(self.backend.events, [])

    def test_unsupported_button(self):
        backend = FakeBackend(Capabilities({Capability.POINTER}, {self.point.space}))
        with self.assertRaises(UnsupportedInput): InputSession(backend).click(self.point)
        self.assertEqual(backend.events, [])

    def test_chord_reverse_release(self):
        self.session.chord(('ctrl', 'shift', 'a'))
        self.assertEqual(self.backend.events, [('key_down', 'ctrl'),
            ('key_down', 'shift'), ('key_down', 'a'), ('key_up', 'a'),
            ('key_up', 'shift'), ('key_up', 'ctrl')])
        self.assertFalse(self.backend.pressed)

    def test_chord_preflight_all_keys(self):
        for keys in ((), ['ctrl', 'a'], ('ctrl', 'ctrl'), ('ctrl', 'unsupported'), ('ctrl', 1)):
            with self.assertRaises((TypeError, ValueError, UnsupportedInput)):
                self.session.chord(keys)
        self.assertEqual(self.backend.events, [])

    def test_text_is_literal_and_activation_separate(self):
        literal = 'Ctrl+A {ENTER} + % 🐍\n'
        self.session.text(literal)
        self.session.activate('backend:element-123')
        self.assertEqual(self.backend.events, [('text', literal),
            ('activate', 'backend:element-123')])

    def test_text_and_activation_validation(self):
        for operation in (lambda: self.session.text(123),
                          lambda: self.session.activate(''),
                          lambda: self.session.activate(None)):
            with self.assertRaises((TypeError, ValueError)): operation()
        self.assertEqual(self.backend.events, [])

    def test_precancelled_all_operations_are_noops(self):
        token = Cancellation(); token.cancel()
        for operation in (lambda: self.session.click(self.point, cancel=token),
                          lambda: self.session.chord(('a',), cancel=token),
                          lambda: self.session.text('a', cancel=token),
                          lambda: self.session.activate('a', cancel=token)):
            with self.assertRaises(InputCancelled): operation()
        self.assertEqual(self.backend.events, [])

    def test_cancel_after_move_never_presses(self):
        token = Cancellation()
        self.backend.hook = lambda *_: token.cancel()
        with self.assertRaises(InputCancelled): self.session.click(self.point, cancel=token)
        self.assertEqual(self.backend.events, [('move', self.point)])

    def test_cancel_after_down_releases(self):
        token = Cancellation()
        self.backend.hook = lambda name, _: token.cancel() if name == 'button_down' else None
        with self.assertRaises(InputCancelled): self.session.click(self.point, cancel=token)
        self.assertFalse(self.backend.pressed)
        self.assertEqual(self.backend.events[-1], ('button_up', Button.LEFT))

    def test_cancel_mid_chord(self):
        token = Cancellation()
        self.backend.hook = lambda name, _: token.cancel() if name == 'key_down' else None
        with self.assertRaises(InputCancelled): self.session.chord(('ctrl', 'a'), cancel=token)
        self.assertEqual(self.backend.events, [('key_down', 'ctrl'), ('key_up', 'ctrl')])

    def test_cancel_during_wait(self):
        token = Cancellation()
        self.clock.hook = token.cancel
        with self.assertRaises(InputCancelled): self.session.chord(('a',), hold=1, cancel=token)
        self.assertEqual(self.clock.sleeps, [.01])
        self.assertFalse(self.backend.pressed)

    def test_fake_clock_duration(self):
        self.session.click(self.point, hold=.025)
        self.assertAlmostEqual(sum(self.clock.sleeps), .025)
        self.assertTrue(all(0 < seconds <= .01 for seconds in self.clock.sleeps))

    def test_failed_move_never_presses(self):
        self.fail_on('move')
        with self.assertRaises(RuntimeError): self.session.click(self.point)
        self.assertEqual(self.backend.events, [('move', self.point)])

    def test_partially_failed_down_gets_release(self):
        self.fail_on('button_down')
        with self.assertRaisesRegex(RuntimeError, 'button_down'): self.session.click(self.point)
        self.assertFalse(self.backend.pressed)
        self.assertEqual(self.backend.events[-1], ('button_up', Button.LEFT))

    def test_failure_on_second_key_releases_both(self):
        def hook(name, value):
            if (name, value) == ('key_down', 'a'): raise RuntimeError('after injecting')
        self.backend.hook = hook
        with self.assertRaises(RuntimeError): self.session.chord(('ctrl', 'a'))
        self.assertEqual(self.backend.events[-2:], [('key_up', 'a'), ('key_up', 'ctrl')])
        self.assertFalse(self.backend.pressed)

    def test_keyboard_interrupt_still_releases(self):
        self.fail_on('key_down', error=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt): self.session.chord(('ctrl', 'a'))
        self.assertEqual(self.backend.events[-1], ('key_up', 'ctrl'))

    def test_release_failure_attempts_all_and_requires_recovery(self):
        self.fail_on('key_up')
        with self.assertRaises(ExceptionGroup) as caught: self.session.chord(('ctrl', 'a'))
        self.assertEqual(len(caught.exception.exceptions), 2)
        self.assertEqual(self.backend.events[-2:], [('key_up', 'a'), ('key_up', 'ctrl')])
        before = list(self.backend.events)
        with self.assertRaises(RecoveryRequired): self.session.text('blocked')
        self.assertEqual(self.backend.events, before)
        self.backend.hook = lambda *_: None
        self.session.recover()
        self.session.text('recovered')
        self.assertEqual(self.backend.events[-3:], [('key_up', 'a'), ('key_up', 'ctrl'), ('text', 'recovered')])

    def test_primary_and_cleanup_failures_both_survive(self):
        self.fail_on('key_down', 'key_up')
        with self.assertRaises(ExceptionGroup) as caught: self.session.chord(('a',))
        self.assertEqual([str(e) for e in caught.exception.exceptions], ['key_down', 'key_up'])

    def test_repeated_failed_recovery_remains_blocked(self):
        self.fail_on('button_up')
        with self.assertRaises(ExceptionGroup): self.session.click(self.point)
        with self.assertRaises(ExceptionGroup): self.session.recover()
        with self.assertRaises(RecoveryRequired): self.session.text('blocked')

    def test_recovery_retries_only_failed_releases(self):
        def hook(name, value):
            if (name, value) == ('key_up', 'a'): raise RuntimeError('uncertain')
        self.backend.hook = hook
        with self.assertRaises(ExceptionGroup): self.session.chord(('ctrl', 'a'))
        self.backend.hook = lambda *_: None
        before = len(self.backend.events)
        self.session.recover()
        self.assertEqual(self.backend.events[before:], [('key_up', 'a')])

    def test_reentry_rejected_and_outer_cleanup_runs(self):
        self.backend.hook = lambda name, _: self.session.text('nested') if name == 'key_down' else None
        with self.assertRaises(InputBusy): self.session.chord(('a',))
        self.assertFalse(self.backend.pressed)

    def test_recover_while_busy_rejected(self):
        self.backend.hook = lambda name, _: self.session.recover() if name == 'key_down' else None
        with self.assertRaises(InputBusy): self.session.chord(('a',))
        self.assertFalse(self.backend.pressed)

    def test_text_cancellation_after_dispatch_does_not_replay(self):
        token = Cancellation()
        self.backend.hook = lambda *_: token.cancel()
        with self.assertRaises(InputCancelled): self.session.text('already sent', cancel=token)
        self.assertEqual(self.backend.events, [('text', 'already sent')])

    def test_failed_release_before_effect_retains_pressed_state_until_recovery(self):
        original_up = self.backend.button_up
        def fail_before_up(button): raise RuntimeError('transport unavailable')
        self.backend.button_up = fail_before_up
        with self.assertRaises(ExceptionGroup): self.session.click(self.point)
        self.assertEqual(self.backend.pressed, {('button', Button.LEFT)})
        self.backend.button_up = original_up
        self.session.recover()
        self.assertFalse(self.backend.pressed)

    def test_other_thread_rejected_while_operation_active(self):
        entered, finish = Event(), Event()
        errors = []
        def hook(name, value):
            if name == 'key_down':
                entered.set()
                if not finish.wait(2): raise RuntimeError('test timed out')
        self.backend.hook = hook
        def run():
            try: self.session.chord(('a',))
            except BaseException as error: errors.append(error)
        thread = Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(2))
            with self.assertRaises(InputBusy): self.session.text('concurrent')
        finally:
            finish.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertFalse(self.backend.pressed)

    def test_async_interrupt_during_cleanup_requires_explicit_recovery(self):
        # An asynchronous exception can arrive between the backend release and
        # bookkeeping. We deliberately do not promise signal-safe cleanup.
        source, start = inspect.getsourcelines(InputSession._release)
        bookkeeping_line = start + next(i for i, line in enumerate(source)
                                        if 'self._held.remove' in line)
        previous_trace = sys.gettrace()
        def interrupt(frame, event, arg):
            if (event == 'line' and frame.f_code is InputSession._release.__code__
                    and frame.f_lineno == bookkeeping_line):
                sys.settrace(None)
                raise KeyboardInterrupt('asynchronous cleanup interruption')
            return interrupt
        try:
            sys.settrace(interrupt)
            with self.assertRaises(KeyboardInterrupt):
                self.session.chord(('ctrl', 'a'))
        finally:
            sys.settrace(previous_trace)
        self.assertEqual(self.backend.events[-1], ('key_up', 'a'))
        self.assertEqual(self.backend.pressed, {('key', 'ctrl')})
        with self.assertRaises(RecoveryRequired): self.session.text('blocked')
        self.session.recover()
        self.assertEqual(self.backend.events[-2:], [('key_up', 'a'), ('key_up', 'ctrl')])
        self.assertFalse(self.backend.pressed)
        self.session.text('recovered')

    def test_clock_failure_releases(self):
        def fail(): raise RuntimeError('clock failed')
        self.clock.hook = fail
        with self.assertRaises(RuntimeError): self.session.chord(('a',), hold=.01)
        self.assertFalse(self.backend.pressed)


if __name__ == '__main__':
    unittest.main()
