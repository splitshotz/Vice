"""Background game-window enumeration without changing focus."""

import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from vice import active_window as aw


class HyprlandWindowScanTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(aw, "_ADAPTER", aw._get_active_window_hyprland)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_native_and_xwayland_clients_across_workspaces(self):
        clients = [
            {"address": "0xaa", "pid": 101, "class": "native", "xwayland": False,
             "workspace": {"id": 1}, "title": "private"},
            {"address": "0xbb", "pid": 202, "class": "", "initialClass": "steam_app_70",
             "workspace": {"id": 2}, "xwayland": True, "visible": False},
            {"mapped": False},
        ]
        with mock.patch.object(aw, "_run_scan_command", side_effect=[
            json.dumps(clients), '{"address":"0xaa"}',
        ]) as run, mock.patch.object(aw, "_read_proc_comm", side_effect=["native", "hl.exe"]):
            scan = aw.scan_game_windows()
        self.assertEqual(scan, aw.WindowScan([
            {"window_id": "0xaa", "pid": 101, "class": "native", "process": "native"},
            {"window_id": "0xbb", "pid": 202, "class": "steam_app_70", "process": "hl.exe"},
        ], "0xaa"))
        self.assertEqual(run.call_args_list, [
            mock.call(["hyprctl", "clients", "-j"]),
            mock.call(["hyprctl", "activewindow", "-j"]),
        ])

    def test_empty_scan_is_distinct_from_failed_scan(self):
        for raw in (None, "", "bad JSON", "{}", "[42]", '[{"address":"0xaa","pid":true}]'):
            with self.subTest(raw=raw), mock.patch.object(aw, "_run_scan_command", return_value=raw):
                self.assertIsNone(aw.scan_game_windows())
        with mock.patch.object(aw, "_run_scan_command", return_value="[]") as run:
            self.assertEqual(aw.scan_game_windows(), aw.WindowScan([], None))
            run.assert_called_once()

    def test_unavailable_focus_preserves_background_candidates(self):
        client = {"address": "0xaa", "pid": 0, "class": "game", "focusHistoryID": 0}
        for focus in (None, "{}", "bad JSON"):
            with self.subTest(focus=focus), mock.patch.object(
                aw, "_run_scan_command", side_effect=[json.dumps([client]), focus],
            ):
                scan = aw.scan_game_windows()
                self.assertEqual(len(scan.windows), 1)
                self.assertIsNone(scan.focused_window_id)

    def test_capability_uses_host_hyprctl(self):
        for available in (False, True):
            with mock.patch.object(aw, "host_which", return_value=available) as which:
                self.assertEqual(aw.auto_start_scan_supported(), available)
                which.assert_called_once_with("hyprctl")

    def test_detects_hyprland_adapter_from_session_environment(self):
        with mock.patch.object(aw, "_ADAPTER", None), \
             mock.patch.dict(os.environ, {"HYPRLAND_INSTANCE_SIGNATURE": "test"}), \
             mock.patch.object(aw, "host_which", return_value=True) as which, \
             mock.patch.object(aw, "_run_scan_command", return_value="[]") as run:
            self.assertTrue(aw.auto_start_scan_supported())
            self.assertEqual(aw.scan_game_windows(), aw.WindowScan([], None))

        which.assert_called_once_with("hyprctl")
        run.assert_called_once_with(["hyprctl", "clients", "-j"])

    def test_negative_pid_is_rejected_while_zero_remains_valid(self):
        client = {"address": "0xaa", "pid": -1, "class": "game"}
        with mock.patch.object(
            aw, "_run_scan_command", return_value=json.dumps([client]),
        ) as run, mock.patch.object(aw, "_read_proc_comm") as read_proc:
            self.assertIsNone(aw.scan_game_windows())

        run.assert_called_once_with(["hyprctl", "clients", "-j"])
        read_proc.assert_not_called()


