"""Local Windows OCR. All rectangles are in physical pixels, relative to the captured area."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import re
from types import SimpleNamespace
import threading
import time
from contextlib import contextmanager
from statistics import median
from typing import Callable

from PIL import Image

Line = tuple[str, int, int, int, int]
Rect = tuple[int, int, int, int]
_HOME = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
         else Path(__file__).resolve().parents[1])
_DATA = _HOME / "ocrpacks" / "tessdata"
try:
    _PACKS = json.loads((_DATA.parent / "languages.json").read_text("utf-8"))
except (OSError, ValueError):
    _PACKS = {}


def _code(tag):
    tag = tag.lower().replace("_", "-")
    if tag.startswith(("zh-tw", "zh-hant", "zh-hk", "zh-mo")):
        return "zh-TW"
    return tag.split("-")[0]


def bundled_languages():
    return [key for key, name in _PACKS.items()
            if (_DATA / (name + ".traineddata")).is_file()]


class PortableOCR:
    """Keep one engine per capture thread. Never serialize a video frame to disk."""
    def __init__(self, code):
        import tesserocr as tess
        from engines import LANGUAGES
        self.code = code
        self.recognizer_language = SimpleNamespace(display_name=LANGUAGES[code] + "（内置）")
        model = _PACKS[code]
        path = str(_DATA.resolve()) + os.sep
        # The Windows build of Tesseract opens non-ASCII paths using the ANSI code page.
        paths = [path]
        if os.name == "nt" and not path.isascii():
            import ctypes
            short = ctypes.create_unicode_buffer(32768)
            n = ctypes.windll.kernel32.GetShortPathNameW(path, short, len(short))
            if 0 < n < len(short) and short.value.isascii():
                paths.insert(0,short.value)
            try:
                paths.append(path.encode("mbcs", errors="strict"))
            except UnicodeEncodeError:
                pass
        for candidate in paths:
            try:
                self.api = tess.PyTessBaseAPI(path=candidate, lang=model, oem=tess.OEM.LSTM_ONLY,
                                             psm=tess.PSM.AUTO if code=="fa" else tess.PSM.SPARSE_TEXT)
                break
            except RuntimeError:
                continue
        else:
            raise RuntimeError(f"无法打开{LANGUAGES[code]}识别包 {model}.traineddata。请检查文件是否完整，或将程序移到英文路径。")

    def scan(self, rgb, gray):
        from tesserocr import PSM
        self.api.SetPageSegMode(PSM.SINGLE_BLOCK if rgb.width>=4*rgb.height and self.code in
                                 ("ko","zh","zh-TW","ja","fa") else
                                 (PSM.AUTO if self.code=="fa" else PSM.SPARSE_TEXT))
        self.api.SetImageBytes(gray, rgb.width, rgb.height, 1, rgb.width)
        self.api.SetSourceResolution(150)
        rows = {}
        for line in self.api.GetTSVText(0).splitlines():
            parts = line.split("\t",11)
            if len(parts) != 12 or parts[0] != "5":
                continue
            word = parts[11].strip(" \u200e\u200f")
            if not word:
                continue
            x,y,w,h = map(int,parts[6:10])
            rect = SimpleNamespace(x=x,y=y,width=w,height=h)
            rows.setdefault(tuple(parts[1:5]),[]).append(SimpleNamespace(text=word,bounding_rect=rect))
        page = SimpleNamespace(lines=[SimpleNamespace(words=words) for words in rows.values()])
        return _layout(page, rgb)


@contextmanager
def _apartment():
    """One WinRT apartment per capture worker. Respect an existing Qt STA."""
    if sys.platform == "darwin":
        yield
        return
    import winrt.runtime as runtime
    try:
        runtime.init_apartment(runtime.ApartmentType.MULTI_THREADED)
    except OSError as exc:
        if (exc.winerror or 0) & 0xFFFFFFFF != 0x80010106:  # RPC_E_CHANGED_MODE
            raise
        yield
    else:
        try:
            yield
        finally:
            runtime.uninit_apartment()


def languages() -> list[tuple[str, str]]:
    """Installed OCR packs only. No network or Windows settings changes."""
    if sys.platform == "darwin":
        import mac_ocr
        return mac_ocr.available_languages()
    with _apartment():
        from winrt.windows.media.ocr import OcrEngine
        return [(lang.language_tag, lang.display_name)
                for lang in OcrEngine.available_recognizer_languages]


def _native_engines(language: str | None):
    if sys.platform == "darwin":
        import mac_ocr
        return mac_ocr.native_engines(language)
    from winrt.windows.media.ocr import OcrEngine
    installed = list(OcrEngine.available_recognizer_languages)
    if not installed:
        return []
    if language:
        name = language.replace("_", "-").lower()
        lang = next((p for p in installed if p.language_tag.lower() == name), None)
        if lang is None:
            lang = next((p for p in installed if _code(p.language_tag) == _code(name)), None)
        if lang is None:
            return []
        selected = [lang]
    else:
        # An English engine avoids CJK models mistaking Latin logos for Han characters.
        english = next((p for p in installed if p.language_tag.lower().startswith("en")), None)
        asian = next((p for p in installed if p.language_tag.lower().startswith(("zh", "ja", "ko"))), None)
        selected = [p for p in (english, asian) if p is not None] or [installed[0]]
    engines = [OcrEngine.try_create_from_language(p) for p in selected]
    return [engine for engine in engines if engine is not None]


def _engines(language: str | None):
    try:
        native = _native_engines(language)
    except (OSError, RuntimeError, ImportError):
        native = []
    if language and native:
        return native
    packs = bundled_languages()
    if not language:
        # Keep auto mode bounded. Do not run all 30 language models on every frame.
        if len(native) >= 2:
            return native
        present = {_code(e.recognizer_language.language_tag): e for e in native}
        opts = [present.get(k) or PortableOCR(k) for k in ("en","zh")
                if k in present or k in packs]
        if opts or native:
            return opts or native
    elif _code(language) in packs:
        return [PortableOCR(_code(language))]
    raise RuntimeError("没有找到对应的画面识别包。请完整解压或重新安装含 ocrpacks 文件夹的映译。")


_ASIAN = r"\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff01-\uff5e\u3000-\u303f"


def _join(parts: list[str]) -> str:
    text = " ".join(parts)
    text = re.sub(r"(?<=[\u0e00-\u0e7f]) +(?=[\u0e00-\u0e7f])", "", text)
    text = re.sub(rf"(?<=[{_ASIAN}]) +(?=[{_ASIAN}])", "", text)
    text = re.sub(r" +([.,!?%:;，。！？；：、）．％])", r"\1", text)
    text = re.sub(r"([（($£€¥]) +", r"\1", text)
    text = re.sub(r"(?<=\d[.,:．，：]) +(?=\d)", "", text)
    # OCR sometimes splits the two rings of '%' into 0/0 in decimal quotes.
    # Restrict this to decimals so dates, ratios and scores pass through intact.
    text = re.sub(r"(?<![\d./])(\d+[.,]\d+) *0 */ *0(?!\w|[/.,]\d)", r"\1%", text)
    return text.strip()


def _color_break(image: Image.Image, left: int, right: int, top: int, bottom: int) -> bool:
    """Separate differently colored adjacent panels, even across small spaces."""
    if right - left < 5 or bottom - top < 7:
        return False
    yspan = range(top, bottom, max(1, (bottom - top) // 10))
    pixels = image.load()
    a = [pixels[left + 1, y] for y in yspan]
    b = [pixels[right - 2, y] for y in yspan]
    return sum(max(abs(x - y) for x, y in zip(p, q)) >= 85 for p, q in zip(a, b)) >= 0.8 * len(a)


def _layout(raw, image: Image.Image) -> list[Line]:
    """Split a Windows OCR line at column breaks and compute its bounds."""
    width, height = image.size
    output: list[Line] = []
    for row in raw.lines:
        words = []
        for item in row.words:
            r = item.bounding_rect
            x, y = max(0, round(r.x)), max(0, round(r.y))
            x2, y2 = min(width, round(r.x + r.width)), min(height, round(r.y + r.height))
            if item.text.strip() and x < x2 and y < y2:
                words.append((item.text.strip(), x, y, x2, y2))
        if not words:
            continue
        groups = [[words[0]]]
        typical = median(w[4] - w[2] for w in words)
        for item in words[1:]:
            last = groups[-1][-1]
            left, right = (last, item) if last[1] <= item[1] else (item, last)
            gap = right[1] - left[3]
            if gap > max(6, 1.05 * typical) or _color_break(
                image, left[3], right[1], max(last[2], item[2]), min(last[4], item[4])
            ):
                groups.append([])
            groups[-1].append(item)
        for group in groups:
            tokens = []
            for i, word in enumerate(group):
                if (i and re.search("[가-힣]$",tokens[-1]) and re.match("[가-힣]",word[0])
                        and 0 <= word[1]-group[i-1][3] < typical*.42):
                    tokens[-1] += word[0]
                else:
                    tokens.append(word[0])
            text = _join(tokens)
            if not text:
                continue
            x, y = min(w[1] for w in group), min(w[2] for w in group)
            x2, y2 = max(w[3] for w in group), max(w[4] for w in group)
            if x < x2 and y < y2:
                output.append((text, x, y, x2 - x, y2 - y))
    return sorted(output, key=lambda line: (line[2], line[1]))


def _overlap(a: Line, b: Line) -> bool:
    """A partial Latin result can sit entirely inside a longer CJK line."""
    _, x, y, w, h = a
    _, bx, by, bw, bh = b
    iw = min(x + w, bx + bw) - max(x, bx)
    ih = min(y + h, by + bh) - max(y, by)
    return iw > 0.5 * min(w, bw) and ih > 0.55 * min(h, bh)


def _merge(english: list[Line], asian: list[Line]) -> list[Line]:
    primary = []
    for line in asian:
        n = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]", line[0]))
        if n >= 2 or (n and not re.search("[a-zA-Z]", line[0])):
            primary.append(line)
        elif not any(_overlap(line, other) for other in english):
            primary.append(line)
    kept = [line for line in english if not any(_overlap(line, other) for other in primary)]
    return sorted(kept + primary, key=lambda line: (line[2], line[1]))


def _missed_bands(gray: bytes, size: tuple[int, int], lines: list[Line]):
    """Find dense strips of outlined white letters not covered by the first pass."""
    import numpy as np

    w, h = size
    pixels = np.frombuffer(gray, np.uint8).reshape(h, w)
    # Sample left-to-right high-contrast strokes. Ignore already recognized areas.
    edges = (pixels[:, 3:] >= 195) & (pixels[:, :-3] <= 70)
    for _, x, y, width, height in lines:
        edges[max(0, y - 5):y + height + 5, max(0, x - 8):x + width + 7] = False
    rows = np.flatnonzero(edges.sum(axis=1) >= 12)
    groups = np.split(rows, np.flatnonzero(np.diff(rows) > 4) + 1)
    candidates = []
    for group in groups:
        if len(group) < 7 or group[-1] - group[0] > 96:
            continue
        top, bottom = int(group[0]), int(group[-1])
        columns = np.flatnonzero(edges[top:bottom + 1].sum(axis=0) >= 2)
        if len(columns) >= 20 and columns[-1] - columns[0] > 3 * (bottom - top):
            candidates.append((len(columns), top, bottom, int(columns[0]), int(columns[-1])))
    # Cap work even on highly textured video. Only keep bright letter interiors
    # near dark outlines. This removes most of the background on moving footage.
    for _, top, bottom, left, right in sorted(candidates, reverse=True)[:2]:
        x, y = max(0, left - 24), max(0, top - 12)
        tile = pixels[y:bottom + 12, x:right + 48]
        dark = tile < 75
        close = np.zeros_like(dark)
        for offset in range(1, max(3, min(8, int((bottom - top) * 0.13))) + 1):
            close[:, :-offset] |= dark[:, offset:]
            close[:, offset:] |= dark[:, :-offset]
            close[:-offset, :] |= dark[offset:, :]
            close[offset:, :] |= dark[:-offset, :]
        mask = (tile > 195) & close
        if 0.025 < mask.mean() < 0.36:
            yield x, y, Image.fromarray(mask.astype("uint8") * 255).convert("RGB")


async def _scan(rgb: Image.Image, data: bytes, engines) -> list[Line]:
    if sys.platform == "darwin":
        pages = [
            engine.scan(rgb, data) if isinstance(engine, PortableOCR) else engine.scan(rgb)
            for engine in engines
        ]
        return pages[0] if len(pages) == 1 else _merge(*pages)
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import Buffer

    if any(isinstance(e, PortableOCR) for e in engines):
        pages = [e.scan(rgb,data) if isinstance(e, PortableOCR) else await _scan(rgb,data,[e])
                 for e in engines]
        return pages[0] if len(pages)==1 else _merge(*pages)
    buf = Buffer(len(data))
    buf.length = len(data)
    memoryview(buf)[:] = data
    bitmap = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.GRAY8, rgb.width, rgb.height)
    try:
        # Start both native operations first. A single immutable bitmap feeds both.
        operations = [engine.recognize_async(bitmap) for engine in engines]
        pages = [_layout(await operation, rgb) for operation in operations]
        return pages[0] if len(pages) == 1 else _merge(*pages)
    finally:
        bitmap.close()


async def _read(image: Image.Image, engines) -> list[Line]:
    max_dimension = 2560
    if sys.platform != "darwin":
        from winrt.windows.media.ocr import OcrEngine
        max_dimension = min(max_dimension, OcrEngine.max_image_dimension)

    w, h = image.size
    if min(w, h) <= 0:
        raise ValueError("画面区域为空，请重新框选。")
    rgb = image.convert("RGB") if image.mode != "RGB" else image
    # Enlarge SD source text; keep UHD inference time bounded.
    long_side = max(w, h)
    factor = min(2.0, max(1, 1680 / long_side), max_dimension / long_side)
    if factor != 1:
        rgb = rgb.resize((max(1, round(w * factor)), max(1, round(h * factor))), Image.Resampling.BILINEAR)
    data = rgb.convert("L").tobytes()
    lines = await _scan(rgb, data, engines)
    for dx, dy, tile in _missed_bands(data, rgb.size, lines):
        for s, x, y, tw, th in await _scan(tile, tile.convert("L").tobytes(), engines):
            line = (s, dx + x, dy + y, tw, th)
            if (sum(c.isalnum() for c in s) >= 4 and tw >= 2 * th
                    and not any(_overlap(line, old) for old in lines)):
                lines.append(line)
    sx, sy = w / rgb.width, h / rgb.height
    output = []
    for s, x, y, width, height in lines:
        left, top = round(x * sx), round(y * sy)
        right, bottom = round((x + width) * sx), round((y + height) * sy)
        if left < right and top < bottom:
            output.append((s, left, top, right - left, bottom - top))
    return sorted(output, key=lambda line: (line[2], line[1]))


def recognize(image: Image.Image, language: str | None = None) -> list[Line]:
    """Read the complete still frame, returning (text, x, y, width, height) lines."""
    with _apartment():
        return asyncio.run(_read(image, _engines(language)))


@contextmanager
def _screen(rect: Rect):
    import mss
    x, y, w, h = rect
    if w < 16 or h < 10:
        raise RuntimeError("所选区域过小，请重新框选完整的直播画面。")
    if sys.platform == "darwin":
        # Keep physical Retina pixels instead of mss's default nominal
        # resolution. The capture rectangle itself remains in logical desktop
        # points, exactly as Qt reports its screen geometry.
        from mss import darwin as mss_darwin
        mss_darwin.IMAGE_OPTIONS = (
            mss_darwin.kCGWindowImageBoundsIgnoreFraming
            | mss_darwin.kCGWindowImageShouldBeOpaque
        )
    with mss.MSS() as screen:
        if sys.platform != "darwin":
            desktop = screen.monitors[0]
            # Qt's fractional display scaling may round a full monitor up by a pixel.
            dw = desktop["left"] + desktop["width"] - x
            dh = desktop["top"] + desktop["height"] - y
            if 0 < w - dw <= 2:
                w = dw
            if 0 < h - dh <= 2:
                h = dh
            if (x < desktop["left"] or y < desktop["top"] or
                    x + w > desktop["left"] + desktop["width"] or
                    y + h > desktop["top"] + desktop["height"]):
                raise RuntimeError("画面超出当前桌面范围，请重新框选直播画面。")

        previous = None

        def grab():
            nonlocal previous
            shot = screen.grab((x, y, x + w, y + h))
            if previous == shot.raw:
                return None
            previous = shot.raw
            return Image.frombytes("RGB", shot.size, shot.raw, "raw", "BGRX")

        yield grab


def capture(stop: threading.Event, rect: Rect, language: str | None,
            on_frame: Callable[[list[Line], float, float], None], on_status: Callable[[str], None],
            interval: float = 0.55) -> None:
    """Blocking worker. At most one recognition in flight. Never queues stale frames."""
    try:
        with _apartment(), _screen(rect) as grab, asyncio.Runner() as runner:
            engines = _engines(language)
            on_status("画面识别已就绪 · " + " + ".join(e.recognizer_language.display_name for e in engines))
            while not stop.is_set():
                started = time.monotonic()
                image = grab()
                if image is not None:
                    lines = runner.run(_read(image, engines))
                    if stop.is_set():
                        break
                    on_frame(lines, started, time.monotonic())
                stop.wait(max(0, started + max(interval, 0.1) - time.monotonic()))
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"画面识别失败，请检查所选显示器和程序的 ocrpacks 目录。{exc}") from exc
