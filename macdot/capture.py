"""Private, in-process ScreenCaptureKit input for user-selected primary-display content.

Call has_permission() and, only after a user gesture, request_permission() from
the UI thread. Capture itself never requests permission. System sound is the
whole system mix excluding this process, independent of the visible rectangle.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import sys
import threading
import time

import numpy as np
from PIL import Image
import soxr


def _permission(name: str) -> bool:
    quartz = C.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    fn = getattr(quartz, name)
    fn.argtypes, fn.restype = [], C.c_bool
    return bool(fn())


def has_permission() -> bool:
    return _permission("CGPreflightScreenCaptureAccess")


def request_permission() -> bool:
    return _permission("CGRequestScreenCaptureAccess")


def _library(path):
    if path is None:
        roots = [Path(__file__).resolve().parent]
        if getattr(sys, "frozen", False):
            roots = [Path(sys.executable).resolve().parents[1] / "Resources",
                     Path(sys.executable).resolve().parents[1] / "Frameworks", *roots]
        if hasattr(sys, "_MEIPASS"):
            roots.append(Path(sys._MEIPASS))
        path = next((p for root in roots if (p := root / "native/libCapture.dylib").is_file()), None)
        if path is None:
            raise RuntimeError("缺少 macOS 采集组件 libCapture.dylib，请重新构建或安装。")
    library = C.CDLL(str(Path(path).resolve(strict=True)))
    library.ll_start.argtypes = [C.c_int32] * 7
    library.ll_start.restype = C.c_void_p
    library.ll_start_card.argtypes = [C.c_int32] * 6
    library.ll_start_card.restype = C.c_void_p
    library.ll_read.argtypes = [C.c_void_p, C.c_void_p, C.c_int32, C.POINTER(C.c_int32)]
    library.ll_read.restype = C.c_int32
    library.ll_stop.argtypes = [C.c_void_p]
    library.ll_stop.restype = None
    return library


class _Packets:
    """Normalize variable-size SCK buffers to independent, contiguous 20 ms frames."""
    def __init__(self):
        self._rate = 0
        self._last = 0.0

    def feed(self, data, rate):
        now = time.monotonic()
        # A negative rate denotes a native queue overrun. Do not splice a partial
        # old packet or a filter delay line into a new segment after a gap.
        if rate != self._rate or now - self._last > .38:
            self._rate = abs(rate)
            self._resampler = (soxr.ResampleStream(self._rate, 16000, 1, dtype="float32", quality="MQ")
                               if self._rate != 16000 else None)
            self._pending = np.empty(0, dtype=np.float32)
        self._last = now
        samples = np.frombuffer(data, dtype=np.float32)
        if self._resampler:
            samples = self._resampler.resample_chunk(samples)
        samples = np.concatenate((self._pending, samples))
        np.nan_to_num(samples, copy=False, posinf=1., neginf=-1.)
        np.clip(samples, -1., 1., out=samples)
        n = len(samples) // 320 * 320
        self._pending = samples[n:].copy()
        for i in range(0, n, 320):
            yield samples[i:i + 320].copy()


class Capture:
    """One bounded reader thread, with no native callbacks into Python.

    start() and set_layers() are asynchronous. Callbacks run on the reader
    thread and should enqueue work without blocking. rect uses Qt logical
    coordinates, relative to the primary display (display_index=0).
    """
    def __init__(self, path=None, *, fixture_pid=None):
        self._fixture_pid = fixture_pid
        self._path = path
        self._condition = threading.Condition()
        self._reader = None
        self._generation = 0
        self._layers = (False, False)

    def start(self, display_index, rect, video, audio, on_frame, on_audio, on_error, interval=.48):
        if display_index != 0:
            raise ValueError("请在主屏幕上选择画面。")
        x, y, w, h = rect
        if (not all(isinstance(i, int) and 0 <= i <= 32768 for i in rect)
                or w < 16 or h < 10 or w * h > 64 * 1024 * 1024):
            raise ValueError("请在主屏幕范围内选择有效的画面区域。")
        interval_ms = round(max(.1, min(interval, 10.)) * 1000)
        with self._condition:
            if self._reader is not None:
                raise RuntimeError("当前已有采集任务。")
            self._layers = bool(video), bool(audio)
            self._reader = threading.Thread(
                target=self._run, args=((x, y, w, h), interval_ms, on_frame, on_audio, on_error),
                daemon=True, name="macdot-capture")
            self._reader.start()

    def set_layers(self, video, audio):
        layers = bool(video), bool(audio)
        with self._condition:
            if self._reader is not None and layers != self._layers:
                self._layers = layers
                self._generation += 1
                self._condition.notify_all()

    def stop(self):
        with self._condition:
            reader = self._reader
            self._reader = None
            self._generation += 1
            self._condition.notify_all()
        if reader and reader is not threading.current_thread():
            reader.join(timeout=.12)

    def _run(self, rect, interval_ms, on_frame, on_audio, on_error):
        me = threading.current_thread()
        try:
            lib = _library(self._path)
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: me is not self._reader or any(self._layers))
                    if me is not self._reader:
                        return
                    generation = self._generation
                    video, audio = self._layers
                # Recreate the filter and register only the newly authorized outputs.
                _, _, w, h = rect
                raw = C.create_string_buffer(max(65536, w * h * 4 if video else 0))
                pcm = _Packets()
                with self._condition:
                    if generation != self._generation:
                        continue
                    if self._fixture_pid is None:
                        handle = lib.ll_start(*rect, video, audio, interval_ms)
                    else:
                        if not video or audio:
                            raise ValueError("模拟新闻窗口仅允许画面测试")
                        handle = lib.ll_start_card(*rect, self._fixture_pid, interval_ms)
                try:
                    while generation == self._generation:
                        rate = C.c_int32()
                        n = lib.ll_read(handle, raw, len(raw), C.byref(rate))
                        if generation != self._generation:
                            break
                        if n == -2:
                            raise RuntimeError(raw.value.decode("utf-8", "replace"))
                        if n == -1 and video:
                            image = Image.frombytes("RGB", (w, h), memoryview(raw)[:w * h * 4],
                                                    "raw", "BGRX")
                            if generation == self._generation:
                                on_frame(image)
                        if n > 0 and audio:
                            for packet in pcm.feed(memoryview(raw)[:4 * n], rate.value):
                                if generation != self._generation:
                                    break
                                on_audio(packet)
                finally:
                    lib.ll_stop(handle)
        except Exception as exc:
            if me is self._reader:
                on_error("无法继续采集。" + str(exc))
        finally:
            with self._condition:
                if self._reader is me:
                    self._reader = None
