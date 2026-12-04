# Fluid Motion Extension

`spellcursor_extensions.fluid_motion` is a pure-Python trajectory planning extension for producing smooth, fluid cursor motion through Spellcursor's `TrajectoryPlanner` contract.

It synthesizes continuous bounded paths rather than straight-line segments, combining asymmetric velocity easing, directional lateral curvature, gentle terminal settling, region-aware endpoint selection, and velocity-preserving course retargeting.

## Scope

This module performs coordinate and timing synthesis only. It does not move the system pointer, attach to desktop sessions, or request input permissions.

## Components

- `MotionProfile`: Immutable parameter set (`curvature`, `anisotropy`, `overshoot_ratio`, `corrective_phase`, `micro_variation`, `asymmetry`, `fitts_a_s`, `fitts_b_s`, `seed`) with `balanced()`, `crisp()`, and `relaxed()` presets, plus `estimate_duration_s(distance, target_width)`.
- `TargetRegion`: Inclusive target rectangle for projected width estimation and interior point sampling.
- `FluidMotionPlanner`: Implements `TrajectoryPlanner.plan(MotionRequest) -> Trajectory`. Produces deterministic trajectories when `seed` is set and fresh varied curves when `seed=None`.
- `FluidMotionController`: Helper for region-targeted planning (`plan_to_region`) and smooth mid-flight course changes (`retarget`) that preserve initial velocity.

## Usage

```python
from spellcursor.pointer_planner import MotionRequest, MotionSession, Point, ScreenBounds
from spellcursor_extensions.fluid_motion import FluidMotionPlanner, MotionProfile

bounds = ScreenBounds(0, 0, 1919, 1079)
request = MotionRequest(Point(120, 820), Point(1340, 260), bounds, duration_s=0.45)

planner = FluidMotionPlanner(MotionProfile.balanced(seed=42))
trajectory = planner.plan(request)
session = MotionSession(trajectory)
```

It can also be passed directly as `planner=...` to `spellcursor.pointer_movement.PointerMovement`.
