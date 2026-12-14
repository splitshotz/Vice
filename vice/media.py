"""Shared ffprobe helpers for clip files.

Used by both the recorder (clip finalization, trimming) and the share
server (metadata, thumbnails). Kept in one place so duration handling
behaves identically everywhere.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Optional

log = logging.getLogger("vice.media")

# Scratch outputs live in private, unique subdirectories on the destination
# filesystem. A custom recording name can never address a file inside one.
_SCRATCH_PREFIX = ".vice-media-"
_SCRATCH_NAME = re.compile(r"^\.vice-media-[a-z0-9_]+$")
_SCRATCH_MARKER = ".vice-scratch"
_SCRATCH_VERSION = b"Vice media scratch v1\n"
_SCRATCH_EXTENSIONS = {".mp4", ".mkv", ".png", ".jpg", ".jpeg"}
_active_scratch: set[Path] = set()


def _remove_scratch(directory: Path) -> None:
    """Remove only a recognized scratch directory, without following links.

    If unexpected contents are present, preserve the entire directory.
    """
    try:
        if (not _SCRATCH_NAME.fullmatch(directory.name)
                or directory.is_symlink() or not directory.is_dir()
                or directory.stat().st_uid != os.getuid()):
            return
        marker = directory / _SCRATCH_MARKER
        if marker.is_symlink() or not marker.is_file():
            return
        if marker.stat().st_size != len(_SCRATCH_VERSION) or marker.read_bytes() != _SCRATCH_VERSION:
            return
        contents = list(directory.iterdir())
        outputs = [p for p in contents if p != marker]
        if any(p.stem != "output" or p.suffix not in _SCRATCH_EXTENSIONS
               or p.is_symlink() or not p.is_file() for p in outputs):
            return
        for output in outputs:
            output.unlink()
        marker.unlink()
        directory.rmdir()
    except OSError as exc:
        log.warning("Could not clean media scratch directory %s: %s", directory.name, exc)


class MediaScratch:
    """Own one temporary media output beside, but outside, the library.

    Keep it on the destination filesystem so the final replacement is atomic.
    Use as a context manager or explicitly close it when an export job ends.
    """

    def __init__(self, directory: Path, extension: str) -> None:
        if extension not in _SCRATCH_EXTENSIONS:
            raise ValueError(f"Unsupported scratch extension: {extension}")
        self.directory = Path(tempfile.mkdtemp(prefix=_SCRATCH_PREFIX, dir=directory.resolve()))
        try:
            (self.directory / _SCRATCH_MARKER).write_bytes(_SCRATCH_VERSION)
        except OSError:
            # A failed marker write may have left a partial marker. Only
            # remove the path just created by this operation.
            try:
                (self.directory / _SCRATCH_MARKER).unlink(missing_ok=True)
                self.directory.rmdir()
            except OSError:
                pass
            raise
        self.path = self.directory / f"output{extension}"
        _active_scratch.add(self.directory)

    def close(self) -> None:
        _remove_scratch(self.directory)
        _active_scratch.discard(self.directory)

    def __enter__(self) -> Path:
        return self.path

    def __exit__(self, *_exc) -> None:
        self.close()


async def communicate_with_timeout(
    proc: asyncio.subprocess.Process, timeout: float,
) -> tuple[Optional[bytes], Optional[bytes]]:
    """Collect a finite media command, reaping it on timeout or cancellation.

    Keep draining its pipes during cleanup. Waiting only for process exit can
    deadlock when buffered stdout or stderr has filled the pipe transport.
    Recording processes have their own graceful finalization and must not use
    this helper.
    """
    communication = asyncio.create_task(proc.communicate())
    try:
        return await asyncio.wait_for(asyncio.shield(communication), timeout)
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await communication


async def probe_media(path: Path) -> Optional[dict]:
    """Probe *path* with ffprobe.

    Returns ``{"width", "height", "duration", "vcodec", "audio_streams"}``
    or ``None`` when ffprobe fails or the file has no video stream.
    """
    meta, _ = await probe_media_detailed(path)
    return meta


async def probe_media_detailed(path: Path) -> tuple[Optional[dict], str]:
    """Probe *path*, returning the metadata and why it failed.

    Same result as :func:`probe_media`, plus ffprobe's own explanation when
    the probe comes back empty. Vice used to run ffprobe with ``-v quiet``
    and discard stderr, so a clip that could not be read produced a log line
    saying only that JSON parsing failed. That cost #154 three round trips
    with the reporter, so the reason is kept and logged now.

    Duration prefers the container (format) value over the stream value:
    fragmented MP4, which gpu-screen-recorder writes for replay clips, has
    no per-stream duration tag, so reading only the stream field reports 0
    for perfectly healthy files.
    """
    stderr = b""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await communicate_with_timeout(proc, timeout=15)
        data = json.loads(stdout)
    except FileNotFoundError:
        reason = "ffprobe not found, install ffmpeg to read clip metadata"
        log.error("%s", reason)
        return None, reason
    except asyncio.TimeoutError:
        reason = "ffprobe timed out after 15s"
        log.warning("Could not read %s: %s", path.name, reason)
        return None, reason
    except Exception as exc:
        reason = _ffprobe_reason(stderr, path) or str(exc)
        log.warning("Could not read %s: %s", path.name, reason)
        return None, reason

    if proc.returncode != 0 or not data:
        reason = _ffprobe_reason(stderr, path) or f"ffprobe exited {proc.returncode}"
        log.warning("Could not read %s: %s", path.name, reason)
        return None, reason

    video = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video"),
        None,
    )
    if video is None:
        reason = "the file has no video stream"
        log.warning("Could not read %s: %s", path.name, reason)
        return None, reason

    duration = _parse_duration(data.get("format", {}).get("duration"))
    if duration <= 0:
        duration = _parse_duration(video.get("duration"))
    if duration <= 0:
        # Some gpu-screen-recorder and FFmpeg combinations write a complete
        # MP4 with zero duration fields while retaining the video sample
        # count and frame rate. That file is playable, but treating it as
        # unreadable makes Vice discard a valid clip (#154). Estimate only
        # when both values are present and the rate is sane. We keep the
        # zero-duration result for files that do not provide enough evidence.
        duration = _duration_from_video_samples(video)
        # The sample count is only evidence if the frames can be read. A file
        # gpu-screen-recorder 5.13.3 wrote as MP4 on Debian 13 stamps every
        # frame at zero, and FFmpeg's MP4 reader keeps one frame per
        # timestamp, so it reads 1 of 3655. Estimating 60 seconds from the
        # index let that file through to the trim, which replaced the
        # recording with a single frame (#154).
        # A positive estimate means nb_frames already parsed as a count.
        frames = int(video["nb_frames"]) if duration > 0 else 0
        if frames > 1:
            readable = await _readable_video_packets(path)
            if readable is not None and readable * 2 < frames:
                reason = (
                    f"every frame is stamped at the same time, so only "
                    f"{readable} of its {frames} frames can be read"
                )
                log.warning("Could not read %s: %s", path.name, reason)
                return None, reason
    audio = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    audio_tracks = []
    for index, stream in enumerate(audio):
        tags = {k.lower(): v for k, v in stream.get("tags", {}).items()}
        audio_tracks.append({
            "index": index,
            "title": str(tags.get("title", ""))[:200],
            "language": str(tags.get("language", ""))[:32],
            "channels": int(stream.get("channels") or 0),
        })
    return {
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "duration": duration,
        "vcodec": (video.get("codec_name") or "").lower(),
        "audio_streams": len(audio),
        "audio_tracks": audio_tracks,
    }, ""


def _ffprobe_reason(stderr: Optional[bytes], path: Optional[Path] = None) -> str:
    """The most useful line of ffprobe's stderr, short enough for a toast.

    ffprobe prefixes its message with the full path it was given, which is
    redundant next to a log line that already names the file and too long
    for the UI, so it comes off.
    """
    if not stderr:
        return ""
    lines = [
        line.strip()
        for line in stderr.decode("utf-8", "replace").splitlines()
        if line.strip()
    ]
    if not lines:
        return ""
    reason = lines[-1]
    if path:
        prefix = f"{path}: "
        if reason.startswith(prefix):
            reason = reason[len(prefix):]
    return reason[:300]


def _parse_duration(raw) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0
    return value if math.isfinite(value) and value > 0 else 0.0


def _duration_from_video_samples(stream: dict) -> float:
    """Estimate duration from a video stream's sample count and frame rate."""
    try:
        frames = int(stream.get("nb_frames") or 0)
    except (TypeError, ValueError):
        return 0.0
    if frames <= 0:
        return 0.0

    for raw_rate in (stream.get("avg_frame_rate"), stream.get("r_frame_rate")):
        try:
            rate = float(Fraction(str(raw_rate)))
        except (TypeError, ValueError, ZeroDivisionError):
            continue
        if math.isfinite(rate) and 0 < rate <= 1000:
            estimate = frames / rate
            if math.isfinite(estimate) and estimate > 0:
                return estimate
    return 0.0


async def _readable_video_packets(path: Path) -> Optional[int]:
    """How many video packets FFmpeg can actually read, or None if unknown.

    Demuxes without decoding, so it costs a read of the file. None means no
    opinion, and callers must then behave exactly as they did without it.
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0",
            "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await communicate_with_timeout(proc, timeout=30)
        return int(stdout.decode().strip().split(",")[0])
    except Exception as exc:
        log.debug("Could not count packets in %s: %s", path.name, exc)
        return None


async def get_duration(path: Path) -> float:
    """Duration of *path* in seconds, or 0.0 when it cannot be read."""
    meta = await probe_media(path)
    return meta["duration"] if meta else 0.0


def cleanup_temp_files(directory: Path) -> None:
    """Remove abandoned, explicitly owned scratch outputs.

    Old suffix-based temporary names are indistinguishable from legitimate
    custom recordings. Never delete such top-level files automatically.
    """
    if not directory.is_dir():
        return
    for stale in directory.resolve().glob(f"{_SCRATCH_PREFIX}*"):
        if stale not in _active_scratch:
            _remove_scratch(stale)
