"""Qt input and in-memory rendering. No screen or sound capture, even on Cocoa."""
from collections import namedtuple
from itertools import product
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "macdot"), str(ROOT / "src")]
from PySide6.QtCore import Qt, QPoint, QPointF, QRect, QEvent
from PySide6.QtGui import QImage, QMouseEvent, QKeyEvent
from PySide6.QtWidgets import QApplication
import overlay


Label = namedtuple("Label", "raw translated x y w h")
TITLE = Label("MARKET NEWS", "市场动态", 18, 18, 180, 27)
BODY = Label("Hello", "您好", 40, 176, 68, 19)
REGION = QRect(51, 60, 320, 220)


class MacOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {}):
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            if os.environ["QT_QPA_PLATFORM"] == "offscreen":
                os.environ.setdefault("QT_SCALE_FACTOR", "1.5")
            cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.screen = cls.app.primaryScreen()

    def setUp(self):
        self.layer = overlay.Overlay(self.screen, overlay.physical(self.screen, REGION),
                                     1.0, True, 255)
        self.addCleanup(self.layer.deleteLater)
        self.addCleanup(self.layer.hide)
        self.assertTrue(self.layer.open())
        self.layer.set_title_area((0., 0., 1., .4))
        self.layer.set_labels([TITLE, BODY])
        self.layer.set_audio("Hello", "你好")
        self.app.processEvents()

    def mouse(self, target, kind, position):
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        held = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
        modifiers = Qt.AltModifier if target is self.layer.handle else Qt.NoModifier
        event = QMouseEvent(kind, QPointF(target.mapFromGlobal(position)),
                            QPointF(position), button, held, modifiers)
        self.app.sendEvent(target, event)
        self.app.processEvents()

    def drag(self, target, end):
        self.mouse(target, QEvent.MouseButtonPress, target.geometry().center())
        self.mouse(target, QEvent.MouseMove, end)
        self.mouse(target, QEvent.MouseButtonRelease, end)

    def test_coordinates_and_native_flags(self):
        self.assertEqual(self.layer.bounds(), REGION)
        self.assertEqual(self.layer.geometry(), REGION)
        self.assertEqual(overlay.physical(self.screen), self.screen.geometry().getRect())
        self.assertTrue(self.layer.windowFlags() & Qt.WindowTransparentForInput)
        self.assertFalse(self.layer.caption.windowFlags() & Qt.WindowTransparentForInput)
        if QApplication.platformName() == "cocoa":
            import AppKit
            import objc
            for widget in self.layer, self.layer.caption:
                window = objc.objc_object(c_void_p=int(widget.winId())).window()
                self.assertTrue(window.styleMask() & AppKit.NSWindowStyleMaskNonactivatingPanel)
                self.assertFalse(window.hidesOnDeactivate())
                self.assertTrue(window.collectionBehavior() & AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
                self.assertTrue(window.collectionBehavior() & AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces)
                self.assertEqual(window.ignoresMouseEvents(), widget is self.layer)

    def test_fullscreen_panel_mask_restored_on_reshow(self):
        from unittest.mock import MagicMock
        appkit = MagicMock(NSModalPanelWindowLevel=8, NSWindowStyleMaskNonactivatingPanel=128,
                           NSWindowCollectionBehaviorCanJoinAllSpaces=1,
                           NSWindowCollectionBehaviorCanJoinAllApplications=262144,
                           NSWindowCollectionBehaviorFullScreenAuxiliary=256,
                           NSWindowCollectionBehaviorTransient=8,
                           NSWindowCollectionBehaviorIgnoresCycle=64)
        objc = MagicMock()
        panel = objc.objc_object.return_value.window.return_value
        panel.styleMask.return_value = 14
        with patch.dict(sys.modules, AppKit=appkit, objc=objc), \
             patch.object(QApplication, "platformName", return_value="cocoa"):
            for widget, level in [(self.layer,8),(self.layer.caption,9),(self.layer.handle,10)]:
                panel.reset_mock()
                self.assertTrue(overlay.exclude(widget))
                panel.setStyleMask_.assert_called_once_with(142)
                panel.setCollectionBehavior_.assert_called_once_with(262473)
                panel.setLevel_.assert_called_once_with(level)
                panel.setHidesOnDeactivate_.assert_called_once_with(False)
            panel.reset_mock()
            panel.styleMask.return_value = 142
            self.assertTrue(overlay.exclude(self.layer))
            panel.setStyleMask_.assert_not_called()

    def test_eight_combinations_and_rendered_pixels(self):
        layer = self.layer
        scale = layer.devicePixelRatioF()
        image = QImage(round(layer.width()*scale), round(layer.height()*scale),
                       QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale)
        for title, screen, audio in product((False, True), repeat=3):
            with self.subTest(title=title, screen=screen, audio=audio):
                layer.set_layers(screen, audio, title)
                self.app.processEvents()
                image.fill(Qt.transparent)
                layer.render(image)
                for item, expected in [(TITLE, title), (BODY, screen)]:
                    x = round((item.x + item.w/2)*scale)
                    y = round((item.y + item.h/2)*scale)
                    self.assertEqual(image.pixelColor(x, y).alpha() > 0, expected)
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
                self.assertEqual(layer.caption.isVisible(), audio)
        layer.set_layers(False, False, True)
        layer.set_title_area((0, .7, 1., .3))
        self.assertEqual(layer.visible_labels(), [BODY])
        layer.set_title_area(None)
        self.assertEqual(layer.visible_labels(), [TITLE])

    def test_speech_drag_new_text_bounds_reopen_double_click(self):
        layer = self.layer
        cap = layer.caption
        events = []
        layer.position_changed.connect(events.append)
        home = cap.geometry().center()
        destination = REGION.topLeft() + QPoint(180, 72)
        self.mouse(cap, QEvent.MouseButtonPress, home)
        self.mouse(cap, QEvent.MouseMove, destination)
        held = cap.geometry()
        layer.set_audio("News", "新闻")
        self.assertEqual(held, cap.geometry())
        self.assertFalse(layer.expire.isActive())
        self.mouse(cap, QEvent.MouseButtonRelease, destination)
        self.assertEqual(events, [layer.anchor])
        self.assertAlmostEqual(layer.anchor[0], 180/320, delta=.01)
        self.assertAlmostEqual(layer.anchor[1], 72/220, delta=.01)
        self.assertEqual(cap.data[0], "新闻")
        self.assertTrue(layer.expire.isActive())
        layer.hide()
        self.assertFalse(cap.isVisible())
        layer.open()
        self.assertLess((cap.geometry().center()-destination).manhattanLength(), 4)
        for corner in [QPoint(-30,-100), QPoint(5000, 5000)]:
            self.drag(cap, corner)
            self.assertTrue(REGION.contains(cap.geometry()))
        self.mouse(cap, QEvent.MouseButtonDblClick, cap.geometry().center())
        self.assertIsNone(layer.anchor)
        self.assertIsNone(events[-1])
        layer.clear_audio()
        self.assertFalse(cap.isVisible())
        layer.reposition()
        self.assertTrue(cap.isVisible())

    def test_option_drag_and_reset_each_ocr_type(self):
        layer = self.layer
        handle = layer.handle
        layer.clear_audio()
        for index in (0, 1):
            with self.subTest(label=index):
                center = layer.mapToGlobal(layer.rows[index].rect.center().toPoint())
                other = layer.rows[1-index].rect.center()
                self.assertFalse(handle.isVisible())
                with patch.object(QApplication, "queryKeyboardModifiers", return_value=Qt.AltModifier), \
                     patch.object(overlay.QCursor, "pos", return_value=center):
                    handle.track()
                    self.assertTrue(handle.isVisible())
                    self.assertEqual(handle.row.index, index)
                    self.mouse(handle, QEvent.MouseButtonPress, center)
                    dest = REGION.center()
                    updated = [TITLE, BODY]
                    updated[index] = updated[index]._replace(x=updated[index].x + 2)
                    layer.set_labels(updated)
                    self.mouse(handle, QEvent.MouseMove, dest)
                    self.mouse(handle, QEvent.MouseButtonRelease, dest)
                    self.assertEqual(layer.labels, updated)
                    position = layer.mapToGlobal(layer.rows[index].rect.center().toPoint())
                    self.assertLess((position-dest).manhattanLength(), 4)
                    self.assertEqual(layer.rows[1-index].rect.center(), other)
                    handle.at_pointer(position)
                    self.mouse(handle, QEvent.MouseButtonDblClick, position)
                    self.assertFalse(layer.row_positions)
                    layer.set_labels([TITLE, BODY])
                    self.assertEqual(layer.mapToGlobal(layer.rows[index].rect.center().toPoint()), center)
                handle.track()
                self.assertFalse(handle.isVisible())

    def test_picker_bounds_cancel_and_small_selection(self):
        self.layer.hide()
        for bounds in (None, REGION):
            with self.subTest(bounds=bounds):
                picker = overlay.Picker(self.screen, bounds)
                self.addCleanup(picker.deleteLater)
                received = []
                picker.picked.connect(received.append)
                first = REGION.topLeft() - QPoint(4, 6)
                last = REGION.bottomRight()
                self.mouse(picker, QEvent.MouseButtonPress, first)
                self.mouse(picker, QEvent.MouseButtonRelease, last)
                self.assertEqual(received, [REGION if bounds else QRect(first, last)])
        picker = overlay.Picker(self.screen)
        self.addCleanup(picker.deleteLater)
        received = []
        picker.picked.connect(received.append)
        self.app.sendEvent(picker, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertEqual(received, [None])
        picker = overlay.Picker(self.screen)
        self.addCleanup(picker.deleteLater)
        picker.picked.connect(received.append)
        self.mouse(picker, QEvent.MouseButtonPress, REGION.topLeft())
        self.mouse(picker, QEvent.MouseButtonRelease, REGION.topLeft() + QPoint(1, 1))
        self.assertEqual(received, [None, None])


if __name__ == "__main__":
    unittest.main()
