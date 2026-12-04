"""Unit and integration tests for the fluid motion trajectory planner extension."""

from __future__ import annotations

from dataclasses import replace
import math
from pathlib import Path
import random
import tempfile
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
    BankConfig,
    BankMotionPlanner,
    FluidMotionController,
    FluidMotionPlanner,
    ForceFieldConfig,
    ForceFieldPlanner,
    HybridMotionPlanner,
    KinematicMetrics,
    MotionProfile,
    RecordedSample,
    SessionState,
    SigmaLognormalConfig,
    SigmaLognormalPlanner,
    SplineConfig,
    SplineMotionPlanner,
    TargetRegion,
    TrajectoryBank,
    bundled_motion_planners,
    evaluate_trajectory,
    reparameterize_by_curvature,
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


def _max_chord_deviation(traj) -> float:
    req = traj.request
    dx = req.end.x - req.start.x
    dy = req.end.y - req.start.y
    chord = math.hypot(dx, dy)
    if chord == 0.0:
        return 0.0
    return max(
        abs((s.position.x - req.start.x) * dy - (s.position.y - req.start.y) * dx) / chord
        for s in traj.samples
    )


class FluidMotionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bounds = ScreenBounds(0, 0, 1919, 1079)
        self.request = MotionRequest(Point(100, 800), Point(1400, 220), self.bounds, duration_s=0.45)

    def test_bundled_registry_exposes_all_planners(self) -> None:
        planners = bundled_motion_planners()
        self.assertEqual(
            set(planners),
            {"fluid", "lognormal", "force_field", "spline", "bank", "hybrid"},
        )
        self.assertIs(planners["fluid"], FluidMotionPlanner)
        self.assertIs(planners["lognormal"], SigmaLognormalPlanner)
        self.assertIs(planners["force_field"], ForceFieldPlanner)
        self.assertIs(planners["spline"], SplineMotionPlanner)
        self.assertIs(planners["bank"], BankMotionPlanner)
        self.assertIs(planners["hybrid"], HybridMotionPlanner)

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
        self.assertLess(_max_chord_deviation(straight), 1e-6)
        self.assertGreater(_max_chord_deviation(fluid), 3.0)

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

        # Works with alternative planners too
        spline_ctrl = FluidMotionController(SplineMotionPlanner(SplineConfig.balanced(seed=4)), profile=profile)
        spline_traj = spline_ctrl.plan_to_region(Point(100, 100), region, self.bounds)
        self.assertTrue(region.contains(spline_traj.samples[-1].position))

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

    def test_force_field_planner_invariants_presets_and_dynamics(self) -> None:
        for cfg in (
            ForceFieldConfig.balanced(seed=21),
            ForceFieldConfig.crisp(seed=21),
            ForceFieldConfig.relaxed(seed=21),
        ):
            with self.subTest(cfg=cfg):
                planner = ForceFieldPlanner(cfg)
                traj = planner.plan(self.request)
                self.assertEqual(traj.samples[0], TimedPoint(0.0, self.request.start))
                self.assertEqual(traj.samples[-1], TimedPoint(self.request.duration_s, self.request.end))
                self.assertTrue(all(self.bounds.contains(s.position) for s in traj.samples))
                self.assertGreater(_max_chord_deviation(traj), 1.0)

        seeded = ForceFieldPlanner(ForceFieldConfig.balanced(seed=88))
        self.assertEqual(seeded.plan(self.request), seeded.plan(self.request))
        unseeded = ForceFieldPlanner(ForceFieldConfig.balanced(seed=None))
        self.assertNotEqual(unseeded.plan(self.request).samples, unseeded.plan(self.request).samples)

        rng = random.Random(77)
        bounds = ScreenBounds(-2000, -1000, 2000, 1000)
        for _ in range(100):
            a = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            b = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            req = MotionRequest(a, b, bounds, rng.uniform(MIN_DURATION_S, MAX_DURATION_S), 0.02)
            traj = seeded.plan(req)
            self.assertEqual(traj.samples[0].position, a)
            self.assertEqual(traj.samples[-1].position, b)
            self.assertTrue(all(bounds.contains(s.position) for s in traj.samples))

        # Stationary and extreme durations
        stationary = MotionRequest(Point(5, 5), Point(5, 5), ScreenBounds(5, 5, 5, 5))
        self.assertTrue(all(s.position == Point(5, 5) for s in seeded.plan(stationary).samples))
        self.assertEqual(len(seeded.plan(replace(self.request, duration_s=MIN_DURATION_S)).samples), 2)
        self.assertEqual(len(seeded.plan(replace(self.request, duration_s=MAX_DURATION_S, sample_interval_s=0.001)).samples), MAX_SAMPLES)

    def test_spline_planner_invariants_gaussian_pacing_and_long_distance(self) -> None:
        for cfg in (
            SplineConfig.balanced(seed=33),
            SplineConfig.crisp(seed=33),
            SplineConfig.relaxed(seed=33),
        ):
            with self.subTest(cfg=cfg):
                planner = SplineMotionPlanner(cfg)
                traj = planner.plan(self.request)
                self.assertEqual(traj.samples[0], TimedPoint(0.0, self.request.start))
                self.assertEqual(traj.samples[-1], TimedPoint(self.request.duration_s, self.request.end))
                self.assertTrue(all(self.bounds.contains(s.position) for s in traj.samples))
                self.assertGreater(_max_chord_deviation(traj), 1.0)

        cfg = SplineConfig.balanced(seed=44)
        self.assertGreater(cfg.estimate_duration_s(1500.0, 12.0), cfg.estimate_duration_s(100.0, 40.0))
        planner = SplineMotionPlanner(cfg)
        self.assertEqual(planner.plan(self.request), planner.plan(self.request))
        unseeded = SplineMotionPlanner(SplineConfig.balanced(seed=None))
        self.assertNotEqual(unseeded.plan(self.request).samples, unseeded.plan(self.request).samples)

        # Gaussian bell pacing: start and end slower than midpoint
        paced = planner.plan(replace(self.request, duration_s=0.6, sample_interval_s=0.01))
        speeds = [
            math.hypot(b.position.x - a.position.x, b.position.y - a.position.y) / (b.at_s - a.at_s)
            for a, b in zip(paced.samples, paced.samples[1:])
        ]
        mid = len(speeds) // 2
        self.assertLess(speeds[0], speeds[mid])
        self.assertLess(speeds[-1], speeds[mid])

        # Long distance across huge bounds (no factorial overflow)
        huge_bounds = ScreenBounds(-10000, -10000, 10000, 10000)
        huge_req = MotionRequest(Point(-9000, -9000), Point(9000, 9000), huge_bounds, duration_s=1.5)
        huge_traj = planner.plan(huge_req)
        self.assertEqual(huge_traj.samples[-1].position, huge_req.end)

        rng = random.Random(55)
        bounds = ScreenBounds(-2000, -1000, 2000, 1000)
        for _ in range(100):
            a = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            b = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            req = MotionRequest(a, b, bounds, rng.uniform(MIN_DURATION_S, MAX_DURATION_S), 0.02)
            traj = planner.plan(req)
            self.assertEqual(traj.samples[0].position, a)
            self.assertEqual(traj.samples[-1].position, b)
            self.assertTrue(all(bounds.contains(s.position) for s in traj.samples))

    def test_trajectory_bank_outlier_filtering_json_replay_and_hybrid(self) -> None:
        bank = TrajectoryBank()
        # Reject huge arc/chord outlier
        outlier = [
            RecordedSample(0.0, 0.0, 0.0),
            RecordedSample(50.0, 400.0, 0.1),
            RecordedSample(100.0, 0.0, 0.2),
        ]
        self.assertFalse(bank.add_stroke(outlier))
        # Reject abrupt jump outlier
        jump_outlier = [
            RecordedSample(0.0, 0.0, 0.0),
            RecordedSample(10.0, 1.0, 0.05),
            RecordedSample(85.0, 2.0, 0.10),
            RecordedSample(95.0, 1.0, 0.15),
            RecordedSample(100.0, 0.0, 0.20),
        ]
        self.assertFalse(bank.add_stroke(jump_outlier))
        # Reject tiny <2px stroke
        self.assertFalse(bank.add_raw_points([(0.0, 0.0, 0.0), (1.0, 0.0, 0.1)]))

        # Empty bank falls back cleanly
        fallback_planner = BankMotionPlanner(bank, BankConfig(seed=19))
        fb_traj = fallback_planner.plan(self.request)
        self.assertEqual(fb_traj.samples[-1].position, self.request.end)

        # Populate synthetic across all 8 octants and distance tiers
        syn = TrajectoryBank.populate_synthetic(128, seed=42)
        self.assertEqual(len(syn), 128)
        octants_present = {octant for _, octant in syn.bucket_counts()}
        self.assertEqual(octants_present, set(range(8)))

        # JSON save / load round-trip
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "bank.json"
            syn.save(path)
            loaded = TrajectoryBank.load(path)
            self.assertEqual(len(loaded), len(syn))
            self.assertEqual(loaded.bucket_counts(), syn.bucket_counts())

        # Replay via BankMotionPlanner (K-NN morphing) + HybridMotionPlanner
        matches = syn.match_top_k(math.hypot(1300, 580), math.atan2(-580, 1300), k=3, rng=random.Random(1))
        self.assertGreaterEqual(len(matches), 2)
        self.assertLessEqual(len(matches), 3)

        single_planner = BankMotionPlanner(syn, BankConfig(seed=42, morph_k=1, allow_mirror=False))
        morph_planner = BankMotionPlanner(syn, BankConfig(seed=42, morph_k=3, allow_mirror=False))
        single_traj = single_planner.plan(self.request)
        morph_traj = morph_planner.plan(self.request)
        self.assertEqual(morph_traj.samples[0], TimedPoint(0.0, self.request.start))
        self.assertEqual(morph_traj.samples[-1], TimedPoint(self.request.duration_s, self.request.end))
        self.assertTrue(all(self.bounds.contains(s.position) for s in morph_traj.samples))
        self.assertNotEqual(single_traj.samples, morph_traj.samples)

        hybrid = HybridMotionPlanner(morph_planner, ForceFieldPlanner(ForceFieldConfig.balanced(seed=42)), bank_weight=0.6)
        hybrid_traj = hybrid.plan(self.request)
        self.assertEqual(hybrid_traj.samples[0], TimedPoint(0.0, self.request.start))
        self.assertEqual(hybrid_traj.samples[-1], TimedPoint(self.request.duration_s, self.request.end))
        self.assertTrue(all(self.bounds.contains(s.position) for s in hybrid_traj.samples))
        self.assertGreater(_max_chord_deviation(hybrid_traj), 1.0)

        # Out-of-range distance triggers fallback cleanly
        huge_bounds = ScreenBounds(0, 0, 4000, 3000)
        huge_req = MotionRequest(Point(0, 0), Point(3500, 2200), huge_bounds, duration_s=0.8)
        self.assertEqual(morph_planner.plan(huge_req).samples[-1].position, huge_req.end)

    def test_sigma_lognormal_planner_invariants_asymmetry_and_stress(self) -> None:
        for cfg in (
            SigmaLognormalConfig.balanced(seed=15),
            SigmaLognormalConfig.crisp(seed=15),
            SigmaLognormalConfig.relaxed(seed=15),
        ):
            with self.subTest(cfg=cfg):
                planner = SigmaLognormalPlanner(cfg)
                traj = planner.plan(self.request)
                self.assertEqual(traj.samples[0], TimedPoint(0.0, self.request.start))
                self.assertEqual(traj.samples[-1], TimedPoint(self.request.duration_s, self.request.end))
                self.assertTrue(all(self.bounds.contains(s.position) for s in traj.samples))
                metrics = evaluate_trajectory(traj)
                self.assertGreater(metrics.max_lateral_deviation, 1.0)
                self.assertLess(metrics.peak_speed_time_ratio, 0.55)

        seeded = SigmaLognormalPlanner(SigmaLognormalConfig.balanced(seed=64))
        self.assertEqual(seeded.plan(self.request), seeded.plan(self.request))
        unseeded = SigmaLognormalPlanner(SigmaLognormalConfig.balanced(seed=None))
        self.assertNotEqual(unseeded.plan(self.request).samples, unseeded.plan(self.request).samples)

        stationary = MotionRequest(Point(20, 30), Point(20, 30), ScreenBounds(20, 30, 20, 30))
        self.assertTrue(all(s.position == Point(20, 30) for s in seeded.plan(stationary).samples))
        self.assertEqual(len(seeded.plan(replace(self.request, duration_s=MIN_DURATION_S)).samples), 2)

        rng = random.Random(303)
        bounds = ScreenBounds(-2000, -1000, 2000, 1000)
        for _ in range(150):
            a = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            b = Point(rng.uniform(-2000, 2000), rng.uniform(-1000, 1000))
            req = MotionRequest(a, b, bounds, rng.uniform(MIN_DURATION_S, MAX_DURATION_S), 0.02)
            traj = seeded.plan(req)
            self.assertEqual(traj.samples[0].position, a)
            self.assertEqual(traj.samples[-1].position, b)
            self.assertTrue(all(bounds.contains(s.position) for s in traj.samples))

    def test_kinematics_metrics_and_curvature_reparameterization(self) -> None:
        straight = ReferencePlanner().plan(self.request)
        s_metrics = evaluate_trajectory(straight)
        self.assertIsInstance(s_metrics, KinematicMetrics)
        self.assertAlmostEqual(s_metrics.path_efficiency, 1.0, places=4)
        self.assertLess(s_metrics.max_lateral_deviation, 1e-6)
        self.assertEqual(s_metrics.submovement_peaks, 1)

        stationary = ReferencePlanner().plan(MotionRequest(Point(0, 0), Point(0, 0), self.bounds))
        z_metrics = evaluate_trajectory(stationary)
        self.assertEqual(z_metrics.chord_length, 0.0)
        self.assertEqual(z_metrics.path_efficiency, 1.0)
        self.assertEqual(z_metrics.peak_speed, 0.0)

        # Sharp bend trajectory should slow down near apex after curvature coupling
        req = MotionRequest(Point(0, 0), Point(200, 0), ScreenBounds(-500, -500, 500, 500), duration_s=0.4, sample_interval_s=0.02)
        raw_pts = []
        for i in range(21):
            u = i / 20
            x = 200.0 * u
            y = 100.0 * (1.0 - abs(2.0 * u - 1.0))
            raw_pts.append(TimedPoint(0.4 * u, Point(x, y)))
        warped = reparameterize_by_curvature(tuple(raw_pts), req, coupling=0.33, curvature_gain=20.0)
        self.assertEqual(warped[0], raw_pts[0])
        self.assertEqual(warped[-1], raw_pts[-1])
        apex_speed = math.hypot(warped[10].position.x - warped[9].position.x, warped[10].position.y - warped[9].position.y)
        entry_speed = math.hypot(warped[2].position.x - warped[1].position.x, warped[2].position.y - warped[1].position.y)
        self.assertLess(apex_speed, entry_speed)

    def test_session_state_and_waypoint_chaining(self) -> None:
        session = SessionState(seed=12)
        base = MotionProfile.balanced(seed=12)
        for _ in range(40):
            modulated = session.next_profile(base)
            self.assertGreaterEqual(session.tempo_scale, 0.82)
            self.assertLessEqual(session.tempo_scale, 1.22)
            self.assertGreaterEqual(session.curvature_scale, 0.75)
            self.assertLessEqual(session.curvature_scale, 1.30)
            self.assertIsInstance(modulated, MotionProfile)
        self.assertEqual(session.stroke_count, 40)

        controller = FluidMotionController(
            SigmaLognormalPlanner(SigmaLognormalConfig.balanced(seed=12)),
            profile=base,
            session=session,
        )
        region = TargetRegion(800, 300, 880, 360)
        region_traj = controller.plan_to_region(Point(100, 100), region, self.bounds)
        self.assertTrue(region.contains(region_traj.samples[-1].position))
        self.assertEqual(session.stroke_count, 41)

        # Continuous waypoint chain (dwell_s == 0): non-zero corner velocity
        waypoints = (Point(100, 700), Point(450, 500), Point(900, 320), Point(1300, 260))
        segments = controller.plan_waypoints(waypoints, self.bounds, dwell_s=0.0, curvature_coupling=0.0)
        self.assertEqual(len(segments), 3)
        for idx, seg in enumerate(segments):
            self.assertEqual(seg.samples[0].position, waypoints[idx])
            self.assertEqual(seg.samples[-1].position, waypoints[idx + 1])
            self.assertTrue(all(self.bounds.contains(s.position) for s in seg.samples))
        end_seg0 = segments[0].samples[-1].position
        prev_seg0 = segments[0].samples[-2].position
        dt0 = segments[0].samples[-1].at_s - segments[0].samples[-2].at_s
        corner_speed = math.hypot(end_seg0.x - prev_seg0.x, end_seg0.y - prev_seg0.y) / dt0
        self.assertGreater(corner_speed, 50.0)

        # Dwelling waypoint chain (dwell_s > 0): corner comes to smooth rest
        dwell_segments = controller.plan_waypoints(waypoints, self.bounds, dwell_s=0.1, curvature_coupling=0.0)
        d_end = dwell_segments[0].samples[-1].position
        d_prev = dwell_segments[0].samples[-2].position
        d_dt = dwell_segments[0].samples[-1].at_s - dwell_segments[0].samples[-2].at_s
        dwell_corner_speed = math.hypot(d_end.x - d_prev.x, d_end.y - d_prev.y) / d_dt
        self.assertLess(dwell_corner_speed, 25.0)

    def test_pointer_movement_integration_all_planners(self) -> None:
        bank = TrajectoryBank.populate_synthetic(40, seed=7)
        bank_planner = BankMotionPlanner(bank, BankConfig(seed=7))
        planners = (
            FluidMotionPlanner(MotionProfile.balanced(seed=7)),
            SigmaLognormalPlanner(SigmaLognormalConfig.balanced(seed=7)),
            ForceFieldPlanner(ForceFieldConfig.balanced(seed=7)),
            SplineMotionPlanner(SplineConfig.balanced(seed=7)),
            bank_planner,
            HybridMotionPlanner(bank_planner),
        )
        req = MotionRequest(Point(10, 10), Point(310, 210), self.bounds, duration_s=0.05, sample_interval_s=0.01)

        for planner in planners:
            with self.subTest(planner=type(planner).__name__):
                backend = _Backend()
                clock = _Clock()
                movement = PointerMovement(backend, req, space=CoordinateSpace.DESKTOP_LOGICAL, planner=planner, clock=clock)
                report = movement.run()
                self.assertEqual(report.state, MovementState.COMPLETED)
                self.assertEqual((backend.moves[-1].x, backend.moves[-1].y), (310, 210))

        # Cancellation and user takeover mid-flight
        for stop_method, expected in (("cancel", MovementState.CANCELLED), ("user_takeover", MovementState.USER_TAKEOVER)):
            backend = _Backend()
            clock = _Clock()
            movement = PointerMovement(backend, req, space=CoordinateSpace.DESKTOP_LOGICAL, planner=planners[1], clock=clock)
            clock.on_sleep = getattr(movement, stop_method)
            self.assertEqual(movement.run().state, expected)
            self.assertEqual(len(backend.moves), 1)

        session = MotionSession(planners[2].plan(req))
        self.assertEqual(session.poll(0.0).position, req.start)
        self.assertEqual(session.poll(req.duration_s).position, req.end)
        self.assertEqual(session.state, MotionState.COMPLETED)

    def test_rejects_invalid_inputs_and_configs(self) -> None:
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

        for kwargs in (
            {"gravity": 0.1},
            {"drift": -1.0},
            {"max_step": 1.0},
            {"target_radius": 0.5},
            {"min_wait_weight": 2.0, "max_wait_weight": 1.0},
            {"speed_range": (3.0, 1.0)},
            {"seed": False},
        ):
            with self.subTest(ff_kwargs=kwargs), self.assertRaises(ValueError):
                ForceFieldConfig(**kwargs)

        for kwargs in (
            {"control_spacing": 5.0},
            {"control_variance": -1.0},
            {"gaussian_sigma": 0.01},
            {"max_controls": 1},
            {"max_controls": True},
            {"seed": True},
        ):
            with self.subTest(sp_kwargs=kwargs), self.assertRaises(ValueError):
                SplineConfig(**kwargs)

        for kwargs in (
            {"max_scale_ratio": 0.5},
            {"micro_variation": 0.2},
            {"morph_k": 0},
            {"morph_k": True},
            {"curvature_coupling": 0.8},
            {"seed": True},
        ):
            with self.subTest(bank_kwargs=kwargs), self.assertRaises(ValueError):
                BankConfig(**kwargs)

        for kwargs in (
            {"sigma": 0.05},
            {"arc_angle_rad": 1.0},
            {"anisotropy": -0.1},
            {"signal_noise": 0.3},
            {"corrective_onset": 0.1},
            {"curvature_coupling": 0.8},
            {"micro_variation": 0.1},
            {"seed": True},
        ):
            with self.subTest(log_kwargs=kwargs), self.assertRaises(ValueError):
                SigmaLognormalConfig(**kwargs)

        with self.assertRaises(ValueError):
            SessionState(drift_rate=2.0)
        with self.assertRaises(ValueError):
            SessionState(chirality_bias=1.0)
        with self.assertRaises(ValueError):
            SigmaLognormalPlanner("bad")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            evaluate_trajectory("bad")  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            MotionProfile().estimate_duration_s(-1.0, 10.0)
        with self.assertRaises(ValueError):
            MotionProfile().estimate_duration_s(10.0, 0.0)
        with self.assertRaises(ValueError):
            TargetRegion(10, 0, 5, 10)
        with self.assertRaises(ValueError):
            FluidMotionPlanner("bad")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            ForceFieldPlanner("bad")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SplineMotionPlanner("bad")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            BankMotionPlanner("bad")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            HybridMotionPlanner(BankMotionPlanner(TrajectoryBank()), bank_weight=1.5)
        with self.assertRaises(ValueError):
            TrajectoryBank().add_raw_points([(0, 0, 0.2), (10, 10, 0.1)])

        controller = FluidMotionController()
        with self.assertRaises(ValueError):
            controller.build_request(Point(0, 0), TargetRegion(1900, 1000, 1950, 1050), self.bounds)
        with self.assertRaises(ValueError):
            controller.retarget(Point(0, 0), (math.nan, 0.0), Point(10, 10), self.bounds, 0.2)
        with self.assertRaises(ValueError):
            controller.plan_waypoints((Point(0, 0),), self.bounds)
        with self.assertRaises(ValueError):
            controller.plan_waypoints((Point(0, 0), Point(10, 10)), self.bounds, durations_s=(0.1, 0.2))
        with self.assertRaises(ValueError):
            controller.plan_waypoints((Point(0, 0), Point(10, 10)), self.bounds, dwell_s=-0.1)


if __name__ == "__main__":
    unittest.main()
