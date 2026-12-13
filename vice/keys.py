"""Keyboard visualiser: which keys it shows, and the keys kept beside clips.

Only the keys in LAYOUT are ever looked at. A chat message typed mid-game
cannot be read back out of a clip's sidecar, because the letters it would
need were never stored (#209).
"""

from __future__ import annotations

import json
import re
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

# The extended panel: the left side of the keyboard from 1 to 6 and Q to B,
# Caps and Alt, for games with more binds than movement (#258). Widths are in
# half units, which is what the UI's grid can draw.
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


def _keys(ids: str) -> list[tuple[Optional[str], str, float]]:
    return [(k, k, 1) for k in ids.split()]


# The whole main block of a keyboard. Ids are the evdev name without KEY_,
# except the keys the smaller panels already name (SHIFT, CTRL, ALT, CAPS).
LAYOUT_KEYBOARD: list[list[tuple[Optional[str], str, float]]] = [
    [("ESC", "Esc", 1), (None, "", 0.5), *_keys("F1 F2 F3 F4"), (None, "", 0.5),
     *_keys("F5 F6 F7 F8"), (None, "", 0.5), *_keys("F9 F10 F11 F12")],
    [("GRAVE", "`", 1), *_keys("1 2 3 4 5 6 7 8 9 0"), ("MINUS", "-", 1), ("EQUAL", "=", 1),
     ("BACKSPACE", "Bksp", 2)],
    [("TAB", "Tab", 1.5), *_keys("Q W E R T Y U I O P"), ("LEFTBRACE", "[", 1),
     ("RIGHTBRACE", "]", 1), ("BACKSLASH", "\\", 1.5)],
    [("CAPS", "Caps", 2), *_keys("A S D F G H J K L"), ("SEMICOLON", ";", 1),
     ("APOSTROPHE", "'", 1), ("ENTER", "Enter", 2)],
    [("SHIFT", "Shift", 2.5), *_keys("Z X C V B N M"), ("COMMA", ",", 1), ("DOT", ".", 1),
     ("SLASH", "/", 1)],
    [("CTRL", "Ctrl", 1.5), ("LEFTMETA", "Win", 1.5), ("ALT", "Alt", 1.5), ("SPACE", "", 6)],
]

# The mouse buttons, a row of their own under any panel when asked for.
MOUSE_ROW: list[tuple[Optional[str], str, float]] = [
    ("MOUSE_LEFT", "LMB", 1.5), ("MOUSE_MIDDLE", "MMB", 1), ("MOUSE_RIGHT", "RMB", 1.5),
    (None, "", 0.5), ("MOUSE_BACK", "M4", 1), ("MOUSE_FORWARD", "M5", 1),
]

# Layouts a panel is drawn from. "none" is an empty one, for presets built
# from scratch, whose keys all go on rows of their own.
KEY_SETS: dict[str, list[list[tuple[Optional[str], str, float]]]] = {
    "compact": LAYOUT,
    "full": LAYOUT_FULL,
    "keyboard": LAYOUT_KEYBOARD,
    "none": [],
}
DEFAULT_KEY_SET = "compact"

# Built-in key presets, by id, onto the layout each draws whole. "standard"
# is the panel Vice has always had and stays the default. User presets live
# in overlay.key_presets and name one of these layouts as their base.
BUILTIN_PRESETS: dict[str, str] = {
    "standard": "compact",
    "extended": "full",
    "keyboard": "keyboard",
}
DEFAULT_KEY_PRESET = "standard"

# A panel travels as one string, to the overlay process and into a clip's
# saved keys: "<layout>", then "|<ids>" when only some keys (or keys from
# off the layout) are on it, then "+mouse" for the mouse row.
MOUSE_SUFFIX = "+mouse"
MAX_PRESET_KEYS = 120
_KEY_ID = re.compile(r"^[A-Z0-9_]{1,20}$")

