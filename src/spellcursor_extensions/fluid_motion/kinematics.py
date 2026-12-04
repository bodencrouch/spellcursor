"""Kinematic evaluation metrics and 2/3 power-law curvature reparameterization."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math

from spellcursor.pointer_planner import (
    MotionRequest,
    Point,
    TimedPoint,
    Trajectory,
)

from .core import _check_range, _clamp_to_bounds


@dataclass(frozen=True, slots=True)
class KinematicMetrics:
    """Quantitative kinematic summary of a completed ``Trajectory``."""

    chord_length: float
    path_length: float
    path_efficiency: float
    duration_s: float
    peak_speed: float
    mean_speed: float
    peak_speed_time_ratio: float
    log_dimensionless_jerk: float
    max_lateral_deviation: float
    overshoot_px: float
    peak_curvature: float
    submovement_peaks: int


def _menger_curvature(p0: Point, p1: Point, p2: Point) -> float:
    a = math.hypot(p1.x - p0.x, p1.y - p0.y)
    b = math.hypot(p2.x - p1.x, p2.y - p1.y)
    c = math.hypot(p2.x - p0.x, p2.y - p0.y)
    denom = a * b * c
    if denom <= 1e-9:
        return 0.0
    twice_area = abs((p1.x - p0.x) * (p2.y - p0.y) - (p1.y - p0.y) * (p2.x - p0.x))
    return min(1.0, (2.0 * twice_area) / denom)


def evaluate_trajectory(trajectory: Trajectory) -> KinematicMetrics:
    """Compute smoothness, curvature, submovement, and efficiency metrics for ``trajectory``."""
    if not isinstance(trajectory, Trajectory):
        raise ValueError("trajectory must be Trajectory")

    samples = trajectory.samples
    start = trajectory.request.start
    end = trajectory.request.end
    duration_s = trajectory.request.duration_s

    dx_chord = end.x - start.x
    dy_chord = end.y - start.y
    chord_length = math.hypot(dx_chord, dy_chord)
    tx = (dx_chord / chord_length) if chord_length > 1e-12 else 0.0
    ty = (dy_chord / chord_length) if chord_length > 1e-12 else 0.0

    path_length = 0.0
    speeds: list[float] = []
    speed_times: list[float] = []
    vel_vecs: list[tuple[float, float, float]] = []

    for a, b in zip(samples, samples[1:]):
        dt = b.at_s - a.at_s
        ds = math.hypot(b.position.x - a.position.x, b.position.y - a.position.y)
        path_length += ds
        v = ds / dt if dt > 1e-12 else 0.0
        speeds.append(v)
        t_mid = 0.5 * (a.at_s + b.at_s)
        speed_times.append(t_mid)
        vel_vecs.append(((b.position.x - a.position.x) / dt, (b.position.y - a.position.y) / dt, t_mid))

    path_efficiency = (path_length / chord_length) if chord_length > 1e-12 else 1.0
    mean_speed = (path_length / duration_s) if duration_s > 1e-12 else 0.0

    if speeds:
        peak_idx = max(range(len(speeds)), key=lambda idx: speeds[idx])
        peak_speed = speeds[peak_idx]
        peak_speed_time_ratio = (speed_times[peak_idx] / duration_s) if (duration_s > 1e-12 and peak_speed > 0.0) else 0.0
    else:
        peak_speed = 0.0
        peak_speed_time_ratio = 0.0

    # Lateral deviation & longitudinal overshoot relative to chord.
    max_lateral = 0.0
    overshoot_px = 0.0
    if chord_length > 1e-12:
        for s in samples:
            rx = s.position.x - start.x
            ry = s.position.y - start.y
            along = rx * tx + ry * ty
            lat = abs(rx * (-ty) + ry * tx)
            if lat > max_lateral:
                max_lateral = lat
            if along > chord_length:
                overshoot_px = max(overshoot_px, along - chord_length)

    # Discrete Menger curvature across interior triples.
    peak_curvature = 0.0
    for i in range(1, len(samples) - 1):
        k = _menger_curvature(samples[i - 1].position, samples[i].position, samples[i + 1].position)
        if k > peak_curvature:
            peak_curvature = k

    # Count distinct submovement speed peaks above 15% of peak speed.
    submovement_peaks = 0
    if peak_speed > 1e-9:
        threshold = 0.15 * peak_speed
        if len(speeds) == 1:
            submovement_peaks = 1
        else:
            for idx in range(len(speeds)):
                left_ok = idx == 0 or speeds[idx] >= speeds[idx - 1]
                right_ok = idx == len(speeds) - 1 or speeds[idx] > speeds[idx + 1]
                if left_ok and right_ok and speeds[idx] >= threshold:
                    submovement_peaks += 1

    # Log dimensionless jerk (Hogan & Sternad smoothness metric).
    ldj = 0.0
    if path_length > 1e-9 and duration_s > 1e-9 and len(vel_vecs) >= 4:
        acc_vecs: list[tuple[float, float, float]] = []
        for (vx0, vy0, t0), (vx1, vy1, t1) in zip(vel_vecs, vel_vecs[1:]):
            dt = t1 - t0
            if dt > 1e-12:
                acc_vecs.append(((vx1 - vx0) / dt, (vy1 - vy0) / dt, 0.5 * (t0 + t1)))
        jerk_sq_integral = 0.0
        for (ax0, ay0, t0), (ax1, ay1, t1) in zip(acc_vecs, acc_vecs[1:]):
            dt = t1 - t0
            if dt > 1e-12:
                jx = (ax1 - ax0) / dt
                jy = (ay1 - ay0) / dt
                jerk_sq_integral += (jx * jx + jy * jy) * dt
        dj = ((duration_s ** 5) / (path_length ** 2)) * jerk_sq_integral
        if dj > 0.0:
            ldj = -math.log(max(dj, 1e-12))

    return KinematicMetrics(
        chord_length=chord_length,
        path_length=path_length,
        path_efficiency=path_efficiency,
        duration_s=duration_s,
        peak_speed=peak_speed,
        mean_speed=mean_speed,
        peak_speed_time_ratio=peak_speed_time_ratio,
        log_dimensionless_jerk=ldj,
        max_lateral_deviation=max_lateral,
        overshoot_px=overshoot_px,
        peak_curvature=peak_curvature,
        submovement_peaks=submovement_peaks,
    )


def reparameterize_by_curvature(
    samples: tuple[TimedPoint, ...],
    request: MotionRequest,
    *,
    coupling: float = 0.33,
    curvature_gain: float = 12.0,
) -> tuple[TimedPoint, ...]:
    """Apply two-thirds power-law timing modulation so high-curvature bends slow down smoothly.

    Preserves exact start/end positions, original monotonic timestamps, and
    ``request.bounds`` containment.
    """
    beta = _check_range(coupling, 0.0, 0.5, "coupling")
    gain = _check_range(curvature_gain, 0.0, 100.0, "curvature_gain")
    if beta == 0.0 or gain == 0.0 or len(samples) <= 3:
        return samples

    n = len(samples)
    scales: list[float] = [1.0] * n
    for i in range(1, n - 1):
        kappa = _menger_curvature(samples[i - 1].position, samples[i].position, samples[i + 1].position)
        scales[i] = (1.0 + gain * kappa) ** beta

    warped_times: list[float] = [0.0]
    for i in range(1, n):
        dt = samples[i].at_s - samples[i - 1].at_s
        avg_scale = 0.5 * (scales[i - 1] + scales[i])
        warped_times.append(warped_times[-1] + max(1e-12, dt * avg_scale))

    total_warped = warped_times[-1]
    if total_warped <= 1e-12:
        return samples

    scale_to_dur = request.duration_s / total_warped
    norm_times = [t * scale_to_dur for t in warped_times]
    norm_times[-1] = request.duration_s

    out: list[TimedPoint] = [samples[0]]
    for i in range(1, n - 1):
        target_t = samples[i].at_s
        idx = bisect_right(norm_times, target_t)
        if idx <= 0:
            pos = samples[0].position
        elif idx >= n:
            pos = samples[-1].position
        else:
            t0 = norm_times[idx - 1]
            t1 = norm_times[idx]
            span = t1 - t0
            alpha = (target_t - t0) / span if span > 1e-12 else 0.0
            p0 = samples[idx - 1].position
            p1 = samples[idx].position
            pos = _clamp_to_bounds(
                p0.x + (p1.x - p0.x) * alpha,
                p0.y + (p1.y - p0.y) * alpha,
                request.bounds,
            )
        out.append(TimedPoint(target_t, pos))
    out.append(samples[-1])
    return tuple(out)
