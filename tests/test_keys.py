import asyncio
import json
import sys
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import _sandbox  # noqa: F401  keeps every store out of the real home
except ModuleNotFoundError:
    from tests import _sandbox  # noqa: F401

from vice import keys


class _KeysDir(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(keys, "KEYS_DIR", Path(tmp.name) / "keys")
        patcher.start()
        self.addCleanup(patcher.stop)


class KeyRingTests(unittest.TestCase):
    def test_only_layout_keys_are_kept(self):
        """#209: typing in a chat box must not be recoverable from a clip."""
        ring = keys.KeyRing(60)
        for name in ("KEY_H", "KEY_I", "KEY_ENTER", "KEY_P"):
            self.assertIsNone(ring.record(name, True, at=1.0))
            self.assertIsNone(ring.record(name, False, at=1.1))
        self.assertEqual(ring.intervals(0, 10), [])

    def test_both_shifts_are_one_key(self):
        ring = keys.KeyRing(60)
        self.assertEqual(ring.record("KEY_LEFTSHIFT", True, at=1.0), ("SHIFT", True))
        self.assertIsNone(ring.record("KEY_RIGHTSHIFT", True, at=1.5))
        self.assertIsNone(ring.record("KEY_LEFTSHIFT", False, at=2.0))
        self.assertEqual(ring.record("KEY_RIGHTSHIFT", False, at=3.0), ("SHIFT", False))
        self.assertEqual(ring.intervals(0, 10), [[1.0, 3.0, "SHIFT"]])

    def test_intervals_are_clamped_to_the_clip_and_rebased(self):
        ring = keys.KeyRing(60)
        ring.record("KEY_W", True, at=8.0)
        ring.record("KEY_W", False, at=12.0)
        ring.record("KEY_SPACE", True, at=13.0)
        ring.record("KEY_SPACE", False, at=13.5)
        ring.record("KEY_D", True, at=19.0)   # still held when the clip ends
        self.assertEqual(ring.intervals(10.0, 20.0),
                         [[0.0, 2.0, "W"], [3.0, 3.5, "SPACE"], [9.0, 10.0, "D"]])

    def test_the_ring_forgets_what_is_older_than_its_horizon(self):
        ring = keys.KeyRing(5)
        ring.record("KEY_W", True, at=1.0)
        ring.record("KEY_W", False, at=2.0)
        ring.record("KEY_A", True, at=10.0)
        ring.record("KEY_A", False, at=11.0)
        self.assertEqual(ring.intervals(0, 20), [[10.0, 11.0, "A"]])


class SidecarTests(_KeysDir):
    def test_sidecar_round_trips_and_is_private(self):
        keys.save_sidecar("Clip_1", [[0.0, 1.0, "W"], [0.5, 0.7, "NOPE"]])
        mode = stat.S_IMODE(os.stat(keys.sidecar_path("Clip_1")).st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(keys.load_sidecar("Clip_1"), [[0.0, 1.0, "W"]])

    def test_move_and_delete_follow_the_clip(self):
        keys.save_sidecar("a", [[0, 1, "W"]])
        keys.move_sidecar("a", "b")
        self.assertIsNone(keys.load_sidecar("a"))
        self.assertEqual(keys.load_sidecar("b"), [[0, 1, "W"]])
        keys.delete_sidecar("b")
        self.assertIsNone(keys.load_sidecar("b"))
        keys.delete_sidecar("never-existed")

    def test_cut_intervals_for_a_trim(self):
        cut = keys.cut_intervals([[0.0, 2.0, "W"], [3.0, 5.0, "A"], [6.0, 7.0, "D"]], 1.0, 4.0)
        self.assertEqual(cut, [[0.0, 1.0, "W"], [2.0, 3.0, "A"]])


class OverlayDrawTests(unittest.TestCase):
    def test_every_accent_has_a_scheme_and_the_panel_draws(self):
        try:
            import cairo
        except ImportError:
            self.skipTest("pycairo not installed")
        from vice import key_overlay
        schemes = key_overlay._accents()
        self.assertEqual(set(schemes), {"blue", "purple", "green", "red", "orange"})
        for scheme in schemes.values():
            self.assertEqual(key_overlay.ramp_for(scheme["base"])["base"], scheme["base"])
        self.assertEqual(key_overlay.ramp_for("#123456")["base"], schemes["blue"]["base"])
        w, h = key_overlay.panel_size(1.0)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        key_overlay.draw(cairo.Context(surface), schemes["green"], 1.0, {"W": 1.0})

    def test_accents_json_matches_the_ui_theme(self):
        """The overlay must wear the same colours as the window."""
        import re
        root = Path(__file__).resolve().parents[1]
        ts = (root / "ui-src" / "theme" / "accents.ts").read_text()
        data = json.loads((root / "vice" / "data" / "accents.json").read_text())
        for name, scheme in data.items():
            block = ts.split(f"  {name}: {{", 1)[1].split("},", 1)[0]
            for key, value in re.findall(r"(\w+): '(#[0-9a-f]{6})'", block):
                self.assertEqual(scheme[key], value, f"{name}.{key}")


try:
    import shutil
    import subprocess
    import vice.share as _share
    from vice.config import Config
    from vice.share import ShareServer
except ModuleNotFoundError:
    ShareServer = None


@unittest.skipUnless(ShareServer is not None and shutil.which("ffmpeg"), "aiohttp or ffmpeg missing")
class SidecarLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for target, value in ((keys, "KEYS_DIR"), (_share, "HIGHLIGHTS_DIR"),
                              (_share, "THUMB_DIR"), (_share, "PROXY_DIR")):
            patcher = mock.patch.object(target, value, self.root / value.lower())
            patcher.start()
            self.addCleanup(patcher.stop)
        clips = self.root / "clips"
        clips.mkdir()
        self.src = clips / "Clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=160x120:rate=30:duration=6", "-c:v", "libx264",
                        "-preset", "ultrafast", "-g", "30", "-pix_fmt", "yuv420p", str(self.src)],
                       check=True, timeout=30)
        cfg = Config()
        cfg.output.directory = str(clips)
        self.server = ShareServer(cfg)
        self.server._clips["Clip"] = self.src
        keys.save_sidecar("Clip", [[0.5, 1.5, "W"], [2.0, 5.0, "A"]])

    def _req(self, slug, body):
        req = mock.MagicMock()
        req.match_info = {"slug": slug}
        req.json = mock.AsyncMock(return_value=body)
        return req

    async def _trim(self, body):
        with mock.patch.object(_share, "_available_encoders", return_value={"libx264"}), \
             mock.patch.object(_share, "_is_nvidia", return_value=False), \
             mock.patch.object(self.server, "add_clip"), \
             mock.patch.object(self.server, "_broadcast_clip", new=mock.AsyncMock()):
            return json.loads((await self.server._api_trim(self._req("Clip", body))).text)

    async def test_a_trimmed_copy_gets_the_keys_of_its_span(self):
        body = await self._trim({"start": 1.0, "end": 3.0, "copy": True})
        self.assertTrue(body["ok"], body)
        self.assertEqual(keys.load_sidecar("Clip-trim"), [[0.0, 0.5, "W"], [1.0, 2.0, "A"]])
        self.assertEqual(keys.load_sidecar("Clip"), [[0.5, 1.5, "W"], [2.0, 5.0, "A"]])

    async def test_replacing_cuts_the_clips_own_keys(self):
        body = await self._trim({"start": 1.0, "end": 3.0})
        self.assertTrue(body["ok"], body)
        self.assertEqual(keys.load_sidecar("Clip"), [[0.0, 0.5, "W"], [1.0, 2.0, "A"]])

    async def test_rename_and_delete_carry_the_keys(self):
        with mock.patch.object(self.server, "_broadcast_clip", new=mock.AsyncMock()), \
             mock.patch.object(self.server, "broadcast", new=mock.AsyncMock()):
            await self.server._api_rename(self._req("Clip", {"name": "Renamed"}))
            self.assertEqual(keys.load_sidecar("Renamed"), [[0.5, 1.5, "W"], [2.0, 5.0, "A"]])
            self.assertIsNone(keys.load_sidecar("Clip"))
            self.assertTrue(self.server._clip_json("Renamed", self.server._clips["Renamed"], {})["keys"])
            await self.server._api_delete(self._req("Renamed", {}))
        self.assertIsNone(keys.load_sidecar("Renamed"))


