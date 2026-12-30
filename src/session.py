"""A session owns its workers and its data. Only short-lived, in-memory buffers."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
from typing import Callable

from engines import Speech, Translator

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Options:
    rect: tuple[int, int, int, int]
    source: str = "en"
    target: str = "zh"
    screen: bool = True
    audio: bool = True
    device: int | None = None
    voice: bool = False
    speed: float = .48
    chunk: float = 3.6
    model: str = "base"


@dataclass(frozen=True)
class Label:
    raw: str
    translated: str
    x: int
    y: int
    w: int
    h: int


def offer(q, item):
    """The producer never blocks on a slow model."""
    try:
        q.put_nowait(item)
        return False
    except queue.Full:
        try:
            q.get_nowait()
        except queue.Empty:
            pass
        q.put_nowait(item)
        return True


def translate_frame(model, lines, src, dst):
    texts = [item[0] for item in lines]
    values = model.translate(texts, src, dst)
    return [Label(raw, value, *pos) for (raw, *pos), value in zip(lines, values, strict=True)]


class Session:
    def __init__(self, opt: Options, send: Callable):
        self.opt = opt
        self.send = send
        self.stop = threading.Event()
        self.frames = queue.Queue(1)
        self.clips = queue.Queue(2)
        self.transcripts = queue.Queue(1)
        self.recognizing = threading.Event()
        self.next_prepare = 0.0
        self.latest_end = 0.0
        self.threads = []
        self.bridge = None
        self.epoch = time.monotonic()
        self.epoch_wall = time.time()

    def _launch(self, fn):
        thread = threading.Thread(target=self._guard, args=(fn,), name=fn.__name__, daemon=True)
        self.threads.append(thread)
        thread.start()

    def _guard(self, fn):
        try:
            fn()
        except Exception as exc:
            if not self.stop.is_set():
                self.stop.set()
                self.send("error", str(exc) or type(exc).__name__)

    def start(self):
        self._launch(self._load)

    def close(self):
        self.stop.set()

    def _load(self):
        self.send("status", "正在加载本地模型…")
        self.translator = Translator()
        if self.stop.is_set():
            return
        if self.opt.audio:
            self.speech = Speech(self.opt.model)
        if self.stop.is_set():
            return
        self.send("ready", None)
        if self.opt.screen:
            self._launch(self._frames)
            self._launch(self._screen)
        if self.opt.audio:
            self._launch(self._translate_speech)
            self._launch(self._phrases)
            self._launch(self._audio)

    def _screen(self):
        import live_ocr
        opt = self.opt
        def receive(lines, start, end):
            offer(self.frames, (start, lines))
        lang = None if opt.source == "auto" else opt.source
        live_ocr.capture(self.stop, opt.rect, lang, receive, lambda s: self.send("screen_status", s), opt.speed)

    def _frames(self):
        prev = []
        while not self.stop.is_set():
            try:
                start, lines = self.frames.get(timeout=.2)
            except queue.Empty:
                continue
            if lines == prev:
                continue
            prev = lines
            labels = translate_frame(self.translator, lines, self.opt.source, self.opt.target)
            if not self.stop.is_set():
                self.send("frame", (start, labels))

    def _on_phrase(self, samples, start, end):
        self.latest_end = end
        if offer(self.clips, (start, end, samples, False)):
            self.send("audio_status", "语音处理落后，已跳到较新的片段")

    def _prepare_pause(self, samples, start, end):
        # Only idle recognition capacity can be used for an unconfirmed pause.
        # This path must never evict an actual utterance.
        if (self.recognizing.is_set() or not self.clips.empty() or
                not self.transcripts.empty() or time.monotonic()<self.next_prepare):
            return
        try:
            self.clips.put_nowait((start, end, samples, True))
        except queue.Full:
            pass

    def _audio(self):
        import live_audio
        def level(value):
            self.send("level", value)
        if self.opt.voice:
            try:
                self._voice_capture(live_audio, self._on_phrase, level)
                return
            except (OSError, RuntimeError, subprocess.SubprocessError) as err:
                if self.stop.is_set():
                    return
                self.send("audio_status", f"朗读不可用，继续显示语音字幕。{err}")
        live_audio.capture(self.stop, self.opt.device, self._on_phrase, level,
                           lambda s: self.send("audio_status", s), self.opt.chunk,
                           self._prepare_pause)

    def _voice_capture(self, sound, on_phrase, level):
        import numpy as np
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        p = subprocess.Popen([str(ROOT / "VoiceBridge.exe"), self.opt.target],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             creationflags=flags)
        self.bridge = p
        def stop_child():
            while p.poll() is None:
                if self.stop.wait(.1):
                    try:
                        p.stdin.close()
                        p.wait(timeout=.45)
                    except (subprocess.TimeoutExpired, OSError):
                        p.terminate()
                    break
        threading.Thread(target=stop_child, daemon=True).start()
        self.send("audio_status", "正在翻译系统声音，排除本程序的朗读")
        phrases = sound.Phrases(16000, on_phrase, self.opt.chunk, self._prepare_pause)
        i = 0
        try:
            while not self.stop.is_set():
                packet = p.stdout.read(640)
                if len(packet) != 640:
                    if self.stop.is_set():
                        return
                    if p.wait(timeout=2) == 2:
                        raise RuntimeError("无法加载系统或内置朗读语音，请检查语音组件是否完整。")
                    raise RuntimeError("无法打开朗读或回声隔离。请使用 Windows 11，并检查默认扬声器。也可以关闭朗读继续翻译。")
                data = np.frombuffer(packet, dtype="<i2").astype(np.float32) / 32768.
                value = phrases.feed(data, time.monotonic())
                if i % 4 == 0:
                    level(value)
                i += 1
        finally:
            self.bridge = None
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=2)

    def _phrases(self):
        import numpy as np
        candidate = None
        while not self.stop.is_set():
            try:
                start, end, data, tentative = self.clips.get(timeout=.2)
            except queue.Empty:
                if candidate and time.monotonic()-candidate[0] > self.opt.chunk+1:
                    candidate = None
                continue
            if self.stop.is_set():
                break
            self.recognizing.set()
            try:
                if tentative:
                    if self.clips.empty():
                        try:
                            draft = self.speech.transcribe(data,self.opt.source)
                            candidate = (end,data,draft)
                        except Exception:
                            # An early attempt is optional. Retry the confirmed
                            # audio through the ordinary worker and error path.
                            self.next_prepare=time.monotonic()+10
                            candidate=None
                    continue
                if candidate and abs(end-candidate[0])<.25 and np.array_equal(data,candidate[1]):
                    text,lang=candidate[2]
                else:
                    if candidate:
                        # A mid-sentence pause. The complete audio always wins.
                        self.next_prepare=time.monotonic()+self.opt.chunk
                    text,lang=self.speech.transcribe(data,self.opt.source)
                candidate=None
            finally:
                self.recognizing.clear()
            if not text or self.stop.is_set():
                continue
            # A new phrase can be recognised while the previous translation
            # finishes. Backpressure keeps the order without an unbounded queue.
            while not self.stop.is_set():
                try:
                    self.transcripts.put((start,end,text,lang),timeout=.1)
                    break
                except queue.Full:
                    pass

    def _translate_speech(self):
        while not self.stop.is_set():
            try:
                start,end,text,lang=self.transcripts.get(timeout=.2)
            except queue.Empty:
                continue
            if self.stop.is_set():
                break
            out = self.translator.translate([text], lang, self.opt.target)[0]
            if not self.stop.is_set():
                # A late translation is still useful in the transcript. Avoid
                # showing or reading it over a newer, already recognised phrase.
                if (not self.transcripts.empty() and self.latest_end>end and
                        time.monotonic()-end > max(2.5, self.opt.chunk)):
                    self.send("speech_history",(start,end,text,out))
                    continue
                self.send("spoken", (start, end, text, out))
                child = self.bridge
                if child and child.poll() is None:
                    try:
                        child.stdin.write((out.replace("\n", " ") + "\n").encode("utf-8"))
                        child.stdin.flush()
                    except (OSError,ValueError):
                        pass  # The audio worker handles a stopped speech process.

