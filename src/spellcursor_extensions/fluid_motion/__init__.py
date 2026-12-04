"""Fluid cursor trajectory planning extension package for Spellcursor."""

from .bank import (
    DEFAULT_DISTANCE_THRESHOLDS,
    BankConfig,
    BankMotionPlanner,
    HybridMotionPlanner,
    NormalizedStroke,
    RecordedSample,
    TrajectoryBank,
    angle_to_octant,
    distance_to_bucket,
)
from .core import (
    FluidMotionController,
    FluidMotionPlanner,
    MotionProfile,
    SessionState,
    TargetRegion,
)
from .force_field import (
    ForceFieldConfig,
    ForceFieldPlanner,
)
from .kinematics import (
    KinematicMetrics,
    evaluate_trajectory,
    reparameterize_by_curvature,
)
from .lognormal import (
    SigmaLognormalConfig,
    SigmaLognormalPlanner,
)
from .spline import (
    SplineConfig,
    SplineMotionPlanner,
)

__all__ = [
    "BankConfig",
    "BankMotionPlanner",
    "DEFAULT_DISTANCE_THRESHOLDS",
    "FluidMotionController",
    "FluidMotionPlanner",
    "ForceFieldConfig",
    "ForceFieldPlanner",
    "HybridMotionPlanner",
    "KinematicMetrics",
    "MotionProfile",
    "NormalizedStroke",
    "RecordedSample",
    "SessionState",
    "SigmaLognormalConfig",
    "SigmaLognormalPlanner",
    "SplineConfig",
    "SplineMotionPlanner",
    "TargetRegion",
    "TrajectoryBank",
    "angle_to_octant",
    "distance_to_bucket",
    "evaluate_trajectory",
    "reparameterize_by_curvature",
]
