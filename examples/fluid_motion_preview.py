"""Preview fluid trajectory synthesis without touching any input device."""

from __future__ import annotations

import math

from spellcursor.pointer_planner import MotionRequest, MotionSession, Point, ScreenBounds
from spellcursor_extensions.fluid_motion import FluidMotionPlanner, MotionProfile


def main() -> int:
    bounds = ScreenBounds(0, 0, 1919, 1079)
    request = MotionRequest(Point(120, 820), Point(1340, 260), bounds, duration_s=0.45)
    planner = FluidMotionPlanner(MotionProfile.balanced(seed=42))
    trajectory = planner.plan(request)

    dx = request.end.x - request.start.x
    dy = request.end.y - request.start.y
    chord = math.hypot(dx, dy)
    max_deviation = 0.0
    for sample in trajectory.samples:
        px = sample.position.x - request.start.x
        py = sample.position.y - request.start.y
        deviation = abs(px * dy - py * dx) / chord if chord > 0 else 0.0
        max_deviation = max(max_deviation, deviation)

    session = MotionSession(trajectory)
    emitted = 0
    step = 0.0
    while step <= request.duration_s + 1e-9:
        if session.poll(step) is not None:
            emitted += 1
        step += request.sample_interval_s

    print(
        f"FluidMotionPlanner preview: samples={len(trajectory.samples)}, "
        f"polled={emitted}, duration={request.duration_s:.3f}s, "
        f"max_arc={max_deviation:.2f}px, state={session.state.value}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
