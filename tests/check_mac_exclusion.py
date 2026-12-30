"""Validate macOS self-exclusion, Retina crop and click-through flags.

Run on a real macOS desktop (not offscreen). Uses only windows this script
creates, never reads unrelated screen content.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QWidget
from AppKit import NSWindowSharingNone
from Quartz import CGSessionCopyCurrentDictionary

import mac_platform
import overlay
from live_ocr import _screen
from session import Label


CARD_COLOR = (28, 136, 104)


class Card(QWidget):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(*CARD_COLOR))
        painter.end()


def spin(app, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)


def center_is_card(image):
    pixel = image.getpixel((image.width // 2, image.height // 2))
    return all(abs(a - b) <= 3 for a, b in zip(pixel, CARD_COLOR)), pixel


def main():
    app = QApplication([])
    assert app.platformName() == "cocoa", "Run with a real macOS Cocoa session."
    session = CGSessionCopyCurrentDictionary()
    if not session or session.get("CGSSessionScreenIsLocked"):
        print("SKIP: macOS screen is locked; CoreGraphics returns black frames and no display list.")
        return
    screen = app.primaryScreen()
    geo = screen.geometry()
    card = Card(
        None,
        Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus,
    )
    card.setAttribute(Qt.WA_ShowWithoutActivating)
    center = geo.center()
    card.setGeometry(QRect(center.x() - 160, center.y() - 90, 320, 180))
    card.show()
    spin(app, 0.3)

    logical = card.geometry().translated(-geo.topLeft())
    capture_rect = overlay.physical(screen, logical)
    layer_rect = overlay.display_rect(screen, logical)
    assert capture_rect == (card.x(), card.y(), 320, 180), capture_rect
    assert layer_rect[2] == round(320 * screen.devicePixelRatio()), layer_rect
    with _screen(capture_rect) as grab:
        before = grab()
        visible, pixel = center_is_card(before) if before is not None else (False, None)
        if not visible:
            card.close()
            spin(app, 0.1)
            print(f"SKIP: test card is not visible to CoreGraphics ({pixel}); desktop may be locked.")
            return

    layer = overlay.Overlay(screen, layer_rect, 1.0, False, 255)
    layer.labels = [Label("LIVE", "直播", 0, 0, layer_rect[2], layer_rect[3])]
    layer.enforce_exclusion = True
    assert layer.open()
    spin(app, 0.35)

    window = mac_platform._ns_window(layer)
    assert window is not None
    assert bool(window.ignoresMouseEvents()), "OCR overlay must pass mouse input through."
    assert int(window.sharingType()) == int(NSWindowSharingNone)

    with _screen(capture_rect) as grab:
        image = grab()
        assert image is not None
        good, pixel = center_is_card(image)
        assert good, f"OCR overlay leaked into capture: {pixel} {image.size}"
        assert grab() is None, "Unchanged frames must be skipped."

    layer.set_anchor((0.5, 0.5))
    layer.set_audio("Voice caption", "语音字幕")
    spin(app, 0.35)
    caption = layer.caption
    assert caption.isVisible()
    caption_window = mac_platform._ns_window(caption)
    assert caption_window is not None
    assert not bool(caption_window.ignoresMouseEvents()), "Caption must stay draggable."
    assert int(caption_window.sharingType()) == int(NSWindowSharingNone)
    with _screen(capture_rect) as grab:
        image = grab()
        good, pixel = center_is_card(image)
        assert good, f"Voice caption leaked into capture: {pixel} {image.size}"

    layer.set_layers(True, False)
    spin(app, 0.2)
    assert not caption.isVisible(), "Hidden speech caption must stop consuming clicks."
    layer.hide()
    card.close()
    spin(app, 0.2)
    print(f"macOS self-exclusion, Retina crop ({image.size}), click-through: PASS")


if __name__ == "__main__":
    main()