class KdeWindowScanTests(unittest.TestCase):
    def setUp(self):
        self.adapter_patch = mock.patch.object(aw, "_ADAPTER", aw._get_active_window_kde)
        self.adapter_patch.start()
        self.addCleanup(self.adapter_patch.stop)
        self.display_patch = mock.patch.dict(os.environ, {'DISPLAY': ''})
        self.display_patch.start()
        self.addCleanup(self.display_patch.stop)
        # These cases exercise scanner parsing/transport. Real capability
        # probing and caching are covered separately in test_pr303_kde.
        patcher = mock.patch.object(aw, '_kde_scan_supported', return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_native_kde_scan_returns_windows_and_focused_id_from_one_command(self):
        payload = {
            "windows": [
                {"window_id": "11", "pid": 101, "class": "game-a"},
                {"window_id": "12", "pid": None, "class": "game-b"},
                {"window_id": "13", "pid": 0, "class": "game-c"},
            ],
            "focused_window_id": "12",
        }
        with mock.patch.object(aw, "host_which", return_value=True), \
             mock.patch.object(aw, "_run_scan_command", return_value=json.dumps(payload)) as run, \
             mock.patch.object(aw, "_read_proc_comm", return_value="game-process"):
            scan = aw.scan_game_windows()

        self.assertEqual(scan.focused_window_id, "12")
        self.assertEqual(scan.windows, [
            {"process": "game-process", "class": "game-a", "pid": 101, "window_id": "11"},
            {"process": "", "class": "game-b", "pid": 0, "window_id": "12"},
            {"process": "", "class": "game-c", "pid": 0, "window_id": "13"},
        ])
        self.assertEqual(run.call_count, 1)
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["kdotool", "kwinscript", "--inline"])
        self.assertIn("workspace.windowList()", command[3])
        self.assertIn("workspace.activeWindow", command[3])
        self.assertIn("w.internalId.toString()", command[3])
        self.assertIn("w.pid", command[3])
        self.assertIn("w.resourceClass", command[3])
        self.assertNotIn("caption", command[3].lower())

    def test_empty_successful_scan_is_distinct_from_failure(self):
        with mock.patch.object(aw, "host_which", return_value=True), \
             mock.patch.object(aw, "_run_scan_command", return_value='{"windows": [], "focused_window_id": null}'):
            scan = aw.scan_game_windows()
        self.assertEqual(scan, aw.WindowScan([], None))

    def test_command_error_and_malformed_payload_fail_safely(self):
        for output in (None, "not json", '{"windows": "broken"}'):
            with self.subTest(output=output), \
                 mock.patch.object(aw, "host_which", return_value=True), \
                 mock.patch.object(aw, "_run_scan_command", return_value=output):
                self.assertIsNone(aw.scan_game_windows())

    def test_kde_rejects_noninteger_or_boolean_pid_values(self):
        for pid in (True, 1.5, 1.0, 0.0, "123"):
            payload = json.dumps({
                "windows": [{"window_id": "11", "pid": pid, "class": "game"}],
                "focused_window_id": None,
            })
            with self.subTest(pid=pid), \
                 mock.patch.object(aw, "host_which", return_value=True), \
                 mock.patch.object(aw, "_run_scan_command", return_value=payload):
                self.assertIsNone(aw.scan_game_windows())

    def test_host_kdotool_uses_host_argv(self):
        payload = '{"windows": [], "focused_window_id": null}'
        seen = []

        def fake_run(command, **kwargs):
            seen.append(command)
            return SimpleNamespace(returncode=0, stdout=payload, stderr="")

        with mock.patch.object(aw, "host_which", return_value=True), \
             mock.patch.object(aw, "host_argv", side_effect=lambda argv: ["flatpak-spawn", "--host", *argv]), \
             mock.patch.object(aw.subprocess, "run", side_effect=fake_run):
            scan = aw.scan_game_windows()

        self.assertEqual(scan, aw.WindowScan([], None))
        self.assertEqual(seen[0][:3], ["flatpak-spawn", "--host", "kdotool"])

    def test_missing_kdotool_does_not_offer_partial_x11_scanning(self):
        with mock.patch.object(aw, "host_which", return_value=False), \
             mock.patch.object(aw, "_kde_scan_supported", return_value=False), \
             mock.patch.object(aw, "_x11_scan_tools_available", return_value=True), \
             mock.patch.object(aw, "_scan_x11_game_windows", return_value=aw.WindowScan([], None)) as scan_x11, \
             mock.patch.dict(os.environ, {"DISPLAY": ":1"}):
            self.assertFalse(aw.auto_start_scan_supported())
            self.assertIsNone(aw.scan_game_windows())
        scan_x11.assert_not_called()

    def test_native_kde_scan_never_falls_back_to_partial_x11_results(self):
        fallback = aw.WindowScan([{'process': 'cs2', 'class': 'cs2',
                                   'pid': 42, 'window_id': '0x1'}], '0x1')
        empty = aw.WindowScan([], None)
        cases = [
            ('KDE fails, X11 succeeds', None, ':1', fallback, None, 0),
            ('both fail', None, ':1', None, None, 0),
            ('no DISPLAY', None, '', fallback, None, 0),
            ('empty KDE is success', empty, ':1', fallback, empty, 0),
            ('nonempty KDE is success', fallback, ':1', empty, fallback, 0),
        ]
        for label, kde_result, display, x11_result, expected, x11_calls in cases:
            with self.subTest(label=label), \
                 mock.patch.object(aw, 'host_which', return_value=True), \
                 mock.patch.object(aw, '_scan_kde_game_windows', return_value=kde_result) as kde, \
                 mock.patch.object(aw, '_scan_x11_game_windows', return_value=x11_result) as x11, \
                 mock.patch.dict(os.environ, {'DISPLAY': display}):
                self.assertEqual(aw.scan_game_windows(), expected)
                kde.assert_called_once_with()
                self.assertEqual(x11.call_count, x11_calls)


