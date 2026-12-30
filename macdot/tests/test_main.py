"""GUI regression cases with no permission prompts or capture."""
from itertools import product
from pathlib import Path
from unittest.mock import patch
import os
import sys
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import main
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from session import Label, Session


class ControlChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(main.STYLES)

    def setUp(self):
        self.w=main.Main(test=True)
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.hide)
        self.addCleanup(self.w.stop,False)
        for mock in [patch.object(Session,"start",autospec=True),
                     patch.object(main.capture,"request_permission",side_effect=AssertionError("unexpected TCC prompt"))]:
            mock.start()
            self.addCleanup(mock.stop)
        self.w.test_source=main.capture.Capture()
        self.w.go.click()
        self.bar=self.w.panel
        self.assertTrue(self.bar.isVisible())

    def test_reopen_hide_pin(self):
        w,b=self.w,self.bar
        b.back.click()
        self.assertTrue(w.isVisible())
        outside=w.frameGeometry().bottomRight()+QPoint(15,15)
        with patch.object(main.QCursor,"pos",return_value=outside):
            w.main_hover=time.monotonic()-3.1
            w.tick()
            self.assertFalse(w.isVisible())
            b.back.click()
            w.keep_main.click()
            w.main_hover=time.monotonic()-8
            w.tick()
            self.assertTrue(w.isVisible())
            w.keep_main.click()
            w.main_hover=time.monotonic()-4
            w.tick()
            self.assertFalse(w.isVisible())
            b.stop_button.click()
            w.tick()
            self.assertTrue(w.isVisible())

    def test_pin_restart_top_and_previous_location(self):
        bar=self.bar
        outside=bar.screen().geometry().bottomRight()-QPoint(22,22)
        top=QPoint(bar.screen().geometry().center().x(),3)
        bar.move(bar.pos()+QPoint(0,90))
        original=bar.geometry().center()
        bar.poll_idle(bar.last_hover+2.99,outside)
        self.assertTrue(bar.isVisible())
        for point in [top,original]:
            bar.poll_idle(bar.last_hover+3.01,outside)
            self.assertFalse(bar.isVisible())
            bar.poll_idle(bar.last_hover+4,point)
            self.assertTrue(bar.isVisible())
            self.assertEqual(bar.geometry().center(),original)
        bar.pin.click()
        bar.poll_idle(bar.last_hover+300,outside)
        self.assertTrue(bar.isVisible())
        self.w.stop()
        self.w.go.click()
        self.assertTrue(self.w.panel.pin.isChecked())

    def test_all_combinations_both_directions(self):
        w,b=self.w,self.bar
        w.ontop.set_title_area((0.,0.,1.,.2))
        w.ontop.set_labels([Label("News","新闻",30,18,160,30), Label("Live","直播",30,225,100,20)])
        w.ontop.set_audio("Hello","你好")
        panel=[w.show_title,w.show_screen,w.show_audio]
        bar=[b.title_btn,b.screen_btn,b.audio_btn]
        for buttons in [panel,bar]:
            for states in product([True,False],repeat=3):
                for widget,state in zip(buttons,states):
                    if widget.isChecked()!=state:
                        widget.click()
                for mirror in (panel,bar):
                    self.assertEqual(states,tuple(x.isChecked() for x in mirror))
                self.assertEqual(len(w.ontop.visible_labels()),sum(states[:2]))
                self.assertEqual(w.ontop.caption.isVisible(),states[2])

    def test_disabled_sources_and_dropped_events(self):
        w=self.w
        serial=w.serial
        w.stop()
        w.handle(serial,"spoken",(0,0,"stale","过期"))
        self.assertFalse(w.records)
        w.sound.setChecked(False)
        self.assertFalse(w.voice.isEnabled() or w.show_audio.isEnabled())
        w.picture.setChecked(False)
        self.assertFalse(w.go.isEnabled())
        w.sound.setChecked(True)
        w.go.click()
        self.assertFalse(w.session.opt.screen)
        self.assertTrue(w.session.opt.audio)
        self.assertTrue(w.panel.title_btn.isHidden())

    def test_speech_preserves_video_selection_after_ocr_disabled(self):
        w=self.w
        w.stop()
        area=QRect(56,62,480,270)
        w.choose.click()
        w.picker.done(area)
        w.picture.setChecked(False)
        w.go.click()
        self.assertFalse(w.session.opt.screen)
        self.assertTrue(w.session.opt.audio)
        self.assertEqual(w.session.opt.rect,area.getRect())
        now=time.monotonic()
        w.handle(w.serial,"spoken",(now-1,now,"Hello","你好"))
        self.assertTrue(w.ontop.caption.isVisible())
        self.assertTrue(area.contains(w.ontop.caption.geometry()))
        w.stop()
        w.monitors.setCurrentIndex(0)
        w.go.click()
        self.assertEqual(w.ontop.bounds(),self.app.primaryScreen().geometry())
        self.assertFalse(w.session.opt.screen)

    def test_audio_only_can_pick_caption_bounds_without_video_consent(self):
        w=self.w
        w.stop()
        w.picture.setChecked(False)
        self.assertTrue(w.choose.isEnabled() and w.monitors.isEnabled())
        area=QRect(75,52,420,240)
        w.choose.click()
        w.picker.done(area)
        notices=[]
        def consent(box):
            notices.append(box.informativeText())
            return next(x for x in box.buttons() if x.text()=="允许并开始")
        with patch.object(w,"testing",False), patch.object(QMessageBox,"exec",return_value=0), \
             patch.object(QMessageBox,"clickedButton",consent), patch.object(main.capture,"has_permission",return_value=True):
            w.go.click()
        self.assertEqual(len(notices),1)
        self.assertIn("不读取画面",notices[0])
        self.assertIn("所有应用的系统播放声音",notices[0])
        self.assertIn("420 × 240",notices[0])
        self.assertEqual(w.ontop.bounds(),area)
        self.assertFalse(w.session.opt.screen)
        self.assertTrue(w.session.opt.audio)
        self.assertFalse(w.choose.isEnabled() or w.monitors.isEnabled())
        # Inspect capture arguments without creating a stream, model or worker thread.
        with patch("session.Translator"), patch("session.Speech"), patch.object(w.session,"_launch"), \
             patch.object(w.test_source,"start") as start:
            w.session._load()
        self.assertEqual(start.call_args.args[:4],(0,area.getRect(),False,True))

    def test_permission_cancel_and_denial(self):
        w=self.w
        w.stop()
        with patch.object(QMessageBox,"exec",return_value=0),patch.object(main.capture,"has_permission") as check:
            w.testing=False
            w.go.click()
            check.assert_not_called()
            self.assertIsNone(w.session)
        def consent(box):
            return next(x for x in box.buttons() if x.text()=="允许并开始")
        with patch.object(QMessageBox,"exec",return_value=0),patch.object(QMessageBox,"clickedButton",consent), \
             patch.object(main.capture,"has_permission",return_value=False), \
             patch.object(main.capture,"request_permission",return_value=False) as request, \
             patch.object(w,"permissions_help") as help_dialog:
            w.go.click()
            request.assert_called_once()
            help_dialog.assert_called_once()
            self.assertIsNone(w.session)

    def test_trial_only_checks_updates(self):
        self.w.checked_update((["Mac 版 v1.1.1"],{"version":"1.1.1"}))
        self.assertIsNone(self.w.update_asset)
        self.assertEqual(self.w.update_link.text(),"查看更新")

    def test_caption_size_right_click_and_preview_independent_from_ocr(self):
        w=self.w
        layer=w.ontop
        layer.set_audio("News","新闻")
        layer.set_labels([Label("Live","直播",20,40,130,30)])
        size=layer.caption.data[3].pixelSize()
        picture_size=layer.rows[0].font.pixelSize()
        QTest.mouseClick(layer.caption,Qt.RightButton)
        editor=w.size_panel
        self.assertTrue(editor.isVisible())
        editor.slider.setValue(155)
        self.assertGreater(layer.caption.data[3].pixelSize(),size)
        self.assertEqual(layer.rows[0].font.pixelSize(),picture_size)
        self.assertEqual(editor.percent.text(),"155%")
        self.assertTrue(layer.bounds().contains(layer.caption.geometry()))
        editor.less.click()
        self.assertEqual(w.speech_percent,150)
        layer.clear_audio()
        self.assertTrue(layer.caption.isVisible())
        self.assertFalse(w.records)
        editor.done.click()
        self.assertFalse(layer.caption.isVisible())
        self.assertEqual(w.speech_percent,150)
        w.stop()
        w.go.click()
        self.assertEqual(w.ontop.speech_zoom,1.5)
        w.panel.font_size.click()
        editor.reset.click()
        self.assertEqual(w.speech_percent,100)
        w.stop()
        self.assertFalse(editor.isVisible())

    def test_size_editor_respects_hidden_layer_and_percent_limits(self):
        w=self.w
        w.show_audio.setChecked(False)
        w.size_btn.click()
        editor=w.size_panel
        editor.slider.setValue(300)
        self.assertEqual(w.speech_percent,200)
        editor.slider.setValue(10)
        self.assertEqual(w.speech_percent,50)
        self.assertFalse(w.ontop.caption.isVisible())
        w.show_audio.setChecked(True)
        self.assertTrue(w.ontop.caption.isVisible())
        self.assertGreater(editor.grab().toImage().pixelColor(18,18).alpha(),200)
        editor.done.click()
        self.assertFalse(w.ontop.caption.isVisible())

    def test_news_filter_default_and_all_text_option(self):
        self.assertTrue(self.w.session.news_only)
        self.w.stop()
        def choose_all(dialog):
            self.assertTrue(dialog.news_only.isChecked())
            dialog.news_only.click()
            return 1
        with patch.object(main.Settings,"exec",choose_all):
            self.w.settings()
        self.w.go.click()
        self.assertFalse(self.w.session.news_only)