# evdev names onto layout ids. Left and right modifiers are one key on screen.
EVDEV_TO_KEY: dict[str, str] = {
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


def key_id(name: object) -> Optional[str]:
    """The panel id of a key: an evdev name ("KEY_I", "KEY_LEFTSHIFT"), a
    captured combo (its main key), or an id already ("I", "SHIFT"). None for
    anything that cannot be a key."""
    value = str(name or "").strip().upper().split("+")[-1]
    if value in EVDEV_TO_KEY:
        return EVDEV_TO_KEY[value]
    value = value.removeprefix("KEY_")
    mapped = EVDEV_TO_KEY.get(f"KEY_{value}")
    if mapped:
        return mapped
    if not _KEY_ID.match(value) or value in {"RESERVED", "UNKNOWN"} or value.startswith("BTN_"):
        return None
    return value


def normalize_preset_keys(raw: object) -> list[str]:
    """A preset's keys as panel ids, deduplicated, in order."""
    items = raw if isinstance(raw, (list, tuple)) else []
    out: list[str] = []
    for item in items:
        key = key_id(item)
        if key is not None and key not in MOUSE_KEYS and key not in out:
            out.append(key)
        if len(out) >= MAX_PRESET_KEYS:
            break
    return out


def _layout_ids(base: str) -> list[str]:
    return [k for row in KEY_SETS[base] for k, _l, _s in row if k is not None]


def _parse_panel(name: object) -> tuple[str, Optional[tuple[str, ...]], bool]:
    value = str(name or "").strip()
    mouse = value.lower().endswith(MOUSE_SUFFIX)
    if mouse:
        value = value[:-len(MOUSE_SUFFIX)]
    base, sep, ids = value.partition("|")
    base = base.strip().lower()
    if base not in KEY_SETS:
        return DEFAULT_KEY_SET, None, mouse
    keys = tuple(normalize_preset_keys(ids.split(","))) if sep else None
    if keys is not None and base != "none" and list(keys) == _layout_ids(base):
        keys = None                       # every key of the layout: just the layout
    if base == "none" and keys is None:
        keys = ()
    return base, keys, mouse


def panel_name(base: object, keys: Optional[Iterable[str]] = None, mouse: bool = False) -> str:
    """One panel string: layout *base*, only *keys* when given (None is the
    whole layout), and the mouse row."""
    layout = str(base or "").strip().lower()
    if layout not in KEY_SETS:
        layout = DEFAULT_KEY_SET
    ids = None if keys is None else normalize_preset_keys(list(keys))
    name = layout + ("|" + ",".join(ids) if ids is not None else "")
    base_, keys_, _ = _parse_panel(name)
    name = base_ + ("|" + ",".join(keys_) if keys_ is not None else "")
    return name + (MOUSE_SUFFIX if mouse else "")


def normalize_key_set(name: object) -> str:
    """*name* as a valid panel string, the default panel for anything else.
    Older names ("compact", "full", "full+mouse") are valid as they are."""
    base, keys, mouse = _parse_panel(name)
    return panel_name(base, keys, mouse)


def _extra_label(key: str) -> str:
    return key if len(key) <= 3 else key[:1] + key[1:5].lower()


# Labels of every key any layout draws, for a key moved onto another panel.
_KNOWN_LABELS: dict[str, str] = {
    k: label for rows in (LAYOUT_KEYBOARD, LAYOUT_FULL, LAYOUT, [MOUSE_ROW])
    for row in rows for k, label, _s in row if k is not None and label
}


def _panel_rows(name: object) -> list[list[tuple[Optional[str], str, float]]]:
    base, keys, mouse = _parse_panel(name)
    if keys is None:
        rows = [list(row) for row in KEY_SETS[base]]
    else:
        # The layout's own keys keep their places, the ones left out leave a
        # gap; keys from off the layout go on rows of their own, 7 to a row.
        chosen = set(keys)
        rows = [[(k, l, s) if k is None or k in chosen else (None, "", s) for k, l, s in row]
                for row in KEY_SETS[base]]
        rows = [row for row in rows if any(k is not None for k, _l, _s in row)]
        on_layout = set(_layout_ids(base))
        added = [k for k in keys if k not in on_layout]
        for at in range(0, len(added), 7):
            rows.append([(k, _KNOWN_LABELS.get(k, _extra_label(k)), 1) for k in added[at:at + 7]])
    if mouse:
        rows.append(list(MOUSE_ROW))
    return rows


def key_set_keys(name: object = DEFAULT_KEY_SET) -> frozenset[str]:
    """Every key id on panel *name*."""
    return frozenset(key for row in _panel_rows(name)
                     for key, _label, _span in row if key is not None)


# How the panel looks. Every value has a default that is the overlay's own
# look, so an empty look changes nothing. Colours are "#rrggbb", or "" for
# the theme's own.
LOOK_DEFAULTS: dict = {
    "panel_opacity": 0.88,   # the panel behind the keys, 0 to 1
    "key_opacity": 1.0,      # idle keys, 0 to 1; a held key is always solid
    "radius": 1.0,           # corner roundness, times the usual
    "gap": 1.0,              # space between keys, times the usual
    "label_size": 1.0,       # key labels, times the usual
    "panel_color": "",
    "key_color": "",
    "held_color": "",
    "text_color": "",
    "pressed_only": False,   # show a key only while it is held
    "fade_ms": 160,          # how long a released key takes to fade back
}
_LOOK_RANGES = {"panel_opacity": (0.0, 1.0), "key_opacity": (0.0, 1.0), "radius": (0.0, 2.0),
                "gap": (0.0, 3.0), "label_size": (0.5, 2.0), "fade_ms": (0, 3000)}
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")


def normalize_look(raw: object) -> dict:
    """Only the look settings that differ from the defaults, each valid. An
    empty dict is the default look."""
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for name, default in LOOK_DEFAULTS.items():
        if name not in raw:
            continue
        value = raw[name]
        if isinstance(default, bool):
            value = bool(value)
        elif isinstance(default, str):
            value = str(value or "").strip().lower()
            if value and not _COLOUR.match(value):
                continue
        else:
            try:
                lo, hi = _LOOK_RANGES[name]
                value = type(default)(max(lo, min(float(value), hi)))
            except (TypeError, ValueError):
                continue
            if isinstance(value, float):
                value = round(value, 2)
        if value != default:
            out[name] = value
    return out


def effective_look(look: object, presets: Iterable[dict] = (), preset: object = None) -> dict:
    """The look in force: the overlay's own over the defaults, or, when the
    chosen preset has a look of its own, that one instead. A preset's look
    replaces the overlay's whole, so a setting turned back to its default
    there is not overridden by the overlay's."""
    name = str(preset or "").strip()
    for item in presets:
        if (isinstance(item, dict) and str(item.get("name", "")).strip() == name
                and isinstance(item.get("look"), dict)):
            return {**LOOK_DEFAULTS, **normalize_look(item["look"])}
    return {**LOOK_DEFAULTS, **normalize_look(look)}


def normalize_presets(raw: object) -> list[dict]:
    """User key presets as {"name", "base", "keys"}: named, unique by name,
    never named like a built-in, keys as panel ids."""
    items = raw if isinstance(raw, (list, tuple)) else []
    out: list[dict] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()[:40]
        if not name or name.lower() in seen or name.lower() in BUILTIN_PRESETS:
            continue
        base = str(item.get("base", "none")).strip().lower()
        if base not in KEY_SETS:
            base = "none"
        entry = {"name": name, "base": base, "keys": normalize_preset_keys(item.get("keys"))}
        # A preset's own look, in place of the overlay's; absent means the overlay's.
        if isinstance(item.get("look"), dict):
            entry["look"] = normalize_look(item["look"])
        out.append(entry)
        seen.add(name.lower())
    return out


def preset_panel(preset: object, presets: Iterable[dict] = (), mouse: bool = False) -> str:
    """The panel string for key preset *preset*: a built-in id or the name
    of one of *presets*. An unknown one is the default."""
    name = str(preset or "").strip()
    if name.lower() in BUILTIN_PRESETS:
        return panel_name(BUILTIN_PRESETS[name.lower()], None, mouse)
    for item in presets:
        if isinstance(item, dict) and str(item.get("name", "")).strip() == name:
            return panel_name(item.get("base", "none"), item.get("keys") or [], mouse)
    return panel_name(BUILTIN_PRESETS[DEFAULT_KEY_PRESET], None, mouse)


# Every key id a built-in layout has, for settings that name keys (keys_hidden).
LAYOUT_KEYS = frozenset(k for rows in KEY_SETS.values() for row in rows
                        for k, _l, _s in row if k is not None) | MOUSE_KEYS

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
    "azerty": {"Q": "A", "W": "Z", "A": "Q", "Z": "W", "SEMICOLON": "M", "M": ","},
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
        if key is None and evdev_name.startswith("KEY_"):
            key = evdev_name[4:]          # any other key, read only if it is on the panel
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

    def peek(self, evdev_name: str) -> Optional[str]:
        """The panel id *evdev_name* would light, without recording it."""
        key = EVDEV_TO_KEY.get(evdev_name)
        if key is None and evdev_name.startswith("KEY_"):
            key = evdev_name[4:]
        if key is None or key in self.hidden or key not in self.allowed:
            return None
        return key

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
    # Keys of the panel it was read for, which may include added ones.
    known = LAYOUT_KEYS | key_set_keys(data.get("set"))
    return [k for k in keys if isinstance(k, list) and len(k) == 3 and k[2] in known]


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
