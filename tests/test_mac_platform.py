"""macOS platform bridge unit tests (no physical desktop input)."""

from __future__ import annotations

import ctypes
import sys
import time
import unittest
from unittest.mock import patch
from ctypes import c_double, c_uint32, c_void_p, byref
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication

if sys.platform == "darwin":
    import mac_platform
    from mac_platform import Hotkeys, _EventHotKeyID, _HOTKEY_SIGNATURE, _carbon
    from main import Main


class MacFallbackTests(unittest.TestCase):
    def test_vision_uses_installed_tags_and_falls_back_for_missing_languages(self):
        import mac_ocr
        installed = [("en-US", ""), ("vi-VN", ""), ("zh-Hans", "")]
        with (patch.object(sys, "platform", "darwin"),
              patch.dict(sys.modules, {"Foundation": object(), "Quartz": object(), "Vision": object()}),
              patch.object(mac_ocr, "available_languages", return_value=installed)):
            self.assertEqual(mac_ocr.native_engines("vi")[0].tag, "vi-VN")
            self.assertEqual(mac_ocr.native_engines("ar"), [])
            self.assertEqual([e.code for e in mac_ocr.native_engines(None)], ["en", "zh"])

    def test_audio_failure_includes_permission_guidance(self):
        from session import Options, Session
        session = Session(Options((0, 0, 320, 180)), lambda *_: None)
        with (patch.object(sys, "platform", "darwin"),
              patch.object(session, "_voice_capture_mac", side_effect=RuntimeError("audio denied"))):
            with self.assertRaisesRegex(RuntimeError, "系统音频录制权限"):
                session._audio()


@unittest.skipUnless(sys.platform == "darwin", "macOS platform tests")
class MacPlatformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_version_and_capability_helpers(self):
        version = mac_platform.macos_version()
        self.assertTrue(all(isinstance(part, int) for part in version))
        self.assertIsInstance(mac_platform.audio_supported(), bool)
        self.assertIsInstance(mac_platform.screen_capture_allowed(), bool)

    def test_carbon_hotkey_callbacks(self):
        calls = []
        hotkeys = Hotkeys(lambda: calls.append("stop"), lambda: calls.append("toggle"))
        self.addCleanup(hotkeys.shutdown)
        # Registration succeeds on a normal desktop; even when another process
        # owns a shortcut, install the dispatch targets to test our handler.
        hotkeys._callbacks.update({1: lambda: calls.append("stop"), 2: lambda: calls.append("toggle")})
        _carbon.CreateEvent.argtypes = [
            c_void_p, c_uint32, c_uint32, c_double, c_uint32, ctypes.POINTER(c_void_p)
        ]
        _carbon.CreateEvent.restype = ctypes.c_int32
        _carbon.SetEventParameter.argtypes = [c_void_p, c_uint32, c_uint32, c_uint32, c_void_p]
        _carbon.SetEventParameter.restype = ctypes.c_int32
        _carbon.SendEventToEventTarget.argtypes = [c_void_p, c_void_p]
        _carbon.SendEventToEventTarget.restype = ctypes.c_int32
        _carbon.ReleaseEvent.argtypes = [c_void_p]
        for index in (1, 2):
            event = c_void_p()
            self.assertEqual(
                _carbon.CreateEvent(None, 0x6B657962, 5, 0.0, 0, byref(event)), 0
            )
            key_id = _EventHotKeyID(_HOTKEY_SIGNATURE, index)
            self.assertEqual(
                _carbon.SetEventParameter(
                    event, 0x2D2D2D2D, 0x686B6964, ctypes.sizeof(key_id), byref(key_id)
                ),
                0,
            )
            self.assertEqual(
                _carbon.SendEventToEventTarget(event, _carbon.GetApplicationEventTarget()), 0
            )
            _carbon.ReleaseEvent(event)
        for _ in range(20):
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual(calls, ["stop", "toggle"])

    def test_update_check_never_offers_windows_upgrade(self):
        window = Main(test=True)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.stop, False)
        asset = {"version": "9.9.9", "name": "LiveLens-9.9.9-Windows-x64-Portable.zip",
                 "patch": False}
        window.checked_update((["程序 v9.9.9"], asset))
        self.assertIsNone(window.update_asset)
        self.assertEqual(window.update_link.text(), "查看更新")


if __name__ == "__main__":
    unittest.main(verbosity=2)
