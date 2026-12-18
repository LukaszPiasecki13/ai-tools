"""Tests for parse_log_line in skills/esp32-serial-monitor/esp32_serial.py.

The script needs pyserial only to talk to a port; parsing is pure, so a stub stands in for the
module when pyserial is not installed.
"""

from __future__ import annotations

import sys
import types
import unittest

from conftest import ROOT

try:
    import serial  # noqa: F401
    import serial.tools.list_ports  # noqa: F401
except ImportError:
    _serial = types.ModuleType("serial")
    _tools = types.ModuleType("serial.tools")
    _ports = types.ModuleType("serial.tools.list_ports")
    _serial.tools = _tools  # type: ignore[attr-defined]
    _tools.list_ports = _ports  # type: ignore[attr-defined]
    sys.modules.update({"serial": _serial, "serial.tools": _tools, "serial.tools.list_ports": _ports})

sys.path.insert(0, str(ROOT / "skills" / "esp32-serial-monitor"))

from esp32_serial import parse_log_line  # noqa: E402


class BracketedStyle(unittest.TestCase):
    def test_timestamp_tag_level_message(self) -> None:
        self.assertEqual(
            parse_log_line("[30008][ENROLL] INFO - Code accepted"),
            {"timestamp": 30008, "tag": "ENROLL", "level": "INFO", "message": "Code accepted"},
        )

    def test_no_space_before_level_still_parses(self) -> None:
        self.assertEqual(parse_log_line("[30008][ENROLL]INFO - x")["level"], "INFO")

    def test_tag_with_dot_and_dash(self) -> None:
        self.assertEqual(parse_log_line("[12][MB1.3] ERROR - read failed")["tag"], "MB1.3")
        self.assertEqual(parse_log_line("[12][PT506-0] WARN - range")["tag"], "PT506-0")

    def test_empty_timestamp(self) -> None:
        self.assertIsNone(parse_log_line("[][BOOT] ERROR - Modem init failed")["timestamp"])


class ColumnStyle(unittest.TestCase):
    def test_uptime(self) -> None:
        self.assertEqual(
            parse_log_line("         9.874 INFO BOOT     == Network: ok (7459 ms) =="),
            {"timestamp": "9.874", "tag": "BOOT", "level": "INFO", "message": "== Network: ok (7459 ms) =="},
        )

    def test_wall_clock(self) -> None:
        result = parse_log_line("11-22 23:25:23 WARN NET      Registration lost, reconnecting")
        self.assertEqual(result["timestamp"], "11-22 23:25:23")
        self.assertEqual(result["tag"], "NET")
        self.assertEqual(result["message"], "Registration lost, reconnecting")

    def test_ansi_colour_codes_are_removed(self) -> None:
        result = parse_log_line("\x1b[31m         0.005 ERR  MB1.3    Read failed\x1b[0m")
        self.assertEqual((result["level"], result["tag"], result["message"]), ("ERR", "MB1.3", "Read failed"))

    def test_bracketed_tag_in_columns(self) -> None:
        self.assertEqual(parse_log_line("    12.345 WARN [NET] link down")["tag"], "NET")

    def test_empty_message(self) -> None:
        self.assertEqual(parse_log_line("         1.000 INFO BOOT")["message"], "")


class NotALogLine(unittest.TestCase):
    def test_garbage_and_protocol_lines(self) -> None:
        for line in ("", "junk", "LOGCMD LEVEL info", "Guru Meditation Error: Core 1 panic"):
            self.assertIsNone(parse_log_line(line), line)


if __name__ == "__main__":
    unittest.main()
