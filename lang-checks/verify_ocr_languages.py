"""Check the 30 OCR options with generated news banners, no screen capture.

Run with python -B verify_ocr_languages.py. --render-only checks the Qt fonts.
The normal run also disables Windows OCR once to test bundled packs in isolation.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from pathlib import Path
import json
import os
import sys
from time import perf_counter
import unicodedata
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OMP_THREAD_LIMIT"] = "2"
sys.dont_write_bytecode = True

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QGuiApplication, QImage, QPainter
from verify_languages import BASE, EXAMPLES
import live_ocr


FONTS = {
    "zh": "msyh.ttc", "zh-TW": "msjh.ttc", "ja": "YuGothM.ttc",
    "ko": "malgun.ttf", "bn": "Nirmala.ttc", "hi": "Nirmala.ttc",
    "th": "tahoma.ttf", "ar": "tahoma.ttf", "fa": "tahoma.ttf",
    "he": "tahoma.ttf",
}


def load_fonts():
    directory = Path(os.environ["WINDIR"]) / "Fonts"
    result = {}
    for filename in sorted(set(FONTS.values()) | {"arial.ttf"}):
        families = QFontDatabase.applicationFontFamilies(
            QFontDatabase.addApplicationFont(str(directory / filename)))
        if not families:
            raise RuntimeError(f"Missing test font: {filename}")
        result[filename] = families[0]
    return result


def render(code, text, dark, fonts, pixels):
    font = QFont(fonts[FONTS.get(code, "arial.ttf")])
    font.setPixelSize(pixels)
    metrics = QFontMetrics(font)
    missing = [ch for ch in text if not ch.isspace() and not metrics.inFontUcs4(ord(ch))]
    if missing:
        raise RuntimeError(f"Missing {code} glyphs in {font.family()}: {missing}")
    width = max(1080, metrics.horizontalAdvance(text) + 128)
    height = max(110, metrics.height() + 44)
    frame = QImage(width, height, QImage.Format_RGB888)
    frame.fill(QColor("#10203d" if dark else "#fafbfe"))
    painter = QPainter(frame)
    try:
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff" if dark else "#142236"))
        painter.drawText(frame.rect(), Qt.AlignCenter | Qt.TextSingleLine, text)
    finally:
        painter.end()
    return Image.frombytes("RGB", (width, height), bytes(frame.constBits()), "raw",
                           "RGB", frame.bytesPerLine(), 1)


def normalized(value):
    # NFKC also decodes Arabic presentation forms. Keep letters, numeric glyphs
    # and vowel/combining marks, dropping punctuation, bidi controls and spaces.
    value = unicodedata.normalize("NFKC", value).casefold()
    return "".join(c for c in value if unicodedata.category(c)[0] in "LNM")


def similarity(expected, read):
    a, b = normalized(expected), normalized(read)
    previous = list(range(len(b) + 1))
    for i, ch in enumerate(a):
        current = [i + 1]
        for j, test_ch in enumerate(b):
            current.append(min(current[-1] + 1, previous[j+1] + 1,
                               previous[j] + (ch != test_ch)))
        previous = current
    return round(1 - previous[-1] / max(1, len(a), len(b)), 4)


def evaluate(code, text, image, force_pack):
    result = {"score": 0.0, "exact": False, "text": "", "valid_coordinates": False}
    started = perf_counter()
    try:
        context = patch.object(live_ocr, "_native_engines", return_value=[]) if force_pack else nullcontext()
        with context:
            lines = live_ocr.recognize(image, code)
        read = " ".join(line[0] for line in lines)
        valid = bool(lines) and all(0 <= x < x + w <= image.width and 0 <= y < y + h <= image.height
                                    for _, x, y, w, h in lines)
        result.update(score=similarity(text, read), exact=normalized(text) == normalized(read),
                      text=read, valid_coordinates=valid, lines=lines)
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    result["seconds"] = round(perf_counter() - started, 3)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument("--save-images", action="store_true")
    parser.add_argument("--codes", nargs="+", choices=list(EXAMPLES))
    parser.add_argument("--pixels", type=int, default=38)
    parser.add_argument("--mode", choices=("both", "normal", "bundled"), default="both")
    parser.add_argument("--output", default="ocr_results.json")
    args = parser.parse_args()
    if Path(args.output).name != args.output or not args.output.endswith(".json"):
        parser.error("Use a JSON filename only")
    app = QGuiApplication([])
    assert app.platformName() == "offscreen"
    fonts = load_fonts()
    cases = []
    modes = ("normal", "bundled") if args.mode == "both" else (args.mode,)
    for code in args.codes or EXAMPLES:
        text = EXAMPLES[code]
        for dark in (False, True):
            theme = "dark" if dark else "light"
            image = render(code, text, dark, fonts, args.pixels)
            if args.save_images:
                (BASE / "banners").mkdir(exist_ok=True)
                image.save(BASE / "banners" / f"{code}-{theme}.png")
            if args.render_only:
                continue
            for mode in modes:
                result = evaluate(code, text, image, mode == "bundled")
                result.update(language=code, expected=text, mode=mode, theme=theme)
                cases.append(result)
                print(code, theme, mode, result["score"], result.get("error", result["text"]), flush=True)
    if args.render_only:
        print("Verified all selected glyphs.")
        return
    summary = {}
    for mode in modes:
        subset = [c for c in cases if c["mode"] == mode]
        summary[mode] = {
            "tested_banners": len(subset),
            "languages_with_text": len({c["language"] for c in subset if normalized(c["text"])}),
            "banners_with_text": sum(bool(normalized(c["text"])) for c in subset),
            "normalized_exact": sum(c["exact"] for c in subset),
            "average_similarity": round(sum(c["score"] for c in subset) / len(subset), 4),
            "invalid_boxes_or_empty": sum(not c["valid_coordinates"] for c in subset),
            "errors": sum("error" in c for c in subset),
            "low_similarity": [c["language"] + "-" + c["theme"] for c in subset if c["score"] < .65],
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    report = {"summary": summary, "cases": cases}
    (BASE / args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    if any(c["score"] < .65 or not c["valid_coordinates"] or "error" in c for c in cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