class KeyLayoutTests(unittest.TestCase):
    """AZERTY / QWERTY: same physical keys, different labels."""

    @staticmethod
    def _labels(rows):
        return [[label for key, label, _ in row if key is not None] for row in rows]

    def test_qwerty_is_the_layout_the_overlay_always_had(self):
        self.assertEqual(keys.layout_rows("qwerty"), keys.LAYOUT)
        self.assertEqual(keys.layout_rows(), keys.LAYOUT)
        self.assertEqual(self._labels(keys.layout_rows("qwerty"))[1:3],
                         [["Tab", "Q", "W", "E", "R"], ["Shift", "A", "S", "D", "F"]])

    def test_azerty_relabels_the_same_keys_in_the_same_places(self):
        azerty = keys.layout_rows("azerty")
        self.assertEqual(self._labels(azerty), [
            ["1", "2", "3", "4", "5"],
            ["Tab", "A", "Z", "E", "R"],
            ["Shift", "Q", "S", "D", "F"],
            ["Ctrl", ""],
        ])
        # Ids and widths do not move, so saved keys and the burn-in assets
        # stay valid whichever layout is shown.
        strip = lambda rows: [[(k, w) for k, _, w in row] for row in rows]
        self.assertEqual(strip(azerty), strip(keys.LAYOUT))

    def test_pressing_the_physical_key_lights_the_azerty_label(self):
        """KEY_W is the key AZERTY prints Z on: ZQSD is WASD."""
        ring = keys.KeyRing(60)
        self.assertEqual(ring.record("KEY_W", True, at=1.0), ("W", True))
        label = {k: label for row in keys.layout_rows("azerty") for k, label, _ in row if k}
        self.assertEqual([label[k] for k in "WASD"], ["Z", "Q", "S", "D"])

    def test_an_unknown_layout_falls_back_to_qwerty(self):
        for bad in (None, "", "dvorak", 3, "AZERTY "):
            expected = "azerty" if str(bad).strip().lower() == "azerty" else "qwerty"
            self.assertEqual(keys.normalize_key_layout(bad), expected)
        self.assertEqual(keys.layout_rows("dvorak"), keys.LAYOUT)

    def test_the_panel_is_the_same_size_on_either_layout(self):
        try:
            from vice import key_overlay
        except ImportError:
            self.skipTest("overlay module not importable")
        by_layout = {name: list(key_overlay.key_rects(1.0, (), name)) for name in keys.KEY_LAYOUTS}
        geometry = lambda rects: [(k, x, y, w, h) for k, _, x, y, w, h in rects]
        self.assertEqual(geometry(by_layout["qwerty"]), geometry(by_layout["azerty"]))
        self.assertEqual([l for _, l, *_ in by_layout["azerty"]][5:10], ["Tab", "A", "Z", "E", "R"])
        # The default call is what the overlay drew before layouts existed.
        self.assertEqual(list(key_overlay.key_rects(1.0)), by_layout["qwerty"])

    def test_labels_match_the_web_ui(self):
        """The viewer draws the panel from ui-src/lib/keyLayout.ts."""
        import re
        root = Path(__file__).resolve().parents[1]
        ts = (root / "ui-src" / "lib" / "keyLayout.ts").read_text()
        names = re.search(r"KEY_LAYOUTS = \[(.*?)\]", ts).group(1)
        self.assertEqual(tuple(re.findall(r"'(\w+)'", names)), keys.KEY_LAYOUTS)
        block = re.search(r"azerty: \{(.*?)\},\n", ts, re.S).group(1)
        parsed = {k.strip("'"): v for k, v in re.findall(r"('?\w+'?): '(.*?)'(?=,|$)", block)}
        self.assertEqual(parsed, keys._LAYOUT_LABELS["azerty"])


