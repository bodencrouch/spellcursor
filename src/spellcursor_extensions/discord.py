"""Discord's shipped provider: declarative app policy, with a Python author API."""
import json
from pathlib import Path
from spellcursor.message_adapters import DeclarativeMessageAdapter


class DiscordMessageAdapter(DeclarativeMessageAdapter):
    def __init__(self):
        manifest = Path(__file__).parent / 'bundled/extensions/spellcursor.discord/manifest.json'
        super().__init__(json.loads(manifest.read_text())['message_provider'])
