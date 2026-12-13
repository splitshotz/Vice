"""Copy files to the clipboard the way file managers do.

A file on the clipboard is a ``text/uri-list`` of ``file://`` URIs. That is
enough for apps that can see the user's files, but not for sandboxed ones:
Flathub's Discord cannot open a path under the user's home, and refuses the
paste with "no file could be pasted".

The supported answer is the XDG File Transfer portal
(``org.freedesktop.portal.FileTransfer``). The copying app registers the
files with the portal and offers the key it gets back as
``application/vnd.portal.filetransfer`` next to the URI list. A sandboxed app
that pastes hands the key to the portal, which exports the files into its
sandbox. Nautilus, Dolphin and Chromium itself copy files this way, and
Chromium (so Electron apps such as Discord) reads it on paste.

A transfer serves one paste: the portal closes it once the files are
retrieved, which Chromium and GTK both rely on. So, like GTK, a fresh
transfer is registered each time an app asks for the key, not once per copy,
and pasting the same copy twice works.

The transfer belongs to this process's session-bus connection, so the
process that registers the files must also be the one that owns the
clipboard. That is the native window, which is why this is used from the
window's bridge rather than from the daemon.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Iterable, Optional

log = logging.getLogger("vice.file_clipboard")

URI_LIST_MIME = "text/uri-list"
# The current name and the one older toolkits used. Chromium offers and
# accepts both, and so does GTK.
PORTAL_MIME_TYPES = ("application/vnd.portal.filetransfer", "application/vnd.portal.files")

_BUS_NAME = "org.freedesktop.portal.Documents"
_OBJECT_PATH = "/org/freedesktop/portal/documents"
_INTERFACE = "org.freedesktop.portal.FileTransfer"
_TIMEOUT_MS = 5000
# The session bus usually allows only 16 file descriptors per message.
_FDS_PER_CALL = 16


def uri_list(paths: Iterable[Path]) -> bytes:
    """The ``text/uri-list`` payload for *paths*, CRLF-terminated per RFC 2483."""
    return "".join(f"{Path(p).resolve().as_uri()}\r\n" for p in paths).encode()


class FileTransferPortal:
    """Registers files with the File Transfer portal, one transfer per paste.

    Transfers nobody redeemed are stopped when the clipboard gets a new copy
    (see stop_all), since nothing can paste them any more.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bus = None
        self._keys: list[str] = []
        self._available: Optional[bool] = None

    def _connect(self):
        if self._bus is None:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return self._bus

    def available(self) -> bool:
        """Whether the File Transfer portal answers on the session bus.
        Checked once: the portal does not come and go within a session."""
        with self._lock:
            if self._available is None:
                self._available = self._probe_locked()
            return self._available

    def _probe_locked(self) -> bool:
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib
        except (ImportError, ValueError) as exc:
            log.info("No PyGObject, so files are copied without the portal: %s", exc)
            return False
        try:
            self._connect().call_sync(
                _BUS_NAME, _OBJECT_PATH, "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", (_INTERFACE, "version")),
                GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None,
            )
            return True
        except Exception as exc:
            log.info("The File Transfer portal is not available: %s", exc)
            return False

    def register(self, paths: list[Path]) -> Optional[str]:
        """Start a transfer for *paths* and return its key, or None when the
        portal is not available. Blocking."""
        if not paths:
            return None
        with self._lock:
            try:
                import gi
                gi.require_version("Gio", "2.0")
                from gi.repository import Gio, GLib
            except (ImportError, ValueError) as exc:
                log.info("No PyGObject, so files are copied without the portal: %s", exc)
                return None
            try:
                bus = self._connect()
                # Read-only, and closed after the first paste: the same
                # options Chromium uses when it copies files.
                options = {
                    "writable": GLib.Variant("b", False),
                    "autostop": GLib.Variant("b", True),
                }
                reply = bus.call_sync(
                    _BUS_NAME, _OBJECT_PATH, _INTERFACE, "StartTransfer",
                    GLib.Variant("(a{sv})", (options,)),
                    GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None,
                )
                key = reply.unpack()[0]
                for start in range(0, len(paths), _FDS_PER_CALL):
                    self._add_files(bus, GLib, Gio, key, paths[start:start + _FDS_PER_CALL])
                self._keys.append(key)
                return key
            except Exception as exc:  # the plain URI list still gets copied
                log.info("The File Transfer portal could not register %s: %s",
                         [p.name for p in paths], exc)
                return None

    @staticmethod
    def _add_files(bus, GLib, Gio, key: str, paths: list[Path]) -> None:
        fd_list = Gio.UnixFDList.new()
        handles = []
        for path in paths:
            # The portal wants O_PATH descriptors: they prove access without
            # opening the file for reading.
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                handles.append(fd_list.append(fd))
            finally:
                os.close(fd)
        bus.call_with_unix_fd_list_sync(
            _BUS_NAME, _OBJECT_PATH, _INTERFACE, "AddFiles",
            GLib.Variant("(saha{sv})", (key, handles, {})),
            None, Gio.DBusCallFlags.NONE, _TIMEOUT_MS, fd_list, None,
        )

    def stop_all(self) -> None:
        """Stop every transfer not redeemed yet. Blocking."""
        with self._lock:
            keys, self._keys = self._keys, []
            if not keys or self._bus is None:
                return
            from gi.repository import Gio, GLib
            for key in keys:
                try:
                    self._bus.call_sync(
                        _BUS_NAME, _OBJECT_PATH, _INTERFACE, "StopTransfer",
                        GLib.Variant("(s)", (key,)),
                        None, Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None,
                    )
                except Exception:
                    # Already closed by a paste (autostop) or by the portal.
                    pass
