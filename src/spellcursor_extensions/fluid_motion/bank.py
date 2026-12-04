"""Direction- and distance-indexed trajectory bank with affine replay and hybrid blending."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
from typing import Protocol, Sequence

from spellcursor.pointer_planner import (
    MAX_COORDINATE,
    MAX_SAMPLES,
    MotionRequest,
    Point,
    ScreenBounds,
    TimedPoint,
    Trajectory,
)

from .core import (
    FluidMotionPlanner,
    MotionProfile,
    _check_finite_float,
    _check_range,
    _clamp_to_bounds,
    _make_stroke_rng,
)
from .kinematics import reparameterize_by_curvature

DEFAULT_DISTANCE_THRESHOLDS: tuple[float, ...] = (
    12.0, 18.0, 26.0, 39.0, 58.0, 87.0, 130.0, 190.0, 260.0, 360.0, 500.0, 750.0,
)
OCTANT_COUNT = 8


class _PlannerProtocol(Protocol):
    def plan(self, request: MotionRequest) -> Trajectory: ...


def angle_to_octant(heading_rad: float) -> int:
    """Map an angle in radians to one of 8 directional octants (0..7)."""
    angle = _check_finite_float(heading_rad, "heading_rad") % math.tau
    sector = math.tau / OCTANT_COUNT
    return int((angle + sector * 0.5) // sector) % OCTANT_COUNT


def distance_to_bucket(distance: float, thresholds: tuple[float, ...] = DEFAULT_DISTANCE_THRESHOLDS) -> int:
    """Return the index of the smallest threshold >= ``distance`` (or ``len(thresholds)``)."""
    dist = _check_finite_float(distance, "distance")
    if dist < 0.0:
        raise ValueError("distance must be nonnegative")
    return bisect_right(thresholds, dist)


@dataclass(frozen=True, slots=True)
class RecordedSample:
    """Single timestamped sample recorded in screen or local coordinates."""

    x: float
    y: float
    at_s: float

    def __post_init__(self) -> None:
        x = _check_finite_float(self.x, "x")
        y = _check_finite_float(self.y, "y")
        if abs(x) > MAX_COORDINATE or abs(y) > MAX_COORDINATE:
            raise ValueError("recorded coordinate exceeds supported range")
        at_s = _check_finite_float(self.at_s, "at_s")
        if at_s < 0.0:
            raise ValueError("at_s must be nonnegative")


@dataclass(frozen=True, slots=True)
class NormalizedStroke:
    """Canonical unit-chord representation of a motion stroke from (0, 0) to (1, 0)."""

    chord_length: float
    heading_rad: float
    octant: int
    duration_s: float
    points: tuple[tuple[float, float], ...]
    times: tuple[float, ...]

    def __post_init__(self) -> None:
        chord = _check_finite_float(self.chord_length, "chord_length")
        if chord <= 0.0:
            raise ValueError("chord_length must be positive")
        _check_finite_float(self.heading_rad, "heading_rad")
        if isinstance(self.octant, bool) or not isinstance(self.octant, int) or not 0 <= self.octant < OCTANT_COUNT:
            raise ValueError("octant must be an integer in 0..7")
        dur = _check_finite_float(self.duration_s, "duration_s")
        if dur <= 0.0:
            raise ValueError("duration_s must be positive")
        if len(self.points) < 2 or len(self.points) != len(self.times):
            raise ValueError("points and times must share length >= 2")
        prev_t = -1.0
        for (u, v), t in zip(self.points, self.times):
            _check_finite_float(u, "u")
            _check_finite_float(v, "v")
            tf = _check_finite_float(t, "t")
            if not 0.0 <= tf <= 1.0 or tf <= prev_t:
                raise ValueError("normalized times must strictly increase in [0, 1]")
            prev_t = tf
        if self.points[0] != (0.0, 0.0) or self.points[-1] != (1.0, 0.0):
            raise ValueError("normalized stroke must start at (0, 0) and end at (1, 0)")
        if self.times[0] != 0.0 or self.times[-1] != 1.0:
            raise ValueError("normalized stroke times must span [0.0, 1.0]")

    def to_dict(self) -> dict[str, object]:
        return {
            "chord_length": self.chord_length,
            "heading_rad": self.heading_rad,
            "octant": self.octant,
            "duration_s": self.duration_s,
            "points": [[u, v] for u, v in self.points],
            "times": list(self.times),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> NormalizedStroke:
        if not isinstance(data, dict):
            raise ValueError("stroke payload must be a mapping")
        raw_points = data.get("points")
        raw_times = data.get("times")
        if not isinstance(raw_points, list) or not isinstance(raw_times, list):
            raise ValueError("stroke points and times must be lists")
        points = tuple((float(p[0]), float(p[1])) for p in raw_points)
        times = tuple(float(t) for t in raw_times)
        return cls(
            chord_length=float(data["chord_length"]),  # type: ignore[arg-type]
            heading_rad=float(data["heading_rad"]),  # type: ignore[arg-type]
            octant=int(data["octant"]),  # type: ignore[arg-type]
            duration_s=float(data["duration_s"]),  # type: ignore[arg-type]
            points=points,
            times=times,
        )


def _normalize_samples(
    samples: Sequence[RecordedSample],
    *,
    max_path_ratio: float,
    max_jump_ratio: float,
) -> NormalizedStroke | None:
    if len(samples) < 2:
        raise ValueError("stroke requires at least 2 samples")
    for s in samples:
        if not isinstance(s, RecordedSample):
            raise ValueError("samples must be RecordedSample instances")
    for a, b in zip(samples, samples[1:]):
        if b.at_s <= a.at_s:
            raise ValueError("sample timestamps must strictly increase")

    start = samples[0]
    end = samples[-1]
    dx = end.x - start.x
    dy = end.y - start.y
    chord = math.hypot(dx, dy)
    if chord < 2.0:
        return None

    arc_len = 0.0
    max_step = 0.0
    for a, b in zip(samples, samples[1:]):
        step = math.hypot(b.x - a.x, b.y - a.y)
        arc_len += step
        if step > max_step:
            max_step = step

    if arc_len / chord > max_path_ratio:
        return None
    if len(samples) >= 4 and (max_step / chord) > max_jump_ratio:
        return None

    t0 = start.at_s
    duration = end.at_s - t0
    if duration <= 0.0:
        return None

    tx = dx / chord
    ty = dy / chord
    nx = -ty
    ny = tx
    heading = math.atan2(dy, dx)
    octant = angle_to_octant(heading)

    norm_pts: list[tuple[float, float]] = [(0.0, 0.0)]
    norm_times: list[float] = [0.0]
    for s in samples[1:-1]:
        rx = s.x - start.x
        ry = s.y - start.y
        u_along = (rx * tx + ry * ty) / chord
        v_perp = (rx * nx + ry * ny) / chord
        t_norm = (s.at_s - t0) / duration
        if t_norm <= norm_times[-1] or t_norm >= 1.0:
            continue
        norm_pts.append((u_along, v_perp))
        norm_times.append(t_norm)
    norm_pts.append((1.0, 0.0))
    norm_times.append(1.0)

    if len(norm_pts) < 2:
        return None
    return NormalizedStroke(
        chord_length=chord,
        heading_rad=heading,
        octant=octant,
        duration_s=duration,
        points=tuple(norm_pts),
        times=tuple(norm_times),
    )


class TrajectoryBank:
    """In-memory and JSON-serializable store of normalized trajectories indexed by distance & heading."""

    def __init__(self, distance_thresholds: tuple[float, ...] = DEFAULT_DISTANCE_THRESHOLDS) -> None:
        if not distance_thresholds or any(
            _check_finite_float(t, "threshold") <= 0.0 for t in distance_thresholds
        ):
            raise ValueError("distance_thresholds must contain positive finite floats")
        if any(b <= a for a, b in zip(distance_thresholds, distance_thresholds[1:])):
            raise ValueError("distance_thresholds must strictly increase")
        self.distance_thresholds = tuple(float(t) for t in distance_thresholds)
        self._buckets: dict[tuple[int, int], list[NormalizedStroke]] = {}
        self._count = 0

    def __len__(self) -> int:
        return self._count

    def bucket_counts(self) -> dict[tuple[int, int], int]:
        return {key: len(items) for key, items in self._buckets.items() if items}

    def add_normalized(self, stroke: NormalizedStroke) -> None:
        if not isinstance(stroke, NormalizedStroke):
            raise ValueError("stroke must be NormalizedStroke")
        bucket = distance_to_bucket(stroke.chord_length, self.distance_thresholds)
        key = (bucket, stroke.octant)
        self._buckets.setdefault(key, []).append(stroke)
        self._count += 1

    def add_stroke(
        self,
        samples: Sequence[RecordedSample],
        *,
        max_path_ratio: float = 2.6,
        max_jump_ratio: float = 0.45,
    ) -> bool:
        """Validate, filter outliers, normalize, and store a recorded stroke."""
        _check_range(max_path_ratio, 1.0, 10.0, "max_path_ratio")
        _check_range(max_jump_ratio, 0.05, 1.0, "max_jump_ratio")
        normalized = _normalize_samples(
            samples,
            max_path_ratio=max_path_ratio,
            max_jump_ratio=max_jump_ratio,
        )
        if normalized is None:
            return False
        self.add_normalized(normalized)
        return True

    def add_raw_points(
        self,
        points: Sequence[tuple[float, float, float]],
        *,
        max_path_ratio: float = 2.6,
        max_jump_ratio: float = 0.45,
    ) -> bool:
        """Convenience wrapper accepting ``(x, y, at_s)`` tuples."""
        samples = [RecordedSample(float(x), float(y), float(t)) for x, y, t in points]
        return self.add_stroke(
            samples,
            max_path_ratio=max_path_ratio,
            max_jump_ratio=max_jump_ratio,
        )

    def match_top_k(
        self,
        distance: float,
        heading_rad: float,
        *,
        k: int = 3,
        max_scale_ratio: float = 1.65,
        allow_adjacent_octants: bool = True,
        rng: random.Random | None = None,
    ) -> list[NormalizedStroke]:
        """Select up to ``k`` close normalized strokes ranked by scale and heading fit."""
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            raise ValueError("k must be a positive integer")
        dist = _check_finite_float(distance, "distance")
        if dist <= 0.0 or self._count == 0:
            return []
        ratio = _check_range(max_scale_ratio, 1.0, 5.0, "max_scale_ratio")
        target_bucket = distance_to_bucket(dist, self.distance_thresholds)
        target_octant = angle_to_octant(heading_rad)
        generator = rng if rng is not None else random.Random()

        octants = [target_octant]
        if allow_adjacent_octants:
            octants.extend(((target_octant - 1) % OCTANT_COUNT, (target_octant + 1) % OCTANT_COUNT))

        min_len = dist / ratio
        max_len = dist * ratio
        max_bucket = len(self.distance_thresholds)

        scored: list[tuple[float, int, NormalizedStroke]] = []
        seq = 0
        for bucket_delta in (0, -1, 1, -2, 2):
            bucket = target_bucket + bucket_delta
            if not 0 <= bucket <= max_bucket:
                continue
            for octant in octants:
                for s in self._buckets.get((bucket, octant), ()):
                    if min_len <= s.chord_length <= max_len:
                        ang_diff = abs((s.heading_rad - heading_rad + math.pi) % math.tau - math.pi)
                        score = abs(math.log(s.chord_length / dist)) + 0.6 * ang_diff
                        scored.append((score, seq, s))
                        seq += 1

        if not scored:
            return []
        scored.sort(key=lambda item: (item[0], item[1]))
        pool_size = min(len(scored), max(k * 2, 6))
        pool = [item[2] for item in scored[:pool_size]]
        pick_count = min(k, len(pool))
        return generator.sample(pool, pick_count)

    def match(
        self,
        distance: float,
        heading_rad: float,
        *,
        max_scale_ratio: float = 1.65,
        allow_adjacent_octants: bool = True,
        rng: random.Random | None = None,
    ) -> NormalizedStroke | None:
        """Select a matching normalized stroke near ``(distance, heading_rad)``."""
        matches = self.match_top_k(
            distance,
            heading_rad,
            k=1,
            max_scale_ratio=max_scale_ratio,
            allow_adjacent_octants=allow_adjacent_octants,
            rng=rng,
        )
        return matches[0] if matches else None

    def to_dict(self) -> dict[str, object]:
        strokes: list[dict[str, object]] = []
        for key in sorted(self._buckets):
            for stroke in self._buckets[key]:
                strokes.append(stroke.to_dict())
        return {
            "version": 1,
            "distance_thresholds": list(self.distance_thresholds),
            "strokes": strokes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> TrajectoryBank:
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("unsupported trajectory bank payload")
        raw_thresholds = data.get("distance_thresholds")
        if not isinstance(raw_thresholds, list):
            raise ValueError("distance_thresholds must be a list")
        bank = cls(tuple(float(t) for t in raw_thresholds))
        raw_strokes = data.get("strokes")
        if not isinstance(raw_strokes, list):
            raise ValueError("strokes must be a list")
        for item in raw_strokes:
            bank.add_normalized(NormalizedStroke.from_dict(item))
        return bank

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2) + "\n"

    @classmethod
    def from_json(cls, raw: str) -> TrajectoryBank:
        if not isinstance(raw, str):
            raise ValueError("bank JSON must be text")
        return cls.from_dict(json.loads(raw))

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> TrajectoryBank:
        return cls.from_json(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def populate_synthetic(
        cls,
        count: int = 64,
        *,
        seed: int = 0,
        planner: _PlannerProtocol | None = None,
    ) -> TrajectoryBank:
        """Populate a balanced bank across distances and all 8 directional octants."""
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError("count must be a positive integer")
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError("seed must be an integer")

        generator = planner if planner is not None else FluidMotionPlanner(MotionProfile.balanced(seed=seed))
        rng = random.Random(seed)
        bank = cls()
        bounds = ScreenBounds(-5000, -5000, 5000, 5000)
        distances = (22.0, 48.0, 95.0, 180.0, 320.0, 520.0, 820.0, 1200.0)

        for idx in range(count):
            octant = idx % OCTANT_COUNT
            base_angle = octant * (math.tau / OCTANT_COUNT)
            heading = base_angle + rng.uniform(-0.22, 0.22)
            dist = distances[(idx // OCTANT_COUNT) % len(distances)] * rng.uniform(0.85, 1.15)
            end = Point(dist * math.cos(heading), dist * math.sin(heading))
            duration_s = max(0.08, min(1.2, 0.08 + 0.11 * math.log2(1.0 + dist / 32.0)))
            req = MotionRequest(Point(0.0, 0.0), end, bounds, duration_s=duration_s, sample_interval_s=1 / 120)
            traj = generator.plan(req)
            recorded = [RecordedSample(s.position.x, s.position.y, s.at_s) for s in traj.samples]
            bank.add_stroke(recorded)
        return bank


@dataclass(frozen=True, slots=True)
class BankConfig:
    """Replay, morphing, and transformation settings for ``BankMotionPlanner``."""

    max_scale_ratio: float = 1.65
    allow_adjacent_octants: bool = True
    allow_mirror: bool = False
    micro_variation: float = 0.006
    morph_k: int = 3
    curvature_coupling: float = 0.25
    seed: int | None = None

    def __post_init__(self) -> None:
        _check_range(self.max_scale_ratio, 1.0, 5.0, "max_scale_ratio")
        if not isinstance(self.allow_adjacent_octants, bool):
            raise ValueError("allow_adjacent_octants must be bool")
        if not isinstance(self.allow_mirror, bool):
            raise ValueError("allow_mirror must be bool")
        _check_range(self.micro_variation, 0.0, 0.05, "micro_variation")
        if isinstance(self.morph_k, bool) or not isinstance(self.morph_k, int) or not 1 <= self.morph_k <= 8:
            raise ValueError("morph_k must be an integer between 1 and 8")
        _check_range(self.curvature_coupling, 0.0, 0.50, "curvature_coupling")
        if self.seed is not None and (isinstance(self.seed, bool) or not isinstance(self.seed, int)):
            raise ValueError("seed must be an integer or None")


def _sample_canonical(stroke: NormalizedStroke, u_time: float) -> tuple[float, float]:
    times = stroke.times
    pts = stroke.points
    idx = bisect_right(times, u_time)
    if idx <= 0:
        return pts[0]
    if idx >= len(times):
        return pts[-1]
    t0 = times[idx - 1]
    t1 = times[idx]
    span = t1 - t0
    alpha = (u_time - t0) / span if span > 1e-12 else 0.0
    u0, v0 = pts[idx - 1]
    u1, v1 = pts[idx]
    return u0 + (u1 - u0) * alpha, v0 + (v1 - v0) * alpha


class BankMotionPlanner:
    """Replays and adapts normalized trajectories from a ``TrajectoryBank`` with fallback."""

    def __init__(
        self,
        bank: TrajectoryBank,
        config: BankConfig | None = None,
        *,
        fallback: _PlannerProtocol | None = None,
    ) -> None:
        if not isinstance(bank, TrajectoryBank):
            raise ValueError("bank must be TrajectoryBank")
        if config is None:
            config = BankConfig()
        elif not isinstance(config, BankConfig):
            raise ValueError("config must be BankConfig")
        if fallback is None:
            fallback = FluidMotionPlanner(MotionProfile.balanced(seed=config.seed))
        elif not callable(getattr(fallback, "plan", None)):
            raise ValueError("fallback must implement plan(MotionRequest)")
        self.bank = bank
        self.config = config
        self.fallback = fallback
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
        heading = math.atan2(dy, dx)
        strokes = self.bank.match_top_k(
            dist,
            heading,
            k=self.config.morph_k,
            max_scale_ratio=self.config.max_scale_ratio,
            allow_adjacent_octants=self.config.allow_adjacent_octants,
            rng=rng,
        )
        if not strokes:
            return self.fallback.plan(request)

        if len(strokes) == 1:
            weights = [1.0]
        else:
            raw_w = [rng.gammavariate(1.5, 1.0) for _ in strokes]
            total_w = sum(raw_w)
            weights = [w / total_w for w in raw_w] if total_w > 1e-12 else [1.0 / len(strokes)] * len(strokes)

        tx = dx / dist
        ty = dy / dist
        nx = -ty
        ny = tx
        mirror = -1.0 if (self.config.allow_mirror and rng.random() < 0.5) else 1.0
        micro_amp = self.config.micro_variation * min(dist, 300.0)
        phase = rng.uniform(0.0, math.tau)
        freq = rng.uniform(2.0, 4.0)

        samples = [TimedPoint(0.0, request.start)]
        for i in range(1, intervals):
            u = i / intervals
            u_along = 0.0
            v_perp = 0.0
            for stroke, w in zip(strokes, weights):
                su, sv = _sample_canonical(stroke, u)
                u_along += w * su
                v_perp += w * sv
            v_perp *= mirror
            taper = math.sin(math.pi * u) ** 2
            micro = micro_amp * taper * math.sin(freq * math.pi * u + phase)
            px = request.start.x + dist * (u_along * tx + v_perp * nx) + nx * micro
            py = request.start.y + dist * (u_along * ty + v_perp * ny) + ny * micro
            samples.append(TimedPoint(request.duration_s * u, _clamp_to_bounds(px, py, request.bounds)))

        samples.append(TimedPoint(request.duration_s, request.end))
        coupled = reparameterize_by_curvature(
            tuple(samples),
            request,
            coupling=self.config.curvature_coupling,
        )
        return Trajectory(request, coupled)


def _sample_trajectory_at(trajectory: Trajectory, target_t: float) -> Point:
    samples = trajectory.samples
    times = [s.at_s for s in samples]
    idx = bisect_right(times, target_t)
    if idx <= 0:
        return samples[0].position
    if idx >= len(samples):
        return samples[-1].position
    t0 = times[idx - 1]
    t1 = times[idx]
    span = t1 - t0
    alpha = (target_t - t0) / span if span > 1e-12 else 0.0
    p0 = samples[idx - 1].position
    p1 = samples[idx].position
    return Point(p0.x + (p1.x - p0.x) * alpha, p0.y + (p1.y - p0.y) * alpha)


class HybridMotionPlanner:
    """Blends bank-matched trajectory character with continuous kinematic synthesis."""

    def __init__(
        self,
        bank_planner: BankMotionPlanner,
        fluid_planner: _PlannerProtocol | None = None,
        *,
        bank_weight: float = 0.65,
    ) -> None:
        if not isinstance(bank_planner, BankMotionPlanner):
            raise ValueError("bank_planner must be BankMotionPlanner")
        if fluid_planner is None:
            fluid_planner = FluidMotionPlanner(MotionProfile.balanced(seed=bank_planner.config.seed))
        elif not callable(getattr(fluid_planner, "plan", None)):
            raise ValueError("fluid_planner must implement plan(MotionRequest)")
        self.bank_planner = bank_planner
        self.fluid_planner = fluid_planner
        self.bank_weight = _check_range(bank_weight, 0.0, 1.0, "bank_weight")

    def plan(self, request: MotionRequest) -> Trajectory:
        if not isinstance(request, MotionRequest):
            raise ValueError("request must be MotionRequest")

        bank_traj = self.bank_planner.plan(request)
        fluid_traj = self.fluid_planner.plan(request)
        intervals = min(
            MAX_SAMPLES - 1,
            max(1, math.ceil(request.duration_s / request.sample_interval_s)),
        )
        w = self.bank_weight
        one_minus_w = 1.0 - w

        samples = [TimedPoint(0.0, request.start)]
        for i in range(1, intervals):
            u = i / intervals
            t = request.duration_s * u
            bp = _sample_trajectory_at(bank_traj, t)
            fp = _sample_trajectory_at(fluid_traj, t)
            px = one_minus_w * fp.x + w * bp.x
            py = one_minus_w * fp.y + w * bp.y
            samples.append(TimedPoint(t, _clamp_to_bounds(px, py, request.bounds)))

        samples.append(TimedPoint(request.duration_s, request.end))
        return Trajectory(request, tuple(samples))
