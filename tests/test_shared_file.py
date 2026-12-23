import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import _sandbox  # noqa: F401  keeps every store out of the real home
except ImportError:
    from tests import _sandbox  # noqa: F401

from vice import shared_file

try:
    import gi  # noqa: F401
    HAVE_GI = True
except ImportError:
    HAVE_GI = False


def _listed(stdout: str, returncode: int = 0):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr="")


class InstalledFlatpakAppsTests(unittest.TestCase):
    def test_lists_app_ids(self) -> None:
        with mock.patch("vice.shared_file.subprocess.run",
                        return_value=_listed("com.discordapp.Discord\ndev.vencord.Vesktop\n\n")):
            self.assertEqual(shared_file.installed_flatpak_apps(),
                             ["com.discordapp.Discord", "dev.vencord.Vesktop"])

    def test_no_flatpak_means_no_apps(self) -> None:
        with mock.patch("vice.shared_file.subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(shared_file.installed_flatpak_apps(), [])
        with mock.patch("vice.shared_file.subprocess.run", return_value=_listed("", 1)):
            self.assertEqual(shared_file.installed_flatpak_apps(), [])

    def test_the_vice_flatpak_leaves_itself_out(self) -> None:
        with mock.patch("vice.shared_file.in_vice_flatpak", return_value=True), \
             mock.patch("vice.shared_file.host_argv", side_effect=lambda argv: argv), \
             mock.patch("vice.shared_file.subprocess.run",
                        return_value=_listed(f"{shared_file.VICE_FLATPAK_ID}\ncom.discordapp.Discord\n")):
            self.assertEqual(shared_file.installed_flatpak_apps(), ["com.discordapp.Discord"])


class ShareablePathTests(unittest.TestCase):
    def setUp(self) -> None:
        shared_file._last_doc_id = None
        self.addCleanup(setattr, shared_file, "_last_doc_id", None)

    def test_without_flatpak_apps_the_plain_path_is_used(self) -> None:
        with mock.patch("vice.shared_file.installed_flatpak_apps", return_value=[]):
            self.assertIsNone(shared_file.shareable_path(Path("/nonexistent.mp4")))

    @unittest.skipUnless(HAVE_GI, "PyGObject is not installed")
    def test_exports_once_and_grants_read_to_every_app(self) -> None:
        from gi.repository import GLib
        bus = mock.Mock()
        bus.call_sync.return_value = GLib.Variant("(ay)", (b"/run/user/1000/doc\0",))
        bus.call_with_unix_fd_list_sync.return_value = (
            GLib.Variant("(asa{sv})", (["abc123"], {})), None)
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "Vice_Clip_1.mp4"
            clip.write_bytes(b"x")
            with mock.patch("vice.shared_file.installed_flatpak_apps",
                            return_value=["com.discordapp.Discord", "dev.vencord.Vesktop"]), \
                 mock.patch("gi.repository.Gio.bus_get_sync", return_value=bus):
                shared = shared_file.shareable_path(clip)
        self.assertEqual(shared, Path("/run/user/1000/doc/abc123/Vice_Clip_1.mp4"))
        grants = [c.args[4].unpack() for c in bus.call_sync.call_args_list
                  if c.args[3] == "GrantPermissions"]
        self.assertEqual(grants, [("abc123", "com.discordapp.Discord", ["read"]),
                                  ("abc123", "dev.vencord.Vesktop", ["read"])])
        # A fresh export, never one another program made (no reuse flag).
        add = bus.call_with_unix_fd_list_sync.call_args.args[4].unpack()
        self.assertEqual(add[1], 0)

    @unittest.skipUnless(HAVE_GI, "PyGObject is not installed")
    def test_a_new_copy_deletes_the_previous_export(self) -> None:
        from gi.repository import GLib
        bus = mock.Mock()
        bus.call_sync.return_value = GLib.Variant("(ay)", (b"/run/user/1000/doc\0",))
        bus.call_with_unix_fd_list_sync.side_effect = [
            (GLib.Variant("(asa{sv})", (["first"], {})), None),
            (GLib.Variant("(asa{sv})", (["second"], {})), None),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "Vice_Clip_1.mp4"
            clip.write_bytes(b"x")
            with mock.patch("vice.shared_file.installed_flatpak_apps",
                            return_value=["com.discordapp.Discord"]), \
                 mock.patch("gi.repository.Gio.bus_get_sync", return_value=bus):
                shared_file.shareable_path(clip)
                shared_file.shareable_path(clip)
        deleted = [c.args[4].unpack() for c in bus.call_sync.call_args_list
                   if c.args[3] == "Delete"]
        self.assertEqual(deleted, [("first",)])

    @unittest.skipUnless(HAVE_GI, "PyGObject is not installed")
    def test_an_unreachable_portal_falls_back_to_the_plain_path(self) -> None:
        with mock.patch("vice.shared_file.installed_flatpak_apps",
                        return_value=["com.discordapp.Discord"]), \
             mock.patch("gi.repository.Gio.bus_get_sync", side_effect=RuntimeError("no bus")):
            self.assertIsNone(shared_file.shareable_path(Path("/nonexistent.mp4")))


if __name__ == "__main__":
    unittest.main()
