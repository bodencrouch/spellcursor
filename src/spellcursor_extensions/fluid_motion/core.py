"""Core fluid trajectory synthesis and region-aware motion controller."""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Protocol, Sequence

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


class SessionState:
    """Persistent Ornstein-Uhlenbeck session dynamics across sequential strokes."""

    def __init__(
        self,
        *,
        seed: int | None = None,
        chirality_bias: float | None = None,
        drift_rate: float = 0.15,
        drift_noise: float = 0.05,
    ) -> None:
        if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
            raise ValueError("seed must be an integer or None")
        self.drift_rate = _check_range(drift_rate, 0.01, 1.0, "drift_rate")
        self.drift_noise = _check_range(drift_noise, 0.0, 0.25, "drift_noise")
        self._rng = random.Random() if seed is None else random.Random(seed)
        if chirality_bias is None:
            self.chirality_bias = self._rng.uniform(-0.35, 0.35)
        else:
            self.chirality_bias = _check_range(chirality_bias, -0.5, 0.5, "chirality_bias")
        self.tempo_scale: float = 1.0
        self.curvature_scale: float = 1.0
        self.stroke_count: int = 0

    def next_profile(self, base: MotionProfile) -> MotionProfile:
        """Advance bounded session state and return a modulated ``MotionProfile``."""
        if not isinstance(base, MotionProfile):
            raise ValueError("base must be MotionProfile")
        self.tempo_scale = min(
            1.22,
            max(
                0.82,
                self.tempo_scale
                + self.drift_rate * (1.0 - self.tempo_scale)
                + self._rng.gauss(0.0, self.drift_noise),
            ),
        )
        self.curvature_scale = min(
            1.30,
            max(
                0.75,
                self.curvature_scale
                + self.drift_rate * (1.0 - self.curvature_scale)
                + self._rng.gauss(0.0, self.drift_noise),
            ),
        )
        self.stroke_count += 1
        return MotionProfile(
            curvature=min(0.35, max(0.0, base.curvature * self.curvature_scale)),
            anisotropy=min(1.0, max(0.0, base.anisotropy + 0.10 * abs(self.chirality_bias))),
            overshoot_ratio=base.overshoot_ratio,
            corrective_phase=base.corrective_phase,
            micro_variation=base.micro_variation,
            asymmetry=base.asymmetry,
            fitts_a_s=min(2.0, max(0.0, base.fitts_a_s * self.tempo_scale)),
            fitts_b_s=min(2.0, max(0.0, base.fitts_b_s * self.tempo_scale)),
            seed=base.seed,
        )


