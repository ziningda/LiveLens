"""Local speech only. Render PCM before playback, so our process owns the output."""
from __future__ import annotations
import ctypes as C
import io
import threading
import wave

_lock = threading.Lock()
_engine = None
# Language codes used by eSpeak NG differ for Mandarin and some locales.
_ES = {"zh": "cmn", "zh-TW": "cmn", "en": "en-us", "pt": "pt-br"}


def render_local(text, lang):
    """Synchronous, offline eSpeak. No filenames or shell arguments."""
    global _engine
    from espeakng_loader import get_data_path, get_library_path
    with _lock:
        if _engine is None:
            from pathlib import Path
            lib = C.CDLL(get_library_path())
            rate = lib.espeak_Initialize(2, 0, str(Path(get_data_path()).parent).encode(), 0x8000)
            if rate <= 0:
                raise RuntimeError("无法加载内置离线语音")
            _engine = lib, rate
        lib, rate = _engine
        if lib.espeak_SetVoiceByName(_ES.get(lang, lang).encode()) != 0:
            raise RuntimeError("本机没有该语言的朗读语音")
        blocks = []

        @C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_int, C.c_void_p)
        def collect(data, count, events):
            if data and count:
                blocks.append(C.string_at(data, 2 * count))
            return 0

        lib.espeak_SetSynthCallback(collect)
        try:
            utf8 = text[:1000].encode("utf8")
            if lib.espeak_Synth(utf8, C.c_size_t(len(utf8)+1), 0, 1, 0, 1, None, None) or not blocks:
                raise RuntimeError("朗读合成失败")
        finally:
            lib.espeak_SetSynthCallback(None)
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setparams((1, 2, rate, 0, "NONE", ""))
            wav.writeframes(b"".join(blocks))
        return out.getvalue()


class Reader:
    """Render locally then play through the captured app's excluded audio session.

    System synthesizers may delegate playback to a separate service. Keep every
    voice inside this process so the capture filter can exclude all of them.
    """
    def __init__(self):
        self.player = None

    def stop(self):
        if self.player is not None:
            self.player.stop()
            self.player = None

    def speak(self, text, lang):
        self.stop()
        from AVFoundation import AVAudioPlayer
        from Foundation import NSData
        wav = render_local(text, lang)
        data = NSData.dataWithBytes_length_(wav, len(wav))
        player, error = AVAudioPlayer.alloc().initWithData_error_(data, None)
        if not player or not player.play():
            raise RuntimeError("朗读不可用，请检查系统输出设备。")
        self.player = player
