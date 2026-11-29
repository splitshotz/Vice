import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vice import monitor_names
from vice.recorder import list_display_options


def _edid(name: str | None = "AOC 24G2", pnp: bytes | None = None) -> bytes:
    edid = bytearray(128)
    edid[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    if pnp:
        edid[8:10] = pnp
    if name:
        descriptor = bytearray(18)
        descriptor[:5] = b"\x00\x00\x00\xfc\x00"
        encoded = name.encode("ascii")
        descriptor[5 : 5 + len(encoded)] = encoded
        for i in range(5 + len(encoded), 18):
            descriptor[i] = 0x0A
        edid[0x36:0x48] = descriptor
    return bytes(edid)


class EdidNameTests(unittest.TestCase):
    def test_reads_the_monitor_name_descriptor(self) -> None:
        self.assertEqual(monitor_names.edid_name(_edid("AOC 24G2")), "AOC 24G2")

    def test_falls_back_to_manufacturer_id(self) -> None:
        self.assertEqual(monitor_names.edid_name(_edid(None, pnp=b"\x05\xe3")), "AOC")

    def test_rejects_missing_or_broken_edid(self) -> None:
        self.assertIsNone(monitor_names.edid_name(b""))
        self.assertIsNone(monitor_names.edid_name(b"\x00" * 128))


class MonitorNamesTests(unittest.TestCase):
    def test_reads_connected_drm_connectors_across_desktops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for connector, status, edid in (
                ("card0-DP-1", "connected", _edid("AOC 24G2")),
                ("card1-HDMI-A-1", "connected", _edid("LG UltraGear")),
                ("card0-DP-2", "disconnected", _edid("Dead Monitor")),
                ("card0-eDP-1", "connected", b""),
            ):
                folder = root / connector
                folder.mkdir()
                (folder / "status").write_text(status)
                (folder / "edid").write_bytes(edid)
            with mock.patch.object(monitor_names, "DRM_ROOT", root):
                names = monitor_names.monitor_names()

        self.assertEqual(names, {"DP-1": "AOC 24G2", "HDMI-A-1": "LG UltraGear"})
        self.assertEqual(monitor_names.lookup_name(names, "DP-1"), "AOC 24G2")
        self.assertEqual(monitor_names.lookup_name(names, "hdmi-a-1"), "LG UltraGear")
        self.assertIsNone(monitor_names.lookup_name(names, "DP-2"))

    def test_missing_sysfs_is_not_an_error(self) -> None:
        with mock.patch.object(monitor_names, "DRM_ROOT", Path("/no/such/drm")):
            self.assertEqual(monitor_names.monitor_names(), {})


class DisplayLabelTests(unittest.TestCase):
    def test_listing_leads_with_monitor_name_and_keeps_connector(self) -> None:
        gsr_out = "DP-1|2560x1440\n"
        with mock.patch("vice.recorder._has", return_value=True):
            with mock.patch("vice.recorder._run_command_capture", return_value=(0, gsr_out)):
                with mock.patch("vice.recorder.monitor_names", return_value={"DP-1": "AOC 24G2"}):
                    info = list_display_options("gsr")

        self.assertEqual(info["displays"][0]["id"], "DP-1")
        self.assertEqual(info["displays"][0]["label"], "AOC 24G2 (DP-1, 2560x1440)")

    def test_unknown_connector_keeps_its_original_label(self) -> None:
        gsr_out = "HDMI-A-1|1920x1080\n"
        with mock.patch("vice.recorder._has", return_value=True):
            with mock.patch("vice.recorder._run_command_capture", return_value=(0, gsr_out)):
                with mock.patch("vice.recorder.monitor_names", return_value={"DP-1": "AOC 24G2"}):
                    info = list_display_options("gsr")

        self.assertEqual(info["displays"][0]["label"], "HDMI-A-1 (1920x1080)")


if __name__ == "__main__":
    unittest.main()
