"""Offline OCR tests. All input is generated, never sampled from the desktop."""
from __future__ import annotations

import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_ocr as ocr
from fonts import font_path


def bulletin() -> Image.Image:
    """A synthetic frame with score cards, a headline, subtitles and a ticker."""
    im = Image.new("RGB", (1280, 720), "#344864")
    draw = ImageDraw.Draw(im)

    def text(x, y, size, s, fg="white", font="arialbd.ttf", **kw):
        family = font_path(font)
        draw.text((x, y), s, font=ImageFont.truetype(family, size), fill=fg, anchor="lt", **kw)

    draw.rectangle((16, 14, 252, 73), "#bf1235")
    text(34, 29, 34, "LIVE NEWS")
    draw.rectangle((952, 14, 1264, 73), "#fafafa")
    text(973, 32, 26, "London", "#0b162b")
    text(1156, 32, 26, "12:30", "#0b162b")
    draw.rectangle((885, 205, 1256, 366), "#12213a")
    text(906, 226, 24, "MARKET UPDATE")
    text(906, 278, 19, "Gold")
    text(1149, 278, 19, "12.5%", "#75ffda")
    text(906, 319, 19, "Copper")
    text(1149, 319, 19, "4.2%", "#ffab74")
    text(230, 472, 34, "Thank you for joining us today.", stroke_width=2, stroke_fill="black")
    draw.rectangle((0, 542, 1279, 618), "white")
    text(26, 558, 45, "Leaders meet in London", "#071331")
    draw.rectangle((0, 619, 1279, 666), "#a00022")
    text(26, 632, 24, "Talks begin as ministers gather for a conference")
    draw.rectangle((0, 667, 1279, 719), "#111520")
    draw.rectangle((0, 667, 203, 719), "#ed3841")
    text(19, 683, 22, "LATEST NEWS")
    text(219, 683, 22, "Markets opened higher this morning. The dollar remains steady.", font="arial.ttf")
    return im


