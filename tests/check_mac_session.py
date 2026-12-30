"""Run the complete macOS GUI pipeline on generated screen/audio fixtures.

No desktop capture or physical audio endpoint is opened by this test; it
exercises the same worker threads, queues, NLLB, Whisper, subtitle layers and
controls that the packaged desktop app uses.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
import wave
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soxr

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from main import Main, QApplication, QMessageBox, STYLES, live_ocr
import live_audio
from session import Session


class MacSessionChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform != "darwin":
            raise unittest.SkipTest("macOS pipeline check")
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyleSheet(STYLES)
        wav = ROOT / "build" / "macos-validation" / "sample.wav"
        if not wav.is_file():
            raise unittest.SkipTest(f"Missing speech fixture {wav}")
        with wave.open(str(wav)) as handle:
            raw = handle.readframes(handle.getnframes())
            cls.audio = soxr.resample(
                np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0,
                handle.getframerate(), 16000,
            )

    def spin(self, condition, timeout=90):
        deadline = time.monotonic() + timeout
        while not condition() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_stream_and_controls(self):
        window = Main(test=True)
        window.setStyleSheet(STYLES)
        image = __import__("sample").to_pil(window.canvas.image)
        errors = []

        @contextmanager
        def synthetic(rect):
            yield lambda: image

        def fake_audio(session, sound, on_phrase, level):
            detector = live_audio.Phrases(16000, on_phrase, session.opt.chunk)
            stamp = time.monotonic()
            for index in range(0, len(self.audio) - 319, 320):
                level(detector.feed(self.audio[index:index + 320], stamp + index / 16000))
            detector.finish()
            session.stop.wait(30)

        with (
            patch.object(Session, "_voice_capture_mac", fake_audio),
            patch.object(live_ocr, "_screen", synthetic),
            patch.object(QMessageBox, "warning", lambda *args: errors.append(args[-1])),
        ):
            window.go.click()
            self.assertIsNotNone(window.session)
            try:
                self.spin(
                    lambda: bool(window.ontop and window.ontop.labels and window.ontop.spoken
                                 and any("news" in row[3].lower() for row in window.records
                                         if row[2] == "语音"))
                )
                self.assertFalse(errors, errors)
                self.assertGreaterEqual(len(window.ontop.labels), 7)
                self.assertIn("news", window.ontop.spoken[0].lower())
                self.assertTrue(window.panel.title_btn.isChecked())
                window.panel.screen_btn.click()
                self.assertFalse(window.ontop.screen_visible)
                self.assertEqual(len(window.ontop.visible_labels()), 1)
                self.assertIn("markets", window.ontop.visible_labels()[0].raw.lower())
                window.panel.audio_btn.click()
                self.assertFalse(window.ontop.caption.isVisible())
                window.panel.locate.click()
                self.assertTrue(window.ontop.caption.isVisible())
                window.panel.screen_btn.click()
                self.assertTrue(window.ontop.screen_visible)

                caption = window.ontop.caption
                start = caption.mapToGlobal(caption.rect().center())
                destination = window.ontop.bounds().center()
                for kind, point in (
                    (QEvent.MouseButtonPress, start),
                    (QEvent.MouseMove, destination),
                    (QEvent.MouseButtonRelease, destination),
                ):
                    mouse = QMouseEvent(
                        kind, QPointF(caption.mapFromGlobal(point)), QPointF(point),
                        Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton,
                        Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton,
                        Qt.NoModifier,
                    )
                    self.app.sendEvent(caption, mouse)
                    self.app.processEvents()
                self.assertIsNotNone(window.anchor)
                self.assertLess((caption.geometry().center() - destination).manhattanLength(), 4)
                window.reset_btn.click()
                self.assertIsNone(window.anchor)
                window.panel.eye.click()
                self.assertFalse(window.ontop.isVisible())
                window.panel.eye.click()
                self.assertTrue(window.ontop.isVisible())
                window.panel.stop_button.click()
                self.assertIsNone(window.session)
                self.assertTrue(window.isVisible())
                self.spin(lambda: all(not thread.is_alive() for thread in window.retired), 3)
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
