"""Apple Vision OCR adapter used by the macOS desktop build.

Vision is fast and accurate for the languages it supports. Languages outside
that set are handled by the bundled Tesseract packs in live_ocr.py.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

from engines import LANGUAGES


# The exact supported tags depend on the host version of Vision.
VISION_LANGUAGES = {
    "zh", "zh-TW", "en", "ja", "ko", "fr", "es", "de", "it", "pt",
    "ru", "uk", "th", "vi", "ar",
}


def normalize_language(code: str) -> str:
    tag = code.lower().replace("_", "-")
    if tag.startswith(("zh-tw", "zh-hant", "zh-hk", "zh-mo")):
        return "zh-TW"
    if tag.startswith(("zh-cn", "zh-hans", "zh-sg")):
        return "zh"
    return tag.split("-")[0]


def available_languages() -> list[tuple[str, str]]:
    """Return installed Vision languages in the Windows OCR-compatible shape."""
    try:
        from objc import autorelease_pool
        from Vision import VNRecognizeTextRequest

        with autorelease_pool():
            languages, _ = (
                VNRecognizeTextRequest.supportedRecognitionLanguagesForTextRecognitionLevel_revision_error_(
                    0, 3, None
                )
            )
            return [
                (str(tag), "Apple Vision · " + LANGUAGES[normalize_language(str(tag))])
                for tag in languages
                if normalize_language(str(tag)) in VISION_LANGUAGES
            ]
    except Exception:
        return []


def native_engines(language: str | None) -> list["VisionOCR"]:
    if sys.platform != "darwin":
        return []
    try:
        import Foundation  # noqa: F401
        import Quartz  # noqa: F401
        import Vision  # noqa: F401
    except ImportError:
        return []
    # Missing languages must fall through to live_ocr's bundled Tesseract packs.
    tags = {normalize_language(tag): tag for tag, _ in available_languages()}
    codes = [normalize_language(language)] if language else ["en", "zh"]
    return [VisionOCR(code, tags[code]) for code in codes if code in tags]


class VisionOCR:
    """A tiny Tesseract-like scan adapter backed by VNRecognizeTextRequest."""

    def __init__(self, code: str, tag: str):
        if code not in VISION_LANGUAGES:
            raise ValueError(f"Apple Vision 不支持语言 {code}")
        self.code = code
        self.tag = tag
        self.recognizer_language = SimpleNamespace(
            language_tag=self.tag,
            display_name="Apple Vision · " + LANGUAGES[code],
        )

    def scan(self, image):
        # This worker has no Cocoa event loop to drain full-frame NSData objects.
        from objc import autorelease_pool
        with autorelease_pool():
            return self._scan(image)

    def _scan(self, image):
        from Foundation import NSData
        from Quartz import (
            CGColorSpaceCreateDeviceRGB,
            CGDataProviderCreateWithCFData,
            CGImageCreate,
            kCGImageAlphaNone,
            kCGRenderingIntentDefault,
        )
        from Vision import VNImageRequestHandler, VNRecognizeTextRequest

        rgb = image.convert("RGB") if image.mode != "RGB" else image
        width, height = rgb.size
        raw = rgb.tobytes()
        data = NSData.dataWithBytes_length_(raw, len(raw))
        provider = CGDataProviderCreateWithCFData(data)
        cg_image = CGImageCreate(
            width, height, 8, 24, width * 3,
            CGColorSpaceCreateDeviceRGB(), kCGImageAlphaNone,
            provider, None, False, kCGRenderingIntentDefault,
        )
        if cg_image is None:
            raise RuntimeError("无法为 Apple Vision 创建图像。")

        request = VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(0)  # accurate; the fast model has fewer languages
        request.setRevision_(3)
        request.setRecognitionLanguages_([self.tag])
        request.setUsesLanguageCorrection_(True)
        handler = VNImageRequestHandler.alloc().initWithCGImage_options_(cg_image, {})
        ok, error = handler.performRequests_error_([request], None)
        if not ok:
            raise RuntimeError(f"Apple Vision 识别失败：{error}")

        output = []
        results = request.results()
        if not results:
            return output
        for observation in results:
            candidates = observation.topCandidates_(1)
            if not candidates:
                continue
            candidate = candidates[0]
            text = str(candidate.string()).strip()
            # Low-confidence observations on gradients and chart lines are
            # usually noise; an overlay box on them is much more distracting
            # than missing a borderline word.
            if not text or float(candidate.confidence()) < 0.50:
                continue
            box = observation.boundingBox()
            x = float(box.origin.x) * width
            y = (1.0 - float(box.origin.y) - float(box.size.height)) * height
            w = float(box.size.width) * width
            h = float(box.size.height) * height
            left = max(0, round(x))
            top = max(0, round(y))
            right = min(width, round(x + w))
            bottom = min(height, round(y + h))
            if right > left and bottom > top:
                output.append((text, left, top, right - left, bottom - top))
        return sorted(output, key=lambda line: (line[2], line[1]))
