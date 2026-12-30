"""Offline frozen-build verification. Uses generated text and synthetic speech."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import traceback

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["HF_HUB_OFFLINE"] = "1"


def verify(log):
    from PySide6.QtWidgets import QApplication, QLabel
    from PySide6.QtGui import QPixmap
    from PySide6.QtCore import qVersion
    app = QApplication([])
    widget = QLabel("Offline test")
    image = QPixmap(widget.sizeHint())
    widget.render(image)
    app.processEvents()
    assert not image.isNull()
    log("Qt", qVersion())

    import live_audio
    import live_ocr
    import engines
    import mss
    from PIL import Image, ImageDraw, ImageFont
    import numpy as np
    import soxr

    log("Playback endpoints", len(live_audio.devices()))
    assert len(soxr.resample(np.zeros(48000, np.float32), 48000, 16000)) == 16000
    with mss.MSS() as screen:
        log("Displays", len(screen.monitors) - 1)
    log("OCR languages", live_ocr.languages())
    slide = Image.new("RGB", (960, 120), "black")
    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts" / "arial.ttf"), 48)
    ImageDraw.Draw(slide).text((24, 24), "Welcome to the world news", "white", font)
    recognized = " ".join(line[0] for line in live_ocr.recognize(slide))
    log("OCR", recognized)
    assert "news" in recognized.lower()

    import av
    import onnxruntime
    import wave
    from faster_whisper.vad import get_speech_timestamps
    log("AV", av.__version__, "ONNX", onnxruntime.__version__)
    voice = Path(sys._MEIPASS) / "VoiceBridge.exe"
    sample = Path(sys.executable).with_name("synthetic.wav")
    subprocess.run([str(voice), "en", "--sample", str(sample)],
                   check=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW,
                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with wave.open(str(sample)) as wav:
        assert wav.getnchannels() == 1 and wav.getsampwidth() == 2
        raw = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").astype(np.float32)
        pcm = soxr.resample(raw / 32768., wav.getframerate(), 16000)
    log("Speech activity", get_speech_timestamps(pcm))
    speech = engines.Speech("base")
    text, lang = speech.transcribe(pcm, "en")
    log("Speech", lang, text)
    assert text and lang == "en"
    translator = engines.Translator()
    result = translator.translate([text, recognized], "en", "zh")
    log("Translation", result)
    assert len(result) == 2 and all(any("\u4e00" <= c <= "\u9fff" for c in s) for s in result)
    log("PASS")


if __name__ == "__main__":
    with Path(sys.executable).with_name("pack_check.log").open("w", encoding="utf-8") as report:
        try:
            verify(lambda *items: print(*items, file=report, flush=True))
        except BaseException:
            traceback.print_exc(file=report)
            sys.exit(1)
