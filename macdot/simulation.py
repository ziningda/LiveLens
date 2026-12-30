"""End-to-end GUI self-test with memory-only generated inputs. No OS capture."""
from itertools import product
import io
from pathlib import Path
import threading
import time
import wave

from PySide6.QtCore import Qt, QPointF, QPoint, QRect, QEvent
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
import numpy as np
import soxr

from voice import render_local


class Fixture:
    def __init__(self, card):
        self.card = card
        self.closed = threading.Event()
        self.rect = None

    def start(self, index, rect, screen, sound, picture, samples, error, interval):
        assert index == 0 and screen
        self.rect = rect
        pic = self.card.resize(rect[2:])
        picture(pic)
        if sound:
            speech = render_local("Here is the latest news from London.", "en")
            with wave.open(io.BytesIO(speech)) as f:
                pcm = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32)/32768.
                self.sound = soxr.resample(pcm, f.getframerate(), 16000)
            def emit():
                padded = np.pad(self.sound, (0, 320 * 22))
                for i in range(0,len(padded)-319,320):
                    if self.closed.wait(.020):
                        return
                    samples(padded[i:i+320])
            threading.Thread(target=emit, daemon=True).start()

    def stop(self):
        self.closed.set()


def exercise(window, card, dest, report):
    assert window.testing and window.session is None
    app = QApplication.instance()
    def wait_for(condition, timeout=30):
        end = time.monotonic()+timeout
        while not condition() and time.monotonic()<end:
            app.processEvents()
            time.sleep(.01)
        assert condition(), (window.status.text(), window.test_error, list(window.records))
    def mouse(target, kind, point):
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        held = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
        app.sendEvent(target, QMouseEvent(kind, QPointF(target.mapFromGlobal(point)),
                                          QPointF(point), button, held, Qt.NoModifier))
        app.processEvents()

    window.test_source = source = Fixture(card)
    window.show()
    window.sound.setChecked(False)
    window.go.click()
    screen = app.primaryScreen().geometry()
    try:
        wait_for(lambda: any("live" in r[3].lower() for r in window.records))
        assert source.rect == screen.getRect()
        report["virtual_fullscreen"] = source.rect
    finally:
        window.stop()
    assert source.closed.is_set()
    wait_for(lambda: all(not t.is_alive() for t in window.retired), 5)
    window.clear_button.click()
    assert not window.records
    window.test_source = source = Fixture(card)
    window.sound.setChecked(True)
    window.choose.click()
    picker = window.picker
    w = min(1280,screen.width()-52, (screen.height()-64)*16//9)
    area = QRect(20,38,w,w*9//16)
    mouse(picker,QEvent.MouseButtonPress,area.topLeft())
    mouse(picker,QEvent.MouseMove,area.bottomRight())
    mouse(picker,QEvent.MouseButtonRelease,area.bottomRight())
    assert window.region == area
    window.go.click()
    layer,bar = window.ontop,window.panel
    try:
        wait_for(lambda: bool(layer.labels and layer.spoken and
                              any(r[2]=="语音" and "news" in r[3].lower() for r in window.records)))
        assert source.rect == area.getRect()
        assert len(layer.title_ids)==1 and "markets" in layer.labels[next(iter(layer.title_ids))].raw.lower()
        report["virtual_region"] = source.rect
        report["stream"] = [r[2:] for r in window.records]
        assert {r[2] for r in window.records} == {"标题","屏幕","语音"}
        assert not window.isVisible()
        layer.expire.stop()
        toggles=(window.show_title,window.show_screen,window.show_audio)
        bar_buttons=(bar.title_btn,bar.screen_btn,bar.audio_btn)
        report["combinations"]=[]
        for k,states in enumerate(product([False,True],repeat=3)):
            for i,desired in enumerate(states):
                control=(toggles if (k+i)%2 else bar_buttons)[i]
                if control.isChecked()!=desired:
                    control.click()
                assert toggles[i].isChecked()==bar_buttons[i].isChecked()==desired
            title,screen_text,audio=states
            expected=sum(title if i in layer.title_ids else screen_text for i in range(len(layer.labels)))
            assert len(layer.visible_labels())==expected and layer.caption.isVisible()==audio
            report["combinations"].append(states)
        cap=layer.caption
        center=layer.bounds().center()
        mouse(cap,QEvent.MouseButtonPress,cap.geometry().center())
        mouse(cap,QEvent.MouseMove,center)
        mouse(cap,QEvent.MouseButtonRelease,center)
        assert window.anchor is not None and (cap.geometry().center()-center).manhattanLength()<5
        mouse(cap,QEvent.MouseButtonDblClick,center)
        assert window.anchor is None
        report["drag_reset"]=True
        bar.eye.click()
        assert not layer.isVisible() and not cap.isVisible()
        bar.eye.click()
        assert layer.isVisible() and cap.isVisible()
        outside=screen.bottomRight()-QPoint(5,5)
        bar.poll_idle(bar.last_hover+3.1,outside)
        assert not bar.isVisible()
        bar.poll_idle(bar.last_hover+4, QPoint(screen.center().x(),1))
        assert bar.isVisible()
        bar.pin.click()
        bar.poll_idle(bar.last_hover+10,outside)
        assert bar.isVisible()
        bar.pin.click()
        bar.back.click()
        assert window.isVisible()
        report["bar_idle_pin_recall"]=True
        bar.grab().save(str(dest/"bar.png"))
        window.grab().save(str(dest/"records.png"))
        bar.stop_button.click()
        assert window.session is None and source.closed.is_set() and window.isVisible()
        wait_for(lambda: all(not t.is_alive() for t in window.retired), 5)
        window.test_export=dest/"synthetic.txt"
        window.save_button.click()
        exported=window.test_export.read_text(encoding="utf-8-sig")
        assert all(r[3] in exported and r[4] in exported for r in window.records)
        report["stopped_and_exported"]=len(window.records)
    finally:
        window.stop()
        window.hide()
