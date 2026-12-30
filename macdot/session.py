"""Mac input adapter. Keep the original speculative ASR and translation queues."""
import queue
import threading
import time
import capture
from engines import Translator, Speech
from src.session import Session as Pipeline, Options, Label, translate_frame, offer
from live_audio import Phrases
from live_ocr import Recognizer
from news_filter import NewsFilter, in_title_area


class BroadcastRows:
    """Delay isolated in-picture labels until the next matching OCR frame.

    Headlines, corner bugs and scrolling straps must not wait for a second
    reading. Never keep a row on screen once that region has gone away.
    """
    def __init__(self):
        self.filter = NewsFilter()
        self.previous = []
        self.pending = False

    def read(self,image,lines,area):
        selected = self.filter.select(image,lines,area)
        # Explicitly selected titles are already intentional. Users may change
        # them while a static frame is showing.
        result, centers = [], []
        self.pending = False
        for line in selected:
            raw,x,y,w,h = line
            cy = (y+h/2)/image.height
            if .24 < cy < .57 and not in_title_area(line,area,*image.size):
                key = "".join(raw.casefold().split())
                centers.append((key,x,y))
                if not any(key == prior and abs(x-a) <= max(6,h*.4)
                           and abs(y-b) <= max(4,h*.25) for prior,a,b in self.previous):
                    self.pending = True
                    continue
            result.append(line)
        self.previous = centers
        return result


class Session(Pipeline):
    def __init__(self, opt, send, source=None, *, news_only=True, title_area=None):
        super().__init__(opt, send)
        self.source = source if source is not None else capture.Capture()
        self.images = queue.Queue(1)
        self.buffers = queue.Queue(50)
        self.lifecycle = threading.Lock()
        self.news_only = news_only
        self.title_area = title_area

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
        selector = BroadcastRows() if self.news_only else None
        previous = None
        last_area = None
        revisit = 0.
        while not self.stop.is_set():
            try:
                started, image = self.images.get(timeout=.15)
            except queue.Empty:
                # ScreenCaptureKit need not resend a static image. Honour an
                # updated title rectangle without capturing anything else.
                if not selector or previous is None:
                    continue
                if self.title_area == last_area and (not selector.pending or time.monotonic()<revisit):
                    continue
                started, image = time.monotonic(), previous
            if image != previous:
                raw = engine.read(image)
                previous = image
            elif not selector or (not selector.pending and self.title_area == last_area):
                continue
            last_area = self.title_area
            lines = selector.read(image,raw,last_area) if selector else raw
            revisit = time.monotonic()+max(.45,self.opt.speed)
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
