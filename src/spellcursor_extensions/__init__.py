"""First-party, shipped extension composition (not user package discovery).

Keep default application choice and app-specific policy here, outside Spellcursor core.
No user directories, entry points, environment variables or network are loaded.
"""
from .discord import DiscordMessageAdapter

DEFAULT_MESSAGE_ADAPTER = 'discord'


def bundled_message_adapters():
    return (DiscordMessageAdapter(),)
