import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import _sandbox  # noqa: F401  keeps every store out of the real home
except ImportError:
    from tests import _sandbox  # noqa: F401

from vice import file_clipboard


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

    def test_the_portal_key_is_offered_beside_the_uri_list(self) -> None:
        portal = mock.Mock()
        portal.register.return_value = "123456"
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            clip.write_bytes(b"x")
            formats = file_clipboard.clipboard_formats([clip], portal)
        self.assertEqual(formats["text/uri-list"], f"{clip.resolve().as_uri()}\r\n".encode())
        self.assertEqual(formats["application/vnd.portal.filetransfer"], b"123456")
        self.assertEqual(formats["application/vnd.portal.files"], b"123456")

    def test_without_the_portal_only_the_uri_list_is_offered(self) -> None:
        portal = mock.Mock()
        portal.register.return_value = None
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            clip.write_bytes(b"x")
            formats = file_clipboard.clipboard_formats([clip], portal)
        self.assertEqual(list(formats), ["text/uri-list"])

    def test_no_session_bus_means_no_key_rather_than_an_error(self) -> None:
        portal = file_clipboard.FileTransferPortal()
        with mock.patch.object(portal, "_connect", side_effect=RuntimeError("no bus")):
            self.assertIsNone(portal.register([Path("/nonexistent")]))

    def test_nothing_to_register_means_no_key(self) -> None:
        self.assertIsNone(file_clipboard.FileTransferPortal().register([]))


if __name__ == "__main__":
    unittest.main()
