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

from vice.media import cleanup_temp_files, get_duration, probe_media

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def _make_video(path: Path, *, fragmented: bool, duration: float = 1.0) -> None:
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc=duration={duration}:size=128x72:rate=10",
    ]
    if fragmented:
        # Fragmented MP4 has no per-stream duration tags, this is what
        # gpu-screen-recorder writes for replay clips.
        cmd += ["-movflags", "frag_keyframe+empty_moov"]
    cmd += ["-y", str(path)]
    subprocess.run(cmd, check=True, timeout=60)


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe not installed")
class ProbeMediaTests(unittest.IsolatedAsyncioTestCase):
    async def test_probe_reads_duration_of_regular_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            _make_video(clip, fragmented=False)
            meta = await probe_media(clip)

        self.assertIsNotNone(meta)
        self.assertEqual(meta["width"], 128)
        self.assertEqual(meta["height"], 72)
        self.assertGreater(meta["duration"], 0.5)

    async def test_probe_reads_duration_of_fragmented_mp4(self) -> None:
        """Regression test for #81: fragmented MP4 has no stream duration
        tag, and probing only the stream field reported 0 for healthy
        clips, triggering bogus timeouts and a destructive remux."""
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            _make_video(clip, fragmented=True)
            meta = await probe_media(clip)
            duration = await get_duration(clip)

        self.assertIsNotNone(meta)
        self.assertGreater(meta["duration"], 0.5)
        self.assertGreater(duration, 0.5)

    async def test_probe_returns_none_for_garbage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            junk = Path(tmp) / "junk.mp4"
            junk.write_bytes(b"this is not a video")
            meta = await probe_media(junk)

        self.assertIsNone(meta)


class CleanupTempFilesTests(unittest.TestCase):
    def test_preserves_recordings_with_legacy_temporary_suffixes(self) -> None:
        from vice.recorder import _next_clip_path, _next_session_path

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            recordings = [
                _next_clip_path(out, template="clip_$n.wm"),
                _next_session_path(out, template="session_$n.trim"),
                out / "legacy.trimming.mkv",
                out / "legacy.mp4.fix.mp4",
                out / "legacy.export.mp4",
                out / "legacy.annotating.png",
                out / "Vice_Clip_1.mp4",
            ]
            for path in recordings:
                path.write_bytes(b"original recording")
            cleanup_temp_files(out)
            for path in recordings:
                with self.subTest(name=path.name):
                    self.assertTrue(path.exists())
                    self.assertEqual(path.read_bytes(), b"original recording")

    def test_cleans_owned_abandoned_scratch_but_not_active_or_unrecognized(self) -> None:
        from vice import media

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            active = media.MediaScratch(out, ".mp4")
            orphan = media.MediaScratch(out, ".mkv")
            unexpected = media.MediaScratch(out, ".png")
            self.addCleanup(active.close)
            self.addCleanup(orphan.close)
            self.addCleanup(unexpected.close)
            for scratch in (active, orphan, unexpected):
                scratch.path.write_bytes(b"partial")
            extra = unexpected.directory / "keep.txt"
            extra.write_bytes(b"user content")
            unmarked = out / ".vice-media-unmarked"
            unmarked.mkdir()
            (unmarked / "output.mp4").write_bytes(b"user content")
            link = out / ".vice-media-link"
            link.symlink_to(unmarked, target_is_directory=True)

            # Simulate a restart with only the first operation still active.
            with mock.patch.object(media, "_active_scratch", {active.directory}):
                cleanup_temp_files(out)

            self.assertTrue(active.path.exists())
            self.assertFalse(orphan.directory.exists())
            self.assertEqual(extra.read_bytes(), b"user content")
            self.assertTrue(unexpected.path.exists())
            self.assertEqual((unmarked / "output.mp4").read_bytes(), b"user content")
            self.assertTrue(link.is_symlink())

    def test_each_scratch_output_is_unique_and_invisible_to_replay_discovery(self) -> None:
        from vice.media import MediaScratch
        from vice.recorder import _media_file_names

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with MediaScratch(out, ".mp4") as first, MediaScratch(out, ".mp4") as second:
                self.assertNotEqual(first, second)
                first.write_bytes(b"one")
                second.write_bytes(b"two")
                self.assertEqual(_media_file_names(out), set())
                self.assertEqual(first.read_bytes(), b"one")
                self.assertEqual(second.read_bytes(), b"two")
            self.assertEqual(list(out.iterdir()), [])

    def test_missing_directory_is_a_noop(self) -> None:
        cleanup_temp_files(Path("/nonexistent/vice-test-dir"))


