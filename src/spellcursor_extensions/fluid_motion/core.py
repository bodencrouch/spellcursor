"""Core fluid trajectory synthesis and region-aware motion controller."""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Protocol

from spellcursor.pointer_planner import (
    MAX_COORDINATE,
    MAX_DURATION_S,
    MAX_SAMPLES,
    MIN_DURATION_S,
    MotionRequest,
    Point,
    ScreenBounds,
    TimedPoint,
    Trajectory,
)


class _PlannerLike(Protocol):
    def plan(self, request: MotionRequest) -> Trajectory: ...


def _check_finite_float(value: float, name: str) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def _check_range(value: float, low: float, high: float, name: str) -> float:
    numeric = _check_finite_float(value, name)
    if not low <= numeric <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return numeric


def _quintic_ease(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u ** 3 * (10.0 + u * (-15.0 + 6.0 * u))


def _clamp_to_bounds(x: float, y: float, bounds: ScreenBounds) -> Point:
    x = min(MAX_COORDINATE, max(-MAX_COORDINATE, x))
    y = min(MAX_COORDINATE, max(-MAX_COORDINATE, y))
    return Point(
        min(bounds.right, max(bounds.left, x)),
        min(bounds.bottom, max(bounds.top, y)),
    )


def _make_stroke_rng(seed: int | None, fallback_rng: random.Random, *parts: object) -> random.Random:
    if seed is None:
        return fallback_rng
    return random.Random(":".join(repr(p) for p in (seed, *parts)))


@dataclass(frozen=True, slots=True)
class MotionProfile:
    """Tuning parameters for fluid trajectory synthesis.

    All parameters are strictly bounded so generated trajectories remain smooth
    and predictable across scales. Supply an integer ``seed`` for repeatable
    output across identical requests, or leave ``None`` for fresh per-stroke
    variation.
    """

    curvature: float = 0.08
    anisotropy: float = 0.25
    overshoot_ratio: float = 0.04
    corrective_phase: float = 0.22
    micro_variation: float = 0.008
    asymmetry: float = 0.90
    fitts_a_s: float = 0.08
    fitts_b_s: float = 0.11
    seed: int | None = None

    def __post_init__(self) -> None:
        _check_range(self.curvature, 0.0, 0.35, "curvature")
        _check_range(self.anisotropy, 0.0, 1.0, "anisotropy")
        _check_range(self.overshoot_ratio, 0.0, 0.15, "overshoot_ratio")
        _check_range(self.corrective_phase, 0.0, 0.45, "corrective_phase")
        _check_range(self.micro_variation, 0.0, 0.05, "micro_variation")
        _check_range(self.asymmetry, 0.65, 1.15, "asymmetry")
        _check_range(self.fitts_a_s, 0.0, 2.0, "fitts_a_s")
        _check_range(self.fitts_b_s, 0.0, 2.0, "fitts_b_s")
        if self.seed is not None and (isinstance(self.seed, bool) or not isinstance(self.seed, int)):
            raise ValueError("seed must be an integer or None")

    @classmethod
    def balanced(cls, *, seed: int | None = None) -> MotionProfile:
        """Default balanced profile with gentle curvature and settling."""
        return cls(seed=seed)

    @classmethod
    def crisp(cls, *, seed: int | None = None) -> MotionProfile:
        """Compact, direct profile with subtle arc and fast settling."""
        return cls(
            curvature=0.045,
            anisotropy=0.18,
            overshoot_ratio=0.02,
            corrective_phase=0.16,
            micro_variation=0.004,
            asymmetry=0.92,
            fitts_a_s=0.06,
            fitts_b_s=0.09,
            seed=seed,
        )

    @classmethod
    def relaxed(cls, *, seed: int | None = None) -> MotionProfile:
        """Broader, sweeping profile with softer deceleration."""
        return cls(
            curvature=0.12,
            anisotropy=0.35,
            overshoot_ratio=0.055,
            corrective_phase=0.26,
            micro_variation=0.012,
            asymmetry=0.86,
            fitts_a_s=0.11,
            fitts_b_s=0.14,
            seed=seed,
        )

    def estimate_duration_s(self, distance: float, target_width: float = 32.0) -> float:
        """Estimate a smooth motion duration from travel distance and target width."""
        dist = _check_finite_float(distance, "distance")
        if dist < 0.0:
            raise ValueError("distance must be nonnegative")
        width = _check_finite_float(target_width, "target_width")
        if width <= 0.0:
            raise ValueError("target_width must be positive")
        raw = self.fitts_a_s + self.fitts_b_s * math.log2(1.0 + dist / width)
        return min(MAX_DURATION_S, max(MIN_DURATION_S, raw))


@dataclass(frozen=True, slots=True)
class TargetRegion:
    """Inclusive rectangular target area for endpoint sampling and duration scaling."""

    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self) -> None:
        Point(self.left, self.top)
        Point(self.right, self.bottom)
        if self.left > self.right or self.top > self.bottom:
            raise ValueError("target region bounds are inverted")

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def center(self) -> Point:
        return Point((self.left + self.right) * 0.5, (self.top + self.bottom) * 0.5)

    def contains(self, point: Point) -> bool:
        return (
            self.left <= point.x <= self.right
            and self.top <= point.y <= self.bottom
        )

    def effective_width(self, start: Point) -> float:
        """Projected target extent along the approach vector from ``start``."""
        if not isinstance(start, Point):
            raise ValueError("start must be Point")
        center = self.center
        dx = center.x - start.x
        dy = center.y - start.y
        dist = math.hypot(dx, dy)
        if dist <= 1e-9:
            return max(
                1.0,
                min(self.width, self.height)
                if (self.width > 0 and self.height > 0)
                else max(self.width, self.height),
            )
        ux = abs(dx / dist)
        uy = abs(dy / dist)
        if ux < 1e-9:
            span = self.height
        elif uy < 1e-9:
            span = self.width
        else:
            span = min(self.width / ux, self.height / uy)
        return max(1.0, span)

    def sample_point(
        self,
        start: Point,
        *,
        approach_bias: float = 0.25,
        rng: random.Random | None = None,
    ) -> Point:
        """Sample a landing point inside the region, softly biased toward the near edge."""
        if not isinstance(start, Point):
            raise ValueError("start must be Point")
        bias = _check_range(approach_bias, 0.0, 0.5, "approach_bias")
        generator = rng if rng is not None else random.Random()

        center = self.center
        dx = center.x - start.x
        dy = center.y - start.y
        dist = math.hypot(dx, dy)
        tx = (dx / dist) if dist > 1e-9 else 0.0
        ty = (dy / dist) if dist > 1e-9 else 0.0

        mean_x = center.x - tx * (self.width * 0.5 * bias)
        mean_y = center.y - ty * (self.height * 0.5 * bias)

        std_x = max(1e-6, self.width * 0.22)
        std_y = max(1e-6, self.height * 0.22)
        x = center.x if self.width == 0.0 else generator.gauss(mean_x, std_x)
        y = center.y if self.height == 0.0 else generator.gauss(mean_y, std_y)
        x = min(self.right, max(self.left, x))
        y = min(self.bottom, max(self.top, y))
        return Point(x, y)


