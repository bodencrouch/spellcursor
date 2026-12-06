# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Opt-in entry-point discovery for independent ``TrajectoryPlanner`` extensions.

``discover_planners()`` inspects installed distribution metadata only.
``load_planner()`` imports and executes unsandboxed third-party Python code
strictly on explicit caller invocation and supports distribution allowlisting.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from importlib import metadata
from typing import Any

from .pointer_planner import TrajectoryPlanner

PLANNER_ENTRY_POINT_GROUP = "spellcursor.planners"


@dataclass(frozen=True, slots=True)
class PlannerEntryPoint:
    """Metadata descriptor for an installed planner entry point (unloaded)."""

    name: str
    value: str
    distribution: str | None = None


def _select_planner_eps() -> tuple[metadata.EntryPoint, ...]:
    eps = metadata.entry_points()
    if hasattr(eps, "select"):
        return tuple(eps.select(group=PLANNER_ENTRY_POINT_GROUP))
    return tuple(eps.get(PLANNER_ENTRY_POINT_GROUP, ()))  # pragma: no cover


def discover_planners() -> tuple[PlannerEntryPoint, ...]:
    """List installed planner entry points without importing or executing plugin code."""
    try:
        from spellcursor_sdk.registry import discover_planners as _sdk_discover  # type: ignore[import-not-found]
        return tuple(
            PlannerEntryPoint(info.name, info.value, info.distribution)
            for info in _sdk_discover()
        )
    except ImportError:
        entries = [
            PlannerEntryPoint(
                name=ep.name,
                value=ep.value,
                distribution=ep.dist.name if getattr(ep, "dist", None) is not None else None,
            )
            for ep in _select_planner_eps()
        ]
        entries.sort(key=lambda item: (item.name, item.value))
        return tuple(entries)


def load_planner(
    name: str,
    *args: Any,
    allowed_distributions: Collection[str] | None = None,
    **kwargs: Any,
) -> TrajectoryPlanner:
    """Explicitly load and instantiate a named ``spellcursor.planners`` entry point."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("planner name must be a non-empty string")
    try:
        from spellcursor_sdk.registry import load_planner as _sdk_load  # type: ignore[import-not-found]
        return _sdk_load(name, *args, allowed_distributions=allowed_distributions, **kwargs)
    except ImportError:
        matches = [ep for ep in _select_planner_eps() if ep.name == name]
        if not matches:
            raise LookupError(f"no planner entry point named {name!r} in group {PLANNER_ENTRY_POINT_GROUP!r}")
        ep = matches[0]
        dist_name = ep.dist.name if getattr(ep, "dist", None) is not None else None
        if allowed_distributions is not None and dist_name not in allowed_distributions:
            raise PermissionError(f"planner {name!r} distribution {dist_name!r} is not in allowed_distributions")
        target = ep.load()
        instance = target(*args, **kwargs) if callable(target) else target
        if not callable(getattr(instance, "plan", None)):
            raise TypeError(f"planner {name!r} does not implement plan(MotionRequest)")
        return instance


__all__ = [
    "PLANNER_ENTRY_POINT_GROUP",
    "PlannerEntryPoint",
    "discover_planners",
    "load_planner",
]
