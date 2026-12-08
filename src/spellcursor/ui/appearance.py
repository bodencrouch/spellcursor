"""The prototype and native overlay consume the same wrap appearance contract."""
import json
from pathlib import Path

APPEARANCE = json.loads((Path(__file__).resolve().parent.parent / 'assets' / 'wrap.json').read_text(encoding='utf-8'))
