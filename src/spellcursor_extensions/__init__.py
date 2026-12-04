"""First-party, shipped extension composition (not user package discovery).

Keep default application choice and app-specific policy here, outside Spellcursor core.
No user directories, entry points, environment variables or network are loaded.
"""
from .discord import DiscordMessageAdapter
from .fluid_motion import (
    BankConfig,
    BankMotionPlanner,
    FluidMotionController,
    FluidMotionPlanner,
    ForceFieldConfig,
    ForceFieldPlanner,
    HybridMotionPlanner,
    KinematicMetrics,
    MotionProfile,
    NormalizedStroke,
    RecordedSample,
    SessionState,
    SigmaLognormalConfig,
    SigmaLognormalPlanner,
    SplineConfig,
    SplineMotionPlanner,
    TargetRegion,
    TrajectoryBank,
    evaluate_trajectory,
    reparameterize_by_curvature,
)

DEFAULT_MESSAGE_ADAPTER = 'discord'


def bundled_message_adapters():
    return (DiscordMessageAdapter(),)


def bundled_motion_planners():
    return {
        'fluid': FluidMotionPlanner,
        'lognormal': SigmaLognormalPlanner,
        'force_field': ForceFieldPlanner,
        'spline': SplineMotionPlanner,
        'bank': BankMotionPlanner,
        'hybrid': HybridMotionPlanner,
    }

# Shipped namespace reservations belong to the distribution, not the host.
RESERVED_PACKAGE_IDS = frozenset({'spellcursor.accessibility', 'spellcursor.discord'})
RESERVED_ACTION_IDS = frozenset({'spellcursor.accessibility.open-tools',
    'spellcursor.discord.message-notes', 'spellcursor.discord.copy-selected', 'spellcursor.discord.export-selected'})
