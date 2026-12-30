"""Synthetic TV pictures. Each OCR box follows the actual rendered glyphs.

news_scene() requires neither Qt nor a display and can feed live_ocr.recognize.
The tests supply exact strings to isolate layout filtering from OCR errors.
"""
from pathlib import Path
import unittest

from PIL import Image, ImageDraw, ImageFont


def news_scene(width=1280, *, corner="left", lower="headline", controls=False, bars=True,
               boxed_location=True):
    """Return (RGB picture, all OCR lines, expected news lines) at 16:9."""
    image = Image.new("RGB", (width, round(width * 9 / 16)), "#91b3c4")
    draw = ImageDraw.Draw(image)
    lines, expected = [], []

    def px(n):
        return round(n * width / 1280)

    def box(x, y, w, h, color):
        draw.rectangle((px(x), px(y), px(x+w)-1, px(y+h)-1), fill=color)

    def text(x, y, value, size, color="white", *, news=False, bold=True):
        face = "Arial Bold.ttf" if bold else "Arial.ttf"
        font = ImageFont.truetype(str(Path("/System/Library/Fonts/Supplemental") / face), px(size))
        mask = font.getmask(value)
        left, top, right, bottom = mask.getbbox()
        draw.text((px(x)-left, px(y)-top), value, font=font, fill=color, anchor="lt")
        row = (value, px(x), px(y), right-left, bottom-top)
        lines.append(row)
        if news:
            expected.append(row)

    # Street behind an interviewee. Keep both a sign with a solid background
    # and a shirt without a backing strip to disambiguate scene text.
    for i in range(9):
        x, y = i * 148 - 18, 90 + (i * 83) % 160
        box(x, y, 142, 640, ("#536475", "#637689", "#857f75")[i % 3])
        for col in range(4):
            for level in range(8):
                box(x+11+col*32, y+12+level*42, 22, 31, "#394e60")
    box(0, 437, 1280, 283, "#666463")
    if lower in ("interview", "presenter"):
        # Remote feeds sometimes put narrow name strips halfway up the picture.
        speakers = ([(320, "Nadia Malik"), (960, "Ross Baker")] if lower == "interview"
                    else [(640, "Sam Martin")])
        if len(speakers) == 2:
            box(637, 0, 6, 520, "#eeeef1")
        for center, name in speakers:
            draw.ellipse(tuple(map(px, (center-82, 104, center+82, 274))), fill="#b78466")
            draw.ellipse(tuple(map(px, (center-230, 263, center+230, 734))), fill="#233756")
            if bars:
                box(center-198, 294, 396, 58, "#f5f6f7")
                text(center-170, 309, name, 36, "#191f2a", news=True)
    else:
        box(180, 243, 261, 80, "#18554a")
        text(198, 269, "OPEN DAILY", 36)
        draw.ellipse(tuple(map(px, (559, 107, 748, 320))), fill="#b78466")
        draw.ellipse(tuple(map(px, (422, 308, 877, 785))), fill="#233756")
        text(587, 370, "STAFF", 39)
        text(1054, 352, "xq", 14)

    if bars:
        # Both corners occur in international news feeds.
        x = {"left": 28, "right": 934}[corner]
        box(x, 26, 111, 54, "#bd1120")
        text(x+18, 42, "LIVE", 32, news=True)
        if boxed_location:
            box(x+111, 26, 202, 54, "#f6f7fc")
        text(x+129, 42, "London", 32, "#171d26", news=True)

        # Bottom captions share a baseline across two separate graphic styles.
        if lower in ("headline", "interview", "presenter"):
            title, detail = "Rail services resume", "Trains return after overnight repairs"
        elif lower == "identity":
            title, detail = "Nadia Malik", "Transport correspondent"
        else:
            raise ValueError(lower)
        bottom = 650 if controls else 720
        box(0, bottom-200, 1280, 78, "#fbfbfc")
        text(32, bottom-183, title, 52, "#192026", news=True)
        box(0, bottom-122, 1280, 62, "#9d1024")
        text(32, bottom-105, detail, 34, news=True)
        box(0, bottom-60, 195, 60, "#ca0c16")
        text(26, bottom-42, "LATEST", 30, news=True)
        box(195, bottom-60, 1085, 60, "#19212f")
        text(219, bottom-42, "More trains expected this afternoon", 29, news=True, bold=False)
        text(1160, bottom-42, "14:32", 29)

    if controls:
        box(0, 650, 1280, 70, "#171a1d")
        box(12, 653, 1256, 4, "#a5acb3")
        box(12, 653, 445, 4, "#ee4242")
        buttons = [(24, "Pause"), (138, "0:20 / 2:15"), (852, "CC"), (929, "Settings")]
        # At small player sizes OCR sometimes separates one button into two words.
        buttons += [(1090, "Full"), (1144, "screen")] if controls == "split" else [(1090, "Full screen")]
        for x, value in buttons:
            text(x, 676, value, 24)
        if not bars:
            box(0, 0, 1280, 65, "#f9fafc")
            for x, value in [(19, "Home"), (187, "www.example.com"), (880, "Search"),
                             (1135, "Sign in")]:
                text(x, 21, value, 24, "#253345")

    lines.sort(key=lambda row: (row[2], row[1]))
    expected.sort(key=lambda row: (row[2], row[1]))
    return image, lines, expected


class NewsFilterTests(unittest.TestCase):
    def setUp(self):
        from news_filter import NewsFilter
        self.filter = NewsFilter()

    def test_locations_headlines_names_descriptions_and_ticker(self):
        for width in (640, 1280, 1920):
            for corner, lower in (("left", "headline"), ("right", "identity")):
                with self.subTest(width=width, corner=corner, lower=lower):
                    image, lines, expected = news_scene(width, corner=corner, lower=lower)
                    self.assertCountEqual(self.filter.select(image, lines), expected)

    def test_player_controls_are_not_news_even_below_a_real_ticker(self):
        for controls in (True, "split"):
            with self.subTest(controls=controls):
                image, lines, expected = news_scene(controls=controls)
                self.assertCountEqual(self.filter.select(image, lines), expected)

    def test_location_next_to_live_badge_without_its_own_background(self):
        image, lines, expected = news_scene(boxed_location=False)
        self.assertCountEqual(self.filter.select(image, lines), expected)

    def test_centered_and_split_screen_name_graphics(self):
        for lower in ("interview", "presenter"):
            with self.subTest(lower=lower):
                image, lines, expected = news_scene(lower=lower)
                self.assertCountEqual(self.filter.select(image, lines), expected)

    def test_no_news_bars(self):
        image, lines, _ = news_scene(controls=True, bars=False)
        self.assertEqual(self.filter.select(image, lines), [])

    def test_manual_title_can_reinstate_only_the_selected_scene_word(self):
        image, lines, expected = news_scene()
        shirt = next(row for row in lines if row[0] == "STAFF")
        _, x, y, w, h = shirt
        area = (x/image.width, y/image.height, w/image.width, h/image.height)
        self.assertCountEqual(self.filter.select(image, lines, title_area=area), [*expected, shirt])
        self.assertCountEqual(self.filter.select(image, lines), expected)

    def test_no_ocr_text(self):
        image, _, _ = news_scene()
        self.assertEqual(self.filter.select(image, []), [])


if __name__ == "__main__":
    unittest.main()
