"""Runs the streaming pipeline on generated fixtures without desktop/audio input."""
from pathlib import Path
import sys, os, time, wave
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from main import QApplication, STYLES, Main, Hotkeys, Settings, sample, live_ocr, QMessageBox, overlay
import live_audio
import numpy as np
import soxr
from contextlib import contextmanager
from PySide6.QtCore import Qt, QEvent, QPointF
from PySide6.QtGui import QMouseEvent


class StreamChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app=QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        app.setStyle("Fusion")
        app.setStyleSheet(STYLES)
        cls.app=app

    def spin(self, condition, timeout=75):
        deadline=time.monotonic()+timeout
        while not condition() and time.monotonic()<deadline:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(condition())

    def test_stream(self):
        window=Main(test=True)
        window.signals.event.connect(lambda serial,kind,data: print(round(time.monotonic(),2),kind,
            data if kind in ("status","error","spoken") else "",flush=True) if kind!="level" else None)
        window.hotkeys=Hotkeys(window.stop,window.toggle)
        self.app.installNativeEventFilter(window.hotkeys)
        window.devices()
        window.grab().save(str(ROOT/'ui.png'))
        settings=Settings(window)
        settings.grab().save(str(ROOT/'options.png'))
        window.sound.setChecked(False)
        self.assertFalse(window.voice.isEnabled())
        window.sound.setChecked(True)
        window.voice.setChecked(True)
        self.assertFalse(window.device.isEnabled())
        window.voice.setChecked(False)
        image=sample.to_pil(window.canvas.image)
        with wave.open(str(ROOT/'sample.wav')) as f:
            data=soxr.resample(np.frombuffer(f.readframes(f.getnframes()),"<i2").astype("float32")/32768.,f.getframerate(),16000)
        errors=[]
        @contextmanager
        def synthetic(rect):
            yield lambda:image
        def sound(stop,device,phrase,level,status,chunk,prepare=None):
            seg=live_audio.Phrases(16000,phrase,chunk,prepare)
            stamp=time.monotonic()
            for i in range(0,len(data)-319,320):
                level(seg.feed(data[i:i+320],stamp+i/16000))
            seg.finish()
            stop.wait(30)
        with patch.object(live_audio,"capture",sound), patch.object(live_ocr,"_screen",synthetic), patch.object(QMessageBox,'warning',lambda *a:errors.append(a[-1])):
            window.go.click()
            self.assertIsNotNone(window.session)
            try:
                self.spin(lambda:bool(errors) or bool(window.ontop and window.ontop.labels and window.ontop.spoken and any("news" in r[3].lower() for r in window.records if r[2]=="语音")))
                self.assertFalse(errors,errors)
                print("Hotkeys",len(window.hotkeys.handlers))
                print("Exclusion",overlay.exclude(window.ontop),overlay.exclude(window.panel))
                print("Frames",len(window.ontop.labels),"Spoken",window.ontop.spoken)
                print("Records",len(window.records))
                self.assertGreaterEqual(len(window.ontop.labels),8)
                self.assertIn("news",window.ontop.spoken[0].lower())
                self.assertGreaterEqual(len(window.records),7)
                window.ontop.grab().save(str(ROOT/'layer.png'))
                window.panel.grab().save(str(ROOT/'bar.png'))
                cap=window.ontop.caption
                self.assertTrue(cap.isVisible())
                window.panel.screen_btn.click()
                self.assertFalse(window.ontop.screen_visible)
                self.assertTrue(window.ontop.title_visible)
                self.assertEqual(len(window.ontop.visible_labels()),1)
                self.assertIn("markets", window.ontop.visible_labels()[0].raw.lower())
                window.panel.title_btn.click()
                self.assertFalse(window.ontop.visible_labels())
                window.panel.title_btn.click()
                self.assertTrue(cap.isVisible())
                window.panel.audio_btn.click()
                self.assertFalse(cap.isVisible())
                window.panel.locate.click()
                self.assertTrue(cap.isVisible())
                window.panel.screen_btn.click()
                self.assertTrue(window.ontop.screen_visible)
                start=cap.mapToGlobal(cap.rect().center())
                dest=window.ontop.bounds().center()
                for kind,point in [(QEvent.MouseButtonPress,start),(QEvent.MouseMove,dest),(QEvent.MouseButtonRelease,dest)]:
                    mouse=QMouseEvent(kind,QPointF(cap.mapFromGlobal(point)),QPointF(point),
                        Qt.NoButton if kind==QEvent.MouseMove else Qt.LeftButton,
                        Qt.NoButton if kind==QEvent.MouseButtonRelease else Qt.LeftButton,Qt.NoModifier)
                    self.app.sendEvent(cap,mouse)
                    self.app.processEvents()
                self.assertIsNotNone(window.anchor)
                self.assertLess((cap.geometry().center()-dest).manhattanLength(),4)
                self.assertTrue(overlay.exclude(cap))
                print("Dragged to",window.anchor)
                window.reset_btn.click()
                self.assertIsNone(window.anchor)
                window.panel.eye.click()
                self.assertFalse(window.ontop.isVisible())
                self.assertFalse(cap.isVisible())
                window.panel.eye.click()
                self.assertTrue(window.ontop.isVisible())
                self.assertTrue(cap.isVisible())
                window.panel.stop_button.click()
                self.assertIsNone(window.session)
                self.assertTrue(window.isVisible())
                window.grab().save(str(ROOT/'records.png'))
                self.spin(lambda:all(not t.is_alive() for t in window.retired),timeout=3)
            finally:
                window.close()

if __name__=="__main__":
    unittest.main()

