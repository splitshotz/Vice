"""Give a copied clip a path that Flatpak apps can open too.

Copying a file puts its path on the clipboard (``text/uri-list``). Native
apps open that path, but a Flatpak app such as Flathub's Discord cannot see
the user's files, so it refuses the paste with "no file could be pasted".

The Documents portal (``org.freedesktop.portal.Documents``) is the standard
way to hand one file to sandboxed apps. It exports the file under
``/run/user/<uid>/doc/<id>/<name>``. Native apps can open that path like any
other, and so can each Flatpak app that was granted read access to it. So
the clip is exported, read access goes to the installed Flatpak apps, and
that path is what gets copied. The plain clipboard tools can then hold the
copy on their own, with nothing of Vice's left running for it.

Each copy gets its own export, made without the portal's reuse flag: with
it, the portal can hand back an export another program made, and granting
on that could change what that program set up, persistently if its export
is. Vice's exports are not persistent, so the portal forgets them at the end
of the session, as the clipboard does, and each new copy deletes the
previous one, so they do not pile up.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from pathlib import Path
from typing import Optional

from .runtime import host_argv, in_vice_flatpak, VICE_FLATPAK_ID

log = logging.getLogger("vice.shared_file")

_BUS_NAME = "org.freedesktop.portal.Documents"
_OBJECT_PATH = "/org/freedesktop/portal/documents"
_INTERFACE = "org.freedesktop.portal.Documents"
_TIMEOUT_MS = 5000
# AddFull flags: none. Not reuse-existing (see above) and not persistent.
_ADD_FLAGS = 0

_lock = threading.Lock()
_last_doc_id: Optional[str] = None


def installed_flatpak_apps() -> list[str]:
    """The ids of the installed Flatpak apps, or none without Flatpak."""
    try:
        result = subprocess.run(
            host_argv(["flatpak", "list", "--app", "--columns=application"]),
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.debug("Could not list the Flatpak apps: %s", exc)
        return []
    if result.returncode != 0:
        return []
    apps = {line.strip() for line in result.stdout.splitlines() if line.strip()}
    if in_vice_flatpak():
        apps.discard(VICE_FLATPAK_ID)  # owns the export already
    return sorted(apps)


def shareable_path(path: Path) -> Optional[Path]:
    """The Documents portal path for *path* that the installed Flatpak apps
    can read, or None when there are none or the portal is unavailable, and
    the plain path has to do. Blocking."""
    apps = installed_flatpak_apps()
    if not apps:
        return None
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError) as exc:
        log.info("No PyGObject, so Flatpak apps cannot open copied clips: %s", exc)
        return None
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        mount = bus.call_sync(
            _BUS_NAME, _OBJECT_PATH, _INTERFACE, "GetMountPoint", None,
            GLib.VariantType("(ay)"), Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None,
        ).unpack()[0]
        mount = bytes(mount).rstrip(b"\0").decode()

        fd_list = Gio.UnixFDList.new()
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            handle = fd_list.append(fd)
        finally:
            os.close(fd)
        reply, _ = bus.call_with_unix_fd_list_sync(
            _BUS_NAME, _OBJECT_PATH, _INTERFACE, "AddFull",
            GLib.Variant("(ahusas)", ([handle], _ADD_FLAGS, "", [])),
            GLib.VariantType("(asa{sv})"), Gio.DBusCallFlags.NONE, _TIMEOUT_MS,
            fd_list, None,
        )
        doc_id = reply.unpack()[0][0]
    except Exception as exc:
        log.info("The Documents portal could not export %s: %s", path.name, exc)
        return None
    for app in apps:
        try:
            bus.call_sync(
                _BUS_NAME, _OBJECT_PATH, _INTERFACE, "GrantPermissions",
                GLib.Variant("(ssas)", (doc_id, app, ["read"])),
                None, Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None,
            )
        except Exception as exc:
            log.debug("Could not let %s read %s: %s", app, path.name, exc)
    _forget_previous(bus, Gio, GLib, doc_id)
    return Path(mount) / doc_id / path.name


def _forget_previous(bus, Gio, GLib, doc_id: str) -> None:
    """Delete the export the previous copy made, now that it is replaced."""
    global _last_doc_id
    with _lock:
        previous, _last_doc_id = _last_doc_id, doc_id
    if not previous or previous == doc_id:
        return
    try:
        bus.call_sync(
            _BUS_NAME, _OBJECT_PATH, _INTERFACE, "Delete",
            GLib.Variant("(s)", (previous,)),
            None, Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None,
        )
    except Exception as exc:
        log.debug("Could not delete the previous export %s: %s", previous, exc)
