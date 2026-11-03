# Desktop input contract (experimental, fake-tested only)

This additive Python 3.11+ module is an independent seam for future desktop input
adapters. It does not inject input, import an OS automation library, integrate
with Lens UI/extension execution, or implement a pointer path planner. It has no
Wayland, X11, macOS, or Windows backend. No third-party implementation was copied.

## API

Import from `lens.desktop_input`. Supply a backend implementing `Backend`, then
construct `InputSession(backend, required=(Capability.POINTER,))`. Construction
negotiates an immutable capability snapshot and fails if required operations are
missing. Individual operations still check their own capability, supported key
identifiers, pointer buttons, and coordinate space before any dispatch. A
capability is a technical claim, not permission or proof of OS authorization.
Revoked permission is reported by backend failure, not silently bypassed.

- `click(Point(x, y, CoordinateSpace.DESKTOP_LOGICAL), button=Button.LEFT,
  hold=0.0, cancel=None)` moves then presses/releases a physical pointer button.
- `chord(('ctrl', 'a'), hold=0.0, cancel=None)` presses backend-defined key
  identifiers in order and releases in reverse order. These illustrative key
  identifiers work only if advertised by that backend.
- `text('literal text', cancel=None)` sends text as one literal operation. It
  does not parse shortcut syntax, use a clipboard, or emulate a key chord.
- `activate('backend-owned-target-id', cancel=None)` requests semantic
  accessibility activation. It does not click a location or fall back to one.
- `recover()` retries release operations whose outcome was uncertain. It does
  not retry the original click, chord, text, or activation.

Points explicitly distinguish desktop logical coordinates from desktop physical
coordinates. Negative coordinates are valid. The module does not convert,
clamp, round, choose a monitor, or guess a scale. A backend must define origins,
monitor layout, bounds, rounding, and scaling as part of its integration contract.
Window-relative and normalized coordinates are intentionally absent.

No bundled example executes real input. Tests contain the complete fake backend
and fake clock demonstrating adapter shape without touching the desktop.

## Failure and cancellation contract

A session is synchronous and rejects concurrent/reentrant operations using a
nonblocking lock. The caller must give it exclusive ownership of the backend
and must not create multiple sessions over the same backend. This layer cannot
distinguish a user's physically held key from an injected key. A real adapter
must explicitly address that issue before shipping.

`Cancellation` is a thread-safe, one-shot cooperative token. Cancellation is
checked before dispatch, between individual key presses, after pointer move,
and during hold waits in at most 10ms requested sleep increments. OS scheduling
and synchronous backend calls can delay response. Blocking/hung backend calls
cannot be interrupted here. Cancellation after dispatch can mean text was already
typed or a click/activation already occurred. Do not automatically retry.

Every attempted down is tracked **before** invoking the backend, including down
calls that inject an event and then fail. On the normal cleanup path, every
corresponding release is attempted in reverse order after success, cooperative
cancellation, and caught operation/backend exceptions (including a backend call
raising `KeyboardInterrupt` or `SystemExit`). Cooperative cancellation never
suppresses cleanup. Backend release methods must be idempotent even if down did
not succeed.

**This is not signal-safe cleanup.** An asynchronous exception such as SIGINT's
`KeyboardInterrupt` can arrive between Python instructions during cleanup,
bookkeeping, or lock handling and prevent remaining release attempts. No signal
masking or out-of-process watchdog is implemented. If cleanup is interrupted
while the session remains usable, pending holds block new operations and callers
can explicitly invoke `recover()`. An interruption at another instruction can
also leave a lock unusable, so recovery is not universally guaranteed. A future
production adapter needs a separate signal/emergency-recovery design. A trace-
injected regression documents one interruption after the first key-up and proves
that the remaining held modifier is released by explicit recovery.

Subject to those interruption limits, this guarantees release **attempts**, not
OS recovery. A disconnected or failed
backend, process kill, machine crash, or physically held input defeats any
in-process promise of release. If a backend release call raises within the protected call, the other releases
are still attempted, subject to the asynchronous-interruption limits above. `BaseExceptionGroup` (usually `ExceptionGroup`) preserves the
primary error plus every cleanup error; the session rejects new operations with
`RecoveryRequired`. `recover()` retries only uncertain releases, retaining the
blocked state if they fail. The caller must surface unresolved recovery and
must not silently create another session to evade it.

A successful return only says the backend calls returned. It does not verify
focus, target freshness, text insertion, app state, or task success. Accessibility
identifier scope/lifetime and stale-target rejection belong to the adapter.
Literal text and semantic activation must manage any internal resources
atomically or clean them up inside the backend; the session cannot inspect them.

## Verification and integration limits

Run the independent checks without Qt or third-party input packages:

```sh
PYTHONPATH=src python -m unittest discover -s tests -p 'test_desktop_input.py' -v
python -m compileall -q src/lens/desktop_input.py tests/test_desktop_input.py
```

Tests exercise capability rejection, coordinate validation, preflight validation,
ordering, literal text/semantic separation, cancellation at operation boundaries,
fake-clock waits, partial down failure, move failure, clock failure, reverse
cleanup, caught interrupts, an asynchronous cleanup-interruption regression, multiple
cleanup errors, recovery, concurrency, and reentry rejection.
Only the added module's tests run in this partial materialization, not Lens's
full Qt/accessibility integration suite. Production adapters, focus verification,
OS permission handling, cross-process ownership, emergency stop, scroll/drag,
layout-aware key translation, and replay are out of scope. Do not expose this
module as an extension capability without a separate permission/integration
review.

The patch adds only `src/lens/desktop_input.py`, `tests/test_desktop_input.py`,
and this document against base `4d1aaa7b2632f5193112314ff45ddfefac6c79fd`.
