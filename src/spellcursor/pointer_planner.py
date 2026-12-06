# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Pure, deterministic trajectory planning; no device access or input injection."""
try:
    from spellcursor_sdk.trajectory import (  # type: ignore[import-not-found]
        MAX_COORDINATE,
        MAX_DURATION_S,
        MAX_SAMPLES,
        MIN_DURATION_S,
        MotionRequest,
        MotionSession,
        MotionState,
        Point,
        ReferencePlanner,
        ScreenBounds,
        TimedPoint,
        Trajectory,
        TrajectoryPlanner,
    )
except ImportError:
    from bisect import bisect_right
    from dataclasses import dataclass
    from enum import Enum
    import math
    from typing import Protocol

    MAX_DURATION_S = 10.0
    MIN_DURATION_S = 0.001
    MAX_SAMPLES = 10001
    MAX_COORDINATE = 1_000_000

    def _finite(value: float, name: str) -> None:
        if type(value) not in (int, float):
            raise ValueError(f"{name} must be a finite number")
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError(f"{name} must be a finite number")

    @dataclass(frozen=True)
    class Point:
        x: float
        y: float

        def __post_init__(self) -> None:
            for name, value in (("x", self.x), ("y", self.y)):
                _finite(value, name)
                if abs(value) > MAX_COORDINATE:
                    raise ValueError("coordinate exceeds supported range")

    @dataclass(frozen=True)
    class ScreenBounds:
        """Inclusive rectangle in one caller-defined coordinate space, without gaps."""
        left: float
        top: float
        right: float
        bottom: float

        def __post_init__(self) -> None:
            Point(self.left, self.top)
            Point(self.right, self.bottom)
            if self.left > self.right or self.top > self.bottom:
                raise ValueError("screen bounds are inverted")

        def contains(self, point: Point) -> bool:
            return (self.left <= point.x <= self.right
                    and self.top <= point.y <= self.bottom)

    @dataclass(frozen=True)
    class MotionRequest:
        start: Point
        end: Point
        bounds: ScreenBounds
        duration_s: float = 0.4
        sample_interval_s: float = 1 / 120

        def __post_init__(self) -> None:
            if not isinstance(self.bounds, ScreenBounds):
                raise ValueError("bounds must be ScreenBounds")
            for point in (self.start, self.end):
                if not isinstance(point, Point) or not self.bounds.contains(point):
                    raise ValueError("start and end must lie inside screen bounds")
            _finite(self.duration_s, "duration")
            _finite(self.sample_interval_s, "sample interval")
            if not MIN_DURATION_S <= self.duration_s <= MAX_DURATION_S:
                raise ValueError("duration must be between 0.001 and 10 seconds")
            if not 0.001 <= self.sample_interval_s <= 1:
                raise ValueError("sample interval must be between 0.001 and 1 second")

    @dataclass(frozen=True)
    class TimedPoint:
        at_s: float
        position: Point

    @dataclass(frozen=True)
    class Trajectory:
        """Validated immutable output, including for alternative planners."""
        request: MotionRequest
        samples: tuple[TimedPoint, ...]

        def __post_init__(self) -> None:
            if not isinstance(self.request, MotionRequest):
                raise ValueError("request must be MotionRequest")
            if type(self.samples) is not tuple or not 2 <= len(self.samples) <= MAX_SAMPLES:
                raise ValueError("samples must be a tuple of 2 to 10001 timed points")
            previous = -1.0
            for sample in self.samples:
                if not isinstance(sample, TimedPoint) or not isinstance(sample.position, Point):
                    raise ValueError("invalid timed point")
                _finite(sample.at_s, "sample time")
                if not 0 <= sample.at_s <= self.request.duration_s or sample.at_s <= previous:
                    raise ValueError("sample times must strictly increase within duration")
                if not self.request.bounds.contains(sample.position):
                    raise ValueError("sample outside screen bounds")
                previous = sample.at_s
            if self.samples[0] != TimedPoint(0.0, self.request.start):
                raise ValueError("trajectory must start exactly at requested start")
            if self.samples[-1] != TimedPoint(self.request.duration_s, self.request.end):
                raise ValueError("trajectory must finish exactly at requested endpoint and time")

    class TrajectoryPlanner(Protocol):
        """Future learned planners return the same validated trajectory contract."""
        def plan(self, request: MotionRequest) -> Trajectory: ...

    class ReferencePlanner:
        """Straight-line quintic easing, not a learned model or human simulation."""
        def plan(self, request: MotionRequest) -> Trajectory:
            if not isinstance(request, MotionRequest):
                raise ValueError("request must be MotionRequest")
            intervals = math.ceil(request.duration_s / request.sample_interval_s)
            samples = [TimedPoint(0.0, request.start)]
            for i in range(1, intervals):
                u = i / intervals
                # Zero first and second derivative at both endpoints. Clamp only the
                # easing scalar to absorb floating-point noise, never invalid input.
                blend = min(1.0, max(0.0, u ** 3 * (10 + u * (-15 + 6 * u))))
                x = request.start.x + (request.end.x - request.start.x) * blend
                y = request.start.y + (request.end.y - request.start.y) * blend
                x = min(request.bounds.right, max(request.bounds.left, x))
                y = min(request.bounds.bottom, max(request.bounds.top, y))
                samples.append(TimedPoint(request.duration_s * u, Point(x, y)))
            samples.append(TimedPoint(request.duration_s, request.end))
            return Trajectory(request, tuple(samples))

    class MotionState(str, Enum):
        READY = "ready"
        RUNNING = "running"
        COMPLETED = "completed"
        CANCELLED = "cancelled"
        USER_TAKEOVER = "user_takeover"

    class MotionSession:
        """Cooperative, single-owner preview cursor. Does not sleep or send input.

        Poll with monotonic elapsed seconds. Stop signals must be serialized with
        polling by the owning event loop. Returned points are data, not queued input.
        """
        def __init__(self, trajectory: Trajectory):
            if not isinstance(trajectory, Trajectory):
                raise ValueError("trajectory must be Trajectory")
            self._trajectory = trajectory
            self._times = tuple(sample.at_s for sample in trajectory.samples)
            self._state = MotionState.READY
            self._last_index = -1
            self._last_elapsed = 0.0

        @property
        def state(self) -> MotionState:
            return self._state

        def cancel(self) -> None:
            self._stop(MotionState.CANCELLED)

        def user_takeover(self) -> None:
            self._stop(MotionState.USER_TAKEOVER)

        def _stop(self, state: MotionState) -> None:
            if self._state in (MotionState.READY, MotionState.RUNNING):
                self._state = state

        def poll(self, elapsed_s: float) -> TimedPoint | None:
            """Return latest due sample once, dropping stale samples after delays.

            Completed/cancelled/taken-over sessions never emit again. A terminal
            endpoint is emitted only on normal completion, never after a stop.
            """
            if self._state not in (MotionState.READY, MotionState.RUNNING):
                return None
            _finite(elapsed_s, "elapsed time")
            if elapsed_s < self._last_elapsed:
                raise ValueError("elapsed time must be nonnegative and monotonic")
            self._last_elapsed = elapsed_s
            self._state = MotionState.RUNNING
            index = bisect_right(self._times, elapsed_s) - 1
            if index <= self._last_index:
                return None
            self._last_index = index
            if index == len(self._times) - 1:
                self._state = MotionState.COMPLETED
            return self._trajectory.samples[index]
