# Fluid Motion Extension

`spellcursor_extensions.fluid_motion` is a pure-Python trajectory planning extension for producing smooth, fluid cursor motion through Spellcursor's `TrajectoryPlanner` contract.

It provides six composable planning strategies together with curvature-aware timing coupling, persistent session dynamics, multi-waypoint chaining, and kinematic evaluation metrics.

## Scope

This module performs coordinate and timing synthesis only. It does not move the system pointer, attach to desktop sessions, or request input permissions.

## Planners

- `FluidMotionPlanner` (`MotionProfile`): Skewed minimum-jerk progression with heading-dependent curvature, smooth terminal settling, and tapered harmonic micro-variation. Includes `balanced()`, `crisp()`, and `relaxed()` presets plus `estimate_duration_s(distance, target_width)`.
- `SigmaLognormalPlanner` (`SigmaLognormalConfig`): Superimposes overlapping circular-arc lognormal submovements (primary impulse plus corrective settling) with two-thirds power-law curvature timing coupling.
- `ForceFieldPlanner` (`ForceFieldConfig`): Particle-dynamics stepping under directional attraction and damped orthogonal drift, resampled onto the requested monotonic timing grid.
- `SplineMotionPlanner` (`SplineConfig`): Adaptive multi-control-point Bézier spline evaluated via de Casteljau subdivision and paced along arc length using a normalized Gaussian velocity envelope.
- `BankMotionPlanner` (`TrajectoryBank`, `BankConfig`): Indexes recorded `(x, y, at_s)` strokes in canonical unit-chord space by distance bucket and 8-way heading octant, ranks K-nearest candidates (`match_top_k`) and morphs them via Dirichlet simplex blending with curvature coupling, supports outlier filtering and JSON persistence, and falls back to `FluidMotionPlanner` when no match exists.
- `HybridMotionPlanner`: Blends `BankMotionPlanner` contour character with continuous kinematic synthesis (`FluidMotionPlanner` or another `TrajectoryPlanner`).

## Session State, Waypoints & Kinematic Metrics

- `TargetRegion`: Inclusive target rectangle for projected width estimation and interior landing-point sampling.
- `SessionState`: Maintains bounded mean-reverting Ornstein-Uhlenbeck tempo and curvature scales across sequential strokes.
- `FluidMotionController`: Wraps any `TrajectoryPlanner` and optional `SessionState` for region-targeted planning (`plan_to_region`), C² quintic Hermite multi-waypoint chaining (`plan_waypoints`), and velocity-preserving mid-flight redirection (`retarget`).
- `reparameterize_by_curvature`: Applies two-thirds power-law timing modulation to slow smoothly through high-curvature bends.
- `evaluate_trajectory` → `KinematicMetrics`: Reports chord/path length, path efficiency, peak/mean speed, peak speed time ratio, log dimensionless jerk, lateral deviation, overshoot, peak curvature, and submovement peak count.

## Usage

```python
from spellcursor.pointer_planner import MotionRequest, MotionSession, Point, ScreenBounds
from spellcursor_extensions.fluid_motion import (
    BankConfig,
    BankMotionPlanner,
    FluidMotionController,
    HybridMotionPlanner,
    SessionState,
    SigmaLognormalConfig,
    SigmaLognormalPlanner,
    TrajectoryBank,
    evaluate_trajectory,
)

bounds = ScreenBounds(0, 0, 1919, 1079)
request = MotionRequest(Point(120, 820), Point(1340, 260), bounds, duration_s=0.45)

traj = SigmaLognormalPlanner(SigmaLognormalConfig.balanced(seed=42)).plan(request)
metrics = evaluate_trajectory(traj)

bank = TrajectoryBank.populate_synthetic(64, seed=42)
hybrid = HybridMotionPlanner(BankMotionPlanner(bank, BankConfig(seed=42))).plan(request)

controller = FluidMotionController(session=SessionState(seed=42))
segments = controller.plan_waypoints(
    (Point(120, 820), Point(600, 560), Point(1340, 260)),
    bounds,
)

session = MotionSession(traj)
```

Any of these planners can be passed directly as `planner=...` to `spellcursor.pointer_movement.PointerMovement`.
