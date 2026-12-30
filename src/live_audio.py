"""WASAPI playback capture. All timestamps use the local monotonic clock."""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from queue import Empty, Full, Queue
import sys
from threading import Event, Lock
from time import monotonic
from typing import Callable

import numpy as np
import soxr

try:
    import pyaudiowpatch as pa
except (ImportError, OSError):
    # macOS uses the native LiveLensAudio process-tap bridge from session.py.
    pa = None

_FRAME = 0.020  # PortAudio supplies one 20 ms buffer per callback.
_RATE = 16000
_host_lock = Lock()
_PhraseCallback = Callable[[np.ndarray, float, float], None]


@contextmanager
def _host():
    # PortAudio initialization and shutdown must be serialized even if the UI
    # refreshes the list of outputs while another thread is still stopping.
    if pa is None:
        raise RuntimeError("系统播放回环仅在 Windows 上使用 PortAudio。")
    try:
        with _host_lock:
            host = pa.PyAudio()
        try:
            yield host
        finally:
            with _host_lock:
                host.terminate()
    except (OSError, ValueError, LookupError) as exc:
        raise RuntimeError(
            f"无法读取系统播放声音。请检查耳机或扬声器，重新选择输出设备后再试。\n{exc}"
        ) from exc


def _is_playback(info: dict) -> bool:
    return bool(info and info.get("isLoopbackDevice") and info.get("maxInputChannels", 0) > 0)


def devices() -> list[tuple[int, str]]:
    """List only WASAPI output loopbacks, never microphone endpoints."""
    if sys.platform == "darwin":
        return []
    with _host() as host:
        return [
            (info["index"], info["name"].removesuffix(" [Loopback]").strip())
            for info in host.get_loopback_device_info_generator()
            if _is_playback(info)
        ]


def mono(data: bytes, channels: int) -> np.ndarray:
    """Downmix interleaved float32 PCM bytes to a clipped mono array."""
    channels_data = np.frombuffer(data, dtype=np.float32).reshape(-1, channels)
    # The first three channels of surround output contain front L/R and center.
    mix = channels_data[:, :3].mean(axis=1)
    np.nan_to_num(mix, copy=False, posinf=1.0, neginf=-1.0)
    return np.clip(mix, -1.0, 1.0, out=mix)


class Phrases:
    """Bounded energy gate with pre-roll, an end pause and a hard latency cap."""

    def __init__(self, rate: int, on_phrase: _PhraseCallback, max_seconds: float = 3.6,
                 prepare: _PhraseCallback | None = None):
        self.rate = rate
        self.on_phrase = on_phrase
        self.limit = max(25, int(max_seconds / _FRAME))
        self.history: deque[np.ndarray] = deque(maxlen=8)
        self.frames: list[np.ndarray] = []
        self.voiced = self.quiet = 0
        self.end = 0.0
        self.prepare = prepare
        self.prepared = False

    def feed(self, frame: np.ndarray, ended: float) -> float:
        """Accept 20 ms of mono float32 and its monotonic end time. Return level in [0, 1]."""
        rms = float(np.sqrt(np.mean(frame * frame)))
        level = float(max(0.0, min(1.0, 1.0 + np.log10(max(rms, 1e-6)) / 3)))
        if rms >= 0.002:  # approximately -54 dBFS
            if not self.frames:
                self.frames.extend(self.history)
                self.history.clear()
            self.voiced += 1
            self.quiet = 0
        elif not self.frames:
            self.history.append(frame)
            return level
        else:
            self.quiet += 1
        self.frames.append(frame)
        self.end = ended
        # Near the limit prefer even a brief pause to cutting the next word.
        if (self.quiet >= 19 or len(self.frames) >= self.limit
                or (len(self.frames) >= self.limit * 0.78 and self.quiet >= 5)):
            self.finish()
        elif self.quiet == 10:
            self.prepare_pause()
        return level

    def prepare_pause(self):
        # A final clip retains six silent frames. At 200 ms the samples for
        # a genuine pause are already available, but a pause is not final yet.
        if self.prepare is not None and not self.prepared and self.voiced >= 10:
            self.prepared=True
            self._submit(self.prepare)

    def _submit(self, callback):
        trim = max(0, self.quiet - 6)
        frames = self.frames[:len(self.frames) - trim]
        raw = np.concatenate(frames)
        ended = self.end - trim * _FRAME
        samples = soxr.resample(raw, self.rate, _RATE)
        np.clip(samples, -1.0, 1.0, out=samples)
        callback(samples, ended - len(raw) / self.rate, ended)

    def finish(self) -> None:
        """Flush a pending phrase when WASAPI goes idle without sending silence."""
        if self.voiced >= 5:
            # Keep up to 120 ms of trailing silence. Time the phrase at the
            # captured samples, independently of downstream inference delays.
            self._submit(self.on_phrase)
        self.prepared=False
        self.frames.clear()
        self.history.clear()
        self.voiced = self.quiet = 0


def capture(
    stop: Event,
    device: int | None,
    on_phrase: _PhraseCallback,
    on_level: Callable[[float], None],
    on_status: Callable[[str], None],
    max_seconds: float = 3.6,
    prepare: _PhraseCallback | None = None,
) -> None:
    """Run on a worker. None selects the current default playback device."""
    if pa is None:
        raise RuntimeError("当前平台不支持 WASAPI 回环采集。")
    if stop.is_set():
        return
    buffers: Queue = Queue(maxsize=40)

    def receive(data, count, timing, flags):
        # Keep the real-time callback short. Never wait for inference or UI.
        if stop.is_set():
            return None, pa.paComplete
        when = monotonic()
        try:
            buffers.put_nowait((when, data, flags & pa.paInputOverflow))
        except Full:
            # Discard the old backlog instead of allowing latency to grow.
            while True:
                try:
                    buffers.get_nowait()
                except Empty:
                    break
            buffers.put_nowait((when, data, True))
        return None, pa.paContinue

    with _host() as host:
        info = (host.get_default_wasapi_loopback() if device is None
                else host.get_device_info_by_index(device))
        # A saved device index may be reassigned to an input after hot-plug.
        if not _is_playback(info):
            raise RuntimeError("未找到所选播放设备。请检查 Windows 声音输出设置并重新选择。")
        channels, rate = int(info["maxInputChannels"]), int(info["defaultSampleRate"])
        phrases = Phrases(rate, on_phrase, max_seconds, prepare)
        stream = host.open(
            format=pa.paFloat32, channels=channels, rate=rate, input=True,
            input_device_index=info["index"], frames_per_buffer=round(rate * _FRAME),
            stream_callback=receive,
        )
        last = last_level = last_warning = 0.0
        try:
            while not stop.is_set():
                try:
                    when, data, overflow = buffers.get(timeout=0.08)
                except Empty:
                    if stop.is_set():
                        break
                    if not stream.is_active():
                        raise RuntimeError("声音输出设备已断开。请重新选择播放设备并开始翻译。")
                    if last and monotonic() - last >= 0.38:
                        phrases.finish()
                        on_level(0.0)
                        last = 0.0
                    elif last and monotonic() - last >= 0.18:
                        phrases.prepare_pause()
                    continue
                if stop.is_set():
                    break
                if overflow or (last and when - last > 0.38):
                    phrases.finish()
                    if overflow and when - last_warning > 4:
                        on_status("音频处理短暂落后，已跳到当前播放位置。")
                        last_warning = when
                if data:
                    level = phrases.feed(mono(data, channels), when)
                    if when - last_level >= 0.06:
                        on_level(level)
                        last_level = when
                    last = when
        finally:
            stream.close()
            on_level(0.0)
