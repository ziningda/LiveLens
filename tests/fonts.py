"""Cross-platform fixture font paths used by generated OCR/UI tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path


_MAC = {
    "arial.ttf": "/System/Library/Fonts/Supplemental/Arial.ttf",
    "arialbd.ttf": "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "msyh.ttc": "/System/Library/Fonts/STHeiti Medium.ttc",
    "msyhbd.ttc": "/System/Library/Fonts/STHeiti Medium.ttc",
}


def font_path(name: str) -> str:
    if sys.platform == "win32":
        return str(Path(os.environ["WINDIR"]) / "Fonts" / name)
    if sys.platform == "darwin":
        return _MAC[name]
    raise RuntimeError("LiveLens tests target Windows and macOS")


def ui_font_files() -> list[str]:
    return [font_path(name) for name in ("msyh.ttc", "arial.ttf")]
