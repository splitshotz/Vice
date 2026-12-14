"""Persistent recording kind and logical filename for custom name allocation.

A library indexes videos by stem across containers. The logical filename
retains the template number even if an occupied stem required a suffix.
Store only library-relative filenames; legacy files without an entry are
sessions when they have a default session name, and clips otherwise.
"""
from __future__ import annotations

import json
import logging
import re
import tempfile
from pathlib import Path
from typing import Literal

log = logging.getLogger("vice.recorder")
RecordingKind = Literal["clip", "session"]
NameIndex = dict[str, tuple[RecordingKind, str]]
_INDEX_FILE = ".vice-recording-names.json"
_LEGACY_SESSION = re.compile(r"^Vice_Session_\d+(?:_.+)?\.(?:mp4|mkv)$")


def load_index(directory: Path) -> NameIndex:
    try:
        raw = json.loads((directory / _INDEX_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("Invalid recording name index")
    entries: NameIndex = {}
    for name, entry in raw.items():
        if (not isinstance(name, str) or Path(name).name != name
                or not isinstance(entry, list) or len(entry) != 2
                or entry[0] not in ("clip", "session")
                or not isinstance(entry[1], str) or Path(entry[1]).name != entry[1]):
            raise ValueError("Invalid recording name index entry")
        entries[name] = (entry[0], entry[1])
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
