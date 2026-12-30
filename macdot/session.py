"""Mac input adapter. Keep the original speculative ASR and translation queues."""
import queue
import threading
import time
import capture
from engines import Translator, Speech
from src.session import Session as Pipeline, Options, Label, translate_frame, offer
from live_audio import Phrases
from live_ocr import Recognizer


class Session(Pipeline):
    def __init__(self, opt, send, source=None):
        super().__init__(opt, send)
        self.source = source if source is not None else capture.Capture()
        self.images = queue.Queue(1)
        self.buffers = queue.Queue(50)
        self.lifecycle = threading.Lock()

    def close(self):
        self.stop.set()
        with self.lifecycle:
            self.source.stop()
        # Never retain queued audio or images for a subsequent session.
        for q in (self.images, self.buffers, self.frames, self.clips, self.transcripts):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break

    def _error(self, text):
        if not self.stop.is_set():
            self.stop.set()
            self.send("error", text)

    def _load(self):
        self.send("status", "正在加载本地模型…")
        self.translator = Translator()
        if self.stop.is_set():
            return
        if self.opt.audio:
            self.speech = Speech(self.opt.model)
        with self.lifecycle:
            if self.stop.is_set():
                return
            if self.opt.screen:
                self._launch(self._frames)
                self._launch(self._screen)
            if self.opt.audio:
                self._launch(self._translate_speech)
                self._launch(self._phrases)
                self._launch(self._audio)
            self.source.start(0, self.opt.rect, self.opt.screen, self.opt.audio,
                              self._image_in, self._audio_in, self._error, self.opt.speed)
        if not self.stop.is_set():
            self.send("ready", None)

    def _image_in(self, image):
        if not self.stop.is_set() and self.opt.screen:
            offer(self.images, (time.monotonic(), image))

    def _audio_in(self, samples):
        if not self.stop.is_set() and self.opt.audio:
            offer(self.buffers, (time.monotonic(), samples))

    def _screen(self):
        engine = Recognizer(self.opt.source)
        previous = None
        while not self.stop.is_set():
            try:
                started, image = self.images.get(timeout=.15)
            except queue.Empty:
                continue
            if image == previous:
                continue
            previous = image
            lines = engine.read(image)
            if not self.stop.is_set():
                offer(self.frames, (started, lines))

    def _audio(self):
        phrases = Phrases(16000, self._on_phrase, self.opt.chunk, self._prepare_pause)
        last = level_at = 0.
        while not self.stop.is_set():
            try:
                when, samples = self.buffers.get(timeout=.06)
            except queue.Empty:
                if last and time.monotonic()-last >= .38:
                    phrases.finish()
                    self.send("level", 0.)
                    last = 0.
                elif last and time.monotonic()-last >= .18:
                    phrases.prepare_pause()
                continue
            if last and when-last > .38:
                phrases.finish()
            level = phrases.feed(samples, when)
            if when-level_at >= .06:
                self.send("level", level)
                level_at = when
            last = when
