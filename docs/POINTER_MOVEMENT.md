# Timed pointer movement integration

This isolated slice links the pure planner, desktop Backend contract, and optional
Linux portal Notify transport. It does not alter the SDK, runtime, app entrypoint,
starter, or Discord integration. It does not start a portal session, ask permission,
read the actual cursor, or inject anything on import or construction.

## Host integration

After obtaining appropriate authorization and establishing an exclusively owned,
active backend, construct `PointerMovement(backend, request, space=...)`, then call
`run()` on the backend's owner thread. `request` is the planner's `MotionRequest`
with verified start/end and gap-free `ScreenBounds` in the explicitly chosen
`CoordinateSpace`. There is no inferred DPI conversion, pixel-to-stream mapping,
implicit permission, background worker, retry, or fallback. Optional `planner`
implements `TrajectoryPlanner`; optional `clock` supplies `monotonic()` and `sleep()`.

For `PortalBackend`, first complete separately authorized `start()` and
`bind_regions()` using verified logical stream mappings. Movement preflights every
sample through the new read-only `validate_move()`, so an unmapped/overlapping
sample or half-open stream edge fails before any movement. The adapter repeats
validation at delivery. This checks sampled points, not every point of the
continuous curve or the entire bounds rectangle. Hosts must provide valid,
gap-free bounds and end/recreate the backend after display/scaling changes.

Do not use the backend concurrently through another movement, `InputSession`,
or any other code. The existing input session's ownership lock is not shared with
this one-shot integration. This slice does not unify click/chord/movement ownership
or provide a process-wide scheduler. Always close the owned portal backend in a
host `finally` block; stopping movement does not end the portal session.

## Timing, cancellation and takeover

`run()` emits the latest due planner sample, dropping stale intermediate samples
after delays. Timing is best-effort, not real-time. Normal completion sends the
exact planned endpoint once. It neither clicks nor holds keys/buttons.

`cancel()` and `user_takeover()` serialize with each backend call. Once either
returns, no later call will start for this movement. An in-flight call may already
have had an effect and must finish before an external stop returns. Stop during
waiting is checked at the next loop iteration (sleep steps at most 10ms, subject
to OS scheduling). Backend call latency is additional: portal timeouts can be
seconds. This is not an instantaneous emergency stop. First terminal state wins
except that an operation failure is always recorded as FAILED. A stop during the
endpoint call can therefore report takeover/cancellation with that endpoint in
the returned-call ledger.

The host must supply trusted takeover signals; no physical-input detector is
included. Reentrant stop from the owner thread is supported. A backend callback
on another thread must not wait for stop completion while its move call waits
for that callback. That lock cycle would deadlock. Cancel does not undo effects.

## Exact reporting without claiming unknowable delivery

`MovementReport.returned_indices` lists the zero-based trajectory samples whose
backend calls returned normally. This is transport completion, not proof of cursor
position, application effects, focus correctness, or user intent. The immutable
report records terminal state and, on failure, phase, failing sample index, and
an uncertain index if `move()` was entered but raised. That sample may have been
delivered. Capability/clock failures before `move()` have no uncertain index.
No failed or cancelled movement is resumed/retried by subsequent `run()` calls.

Ordinary exceptions raise `MovementFailed`, retaining the exact original exception
as `__cause__` and the report on `.report`. Process-control `BaseException`s are
recorded and re-raised unchanged. Reports do not falsely convert planner completion
into successful delivery. A backend incapable of reporting a device acknowledgment
cannot provide exact actual-delivery certainty; this API reports exactly which
calls returned and where certainty ended.

## Validation scope

Sources were fetched from `bodencrouch/lens-accessibility-workspace` at
`457e9ecefd2595233e94cb1f61ebfa98937c6edb` (`lens/wayland-portal-transport`).
Git blob hashes verified before edits:

- pointer_planner.py: 8f37ff8ce222d929e7468d1f82cb9a0154b7a194
- desktop_input.py: f18635242ec84208109d37dc62e412806ae1e7dd
- linux_portal_input.py: 93ab70b500208662ef21fd0b231b007e68c3e2df
- portal_dbus.py: 2af1eb32caa2a525bcc9d96ad0e9df0ea8a92561
- pyproject.toml: 67f392ef91520bd90775de677ee99771256e9114

Run the focused scaffold with:

```
PYTHONPATH=src:/tmp/lens-portal-deps python -W error -m unittest discover -s tests -v
python -m compileall -q src tests
```

The `/tmp/lens-portal-deps` path is this executor's existing dbus-fast 3.1.2
installation, not a deployment dependency path. Normal environments install the
project's existing linux-portal extra. All bus I/O is replaced by FakeBus and all
movement time by a fake clock. No OS input, permission dialog, real bus, or screen
capture is involved. These checks are not the full Lens Qt test suite and do not
establish compositor compatibility, permission UX, or production readiness.
The partial scaffold includes unchanged dependencies solely for these checks;
apply the integration patch, not the whole scaffold, to the pinned repository.
