import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import _sandbox  # noqa: F401  keeps every store out of the real home
except ImportError:
    from tests import _sandbox  # noqa: F401

from vice import file_clipboard

try:
    import gi  # noqa: F401
    HAVE_GI = True
except ImportError:
    HAVE_GI = False


class FileClipboardTests(unittest.TestCase):
    """Copied files have to paste into Flatpak apps too, which read them
    through the File Transfer portal rather than from the bare path."""

    def test_uri_list_is_crlf_terminated_and_escaped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "My Clip #1.mp4"
            clip.write_bytes(b"x")
            payload = file_clipboard.uri_list([clip])
        self.assertEqual(payload, f"{clip.resolve().as_uri()}\r\n".encode())
        self.assertIn(b"My%20Clip%20%231.mp4", payload)

    @unittest.skipUnless(HAVE_GI, "PyGObject is not installed")
    def test_each_registration_is_a_new_transfer_and_stop_all_ends_them(self) -> None:
        portal = file_clipboard.FileTransferPortal()
        bus = mock.Mock()
        keys = iter(["k1", "k2"])

        def call_sync(bus_name, path, iface, method, params, *rest):
            reply = mock.Mock()
            reply.unpack.return_value = (next(keys),)
            return reply

        bus.call_sync.side_effect = call_sync
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            clip.write_bytes(b"x")
            with mock.patch.object(portal, "_connect", return_value=bus):
                self.assertEqual(portal.register([clip]), "k1")
                self.assertEqual(portal.register([clip]), "k2")
            self.assertEqual(bus.call_with_unix_fd_list_sync.call_count, 2)
            bus.call_sync.side_effect = None
            portal._bus = bus
            portal.stop_all()
        stopped = [c.args[4].unpack()[0] for c in bus.call_sync.call_args_list
                   if c.args[3] == "StopTransfer"]
        self.assertEqual(stopped, ["k1", "k2"])
        self.assertEqual(portal._keys, [])

    def test_an_unreachable_portal_is_not_offered(self) -> None:
        portal = file_clipboard.FileTransferPortal()
        with mock.patch.object(portal, "_connect", side_effect=RuntimeError("no bus")):
            self.assertFalse(portal.available())

    def test_no_session_bus_means_no_key_rather_than_an_error(self) -> None:
        portal = file_clipboard.FileTransferPortal()
        with mock.patch.object(portal, "_connect", side_effect=RuntimeError("no bus")):
            self.assertIsNone(portal.register([Path("/nonexistent")]))

    def test_nothing_to_register_means_no_key(self) -> None:
        self.assertIsNone(file_clipboard.FileTransferPortal().register([]))


if __name__ == "__main__":
    unittest.main()
