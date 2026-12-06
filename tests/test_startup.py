from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vice import config, startup


class StartupConfigTests(unittest.TestCase):
    def test_launch_settings_are_off_by_default_and_roundtrip(self) -> None:
        self.assertFalse(config.Config().ui.launch_on_startup)
        self.assertFalse(config.Config().ui.start_minimized)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(config, "CONFIG_DIR", root), mock.patch.object(
                config, "CONFIG_PATH", root / "config.toml"
            ):
                cfg = config.Config()
                cfg.ui.launch_on_startup = True
                cfg.ui.start_minimized = True
                config.save(cfg)
                loaded = config.load()
                self.assertTrue(loaded.ui.launch_on_startup)
                self.assertTrue(loaded.ui.start_minimized)


class AutostartTests(unittest.TestCase):
    def _autostart(self, root: Path) -> Path:
        return root / "autostart" / startup.AUTOSTART_FILE

    def test_enabling_writes_a_launch_entry_and_disabling_removes_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._autostart(root)
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root)}), mock.patch.object(
                startup.platform, "system", return_value="Linux"
            ), mock.patch.object(startup, "in_vice_flatpak", return_value=False), mock.patch.object(
                startup.shutil, "which", return_value="/usr/bin/vice-app"
            ):
                self.assertTrue(startup.sync(True))
                text = entry.read_text()
                self.assertIn("[Desktop Entry]", text)
                self.assertIn("Exec=/usr/bin/vice-app --startup", text)
                self.assertIn("Terminal=false", text)
                self.assertTrue(startup.sync(False))
                self.assertFalse(entry.exists())

    def test_flatpak_uses_the_sandbox_launcher_and_the_host_autostart_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            host = Path(tmp) / "host"
            sandbox = Path(tmp) / "sandbox"
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(sandbox)}), mock.patch.object(
                startup.platform, "system", return_value="Linux"
            ), mock.patch.object(startup, "in_vice_flatpak", return_value=True), mock.patch.object(
                startup, "actual_home_dir", return_value=host
            ):
                self.assertTrue(startup.sync(True))
                host_entry = host / ".config" / "autostart" / startup.AUTOSTART_FILE
                text = host_entry.read_text()
                self.assertIn(
                    f"Exec=flatpak run {startup.VICE_FLATPAK_ID} --startup", text
                )
                self.assertFalse(self._autostart(sandbox).exists())

    def test_unsupported_platform_removes_stale_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = self._autostart(root)
            entry.parent.mkdir(parents=True)
            entry.write_text("stale")
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root)}), mock.patch.object(
                startup.platform, "system", return_value="Darwin"
            ):
                self.assertFalse(startup.sync(True))
            self.assertFalse(entry.exists())


if __name__ == "__main__":
    unittest.main()
