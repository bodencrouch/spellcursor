"""Compatibility launcher; live implementation ships in the spellcursor package."""
from spellcursor.ui.live_overlay import RegionPicker, LiveSpellcursor, main

if __name__ == '__main__':
    raise SystemExit(main())
