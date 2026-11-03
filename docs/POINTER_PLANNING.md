# Pointer trajectory planning foundation

This is a pure-Python planning vertical slice, independent of Qt and the extension
SDK/runtime. It does not move the system pointer, click, monitor devices, or
request permissions. It is not a human-trained model, does not claim human-like
behavior, and offers no claim of undetectability. No third-party model, weights,
or dependency has been installed or vendored.

## Contract and reference implementation

`TrajectoryPlanner.plan(MotionRequest) -> Trajectory` is the extension seam.
`ReferencePlanner` uses a straight line with quintic easing
`10u^3 - 15u^4 + 6u^5`. The continuous curve has zero velocity and acceleration
at both ends. Sampling and a future device backend can change those properties;
this is not a jerk/velocity/acceleration safety guarantee.

A request contains start, end, an inclusive screen rectangle, duration in seconds,
and the maximum desired reference sampling interval. Coordinates use a single
caller-defined space, support negative monitor origins and fractional positions,
and are restricted to +/-1,000,000. Duration is 0.001 to 10 seconds; the sample
interval is 0.001 to 1 second. Reference plans contain at most 10,001 points.
Invalid inputs are rejected, never silently turned into a different target.
The caller must supply a valid contiguous region; a bounding box spanning monitor
gaps is not evidence that every coordinate is addressable.

`Trajectory` validates all output, including alternative planners: immutable tuple,
2 to 10,001 samples, finite strictly increasing nonnegative times, bounded points,
exact requested start at zero, and exact requested end at requested duration.
The reference planner uses the requested endpoint directly rather than relying
on floating-point interpolation to land there. Its intermediate points stay
inside the rectangular bounds. Alternative planners need not follow a straight
line or honor the reference sample interval; their point count and duration are
still bounded. They must independently define their sampling/kinematic policy.

## Preview example (no input is sent)

```python
from lens.pointer_planner import (
    MotionRequest, MotionSession, Point, ReferencePlanner, ScreenBounds,
)
request = MotionRequest(Point(20, 30), Point(600, 400),
                        ScreenBounds(0, 0, 1919, 1079), duration_s=0.5)
trajectory = ReferencePlanner().plan(request)
session = MotionSession(trajectory)
preview_point = session.poll(0.25)  # elapsed monotonic seconds, not wall time
session.user_takeover()            # terminal, never snaps to target afterwards
assert session.poll(0.5) is None
```

## Cooperative cancellation and integration seam

`MotionSession` is a single-owner polling cursor over data, not a device runner.
`poll(elapsed_s)` emits the latest due sample once. Delayed polling drops stale
samples instead of generating an input burst. A normal final poll emits the exact
endpoint once and marks the session completed. Cancellation and user takeover are
idempotent terminal states; neither emits a final endpoint. Elapsed time must be
finite, nonnegative and monotonic. Cancellation is available before or between
polls, not as preemption inside a planner call. No thread is started or blocked.

A future authorized backend must negotiate pointer capabilities before starting,
map logical versus device coordinates and display scale explicitly, and supply
fresh actual pointer position and screen bounds. It must serialize takeover,
cancellation, polling and emission on its owning event loop; recheck before
emission and discard pending data on a stop. A point already returned by `poll`
cannot be recalled by this module. `COMPLETED` means the final *planned sample*
was returned, not that a device accepted or reached it. A backend must track that
separately. A backend should reject stale plans after display-layout changes,
handle large scheduler stalls according to its own safety policy, observe real
user input through an authorized mechanism, and never infer permission from a
valid plan. No Wayland or other input backend is supplied or implied here.

## Future learned planner gate

A learned implementation can implement the same protocol and construct a
validated `Trajectory`. Treat planner code as trusted code, not a sandbox: the
output validator does not bound model inference time, memory, or side effects.
A separate supervised process and resource limits would be needed for untrusted
or potentially unbounded inference. Do not auto-download weights on import.
Before choosing a model, verify code, weights and training-data license/provenance,
permission for the intended use, deterministic/reproducible test options,
endpoint conditioning and explicit repair policy, timing limits, and held-out
quality measurements. A candidate without exact endpoints must not silently
substitute a nearby target. No candidate is approved or integrated by this patch.

## Verification and scope

The 16 standard-library unit tests also run under pytest. They cover endpoint and
duration equality, all sample bounds, smooth easing, negative and single-pixel
bounds, stationary motion, sampling limits, invalid/nonfinite inputs, immutable
output, invalid alternative trajectories, an alternative planner, cancellation,
user takeover, delayed polling, and monotonic clocks. A seeded 150-request sweep
checks varied distances/directions/durations. Run from the repository root:

```sh
PYTHONPATH=src python -m unittest discover -s tests -p test_pointer_planner.py -v
python -m pytest tests/test_pointer_planner.py -q  # when pytest is installed
```

This is not an end-to-end desktop test, full repository suite pass, accessibility
acceptance, permission-flow test, or learned-model evaluation. No existing Lens
UI action is wired to this module.
