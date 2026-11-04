"""Backend-neutral desktop input contract. No OS backend or implicit fallback.

Callers must supply an authorized, exclusively owned backend. Capabilities are
technical support, not permission. Successful calls do not verify app effects.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
import math
from threading import Event, Lock
import time
from typing import Callable, Protocol


class CoordinateSpace(Enum):
    DESKTOP_LOGICAL = "desktop-logical"
    DESKTOP_PHYSICAL = "desktop-physical"


class Capability(Enum):
    POINTER = "pointer"
    KEY_CHORD = "key-chord"
    LITERAL_TEXT = "literal-text"
    ACCESSIBILITY_ACTIVATE = "accessibility-activate"


class Button(Enum):
    LEFT = "left"
    MIDDLE = "middle"
    RIGHT = "right"


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    space: CoordinateSpace

    def __post_init__(self):
        if not isinstance(self.space, CoordinateSpace):
            raise TypeError("An explicit CoordinateSpace is required")
        for value in (self.x, self.y):
            if isinstance(value, bool) or not isinstance(value, (float, int)):
                raise TypeError("Coordinates must be numbers")
            if not math.isfinite(value):
                raise ValueError("Coordinates must be finite")


@dataclass(frozen=True)
class Capabilities:
    operations: frozenset[Capability] = frozenset()
    coordinate_spaces: frozenset[CoordinateSpace] = frozenset()
    keys: frozenset[str] = frozenset()
    buttons: frozenset[Button] = frozenset()

    def __post_init__(self):
        for name, kind in (("operations", Capability),
                           ("coordinate_spaces", CoordinateSpace),
                           ("keys", str), ("buttons", Button)):
            values = frozenset(getattr(self, name))
            if any(not isinstance(value, kind) for value in values):
                raise TypeError(f"Invalid {name}")
            if name == "keys" and any(not key for key in values):
                raise ValueError("Key identifiers cannot be empty")
            object.__setattr__(self, name, values)


class Backend(Protocol):
    """Release calls must be idempotent, including after a failed down call.

    Key identifiers/layout semantics and accessibility target lifetime belong to
    the adapter. Calls must return promptly for cooperative cancellation to work.
    Text must be literal, never parsed as shortcuts. No clipboard fallback.
    """
    def capabilities(self) -> Capabilities: ...
    def move(self, point: Point) -> None: ...
    def button_down(self, button: Button) -> None: ...
    def button_up(self, button: Button) -> None: ...
    def key_down(self, key: str) -> None: ...
    def key_up(self, key: str) -> None: ...
    def type_text(self, text: str) -> None: ...
    def activate(self, target: str) -> None: ...


class Clock(Protocol):
    def sleep(self, seconds: float) -> None: ...


class UnsupportedInput(RuntimeError):
    pass


class InputCancelled(RuntimeError):
    pass


class TargetUnavailable(RuntimeError):
    """The host could not affirm the action's previously authorized target."""
    pass


class InputBusy(RuntimeError):
    pass


class RecoveryRequired(RuntimeError):
    pass


class Cancellation:
    """One-shot token. Cancellation never suppresses release attempts."""
    def __init__(self):
        self._event = Event()

    def cancel(self) -> None:
        self._event.set()

    def check(self) -> None:
        if self._event.is_set():
            raise InputCancelled("Input cancelled; prior effects are not undone")