class KeyLayoutConfigTests(unittest.TestCase):
    def test_default_is_qwerty_so_nobody_sees_a_change(self):
        from vice.config import Config
        self.assertEqual(Config().overlay.keys_layout, "qwerty")

    def test_normalize_overlay_repairs_a_bad_layout(self):
        from vice.config import Config, normalize_overlay
        cfg = Config()
        for raw, expected in (("azerty", "azerty"), (" AZERTY", "azerty"), ("QWERTY", "qwerty"),
                              ("bepo", "qwerty"), ("", "qwerty"), (None, "qwerty")):
            cfg.overlay.keys_layout = raw
            normalize_overlay(cfg)
            self.assertEqual(cfg.overlay.keys_layout, expected, raw)

    def test_the_choice_survives_a_restart(self):
        """Saved to the config file and read back, as on the next launch."""
        from vice import config as config_mod
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            with mock.patch.object(config_mod, "CONFIG_PATH", path), \
                 mock.patch.object(config_mod, "CONFIG_DIR", Path(tmp)):
                cfg = config_mod.Config()
                cfg.overlay.keys_layout = "azerty"
                config_mod.save(cfg)
                self.assertIn('keys_layout = "azerty"', path.read_text())
                self.assertEqual(config_mod.load().overlay.keys_layout, "azerty")
                # A config written before this setting existed still loads.
                path.write_text("[overlay]\nkeys = true\n")
                old = config_mod.load()
                self.assertEqual((old.overlay.keys, old.overlay.keys_layout), (True, "qwerty"))
                path.write_text('[overlay]\nkeys_layout = "nonsense"\n')
                self.assertEqual(config_mod.load().overlay.keys_layout, "qwerty")

    def test_a_hidden_key_stays_hidden_on_either_layout(self):
        """Ids name the physical key, so hiding W hides what AZERTY calls Z."""
        try:
            from vice import key_overlay
        except ImportError:
            self.skipTest("overlay module not importable")
        for name in keys.KEY_LAYOUTS:
            shown = [k for k, *_ in key_overlay.key_rects(1.0, {"W"}, name)]
            self.assertNotIn("W", shown, name)
            self.assertIn("Q", shown, name)
        labels = [l for _, l, *_ in key_overlay.key_rects(1.0, {"W"}, "azerty")]
        self.assertNotIn("Z", labels)
        self.assertIn("A", labels)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg missing")
