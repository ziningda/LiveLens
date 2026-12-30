"""Test 30 real Mac OCR choices against the v1.1.0 synthetic news banners.

Only offscreen Qt drawing and in-memory images. Pass --output <file.json>
to keep the per-case recognized text, positions, scores and failures.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "macdot"), str(ROOT), str(ROOT / "lang-checks")]
sys.dont_write_bytecode = True
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OMP_THREAD_LIMIT"] = "2"

from PySide6.QtGui import QFontDatabase, QGuiApplication
from macdot import live_ocr
# Reuse the Windows fixtures, color pairs, Qt shaping and metric. Do not run
# its main(), which expects fonts installed in a Windows directory.
import verify_ocr_languages as fixture

FAMILIES = {
    "zh": "PingFang SC", "zh-TW": "PingFang TC", "ja": "Hiragino Sans",
    "ko": "Apple SD Gothic Neo", "ar": "Geeza Pro", "fa": "Geeza Pro",
    "th": "Thonburi", "he": "Arial Hebrew", "bn": "Kohinoor Bangla",
    "hi": "Kohinoor Devanagari",
}
MINIMUM = .65  # Same normalized character-similarity threshold as v1.1.0.


def run_case(code, expected, dark, pixels):
    family = FAMILIES.get(code, "Arial")
    result = dict(language=code, expected=expected, theme="dark" if dark else "light",
                  font=family, text="", lines=[], valid_coordinates=False,
                  score=0., exact=False, passed=False)
    try:
        if family not in QFontDatabase.families():
            raise RuntimeError(f"Unavailable test font: {family}")
        # The fixture dictionary is keyed by Windows font filename. Its values
        # are actual QFont families. Supplying a per-case family uses macOS fonts
        # without touching any file on disk or skipping glyph coverage checks.
        key = fixture.FONTS.get(code, "arial.ttf")
        image = fixture.render(code, expected, dark, {key: family}, pixels)
    except Exception as error:
        result["render_error"] = str(error)
        return result
    start = perf_counter()
    try:
        lines = live_ocr.recognize(image, code)
        read = " ".join(line[0] for line in lines)
        valid = bool(lines) and all(0 <= x < x + w <= image.width and
                                    0 <= y < y + h <= image.height
                                    for _, x, y, w, h in lines)
        score = fixture.similarity(expected, read)
        result.update(lines=lines, text=read, valid_coordinates=valid, score=score,
                      exact=fixture.normalized(expected) == fixture.normalized(read),
                      passed=valid and score >= MINIMUM)
    except Exception as error:
        result["ocr_error"] = f"{type(error).__name__}: {error}"
    result["seconds"] = round(perf_counter() - start, 4)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--pixels", type=int, default=38, choices=range(8, 121), metavar="8..120")
    args = parser.parse_args()
    app = QGuiApplication.instance() or QGuiApplication([])
    if app.platformName() != "offscreen":
        raise RuntimeError("Use the offscreen Qt platform")
    examples = fixture.EXAMPLES
    if len(examples) != 30 or set(examples) != set(dict(live_ocr.languages())):
        raise RuntimeError("The 30 v1.1.0 OCR codes and fixtures do not match")
    cases = []
    for code, expected in examples.items():
        for dark in (False, True):
            item = run_case(code, expected, dark, args.pixels)
            cases.append(item)
            message = item.get("render_error") or item.get("ocr_error") or item["text"]
            print(code, item["theme"], item["score"], message, flush=True)
    failed = [c for c in cases if not c["passed"]]
    summary = dict(
        packs_found=len(live_ocr.bundled_languages()), pixels=args.pixels, threshold=MINIMUM,
        languages_passing_both=len(examples) - len({c["language"] for c in failed}),
        tested=len(cases), passed=len(cases) - len(failed), failed=len(failed),
        normalized_exact=sum(c["exact"] for c in cases),
        average_similarity=round(sum(c["score"] for c in cases) / len(cases), 4),
        render_errors=sum("render_error" in c for c in cases),
        ocr_errors=sum("ocr_error" in c for c in cases),
        invalid_or_empty=sum(not c["valid_coordinates"] for c in cases),
        failed_cases=[f"{c['language']}-{c['theme']}" for c in failed])
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.output:
        args.output.write_text(json.dumps(dict(summary=summary, cases=cases),
                                          ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