class TestOCR(unittest.TestCase):
    def setUp(self):
        self.installed = [tag.lower() for tag, _ in ocr.languages()]

    def test_bulletin(self):
        if not any(tag.startswith("en") for tag in self.installed):
            self.skipTest("No English OCR installed")
        for width in (1280, 3840):
            image = bulletin().resize((width, width * 9 // 16))
            lines = ocr.recognize(image, "en")
            self.assertTrue(lines)
            for text, x, y, w, h in lines:
                self.assertTrue(text.strip())
                self.assertGreater(w * h, 0)
                self.assertTrue(0 <= x < x + w <= image.width)
                self.assertTrue(0 <= y < y + h <= image.height)
            for token, row in [("live", 29), ("london", 32), ("market", 226), ("joining", 472),
                               ("leaders", 558), ("ministers", 632), ("morning", 683)]:
                matches = [(s, y) for s, _, y, _, _ in lines if token in s.lower()]
                self.assertTrue(any(abs(1280 * y / width - row) < 17 for _, y in matches), lines)
            self.assertFalse(any("gold" in s.lower() and "%" in s for s, *_ in lines))
            self.assertFalse(any("london" in s.lower() and "12:30" in s for s, *_ in lines))

    def test_chinese(self):
        if not any(s.startswith(("zh-cn", "zh-hans")) for s in self.installed):
            self.skipTest("No Simplified Chinese OCR installed")
        image = Image.new("RGB", (640, 85), "#131722")
        font = ImageFont.truetype(font_path("msyh.ttc"), 42)
        ImageDraw.Draw(image).text((20, 10), "欢迎收看今天的新闻", font=font, fill="white")
        lines = ocr.recognize(image, "zh-CN")
        self.assertIn("今天的新闻", "".join(s for s, *_ in lines))

    def test_blank(self):
        self.assertEqual(ocr.recognize(Image.new("L", (720, 90), 20), None), [])

    def test_decimal_percent_sign_and_time(self):
        self.assertEqual(ocr._join(["UP", "1.80/0"]), "UP 1.8%")
        self.assertEqual(ocr._join(["4", "．", "2", "％"]), "4．2％")
        self.assertEqual(ocr._join(["12", ":", "30"]), "12:30")
        self.assertEqual(ocr._join(["2020/04/03", "10/0"]), "2020/04/03 10/0")

    def test_outlined_text_on_textured_background(self):
        import numpy as np
        if not any(tag.startswith("en") for tag in self.installed):
            self.skipTest("No English OCR installed")
        image = bulletin()
        noise = np.random.RandomState(0).normal(80, 60, (48, 128)).clip(0, 255).astype("uint8")
        background = Image.fromarray(noise).resize((1280, 455), Image.Resampling.BICUBIC)
        image.paste(background, (0, 80))
        font = ImageFont.truetype(font_path("arialbd.ttf"), 34)
        draw = ImageDraw.Draw(image)
        text = "Thank you for joining us today."
        style = dict(font=font, anchor="lt", stroke_width=2)
        draw.text((230, 472), text, fill="white", stroke_fill="black", **style)
        left, top, right, bottom = draw.textbbox((230, 472), text, **style)
        lines = ocr.recognize(image, "en-US")
        # Vision includes more padding than Windows OCR. Check the actual
        # rendered line and its centre, where the translated text is placed.
        match = [(x,y,w,h) for s,x,y,w,h in lines if "joining us today" in s]
        self.assertEqual(len(match), 1, lines)
        x,y,w,h = match[0]
        self.assertLess(abs(y+h/2 - (top+bottom)/2), 8)
        self.assertLess(abs(x+w/2 - (left+right)/2), 12)
        overlap = max(0, min(x+w, right)-max(x, left))*max(0, min(y+h, bottom)-max(y, top))
        self.assertGreater(overlap / (w*h + (right-left)*(bottom-top) - overlap), 0.6)

    def test_auto_mixed_bulletin(self):
        if (not any(s.startswith(("zh-cn", "zh-hans")) for s in self.installed)
                or not any(s.startswith("en") for s in self.installed)):
            self.skipTest("Both Chinese and English OCR required")
        image = bulletin()
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(font_path("msyh.ttc"), 44)
        draw.text((40, 120), "欢迎收看今天的新闻", font=font)
        draw.text((40, 200), "科技新闻 AI 2026", font=font)
        lines = ocr.recognize(image)
        self.assertTrue(any(s == "LIVE NEWS" for s, *_ in lines), lines)
        self.assertTrue(any("今天的新闻" in s for s, *_ in lines), lines)
        self.assertTrue(any("科技新闻" in s and "2026" in s for s, *_ in lines), lines)
        self.assertEqual(sum("2026" in s for s, *_ in lines), 1)

    def test_scrolling_news_and_column_changes(self):
        # Pass synthetic pixels through the actual capture loop on a worker thread.
        import mss

        if not any(s.startswith("en") for s in self.installed):
            self.skipTest("English OCR required")
        first = bulletin()
        second = first.copy()
        draw = ImageDraw.Draw(second)
        draw.rectangle((204, 667, 1279, 719), "#111520")
        font = ImageFont.truetype(font_path("arial.ttf"), 22)
        draw.text((212, 683), "The dollar remains steady. Rain is expected in Paris.", font=font, anchor="lt")
        frames = (first, first, second, Image.new("RGB", first.size, "black"))
        samples = [mss.ScreenShot.from_size(bytearray(frame.tobytes("raw", "BGRX")), *frame.size)
                   for frame in frames]
        stop, results = threading.Event(), []

        def receive(lines, start, end):
            results.append(lines)
            if not lines:
                stop.set()

        with patch.object(mss, "MSS") as mock, ThreadPoolExecutor(1) as pool:
            screen = mock.return_value.__enter__.return_value
            screen.monitors = [dict(left=-1920, top=0, width=3840, height=1080)]
            screen.grab.side_effect = samples
            pool.submit(ocr.capture, stop, (-1710, 120, 1280, 720), "en-US", receive,
                        lambda s: None, 0.1).result(timeout=15)
            screen.grab.assert_called_with((-1710, 120, -430, 840))
        self.assertEqual(len(results), 3, results)
        self.assertEqual(results[-1], [])
        for frame, word in zip(results, ("Markets", "Paris")):
            self.assertTrue(any("LATEST NEWS" in s and x + w < 204 for s, x, y, w, h in frame), frame)
            self.assertTrue(any(word in s and x >= 204 for s, x, *_ in frame), frame)
            self.assertTrue(any("London" in s and x < 1100 and y < 50 for s, x, y, *_ in frame), frame)
            self.assertTrue(any("12:30" in s and x > 1100 and y < 50 for s, x, y, *_ in frame), frame)

    def test_capture_reports_empty_frame_and_stops(self):
        stop = threading.Event()
        results = []

        def callback(lines, start, end):
            self.assertLessEqual(start, end)
            results.append(lines)
            stop.set()

        blank = Image.new("RGB", (640, 360), "black")
        with patch.object(ocr, "_screen") as mock:
            mock.return_value.__enter__.return_value = lambda: blank
            ocr.capture(stop, (-640, 25, 640, 360), None, callback, lambda s: None)
        self.assertEqual([[]], results)


if __name__ == "__main__":
    unittest.main()
