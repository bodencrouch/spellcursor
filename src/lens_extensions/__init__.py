"""First-party, shipped extension composition (not user package discovery).

Keep default application choice and app-specific policy here, outside Lens core.
No user directories, entry points, environment variables or network are loaded.
"""
from .discord import DiscordMessageAdapter

DEFAULT_MESSAGE_ADAPTER = 'discord'


def bundled_message_adapters():
    return (DiscordMessageAdapter(),)

# Shipped namespace reservations belong to the distribution, not the host.
RESERVED_PACKAGE_IDS = frozenset({'lens.accessibility', 'lens.discord'})
RESERVED_ACTION_IDS = frozenset({'lens.accessibility.open-tools',
    'lens.discord.message-notes', 'lens.discord.copy-selected', 'lens.discord.export-selected'})