class KeyBurnExportTests(unittest.TestCase):
    """The panel burned into an editor export lights each key while it was
    held, in timeline time, from the same drawing as the live overlay."""

    def test_held_keys_light_up_in_the_export(self):
        try:
            import cairo  # noqa: F401
        except ImportError:
            self.skipTest("pycairo missing")
        from vice.editor import KeyBurn, Source, build_export_cmd, validate_project
        from vice.key_overlay import _accents, render_burn_assets
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "Clip.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=c=gray:size=640x360:rate=30:duration=4",
                            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                            "-t", "4", "-c:v", "libx264", "-preset", "ultrafast",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True, timeout=30)
            sources = {"Clip": Source(src, 4.0, 640, 360, True, 1)}
            raw = {"version": 1,
                   "tracks": [{"id": "T1", "type": "text", "label": "T1"},
                              {"id": "V1", "type": "video", "label": "V1"},
                              {"id": "A1", "type": "audio", "label": "A1"}],
                   # The clip starts 1 s into the source, at 0.5 s on the timeline.
                   "items": [{"id": "i1", "kind": "clip", "trackId": "V1", "clipId": "Clip",
                              "start": 0.5, "dur": 2.5, "offset": 1.0}]}
            project, errors = validate_project(raw, sources)
            self.assertEqual(errors, [])
            scheme = _accents()["green"]
            assets = render_burn_assets(root / "keys", scheme["base"], 360 / 1080)
            # W held from 2.0 to 2.6 s of the source: 1.5 to 2.1 s of the timeline.
            burn = KeyBurn(panel=assets["panel"], size=assets["size"], keys=assets["keys"],
                           intervals={"Clip": [[2.0, 2.6, "W"]]})
            out = root / "out.mp4"
            cmd = build_export_cmd(project, sources, out, text_dir=root, key_burn=burn)
            subprocess.run(cmd, check=True, timeout=120, capture_output=True)

            _, kx, ky = assets["keys"]["W"]
            pw, ph = assets["size"]
            px, py = round(32 * 360 / 1080), 360 - ph - round(32 * 360 / 1080)
            cx, cy = px + kx + 4, py + ky + 5

            def pixel(at):
                raw = subprocess.check_output(
                    ["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(out), "-frames:v", "1",
                     "-vf", f"format=rgb24,crop=1:1:{cx}:{cy}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
                return tuple(raw[:3])

            def near(rgb, hex_colour):
                want = tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
                return max(abs(a - b) for a, b in zip(rgb, want)) <= 24

            self.assertTrue(near(pixel(0.2), "#000000"), "no panel over the gap before the clip")
            self.assertTrue(near(pixel(1.0), scheme["secondaryContainer"]), pixel(1.0))
            self.assertTrue(near(pixel(1.8), scheme["base"]), pixel(1.8))
            self.assertTrue(near(pixel(2.6), scheme["secondaryContainer"]), pixel(2.6))


@unittest.skipUnless(ShareServer is not None, "aiohttp missing")
class KeyBurnForExportTests(unittest.TestCase):
    def test_only_clips_with_keys_are_burned(self):
        try:
            import cairo  # noqa: F401
        except ImportError:
            self.skipTest("pycairo missing")
        from vice.editor import Source
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(keys, "KEYS_DIR", root / "keys"):
                sources = {"A": Source(root / "A.mp4", 5, 1920, 1080, True),
                           "B": Source(root / "B.mp4", 5, 1920, 1080, True)}
                project = {"items": [], "tracks": []}
                with mock.patch.object(_share, "canvas_for", return_value=(1920, 1080, 60)):
                    self.assertIsNone(_share._key_burn_for(project, sources, root / "w", "#8ab9f3"))
                    keys.save_sidecar("B", [[0, 1, "W"]])
                    burn = _share._key_burn_for(project, sources, root / "w", "#8ab9f3")
                self.assertEqual(burn.intervals, {"B": [[0, 1, "W"]]})
                self.assertTrue(burn.panel.exists())
                self.assertEqual(len(burn.keys), 17)


_FAKE_OVERLAY = r'''
import json, sys
log = open(sys.argv[1], "a")
print(json.dumps({"t": "ready"}), flush=True)
for line in sys.stdin:
    log.write(line); log.flush()
    message = json.loads(line)
    if message.get("t") == "move" and message.get("on") is False:
        print(json.dumps({"t": "moved", "x": 222, "y": 333}), flush=True)
    if message.get("t") == "key" and message.get("k") == "CRASH":
        sys.exit(3)
'''


class KeyOverlayHostTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        script = root / "fake_overlay.py"
        script.write_text(_FAKE_OVERLAY)
        self.log = root / "received.jsonl"
        self.moved: list[tuple[int, int]] = []
        from vice.overlay_host import KeyOverlayHost
        self.host = KeyOverlayHost(lambda x, y: self.moved.append((x, y)), lambda: None,
                                   command=[sys.executable, str(script), str(self.log)])
        self.addAsyncCleanup(self.host.stop)
        display = mock.patch("vice.overlay_host.has_display", return_value=True)
        display.start()
        self.addCleanup(display.stop)

    def _received(self) -> list[dict]:
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    async def _settle(self) -> None:
        for _ in range(50):
            await asyncio.sleep(0.02)

    async def test_it_starts_styled_and_placed_and_forwards_keys(self):
        place = {"position": "top-right", "x": 0, "y": 0, "scale": 1.5}
        await self.host.sync(True, place, "#8ab9f3")
        self.host.key("W", True)
        await self._settle()
        got = self._received()
        self.assertEqual(got[0], {"t": "style", "accent": "#8ab9f3"})
        self.assertEqual(got[1], {"t": "place", **place})
        self.assertEqual(got[2], {"t": "key", "k": "W", "d": True})
        self.assertTrue(self.host.state()["running"])

    async def test_a_chosen_layout_is_sent_at_start_and_when_it_changes(self):
        place = {"position": "bottom-left"}
        await self.host.sync(True, place, "#8ab9f3", (), "azerty")
        await self._settle()
        self.assertEqual([m for m in self._received() if m["t"] == "layout"],
                         [{"t": "layout", "name": "azerty"}])
        await self.host.sync(True, place, "#8ab9f3", (), "azerty")   # unchanged, not resent
        await self.host.sync(True, place, "#8ab9f3", (), "qwerty")
        await self.host.sync(True, place, "#8ab9f3", (), "nonsense")  # unknown means the default
        await self._settle()
        self.assertEqual([m["name"] for m in self._received() if m["t"] == "layout"],
                         ["azerty", "qwerty"])

    async def test_the_default_layout_adds_nothing_to_the_start_up_messages(self):
        await self.host.sync(True, {"position": "bottom-left"}, "#8ab9f3")
        await self._settle()
        self.assertNotIn("layout", [m["t"] for m in self._received()])

    async def test_a_finished_drag_is_reported(self):
        await self.host.sync(True, {"position": "bottom-left"}, "")
        self.host.set_moving(True)
        self.host.set_moving(False)
        await self._settle()
        self.assertEqual(self.moved, [(222, 333)])

    async def test_turning_it_off_stops_the_process(self):
        await self.host.sync(True, {"position": "bottom-left"}, "")
        await self.host.sync(False, {"position": "bottom-left"}, "")
        self.assertFalse(self.host.state()["running"])

    async def test_a_crash_is_restarted(self):
        await self.host.sync(True, {"position": "bottom-left"}, "")
        self.host.key("CRASH", True)
        for _ in range(200):
            await asyncio.sleep(0.02)
            if self.host.running and len([m for m in self._received() if m["t"] == "style"]) == 2:
                break
        self.assertTrue(self.host.running)
        self.assertEqual(len([m for m in self._received() if m["t"] == "style"]), 2)

    async def test_no_display_is_reported_not_retried(self):
        with mock.patch("vice.overlay_host.has_display", return_value=False):
            await self.host.sync(True, {"position": "bottom-left"}, "")
        self.assertEqual(self.host.state(), {"running": False, "error": "no-display", "moving": False})


class HiddenKeysTests(unittest.TestCase):
    """#258: a key taken off the panel is not shown, read or kept."""

    def test_a_hidden_key_is_not_recorded(self) -> None:
        ring = keys.KeyRing(60)
        ring.hide(["W"])
        self.assertIsNone(ring.record("KEY_W", True, at=1.0))
        self.assertEqual(ring.record("KEY_A", True, at=1.0), ("A", True))
        self.assertEqual([k for _, _, k in ring.intervals(0.0, 2.0)], ["A"])

    def test_hiding_forgets_what_was_already_kept(self) -> None:
        ring = keys.KeyRing(60)
        ring.record("KEY_W", True, at=1.0)
        ring.record("KEY_W", False, at=2.0)
        ring.hide(["W"])
        self.assertEqual(ring.intervals(0.0, 3.0), [])

    def test_showing_it_again_records_it(self) -> None:
        ring = keys.KeyRing(60)
        ring.hide(["W"])
        ring.hide([])
        self.assertEqual(ring.record("KEY_W", True, at=1.0), ("W", True))

    def test_a_hidden_key_is_not_drawn_and_the_rest_stay_put(self) -> None:
        from vice.key_overlay import key_rects

        full = {key: (x, y) for key, _, x, y, _, _ in key_rects(1.0)}
        kept = {key: (x, y) for key, _, x, y, _, _ in key_rects(1.0, {"W"})}
        self.assertNotIn("W", kept)
        self.assertEqual(kept, {k: v for k, v in full.items() if k != "W"})

    def test_unknown_ids_are_dropped_and_an_empty_panel_is_refused(self) -> None:
        from vice.config import Config, normalize_overlay
        from vice.keys import LAYOUT_KEYS

        cfg = Config()
        cfg.overlay.keys_hidden = ["W", "NOPE", "W"]
        normalize_overlay(cfg)
        self.assertEqual(cfg.overlay.keys_hidden, ["W"])
        cfg.overlay.keys_hidden = sorted(LAYOUT_KEYS)
        normalize_overlay(cfg)
        self.assertEqual(cfg.overlay.keys_hidden, [])





class KeyPresetTests(_KeysDir):
    """Key presets (#258): built-in ones and the user's own. The default is
    the panel Vice always had."""

    def test_defaults_are_the_panel_vice_always_had(self):
        from vice.config import Config
        ov = Config().overlay
        self.assertEqual((ov.keys_preset, ov.key_presets, ov.keys_mouse, ov.keys_game_only),
                         ("standard", [], False, False))
        self.assertEqual(keys.preset_panel(ov.keys_preset, ov.key_presets, ov.keys_mouse), "compact")
        self.assertEqual(keys.layout_rows("qwerty", "compact"), keys.LAYOUT)

    def test_the_standard_ring_still_ignores_every_other_key(self):
        ring = keys.KeyRing(60)
        for name in ("KEY_G", "KEY_Z", "KEY_LEFTALT", "KEY_I", "KEY_F1", "BTN_LEFT"):
            self.assertIsNone(ring.record(name, True, at=1.0))
        self.assertEqual(ring.intervals(0, 10), [])

    def test_built_in_presets(self):
        self.assertEqual(keys.preset_panel("extended"), "full")
        self.assertEqual(keys.preset_panel("keyboard", [], True), "keyboard+mouse")
        self.assertEqual(keys.preset_panel("nonsense"), "compact")
        self.assertIn("I", keys.key_set_keys("keyboard"))
        self.assertIn("F12", keys.key_set_keys("keyboard"))

    def test_an_own_preset_built_on_extended_reads_its_added_key(self):
        own = [{"name": "Mine", "base": "full", "keys": sorted(keys.key_set_keys("full")) + ["KEY_I"]}]
        panel = keys.preset_panel("Mine", keys.normalize_presets(own), True)
        ring = keys.KeyRing(60, panel)
        self.assertEqual(ring.record("KEY_I", True, at=1.0), ("I", True))
        self.assertEqual(ring.record("KEY_G", True, at=1.0), ("G", True))
        self.assertEqual(ring.record("BTN_LEFT", True, at=1.0), ("MOUSE_LEFT", True))
        self.assertIsNone(ring.record("KEY_P", True, at=1.0))
        # The extended keys keep their places; I gets a row of its own.
        rows = keys.layout_rows("qwerty", panel)
        self.assertEqual(rows[:5], keys.LAYOUT_FULL)
        self.assertEqual(rows[5], [("I", "I", 1)])

    def test_keys_left_out_of_a_layout_leave_gaps(self):
        panel = keys.panel_name("compact", ["W", "A", "S", "D", "SPACE"])
        rows = keys.layout_rows("qwerty", panel)
        self.assertEqual([k for row in rows for k, _l, _s in row if k], ["W", "A", "S", "D", "SPACE"])
        # The number row had nothing left and goes; the rest keep their widths.
        self.assertEqual(len(rows), 3)
        self.assertEqual([s for _k, _l, s in rows[0]], [s for _k, _l, s in keys.LAYOUT[1]])

    def test_a_preset_from_scratch_puts_its_keys_in_rows(self):
        panel = keys.panel_name("none", [f"KEY_F{n}" for n in range(1, 10)])
        rows = keys.layout_rows("qwerty", panel)
        self.assertEqual([len(r) for r in rows], [7, 2])
        self.assertEqual(rows[0][0], ("F1", "F1", 1))

    def test_presets_are_normalized(self):
        raw = [
            {"name": " Mine ", "base": "full", "keys": ["KEY_I", "i", "KEY_LEFTSHIFT", "bad key", "BTN_LEFT"]},
            {"name": "mine", "keys": ["KEY_X"]},          # same name, dropped
            {"name": "Standard", "keys": ["KEY_X"]},      # a built-in's name, dropped
            {"name": "", "keys": []},
            "nonsense",
            {"name": "Odd", "base": "huge"},
        ]
        self.assertEqual(keys.normalize_presets(raw), [
            {"name": "Mine", "base": "full", "keys": ["I", "SHIFT"]},
            {"name": "Odd", "base": "none", "keys": []},
        ])

    def test_switching_presets_forgets_keys_no_longer_on_the_panel(self):
        ring = keys.KeyRing(60, "full+mouse")
        ring.record("KEY_W", True, at=1.0)
        ring.record("KEY_W", False, at=2.0)
        ring.record("KEY_G", True, at=1.0)
        ring.record("KEY_G", False, at=2.0)
        ring.use_key_set("compact")
        self.assertEqual(ring.intervals(0, 10), [[1.0, 2.0, "W"]])

    def test_release_all_ends_what_is_held(self):
        ring = keys.KeyRing(60)
        ring.record("KEY_W", True, at=1.0)
        ring.record("KEY_LEFTSHIFT", True, at=1.5)
        self.assertEqual(sorted(ring.release_all(at=3.0)), [("SHIFT", False), ("W", False)])
        self.assertEqual(ring.intervals(0, 10), [[1.0, 3.0, "W"], [1.5, 3.0, "SHIFT"]])
        self.assertEqual(ring.release_all(at=4.0), [])

    def test_panel_strings_are_normalized(self):
        for bad in (None, "", "huge", "huge+mouse", 7):
            self.assertIn(keys.normalize_key_set(bad), ("compact", "compact+mouse"))
        self.assertEqual(keys.normalize_key_set("FULL+mouse"), "full+mouse")
        whole = keys.panel_name("full", [k for row in keys.LAYOUT_FULL for k, _l, _s in row if k])
        self.assertEqual(whole, "full")

    def test_the_sidecar_remembers_its_panel_and_old_ones_read_compact(self):
        panel = keys.panel_name("full", ["W", "I"], True)
        keys.save_sidecar("a", [[0.0, 1.0, "I"], [0.0, 1.0, "W"]], panel)
        self.assertEqual(keys.load_sidecar_set("a"), panel)
        self.assertEqual(keys.load_sidecar("a"), [[0.0, 1.0, "I"], [0.0, 1.0, "W"]])
        keys.save_sidecar("b", [[0.0, 1.0, "W"]])
        self.assertNotIn('"set"', keys.sidecar_path("b").read_text())
        self.assertEqual(keys.load_sidecar_set("b"), "compact")
        self.assertEqual(keys.load_sidecar_set("missing"), "compact")

    def test_normalize_overlay_repairs_bad_values(self):
        from vice.config import Config, normalize_overlay
        cfg = Config()
        cfg.overlay.keys_preset, cfg.overlay.keys_mouse, cfg.overlay.keys_game_only = "huge", 1, 0
        cfg.overlay.key_presets = [{"name": "Mine", "base": "full", "keys": ["KEY_I"]}, 5]
        normalize_overlay(cfg)
        self.assertEqual((cfg.overlay.keys_preset, cfg.overlay.keys_mouse, cfg.overlay.keys_game_only),
                         ("standard", True, False))
        cfg.overlay.keys_preset = "Mine"
        normalize_overlay(cfg)
        self.assertEqual(cfg.overlay.keys_preset, "Mine")
        self.assertEqual(cfg.overlay.key_presets, [{"name": "Mine", "base": "full", "keys": ["I"]}])

    def test_presets_survive_a_restart_and_older_settings_migrate(self):
        from vice import config as config_mod
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            with mock.patch.object(config_mod, "CONFIG_PATH", path), \
                    mock.patch.object(config_mod, "CONFIG_DIR", Path(tmp)):
                cfg = config_mod.Config()
                cfg.overlay.key_presets = [{"name": "Mine", "base": "full", "keys": ["W", "I"]}]
                cfg.overlay.keys_preset = "Mine"
                config_mod.save(cfg)
                again = config_mod.load()
                self.assertEqual(again.overlay.keys_preset, "Mine")
                self.assertEqual(again.overlay.key_presets, cfg.overlay.key_presets)
                path.write_text('[overlay]\nkeys_set = "full"\n')
                self.assertEqual(config_mod.load().overlay.keys_preset, "extended")
                path.write_text('[overlay]\nkeys = true\n')
                self.assertEqual(config_mod.load().overlay.keys_preset, "standard")

    def test_the_bigger_panels_draw_wider_and_the_standard_one_did_not_move(self):
        try:
            from vice import key_overlay
        except ImportError:
            self.skipTest("overlay module not importable")
        compact = key_overlay.panel_size(1.0)
        self.assertEqual(key_overlay.panel_size(1.0, "compact"), compact)
        for panel in ("full+mouse", "keyboard", keys.panel_name("none", ["I", "F1"])):
            size = key_overlay.panel_size(1.0, panel)
            for _k, _l, x, y, w, h in key_overlay.key_rects(1.0, (), "qwerty", panel):
                self.assertLessEqual(x + w, size[0], panel)
                self.assertLessEqual(y + h, size[1], panel)
        self.assertGreater(key_overlay.panel_size(1.0, "keyboard")[0], compact[0])

    def test_the_panels_match_the_web_ui(self):
        """ui-src/lib/keyLayout.ts draws the same panels in the viewer."""
        import re
        root = Path(__file__).resolve().parents[1]
        ts = (root / "ui-src" / "lib" / "keyLayout.ts").read_text()

        def ts_rows(name):
            block = re.search(rf"export const {name}[^=]*= \[(.*?)\n\];", ts, re.S).group(1)
            out = []
            pattern = (r"\[(null|'\w+'), (?:'((?:\\\\|[^'])*)'|\"([^\"]*)\"), ([\d.]+)\]"
                       r"|keys\('([^']*)'\)")
            for m in re.finditer(pattern, block):
                if m.group(5) is not None:
                    out += [(k, k, 1.0) for k in m.group(5).split()]
                    continue
                k = m.group(1)
                label = m.group(2) if m.group(2) is not None else m.group(3)
                out.append((None if k == "null" else k.strip("'"), label.replace("\\\\", "\\"),
                            float(m.group(4))))
            return out

        flat = lambda rows: [(k, l, float(w)) for row in rows for k, l, w in row]
        self.assertEqual(ts_rows("KEY_LAYOUT_FULL"), flat(keys.LAYOUT_FULL))
        self.assertEqual(ts_rows("KEY_LAYOUT_KEYBOARD"), flat(keys.LAYOUT_KEYBOARD))
        self.assertEqual(ts_rows("MOUSE_ROW"), [(k, l, float(w)) for k, l, w in keys.MOUSE_ROW])
        builtin = re.search(r"BUILTIN_PRESETS[^=]*= \{(.*?)\};", ts, re.S).group(1)
        self.assertEqual(dict(re.findall(r"(\w+): '(\w+)'", builtin)), keys.BUILTIN_PRESETS)


class PresetHiddenKeysTests(unittest.TestCase):
    def test_only_mouse_buttons_can_be_hidden_from_an_own_preset(self):
        from vice.config import Config
        from vice.main import ViceDaemon
        daemon = ViceDaemon.__new__(ViceDaemon)
        daemon.cfg = Config()
        daemon.cfg.overlay.keys_hidden = ["W", "MOUSE_BACK"]
        self.assertEqual(daemon._key_hidden(), ["W", "MOUSE_BACK"])
        daemon.cfg.overlay.key_presets = [{"name": "Mine", "base": "full", "keys": ["W", "I"]}]
        daemon.cfg.overlay.keys_preset = "Mine"
        self.assertEqual(daemon._key_hidden(), ["MOUSE_BACK"])


class OverlayLookTests(unittest.TestCase):
    """The overlay's look: every default is the look it always had."""

    def test_an_empty_look_is_the_old_one(self):
        from vice.config import Config
        cfg = Config()
        self.assertEqual((cfg.overlay.keys_look, cfg.overlay.keys_monitor), ({}, ""))
        look = keys.effective_look(cfg.overlay.keys_look)
        self.assertEqual(look, keys.LOOK_DEFAULTS)
        self.assertEqual((look["panel_opacity"], look["key_opacity"], look["fade_ms"]), (0.88, 1.0, 160))

    def test_bad_values_are_clamped_or_dropped_and_defaults_left_out(self):
        self.assertEqual(keys.normalize_look({
            "radius": 9, "gap": -1, "label_size": "2", "panel_opacity": 0.88,
            "key_color": "red", "held_color": "#ABCDEF", "pressed_only": 1,
            "fade_ms": 99999, "unknown": 1}),
            {"radius": 2.0, "gap": 0.0, "label_size": 2.0, "held_color": "#abcdef",
             "pressed_only": True, "fade_ms": 3000})
        self.assertEqual(keys.normalize_look("nonsense"), {})

    def test_a_preset_look_replaces_the_overlays(self):
        presets = keys.normalize_presets([{"name": "Mine", "keys": ["W"], "look": {"gap": 0.5}}])
        self.assertEqual(presets[0]["look"], {"gap": 0.5})
        look = keys.effective_look({"gap": 2, "radius": 0.5, "pressed_only": True}, presets, "Mine")
        # The preset's own look, whole: what it left at the default stays so,
        # even where the overlay's look says otherwise.
        self.assertEqual((look["gap"], look["radius"], look["pressed_only"]), (0.5, 1.0, False))
        self.assertEqual(keys.effective_look({"gap": 2}, presets, "standard")["gap"], 2.0)

    def test_the_monitor_setting_is_checked(self):
        from vice.config import Config, normalize_overlay
        cfg = Config()
        for raw, expected in (("1920,0", "1920,0"), ("-1280,0", "-1280,0"), ("DP-1", ""), (None, "")):
            cfg.overlay.keys_monitor = raw
            normalize_overlay(cfg)
            self.assertEqual(cfg.overlay.keys_monitor, expected, raw)

    def test_the_look_reaches_the_drawing(self):
        try:
            from vice import key_overlay
        except ImportError:
            self.skipTest("overlay module not importable")
        plain = key_overlay.with_look({"surfaceLow": "#111111"})
        self.assertEqual(plain["look"], keys.LOOK_DEFAULTS)
        self.assertEqual(plain["surfaceLow"], "#111111")
        own = key_overlay.with_look({"surfaceLow": "#111111"}, {"panel_color": "#222222", "gap": 2})
        self.assertEqual((own["surfaceLow"], own["look"]["gap"]), ("#222222", 2.0))
        # More space between keys makes the panel bigger; the default does not move it.
        self.assertEqual(key_overlay.panel_size(1.0, "compact", 1.0), key_overlay.panel_size(1.0))
        self.assertGreater(key_overlay.panel_size(1.0, "compact", 2.0)[0], key_overlay.panel_size(1.0)[0])

    def test_pressed_only_and_colours_draw(self):
        try:
            import cairo
            from vice import key_overlay
        except ImportError:
            self.skipTest("cairo not importable")
        scheme = key_overlay.with_look(key_overlay.ramp_for(""), {"pressed_only": True, "panel_opacity": 0})
        w, h = key_overlay.panel_size(1.0)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        key_overlay.draw(cairo.Context(surface), scheme, 1.0, {})
        # Nothing held and no panel: the whole surface is see-through.
        self.assertFalse(any(surface.get_data()[3::4]))
        key_overlay.draw(cairo.Context(surface), scheme, 1.0, {"W": 1.0})
        self.assertTrue(any(surface.get_data()[3::4]))


class OverlayPreviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_shows_the_overlay_without_turning_it_on(self):
        from vice.config import Config
        from vice.main import ViceDaemon
        daemon = ViceDaemon.__new__(ViceDaemon)
        daemon.cfg = Config()
        daemon.key_ring = None
        daemon.share = None
        daemon.hotkeys = mock.Mock()
        daemon.key_overlay = mock.Mock(sync=mock.AsyncMock())
        await daemon.set_key_preview(True, 0.05)
        self.assertTrue(daemon.key_overlay.sync.await_args.args[0])
        self.assertFalse(daemon.cfg.overlay.keys)
        await asyncio.sleep(1.2)   # previews last at least a second
        self.assertFalse(daemon.key_overlay.sync.await_args.args[0])
        self.assertIsNone(daemon.key_ring)

    async def test_a_preview_outside_a_game_lights_keys_but_keeps_none(self):
        from vice.config import Config
        from vice.main import ViceDaemon
        daemon = ViceDaemon.__new__(ViceDaemon)
        daemon.cfg = Config()
        daemon.cfg.overlay.keys_game_only = True
        daemon._key_game_focused = False
        daemon._key_preview_until = 10 ** 12
        daemon.key_ring = keys.KeyRing(60)
        daemon.key_overlay = mock.Mock()
        daemon._on_key_event("KEY_W", True)
        daemon.key_overlay.key.assert_called_once_with("W", True)
        self.assertEqual(daemon.key_ring.intervals(0, 10 ** 13), [])


class OverlayHostLookTests(unittest.IsolatedAsyncioTestCase):
    async def test_style_and_place_carry_the_look_and_monitor_only_when_set(self):
        from vice.overlay_host import KeyOverlayHost
        host = KeyOverlayHost(lambda x, y: None, lambda: None)
        sent: list = []
        host._send = sent.append
        host._proc = mock.Mock(returncode=None)
        await host.sync(True, {"position": "bottom-left"}, "#8ab9f3")
        await host.sync(True, {"position": "bottom-left", "monitor": "1920,0"}, "#8ab9f3", (), "qwerty",
                        "compact", {"gap": 2.0})
        self.assertIn({"t": "place", "position": "bottom-left", "monitor": "1920,0"}, sent)
        self.assertIn({"t": "style", "accent": "#8ab9f3", "look": {"gap": 2.0}}, sent)


class LookParityTests(unittest.TestCase):
    def test_the_web_ui_has_the_same_look_defaults(self):
        import re
        root = Path(__file__).resolve().parents[1]
        ts = (root / "ui-src" / "lib" / "keyLayout.ts").read_text()
        block = re.search(r"export const LOOK_DEFAULTS: KeyLook = \{(.*?)\};", ts, re.S).group(1)
        parsed = {}
        for name, value in re.findall(r"(\w+): ([^,\n]+),", block):
            value = value.strip()
            parsed[name] = (value == "true" if value in ("true", "false")
                            else value.strip("'") if value.startswith("'") else float(value))
        self.assertEqual(parsed, {k: (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
                                  for k, v in keys.LOOK_DEFAULTS.items()})


class PreviewDraftTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_preview_draws_unsaved_settings_but_saves_and_reads_none(self):
        from vice.config import Config
        from vice.main import ViceDaemon
        daemon = ViceDaemon.__new__(ViceDaemon)
        daemon.cfg = Config()
        daemon.key_ring = None
        daemon.share = None
        daemon.hotkeys = mock.Mock()
        daemon.key_overlay = mock.Mock(sync=mock.AsyncMock())
        await daemon.set_key_preview(True, 30, {"keys_preset": "extended", "keys_look": {"gap": 2},
                                                "keys_position": "top-right"})
        args = daemon.key_overlay.sync.await_args.args
        self.assertEqual(args[1]["position"], "top-right")
        self.assertEqual(args[5], "full")              # the draft's panel on screen
        self.assertEqual(args[6], {"gap": 2.0})
        # Nothing of it is saved, and what is read for clips stays as saved.
        self.assertEqual((daemon.cfg.overlay.keys_preset, daemon.cfg.overlay.keys_look), ("standard", {}))
        self.assertEqual(daemon.key_ring.allowed, keys.key_set_keys("compact"))
        await daemon.set_key_preview(False)
        self.assertIsNone(daemon._key_preview_draft)
