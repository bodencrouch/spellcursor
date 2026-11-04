import math
import random
import unittest
from dataclasses import FrozenInstanceError, replace

from spellcursor.pointer_planner import (
    MAX_SAMPLES, MotionRequest, MotionSession, MotionState, Point,
    ReferencePlanner, ScreenBounds, TimedPoint, Trajectory,
)


class PointerPlannerTests(unittest.TestCase):
    def setUp(self):
        self.request = MotionRequest(Point(0, 0), Point(1919, 1079),
                                     ScreenBounds(0, 0, 1919, 1079))
        self.planner = ReferencePlanner()

    def test_exact_endpoints_and_duration(self):
        result = self.planner.plan(self.request)
        self.assertEqual(result.samples[0], TimedPoint(0, self.request.start))
        self.assertEqual(result.samples[-1], TimedPoint(.4, self.request.end))
        self.assertEqual(result, self.planner.plan(self.request))

    def test_all_samples_bounded_and_times_increasing(self):
        result = self.planner.plan(self.request)
        for a, b in zip(result.samples, result.samples[1:]):
            self.assertLess(a.at_s, b.at_s)
            self.assertLessEqual(b.at_s - a.at_s, self.request.sample_interval_s + 1e-12)
            self.assertTrue(self.request.bounds.contains(b.position))
            self.assertLessEqual(a.position.x, b.position.x)

    def test_smooth_easing_and_midpoint(self):
        result = self.planner.plan(replace(self.request, duration_s=1, sample_interval_s=.01))
        points = result.samples
        self.assertEqual(points[50].position, Point(959.5, 539.5))
        self.assertLess(points[1].position.x - points[0].position.x,
                        points[50].position.x - points[49].position.x)

    def test_stationary_and_single_pixel_bounds(self):
        request = MotionRequest(Point(-20, 5), Point(-20, 5), ScreenBounds(-20, 5, -20, 5))
        self.assertTrue(all(p.position == request.start for p in self.planner.plan(request).samples))

    def test_minimum_and_maximum_duration(self):
        self.assertEqual(len(self.planner.plan(replace(self.request, duration_s=.001)).samples), 2)
        result = self.planner.plan(replace(self.request, duration_s=10, sample_interval_s=.001))
        self.assertEqual(len(result.samples), MAX_SAMPLES)

    def test_random_requests_and_negative_coordinates(self):
        rng = random.Random(31415)
        bounds = ScreenBounds(-2000, -1000, 2000, 1000)
        for _ in range(150):
            a = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            b = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            request = MotionRequest(a, b, bounds, rng.uniform(.001, 10), .02)
            result = self.planner.plan(request)
            self.assertEqual(result.samples[-1].position, b)
            self.assertTrue(all(bounds.contains(p.position) for p in result.samples))

    def test_invalid_coordinate_values(self):
        for value in (float('nan'), float('inf'), -float('inf'), True, '2', 1_000_001, 10 ** 400):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Point(value, 0)

    def test_invalid_bounds_and_outside_endpoints(self):
        with self.assertRaises(ValueError):
            ScreenBounds(1, 0, 0, 0)
        for field in ('start', 'end'):
            with self.assertRaises(ValueError):
                replace(self.request, **{field: Point(1920, 0)})

    def test_invalid_timing(self):
        for value in (0, -.1, .0001, 11, math.nan, math.inf, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                replace(self.request, duration_s=value)
        for value in (0, .0001, 2, math.nan, math.inf, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                replace(self.request, sample_interval_s=value)

    def test_immutable_output(self):
        result = self.planner.plan(self.request)
        with self.assertRaises(FrozenInstanceError):
            result.samples = ()
        with self.assertRaises(FrozenInstanceError):
            result.samples[0].position.x = 5

    def test_reject_invalid_alternative_planner_results(self):
        good = self.planner.plan(self.request).samples
        variants = [(), list(good), (good[0], good[0], good[-1]),
                    (TimedPoint(.01, self.request.start), good[-1]),
                    (good[0], TimedPoint(.4, Point(1, 1))),
                    (good[0], TimedPoint(.2, Point(-1, 0)), good[-1]),
                    (good[0], TimedPoint(math.nan, Point(1, 1)), good[-1]),
                    (good[0], TimedPoint(.5, self.request.end)),
                    (good[0],) * (MAX_SAMPLES + 1)]
        for points in variants:
            with self.subTest(points=str(points)[:100]), self.assertRaises(ValueError):
                Trajectory(self.request, points)

    def test_pluggable_alternative(self):
        class TwoPointPlanner:
            def plan(self, request):
                return Trajectory(request, (TimedPoint(0, request.start),
                                            TimedPoint(request.duration_s, request.end)))
        session = MotionSession(TwoPointPlanner().plan(self.request))
        self.assertEqual(session.poll(.4).position, self.request.end)

    def test_normal_completion_once(self):
        session = MotionSession(self.planner.plan(self.request))
        self.assertEqual(session.state, MotionState.READY)
        self.assertEqual(session.poll(0).position, self.request.start)
        self.assertEqual(session.state, MotionState.RUNNING)
        self.assertIsNone(session.poll(0))
        self.assertEqual(session.poll(.4).position, self.request.end)
        self.assertEqual(session.state, MotionState.COMPLETED)
        self.assertIsNone(session.poll(10))
        session.cancel()
        self.assertEqual(session.state, MotionState.COMPLETED)

    def test_cancel_and_takeover_before_and_during_motion(self):
        for stop, terminal in [('cancel', MotionState.CANCELLED),
                               ('user_takeover', MotionState.USER_TAKEOVER)]:
            for started in (False, True):
                session = MotionSession(self.planner.plan(self.request))
                if started:
                    session.poll(.1)
                getattr(session, stop)()
                getattr(session, stop)()
                self.assertEqual(session.state, terminal)
                self.assertIsNone(session.poll(1))
                self.assertIsNone(session.poll(2))

    def test_delayed_poll_drops_backlog(self):
        trajectory = self.planner.plan(self.request)
        session = MotionSession(trajectory)
        self.assertEqual(session.poll(.2), trajectory.samples[len(trajectory.samples) // 2])
        self.assertIsNone(session.poll(.2))
        self.assertEqual(session.poll(100), trajectory.samples[-1])
        self.assertIsNone(session.poll(100))

    def test_invalid_or_regressing_clock(self):
        session = MotionSession(self.planner.plan(self.request))
        for value in (-1, math.nan, math.inf, True):
            with self.assertRaises(ValueError):
                session.poll(value)
        session.poll(.1)
        with self.assertRaises(ValueError):
            session.poll(.09)
        self.assertEqual(session.poll(.4).position, self.request.end)


if __name__ == '__main__':
    unittest.main()
