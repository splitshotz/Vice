"""Monitor names from EDID, independent of distro and desktop environment.

The kernel exposes EDID per DRM connector, so this works the same on KDE,
GNOME, Hyprland, X11 and Wayland. When EDID is missing the caller keeps its
connector label.
"""

from __future__ import annotations

import re
from pathlib import Path

DRM_ROOT = Path("/sys/class/drm")
_CONNECTOR = re.compile(r"^card\d+-(.+)$")
_HEADER = b"\x00\xff\xff\xff\xff\xff\xff\x00"


def _text(block: bytes) -> str:
    return "".join(chr(c) if 32 <= c < 127 else " " for c in block).strip()


def edid_name(edid: bytes) -> str | None:
    """Monitor name from an EDID base block, or None when absent."""
    if len(edid) < 128 or edid[:8] != _HEADER:
        return None
    for offset in (0x36, 0x48, 0x5A, 0x6C):
        block = edid[offset : offset + 18]
        if block[:5] == b"\x00\x00\x00\xfc\x00" and (name := _text(block[5:])):
            return name
    # Manufacturer ID when no descriptor carries a name.
    pnp = int.from_bytes(edid[8:10], "big")
    letters = [chr(((pnp >> shift) & 0x1F) + 64) for shift in (10, 5, 0)]
    name = "".join(c for c in letters if "A" <= c <= "Z")
    return name if len(name) >= 2 else None


def monitor_names() -> dict[str, str]:
    """Human names keyed by connector id (DP-1, HDMI-A-1, ...)."""
    names: dict[str, str] = {}
    try:
        entries = sorted(DRM_ROOT.iterdir())
    except OSError:
        return names
    for entry in entries:
        match = _CONNECTOR.match(entry.name)
        if not match:
            continue
        try:
            if (entry / "status").read_text().strip() == "disconnected":
                continue
            name = edid_name((entry / "edid").read_bytes())
        except OSError:
            continue
        if name:
            names[match.group(1)] = name
    return names


def lookup_name(names: dict[str, str], ident: str) -> str | None:
    """Tolerate case and punctuation differences in connector ids."""
    if ident in names:
        return names[ident]
    key = re.sub(r"[^a-z0-9]", "", ident.lower())
    if not key:
        return None
    for connector, name in names.items():
        if re.sub(r"[^a-z0-9]", "", connector.lower()) == key:
            return name
    return None