class InputSession:
    """Synchronous, non-reentrant session with explicit capability negotiation.

    No public down/up API: each click/chord owns its entire press/release lifetime.
    A backend must not be shared across sessions or used externally concurrently.
    An optional target_guard must promptly return exactly True only while the
    host still verifies the previously authorized target and focus. False/None
    or an exception stops subsequent input, but never suppresses owned releases.
    It is a best-effort observation, not atomic OS target binding or permission.
    Omitting it preserves the low-level API; user-facing input must provide a
    trustworthy guard or use a backend with equivalent target-bound delivery.
    """
    def __init__(self, backend: Backend, *, required=(), clock: Clock = time,
                 target_guard: Callable[[], bool] | None = None):
        if target_guard is not None and not callable(target_guard):
            raise TypeError("target_guard must be callable or None")
        self._target_guard = target_guard
        self._backend = backend
        self.capabilities = backend.capabilities()
        if not isinstance(self.capabilities, Capabilities):
            raise TypeError("Backend must return Capabilities")
        required = frozenset(required)
        if any(not isinstance(item, Capability) for item in required):
            raise TypeError("required must contain Capability values")
        missing = required - self.capabilities.operations
        if missing:
            raise UnsupportedInput(f"Missing capabilities: {sorted(c.value for c in missing)}")
        self._clock = clock
        self._lock = Lock()
        self._held: list[tuple[str, Button | str]] = []

    def _require(self, capability):
        if capability not in self.capabilities.operations:
            raise UnsupportedInput(f"Unsupported operation: {capability.value}")

    @staticmethod
    def _duration(seconds):
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
            raise TypeError("Duration must be numeric seconds")
        if not math.isfinite(seconds) or seconds < 0 or seconds > 60:
            raise ValueError("Duration must be finite and between 0 and 60 seconds")

    @staticmethod
    def _token(cancel):
        if cancel is not None and not isinstance(cancel, Cancellation):
            raise TypeError("cancel must be Cancellation or None")
        return cancel if cancel is not None else Cancellation()

    def _check_target(self, token):
        token.check()
        # A missing/unknown result fails closed; truthy strings are not evidence.
        if self._target_guard is not None and self._target_guard() is not True:
            raise TargetUnavailable("Authorized target/focus is no longer verified")
        token.check()

    def _wait(self, duration, token):
        remaining = duration
        while remaining > 0:
            self._check_target(token)
            step = min(remaining, 0.01)
            self._clock.sleep(step)
            remaining = max(0.0, remaining - step)
        self._check_target(token)

    def _release(self):
        failures = []
        for kind, value in tuple(reversed(self._held)):
            try:
                if kind == "button":
                    self._backend.button_up(value)
                else:
                    self._backend.key_up(value)
            except BaseException as error:
                failures.append(error)
            else:
                self._held.remove((kind, value))
        return failures

    @contextmanager
    def _operation(self, token):
        if not self._lock.acquire(blocking=False):
            raise InputBusy("An input operation is already running")
        try:
            if self._held:
                raise RecoveryRequired("Release failed; call recover() before further input")
            token.check()
            primary = None
            try:
                yield
                token.check()
            except BaseException as error:
                primary = error
            failures = self._release()
            if failures:
                errors = ([primary] if primary is not None else []) + failures
                raise BaseExceptionGroup("Input failed or release remains uncertain", errors)
            if primary is not None:
                raise primary
        finally:
            self._lock.release()

    def recover(self) -> None:
        """Retry only uncertain releases, without honoring cancellation.

        Does not undo text, clicks, movement, activation, or shortcut effects.
        """
        if not self._lock.acquire(blocking=False):
            raise InputBusy("An input operation is already running")
        try:
            failures = self._release()
            if failures:
                raise BaseExceptionGroup("Release remains uncertain", failures)
        finally:
            self._lock.release()

    def click(self, point: Point, *, button=Button.LEFT, hold=0.0,
              cancel: Cancellation | None = None) -> None:
        self._require(Capability.POINTER)
        if not isinstance(point, Point) or not isinstance(button, Button):
            raise TypeError("click requires Point and Button")
        if point.space not in self.capabilities.coordinate_spaces:
            raise UnsupportedInput("Coordinate space not supported; no implicit conversion")
        if button not in self.capabilities.buttons:
            raise UnsupportedInput("Button not supported")
        self._duration(hold)
        token = self._token(cancel)
        with self._operation(token):
            self._check_target(token)
            self._backend.move(point)
            self._check_target(token)
            # Track BEFORE calling down: an adapter can inject then raise.
            self._held.append(("button", button))
            self._backend.button_down(button)
            self._wait(hold, token)

    def chord(self, keys: tuple[str, ...], *, hold=0.0,
              cancel: Cancellation | None = None) -> None:
        self._require(Capability.KEY_CHORD)
        if not isinstance(keys, tuple) or not keys or any(not isinstance(k, str) for k in keys):
            raise TypeError("chord requires a nonempty tuple of key identifiers")
        if len(set(keys)) != len(keys):
            raise ValueError("Chord keys must be distinct")
        if not set(keys) <= self.capabilities.keys:
            raise UnsupportedInput("Chord contains unsupported keys")
        self._duration(hold)
        token = self._token(cancel)
        with self._operation(token):
            for key in keys:
                self._check_target(token)
                self._held.append(("key", key))
                self._backend.key_down(key)
            self._wait(hold, token)

    def text(self, text: str, *, cancel: Cancellation | None = None) -> None:
        self._require(Capability.LITERAL_TEXT)
        if not isinstance(text, str):
            raise TypeError("text requires a string")
        token = self._token(cancel)
        with self._operation(token):
            self._check_target(token)
            self._backend.type_text(text)

    def activate(self, target: str, *, cancel: Cancellation | None = None) -> None:
        self._require(Capability.ACCESSIBILITY_ACTIVATE)
        if not isinstance(target, str) or not target:
            raise ValueError("activate requires a nonempty backend target identifier")
        token = self._token(cancel)
        with self._operation(token):
            self._check_target(token)
            self._backend.activate(target)
