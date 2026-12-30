"""Offline inference checks. Optionally pass a mono 16-bit WAV in NEWS_TEST_WAV."""

import os
from pathlib import Path
import sys
from time import perf_counter
import unittest
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from engines import LANGUAGES, Speech, Translator, _guess_language, _model_dir


class LanguageTests(unittest.TestCase):
    def test_auto_ocr(self):
        for code, sample in [
            ("zh", "伦敦直播"), ("en", "MARKET UPDATE"), ("ko", "뉴스"),
            ("ja", "東京のニュース"), ("fr", "Les nouvelles du jour"),
            ("es", "Últimas noticias del mundo"), ("ru", "Новости"),
        ]:
            self.assertEqual(_guess_language(sample), code)

    def test_presets(self):
        self.assertTrue({"zh", "zh-TW", "en", "ko", "fr", "de", "es", "ja"} <= LANGUAGES.keys())
        with self.assertRaises(ValueError):
            Speech("unknown")


class TranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            _model_dir("nllb")
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))
        cls.model = Translator()

    def test_identity(self):
        self.assertEqual(self.model.translate([], "auto", "zh"), [])
        keep = ["18:47", "-3.14%", "", "$12,400", "??", "32°C", "GMT 10:35"]
        self.assertEqual(self.model.translate(keep, "en", "zh"), keep)
        self.assertEqual(self.model.translate(["  World   news "], "en", "en"), ["World news"])

    def test_news_labels(self):
        lines = ["Live", "Breaking News", "GOLD +1.24%", "weather", "BBC NEWS"]
        expected = ["直播", "突发新闻", "黄金 +1.24%", "天气", "BBC 新闻"]
        self.assertEqual(self.model.translate(lines, "en", "zh"), expected)
        self.assertEqual(self.model.translate(["WEATHER"], "en", "zh-TW"), ["天氣"])

    def test_english_news_frame(self):
        lines = ["WORLD NEWS", "LIVE", "London", "Energy prices are rising.",
                 "More rain is expected tomorrow.", "18:32", "London"]
        then = perf_counter()
        result = self.model.translate(lines, "en", "zh")
        print(f"\nOCR batch {perf_counter()-then:.3f}s", result)
        self.assertEqual(len(result), len(lines))
        self.assertEqual(result[2], result[-1])
        self.assertEqual(result[5], "18:32")
        self.assertIn("伦敦", result[2])
        self.assertRegex(result[3], "[一-鿿]")
        self.assertNotIn("⁇", result[3])
        self.assertRegex(result[4], "[一-鿿]")
        self.assertEqual(result, self.model.translate(lines, "en", "zh"))

    def test_reverse_and_mixed_scripts(self):
        result = self.model.translate(["今天是星期五。", "Sports", "こんにちは。"], "auto", "en")
        self.assertEqual("Sports", result[1])
        self.assertRegex(result[0], "[a-zA-Z]")
        self.assertRegex(result[2], "[a-zA-Z]")


class SpeechTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            _model_dir("base")
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))
        cls.speech = Speech("base")

    def test_no_audio(self):
        self.assertEqual(("", "auto"), self.speech.transcribe(np.zeros(16000)))
        self.assertEqual(("", "en"), self.speech.transcribe(np.zeros(0), "en"))

    @unittest.skipUnless(os.getenv("NEWS_TEST_WAV"), "optional English WAV fixture")
    def test_spoken(self):
        import soxr

        with wave.open(os.environ["NEWS_TEST_WAV"], "rb") as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth()), (1, 2))
            raw = audio.readframes(audio.getnframes())
            mono = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
            sample = soxr.resample(mono, audio.getframerate(), 16000)
        then = perf_counter()
        transcript, code = self.speech.transcribe(sample, "auto")
        print(f"\nASR {len(sample)/16000:.2f}s in {perf_counter()-then:.3f}s", transcript)
        self.assertEqual(code, "en")
        self.assertRegex(transcript, "[A-Za-z]")
        translator = Translator()
        then = perf_counter()
        translated = translator.translate([transcript], code, "zh")
        print(f"Speech translation {perf_counter()-then:.3f}s", translated)
        self.assertRegex(translated[0], "[一-鿿]")


if __name__ == "__main__":
    unittest.main(verbosity=2)
