"""v1.1.0 phrase segmentation for system playback supplied by ScreenCaptureKit."""
from __future__ import annotations
from collections import deque
from typing import Callable
import numpy as np
import soxr

_FRAME = .020
_RATE = 16000
_PhraseCallback = Callable[[np.ndarray, float, float], None]


def devices():
    return [(0, "系统播放声音（排除映译）")]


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
        """Flush a pending phrase when ScreenCaptureKit goes idle without sending silence."""
        if self.voiced >= 5:
            # Keep up to 120 ms of trailing silence. Time the phrase at the
            # captured samples, independently of downstream inference delays.
            self._submit(self.on_phrase)
        self.prepared=False
        self.frames.clear()
        self.history.clear()
        self.voiced = self.quiet = 0
