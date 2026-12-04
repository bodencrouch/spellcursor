"""Unit and integration tests for the fluid motion trajectory planner extension."""

from __future__ import annotations

from dataclasses import replace
import math
import random
import unittest

from spellcursor.desktop_input import Capabilities, Capability, CoordinateSpace
from spellcursor.pointer_movement import MovementState, PointerMovement
from spellcursor.pointer_planner import (
    MAX_DURATION_S,
    MAX_SAMPLES,
    MIN_DURATION_S,
    MotionRequest,
    MotionSession,
    MotionState,
    Point,
    ReferencePlanner,
    ScreenBounds,
    TimedPoint,
)
from spellcursor_extensions import (
    FluidMotionController,
    FluidMotionPlanner,
    MotionProfile,
    TargetRegion,
    bundled_motion_planners,
)


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.on_sleep = None

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(seconds, 0.000001)
        if self.on_sleep is not None:
            self.on_sleep()


class _Backend:
    def __init__(self) -> None:
        self.moves: list[object] = []
        self.on_move = None

    def capabilities(self) -> Capabilities:
        return Capabilities(
            frozenset([Capability.POINTER]),
            frozenset([CoordinateSpace.DESKTOP_LOGICAL]),
        )

    def move(self, point) -> None:
        self.moves.append(point)
        if self.on_move is not None:
            self.on_move()


class FluidMotionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bounds = ScreenBounds(0, 0, 1919, 1079)
        self.request = MotionRequest(Point(100, 800), Point(1400, 220), self.bounds, duration_s=0.45)

    def test_bundled_registry_exposes_fluid_planner(self) -> None:
        planners = bundled_motion_planners()
        self.assertIn("fluid", planners)
        self.assertIs(planners["fluid"], FluidMotionPlanner)

    def test_exact_endpoints_increasing_times_and_bounds(self) -> None:
        for preset in (
            MotionProfile.balanced(seed=11),
            MotionProfile.crisp(seed=11),
            MotionProfile.relaxed(seed=11),
        ):
            with self.subTest(preset=preset):
                planner = FluidMotionPlanner(preset)
                traj = planner.plan(self.request)
                self.assertEqual(traj.samples[0], TimedPoint(0.0, self.request.start))
                self.assertEqual(traj.samples[-1], TimedPoint(self.request.duration_s, self.request.end))
                self.assertGreaterEqual(len(traj.samples), 2)
                self.assertLessEqual(len(traj.samples), MAX_SAMPLES)
                for a, b in zip(traj.samples, traj.samples[1:]):
                    self.assertLess(a.at_s, b.at_s)
                    self.assertTrue(self.bounds.contains(b.position))

    def test_curvature_differs_from_straight_reference(self) -> None:
        fluid = FluidMotionPlanner(MotionProfile.balanced(seed=5)).plan(self.request)
        straight = ReferencePlanner().plan(self.request)
        dx = self.request.end.x - self.request.start.x
        dy = self.request.end.y - self.request.start.y
        chord = math.hypot(dx, dy)
        max_fluid = max(
            abs((s.position.x - self.request.start.x) * dy - (s.position.y - self.request.start.y) * dx) / chord
            for s in fluid.samples
        )
        max_straight = max(
            abs((s.position.x - self.request.start.x) * dy - (s.position.y - self.request.start.y) * dx) / chord
            for s in straight.samples
        )
        self.assertLess(max_straight, 1e-6)
        self.assertGreater(max_fluid, 3.0)

    def test_smooth_acceleration_and_deceleration_envelope(self) -> None:
        req = replace(self.request, duration_s=0.6, sample_interval_s=0.01)
        traj = FluidMotionPlanner(MotionProfile.balanced(seed=17)).plan(req)
        speeds = [
            math.hypot(b.position.x - a.position.x, b.position.y - a.position.y) / (b.at_s - a.at_s)
            for a, b in zip(traj.samples, traj.samples[1:])
        ]
        peak = max(speeds)
        self.assertLess(speeds[0], peak * 0.25)
        self.assertLess(speeds[-1], peak * 0.25)

    def test_seeded_deterministic_and_unseeded_varied(self) -> None:
        seeded = FluidMotionPlanner(MotionProfile.balanced(seed=99))
        self.assertEqual(seeded.plan(self.request), seeded.plan(self.request))

        unseeded = FluidMotionPlanner(MotionProfile.balanced(seed=None))
        t1 = unseeded.plan(self.request)
        t2 = unseeded.plan(self.request)
        self.assertNotEqual(t1.samples, t2.samples)

    def test_randomized_requests_and_edge_durations(self) -> None:
        rng = random.Random(2026)
        bounds = ScreenBounds(-2000, -1000, 2000, 1000)
        planner = FluidMotionPlanner(MotionProfile.relaxed(seed=31))

        # Stationary and minimum/maximum duration bounds
        stationary = MotionRequest(Point(-12, 34), Point(-12, 34), ScreenBounds(-12, 34, -12, 34))
        self.assertTrue(all(s.position == stationary.start for s in planner.plan(stationary).samples))
        self.assertEqual(len(planner.plan(replace(self.request, duration_s=MIN_DURATION_S)).samples), 2)
        max_traj = planner.plan(replace(self.request, duration_s=MAX_DURATION_S, sample_interval_s=0.001))
        self.assertEqual(len(max_traj.samples), MAX_SAMPLES)

        for _ in range(150):
            a = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            b = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            req = MotionRequest(a, b, bounds, rng.uniform(MIN_DURATION_S, MAX_DURATION_S), 0.02)
            traj = planner.plan(req)
            self.assertEqual(traj.samples[0].position, a)
            self.assertEqual(traj.samples[-1].position, b)
            self.assertTrue(all(bounds.contains(s.position) for s in traj.samples))

    def test_target_region_sampling_and_fitts_duration(self) -> None:
        profile = MotionProfile.balanced(seed=13)
        short_dur = profile.estimate_duration_s(80.0, 64.0)
        long_dur = profile.estimate_duration_s(1200.0, 16.0)
        self.assertGreater(long_dur, short_dur)
        self.assertGreaterEqual(short_dur, MIN_DURATION_S)
        self.assertLessEqual(long_dur, MAX_DURATION_S)

        region = TargetRegion(900, 400, 960, 440)
        controller = FluidMotionController(FluidMotionPlanner(profile))
        traj = controller.plan_to_region(Point(100, 100), region, self.bounds)
        self.assertTrue(region.contains(traj.request.end))
        self.assertEqual(traj.samples[-1].position, traj.request.end)
        self.assertTrue(all(self.bounds.contains(s.position) for s in traj.samples))

    def test_retarget_preserves_initial_velocity_and_lands_cleanly(self) -> None:
        controller = FluidMotionController(FluidMotionPlanner(MotionProfile.balanced(seed=1)))
        current = Point(400.0, 500.0)
        velocity = (600.0, -300.0)
        new_end = Point(900.0, 250.0)
        traj = controller.retarget(current, velocity, new_end, self.bounds, duration_s=0.4, sample_interval_s=0.005)
        self.assertEqual(traj.samples[0], TimedPoint(0.0, current))
        self.assertEqual(traj.samples[-1], TimedPoint(0.4, new_end))
        self.assertTrue(all(self.bounds.contains(s.position) for s in traj.samples))

        first_step = traj.samples[1]
        vx_init = (first_step.position.x - current.x) / first_step.at_s
        vy_init = (first_step.position.y - current.y) / first_step.at_s
        self.assertGreater(vx_init, 400.0)
        self.assertLess(vy_init, -150.0)

    def test_pointer_movement_integration_complete_cancel_takeover(self) -> None:
        planner = FluidMotionPlanner(MotionProfile.balanced(seed=7))
        req = MotionRequest(Point(10, 10), Point(310, 210), self.bounds, duration_s=0.05, sample_interval_s=0.01)

        backend = _Backend()
        clock = _Clock()
        movement = PointerMovement(backend, req, space=CoordinateSpace.DESKTOP_LOGICAL, planner=planner, clock=clock)
        report = movement.run()
        self.assertEqual(report.state, MovementState.COMPLETED)
        self.assertEqual((backend.moves[-1].x, backend.moves[-1].y), (310, 210))

        # Cancellation mid-flight
        backend_cancel = _Backend()
        clock_cancel = _Clock()
        movement_cancel = PointerMovement(
            backend_cancel, req, space=CoordinateSpace.DESKTOP_LOGICAL, planner=planner, clock=clock_cancel
        )
        clock_cancel.on_sleep = movement_cancel.cancel
        self.assertEqual(movement_cancel.run().state, MovementState.CANCELLED)
        self.assertEqual(len(backend_cancel.moves), 1)

        # User takeover mid-flight
        backend_takeover = _Backend()
        clock_takeover = _Clock()
        movement_takeover = PointerMovement(
            backend_takeover, req, space=CoordinateSpace.DESKTOP_LOGICAL, planner=planner, clock=clock_takeover
        )
        clock_takeover.on_sleep = movement_takeover.user_takeover
        self.assertEqual(movement_takeover.run().state, MovementState.USER_TAKEOVER)
        self.assertEqual(len(backend_takeover.moves), 1)

        # MotionSession polling
        session = MotionSession(planner.plan(req))
        self.assertEqual(session.poll(0.0).position, req.start)
        self.assertEqual(session.poll(req.duration_s).position, req.end)
        self.assertEqual(session.state, MotionState.COMPLETED)

    def test_rejects_invalid_inputs(self) -> None:
        for kwargs in (
            {"curvature": -0.1},
            {"curvature": 0.5},
            {"anisotropy": math.nan},
            {"overshoot_ratio": 0.2},
            {"corrective_phase": -0.01},
            {"micro_variation": 0.1},
            {"asymmetry": 0.5},
            {"fitts_a_s": math.inf},
            {"seed": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                MotionProfile(**kwargs)

        with self.assertRaises(ValueError):
            MotionProfile().estimate_duration_s(-1.0, 10.0)
        with self.assertRaises(ValueError):
            MotionProfile().estimate_duration_s(10.0, 0.0)
        with self.assertRaises(ValueError):
            TargetRegion(10, 0, 5, 10)
        with self.assertRaises(ValueError):
            FluidMotionPlanner("bad")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            FluidMotionPlanner().plan("bad")  # type: ignore[arg-type]

        controller = FluidMotionController()
        with self.assertRaises(ValueError):
            controller.build_request(Point(0, 0), TargetRegion(1900, 1000, 1950, 1050), self.bounds)
        with self.assertRaises(ValueError):
            controller.retarget(Point(0, 0), (math.nan, 0.0), Point(10, 10), self.bounds, 0.2)


if __name__ == "__main__":
    unittest.main()
