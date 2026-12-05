"""Replay then record: save the buffer and keep recording on, as one clip."""

import asyncio
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import _sandbox  # noqa: F401  keeps every store out of the real home
except ModuleNotFoundError:
    from tests import _sandbox  # noqa: F401

from click.testing import CliRunner

from vice import main as main_mod
from vice import recorder as recorder_mod
from vice.config import Config, OutputConfig, RecordingConfig
from vice.main import ViceDaemon
from vice.recorder import GSRRecorder, Recorder


def _make_clip(path: Path, seconds: float, tone: int) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", f"testsrc=size=160x90:rate=30:duration={seconds}",
         "-f", "lavfi", "-i", f"sine=frequency={tone}:duration={seconds}",
         "-c:v", "libx264", "-g", "30", "-c:a", "aac", "-shortest", str(path)],
        check=True)


def _duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout
    return float(out)


class BuildCmdTests(unittest.TestCase):
    def _recorder(self, directory: str) -> GSRRecorder:
        return GSRRecorder(Config(output=OutputConfig(directory=directory)))

    def test_a_capable_gsr_gets_a_recording_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("vice.recorder._gsr_supports_continue", return_value=True), \
                mock.patch("vice.recorder._gsr_supported_codecs", return_value=frozenset()):
            cmd = self._recorder(tmp)._build_cmd()
            self.assertEqual(cmd[cmd.index("-ro") + 1], str(Path(tmp) / ".vice-continue"))
            self.assertEqual(cmd[cmd.index("-write-first-frame-ts") + 1], "yes")
            # The replay output stays the last argument, where it always was.
            self.assertEqual(cmd[-2:], ["-o", tmp])

    def test_an_older_gsr_command_is_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("vice.recorder._gsr_supports_continue", return_value=False), \
                mock.patch("vice.recorder._gsr_supported_codecs", return_value=frozenset()):
            cmd = self._recorder(tmp)._build_cmd()
            self.assertNotIn("-ro", cmd)
            self.assertNotIn("-write-first-frame-ts", cmd)

    def test_other_backends_do_not_offer_it(self) -> None:
        self.assertFalse(Recorder.supports_continue.fget(mock.Mock()))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
class ConcatTests(unittest.IsolatedAsyncioTestCase):
    async def test_parts_join_into_the_first_without_reencoding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.mp4", Path(tmp) / "b.mp4"
            _make_clip(a, 2, 440)
            _make_clip(b, 3, 880)
            self.assertTrue(await recorder_mod._concat_clips([a, b], a))
            self.assertAlmostEqual(_duration(a), 5.0, delta=0.2)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["a.mp4", "b.mp4"])

    async def test_cut_end_drops_the_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a.mp4"
            _make_clip(a, 4, 440)
            self.assertTrue(await recorder_mod._cut_end(a, 1.5))
            self.assertAlmostEqual(_duration(a), 2.5, delta=0.15)
            # Never cut a clip down to nothing.
            self.assertFalse(await recorder_mod._cut_end(a, 2.0))

    async def test_a_failed_join_leaves_the_parts_alone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.mp4", Path(tmp) / "missing.mp4"
            _make_clip(a, 2, 440)
            before = a.read_bytes()
            self.assertFalse(await recorder_mod._concat_clips([a, b], a))
            self.assertEqual(a.read_bytes(), before)
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["a.mp4"])


class FirstFrameTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_recordings_first_frame_time_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = GSRRecorder(Config(output=OutputConfig(directory=tmp)))
            rec._continue_dir.mkdir()
            (rec._continue_dir / "old.mp4.ts").write_text("monotonic_microsec\trealtime_microsec\n1\t2\n")
            (rec._continue_dir / "Video.mp4.ts").write_text(
                "monotonic_microsec\trealtime_microsec\n12500000\t99\n")
            self.assertEqual(await rec._wait_for_first_frame({"old.mp4.ts"}), 12.5)

    async def test_no_timestamp_means_no_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = GSRRecorder(Config(output=OutputConfig(directory=tmp)))
            rec._continue_dir.mkdir()
            self.assertIsNone(await rec._wait_for_first_frame(set(), timeout=0.1))


class StopContinueTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_recording_is_joined_onto_the_replay_and_announced_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = GSRRecorder(Config(output=OutputConfig(directory=tmp)))
            replay = Path(tmp) / "Vice_Clip_1.mp4"
            replay.write_bytes(b"replay")
            part_dir = Path(tmp) / ".vice-continue"
            part_dir.mkdir()
            part = part_dir / "Video_2026.mp4"
            part.write_bytes(b"part")
            rec._continue_replay = replay
            rec._continue_overlap = 0.8
            rec.last_save_signal_at = 0.0
            emitted = []
            rec.on_clip_saved(emitted.append)
            with mock.patch.object(rec, "_signal_continue", mock.AsyncMock(return_value=True)), \
                    mock.patch.object(rec, "_wait_for_continue_part", mock.AsyncMock(return_value=part)), \
                    mock.patch("vice.recorder._apply_volume_mix", mock.AsyncMock()), \
                    mock.patch("vice.recorder._apply_track_volumes", mock.AsyncMock()), \
                    mock.patch("vice.recorder._cut_end", mock.AsyncMock(return_value=True)) as cut, \
                    mock.patch("vice.recorder._concat_clips", mock.AsyncMock(return_value=True)) as concat:
                saved = await rec.stop_continue()
            self.assertEqual(saved, replay)
            cut.assert_awaited_once_with(replay, 0.8)
            # The joined clip ends at the stop, so its saved keys line up.
            self.assertGreater(rec.last_save_signal_at, 0)
            concat.assert_awaited_once_with([replay, part], replay)
            self.assertEqual(emitted, [replay])
            self.assertFalse(part.exists())
            self.assertFalse(rec.continue_active)

    async def test_a_failed_join_keeps_both_parts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = GSRRecorder(Config(output=OutputConfig(directory=tmp)))
            replay = Path(tmp) / "Vice_Clip_1.mp4"
            replay.write_bytes(b"replay")
            part_dir = Path(tmp) / ".vice-continue"
            part_dir.mkdir()
            part = part_dir / "Video_2026.mp4"
            part.write_bytes(b"part")
            rec._continue_replay = replay
            emitted = []
            rec.on_clip_saved(emitted.append)
            with mock.patch.object(rec, "_signal_continue", mock.AsyncMock(return_value=True)), \
                    mock.patch.object(rec, "_wait_for_continue_part", mock.AsyncMock(return_value=part)), \
                    mock.patch("vice.recorder._apply_volume_mix", mock.AsyncMock()), \
                    mock.patch("vice.recorder._apply_track_volumes", mock.AsyncMock()), \
                    mock.patch("vice.recorder._concat_clips", mock.AsyncMock(return_value=False)):
                await rec.stop_continue()
            self.assertEqual(len(emitted), 2)
            self.assertTrue(all(p.exists() for p in emitted))


def _daemon() -> ViceDaemon:
    daemon = ViceDaemon.__new__(ViceDaemon)
    daemon.cfg = Config(recording=RecordingConfig(buffer_duration=120, clip_duration=20))
    daemon._continue_command = mock.AsyncMock(return_value="ok started")
    return daemon


class ContinueIpcTests(unittest.IsolatedAsyncioTestCase):
    async def _send(self, daemon, line: bytes) -> bytes:
        reader = asyncio.StreamReader()
        reader.feed_data(line)
        reader.feed_eof()
        writer = mock.Mock()
        writer.drain = mock.AsyncMock()
        await daemon._handle_ipc(reader, writer)
        return b"".join(call.args[0] for call in writer.write.call_args_list)

    async def test_bare_continue_toggles(self) -> None:
        daemon = _daemon()
        self.assertEqual(await self._send(daemon, b"continue\n"), b"ok started\n")
        daemon._continue_command.assert_awaited_once_with("toggle", None)

    async def test_start_takes_a_duration(self) -> None:
        daemon = _daemon()
        await self._send(daemon, b"continue start 90\n")
        daemon._continue_command.assert_awaited_once_with("start", 90)

    async def test_a_bad_duration_is_refused(self) -> None:
        daemon = _daemon()
        self.assertTrue((await self._send(daemon, b"continue start soon\n")).startswith(b"error:"))
        daemon._continue_command.assert_not_awaited()


class ContinueCliTests(unittest.TestCase):
    def test_start_stop_and_errors(self) -> None:
        runner = CliRunner()
        with mock.patch.object(main_mod, "_ipc", mock.AsyncMock(return_value="ok started")) as ipc:
            result = runner.invoke(main_mod.cli, ["continue", "start", "60"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(ipc.await_args.args[0], "continue start 60")
        with mock.patch.object(main_mod, "_ipc", mock.AsyncMock(return_value="ok stopped")) as ipc:
            result = runner.invoke(main_mod.cli, ["continue"])
        self.assertEqual(ipc.await_args.args[0], "continue toggle")
        self.assertIn("one clip", result.output)
        with mock.patch.object(main_mod, "_ipc", mock.AsyncMock(return_value="error: nope")):
            result = runner.invoke(main_mod.cli, ["continue", "stop"])
        self.assertEqual(result.exit_code, 1)
        with mock.patch.object(main_mod, "_ipc", mock.AsyncMock(return_value=None)):
            result = runner.invoke(main_mod.cli, ["continue"])
        self.assertEqual(result.exit_code, 1)


if __name__ == "__main__":
    unittest.main()
