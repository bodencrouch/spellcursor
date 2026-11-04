"""Compatibility launcher; implementation ships in the lens package."""
from lens.frozen_overlay import FrozenImageTarget, FrozenLens, FloatingPortalLens, main

if __name__ == '__main__':
    raise SystemExit(main())
