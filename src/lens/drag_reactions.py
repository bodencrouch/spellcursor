"""Pure, fail-closed matching for declarative drag feedback.

Point probes do not establish an application identity. Never borrow the
catalog's message-capture app identity for a control under the pointer.
"""
import math


def validated_target(value):
    """Copy the bounded fields the UI consumes, or reject the entire probe."""
    if not isinstance(value, dict):
        return None
    result = {}
    for field in ('role', 'name', 'description'):
        text = value.get(field, '')
        if not isinstance(text, str) or len(text) > 4096:
            return None
        if any(ord(c) < 32 and c not in '\n\t' for c in text):
            return None
        result[field] = text
    bounds = value.get('bounds')
    if not isinstance(bounds, (list, tuple)) or len(bounds) != 4:
        return None
    if any(type(n) not in (int, float) or abs(n) > 10_000_000
           or not math.isfinite(n) for n in bounds):
        return None
    if bounds[2] <= 0 or bounds[3] <= 0:
        return None
    result['bounds'] = list(bounds)
    if 'point' in value:
        point = value['point']
        if (not isinstance(point, (tuple, list)) or len(point) != 2
                or any(type(n) is not int or abs(n) > 10_000_000 for n in point)):
            return None
        result['point'] = tuple(point)
    return result


def matching_reactions(catalog, target, *, hidden=(), order=()):
    """Return role-only matches; app-scoped packages need a future trusted ID.

    Metadata influences presentation only. Matching never runs a workflow.
    """
    target = validated_target(target)
    if target is None:
        return ()
    role = target['role'].strip().casefold()
    matches = [action for package in catalog.packages
               if not package.supported_apps
               and package.platform_status(catalog.platform) != 'incompatible'
               for action in package.actions
               if action.id not in hidden and role in action.target_roles
               and action.reaction_label]
    positions = {key: i for i, key in enumerate(order)}
    return tuple(sorted(matches, key=lambda action: (
        positions.get(action.id, len(positions)), action.id)))
