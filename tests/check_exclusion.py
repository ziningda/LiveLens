"""Validate the compositor with two solid-color test windows, no full-screen grabs."""
from pathlib import Path
import sys,time,ctypes
from ctypes import wintypes
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Qt,QRect
from PySide6.QtGui import QColor,QPainter
from overlay import physical,Overlay
from session import Label
from live_ocr import _screen
import mss
class Card(QWidget):
    def paintEvent(self,e):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor(28,136,104))
        p.end()
app=QApplication([])
s=app.primaryScreen()
w=Card(None,Qt.Tool|Qt.WindowStaysOnTopHint|Qt.FramelessWindowHint|Qt.WindowDoesNotAcceptFocus)
w.setAttribute(Qt.WA_ShowWithoutActivating)
center=s.geometry().center()
w.setGeometry(center.x()-100,center.y()-58,200,116)
w.show()
app.processEvents()
r=physical(s,w.geometry().translated(-s.geometry().topLeft()))
o=Overlay(s,r,1,False,255)
o.labels=[Label("Live","直播",0,0,r[2],r[3])]
assert o.open()
try:
    start=time.monotonic()
    while time.monotonic()-start<.32:
        app.processEvents()
        time.sleep(.01)
    x,y,width,height=r
    point=wintypes.POINT(x+width//2,y+height//2)
    u=ctypes.windll.user32
    u.WindowFromPoint.argtypes=[wintypes.POINT]
    u.WindowFromPoint.restype=wintypes.HWND
    assert u.WindowFromPoint(point)==int(w.winId()),'Mouse does not reach the card.'
    # The test samples a 32x24 rectangle entirely inside our own test card.
    with _screen((point.x-16,point.y-12,32,24)) as grab:
        im=grab()
        good=all(abs(c-t)<=3 for c,t in zip(im.getpixel((16,12)),(28,136,104)))
        assert good,'Translation window leaked into the source.'
        assert grab() is None
        print("Self-exclusion, input pass-through, physical crop, unchanged frame: PASS")
        o.set_anchor((.5,.5))
        o.enforce_exclusion=True
        o.set_audio('Voice','语音字幕')
        start=time.monotonic()
        while time.monotonic()-start<.24:
            app.processEvents()
            time.sleep(.01)
        assert u.WindowFromPoint(point)==int(o.caption.winId()),'Speech subtitle is not draggable.'
        assert grab() is None,'Caption visible to OCR.'
        assert u.WindowFromPoint(wintypes.POINT(x+12,y+12))==int(w.winId())
        o.set_layers(True,False)
        app.processEvents()
        assert u.WindowFromPoint(point)==int(w.winId()),'Hidden caption consumes mouse events.'
        print('Caption only hit test, hidden hit test, independent caption exclusion: PASS')
finally:
    o.hide()
    w.hide()