class FluidMotionPlanner:
    """Synthesizes smooth, curved trajectories with continuous acceleration and settling."""

    def __init__(self, profile: MotionProfile | None = None) -> None:
        if profile is None:
            profile = MotionProfile.balanced()
        elif not isinstance(profile, MotionProfile):
            raise ValueError("profile must be MotionProfile")
        self.profile = profile
        self._rng = random.Random() if profile.seed is None else random.Random(profile.seed)

    def _stroke_rng(self, request: MotionRequest) -> random.Random:
        return _make_stroke_rng(
            self.profile.seed,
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
        dx = request.end.x - request.start.x
        dy = request.end.y - request.start.y
        dist = math.hypot(dx, dy)

        if dist == 0.0 or intervals == 1:
            samples = [TimedPoint(0.0, request.start)]
            for i in range(1, intervals):
                u = i / intervals
                samples.append(TimedPoint(request.duration_s * u, request.start))
            samples.append(TimedPoint(request.duration_s, request.end))
            return Trajectory(request, tuple(samples))

        rng = self._stroke_rng(request)
        tx = dx / dist
        ty = dy / dist
        nx = -ty
        ny = tx
        theta = math.atan2(dy, dx)

        aniso_bias = self.profile.anisotropy * math.sin(2.0 * theta + 0.5)
        raw_arc = rng.gauss(aniso_bias * 0.65, 0.55)
        arc_dir = 1.0 if raw_arc >= 0.0 else -1.0
        arc_scale = self.profile.curvature * dist * (0.45 + 0.55 * min(1.8, abs(raw_arc)))
        arc_amp = arc_dir * min(arc_scale, max(24.0, dist * self.profile.curvature * 1.4))

        use_overshoot = dist > 24.0 and self.profile.overshoot_ratio > 0.0 and self.profile.corrective_phase > 0.0
        if use_overshoot:
            over_long = dist * self.profile.overshoot_ratio * rng.uniform(0.35, 1.0)
            over_lat = arc_dir * dist * self.profile.overshoot_ratio * rng.uniform(-0.35, 0.35)
            over_x = tx * over_long + nx * over_lat
            over_y = ty * over_long + ny * over_lat
        else:
            over_x = 0.0
            over_y = 0.0

        micro_amp = self.profile.micro_variation * min(dist, 420.0)
        phase1 = rng.uniform(0.0, math.tau)
        phase2 = rng.uniform(0.0, math.tau)
        freq1 = rng.uniform(2.0, 3.6)
        freq2 = rng.uniform(4.2, 6.4)

        asymmetry = self.profile.asymmetry
        corrective = self.profile.corrective_phase
        settle_start = 1.0 - corrective if use_overshoot else 1.0

        samples = [TimedPoint(0.0, request.start)]
        for i in range(1, intervals):
            u = i / intervals
            u_skew = u ** asymmetry
            progress = _quintic_ease(u_skew)

            arc_env = math.sin(math.pi * u) ** 1.5
            lat_offset = arc_amp * arc_env

            if use_overshoot:
                lead_env = _quintic_ease(min(1.0, u / settle_start)) if settle_start > 0.0 else 1.0
                if u <= settle_start:
                    settle_env = lead_env
                else:
                    settle_u = (u - settle_start) / corrective
                    settle_env = 1.0 - _quintic_ease(settle_u)
            else:
                settle_env = 0.0

            taper = math.sin(math.pi * u) ** 2
            micro = micro_amp * taper * (
                0.65 * math.sin(freq1 * math.pi * u + phase1)
                + 0.35 * math.sin(freq2 * math.pi * u + phase2)
            )

            px = request.start.x + dx * progress + over_x * settle_env + nx * (lat_offset + micro)
            py = request.start.y + dy * progress + over_y * settle_env + ny * (lat_offset + micro)
            samples.append(TimedPoint(request.duration_s * u, _clamp_to_bounds(px, py, request.bounds)))

        samples.append(TimedPoint(request.duration_s, request.end))
        return Trajectory(request, tuple(samples))


class FluidMotionController:
    """High-level helper for region-targeted planning and continuous course retargeting."""

    def __init__(
        self,
        planner: _PlannerLike | None = None,
        *,
        profile: MotionProfile | None = None,
    ) -> None:
        if planner is None:
            resolved_profile = profile if profile is not None else MotionProfile.balanced()
            if not isinstance(resolved_profile, MotionProfile):
                raise ValueError("profile must be MotionProfile")
            planner = FluidMotionPlanner(resolved_profile)
        elif not callable(getattr(planner, "plan", None)):
            raise ValueError("planner must implement plan(MotionRequest)")
        else:
            if profile is not None:
                if not isinstance(profile, MotionProfile):
                    raise ValueError("profile must be MotionProfile")
                resolved_profile = profile
            elif isinstance(getattr(planner, "profile", None), MotionProfile):
                resolved_profile = planner.profile
            else:
                resolved_profile = MotionProfile.balanced()
        self.planner = planner
        self.profile = resolved_profile
        self._rng = random.Random() if resolved_profile.seed is None else random.Random(resolved_profile.seed)

    def build_request(
        self,
        start: Point,
        target: TargetRegion,
        bounds: ScreenBounds,
        *,
        sample_interval_s: float = 1 / 120,
        approach_bias: float = 0.25,
    ) -> MotionRequest:
        """Sample an interior target point and compute a target-scaled ``MotionRequest``."""
        if not isinstance(start, Point):
            raise ValueError("start must be Point")
        if not isinstance(target, TargetRegion):
            raise ValueError("target must be TargetRegion")
        if not isinstance(bounds, ScreenBounds):
            raise ValueError("bounds must be ScreenBounds")
        if not (bounds.contains(Point(target.left, target.top))
                and bounds.contains(Point(target.right, target.bottom))):
            raise ValueError("target region must lie inside screen bounds")

        rng = _make_stroke_rng(
            self.profile.seed,
            self._rng,
            start.x,
            start.y,
            target.left,
            target.top,
            target.right,
            target.bottom,
        )
        end = target.sample_point(start, approach_bias=approach_bias, rng=rng)
        distance = math.hypot(end.x - start.x, end.y - start.y)
        duration_s = self.profile.estimate_duration_s(
            distance,
            target.effective_width(start),
        )
        return MotionRequest(
            start=start,
            end=end,
            bounds=bounds,
            duration_s=duration_s,
            sample_interval_s=sample_interval_s,
        )

    def plan_to_region(
        self,
        start: Point,
        target: TargetRegion,
        bounds: ScreenBounds,
        *,
        sample_interval_s: float = 1 / 120,
        approach_bias: float = 0.25,
    ) -> Trajectory:
        """Build a region-aware request and synthesize a fluid trajectory."""
        request = self.build_request(
            start,
            target,
            bounds,
            sample_interval_s=sample_interval_s,
            approach_bias=approach_bias,
        )
        return self.planner.plan(request)

    def retarget(
        self,
        current: Point,
        velocity: tuple[float, float],
        new_end: Point,
        bounds: ScreenBounds,
        duration_s: float,
        sample_interval_s: float = 1 / 120,
    ) -> Trajectory:
        """Redirect an active trajectory smoothly while preserving initial velocity."""
        if not (isinstance(velocity, (tuple, list)) and len(velocity) == 2):
            raise ValueError("velocity must be a 2-tuple of finite numbers")
        vx = _check_finite_float(velocity[0], "velocity[0]")
        vy = _check_finite_float(velocity[1], "velocity[1]")
        request = MotionRequest(
            start=current,
            end=new_end,
            bounds=bounds,
            duration_s=duration_s,
            sample_interval_s=sample_interval_s,
        )
        intervals = min(
            MAX_SAMPLES - 1,
            max(1, math.ceil(request.duration_s / request.sample_interval_s)),
        )
        dx = new_end.x - current.x
        dy = new_end.y - current.y
        t_total = request.duration_s

        samples = [TimedPoint(0.0, current)]
        for i in range(1, intervals):
            u = i / intervals
            h01 = u ** 3 * (10.0 + u * (-15.0 + 6.0 * u))
            h10 = u - 6.0 * (u ** 3) + 8.0 * (u ** 4) - 3.0 * (u ** 5)
            px = current.x + dx * h01 + vx * t_total * h10
            py = current.y + dy * h01 + vy * t_total * h10
            samples.append(TimedPoint(t_total * u, _clamp_to_bounds(px, py, bounds)))

        samples.append(TimedPoint(t_total, new_end))
        return Trajectory(request, tuple(samples))
