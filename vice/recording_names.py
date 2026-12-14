"""Persistent recording kind and logical filename for custom name allocation.

A library indexes videos by stem across containers. The logical filename
retains the template number even if an occupied stem required a suffix.
Store only library-relative filenames; legacy files without an entry are
sessions when they have a default session name, and clips otherwise.
"""
from __future__ import annotations

import json
import logging
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Literal

log = logging.getLogger("vice.recorder")
RecordingKind = Literal["clip", "session"]
NameIndex = dict[str, tuple[RecordingKind, str]]
_INDEX_FILE = ".vice-recording-names.json"
_LEGACY_SESSION = re.compile(r"^Vice_Session_\d+(?:_.+)?\.(?:mp4|mkv)$")


def _valid_filename(name: object) -> bool:
    if not isinstance(name, str) or "\0" in name:
        return False
    if Path(name).name != name or Path(name).suffix not in (".mp4", ".mkv"):
        return False
    try:
        name.encode("utf-8")
    except UnicodeError:
        return False
    return True


def _preserve_damaged_index(directory: Path, data: bytes) -> None:
    # Keep the exact damaged bytes, not a re-serialization. A unique backup
    # prevents later recovery attempts from overwriting an earlier one.
    with tempfile.NamedTemporaryFile(
        mode="wb", dir=directory, prefix=".vice-recording-names-corrupt-",
        suffix=".json", delete=False,
    ) as backup:
        backup.write(data)
        backup.flush()
        os.fsync(backup.fileno())


def load_index(directory: Path) -> NameIndex:
    """Load valid entries, recovering damaged metadata only after preserving it."""
    path = directory / _INDEX_FILE
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    # Do not read a symlink, pipe, device or other unexpected index object.
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("Recording name index is not a regular file")
        data = stream.read()

    damaged = False
    try:
        raw = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raw = {}
        damaged = True
    if not isinstance(raw, dict):
        raw = {}
        damaged = True

    entries: NameIndex = {}
    for name, entry in raw.items():
        if (not _valid_filename(name)
                or not isinstance(entry, list) or len(entry) != 2
                or entry[0] not in ("clip", "session")
                or not _valid_filename(entry[1])):
            damaged = True
            continue
        entries[name] = (entry[0], entry[1])

    if damaged:
        # If either write fails, propagate the error and leave the original
        # index in place. The caller can still choose a safe default name.
        _preserve_damaged_index(directory, data)
        save_index(directory, entries)
        log.warning("Recovered recording name index; preserved damaged metadata in a backup")
    # Unindexed filenames continue to use the legacy heuristic. Do not write
    # guesses into the index as though they were recovered identities.
    return entries


def save_index(directory: Path, entries: NameIndex) -> None:
    # Atomic replacement avoids leaving half-written JSON after an interruption.
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=directory,
            prefix=".vice-recording-names-", delete=False,
        ) as stream:
            tmp = Path(stream.name)
            json.dump(entries, stream, ensure_ascii=False)
        tmp.replace(directory / _INDEX_FILE)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def identify(name: str, entries: NameIndex) -> tuple[RecordingKind, str]:
    return entries.get(name, ("session" if _LEGACY_SESSION.fullmatch(name) else "clip", name))


def renamed(old: Path, new: Path) -> None:
    if old == new:
        return
    try:
        entries = load_index(old.parent)
        kind, _ = identify(old.name, entries)
        tracked = entries.pop(old.name, None)
        # An in-app rename changes the name used for subsequent numbering, as
        # it did before custom sessions. Preserve its recording kind.
        entries.pop(new.name, None)
        if tracked is not None or kind != identify(new.name, {})[0]:
            entries[new.name] = (kind, new.name)
        if tracked is not None or entries or (old.parent / _INDEX_FILE).exists():
            save_index(old.parent, entries)
    except (OSError, ValueError) as exc:
        log.warning("Could not update recording name index after rename: %s", exc)


def deleted(path: Path) -> None:
    try:
        entries = load_index(path.parent)
        if entries.pop(path.name, None) is not None:
            save_index(path.parent, entries)
    except (OSError, ValueError) as exc:
        log.warning("Could not update recording name index after deletion: %s", exc)


def copied_clip(path: Path) -> None:
    # A trimmed copy is a clip, even when derived from a session.
    try:
        entries = load_index(path.parent)
        if path.name in entries or identify(path.name, {})[0] != "clip":
            entries[path.name] = ("clip", path.name)
            save_index(path.parent, entries)
    except (OSError, ValueError) as exc:
        log.warning("Could not update recording name index after trim copy: %s", exc)
