"""Preview fluid trajectory planners without touching any input device."""

from __future__ import annotations

import math

from spellcursor.pointer_planner import MotionRequest, MotionSession, Point, ScreenBounds
from spellcursor_extensions.fluid_motion import (
    BankConfig,
    BankMotionPlanner,
    FluidMotionPlanner,
    ForceFieldConfig,
    ForceFieldPlanner,
    HybridMotionPlanner,
    MotionProfile,
    SplineConfig,
    SplineMotionPlanner,
    TrajectoryBank,
)


def _summarize(name: str, planner, request: MotionRequest) -> None:
    trajectory = planner.plan(request)
    dx = request.end.x - request.start.x
    dy = request.end.y - request.start.y
    chord = math.hypot(dx, dy)
    max_arc = 0.0
    for sample in trajectory.samples:
        px = sample.position.x - request.start.x
        py = sample.position.y - request.start.y
        deviation = abs(px * dy - py * dx) / chord if chord > 0 else 0.0
        max_arc = max(max_arc, deviation)

    session = MotionSession(trajectory)
    emitted = 0
    step = 0.0
    while step <= request.duration_s + 1e-9:
        if session.poll(step) is not None:
            emitted += 1
        step += request.sample_interval_s

    print(
        f"{name}: samples={len(trajectory.samples)}, polled={emitted}, "
        f"duration={request.duration_s:.3f}s, max_arc={max_arc:.2f}px, state={session.state.value}"
    )


def main() -> int:
    bounds = ScreenBounds(0, 0, 1919, 1079)
    request = MotionRequest(Point(120, 820), Point(1340, 260), bounds, duration_s=0.45)

    bank = TrajectoryBank.populate_synthetic(64, seed=42)
    bank_planner = BankMotionPlanner(bank, BankConfig(seed=42))

    planners = (
        ("FluidMotionPlanner", FluidMotionPlanner(MotionProfile.balanced(seed=42))),
        ("ForceFieldPlanner", ForceFieldPlanner(ForceFieldConfig.balanced(seed=42))),
        ("SplineMotionPlanner", SplineMotionPlanner(SplineConfig.balanced(seed=42))),
        ("BankMotionPlanner", bank_planner),
        ("HybridMotionPlanner", HybridMotionPlanner(bank_planner)),
    )
    for name, planner in planners:
        _summarize(name, planner, request)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