class RemuxGuardTests(unittest.IsolatedAsyncioTestCase):
    """_remux_moov must never replace a clip with a worse file."""

    async def test_remux_keeps_original_when_output_is_truncated(self) -> None:
        from vice.share import _remux_moov

        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "clip.mp4"
            original.write_bytes(b"x" * 10_000)
            neighbor = original.with_suffix(".mp4.fix.mp4")
            neighbor.write_bytes(b"another recording")

            class _Proc:
                returncode = 0

                async def communicate(self):
                    return None, None

            async def _fake_exec(*cmd, **_kwargs):
                # ffmpeg "succeeds" but emits a near-empty file, like the
                # 0.02 s remuxes reported in #81.
                Path(cmd[-1]).write_bytes(b"tiny")
                return _Proc()

            async def _fake_probe(_: Path):
                return {"width": 128, "height": 72, "duration": 0.02}

            with mock.patch(
                "vice.share.asyncio.create_subprocess_exec", new=_fake_exec
            ):
                with mock.patch("vice.share.probe_media", new=_fake_probe):
                    replaced = await _remux_moov(original)

            self.assertFalse(replaced)
            self.assertEqual(original.read_bytes(), b"x" * 10_000)
            self.assertEqual(neighbor.read_bytes(), b"another recording")
            self.assertEqual(list(Path(tmp).glob(".vice-media-*")), [])

    async def test_remux_replaces_original_when_output_is_sane(self) -> None:
        from vice.share import _remux_moov

        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "clip.mp4"
            original.write_bytes(b"x" * 10_000)
            neighbor = original.with_suffix(".mp4.fix.mp4")
            neighbor.write_bytes(b"another recording")

            class _Proc:
                returncode = 0

                async def communicate(self):
                    return None, None

            async def _fake_exec(*cmd, **_kwargs):
                Path(cmd[-1]).write_bytes(b"y" * 9_800)
                return _Proc()

            async def _fake_probe(_: Path):
                return {"width": 128, "height": 72, "duration": 14.9}

            with mock.patch(
                "vice.share.asyncio.create_subprocess_exec", new=_fake_exec
            ):
                with mock.patch("vice.share.probe_media", new=_fake_probe):
                    replaced = await _remux_moov(original)

            self.assertTrue(replaced)
            self.assertEqual(original.read_bytes(), b"y" * 9_800)
            self.assertEqual(neighbor.read_bytes(), b"another recording")
            self.assertEqual(list(Path(tmp).glob(".vice-media-*")), [])


class RecorderScratchTests(unittest.IsolatedAsyncioTestCase):
    async def test_postprocessing_never_touches_another_recording_at_old_scratch_name(self):
        from vice import recorder
        from vice.config import RecordingConfig

        for operation, suffix in (
            ("trim", ".trim.mp4"), ("watermark", ".wm.mp4"),
            ("mix", ".mix.mp4"), ("levels", ".levels.mp4"),
        ):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                original = out / "clip.mp4"
                original.write_bytes(b"original")
                neighbor = original.with_suffix(suffix)
                neighbor.write_bytes(b"another recording")
                outputs = []

                async def duration(path):
                    return 6.0 if path == original else 3.0

                async def encode(*cmd, **kwargs):
                    output = Path(cmd[-1])
                    outputs.append(output)
                    output.write_bytes(b"processed")
                    proc = mock.Mock(returncode=0)
                    proc.communicate = mock.AsyncMock(return_value=(b"", b""))
                    return proc

                rc = RecordingConfig(capture_audio=True, capture_microphone=True, microphone_volume=0.5)
                with mock.patch.object(recorder.asyncio, "create_subprocess_exec", side_effect=encode), \
                     mock.patch.object(recorder, "_get_duration", side_effect=duration), \
                     mock.patch.object(recorder, "_count_audio_streams", new=mock.AsyncMock(return_value=2)), \
                     mock.patch.object(recorder, "_separate_track_layout", return_value=(["desktop"], False)), \
                     mock.patch.object(recorder, "_track_volumes", return_value=[0.5]), \
                     mock.patch.object(recorder, "_audio_stream_codecs", new=mock.AsyncMock(return_value=[("aac", 128000)])):
                    if operation == "trim":
                        await recorder._trim_to_last_n_seconds(original, 3)
                    elif operation == "watermark":
                        await recorder._apply_watermark(original)
                    elif operation == "mix":
                        await recorder._apply_volume_mix(original, rc)
                    else:
                        await recorder._apply_track_volumes(original, rc)
                self.assertTrue(outputs)
                self.assertTrue(all(p.parent != out for p in outputs))
                self.assertEqual(original.read_bytes(), b"processed")
                self.assertEqual(neighbor.read_bytes(), b"another recording")
                self.assertEqual(list(out.glob(".vice-media-*")), [])


if __name__ == "__main__":
    unittest.main()
