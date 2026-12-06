"""Launch Vice at session start.

Vice is a Linux desktop app, so the OS mechanism is the XDG autostart
directory. Nothing is installed until the user opts in, and turning the
setting off removes only Vice's own entry.
"""

from __future__ import annotations

import logging
import os
import platform
import shlex
import shutil
import sys
from pathlib import Path

from .runtime import VICE_FLATPAK_ID, actual_home_dir, in_vice_flatpak

log = logging.getLogger("vice.startup")

AUTOSTART_FILE = "io.github.splitshotz.Vice.autostart.desktop"


def autostart_path() -> Path:
    if in_vice_flatpak():
        # The host session manager reads the real home, not Flatpak's sandbox.
        return actual_home_dir() / ".config" / "autostart" / AUTOSTART_FILE
    base = os.environ.get("XDG_CONFIG_HOME") or str(actual_home_dir() / ".config")
    return Path(base) / "autostart" / AUTOSTART_FILE


def _launch_command() -> tuple[str, str | None]:
    """Return the Exec line and optional working directory for autostart."""
    if in_vice_flatpak():
        # The host session manager cannot see /app/bin/vice-app inside the
        # sandbox; it has to go through flatpak.
        return shlex.join(["flatpak", "run", VICE_FLATPAK_ID, "--startup"]), None
    exe = shutil.which("vice-app")
    if exe:
        return shlex.join([exe, "--startup"]), None
    # Source checkouts have no installed entry point. Keep them launchable
    # without adding a dependency or hard-coding a user's checkout directory.
    root = Path(__file__).resolve().parent.parent
    return shlex.join([sys.executable, "-m", "vice.app", "--startup"]), str(root)


def sync(enabled: bool) -> bool:
    """Make the autostart entry match the saved setting.

    Returns False when the platform has no supported mechanism; the config
    still saves in that case, so the UI can explain the limitation.
    """
    path = autostart_path()
    if platform.system() != "Linux":
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            log.debug("Could not remove stale autostart entry: %s", exc)
        log.info("Launch on startup is only supported on Linux")
        return False
    if not enabled:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Could not remove %s: %s", path, exc)
            return False
        return True

    exec_line, working_dir = _launch_command()
    lines = [
        "[Desktop Entry]",
        "Version=1.0",
        "Type=Application",
        "Name=Vice",
        "Comment=Record and share gameplay clips",
        f"Exec={exec_line}",
        "Icon=vice",
        "Terminal=false",
        "Categories=Game;AudioVideo;",
        "X-GNOME-Autostart-enabled=true",
    ]
    if working_dir:
        lines.append(f"Path={working_dir}")
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp.chmod(0o644)
        tmp.replace(path)
    except OSError as exc:
        log.warning("Could not install %s: %s", path, exc)
        tmp.unlink(missing_ok=True)
        return False
    log.info("Vice will launch at session start from %s", path)
    return True
