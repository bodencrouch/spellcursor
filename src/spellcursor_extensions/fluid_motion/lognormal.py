"""Overlapping Sigma-Lognormal submovement trajectory planner."""

from __future__ import annotations

from dataclasses import dataclass
import math
import random

from spellcursor.pointer_planner import (
    MAX_SAMPLES,
    MotionRequest,
    TimedPoint,
    Trajectory,
)

from .core import _check_range, _clamp_to_bounds, _make_stroke_rng
from .kinematics import reparameterize_by_curvature


@dataclass(frozen=True, slots=True)
class SigmaLognormalConfig:
    """Parameters for overlapping circular-arc lognormal submovements."""

    sigma: float = 0.28
    arc_angle_rad: float = 0.16
    anisotropy: float = 0.25
    signal_noise: float = 0.045
    corrective_onset: float = 0.52
    curvature_coupling: float = 0.33
    micro_variation: float = 0.005
    seed: int | None = None

    def __post_init__(self) -> None:
        _check_range(self.sigma, 0.12, 0.65, "sigma")
        _check_range(self.arc_angle_rad, 0.0, 0.65, "arc_angle_rad")
        _check_range(self.anisotropy, 0.0, 1.0, "anisotropy")
        _check_range(self.signal_noise, 0.0, 0.15, "signal_noise")
        _check_range(self.corrective_onset, 0.25, 0.80, "corrective_onset")
        _check_range(self.curvature_coupling, 0.0, 0.50, "curvature_coupling")
        _check_range(self.micro_variation, 0.0, 0.04, "micro_variation")
        if self.seed is not None and (isinstance(self.seed, bool) or not isinstance(self.seed, int)):
            raise ValueError("seed must be an integer or None")

    @classmethod
    def balanced(cls, *, seed: int | None = None) -> SigmaLognormalConfig:
        """Default balanced lognormal impulse + overlapping corrective submovement."""
        return cls(seed=seed)

    @classmethod
    def crisp(cls, *, seed: int | None = None) -> SigmaLognormalConfig:
        """Tighter, faster lognormal impulse with minimal correction."""
        return cls(
            sigma=0.24,
            arc_angle_rad=0.10,
            anisotropy=0.18,
            signal_noise=0.025,
            corrective_onset=0.58,
            curvature_coupling=0.25,
            micro_variation=0.003,
            seed=seed,
        )

    @classmethod
    def relaxed(cls, *, seed: int | None = None) -> SigmaLognormalConfig:
        """Broader arc and gentler asymmetric lognormal tail."""
        return cls(
            sigma=0.33,
            arc_angle_rad=0.24,
            anisotropy=0.35,
            signal_noise=0.065,
            corrective_onset=0.48,
            curvature_coupling=0.38,
            micro_variation=0.008,
            seed=seed,
        )


def _lognormal_progress(tau: float, sigma: float) -> float:
    """Normalized lognormal cumulative progress mapping ``tau in [0, 1] -> [0, 1]``."""
    if tau <= 0.0:
        return 0.0
    if tau >= 1.0:
        return 1.0
    mu = -3.2 * sigma
    denom = sigma * math.sqrt(2.0)
    raw = 0.5 * (1.0 + math.erf((math.log(tau) - mu) / denom))
    norm = 0.5 * (1.0 + math.erf((0.0 - mu) / denom))
    return min(1.0, max(0.0, raw / norm)) if norm > 1e-12 else tau


def _arc_displacement(dx: float, dy: float, delta_theta: float, progress: float) -> tuple[float, float]:
    """Displacement at ``progress in [0, 1]`` along a circular arc subtending ``delta_theta``."""
    if progress <= 0.0:
        return (0.0, 0.0)
    if progress >= 1.0:
        return (dx, dy)
    if abs(delta_theta) < 1e-5:
        return (dx * progress, dy * progress)

    dist = math.hypot(dx, dy)
    if dist <= 1e-12:
        return (0.0, 0.0)
    phi = math.atan2(dy, dx)
    half = 0.5 * delta_theta
    radius = dist / (2.0 * math.sin(half))
    theta0 = phi - half
    theta_p = theta0 + delta_theta * progress
    return (
        radius * (math.sin(theta_p) - math.sin(theta0)),
        radius * (-math.cos(theta_p) + math.cos(theta0)),
    )


class SigmaLognormalPlanner:
    """Synthesizes trajectories by superimposing circular-arc lognormal submovements."""

    def __init__(self, config: SigmaLognormalConfig | None = None) -> None:
        if config is None:
            config = SigmaLognormalConfig.balanced()
        elif not isinstance(config, SigmaLognormalConfig):
            raise ValueError("config must be SigmaLognormalConfig")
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

        aniso_bias = self.config.anisotropy * math.sin(2.0 * theta + 0.5)
        arc_sample = rng.gauss(aniso_bias * 0.65, 0.55)
        arc_sign = 1.0 if arc_sample >= 0.0 else -1.0
        delta_theta_1 = arc_sign * self.config.arc_angle_rad * (0.45 + 0.55 * min(1.8, abs(arc_sample)))

        use_corrective = dist > 20.0 and self.config.signal_noise > 0.0
        if use_corrective:
            err_long = dist * self.config.signal_noise * rng.gauss(0.35, 0.65)
            err_lat = arc_sign * dist * self.config.signal_noise * rng.gauss(0.0, 0.55)
            d1_x = dx + tx * err_long + nx * err_lat
            d1_y = dy + ty * err_long + ny * err_lat
            d2_x = -tx * err_long - nx * err_lat
            d2_y = -ty * err_long - ny * err_lat
            delta_theta_2 = -0.35 * delta_theta_1
        else:
            d1_x, d1_y = dx, dy
            d2_x, d2_y = 0.0, 0.0
            delta_theta_2 = 0.0

        primary_end = 0.88 if use_corrective else 1.0
        onset = self.config.corrective_onset
        corr_span = max(1e-6, 1.0 - onset)

        micro_amp = self.config.micro_variation * min(dist, 360.0)
        phase1 = rng.uniform(0.0, math.tau)
        phase2 = rng.uniform(0.0, math.tau)
        freq1 = rng.uniform(2.2, 3.8)
        freq2 = rng.uniform(4.4, 6.2)

        raw_samples: list[TimedPoint] = [TimedPoint(0.0, request.start)]
        for i in range(1, intervals):
            u = i / intervals
            tau1 = min(1.0, u / primary_end)
            p1 = _lognormal_progress(tau1, self.config.sigma)
            x1, y1 = _arc_displacement(d1_x, d1_y, delta_theta_1, p1)

            if use_corrective and u > onset:
                tau2 = min(1.0, (u - onset) / corr_span)
                p2 = _lognormal_progress(tau2, min(0.65, self.config.sigma * 1.08))
                x2, y2 = _arc_displacement(d2_x, d2_y, delta_theta_2, p2)
            else:
                x2, y2 = 0.0, 0.0

            taper = math.sin(math.pi * u) ** 2
            micro = micro_amp * taper * (
                0.65 * math.sin(freq1 * math.pi * u + phase1)
                + 0.35 * math.sin(freq2 * math.pi * u + phase2)
            )

            px = request.start.x + x1 + x2 + nx * micro
            py = request.start.y + y1 + y2 + ny * micro
            raw_samples.append(TimedPoint(request.duration_s * u, _clamp_to_bounds(px, py, request.bounds)))

        raw_samples.append(TimedPoint(request.duration_s, request.end))
        coupled = reparameterize_by_curvature(
            tuple(raw_samples),
            request,
            coupling=self.config.curvature_coupling,
        )
        return Trajectory(request, coupled)
