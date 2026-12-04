"""Preview fluid trajectory planners without touching any input device."""

from __future__ import annotations

from spellcursor.pointer_planner import MotionRequest, MotionSession, Point, ScreenBounds
from spellcursor_extensions.fluid_motion import (
    BankConfig,
    BankMotionPlanner,
    FluidMotionController,
    FluidMotionPlanner,
    ForceFieldConfig,
    ForceFieldPlanner,
    HybridMotionPlanner,
    MotionProfile,
    SessionState,
    SigmaLognormalConfig,
    SigmaLognormalPlanner,
    SplineConfig,
    SplineMotionPlanner,
    TrajectoryBank,
    evaluate_trajectory,
)


def _summarize(name: str, planner, request: MotionRequest) -> None:
    trajectory = planner.plan(request)
    metrics = evaluate_trajectory(trajectory)

    session = MotionSession(trajectory)
    emitted = 0
    step = 0.0
    while step <= request.duration_s + 1e-9:
        if session.poll(step) is not None:
            emitted += 1
        step += request.sample_interval_s

    print(
        f"{name}: samples={len(trajectory.samples)}, polled={emitted}, "
        f"max_arc={metrics.max_lateral_deviation:.2f}px, "
        f"peak_t={metrics.peak_speed_time_ratio:.2f}, "
        f"ldj={metrics.log_dimensionless_jerk:.2f}, "
        f"peaks={metrics.submovement_peaks}, state={session.state.value}"
    )


def main() -> int:
    bounds = ScreenBounds(0, 0, 1919, 1079)
    request = MotionRequest(Point(120, 820), Point(1340, 260), bounds, duration_s=0.45)

    bank = TrajectoryBank.populate_synthetic(64, seed=42)
    bank_planner = BankMotionPlanner(bank, BankConfig(seed=42))

    planners = (
        ("FluidMotionPlanner", FluidMotionPlanner(MotionProfile.balanced(seed=42))),
        ("SigmaLognormalPlanner", SigmaLognormalPlanner(SigmaLognormalConfig.balanced(seed=42))),
        ("ForceFieldPlanner", ForceFieldPlanner(ForceFieldConfig.balanced(seed=42))),
        ("SplineMotionPlanner", SplineMotionPlanner(SplineConfig.balanced(seed=42))),
        ("BankMotionPlanner", bank_planner),
        ("HybridMotionPlanner", HybridMotionPlanner(bank_planner)),
    )
    for name, planner in planners:
        _summarize(name, planner, request)

    controller = FluidMotionController(
        SigmaLognormalPlanner(SigmaLognormalConfig.balanced(seed=42)),
        session=SessionState(seed=42),
    )
    chain = controller.plan_waypoints(
        (Point(120, 820), Point(540, 610), Point(980, 390), Point(1340, 260)),
        bounds,
    )
    print(f"WaypointChain: segments={len(chain)}, stroke_count={controller.session.stroke_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