class FluidMotionController:
    """High-level helper for region-targeted planning and continuous course retargeting."""

    def __init__(
        self,
        planner: _PlannerLike | None = None,
        *,
        profile: MotionProfile | None = None,
        session: SessionState | None = None,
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
        if session is not None and not isinstance(session, SessionState):
            raise ValueError("session must be SessionState")
        self.planner = planner
        self.profile = resolved_profile
        self.session = session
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
        if self.session is not None:
            duration_s = min(MAX_DURATION_S, max(MIN_DURATION_S, duration_s * self.session.tempo_scale))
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
        if self.session is not None:
            modulated = self.session.next_profile(self.profile)
            if isinstance(self.planner, FluidMotionPlanner):
                return FluidMotionPlanner(modulated).plan(request)
        return self.planner.plan(request)

    def plan_waypoints(
        self,
        waypoints: Sequence[Point],
        bounds: ScreenBounds,
        *,
        durations_s: Sequence[float] | None = None,
        dwell_s: float = 0.0,
        sample_interval_s: float = 1 / 120,
        curvature_coupling: float = 0.25,
    ) -> tuple[Trajectory, ...]:
        """Plan a multi-waypoint chain with C2 quintic Hermite corner velocity continuity."""
        from .kinematics import reparameterize_by_curvature

        if not isinstance(bounds, ScreenBounds):
            raise ValueError("bounds must be ScreenBounds")
        pts = tuple(waypoints)
        if len(pts) < 2 or any(not isinstance(p, Point) or not bounds.contains(p) for p in pts):
            raise ValueError("waypoints must contain at least 2 Points inside bounds")
        dwell = _check_finite_float(dwell_s, "dwell_s")
        if dwell < 0.0:
            raise ValueError("dwell_s must be nonnegative")
        _check_range(sample_interval_s, 0.001, 1.0, "sample_interval_s")
        coupling = _check_range(curvature_coupling, 0.0, 0.50, "curvature_coupling")

        seg_count = len(pts) - 1
        if durations_s is None:
            seg_durations: list[float] = []
            for a, b in zip(pts, pts[1:]):
                dist = math.hypot(b.x - a.x, b.y - a.y)
                dur = self.profile.estimate_duration_s(dist)
                if self.session is not None:
                    dur = min(MAX_DURATION_S, max(MIN_DURATION_S, dur * self.session.tempo_scale))
                seg_durations.append(dur)
        else:
            if len(durations_s) != seg_count:
                raise ValueError("durations_s length must equal len(waypoints) - 1")
            seg_durations = [
                _check_range(d, MIN_DURATION_S, MAX_DURATION_S, "duration")
                for d in durations_s
            ]

        # Compute corner velocities (zero at start/end, and at corners if dwelling or turning > 120 deg).
        velocities: list[tuple[float, float]] = [(0.0, 0.0)]
        for k in range(1, len(pts) - 1):
            if dwell > 0.0:
                velocities.append((0.0, 0.0))
                continue
            p_prev, p_cur, p_next = pts[k - 1], pts[k], pts[k + 1]
            d_in = math.hypot(p_cur.x - p_prev.x, p_cur.y - p_prev.y)
            d_out = math.hypot(p_next.x - p_cur.x, p_next.y - p_cur.y)
            if d_in <= 1e-9 or d_out <= 1e-9:
                velocities.append((0.0, 0.0))
                continue
            ux_in, uy_in = (p_cur.x - p_prev.x) / d_in, (p_cur.y - p_prev.y) / d_in
            ux_out, uy_out = (p_next.x - p_cur.x) / d_out, (p_next.y - p_cur.y) / d_out
            cos_turn = ux_in * ux_out + uy_in * uy_out
            if cos_turn < -0.5:
                velocities.append((0.0, 0.0))
                continue
            t_in, t_out = seg_durations[k - 1], seg_durations[k]
            vx = (p_next.x - p_prev.x) / (t_in + t_out)
            vy = (p_next.y - p_prev.y) / (t_in + t_out)
            turn_scale = 0.5 * (1.0 + cos_turn)
            vx *= turn_scale
            vy *= turn_scale
            vmag = math.hypot(vx, vy)
            max_speed = 0.85 * min(d_in / t_in, d_out / t_out)
            if vmag > max_speed and vmag > 1e-12:
                ratio = max_speed / vmag
                vx *= ratio
                vy *= ratio
            velocities.append((vx, vy))
        velocities.append((0.0, 0.0))

        trajectories: list[Trajectory] = []
        for idx in range(seg_count):
            start_pt, end_pt = pts[idx], pts[idx + 1]
            t_total = seg_durations[idx]
            vx0, vy0 = velocities[idx]
            vx1, vy1 = velocities[idx + 1]
            request = MotionRequest(
                start=start_pt,
                end=end_pt,
                bounds=bounds,
                duration_s=t_total,
                sample_interval_s=sample_interval_s,
            )
            intervals = min(
                MAX_SAMPLES - 1,
                max(1, math.ceil(request.duration_s / request.sample_interval_s)),
            )
            dx = end_pt.x - start_pt.x
            dy = end_pt.y - start_pt.y
            samples: list[TimedPoint] = [TimedPoint(0.0, start_pt)]
            for i in range(1, intervals):
                u = i / intervals
                h01 = u ** 3 * (10.0 + u * (-15.0 + 6.0 * u))
                h10 = u - 6.0 * (u ** 3) + 8.0 * (u ** 4) - 3.0 * (u ** 5)
                h11 = -4.0 * (u ** 3) + 7.0 * (u ** 4) - 3.0 * (u ** 5)
                px = start_pt.x + dx * h01 + vx0 * t_total * h10 + vx1 * t_total * h11
                py = start_pt.y + dy * h01 + vy0 * t_total * h10 + vy1 * t_total * h11
                samples.append(TimedPoint(t_total * u, _clamp_to_bounds(px, py, bounds)))
            samples.append(TimedPoint(t_total, end_pt))
            coupled = reparameterize_by_curvature(tuple(samples), request, coupling=coupling)
            trajectories.append(Trajectory(request, coupled))
            if self.session is not None:
                self.session.next_profile(self.profile)

        return tuple(trajectories)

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
