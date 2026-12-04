"""Gravity and damped stochastic drift force-field trajectory planner."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math
import random

from spellcursor.pointer_planner import (
    MAX_SAMPLES,
    MotionRequest,
    Point,
    TimedPoint,
    Trajectory,
)

from .core import _check_finite_float, _check_range, _clamp_to_bounds, _make_stroke_rng


@dataclass(frozen=True, slots=True)
class ForceFieldConfig:
    """Parameters governing a damped-drift + attractive-gravity trajectory field."""

    gravity: float = 9.0
    drift: float = 3.0
    max_step: float = 15.0
    target_radius: float = 12.0
    min_wait_weight: float = 0.5
    max_wait_weight: float = 1.0
    speed_range: tuple[float, float] = (1.5, 3.0)
    seed: int | None = None

    def __post_init__(self) -> None:
        _check_range(self.gravity, 0.5, 30.0, "gravity")
        _check_range(self.drift, 0.0, 20.0, "drift")
        _check_range(self.max_step, 2.0, 80.0, "max_step")
        _check_range(self.target_radius, 1.0, 120.0, "target_radius")
        _check_range(self.min_wait_weight, 0.05, 5.0, "min_wait_weight")
        max_wait = _check_range(self.max_wait_weight, 0.05, 10.0, "max_wait_weight")
        if max_wait < self.min_wait_weight:
            raise ValueError("max_wait_weight must be >= min_wait_weight")
        if not (isinstance(self.speed_range, tuple) and len(self.speed_range) == 2):
            raise ValueError("speed_range must be a 2-tuple of floats")
        low = _check_range(self.speed_range[0], 0.25, 6.0, "speed_range[0]")
        high = _check_range(self.speed_range[1], 0.25, 6.0, "speed_range[1]")
        if high < low:
            raise ValueError("speed_range upper bound must be >= lower bound")
        if self.seed is not None and (isinstance(self.seed, bool) or not isinstance(self.seed, int)):
            raise ValueError("seed must be an integer or None")

    @classmethod
    def balanced(cls, *, seed: int | None = None) -> ForceFieldConfig:
        """Default balanced force-field dynamics."""
        return cls(seed=seed)

    @classmethod
    def crisp(cls, *, seed: int | None = None) -> ForceFieldConfig:
        """Higher gravity and lighter drift for tighter paths."""
        return cls(
            gravity=13.0,
            drift=2.0,
            max_step=18.0,
            target_radius=10.0,
            speed_range=(1.8, 2.8),
            seed=seed,
        )

    @classmethod
    def relaxed(cls, *, seed: int | None = None) -> ForceFieldConfig:
        """Softer gravity and broader drift for looser sweeping arcs."""
        return cls(
            gravity=7.0,
            drift=4.2,
            max_step=12.0,
            target_radius=16.0,
            speed_range=(1.2, 2.4),
            seed=seed,
        )


def _interpolate_path(
    raw_points: list[tuple[float, float]],
    raw_times: list[float],
    request: MotionRequest,
    intervals: int,
) -> Trajectory:
    total_time = raw_times[-1]
    samples = [TimedPoint(0.0, request.start)]
    for i in range(1, intervals):
        u = i / intervals
        target_t = u * total_time
        idx = bisect_right(raw_times, target_t)
        if idx <= 0:
            px, py = raw_points[0]
        elif idx >= len(raw_times):
            px, py = raw_points[-1]
        else:
            t0 = raw_times[idx - 1]
            t1 = raw_times[idx]
            span = t1 - t0
            frac = (target_t - t0) / span if span > 1e-12 else 0.0
            x0, y0 = raw_points[idx - 1]
            x1, y1 = raw_points[idx]
            px = x0 + (x1 - x0) * frac
            py = y0 + (y1 - y0) * frac
        samples.append(TimedPoint(request.duration_s * u, _clamp_to_bounds(px, py, request.bounds)))
    samples.append(TimedPoint(request.duration_s, request.end))
    return Trajectory(request, tuple(samples))


class ForceFieldPlanner:
    """Particle-dynamics trajectory planner using directional gravity and damped drift."""

    def __init__(self, config: ForceFieldConfig | None = None) -> None:
        if config is None:
            config = ForceFieldConfig.balanced()
        elif not isinstance(config, ForceFieldConfig):
            raise ValueError("config must be ForceFieldConfig")
        self.config = config
        self._rng = random.Random() if config.seed is None else random.Random(config.seed)

    def _stroke_rng(self, request: MotionRequest) -> random.Random:
        return _make_stroke_rng(
            self.config.seed,
            self._rng,
            request.start.x,
            request.start.y,
            request.end.x,
            request.end.y,
            request.duration_s,
            request.sample_interval_s,
        )

    def plan(self, request: MotionRequest) -> Trajectory:
        if not isinstance(request, MotionRequest):
            raise ValueError("request must be MotionRequest")

        intervals = min(
            MAX_SAMPLES - 1,
            max(1, math.ceil(request.duration_s / request.sample_interval_s)),
        )
        dx_total = request.end.x - request.start.x
        dy_total = request.end.y - request.start.y
        total_dist = math.hypot(dx_total, dy_total)

        if total_dist == 0.0 or intervals == 1:
            samples = [TimedPoint(0.0, request.start)]
            for i in range(1, intervals):
                u = i / intervals
                samples.append(TimedPoint(request.duration_s * u, request.start))
            samples.append(TimedPoint(request.duration_s, request.end))
            return Trajectory(request, tuple(samples))

        rng = self._stroke_rng(request)
        speed = rng.uniform(self.config.speed_range[0], self.config.speed_range[1])
        step_cap = self.config.max_step * (speed / 2.0)
        target_area = self.config.target_radius * (speed / 2.0)
        gravity = self.config.gravity
        drift = self.config.drift
        min_wait = self.config.min_wait_weight / max(speed, 0.25)
        max_wait = self.config.max_wait_weight / max(speed, 0.25)

        sqrt3 = math.sqrt(3.0)
        sqrt5 = math.sqrt(5.0)

        x = request.start.x
        y = request.start.y
        xe = request.end.x
        ye = request.end.y
        vx = 0.0
        vy = 0.0
        drift_x = 0.0
        drift_y = 0.0
        elapsed_w = 0.0

        raw_points: list[tuple[float, float]] = [(x, y)]
        raw_times: list[float] = [0.0]

        max_iters = 4000
        for _ in range(max_iters):
            dist = math.hypot(xe - x, ye - y)
            if dist < 1.0:
                break
            local_drift = min(drift, dist)
            if dist >= target_area:
                drift_x = drift_x / sqrt3 + (2.0 * rng.random() - 1.0) * local_drift / sqrt5
                drift_y = drift_y / sqrt3 + (2.0 * rng.random() - 1.0) * local_drift / sqrt5
            else:
                drift_x /= sqrt3
                drift_y /= sqrt3
                if step_cap < 3.0:
                    step_cap = rng.random() * 3.0 + 3.0
                else:
                    step_cap /= sqrt5

            vx += drift_x + gravity * (xe - x) / dist
            vy += drift_y + gravity * (ye - y) / dist
            vmag = math.hypot(vx, vy)
            if vmag > step_cap:
                capped = step_cap * (0.5 + 0.5 * rng.random())
                vx = (vx / vmag) * capped
                vy = (vy / vmag) * capped

            prev_x, prev_y = x, y
            x += vx
            y += vy
            step = math.hypot(x - prev_x, y - prev_y)
            wait_w = min_wait + (max_wait - min_wait) * min(1.0, step / max(step_cap, 1e-6))
            elapsed_w += max(wait_w, 1e-4)
            raw_points.append((x, y))
            raw_times.append(elapsed_w)

        if math.hypot(xe - raw_points[-1][0], ye - raw_points[-1][1]) > 1e-9:
            rem = math.hypot(xe - raw_points[-1][0], ye - raw_points[-1][1])
            elapsed_w += max(min_wait, min_wait + (max_wait - min_wait) * min(1.0, rem / max(step_cap, 1e-6)))
            raw_points.append((xe, ye))
            raw_times.append(elapsed_w)

        return _interpolate_path(raw_points, raw_times, request, intervals)
