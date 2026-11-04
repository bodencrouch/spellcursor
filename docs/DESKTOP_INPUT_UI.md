# Desktop input readiness

The workspace menu includes **Desktop input readiness…**. Opening it does not
perform discovery. **Check desktop support** reads the running Linux desktop
portal's `RemoteDesktop.AvailableDeviceTypes` property asynchronously. Each
D-Bus call has a five-second timeout. Closing the panel discards late results.
Repeated checks are serialized; the panel does not automatically refresh.

This is a readiness snapshot, not an input control panel or permission grant.
The query does not activate an inactive portal, create a session, prompt for
permission, capture pixels, send input, or persist credentials. An absent running
service does not mean the desktop has no installed backend. Advertised devices
are not proof that an actual session will be granted or that Lens can control
an application. Windows and macOS have no integrated input backend in this UI.

The existing platform-neutral `InputSession` and optional Linux `PortalBackend`
remain library APIs. A usable keyboard controller still needs explicit action
and target authorization, reliable focus handling, and cancellable portal setup.
The existing transport rejects concurrent teardown, so a background request plus
an unrelated Cancel-thread disconnect is not a safe integration. Pointer control
also requires verified stream mapping and physical-user takeover detection;
these are not inferred from screenshot sizes. Literal text and accessibility
activation have no implicit portal fallback. This panel intentionally provides
no input buttons and requests no lasting access.

The status check uses the official [RemoteDesktop property contract](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html#org-freedesktop-portal-remotedesktop-availabledevicetypes).

## Temporary keyboard permission check

The separate **Check keyboard permission…** menu item opens an inert panel.
After an explicit default-No confirmation, a serialized worker requests only
keyboard control through RemoteDesktop and immediately closes the session. It
never calls a Notify input method, requests screen sharing/pointer control, or
stores a restore token. Approval of this check is not approval of future input.

Cancel and Escape signal one-way cancellation; they do not call disconnect from
the UI thread. The panel and workspace cannot close normally while that worker
is still cleaning up. Once the worker stops, the panel shows the result and can
be closed. An externally forced process exit cannot guarantee remote dialog
dismissal. Failures and uncertain cleanup are reported, not silently retried.
Each panel allows one attempt; close it and explicitly reopen for another.

The cross-thread cancellation signal permanently disables the transport. Only
its serialized owner performs bus cleanup and final disconnect. No actual
permission/session or input operation has been verified on KDE/Wayland, and no
keyboard events were sent during implementation checks.

## Target guard contract

`InputSession(..., target_guard=check_target)` allows a trusted host to recheck
its previously authorized target and focus before movement, each button/key
press, text or activation, and during a held chord/click (every wait step).
The callback must return exactly `True`; false, unknown, malformed or exceptional
results stop further input. Owned key/button releases and explicit release
recovery bypass the guard so a focus change cannot strand a modifier. Cancellation
is checked again after the callback. No action is automatically retried.

The callback must be prompt, read-only and non-reentrant. Its target identity,
lifetime and evidence are the host's responsibility; matching only a title or
application name is insufficient. The library does not supply an OS focus
provider or infer identity from a screenshot. Checking focus and dispatching an
OS event are not atomic, so a focus race can still occur. Focus-changing shortcuts
may trigger a guarded stop after their initial effect; those effects are not
undone. Blocking backend calls and bulk text cannot be interrupted internally.
Omitting the optional guard preserves the existing low-level API, but is not a
safe default for future UI-driven input. Neither a true result nor an input
capability substitutes for action-specific permission.