class ScanCommandTests(unittest.TestCase):
    def test_xdotool_no_matches_is_empty_but_other_errors_are_failures(self):
        command = ["xdotool", "search", "--class", ".*"]
        for status, stdout, stderr, expected in (
            (1, "", "", ""),
            (1, "", "cannot open display", None),
            (1, "7", "", None),
            (2, "", "", None),
        ):
            with self.subTest(status=status, stdout=stdout, stderr=stderr), \
                 mock.patch.object(aw.subprocess, "run", return_value=SimpleNamespace(
                     returncode=status, stdout=stdout, stderr=stderr)):
                self.assertEqual(aw._run_scan_command(command), expected)

    def test_runner_distinguishes_successful_empty_stdout_from_command_error(self):
        with mock.patch.object(aw.subprocess, "run", return_value=SimpleNamespace(
            returncode=0, stdout="", stderr=""
        )):
            self.assertEqual(aw._run_scan_command(["tool"]), "")
        with mock.patch.object(aw.subprocess, "run", return_value=SimpleNamespace(
            returncode=1, stdout="", stderr="localized command error"
        )):
            self.assertIsNone(aw._run_scan_command(["tool"]))


class X11WindowScanTests(unittest.TestCase):
    def setUp(self):
        self.adapter_patch = mock.patch.object(aw, "_ADAPTER", aw._get_active_window_x11)
        self.adapter_patch.start()
        self.addCleanup(self.adapter_patch.stop)
        patcher = mock.patch.dict(os.environ, {
            'WAYLAND_DISPLAY': '', 'XDG_SESSION_TYPE': 'x11',
        })
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_wmctrl_scan_canonicalizes_window_and_focused_ids(self):
        output = "0x0000000a  0 1234  Game.Class  title\n"

        def run(command, timeout=3.0):
            if command == ["wmctrl", "-lpx"]:
                return output
            if command == ["xdotool", "getactivewindow"]:
                return "10\n"
            raise AssertionError(command)

        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run), \
             mock.patch.object(aw, "_read_proc_comm", return_value="game"):
            scan = aw.scan_game_windows()

        self.assertEqual(scan.windows, [{
            "process": "game", "class": "Class", "pid": 1234, "window_id": "0xa",
        }])
        self.assertEqual(scan.focused_window_id, "0xa")

    def test_successful_empty_wmctrl_scan_is_valid(self):
        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"), \
             mock.patch.object(aw, "_run_scan_command", return_value=""):
            self.assertEqual(aw.scan_game_windows(), aw.WindowScan([], None, used_x11_fallback=True))

    def test_empty_wmctrl_without_fallback_is_still_a_successful_empty_scan(self):
        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: "/usr/bin/wmctrl" if name == "wmctrl" else None), \
             mock.patch.object(aw, "_run_scan_command", return_value="\n  "):
            self.assertEqual(aw.scan_game_windows(), aw.WindowScan([], None))

    def test_empty_or_failed_wmctrl_uses_xdotool(self):
        for wmctrl in ("", "\n  ", None):
            with self.subTest(wmctrl=wmctrl):
                def run(command, timeout=3.0):
                    if command[0] == "wmctrl":
                        return wmctrl
                    if command[1] == "search":
                        return "10"
                    if command[0] == "xprop":
                        return '_NET_WM_PID(CARDINAL) = 42\nWM_CLASS(STRING) = "game", "Game"'
                    if command[1] == "getactivewindow":
                        return "10"
                    raise AssertionError(command)

                with mock.patch.object(aw.shutil, "which", return_value="/tool"), \
                     mock.patch.object(aw, "_run_scan_command", side_effect=run), \
                     mock.patch.object(aw, "_read_proc_comm", return_value="game"):
                    scan = aw.scan_game_windows()
                self.assertEqual(scan, aw.WindowScan([
                    {"process": "game", "class": "Game", "pid": 42, "window_id": "0xa"},
                ], "0xa", used_x11_fallback=True))

    def test_expensive_x11_fallback_is_marked(self):
        def run(command, timeout=3.0):
            if command == ["wmctrl", "-lpx"]:
                return ""
            if command == ["xdotool", "search", "--class", ".*"]:
                return "7"
            if command[0] == "xprop":
                return '_NET_WM_PID(CARDINAL) = 42\nWM_CLASS(STRING) = "game", "Game"'
            if command == ["xdotool", "getactivewindow"]:
                return "7"
            raise AssertionError(command)

        with mock.patch.object(aw.shutil, "which", return_value="/tool"), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run), \
             mock.patch.object(aw, "_read_proc_comm", return_value="game"):
            scan = aw.scan_game_windows()

        self.assertTrue(scan.used_x11_fallback)

    def test_native_and_direct_wmctrl_scans_are_not_marked_expensive(self):
        self.assertFalse(aw.WindowScan([], None).used_x11_fallback)

    def test_empty_wmctrl_does_not_hide_failed_fallback(self):
        with mock.patch.object(aw.shutil, "which", return_value="/tool"), \
             mock.patch.object(aw, "_run_scan_command", side_effect=["", None]):
            self.assertEqual(
                aw.scan_game_windows(),
                aw.WindowScan([], None, used_x11_fallback=True, failed=True),
            )

    def test_wmctrl_failure_is_not_misreported_as_empty(self):
        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: "/usr/bin/wmctrl" if name == "wmctrl" else None), \
             mock.patch.object(aw, "_run_scan_command", return_value=None):
            self.assertIsNone(aw.scan_game_windows())

    def test_xdotool_fallback_scans_71_background_windows_with_one_property_call_each(self):
        ids = [str(index) for index in range(1, 72)]
        search_command = ["xdotool", "search", "--class", ".*"]

        def run(command, timeout=3.0):
            if command == search_command:
                return "\n".join(ids)
            if command == ["xdotool", "getactivewindow"]:
                return "71"
            if command[0] == "xprop":
                self.assertEqual(command[3:], ["_NET_WM_PID", "WM_CLASS"])
                return f'_NET_WM_PID(CARDINAL) = 0\nWM_CLASS(STRING) = "game-{command[2]}", "game-{command[2]}"'
            raise AssertionError(command)

        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else f"/usr/bin/{name}"), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run) as commands:
            scan = aw.scan_game_windows()

        self.assertEqual(commands.call_count, 73)
        self.assertEqual(len(scan.windows), 71)
        self.assertEqual(scan.windows[0]["window_id"], "0x1")
        self.assertEqual(scan.windows[-1]["window_id"], "0x47")
        self.assertEqual(scan.focused_window_id, "0x47")
        self.assertNotIn("--onlyvisible", search_command)

    def test_xdotool_missing_pid_is_retained_when_class_is_available(self):
        def run(command, timeout=3.0):
            if command[:3] == ["xdotool", "search", "--class"]:
                return "7"
            if command[0] == "xprop":
                return '_NET_WM_PID:  not found.\nWM_CLASS(STRING) = "unknown", "Game"'
            if command == ["xdotool", "getactivewindow"]:
                return ""
            raise AssertionError(command)

        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else f"/usr/bin/{name}"), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run):
            scan = aw.scan_game_windows()
        self.assertEqual(scan.windows, [{
            "process": "", "class": "Game", "pid": 0, "window_id": "0x7",
        }])

    def test_xprop_transport_failure_fails_the_whole_scan(self):
        def run(command, timeout=3.0):
            if command[:3] == ["xdotool", "search", "--class"]:
                return "7 8"
            if command[0] == "xprop" and command[2] == "7":
                return '_NET_WM_PID(CARDINAL) = 1234\nWM_CLASS(STRING) = "game", "Game"'
            if command[0] == "xprop" and command[2] == "8":
                return None
            raise AssertionError(command)

        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else f"/usr/bin/{name}"), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run):
            self.assertEqual(
                aw.scan_game_windows(),
                aw.WindowScan([], None, used_x11_fallback=True, failed=True),
            )

    def test_fallback_timeout_is_a_failed_scan_with_fallback_metadata(self):
        clock = [0.0]

        def run(command, timeout=3.0):
            clock[0] += timeout
            return "7" if command[0] == "xdotool" else None

        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else "/tool"), \
             mock.patch.object(aw.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run):
            scan = aw.scan_game_windows()

        self.assertEqual(scan, aw.WindowScan([], None, used_x11_fallback=True, failed=True))

    def test_missing_class_retains_process_and_missing_focus_is_optional(self):
        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else "/tool"), \
             mock.patch.object(aw, "_run_scan_command", side_effect=[
                 "7", '_NET_WM_PID(CARDINAL) = 42\nWM_CLASS:  not found.', None,
             ]), \
             mock.patch.object(aw, "_read_proc_comm", return_value="game"):
            scan = aw.scan_game_windows()
        self.assertEqual(scan, aw.WindowScan([
            {"process": "game", "class": "", "pid": 42, "window_id": "0x7"},
        ], None, used_x11_fallback=True))

    def test_malformed_or_negative_pid_fails_scan(self):
        for pid in ("broken", "-1", "42, 43"):
            with self.subTest(pid=pid), \
                 mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else "/tool"), \
                 mock.patch.object(aw, "_run_scan_command", side_effect=[
                     "7", f'_NET_WM_PID(CARDINAL) = {pid}\nWM_CLASS(STRING) = "game", "Game"',
                 ]):
                self.assertEqual(
                    aw.scan_game_windows(),
                    aw.WindowScan([], None, used_x11_fallback=True, failed=True),
                )

    def test_fallback_deadline_bounds_work_and_discards_partial_results(self):
        clock = [0.0]

        def run(command, timeout=3.0):
            clock[0] += min(1.5, timeout)
            if command[0] == "xdotool":
                return " ".join(map(str, range(1, 72)))
            return '_NET_WM_PID(CARDINAL) = 0\nWM_CLASS(STRING) = "game", "Game"'

        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else "/tool"), \
             mock.patch.object(aw.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run) as commands:
            self.assertEqual(
                aw.scan_game_windows(),
                aw.WindowScan([], None, used_x11_fallback=True, failed=True),
            )
        self.assertEqual(clock[0], 5.0)
        self.assertEqual([call.kwargs["timeout"] for call in commands.call_args_list],
                         [4.0, 1.5, 1.5, 0.5])

    def test_focus_query_also_uses_the_remaining_scan_budget(self):
        clock = [0.0]

        def run(command, timeout=3.0):
            clock[0] += min(4.0, timeout)
            return ""

        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else "/tool"), \
             mock.patch.object(aw.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(aw, "_run_scan_command", side_effect=run) as commands:
            self.assertEqual(
                aw.scan_game_windows(),
                aw.WindowScan([], None, used_x11_fallback=True, failed=True),
            )
        self.assertEqual([call.kwargs["timeout"] for call in commands.call_args_list], [4.0, 1.0])

    def test_xdotool_error_and_malformed_ids_are_failures(self):
        for output in (None, "bad-window-id"):
            with self.subTest(output=output), \
                 mock.patch.object(aw.shutil, "which", side_effect=lambda name: None if name == "wmctrl" else f"/usr/bin/{name}"), \
                 mock.patch.object(aw, "_run_scan_command", return_value=output):
                self.assertEqual(
                    aw.scan_game_windows(),
                    aw.WindowScan([], None, used_x11_fallback=True, failed=True),
                )

    def test_supported_checks_adapter_and_tools(self):
        with mock.patch.object(aw.shutil, "which", side_effect=lambda name: "/usr/bin/wmctrl" if name == "wmctrl" else None):
            self.assertTrue(aw.auto_start_scan_supported())
        with mock.patch.object(aw.shutil, "which", return_value=None):
            self.assertFalse(aw.auto_start_scan_supported())
        with mock.patch.object(aw, "_ADAPTER", aw._get_active_window_sway):
            self.assertFalse(aw.auto_start_scan_supported())
            self.assertIsNone(aw.scan_game_windows())


if __name__ == "__main__":
    unittest.main()
