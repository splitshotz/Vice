"""Keyboard visualiser: which keys it shows, and the keys kept beside clips.

Only the keys in LAYOUT are ever looked at. A chat message typed mid-game
cannot be read back out of a clip's sidecar, because the letters it would
need were never stored (#209).
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from pathlib import Path
from typing import Iterable, Optional

from .runtime import actual_home_dir

log = logging.getLogger(__name__)

KEYS_DIR = actual_home_dir() / ".local" / "share" / "vice" / "keys"

# Rows of (key id, label, width in key units). None is a gap. Every row is
# 5.5 units wide.
LAYOUT: list[list[tuple[Optional[str], str, float]]] = [
    [(None, "", 0.5), ("1", "1", 1), ("2", "2", 1), ("3", "3", 1), ("4", "4", 1), ("5", "5", 1)],
    [("TAB", "Tab", 1.5), ("Q", "Q", 1), ("W", "W", 1), ("E", "E", 1), ("R", "R", 1)],
    [("SHIFT", "Shift", 1.5), ("A", "A", 1), ("S", "S", 1), ("D", "D", 1), ("F", "F", 1)],
    [("CTRL", "Ctrl", 1.5), ("SPACE", "", 4)],
]

# The full panel, for games that use more than movement: the left side of the
# keyboard from 1 to 6 and Q to B, Caps and Alt (#258). Widths are in half
# units, which is what the UI's grid can draw.
LAYOUT_FULL: list[list[tuple[Optional[str], str, float]]] = [
    [(None, "", 0.5), ("1", "1", 1), ("2", "2", 1), ("3", "3", 1), ("4", "4", 1), ("5", "5", 1),
     ("6", "6", 1)],
    [("TAB", "Tab", 1.5), ("Q", "Q", 1), ("W", "W", 1), ("E", "E", 1), ("R", "R", 1), ("T", "T", 1),
     ("Y", "Y", 1)],
    [("CAPS", "Caps", 1.5), ("A", "A", 1), ("S", "S", 1), ("D", "D", 1), ("F", "F", 1), ("G", "G", 1),
     ("H", "H", 1)],
    [("SHIFT", "Shift", 2), ("Z", "Z", 1), ("X", "X", 1), ("C", "C", 1), ("V", "V", 1), ("B", "B", 1)],
    [("CTRL", "Ctrl", 1.5), ("ALT", "Alt", 1.5), ("SPACE", "", 4.5)],
]

# The mouse buttons, a row of their own under either panel when asked for.
MOUSE_ROW: list[tuple[Optional[str], str, float]] = [
    ("MOUSE_LEFT", "LMB", 1.5), ("MOUSE_MIDDLE", "MMB", 1), ("MOUSE_RIGHT", "RMB", 1.5),
    (None, "", 0.5), ("MOUSE_BACK", "M4", 1), ("MOUSE_FORWARD", "M5", 1),
]

# Which panel the overlay draws, and so which keys it reads at all. "compact"
# is the one Vice has always had; only the keys of the chosen panel are ever
# recorded, so a smaller panel still keeps less of what is typed. A panel name
# may end in "+mouse" for the mouse row under it, which is how the two
# settings (overlay.keys_set, overlay.keys_mouse) travel as one value to the
# overlay process and into a clip's saved keys.
KEY_SETS: dict[str, list[list[tuple[Optional[str], str, float]]]] = {
    "compact": LAYOUT,
    "full": LAYOUT_FULL,
}
DEFAULT_KEY_SET = "compact"
MOUSE_SUFFIX = "+mouse"


def panel_name(key_set: object, mouse: bool = False) -> str:
    """One panel name from the two settings."""
    base = normalize_key_set(key_set).removesuffix(MOUSE_SUFFIX)
    return base + MOUSE_SUFFIX if mouse else base


def _panel_rows(name: object) -> list[list[tuple[Optional[str], str, float]]]:
    name = normalize_key_set(name)
    base = KEY_SETS[name.removesuffix(MOUSE_SUFFIX)]
    return base + [MOUSE_ROW] if name.endswith(MOUSE_SUFFIX) else base


# evdev names onto layout ids. Left and right modifiers are one key on screen.
EVDEV_TO_KEY: dict[str, str] = {
    **{f"KEY_{n}": n for n in "123456"},
    **{f"KEY_{c}": c for c in "QWERTYASDFGHZXCVB"},
    "KEY_TAB": "TAB",
    "KEY_CAPSLOCK": "CAPS",
    "KEY_LEFTSHIFT": "SHIFT",
    "KEY_RIGHTSHIFT": "SHIFT",
    "KEY_LEFTCTRL": "CTRL",
    "KEY_RIGHTCTRL": "CTRL",
    "KEY_LEFTALT": "ALT",
    "KEY_RIGHTALT": "ALT",
    "KEY_SPACE": "SPACE",
    "BTN_LEFT": "MOUSE_LEFT",
    "BTN_RIGHT": "MOUSE_RIGHT",
    "BTN_MIDDLE": "MOUSE_MIDDLE",
    "BTN_SIDE": "MOUSE_BACK",
    "BTN_EXTRA": "MOUSE_FORWARD",
}

# Ids of the mouse buttons, which come from pointer devices rather than
# keyboards and are only listened to while the panel shows one of them.
MOUSE_KEYS = frozenset(k for k in EVDEV_TO_KEY.values() if k.startswith("MOUSE_"))


def normalize_key_set(name: object) -> str:
    """*name* when it is a known panel (optionally with "+mouse"), the
    default otherwise."""
    value = str(name or "").strip().lower()
    base = value.removesuffix(MOUSE_SUFFIX)
    if base not in KEY_SETS:
        return DEFAULT_KEY_SET
    return value


def key_set_keys(name: object = DEFAULT_KEY_SET) -> frozenset[str]:
    """Every key id on panel *name*."""
    return frozenset(key for row in _panel_rows(name)
                     for key, _label, _span in row if key is not None)


LAYOUT_KEYS = frozenset(EVDEV_TO_KEY.values())

# Keyboard layouts the panel can be labelled for. Key ids, and so the keys
# saved beside clips and the keys taken off the panel, name the physical key
# evdev reports (KEY_Q is the key right of Tab on every keyboard), so a layout
# only changes what is printed on a key, never which key lights up. LAYOUT
# above is the QWERTY one.
KEY_LAYOUTS = ("qwerty", "azerty")
DEFAULT_KEY_LAYOUT = "qwerty"

# Labels that differ from LAYOUT's, by key id. On AZERTY the physical Q, W and
# A keys print A, Z and Q. The number row keeps 1 to 5, the names games and
# players use for those keys.
_LAYOUT_LABELS: dict[str, dict[str, str]] = {
    "azerty": {"Q": "A", "W": "Z", "A": "Q", "Z": "W"},
}


def normalize_key_layout(name: object) -> str:
    """*name* when it is a known layout, the default otherwise."""
    value = str(name or "").strip().lower()
    return value if value in KEY_LAYOUTS else DEFAULT_KEY_LAYOUT


def layout_rows(name: object = DEFAULT_KEY_LAYOUT,
                key_set: object = DEFAULT_KEY_SET) -> list[list[tuple[Optional[str], str, float]]]:
    """Panel *key_set* with the labels of layout *name*. Same keys, same
    widths."""
    labels = _LAYOUT_LABELS.get(normalize_key_layout(name), {})
    return [[(key, labels.get(key, label) if key is not None else label, span)
             for key, label, span in row] for row in _panel_rows(key_set)]


class KeyRing:
    """Presses and releases of layout keys over the last *horizon* seconds,
    in memory only."""

    def __init__(self, horizon: float, key_set: str = DEFAULT_KEY_SET) -> None:
        self.horizon = horizon
        # Keys the user took off the panel: never recorded (#258).
        self.hidden: frozenset[str] = frozenset()
        # Keys on the chosen panel. Anything else is never recorded, so the
        # small panel keeps as little of what is typed as it always has.
        self.allowed: frozenset[str] = key_set_keys(key_set)
        self._events: deque[tuple[float, str, bool]] = deque()
        # Several physical keys can share one layout key (both shifts), so a
        # key is up only when every one of them is.
        self._held: dict[str, set[str]] = {}

    def record(self, evdev_name: str, down: bool, at: Optional[float] = None) -> Optional[tuple[str, bool]]:
        """Note one key event. Returns (layout key, now down) when what the
        layout shows changed, None otherwise."""
        key = EVDEV_TO_KEY.get(evdev_name)
        if key is None or key in self.hidden or key not in self.allowed:
            return None
        now = time.monotonic() if at is None else at
        held = self._held.setdefault(key, set())
        was_down = bool(held)
        if down:
            held.add(evdev_name)
        else:
            held.discard(evdev_name)
        if bool(held) == was_down:
            return None
        self._events.append((now, key, bool(held)))
        self._trim(now)
        return key, bool(held)

    def hide(self, keys: Iterable[str]) -> None:
        """Stop recording *keys*, and forget what was already kept of them."""
        self.hidden = frozenset(keys)
        for key in self.hidden:
            self._held.pop(key, None)
        self._events = deque(e for e in self._events if e[1] not in self.hidden)

    def use_key_set(self, key_set: str) -> None:
        """Record the keys of panel *key_set* from now on, and forget what was
        kept of keys that are not on it."""
        self.allowed = key_set_keys(key_set)
        for key in [k for k in self._held if k not in self.allowed]:
            self._held.pop(key, None)
        self._events = deque(e for e in self._events if e[1] in self.allowed)

    def release_all(self, at: Optional[float] = None) -> list[tuple[str, bool]]:
        """Let go of every held key, as when focus leaves the game: what was
        down ends here instead of staying held until the next press."""
        now = time.monotonic() if at is None else at
        changes = []
        for key, held in list(self._held.items()):
            if held:
                held.clear()
                self._events.append((now, key, False))
                changes.append((key, False))
        self._trim(now)
        return changes

    def _trim(self, now: float) -> None:
        cutoff = now - self.horizon
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()

    def intervals(self, start: float, end: float) -> list[list]:
        """[[from, to, key], ...] for every press overlapping start..end,
        relative to start and clamped to the window."""
        open_at: dict[str, float] = {}
        out: list[list] = []
        for at, key, down in self._events:
            if at > end:
                break
            if down:
                open_at[key] = at
            elif key in open_at:
                begun = open_at.pop(key)
                if at >= start:
                    out.append([max(begun, start) - start, at - start, key])
        for key, begun in open_at.items():
            out.append([max(begun, start) - start, end - start, key])
        out.sort(key=lambda item: (item[0], item[2]))
        return [[round(a, 3), round(b, 3), k] for a, b, k in out if b > a]


def sidecar_path(slug: str) -> Path:
    return KEYS_DIR / f"{slug}.json"


def save_sidecar(slug: str, intervals: list[list], key_set: str = DEFAULT_KEY_SET) -> None:
    """Write a clip's keys, and which panel they were read for, readable by
    the user only."""
    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    path = sidecar_path(slug)
    tmp = path.with_suffix(".json.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        data: dict = {"version": 1, "keys": intervals}
        if normalize_key_set(key_set) != DEFAULT_KEY_SET:
            # Older sidecars have no set and were all read for the compact one.
            data["set"] = normalize_key_set(key_set)
        json.dump(data, fh)
    tmp.replace(path)


def load_sidecar_set(slug: str) -> str:
    """The panel a clip's keys were read for; compact for older sidecars."""
    try:
        data = json.loads(sidecar_path(slug).read_text())
    except (OSError, ValueError):
        return DEFAULT_KEY_SET
    return normalize_key_set(data.get("set") if isinstance(data, dict) else None)


def load_sidecar(slug: str) -> Optional[list[list]]:
    try:
        data = json.loads(sidecar_path(slug).read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("Cannot read the keys saved with %s: %s", slug, exc)
        return None
    keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(keys, list):
        return None
    return [k for k in keys if isinstance(k, list) and len(k) == 3 and k[2] in LAYOUT_KEYS]


def move_sidecar(old_slug: str, new_slug: str) -> None:
    try:
        sidecar_path(old_slug).replace(sidecar_path(new_slug))
    except FileNotFoundError:
        pass
    except OSError as exc:
        log.warning("Could not move the keys saved with %s: %s", old_slug, exc)


def delete_sidecar(slug: str) -> None:
    try:
        sidecar_path(slug).unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        log.warning("Could not delete the keys saved with %s: %s", slug, exc)


def cut_intervals(intervals: Iterable[list], start: float, end: float) -> list[list]:
    """The part of *intervals* inside start..end, re-based to start, for a
    trim."""
    out = []
    for a, b, key in intervals:
        lo, hi = max(a, start), min(b, end)
        if hi > lo:
            out.append([round(lo - start, 3), round(hi - start, 3), key])
    return out
