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
