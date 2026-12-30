"""Synthetic UI regressions. No real desktop, audio devices or model inference."""
from itertools import product
from pathlib import Path
import os
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QFontDatabase, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication

from main import Main
import overlay
from session import Label, Session
from fonts import ui_font_files


TITLE = Label("WORLD NEWS", "国际新闻", 22, 24, 164, 27)
BODY = Label("Thank you for joining us.", "欢迎收看。", 66, 270, 225, 19)
TOP_AREA = (0., 0., .97, .22)
LOWER_AREA = (0., .25, .97, .68)


class SubtitleLayers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() and QApplication.platformName() != "offscreen":
            raise unittest.SkipTest("Run in a separate process with Qt offscreen.")
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="1.5"):
            cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        for filename in ui_font_files():
            QFontDatabase.addApplicationFont(filename)
        cls.screen = cls.app.primaryScreen()

    def setUp(self):
        affinity = patch.object(overlay, "exclude", return_value=True)
        affinity.start()
        self.addCleanup(affinity.stop)
        self.region = QRect(51, 84, 398, 249)  # logical pixels, deliberately offset
        self.layer = overlay.Overlay(self.screen, overlay.display_rect(self.screen, self.region),
                                     1.0, True, 255)
        self.addCleanup(self.layer.deleteLater)
        self.addCleanup(self.layer.hide)
        self.layer.open()
        self.layer.set_layers(True, True)
        self.layer.set_labels([TITLE])
        self.layer.set_audio("Hello", "你好")
        self.app.processEvents()

    def assert_drawn(self, layer, item, shown):
        # Only render our own Qt widget in memory. The OCR bounds are physical.
        scale = layer.devicePixelRatioF()
        image = QImage(round(layer.width()*scale), round(layer.height()*scale),
                       QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale)
        image.fill(Qt.transparent)
        layer.render(image)
        x, y, _, _ = layer.region
        pixel = image.pixelColor(x+item.x+item.w//2, y+item.y+item.h//2)
        self.assertEqual(pixel.alpha() != 0, shown)

    def mouse(self, target, kind, position):
        local = target.mapFromGlobal(position)
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        held = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
        event = QMouseEvent(kind, QPointF(local), QPointF(position), button, held, Qt.NoModifier)
        self.app.sendEvent(target, event)
        self.app.processEvents()

    def drag(self, target, destination):
        source = target.mapToGlobal(target.rect().center())
        self.mouse(target, QEvent.MouseButtonPress, source)
        self.mouse(target, QEvent.MouseMove, destination)
        self.mouse(target, QEvent.MouseButtonRelease, destination)

    def test_second_screen_origin_applies_only_to_capture(self):
        class RetinaScreen:
            def geometry(self):
                return QRect(-1440, 60, 1440, 900)
            def devicePixelRatio(self):
                return 2.0
        screen = RetinaScreen()
        region = QRect(30, 40, 800, 450)
        for mac, capture in ((True, (-1410, 100, 800, 450)),
                             (False, (-1380, 140, 1600, 900))):
            with patch.object(overlay.mac_platform, "IS_MAC", mac):
                self.assertEqual(overlay.physical(screen, region), capture)
                self.assertEqual(overlay.display_rect(screen, region), (60, 80, 1600, 900))

    def test_layers_show_independently_and_updates_survive_hiding(self):
        # Older two-argument callers expect all OCR text to follow the screen flag.
        self.layer.set_title_area(TOP_AREA)
        for screen, audio in [(True, True), (False, True), (True, False), (False, False)]:
            with self.subTest(screen=screen, audio=audio):
                self.layer.set_layers(screen, audio)
                self.app.processEvents()
                self.assert_drawn(self.layer, TITLE, screen)
                self.assertEqual(self.layer.caption.isVisible(), audio)
        self.layer.set_audio("New", "最新")
        self.layer.set_labels([TITLE])
        self.assertFalse(self.layer.caption.isVisible())
        self.layer.set_layers(True, True)
        self.app.processEvents()
        self.assertEqual(self.layer.spoken, ("New", "最新"))
        self.assertTrue(self.layer.caption.isVisible())
        self.assert_drawn(self.layer, TITLE, True)
        self.layer.set_layers(True, False)
        self.layer.clear_audio()
        self.layer.set_layers(True, True)
        self.assertFalse(self.layer.caption.isVisible(), "expired audio must not reappear")

    def test_three_layer_combinations_in_cropped_video(self):
        self.layer.set_title_area(TOP_AREA)
        self.layer.set_labels([TITLE, BODY])
        for title, screen, audio in product((False,True), repeat=3):
            with self.subTest(title=title, screen=screen, audio=audio):
                self.layer.set_layers(screen, audio, title)
                self.app.processEvents()
                expected = ([TITLE] if title else []) + ([BODY] if screen else [])
                self.assertEqual(self.layer.visible_labels(), expected)
                self.assert_drawn(self.layer, TITLE, title)
                self.assert_drawn(self.layer, BODY, screen)
                self.assertEqual(self.layer.caption.isVisible(), audio)
                self.assertEqual(self.layer.labels, [TITLE, BODY])

    def test_title_selection_reclassifies_cached_labels_without_another_frame(self):
        self.layer.set_labels([TITLE, BODY])
        self.layer.set_layers(False, False, True)
        self.layer.set_title_area(TOP_AREA)
        self.assertEqual(self.layer.visible_labels(), [TITLE])
        self.assertEqual(self.layer.title_ids, {0})
        self.layer.set_title_area(LOWER_AREA)
        self.assertEqual(self.layer.title_ids, {1})
        self.assertEqual(self.layer.visible_labels(), [BODY])
        self.assert_drawn(self.layer, BODY, True)
        self.assert_drawn(self.layer, TITLE, False)
        self.layer.set_layers(True, False, False)
        self.assertEqual(self.layer.visible_labels(), [TITLE])
        self.layer.set_labels([BODY, TITLE])
        self.assertEqual(self.layer.title_ids, {0})
        self.assertEqual(self.layer.visible_labels(), [TITLE], "frame ordering must not affect roles")
        self.layer.set_title_area(None)
        self.layer.set_layers(True, False, True)
        self.assertCountEqual(self.layer.visible_labels(), [TITLE, BODY])
        self.layer.set_labels([])
        self.assertEqual(self.layer.title_ids, set())
        self.assertEqual(self.layer.visible_labels(), [])

    def test_drag_normalized_anchor_survives_new_text_and_reopen(self):
        cap = self.layer.caption
        notifications = []
        self.layer.position_changed.connect(notifications.append)
        destination = self.region.topLeft() + QPoint(245, 83)
        self.drag(cap, destination)
        self.assertIsNotNone(self.layer.anchor)
        self.assertEqual(notifications, [self.layer.anchor])
        x, y = self.layer.anchor
        self.assertAlmostEqual(x, 245 / self.region.width(), delta=.012)
        self.assertAlmostEqual(y, 83 / self.region.height(), delta=.012)
        self.layer.set_audio("Live broadcast", "现场直播")
        self.layer.set_labels([])
        self.layer.hide()
        self.app.processEvents()
        self.assertFalse(cap.isVisible())
        self.layer.open()
        self.app.processEvents()
        self.assertTrue(cap.isVisible())
        self.assertLessEqual((cap.geometry().center()-destination).manhattanLength(), 4)
        self.mouse(cap, QEvent.MouseButtonDblClick, cap.geometry().center())
        self.mouse(cap, QEvent.MouseButtonRelease, cap.geometry().center())
        self.assertIsNone(self.layer.anchor)
        self.assertIsNone(notifications[-1])

    def test_incoming_text_does_not_move_cap_during_drag(self):
        cap = self.layer.caption
        origin = cap.geometry().center()
        self.mouse(cap, QEvent.MouseButtonPress, origin)
        here = origin - QPoint(13, 28)
        self.mouse(cap, QEvent.MouseMove, here)
        held = cap.geometry()
        self.layer.set_audio("Weather in London", "伦敦天气预报")
        self.layer.set_labels([])
        self.app.processEvents()
        self.assertEqual(cap.geometry(), held)
        self.assertFalse(self.layer.expire.isActive())
        self.mouse(cap, QEvent.MouseButtonRelease, here)
        self.assertTrue(self.layer.expire.isActive())
        self.assertEqual(cap.data[0], "伦敦天气预报")
        self.assertLessEqual((cap.geometry().center()-here).manhattanLength(), 4)

    def test_bounds_in_cropped_region_and_manual_reset(self):
        self.assertGreater(self.layer.devicePixelRatioF(), 1.0)
        for target in [QPoint(-80,-25), QPoint(950,740)]:
            self.drag(self.layer.caption, target)
            self.layer.set_audio("A longer sentence from the afternoon news.", "下午新闻报道。")
            self.app.processEvents()
            self.assertTrue(self.region.adjusted(-1,-1,1,1).contains(self.layer.caption.geometry()))
        self.layer.set_anchor((.32, .37))
        self.layer.reset_position()
        self.assertIsNone(self.layer.anchor)

    def test_idle_reposition_can_be_dragged_before_first_phrase(self):
        self.layer.clear_audio()
        self.layer.reposition()
        self.app.processEvents()
        self.assertTrue(self.layer.caption.isVisible())
        self.drag(self.layer.caption, self.region.center())
        self.assertIsNotNone(self.layer.anchor)
        self.layer.set_audio("News", "新闻")
        self.app.processEvents()
        self.assertLessEqual((self.layer.caption.geometry().center()-self.region.center()).manhattanLength(), 4)

    def start_main(self, screen=True, audio=True):
        self.layer.hide()
        main = Main(test=True)
        self.addCleanup(main.deleteLater)
        self.addCleanup(main.stop, False)
        main.picture.setChecked(screen)
        main.sound.setChecked(audio)
        with patch.object(Session, "start", autospec=True) as start:
            main.go.click()
            start.assert_called_once()
        return main

    def test_update_link_and_disable(self):
        main = self.start_main()
        main.auto_update = False
        with patch.object(main, "check_now") as check:
            main.check_if_due()
            check.assert_not_called()
            main.auto_update = True
            main.check_if_due()
            check.assert_called_once()
        main.checked_update(["程序 v1.0.1"])
        self.assertFalse(main.update_link.isHidden())
        self.assertIn("1.0.1", main.update_text)
        main.checked_update([])
        self.assertTrue(main.update_link.isHidden())
        main.checked_update(None)
        self.assertIn("离线", main.update_text)
        self.assertFalse(main.session.stop.is_set())

    def test_live_title_picker_apply_cancel_and_reset(self):
        main = self.start_main()
        session = main.session
        main.ontop.set_labels([TITLE, BODY])
        main.show_screen.setChecked(False)
        main.choose_title.click()
        picker = main.title_picker
        bounds = picker.title_bounds
        self.assertFalse(main.ontop.isVisible())
        self.assertFalse(main.panel.isVisible())
        selection = QRect(bounds.x(), bounds.y(), bounds.width(), bounds.height()//4)
        picker.done(selection)
        self.assertIsNone(main.title_picker)
        fixed = (0, 0, 1, selection.height()/bounds.height())
        self.assertEqual(main.title_area, fixed)
        self.assertTrue(main.ontop.isVisible())
        self.assertEqual(main.ontop.visible_labels(), [TITLE])
        main.choose_title.click()
        main.title_picker.done(None)
        self.assertEqual(main.title_area, fixed)
        self.assertEqual(main.ontop.visible_labels(), [TITLE])
        main.reset_title.click()
        self.assertIsNone(main.title_area)
        self.assertFalse(main.reset_title.isEnabled())
        self.assertIs(main.session, session)
        self.assertFalse(main.session.stop.is_set())

    def test_single_input_has_only_matching_controls(self):
        for screen, audio in [(True,False), (False,True)]:
            with self.subTest(screen=screen,audio=audio):
                main = self.start_main(screen,audio)
                bar = main.panel
                self.assertEqual(bar.title_btn.isVisible(),screen)
                self.assertEqual(bar.screen_btn.isVisible(),screen)
                self.assertEqual(bar.audio_btn.isVisible(),audio)
                self.assertEqual(bar.locate.isVisible(),audio)
                self.assertEqual(main.ontop.screen_visible,screen)
                self.assertEqual(main.ontop.audio_visible,audio)
                main.stop(False)

    def test_position_retained_across_sessions_until_reset(self):
        main = self.start_main()
        main.show_audio.setChecked(False)
        self.assertFalse(main.panel.audio_btn.isChecked())
        main.panel.locate.click()
        self.assertTrue(main.ontop.caption.isVisible())
        self.assertTrue(main.show_audio.isChecked())
        self.drag(main.ontop.caption, QPoint(207,115))
        fixed = main.anchor
        self.assertIsNotNone(fixed)
        main.stop(False)
        with patch.object(Session, "start", autospec=True):
            main.go.click()
        main.ontop.set_audio("News", "新闻")
        self.app.processEvents()
        self.assertEqual(main.ontop.anchor, fixed)
        self.assertLessEqual((main.ontop.caption.geometry().center()-QPoint(207,115)).manhattanLength(), 4)
        main.reset_btn.click()
        self.assertIsNone(main.anchor)
        self.assertIsNone(main.ontop.anchor)

    def test_three_bar_buttons_mirror_panel_without_restarting(self):
        main = self.start_main()
        session = main.session
        main.ontop.set_title_area(TOP_AREA)
        now = time.monotonic()
        main.handle(main.serial, "frame", (now, [TITLE, BODY]))
        main.handle(main.serial, "spoken", (now, now, "Hello", "你好"))
        bar = main.panel
        buttons = (bar.title_btn, bar.screen_btn, bar.audio_btn)
        checks = (main.show_title, main.show_screen, main.show_audio)
        for enabled in product((False, True), repeat=3):
            with self.subTest(enabled=enabled):
                for button, desired in zip(buttons, enabled):
                    if button.isChecked() != desired:
                        button.click()
                self.app.processEvents()
                self.assertEqual(tuple(w.isChecked() for w in checks), enabled)
                self.assertEqual(tuple(w.isChecked() for w in buttons), enabled)
                title, screen, audio = enabled
                expected = ([TITLE] if title else []) + ([BODY] if screen else [])
                self.assertEqual(main.ontop.visible_labels(), expected)
                self.assertEqual(main.ontop.caption.isVisible(), audio)
                self.assertIs(main.session, session)
                self.assertFalse(session.stop.is_set())
        for check, button in zip(checks, buttons):
            check.click()
            self.assertFalse(button.isChecked())
            check.click()
            self.assertTrue(button.isChecked())

    def test_bar_switches_and_master_hide_keep_live_session(self):
        main = self.start_main()
        session = main.session
        main.ontop.set_title_area(TOP_AREA)
        now = time.monotonic()
        main.handle(main.serial,"frame",(now,[TITLE, BODY]))
        main.handle(main.serial,"spoken",(now,now,"Hello","你好"))
        bar = main.panel
        self.assertTrue(bar.title_btn.isChecked() and bar.screen_btn.isChecked() and bar.audio_btn.isChecked())
        bar.screen_btn.click()
        self.assertFalse(main.show_screen.isChecked())
        self.assert_drawn(main.ontop, BODY, False)
        self.assert_drawn(main.ontop, TITLE, True)
        self.assertTrue(main.ontop.caption.isVisible())
        bar.audio_btn.click()
        self.assertFalse(main.show_audio.isChecked())
        self.assertFalse(main.ontop.caption.isVisible())
        self.assertEqual(main.ontop.visible_labels(), [TITLE])
        bar.eye.click()
        self.assertFalse(main.ontop.isVisible())
        bar.eye.click()
        self.assertTrue(main.ontop.isVisible())
        self.assertEqual(main.ontop.visible_labels(), [TITLE])
        self.assertTrue(bar.title_btn.isChecked())
        self.assertFalse(bar.screen_btn.isChecked())
        self.assertFalse(bar.audio_btn.isChecked())
        self.assertFalse(main.ontop.caption.isVisible())
        bar.screen_btn.click()
        self.assert_drawn(main.ontop, BODY, True)
        bar.audio_btn.click()
        self.assertTrue(main.show_audio.isChecked())
        self.assertTrue(main.ontop.caption.isVisible())
        self.assertIs(main.session, session)
        self.assertFalse(session.stop.is_set())


if __name__ == "__main__":
    unittest.main()
