"""Tesseract on Apple Silicon. Reuse the v1.1.0 layout and news banner rules."""
from pathlib import Path
import sys
import json
import re
from PIL import Image, ImageStat
from src import live_ocr as core

_ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
_DATA = core._DATA = _ROOT / "ocrpacks" / "tessdata"
core._PACKS = json.loads((_DATA.parent / "languages.json").read_text(encoding="utf8"))
PortableOCR = core.PortableOCR
bundled_languages = core.bundled_languages


def languages():
    return list(core._PACKS.items())


def _scale(lines, sx, sy):
    output = []
    for s, x, y, width, height in lines:
        left, top = round(x * sx), round(y * sy)
        right, bottom = round((x + width) * sx), round((y + height) * sy)
        if left < right and top < bottom:
            output.append((s, left, top, right - left, bottom - top))
    return output


_CJK = re.compile(r"[ぁ-ヿ㐀-鿿]")


def _rejoin_cjk(lines, rgb):
    """Repair false breaks where a Han stroke was mistaken for a panel edge.

    Sorting by y alone can reverse two halves with slightly different baselines.
    A real panel edge has distinct backgrounds on *both* neighboring patches.
    """
    joined = []
    for row in sorted(lines, key=lambda item: item[1]):
        text, x, y, width, height = row
        if _CJK.match(text):
            for i in range(len(joined)-1, -1, -1):
                prefix, a, b, w, h = joined[i]
                edge, size = a + w, min(h, height)
                top, bottom = max(b, y), min(b+h, y+height)
                if (not 0 <= x - edge <= .3 * size or bottom - top < .7 * size
                        or not _CJK.match(prefix[-1:])):
                    continue
                # Probe half a glyph on each side of the gap.
                span = max(1, min(size // 2, w, width))
                left = ImageStat.Stat(rgb.crop((edge-span, top, edge, bottom))).median
                right = ImageStat.Stat(rgb.crop((x, top, x+span, bottom))).median
                if sum(abs(lum - other) for lum, other in zip(left, right)) >= 85:
                    continue
                joined[i] = (prefix + text, a, min(b, y), x+width-a, max(b+h, y+height)-min(b, y))
                break
            else:
                joined.append(row)
        else:
            joined.append(row)
    return joined


class Recognizer:
    def __init__(self, language):
        self.engines = [PortableOCR(code) for code in (("en", "zh") if not language or language == "auto" else (language,))]

    def scan(self, rgb, data):
        pages = [engine.scan(rgb, data) for engine in self.engines]
        return pages[0] if len(pages) == 1 else core._merge(*pages)

    def read(self, image):
        w, h = image.size
        if min(w,h) <= 0:
            raise ValueError("画面区域为空，请重新框选。")
        source = rgb = image if image.mode == "RGB" else image.convert("RGB")
        factor = min(2., max(1., 1680/max(w,h)), 2560/max(w,h))
        if factor != 1:
            rgb = rgb.resize((max(1,round(w*factor)), max(1,round(h*factor))), Image.Resampling.BILINEAR)
        sx, sy = w / rgb.width, h / rgb.height
        data = rgb.convert("L").tobytes()
        lines = self.scan(rgb, data)
        for dx, dy, tile in core._missed_bands(data, rgb.size, lines):
            # A light news strap can resemble outlined white text. Preserve
            # the original glyphs first, then retry the contrast mask.
            y0 = max(0, dy - 14)
            y1 = min(rgb.height, dy + tile.height + 14)
            original = rgb.crop((dx, y0, dx + tile.width, y1))
            recovered = self.scan(original, original.convert("L").tobytes())
            if not recovered and factor > 1:
                # Interpolation can obscure Arabic joins. Retry only the dense
                # text band at source size, never a second pass over the screen.
                native = source.crop((round(dx*sx), round(y0*sy),
                                      round((dx+tile.width)*sx), round(y1*sy)))
                recovered = _scale(self.scan(native, native.convert("L").tobytes()), 1/sx, 1/sy)
            if recovered:
                dy = y0
            else:
                recovered = self.scan(tile, tile.convert("L").tobytes())
            for s, x, y, tw, th in recovered:
                line = (s, dx + x, dy + y, tw, th)
                if (sum(c.isalnum() for c in s) >= 4 and tw >= 2 * th
                        and not any(core._overlap(line, old) for old in lines)):
                    lines.append(line)
        if len(lines) > 1 and any(engine.code in ("zh", "zh-TW", "ja") for engine in self.engines):
            lines = _rejoin_cjk(lines, rgb)
        return sorted(_scale(lines, sx, sy), key=lambda line: (line[2], line[1]))


def recognize(image, language=None):
    return Recognizer(language).read(image)
