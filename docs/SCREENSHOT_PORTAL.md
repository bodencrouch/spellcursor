# One-shot Screenshot portal

Choose **Desktop portal (system-managed screenshot)** and explicitly request a
screenshot. Lens calls the XDG Screenshot API with `interactive=true`; this is a
hint, not a guarantee of a picker or an additional permission dialog. The desktop
backend determines the returned scope, which can include the full desktop and
private content. Nothing is captured on launch, and there is no automatic retry
or fallback to X11 or ScreenCast.

A successful response opens frozen image review. On native Qt Wayland, the
selection is a child of that review window and uses image-local coordinates.
The returned image does not establish a window identity or desktop position.

## Cancellation and cleanup

Lens pins the portal service's unique D-Bus owner for each request. It subscribes
before submitting, verifies the expected caller-specific request handle, and
never decodes a response after local cancellation. Older portals returning a
different handle are rejected rather than silently changing the response source.
A structurally valid returned handle in the same caller namespace is closed.

Cancel, timeout and closing the control immediately invalidate the local result.
The pending method watcher remains alive long enough to send Close again after a
late method reply, including when the handle is unchanged. This prevents an
initial Close sent before request creation from being the only cleanup attempt.
The UI may say **Cancelled locally; the desktop dialog may need closing** because
asynchronous cleanup is not an immediate guarantee that the desktop UI closed.

Only one portal operation may be active or draining in the process. Activation,
owner lookup and Close calls have five-second deadlines; Screenshot's method
reply has a 120-second deadline, separate from the 60-second interaction timeout.
A submitted request with an uncertain reply or final Close error blocks further
portal requests for that Lens process. Check any remaining desktop dialog before
restarting Lens. No transport cleanup can be guaranteed after the process exits.

## Image limits

Lens accepts only an absolute local file URI without query, fragment or NUL.
It opens the file once, requires a regular file, and reads at most 64 MiB before
decoding those same bytes. Supported raster formats are PNG, JPEG, BMP, WebP and
TIFF. The header and decoded image must fit 16,384 pixels per side and 32
megapixels; decoded storage must fit 256 MiB. These checks do not claim a total
process-memory cap or a hard decoder deadline. Decoding still runs on the GUI
thread. The screenshot file is managed by the portal; Lens does not delete it or
promise that the desktop did not save a copy.

## Desktop requirements and verification

The session needs the XDG Desktop Portal frontend and a Screenshot-capable
backend for its desktop. GTK's portal backend alone does not provide Screenshot.
XApp supports XFCE through `xfce4-screenshooter`, but its XFCE implementation may
ignore the interactive hint and capture fullscreen. This is not equivalent to a
Wayland source picker.

The cloud desktop is Debian 13/Xfce without an available portal service. Installing
the official frontend/XApp/helper packages was blocked by package-manager
permissions. Lifecycle handling and bounded decoding were checked with quick
synthetic calls and images; real portal success/cancel behavior on KDE/Wayland
remains unverified. Native Linux ScreenCast remains disabled separately.

References: [Screenshot API](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Screenshot.html),
[Request lifecycle](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Request.html),
[backend selection](https://flatpak.github.io/xdg-desktop-portal/docs/configuration-file.html),
[XApp screenshot implementation](https://github.com/linuxmint/xdg-desktop-portal-xapp/blob/master/src/screenshot.c).
