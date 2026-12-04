"""Adaptive multi-control Bézier spline planner with Gaussian velocity pacing."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math
import random

from spellcursor.pointer_planner import (
    MAX_DURATION_S,
    MAX_SAMPLES,
    MIN_DURATION_S,
    MotionRequest,
    TimedPoint,
    Trajectory,
)

from .core import _check_finite_float, _check_range, _clamp_to_bounds, _make_stroke_rng


@dataclass(frozen=True, slots=True)
class SplineConfig:
    """Configuration for adaptive Bézier control spacing, variance, and Gaussian pacing."""

    control_spacing: float = 50.0
    control_variance: float = 90.0
    gaussian_sigma: float = 0.22
    fitts_a_s: float = 0.0
    fitts_b_s: float = 0.105
    max_controls: int = 10
    seed: int | None = None

    def __post_init__(self) -> None:
        _check_range(self.control_spacing, 10.0, 400.0, "control_spacing")
        _check_range(self.control_variance, 0.0, 300.0, "control_variance")
        _check_range(self.gaussian_sigma, 0.08, 0.60, "gaussian_sigma")
        _check_range(self.fitts_a_s, 0.0, 2.0, "fitts_a_s")
        _check_range(self.fitts_b_s, 0.0, 2.0, "fitts_b_s")
        if isinstance(self.max_controls, bool) or not isinstance(self.max_controls, int):
            raise ValueError("max_controls must be an integer")
        if not 2 <= self.max_controls <= 16:
            raise ValueError("max_controls must be between 2 and 16")
        if self.seed is not None and (isinstance(self.seed, bool) or not isinstance(self.seed, int)):
            raise ValueError("seed must be an integer or None")

    @classmethod
    def balanced(cls, *, seed: int | None = None) -> SplineConfig:
        """Default balanced spline curvature and Gaussian velocity profile."""
        return cls(seed=seed)

    @classmethod
    def crisp(cls, *, seed: int | None = None) -> SplineConfig:
        """Tighter control variance with brisk acceleration."""
        return cls(
            control_spacing=65.0,
            control_variance=45.0,
            gaussian_sigma=0.20,
            fitts_b_s=0.085,
            seed=seed,
        )

    @classmethod
    def relaxed(cls, *, seed: int | None = None) -> SplineConfig:
        """Wider control variance with gentler velocity bell curve."""
        return cls(
            control_spacing=45.0,
            control_variance=120.0,
            gaussian_sigma=0.26,
            fitts_a_s=0.03,
            fitts_b_s=0.125,
            seed=seed,
        )

    def estimate_duration_s(self, distance: float, target_size: float = 16.0) -> float:
        """Estimate smooth travel duration from distance and target extent."""
        dist = _check_finite_float(distance, "distance")
        if dist < 0.0:
            raise ValueError("distance must be nonnegative")
        size = _check_finite_float(target_size, "target_size")
        if size <= 0.0:
            raise ValueError("target_size must be positive")
        raw = self.fitts_a_s + self.fitts_b_s * math.log2(1.0 + dist / size)
        return min(MAX_DURATION_S, max(MIN_DURATION_S, raw))


def _de_casteljau(controls: list[tuple[float, float]], t: float) -> tuple[float, float]:
    """Numerically stable Bézier curve evaluation at parameter ``t in [0, 1]``."""
    pts = list(controls)
    one_minus_t = 1.0 - t
    n = len(pts)
    for r in range(1, n):
        for i in range(n - r):
            x = one_minus_t * pts[i][0] + t * pts[i + 1][0]
            y = one_minus_t * pts[i][1] + t * pts[i + 1][1]
            pts[i] = (x, y)
    return pts[0]


def _gaussian_cumulative_table(steps: int, sigma: float) -> list[float]:
    """Return normalized cumulative progress fractions shaped by a Gaussian velocity bell."""
    if steps <= 1:
        return [1.0]
    weights: list[float] = []
    for i in range(steps):
        u = (i + 0.5) / steps
        z = (u - 0.5) / sigma
        weights.append(math.exp(-0.5 * z * z))
    total = sum(weights)
    cumulative: list[float] = []
    acc = 0.0
    for w in weights:
        acc += w / total
        cumulative.append(min(1.0, acc))
    cumulative[-1] = 1.0
    return cumulative


class SplineMotionPlanner:
    """Adaptive multi-control Bézier spline planner with Gaussian arc-length pacing."""

    def __init__(self, config: SplineConfig | None = None) -> None:
        if config is None:
            config = SplineConfig.balanced()
        elif not isinstance(config, SplineConfig):
            raise ValueError("config must be SplineConfig")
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

    def _build_controls(self, request: MotionRequest, dist: float, rng: random.Random) -> list[tuple[float, float]]:
        sx, sy = request.start.x, request.start.y
        ex, ey = request.end.x, request.end.y
        angle = math.atan2(ey - sy, ex - sx)
        cos_a = math.cos(angle)
        sin_a = math.sin(angle)

        spacing = self.config.control_spacing
        variance = min(self.config.control_variance, dist * 0.48)
        ctrl_count = math.floor(dist / spacing)
        if ctrl_count * spacing == dist and ctrl_count > 0:
            ctrl_count -= 1

        if ctrl_count <= 1:
            ctrl_count = 2
            spacing = dist / 3.0
            variance = min(self.config.control_variance, dist * 0.45)
        elif ctrl_count > self.config.max_controls:
            ctrl_count = self.config.max_controls
            spacing = dist / (ctrl_count + 1)

        controls: list[tuple[float, float]] = [(sx, sy)]
        for i in range(1, ctrl_count + 1):
            radius = spacing * i
            base_x = sx + radius * cos_a
            base_y = sy + radius * sin_a
            percent = 1.0 - (i - 1) / ctrl_count
            if percent > 0.5:
                percent -= 0.5
            percent += 0.25
            local_var = variance * percent
            cx = base_x + local_var * (2.0 * rng.random() - 1.0)
            cy = base_y + local_var * (2.0 * rng.random() - 1.0)
            controls.append((cx, cy))
        controls.append((ex, ey))
        return controls

    def plan(self, request: MotionRequest) -> Trajectory:
        if not isinstance(request, MotionRequest):
            raise ValueError("request must be MotionRequest")

        intervals = min(
            MAX_SAMPLES - 1,
            max(1, math.ceil(request.duration_s / request.sample_interval_s)),
        )
        dist = math.hypot(request.end.x - request.start.x, request.end.y - request.start.y)
        if dist == 0.0 or intervals == 1:
            samples = [TimedPoint(0.0, request.start)]
            for i in range(1, intervals):
                u = i / intervals
                samples.append(TimedPoint(request.duration_s * u, request.start))
            samples.append(TimedPoint(request.duration_s, request.end))
            return Trajectory(request, tuple(samples))

        rng = self._stroke_rng(request)
        controls = self._build_controls(request, dist, rng)

        # Build dense arc-length lookup table along the Bézier curve.
        dense_steps = 200
        curve_pts: list[tuple[float, float]] = [_de_casteljau(controls, k / dense_steps) for k in range(dense_steps + 1)]
        arc_lengths: list[float] = [0.0]
        acc = 0.0
        for k in range(1, len(curve_pts)):
            acc += math.hypot(curve_pts[k][0] - curve_pts[k - 1][0], curve_pts[k][1] - curve_pts[k - 1][1])
            arc_lengths.append(acc)

        total_arc = arc_lengths[-1]
        gaussian_fracs = _gaussian_cumulative_table(intervals, self.config.gaussian_sigma)

        samples = [TimedPoint(0.0, request.start)]
        for i in range(1, intervals):
            u = i / intervals
            frac = gaussian_fracs[i - 1]
            if total_arc <= 1e-12:
                px, py = request.start.x, request.start.y
            else:
                target_arc = frac * total_arc
                idx = bisect_right(arc_lengths, target_arc)
                if idx <= 0:
                    px, py = curve_pts[0]
                elif idx >= len(arc_lengths):
                    px, py = curve_pts[-1]
                else:
                    s0 = arc_lengths[idx - 1]
                    s1 = arc_lengths[idx]
                    seg = s1 - s0
                    alpha = (target_arc - s0) / seg if seg > 1e-12 else 0.0
                    x0, y0 = curve_pts[idx - 1]
                    x1, y1 = curve_pts[idx]
                    px = x0 + (x1 - x0) * alpha
                    py = y0 + (y1 - y0) * alpha
            samples.append(TimedPoint(request.duration_s * u, _clamp_to_bounds(px, py, request.bounds)))

        samples.append(TimedPoint(request.duration_s, request.end))
        return Trajectory(request, tuple(samples))
