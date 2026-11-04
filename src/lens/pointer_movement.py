"""One-shot timed pointer delivery. Construction never prompts or injects.

Exclusively own the backend for this object's lifetime; do not share it with an
InputSession. Cancellation is serialized against each synchronous backend call.
"""
from bisect import bisect_right
from dataclasses import dataclass
from enum import Enum
import math
from threading import Lock, RLock
import time

from .desktop_input import (Backend, Capabilities, Capability, CoordinateSpace,
                            InputBusy, Point, UnsupportedInput)
from .pointer_planner import (MotionRequest, MotionSession, ReferencePlanner,
                              Trajectory, TrajectoryPlanner)


class MovementState(str, Enum):
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    USER_TAKEOVER = "user_takeover"
    FAILED = "failed"


@dataclass(frozen=True)
class MovementReport:
    state: MovementState
    returned_indices: tuple[int, ...]
    failed_index: int | None
    uncertain_index: int | None
    failure_phase: str | None


class MovementFailed(RuntimeError):
    """The original exception is __cause__; no input is automatically retried."""
    def __init__(self, report):
        self.report = report
        super().__init__(f"Pointer movement failed during {report.failure_phase}; "
                         f"sample={report.failed_index}, uncertain={report.uncertain_index}")


class PointerMovement:
    """Prepare, then run once on the backend's owner thread.

Clock supplies monotonic() and sleep(seconds). Backend calls must be bounded.
cancel()/user_takeover() may be called by another thread: they wait for an
in-flight call, then prevent all later calls. They cannot undo that call.
Reentrant stop on the owner thread is supported. Cross-thread backend callbacks
must not synchronously wait for a stop call (that would deadlock).
"""
    def __init__(self, backend: Backend, request: MotionRequest, *,
                 space: CoordinateSpace, planner: TrajectoryPlanner | None = None,
                 clock=time):
        if not isinstance(space, CoordinateSpace):
            raise TypeError("An explicit CoordinateSpace is required")
        if not isinstance(request, MotionRequest):
            raise TypeError("request must be MotionRequest")
        trajectory = (planner if planner is not None else ReferencePlanner()).plan(request)
        if not isinstance(trajectory, Trajectory) or trajectory.request != request:
            raise ValueError("Planner must return the requested trajectory")
        # Revalidate alternative planner output before any backend call.
        self.trajectory = Trajectory(request, trajectory.samples)
        self._points = tuple(Point(s.position.x, s.position.y, space)
                             for s in self.trajectory.samples)
        self._backend, self._clock, self._space = backend, clock, space
        self._gate, self._runner = RLock(), Lock()
        self._state = MovementState.READY
        self._returned = []
        self._failed = self._uncertain = self._phase = None
        self._cursor = MotionSession(self.trajectory)
        self._capabilities()
        # PortalBackend exposes read-only mapping validation. Generic backends
        # rely on the caller's verified, gap-free bounds in the chosen space.
        validate = getattr(backend, "validate_move", None)
        if validate is not None:
            for point in self._points:
                validate(point)

    def _capabilities(self):
        caps = self._backend.capabilities()
        if not isinstance(caps, Capabilities):
            raise TypeError("Backend must return Capabilities")
        if Capability.POINTER not in caps.operations or self._space not in caps.coordinate_spaces:
            raise UnsupportedInput("Pointer/coordinate space unavailable; no conversion or fallback")

    @property
    def report(self):
        with self._gate:
            return MovementReport(self._state, tuple(self._returned), self._failed,
                                  self._uncertain, self._phase)

    def _stop(self, state):
        with self._gate:
            if self._state in (MovementState.READY, MovementState.RUNNING):
                self._state = state
                if state == MovementState.USER_TAKEOVER:
                    self._cursor.user_takeover()
                else:
                    self._cursor.cancel()

    def cancel(self):
        self._stop(MovementState.CANCELLED)

    def user_takeover(self):
        """Host supplies a trusted physical-input/takeover signal; no detector here."""
        self._stop(MovementState.USER_TAKEOVER)

    @staticmethod
    def _now(clock):
        value = clock.monotonic()
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Clock must return finite monotonic seconds")
        return value

    def run(self) -> MovementReport:
        if not self._runner.acquire(blocking=False):
            raise InputBusy("Movement already running")
        phase, index, uncertain = "clock", None, None
        try:
            with self._gate:
                if self._state != MovementState.READY:
                    return self.report
                self._state = MovementState.RUNNING
            start = previous = self._now(self._clock)
            times = tuple(s.at_s for s in self.trajectory.samples)
            while True:
                with self._gate:
                    if self._state != MovementState.RUNNING:
                        return self.report
                    phase, index, uncertain = "clock", None, None
                    now = self._now(self._clock)
                    if self._state != MovementState.RUNNING:
                        return self.report
                    if now < previous:
                        raise ValueError("Clock moved backwards")
                    previous = now
                    elapsed = now - start
                    sample = self._cursor.poll(elapsed)
                    if sample is not None:
                        index = bisect_right(times, elapsed) - 1
                        phase = "capabilities"
                        self._capabilities()
                        # A trusted backend callback can reentrantly stop us
                        # while the RLock is held. Never deliver after it returns.
                        if self._state != MovementState.RUNNING:
                            return self.report
                        phase, uncertain = "move", index
                        self._backend.move(self._points[index])
                        self._returned.append(index)
                        uncertain = None
                        if self._state != MovementState.RUNNING:
                            return self.report
                        if index == len(times) - 1:
                            self._state = MovementState.COMPLETED
                            return self.report
                    next_index = bisect_right(times, elapsed)
                    delay = min(0.01, max(0.000001, times[next_index] - elapsed))
                phase, index = "clock", None
                self._clock.sleep(delay)
        except BaseException as error:
            with self._gate:
                self._state = MovementState.FAILED
                self._failed, self._uncertain, self._phase = index, uncertain, phase
                report = self.report
            if not isinstance(error, Exception):
                raise
            raise MovementFailed(report) from error
        finally:
            self._runner.release()
