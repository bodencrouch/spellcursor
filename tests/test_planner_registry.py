# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Tests for opt-in planner entry-point discovery using isolated mock entry points."""

from __future__ import annotations

from importlib import metadata
import unittest
from unittest.mock import patch

from spellcursor.planner_registry import (
    PLANNER_ENTRY_POINT_GROUP,
    PlannerEntryPoint,
    discover_planners,
    load_planner,
)
from spellcursor.pointer_planner import (
    MotionRequest,
    MotionSession,
    MotionState,
    Point,
    ReferencePlanner,
    ScreenBounds,
    TimedPoint,
    Trajectory,
)


class _SampleThirdPartyPlanner:
    def plan(self, request: MotionRequest) -> Trajectory:
        mid = Point(
            (request.start.x + request.end.x) * 0.5,
            (request.start.y + request.end.y) * 0.5,
        )
        return Trajectory(
            request,
            (
                TimedPoint(0.0, request.start),
                TimedPoint(request.duration_s * 0.5, mid),
                TimedPoint(request.duration_s, request.end),
            ),
        )


class _FakeEntryPoint:
    def __init__(self, name: str, value: str, obj) -> None:
        self.name = name
        self.value = value
        self._obj = obj
        self.dist = type("_Dist", (), {"name": "third-party-addon"})()

    def load(self):
        return self._obj


class _FakeEntryPoints:
    def __init__(self, entries: list[_FakeEntryPoint]) -> None:
        self._entries = entries

    def select(self, *, group: str):
        if group == PLANNER_ENTRY_POINT_GROUP:
            return tuple(self._entries)
        return ()


class PlannerRegistryTests(unittest.TestCase):
    def test_discover_and_load_third_party_planner(self) -> None:
        fake = _FakeEntryPoints([
            _FakeEntryPoint("custom", "addon.mod:Planner", _SampleThirdPartyPlanner),
            _FakeEntryPoint("baseline", "spellcursor.pointer_planner:ReferencePlanner", ReferencePlanner),
        ])
        with patch.object(metadata, "entry_points", return_value=fake):
            discovered = discover_planners()
            self.assertEqual(
                discovered,
                (
                    PlannerEntryPoint("baseline", "spellcursor.pointer_planner:ReferencePlanner", "third-party-addon"),
                    PlannerEntryPoint("custom", "addon.mod:Planner", "third-party-addon"),
                ),
            )
            planner = load_planner("custom")
            self.assertIsInstance(planner, _SampleThirdPartyPlanner)

            req = MotionRequest(Point(0, 0), Point(100, 50), ScreenBounds(0, 0, 500, 500), duration_s=0.1)
            traj = planner.plan(req)
            session = MotionSession(traj)
            self.assertEqual(session.poll(0.0).position, Point(0, 0))
            self.assertEqual(session.poll(0.05).position, Point(50, 25))
            self.assertEqual(session.poll(0.1).position, Point(100, 50))
            self.assertEqual(session.state, MotionState.COMPLETED)

    def test_rejects_missing_or_invalid_planner_entry_points(self) -> None:
        fake = _FakeEntryPoints([
            _FakeEntryPoint("invalid", "addon.mod:NotAPlanner", object),
        ])
        with patch.object(metadata, "entry_points", return_value=fake):
            with self.assertRaises(ValueError):
                load_planner("")
            with self.assertRaises(LookupError):
                load_planner("nonexistent")
            with self.assertRaises(TypeError):
                load_planner("invalid")

    def test_allowed_distributions_allowlist(self) -> None:
        loaded = {"loaded": False}

        class _GuardedEP(_FakeEntryPoint):
            def load(self):
                loaded["loaded"] = True
                return super().load()

        fake = _FakeEntryPoints([
            _GuardedEP("custom", "addon.mod:Planner", _SampleThirdPartyPlanner),
        ])
        with patch.object(metadata, "entry_points", return_value=fake):
            with self.assertRaises(PermissionError):
                load_planner("custom", allowed_distributions=("other-pkg",))
            self.assertFalse(loaded["loaded"])

            planner = load_planner("custom", allowed_distributions=("third-party-addon",))
            self.assertIsInstance(planner, _SampleThirdPartyPlanner)
            self.assertTrue(loaded["loaded"])


if __name__ == "__main__":
    unittest.main()
