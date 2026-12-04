"""First-party, shipped extension composition (not user package discovery).

Keep default application choice and app-specific policy here, outside Spellcursor core.
No user directories, entry points, environment variables or network are loaded.
"""
from .discord import DiscordMessageAdapter
from .fluid_motion import (
    FluidMotionController,
    FluidMotionPlanner,
    MotionProfile,
    TargetRegion,
)

DEFAULT_MESSAGE_ADAPTER = 'discord'


def bundled_message_adapters():
    return (DiscordMessageAdapter(),)


def bundled_motion_planners():
    return {'fluid': FluidMotionPlanner}

# Shipped namespace reservations belong to the distribution, not the host.
RESERVED_PACKAGE_IDS = frozenset({'spellcursor.accessibility', 'spellcursor.discord'})
RESERVED_ACTION_IDS = frozenset({'spellcursor.accessibility.open-tools',
    'spellcursor.discord.message-notes', 'spellcursor.discord.copy-selected', 'spellcursor.discord.export-selected'})
