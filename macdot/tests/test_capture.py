"""In-memory checks for the Python/SCK boundary. Never request OS permission."""
import ctypes as C
from pathlib import Path
from queue import Empty, Queue
import sys
import threading
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture


class FakeStream:
    def __init__(self):
        self.starts, self.stops, self.inputs = Queue(), Queue(), Queue()
        self.i = 0

    def ll_start(self, x, y, w, h, video, audio, interval):
        self.i += 1
        self.starts.put((x, y, w, h, video, audio, interval))
        return self.i

    def ll_read(self, handle, raw, capacity, rate):
        try:
            n, data = self.inputs.get(timeout=.01)
        except Empty:
            return 0
        if n == 0:
            data.set()
            return 0
        if n > 0:
            C.cast(rate, C.POINTER(C.c_int32)).contents.value = 16000
        assert len(data) <= capacity
        C.memmove(raw, data, len(data))
        return n

    def ll_stop(self, handle):
        self.stops.put(handle)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.stream = FakeStream()
        lib = patch.object(capture, "_library", return_value=self.stream)
        lib.start()
        self.addCleanup(lib.stop)
        self.source = capture.Capture()
        self.addCleanup(self.source.stop)
        self.results = Queue()
        self.rect = (4, 6, 42, 20)
        self.image = (-1, bytes([4, 3, 2, 255]) * 42 * 20)
        self.sound = (320, np.full(320, .25, dtype=np.float32).tobytes())

    def start(self, video, audio):
        self.source.start(0, self.rect, video, audio, self.results.put, self.results.put, self.results.put)

    def test_dynamic_outputs_and_stop(self):
        self.start(False, False)
        self.assertTrue(self.stream.starts.empty())
        for i, mode in enumerate([(True, False), (False, True), (True, True)], start=1):
            self.source.set_layers(*mode)
            self.assertEqual(self.stream.starts.get(timeout=2), (*self.rect, *mode, 480))
            self.stream.inputs.put(self.image)
            self.stream.inputs.put(self.sound)
            done = threading.Event()
            self.stream.inputs.put((0, done))
            self.assertTrue(done.wait(2))
            if mode[0]:
                frame = self.results.get(timeout=2)
                self.assertEqual(frame.size, (42, 20))
                self.assertEqual(frame.getpixel((0, 0)), (2, 3, 4))
            if mode[1]:
                pcm = self.results.get(timeout=2)
                np.testing.assert_array_equal(pcm, np.full(320, .25, dtype=np.float32))
            self.source.set_layers(False, False)
            self.assertEqual(self.stream.stops.get(timeout=2), i)
            self.assertTrue(self.results.empty())
        self.source.stop()
        self.source.stop()
        self.assertTrue(self.stream.starts.empty())

    def test_error_releases_stream_without_request(self):
        with patch.object(capture, "_permission") as permission:
            self.start(True, True)
            self.stream.inputs.put((-2, "授权已失效\0".encode()))
            self.assertIn("授权已失效", self.results.get(timeout=2))
            self.assertEqual(self.stream.stops.get(timeout=2), 1)
            permission.assert_not_called()

    def test_reject_invalid_selection(self):
        for bad in [(-1, 0, 1280, 720), (1, 0, 3, 2), (0, 0, 30000, 30000)]:
            with self.assertRaises(ValueError):
                self.source.start(0, bad, True, True, None, None, None)
        with self.assertRaises(ValueError):
            self.source.start(1, self.rect, True, True, None, None, None)
        self.assertTrue(self.stream.starts.empty())

    def test_stop_discards_in_flight_output(self):
        reading = threading.Event()
        release = threading.Event()
        def wait_for_stop(handle, raw, capacity, rate):
            reading.set()
            release.wait(2)
            return -1
        self.stream.ll_read = wait_for_stop
        self.start(True, False)
        self.assertTrue(reading.wait(2))
        self.source.stop()
        release.set()
        self.assertEqual(self.stream.stops.get(timeout=2), 1)
        self.assertTrue(self.results.empty())

    def test_bounded_packetization(self):
        chunks = capture._Packets()
        data = np.array([np.nan, np.inf, -np.inf, 3, -4] * 64, dtype="float32")
        self.assertEqual(list(chunks.feed(data[:80], 16000)), [])
        out = list(chunks.feed(data[80:], 16000))
        self.assertEqual(len(out), 1)
        np.testing.assert_array_equal(out[0][:5], [0, 1, -1, 1, -1])
        self.assertEqual(list(chunks.feed(data[:80], 16000)), [])
        self.assertEqual(list(chunks.feed(data[80:], -16000)), [])  # overflow breaks continuity
        fallback = np.sin(np.arange(48000) / 16).astype(np.float32)
        output = list(chunks.feed(fallback, 48000))
        self.assertGreater(len(output), 42)
        self.assertTrue(all(p.shape == (320,) and p.dtype == np.float32 for p in output))


if __name__ == "__main__":
    unittest.main()
