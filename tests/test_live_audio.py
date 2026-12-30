"""Synthetic audio only. No physical endpoint is opened by these tests."""
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import live_audio as audio


def tone(rate=48000):
    return np.sin(2 * np.pi * 440 * np.arange(rate // 50) / rate).astype(np.float32) * 0.16


class PhraseTests(unittest.TestCase):
    def setUp(self):
        self.results = []
        self.phrases = audio.Phrases(48000, lambda *result: self.results.append(result), 3.6)
        self.now = 100.0
        self.loud, self.silent = tone(), np.zeros(960, np.float32)

    def feed(self, frame, count):
        for _ in range(count):
            self.now += 0.02
            level = self.phrases.feed(frame, self.now)
            self.assertTrue(0 <= level <= 1)

    def test_silence_and_click_are_ignored(self):
        self.feed(self.silent, 250)
        self.feed(self.loud, 2)
        self.feed(self.silent, 250)
        self.assertEqual(len(self.results), 0)
        self.assertLessEqual(len(self.phrases.history), 8)

    def test_timing_and_resampling(self):
        self.feed(self.silent, 30)
        self.feed(self.loud, 50)
        self.feed(self.silent, 22)
        (speech, start, end), = self.results
        self.assertEqual(speech.shape, (20480,))
        self.assertEqual(speech.dtype, np.float32)
        self.assertAlmostEqual(start, 100.44)
        self.assertAlmostEqual(end, 101.72)
        self.assertAlmostEqual(speech.size / 16000, end - start)
        self.assertGreater(float(np.abs(speech).max()), 0.1)

    def test_continuous_sound_flushes_at_deadline(self):
        self.feed(self.loud, 400)
        self.assertEqual(len(self.results), 2)
        self.phrases.finish()
        self.assertEqual(len(self.results), 3)
        for speech, start, end in self.results:
            self.assertLessEqual(len(speech), 57600)
            self.assertAlmostEqual(len(speech) / 16000, end - start)
        self.assertAlmostEqual(self.results[0][2], self.results[1][1])

    def test_mix_and_clipping(self):
        stereo = np.array([[0.2, 0.6], [4, 3], [-2, -2], [np.nan, 0]], np.float32)
        mono = audio.mono(stereo.tobytes(), 2)
        np.testing.assert_allclose(mono, np.array([0.4, 1, -1, 0]))

    def test_idle_flush_preserves_last_word_only_once(self):
        self.feed(self.loud, 20)
        self.phrases.finish()
        self.phrases.finish()
        (samples, start, end), = self.results
        self.assertAlmostEqual(end, self.now)
        self.assertAlmostEqual(start, 100.0)
        self.assertEqual(len(samples), 6400)

    def test_short_pause_in_middle_keeps_words_together(self):
        self.feed(self.loud, 25)
        self.feed(self.silent, 9)
        self.feed(self.loud, 20)
        self.feed(self.silent, 25)
        (samples, _, _), = self.results
        self.assertEqual(len(samples), 19200)


@unittest.skipUnless(sys.platform == "win32", "WASAPI capture tests run on Windows")
class LoopbackTests(unittest.TestCase):
    def setUp(self):
        self.loopback = dict(index=10, name="Speaker [Loopback]", isLoopbackDevice=True,
                             maxInputChannels=2, defaultSampleRate=44100)
        self.mic = dict(index=5, name="Microphone", isLoopbackDevice=False, maxInputChannels=1)
        self.host = Mock()
        self.host.get_loopback_device_info_generator.return_value = [self.mic, self.loopback]
        self.host.get_default_wasapi_loopback.return_value = self.loopback
        self.host.get_device_info_by_index.return_value = self.mic
        self.stop = threading.Event()
        replacement = patch.object(audio.pa, "PyAudio", return_value=self.host)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_no_mic_fallback(self):
        self.assertEqual(audio.devices(), [(10, "Speaker")])
        with self.assertRaises(RuntimeError):
            audio.capture(self.stop, 5, Mock(), Mock(), Mock())
        self.host.open.assert_not_called()

    def test_default_capture_returns_mono_then_stops(self):
        stream = Mock()
        frames = np.repeat(tone(44100), 2)
        silent = np.zeros_like(frames)

        def open_stream(**kwargs):
            self.assertEqual(kwargs["input_device_index"], 10)
            self.assertEqual(kwargs["frames_per_buffer"], 882)
            for samples in [frames] * 12 + [silent] * 20:
                kwargs["stream_callback"](samples.tobytes(), 882, {}, 0)
            return stream

        self.host.open.side_effect = open_stream
        phrases, levels = [], []

        def received(*result):
            phrases.append(result)
            self.stop.set()

        timer = threading.Timer(2, self.stop.set)
        timer.start()
        try:
            audio.capture(self.stop, None, received, levels.append, Mock())
        finally:
            timer.cancel()
        self.assertEqual(phrases[0][0].shape, (5760,))
        self.assertGreater(max(levels), 0)
        self.assertEqual(levels[-1], 0)
        stream.close.assert_called_once()
        self.host.terminate.assert_called_once()

    def test_idle_can_stop_without_an_audio_callback(self):
        timer = threading.Timer(0.02, self.stop.set)
        started = time.monotonic()
        timer.start()
        audio.capture(self.stop, None, Mock(), Mock(), Mock())
        self.assertLess(time.monotonic() - started, 1)
        self.host.open.return_value.close.assert_called_once()

    def test_disconnected_device_gives_error_and_releases_stream(self):
        self.host.open.return_value.is_active.return_value = False
        with self.assertRaisesRegex(RuntimeError, "设备已断开"):
            audio.capture(self.stop, None, Mock(), Mock(), Mock())
        self.host.open.return_value.close.assert_called_once()
        self.host.terminate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
