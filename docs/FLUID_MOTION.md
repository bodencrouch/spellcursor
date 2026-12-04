# Fluid Motion Extension

`spellcursor_extensions.fluid_motion` is a pure-Python trajectory planning extension for producing smooth, fluid cursor motion through Spellcursor's `TrajectoryPlanner` contract.

It provides five composable planning strategies producing continuous, bounded trajectories rather than rigid straight-line interpolation.

## Scope

This module performs coordinate and timing synthesis only. It does not move the system pointer, attach to desktop sessions, or request input permissions.

## Planners

- `FluidMotionPlanner` (`MotionProfile`): Skewed minimum-jerk progression with heading-dependent curvature, smooth terminal settling, and tapered harmonic micro-variation. Includes `balanced()`, `crisp()`, and `relaxed()` presets plus `estimate_duration_s(distance, target_width)`.
- `ForceFieldPlanner` (`ForceFieldConfig`): Particle-dynamics stepping under directional attraction and damped orthogonal drift, resampled onto the requested monotonic timing grid.
- `SplineMotionPlanner` (`SplineConfig`): Adaptive multi-control-point Bézier spline evaluated via de Casteljau subdivision and paced along arc length using a normalized Gaussian velocity envelope.
- `BankMotionPlanner` (`TrajectoryBank`, `BankConfig`): Indexes recorded `(x, y, at_s)` strokes in canonical unit-chord space by distance bucket and 8-way heading octant, applies affine scaling/rotation on replay with outlier filtering and JSON persistence, and falls back to `FluidMotionPlanner` when no matching entry exists.
- `HybridMotionPlanner`: Blends `BankMotionPlanner` contour character with continuous kinematic synthesis (`FluidMotionPlanner` or another `TrajectoryPlanner`).

## Region Targeting & Retargeting

- `TargetRegion`: Inclusive target rectangle for projected width estimation and interior landing-point sampling.
- `FluidMotionController`: Wraps any `TrajectoryPlanner` for region-targeted planning (`plan_to_region`) and velocity-preserving mid-flight redirection (`retarget`).

## Usage

```python
from spellcursor.pointer_planner import MotionRequest, MotionSession, Point, ScreenBounds
from spellcursor_extensions.fluid_motion import (
    BankConfig,
    BankMotionPlanner,
    FluidMotionPlanner,
    ForceFieldPlanner,
    HybridMotionPlanner,
    MotionProfile,
    SplineMotionPlanner,
    TrajectoryBank,
)

bounds = ScreenBounds(0, 0, 1919, 1079)
request = MotionRequest(Point(120, 820), Point(1340, 260), bounds, duration_s=0.45)

fluid_traj = FluidMotionPlanner(MotionProfile.balanced(seed=42)).plan(request)
force_traj = ForceFieldPlanner().plan(request)
spline_traj = SplineMotionPlanner().plan(request)

bank = TrajectoryBank.populate_synthetic(64, seed=42)
bank_planner = BankMotionPlanner(bank, BankConfig(seed=42))
hybrid_traj = HybridMotionPlanner(bank_planner).plan(request)

session = MotionSession(hybrid_traj)
```

Any of these planners can be passed directly as `planner=...` to `spellcursor.pointer_movement.PointerMovement`.
