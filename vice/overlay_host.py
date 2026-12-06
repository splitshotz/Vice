"""Runs the keyboard overlay process for the daemon and talks to it.

The overlay is a separate process because it needs a GTK main loop and the
daemon is asyncio. It dies with its stdin, so a daemon that goes away takes
the overlay with it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import os
import time
from typing import Callable, Iterable, Optional

from .keys import DEFAULT_KEY_LAYOUT, DEFAULT_KEY_SET, normalize_key_layout, normalize_key_set
from .runtime import has_display, in_vice_flatpak

log = logging.getLogger(__name__)

# Reasons the overlay cannot run that a restart will not fix.
PERMANENT = {"no-layer-shell", "no-gtk"}


class KeyOverlayHost:
    def __init__(self, on_moved: Callable[[int, int], None],
                 on_state: Callable[[], None],
                 command: Optional[list[str]] = None) -> None:
        self._command = command or [sys.executable, "-m", "vice.key_overlay"]
        self._on_moved = on_moved
        self._on_state = on_state
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._reader: Optional[asyncio.Task] = None
        self._wanted = False
        self._place: dict = {}
        self._accent = ""
        self._look: dict = {}
        # Monitors the overlay found the last time it ran, for Settings.
        self.monitors: list[dict] = []
        self._hidden: list[str] = []
        self._layout = DEFAULT_KEY_LAYOUT
        self._key_set = DEFAULT_KEY_SET
        self._moving = False
        self._starts: list[float] = []
        self.error: Optional[str] = None
        # Drawing through XWayland because the compositor hid layer-shell.
        self._x11_fallback = False

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    def state(self) -> dict:
        state = {"running": self.running, "error": self.error, "moving": self._moving}
        if self.monitors:
            state["monitors"] = self.monitors
        return state

    async def sync(self, enabled: bool, place: dict, accent: str, hidden: Iterable[str] = (),
                   layout: str = DEFAULT_KEY_LAYOUT, key_set: str = DEFAULT_KEY_SET,
                   look: Optional[dict] = None) -> None:
        """Bring the overlay in line with the settings. *look* carries the
        panel_opacity and key_opacity settings; unset means the defaults."""
        self._wanted = enabled
        layout = normalize_key_layout(layout)
        key_set = normalize_key_set(key_set)
        changed_layout = layout != self._layout or key_set != self._key_set
        self._layout = layout
        self._key_set = key_set
        changed_place = place != self._place
        look = dict(look or {})
        changed_accent = accent != self._accent or look != self._look
        self._look = look
        changed_hidden = sorted(hidden) != self._hidden
        self._place, self._accent, self._hidden = dict(place), accent, sorted(hidden)
        if not enabled:
            self._moving = False
            await self.stop()
            return
        if not self.running:
            await self._start()
            return
        if changed_place:
            self._send({"t": "place", **self._place})
        if changed_accent:
            self._send(self._style_message())
        if changed_hidden:
            self._send({"t": "hide", "keys": self._hidden})
        if changed_layout:
            self._send(self._layout_message())

    def _style_message(self) -> dict:
        message = {"t": "style", "accent": self._accent}
        if self._look:
            message["look"] = self._look
        return message

    def _layout_message(self) -> dict:
        message = {"t": "layout", "name": self._layout}
        if self._key_set != DEFAULT_KEY_SET:
            # Only a larger panel needs saying; the overlay starts compact.
            message["set"] = self._key_set
        return message

    def key(self, key: str, down: bool) -> None:
        if self.running:
            self._send({"t": "key", "k": key, "d": down})

    def set_moving(self, on: bool) -> None:
        self._moving = bool(on) and self.running
        self._send({"t": "move", "on": self._moving})
        self._on_state()

    async def _start(self) -> None:
        if self.error in PERMANENT:
            return
        if not has_display():
            self.error = "no-display"
            self._on_state()
            return
        now = time.monotonic()
        self._starts = [t for t in self._starts if now - t < 60] + [now]
        if len(self._starts) > 3:
            self.error = "crashed"
            log.warning("The keyboard overlay keeps exiting, not starting it again")
            self._on_state()
            return
        env = None
        if self._x11_fallback:
            env = {k: v for k, v in os.environ.items() if k != "WAYLAND_DISPLAY"}
            env["GDK_BACKEND"] = "x11"
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *self._command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        except OSError as exc:
            self.error = "crashed"
            log.warning("Could not start the keyboard overlay: %s", exc)
            self._on_state()
            return
        self.error = None
        self._send(self._style_message())
        self._send({"t": "place", **self._place})
        if self._hidden:
            self._send({"t": "hide", "keys": self._hidden})
        if self._layout != DEFAULT_KEY_LAYOUT or self._key_set != DEFAULT_KEY_SET:
            # The overlay starts on the default, so only a choice needs saying.
            self._send(self._layout_message())
        self._reader = asyncio.create_task(self._read(self._proc))
        self._on_state()

    def _can_use_x11_instead(self) -> bool:
        return in_vice_flatpak() and not self._x11_fallback and bool(os.environ.get("DISPLAY"))

    async def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.returncode is None:
            try:
                if proc.stdin:
                    proc.stdin.close()
                await asyncio.wait_for(proc.wait(), timeout=2)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
        if self._reader:
            self._reader.cancel()
            self._reader = None
        self._on_state()

    def _send(self, message: dict) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.returncode is not None:
            return
        try:
            proc.stdin.write((json.dumps(message) + "\n").encode())
        except (BrokenPipeError, ConnectionResetError, RuntimeError) as exc:
            log.debug("Keyboard overlay pipe closed: %s", exc)

    async def _read(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        reason: Optional[str] = None
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("t") == "moved":
                self._on_moved(int(message.get("x", 0)), int(message.get("y", 0)))
            elif message.get("t") == "monitors":
                listed = message.get("list")
                self.monitors = [m for m in listed if isinstance(m, dict)] if isinstance(listed, list) else []
                self._on_state()
            elif message.get("t") == "error":
                reason = str(message.get("reason") or "crashed")
        code = await proc.wait()
        stderr = (await proc.stderr.read()).decode(errors="replace").strip() if proc.stderr else ""
        if proc is not self._proc:
            return
        self._proc = None
        self._moving = False
        if reason == "no-layer-shell" and self._can_use_x11_instead():
            # Flatpak gives the sandbox a filtered Wayland socket, and
            # compositors that honour it (Hyprland, KWin) hide layer-shell
            # from it. XWayland still draws a window kept above the game.
            log.info("Layer-shell is not available to the Flatpak, drawing the "
                     "keyboard overlay through XWayland instead")
            self._x11_fallback = True
            if self._wanted:
                await self._start()
            return
        self.error = reason
        if code != 0 and not self.error:
            self.error = "no-gtk" if "No module named 'gi'" in stderr or "Namespace Gtk" in stderr \
                else "crashed"
        if self.error:
            log.warning("Keyboard overlay stopped (%s)%s", self.error,
                        f": {stderr.splitlines()[-1]}" if stderr else "")
        self._on_state()
        if self._wanted and self.error not in PERMANENT:
            await asyncio.sleep(2)
            if self._wanted and not self.running:
                await self._start()
