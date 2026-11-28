"""Native clipboard bridge regressions."""

from __future__ import annotations

import subprocess
import unittest
from unittest import mock

from vice.app import _copy_text_to_clipboard


class NativeClipboardTests(unittest.TestCase):
    def test_does_not_wait_on_a_daemon_owned_stderr_pipe(self) -> None:
        with mock.patch("vice.app.subprocess.Popen") as popen:
            proc = popen.return_value
            proc.returncode = 0
            proc.communicate.return_value = (b"", b"")

            self.assertTrue(_copy_text_to_clipboard("http://vice/c/clip"))

        popen.assert_called_once_with(
            ["wl-copy"],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        proc.communicate.assert_called_once_with(
            input=b"http://vice/c/clip", timeout=2.0,
        )

    def test_falls_through_when_a_backend_is_missing(self) -> None:
        fallback = mock.MagicMock(returncode=0)
        fallback.communicate.return_value = (b"", b"")
        with mock.patch(
            "vice.app.subprocess.Popen",
            side_effect=[FileNotFoundError, fallback],
        ):
            self.assertTrue(_copy_text_to_clipboard("text"))

        fallback.communicate.assert_called_once_with(
            input=b"text", timeout=2.0,
        )

    def test_reports_failure_when_every_backend_is_missing(self) -> None:
        with mock.patch(
            "vice.app.subprocess.Popen", side_effect=FileNotFoundError
        ) as popen:
            self.assertFalse(_copy_text_to_clipboard("text"))

        self.assertEqual(popen.call_count, 3)


if __name__ == "__main__":
    unittest.main()
