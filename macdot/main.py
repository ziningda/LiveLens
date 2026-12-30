"""映译 LiveLens Mac 版 · independent port of the v1.1.0 Qt interface."""
from __future__ import annotations
import os
import sys
import time
import html
from pathlib import Path
import threading
import traceback
import json
from collections import deque
import wave

if __name__=="__main__" and getattr(sys, "frozen", False):
    # Divert Python's resource tracker before Qt or the inference libraries load.
    import multiprocessing
    multiprocessing.freeze_support()

if not getattr(sys, "frozen", False):
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "macdot"), str(root), str(root / "src")]

import mac_updates as updates
upgrade = update_download = updates
VERSION = updates.VERSION
if __name__=="__main__" and len(sys.argv)==4 and sys.argv[1]=="--apply-update":
    sys.exit(upgrade.worker(sys.argv[2],sys.argv[3]))

os.environ["ORT_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ.setdefault("OMP_NUM_THREADS","4")
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")

from PySide6.QtCore import Qt, Signal, QObject, QTimer, QRectF, QSettings
from PySide6.QtGui import QIcon, QPainter, QPixmap, QColor, QPen, QPainterPath, QCursor
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QCheckBox, QComboBox, QVBoxLayout, QHBoxLayout, QFormLayout,
    QFrame, QSizePolicy, QDialog, QMessageBox, QSystemTrayIcon, QMenu,
    QTextBrowser, QTabWidget, QFileDialog, QProgressBar, QScrollArea, QProgressDialog, QSlider
)
import sample
import overlay
from session import Options, Session, translate_frame
from news_filter import NewsFilter
from engines import Translator, Speech, LANGUAGES
import live_ocr
import capture
from hotkeys import Hotkeys
from voice import Reader
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl



STYLES = """
QWidget {color:#17263c; font-family:"PingFang SC"; font-size:14px;}
QWidget#window, QDialog { background:#f2f5fa; }
QFrame#panel {background:white; border:1px solid #dfe5ee; border-radius:16px;}
QLabel#heading {font-size:21px; font-weight:700; letter-spacing:1px;}
QLabel#brand {font-size:17px; font-weight:600; color:#29426d;}
QLabel#section {font-size:16px; font-weight:700;}
QLabel#small {font-size:12px; color:#617189;}
QLabel#badge {color:#077454;background:#dff4ec;font-size:12px;font-weight:600;border-radius:12px;padding:5px 12px;}
QLabel#link {color:#2856dc;font-size:13px; font-weight:600;}
QLabel#status {color:#485c76;font-size:13px;}
QFrame#rule {background:#e8edf3; max-height:1px; min-height:1px;}
QPushButton,QComboBox {border:1px solid #d8dfe9;background:#fff;border-radius:8px;padding:0 12px;min-height:36px;}
QComboBox {padding-left:10px;padding-right:8px;}
QComboBox::drop-down {border:0;width:22px;}
QComboBox QAbstractItemView {background:white; padding:3px;border:1px solid #ccd7e6;selection-background-color:#e5efff;selection-color:#1f4fd3;outline:0;}
QPushButton:hover,QComboBox:hover {border-color:#6894ec;background:#f4f8ff;}
QPushButton:pressed {background:#e8efff;}
QPushButton:disabled, QComboBox:disabled, QCheckBox:disabled {background:#f5f7fa;color:#95a2b5;}
QPushButton#primary {background:#2856dc;color:white;font-size:16px;font-weight:600;border:none;min-height:47px;border-radius:10px;}
QPushButton#primary:hover {background:#1f46c1;}
QPushButton#primary:disabled {background:#849adb;}
QPushButton#light {background:#eaf0ff;color:#214ecf;font-weight:600;border:none;min-height:34px;font-size:13px;}
QPushButton#light:hover {background:#dce7ff;}
QPushButton#textbtn {background:transparent;color:#2b55c3;min-height:28px;border:0;padding:0 2px;font-size:13px;}
QPushButton#textbtn:disabled {color:#9eaac0;}
QCheckBox {spacing:8px;font-weight:600;min-height:24px;}
QCheckBox::indicator {width:17px;height:17px;}
QProgressBar {background:#e5ebf3;border:0;border-radius:3px;max-height:6px;}
QProgressBar::chunk {background:#0cb698;border-radius:3px;}
QTabWidget::pane {border:0;}
QTabBar::tab {background:transparent;color:#728097;font-weight:600;font-size:15px;padding:3px 6px 11px 6px;margin-right:20px;border-bottom:2px solid transparent;}
QTabBar::tab:selected {color:#224fd4;border-color:#2856dc;}
QTextBrowser {background:#f7f9fc; border:0;border-radius:8px;padding:6px;}
QScrollArea {background:transparent; border:0;}
QMenu {background:white;border:1px solid #dfe3eb;padding:5px;}
QMenu::item {padding:6px 20px;}
QMenu::item:selected {background:#e8efff;}
QFrame#bar { background:#0c1a2b; border-radius:10px; border:1px solid #33455a; }
QFrame#bar QLabel { color:#f2f7ff; font-size:12px; font-weight:600; }
QFrame#bar QPushButton { color:white; background:#24374e; height:26px; min-height:26px; padding:0 9px; border:0; border-radius:6px; font-size:12px; }
QFrame#bar QPushButton:hover { background:#415675; }
QFrame#bar QPushButton#layer {padding:0 8px; background:#253448; color:#d1dae4;}
QFrame#bar QPushButton#layer:checked {background:#14554f; color:#aeffeb;}
QFrame#bar QPushButton#layer:hover {border:1px solid #65d9c7;}
QFrame#bar QPushButton#pin:checked {background:#14554f; color:#aeffeb;}
QFrame#bar QPushButton:disabled {color:#8394a9;}
QFrame#bar QPushButton#stop { background:#bd3545; }
QFrame#sizing {background:#102139; border:1px solid #36506b; border-radius:14px;}
QFrame#sizing QLabel {color:#f1f6ff; font-size:14px; font-weight:600;}
QFrame#sizing QLabel#percent {color:#78f6da; font-size:16px;}
QFrame#sizing QPushButton {background:#263e5b; color:white; border:0; min-height:28px;
                            border-radius:7px; padding:0 10px; font-size:13px;}
QFrame#sizing QPushButton:hover {background:#375678;}
QFrame#sizing QPushButton#done {background:#85eed8; color:#102139; font-weight:600;}
QFrame#sizing QSlider::groove:horizontal {background:#455971; height:5px; border-radius:2px;}
QFrame#sizing QSlider::sub-page:horizontal {background:#62d9c1; border-radius:2px;}
QFrame#sizing QSlider::handle:horizontal {width:18px; background:white; border-radius:9px; margin:-7px 0;}
"""

def label(s, kind=""):
    w=QLabel(s)
    w.setObjectName(kind)
    w.setTextFormat(Qt.PlainText)
    return w


def button(s, slot, kind=""):
    w=QPushButton(s)
    w.setObjectName(kind)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(slot)
    return w


def row(*widgets, gap=9):
    layout=QHBoxLayout()
    layout.setSpacing(gap)
    for w in widgets:
        if w is None:
            layout.addStretch()
        elif isinstance(w,(QVBoxLayout,QHBoxLayout)):
            layout.addLayout(w)
        else:
            layout.addWidget(w)
    return layout


def make_panel(margin=20, gap=12):
    w=QFrame()
    w.setObjectName("panel")
    l=QVBoxLayout(w)
    l.setContentsMargins(margin,margin,margin,margin)
    l.setSpacing(gap)
    return w,l


def rule():
    f=QFrame()
    f.setObjectName("rule")
    return f


class Choice(QComboBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#66748a"),1.5,Qt.SolidLine,Qt.RoundCap))
        x,y=self.width()-15,self.height()//2
        p.drawLine(x-4,y-2,x,y+2)
        p.drawLine(x,y+2,x+4,y-2)
        p.end()


class Option(QCheckBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        color="#2856dc" if self.isChecked() else "#acb9cc"
        p.setBrush(QColor(color if self.isEnabled() else "#c0cbdb"))
        p.translate(0,(self.height()-18)//2)
        p.drawRoundedRect(0,0,18,18,4,4)
        if self.isChecked():
            p.setPen(QPen(Qt.white,2,Qt.SolidLine,Qt.RoundCap))
            p.drawLine(4,9,8,13)
            p.drawLine(8,13,14,5)
        else:
            p.setBrush(Qt.white)
            p.drawRoundedRect(1,1,16,16,3,3)
        p.end()


def combo(options, current=None):
    w=Choice()
    w.setMaxVisibleItems(11)
    w.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
    for value,text in options:
        w.addItem(text,value)
    i=w.findData(current)
    if i>=0:
        w.setCurrentIndex(i)
    return w


def checked(text, default=True):
    w=Option(text)
    w.setChecked(default)
    w.setCursor(Qt.PointingHandCursor)
    return w


class Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.image=sample.newscard()
        self.labels=[]
        self.title_ids=set()
        self.title_on=self.screen_on=self.audio_on=True
        self.sample_speech=None
        self.speech_zoom=1.
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)

    def paintEvent(self,e):
        p=QPainter(self)
        try:
            p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
            s=min(self.width()/1280,self.height()/720)
            p.translate((self.width()-s*1280)/2,(self.height()-s*720)/2)
            p.scale(s,s)
            path=QPainterPath()
            path.addRoundedRect(QRectF(0,0,1280,720),22,22)
            p.setClipPath(path)
            p.drawImage(0,0,self.image)
            if self.labels:
                shown=overlay.visible_indices(self.labels,self.title_ids,self.title_on,self.screen_on)
                overlay.render(p,1280,720,self.labels,self.sample_speech if self.audio_on else None,
                               opacity=255,shown=shown,speech_zoom=self.speech_zoom)
        finally:
            p.end()


class SpeechSize(QFrame):
    """A nonactivating panel so a drag never takes a fullscreen video off screen."""
    overlay_order = 4
    dismissed = Signal()

    def __init__(self, percent, changed):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setObjectName("sizing")
        self.setWindowTitle("语音字幕大小")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(338)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(16,14,16,14)
        layout.setSpacing(8)
        self.percent=label("", "percent")
        layout.addLayout(row(label("语音字幕大小"),None,self.percent))
        self.slider=QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("语音字幕字号百分比")
        self.slider.setRange(50,200)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.slider.setFixedHeight(29)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.less=button("−",lambda:self.slider.setValue(self.slider.value()-5))
        self.more=button("＋",lambda:self.slider.setValue(self.slider.value()+5))
        self.less.setAccessibleName("减小字号")
        self.more.setAccessibleName("增大字号")
        layout.addLayout(row(self.less,self.slider,self.more))
        self.example=label("新闻直播")
        self.example.setAlignment(Qt.AlignCenter)
        self.example.setFixedHeight(60)
        layout.addWidget(self.example)
        self.reset=button("恢复默认",lambda:self.slider.setValue(100))
        self.done=button("完成",self.hide,"done")
        layout.addLayout(row(self.reset,None,self.done))
        self.slider.setValue(percent)
        self.preview(percent)
        self.slider.valueChanged.connect(self.preview)
        self.slider.valueChanged.connect(changed)

    def preview(self,percent):
        self.percent.setText(f"{percent}%")
        self.example.setStyleSheet(f"color:#78f6da;font-size:{round(percent*.21)}px;background:#071421;border-radius:8px")
        self.less.setEnabled(percent>50)
        self.more.setEnabled(percent<200)

    def present(self, control):
        self.adjustSize()
        bounds=control.screen().availableGeometry()
        box=control.frameGeometry() if control.isWindow() else control.rect().translated(control.mapToGlobal(control.rect().topLeft()))
        x=box.center().x()-self.width()//2
        y=box.bottom()+14
        if y+self.height()>bounds.bottom():
            y=box.top()-self.height()-14
        self.move(max(bounds.left()+5,min(x,bounds.right()-self.width()-5)),
                  max(bounds.top()+5,min(y,bounds.bottom()-self.height()-5)))
        self.show()
        return overlay.exclude(self)

    def hideEvent(self,event):
        super().hideEvent(event)
        self.dismissed.emit()

    def paintEvent(self,event):
        # A translucent top-level tool has no reliable style-sheet backing on Cocoa.
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor("#102139"))
        p.setPen(QPen(QColor("#36506b"),1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),14,14)
        p.end()


class Bar(QFrame):
    overlay_order = 3
    exclusion_failed=Signal()

    def __init__(self, stop, toggle, show_main):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setObjectName("bar")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.clock=label("00:00")
        self.level=QProgressBar()
        self.level.setTextVisible(False)
        self.level.setFixedWidth(41)
        self.level.setValue(0)
        def switch(name):
            btn=QPushButton()
            btn.setObjectName("layer")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setAccessibleName(name)
            btn.setToolTip(f"显示或隐藏{name}，识别和记录继续运行")
            btn.toggled.connect(lambda on:btn.setText(name+(" 开" if on else " 关")))
            btn.setChecked(True)
            return btn
        self.title_btn=switch("标题字幕")
        self.title_btn.setToolTip("切换新闻主标题。分类不准时可在面板里框选标题区域。")
        self.screen_btn=switch("屏幕字幕")
        self.screen_btn.setToolTip("切换标题以外的画面文字，如姓名、侧栏和滚动新闻。")
        self.audio_btn=switch("语音字幕")
        self.locate=QPushButton("定位")
        self.font_size=QPushButton("字号")
        self.font_size.setToolTip("拖动滑块调整语音字幕大小，也可右键点语音字幕")
        self.font_size.setCursor(Qt.PointingHandCursor)
        self.locate.setCursor(Qt.PointingHandCursor)
        self.locate.setToolTip("显示可拖动的语音字幕，双击字幕可恢复自动位置")
        self.eye=button("看原文",toggle)
        self.stop_button=button("停止",lambda:stop(),"stop")
        self.back=button("面板",show_main)
        self.pin=QPushButton("固定")
        self.pin.setObjectName("pin")
        self.pin.setCheckable(True)
        self.pin.setCursor(Qt.PointingHandCursor)
        self.pin.setToolTip("固定控制条使其常驻，取消固定后鼠标离开 3 秒自动隐藏")
        self.pin.toggled.connect(self.pin_changed)
        self.msg=label("准备中")
        self.msg.setStyleSheet("color:#70e6cd;")
        self.setLayout(row(self.clock,self.level,self.msg,self.title_btn,self.screen_btn,self.audio_btn,
                           self.font_size,self.locate,self.eye,self.back,self.pin,self.stop_button,gap=6))
        self.layout().setContentsMargins(12,6,6,6)
        self.setToolTip("拖动调整位置  ·  ⌃⌥⌘S 停止  ·  ⌃⌥⌘T 显示或隐藏译文")
        self.delta=None
        self.monitor=None
        self.last_hover=time.monotonic()
        self.tracking=False
        self.enforce_exclusion=False
        self.idle_timer=QTimer(self)
        self.idle_timer.setInterval(120)
        self.idle_timer.timeout.connect(self.poll_idle)

    def start_tracking(self,screen,enforce_exclusion):
        self.monitor=screen
        self.enforce_exclusion=enforce_exclusion
        self.tracking=True
        self.last_hover=time.monotonic()
        if not self.pin.isChecked():
            self.idle_timer.start()

    def stop_tracking(self):
        self.tracking=False
        self.idle_timer.stop()
        self.delta=None

    def pin_changed(self,pinned):
        self.pin.setText("已固定" if pinned else "固定")
        self.last_hover=time.monotonic()
        if pinned:
            self.idle_timer.stop()
            self.reveal()
        elif self.tracking:
            self.idle_timer.start()

    def reveal(self,now=None):
        if not self.tracking:
            return
        self.last_hover=time.monotonic() if now is None else now
        if self.isVisible():
            return
        self.show()
        if not overlay.exclude(self) and self.enforce_exclusion:
            self.stop_tracking()
            self.hide()
            self.exclusion_failed.emit()

    def poll_idle(self,now=None,cursor=None):
        if not self.tracking or self.pin.isChecked():
            return
        now=time.monotonic() if now is None else now
        cursor=QCursor.pos() if cursor is None else cursor
        if self.delta is not None or any(b.isDown() for b in self.findChildren(QPushButton)):
            self.last_hover=now
            return
        g=self.monitor.geometry()
        top=(g.top()<=cursor.y()<g.top()+8 and abs(cursor.x()-g.center().x())<=min(180,g.width()//4))
        if self.frameGeometry().contains(cursor) or top:
            if self.isVisible() or QApplication.mouseButtons()==Qt.NoButton:
                self.reveal(now)
        elif self.isVisible() and now-self.last_hover>=3.0:
            self.hide()

    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(12,26,43,248))
        p.setPen(QPen(QColor("#354c62"),1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),10,10)
        p.end()

    def mousePressEvent(self,e):
        self.delta=e.globalPosition().toPoint()-self.pos()
    def mouseMoveEvent(self,e):
        if self.delta is not None:
            point=e.globalPosition().toPoint()-self.delta
            g=(self.monitor or self.screen()).geometry()
            self.move(max(g.left(),min(g.right()+1-self.width(),point.x())),
                      max(g.top(),min(g.bottom()+1-self.height(),point.y())))
    def mouseReleaseEvent(self,e):
        self.delta=None
        self.last_hover=time.monotonic()


class Signals(QObject):
    event=Signal(int,str,object)
    checked=Signal(object)
    upgrading=Signal(str,int)
    prepared=Signal(object,object)


class Settings(QDialog):
    def __init__(self,main):
        super().__init__(main)
        self.setWindowTitle("翻译选项")
        self.setMinimumWidth(410)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(22,18,22,20)
        layout.setSpacing(12)
        layout.addWidget(label("识别与显示","section"))
        form=QFormLayout()
        form.setVerticalSpacing(11)
        self.opts={}
        def add(key,title,items):
            widget=combo(items,main.options[key])
            self.opts[key]=widget
            form.addRow(title,widget)
        add("speed","画面扫描间隔",[(.32,"0.32 秒  ·  滚动新闻"),(.48,"0.48 秒  ·  标准"),(.85,"0.85 秒  ·  低占用")])
        add("model","语音识别", [("tiny","快速   Tiny"),("base","均衡   Base"),("small","精细   Small  ·  较慢")])
        add("chunk","最长语音分段",[(2.5,"2.5 秒"),(3.6,"3.6 秒"),(5.,"5 秒")])
        add("zoom","画面译文字号",[(.88,"较小"),(1.,"标准"),(1.2,"较大"),(1.4,"特大")])
        add("opacity","字幕底色",[(255,"黑色实底"),(238,"轻微透明"),(206,"半透明")])
        layout.addLayout(form)
        self.news_only=checked("只翻译新闻字幕条、角标、人名和标注",main.news_only)
        self.news_only.setToolTip("默认开启。关闭后将翻译选区内所有可识别的文字，包括背景文字。")
        layout.addWidget(self.news_only)
        self.dual=checked("语音字幕同时显示原文",main.dual)
        self.bar=checked("显示可拖动的悬浮控制条",main.use_bar)
        self.auto_hide=checked("鼠标离开悬浮控制条 3 秒后自动隐藏",main.auto_hide)
        self.auto_main=checked("翻译中，鼠标离开主面板 3 秒后自动隐藏",main.auto_main)
        if not main.hotkeys or len(main.hotkeys.handlers)<2 or not main.tray:
            self.bar.setChecked(True)
            self.bar.setEnabled(False)
        layout.addWidget(self.dual)
        layout.addWidget(self.bar)
        self.auto_hide.setEnabled(self.bar.isChecked())
        self.bar.toggled.connect(self.auto_hide.setEnabled)
        layout.addWidget(self.auto_hide)
        layout.addWidget(self.auto_main)
        note=label("移回控制条原位置或屏幕顶部中央即可唤出。\n点「固定」让控制条常驻，点「面板」可重新打开主面板。","small")
        layout.addWidget(note)
        self.auto_update=checked("每天自动检查 Mac 版更新",main.auto_update)
        layout.addLayout(row(self.auto_update,None,button("立即检查",main.check_now,"textbtn")))
        self.update_info=label(main.update_text,"small")
        self.update_info.setWordWrap(True)
        main.update_message.connect(self.update_info.setText)
        layout.addWidget(self.update_info)
        self.install=button("一键升级", self.install_update,"light")
        self.install.setEnabled(main.update_asset is not None)
        main.update_message.connect(self.refresh_upgrade)
        layout.addLayout(row(self.install,button("查看 Mac 版发布记录",main.open_release,"textbtn")))
        self.owner=main
        layout.addLayout(row(None,button("取消",self.reject),button("确定",self.accept,"light")))

    def refresh_upgrade(self,*args):
        self.install.setEnabled(self.owner.update_asset is not None and not self.owner.checking)

    def install_update(self):
        self.accept()
        QTimer.singleShot(0,self.owner.offer_upgrade)


class Main(QWidget):
    update_message=Signal(str)
    def __init__(self, test=False):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("映译 LiveLens Mac 版 v"+VERSION)
        self.signals=Signals()
        self.signals.event.connect(self.handle)
        self.signals.checked.connect(self.checked_update)
        self.signals.upgrading.connect(self.upgrade_progress)
        self.signals.prepared.connect(self.upgrade_ready)
        self.update_asset=None
        self.upgrade_dialog=None
        self.upgrade_cancel=None
        self.log_dirty=False
        self.checking=False
        self.auto_update=True
        self.last_check=0
        self.new_version=""
        try:
            self.ocr_version=(live_ocr._DATA.parent/"version.txt").read_text("utf8").strip()
            updates.version_tuple(self.ocr_version)
        except (OSError,ValueError):
            self.ocr_version="0.0.0"
        self.update_text=f"程序 v{VERSION}  ·  识别包 v{self.ocr_version}  ·  Mac 版，检查更新后手动下载"
        self.reader=Reader()
        self.serial=0
        self.session=None
        self.retired=[]
        self.region=None
        self.title_area=None
        self.title_picker=None
        self.dual=self.use_bar=True
        self.news_only=True
        self.speech_percent=100
        self.size_panel=None
        self.auto_hide=self.auto_main=True
        self.main_hover=time.monotonic()
        self.options=dict(speed=.48,chunk=3.6,model="base",opacity=255,zoom=1.)
        self.testing=test
        self.test_source=None
        self.test_export=None
        self.test_error=None
        self.prefs=None
        self.anchor=None
        if not test:
            self.prefs=QSettings(QSettings.NativeFormat,QSettings.UserScope,
                                "com.ziningda.LiveLens.macdot", "LiveLensMacDot")
            self.auto_update=self.prefs.value("updates/automatic",True,type=bool)
            try:
                self.last_check=int(self.prefs.value("updates/last",0))
            except (ValueError,TypeError):
                pass
            self.auto_hide=self.prefs.value("controls/autoHide",True,type=bool)
            self.auto_main=self.prefs.value("controls/autoMain",True,type=bool)
            try:
                self.speech_percent=max(50,min(200,int(self.prefs.value("voice/sizePercent",100))))
            except (TypeError,ValueError):
                self.speech_percent=100
            try:
                values=tuple(float(self.prefs.value("subtitle/"+axis)) for axis in ("x","y"))
                if all(0 <= value <= 1 for value in values):
                    self.anchor=values
            except (TypeError, ValueError):
                pass
        self.busy=False
        self.records=deque(maxlen=3000)
        self.panel=None
        self.ontop=None
        self.seen=set()
        self.hotkeys=Hotkeys(self.stop,self.toggle) if not test else None
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.setInterval(500)
        self.tray=None
        if not test and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray=QSystemTrayIcon(QApplication.windowIcon(), self)
            self.tray.setToolTip("映译 LiveLens Mac 版")
            menu=QMenu(self)
            menu.addAction("打开面板",self.restore)
            self.recall=menu.addAction("唤出悬浮控制条",self.recall_bar)
            self.recall.setEnabled(False)
            menu.addAction("显示 / 隐藏译文",self.toggle)
            menu.addAction("停止翻译",lambda:self.stop())
            menu.addSeparator()
            menu.addAction("退出",self.close)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda why:self.restore() if why in (QSystemTrayIcon.Trigger,QSystemTrayIcon.DoubleClick) else None)
            self.tray.show()
        self.build()
        self.refresh()
        if not test:
            self.update_timer=QTimer(self)
            self.update_timer.timeout.connect(self.check_if_due)
            self.update_timer.start(3600000)
            QTimer.singleShot(5000,self.check_if_due)
        area=QApplication.primaryScreen().availableGeometry()
        self.resize(min(970,area.width()-16), min(636,area.height()-20))
        self.setMinimumWidth(min(800,area.width()-16))
        QApplication.instance().screenRemoved.connect(self.screens_changed)
        QApplication.instance().screenAdded.connect(self.screens_changed)

    def build(self):
        base=QVBoxLayout(self)
        base.setSpacing(15)
        base.setContentsMargins(22,17,22,15)
        icon=QLabel()
        icon.setPixmap(QPixmap.fromImage(sample.mark()).scaled(38,38,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        available=live_ocr.bundled_languages()
        badge=label(f"本地离线   ·   {len(available)} 种识别语言","badge")
        badge.setToolTip("内置画面文字识别包\n"+"、".join(LANGUAGES[c] for c in available if c in LANGUAGES))
        self.keep_main=button("固定面板", self.pin_main, "textbtn")
        self.keep_main.setCheckable(True)
        self.keep_main.setToolTip("翻译中，固定面板可防止鼠标离开 3 秒后自动收起")
        self.keep_main.setChecked(not self.auto_main)
        self.keep_main.hide()
        self.update_link=button("发现新版本",self.offer_upgrade,"textbtn")
        self.update_link.hide()
        top=row(icon,label("映译","heading"),label("LiveLens Mac 版","brand"),label("v"+VERSION,"small"),None,
                self.keep_main,button("译文对比",self.open_comparison,"textbtn"),self.update_link,badge,gap=11)
        base.addLayout(top)
        content=QWidget()
        content.setMinimumHeight(456)
        body=QHBoxLayout(content)
        body.setSpacing(17)
        body.setContentsMargins(0,0,0,0)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        content.setAutoFillBackground(False)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        base.addWidget(scroll,1)

        self.lpanel,left=make_panel(19,10)
        self.lpanel.setFixedWidth(338)
        body.addWidget(self.lpanel)
        self.advanced=button("更多选项", self.settings,"textbtn")
        left.addLayout(row(label("翻译设置","section"),None,self.advanced))
        self.source=combo([("auto","自动识别")]+list(LANGUAGES.items()),"en")
        self.target=combo(LANGUAGES.items(),"zh")
        self.source.setAccessibleName("原文语言")
        self.source.setToolTip("建议直接选直播语种，画面使用内置的 30 种离线识别包。\n自动识别主要适合中英画面，语音会自动检测语种。")
        self.target.setAccessibleName("译文语言")
        self.target.currentIndexChanged.connect(self.reset_sample)
        arrow=label("→","link")
        pair=row(self.source,arrow,self.target)
        pair.setStretch(0,1)
        pair.setStretch(2,1)
        left.addLayout(pair)
        left.addWidget(rule())
        self.picture=checked("画面文字")
        self.choose=button("框选视频",self.pick,"textbtn")
        self.picture.toggled.connect(self.refresh)
        left.addLayout(row(self.picture,None,self.choose))
        self.monitors=combo([])
        self.relist()
        self.monitors.currentIndexChanged.connect(self.screen_chosen)
        self.monitors.setToolTip("选择整块显示器，或点击「框选视频」仅识别指定区域。")
        left.addWidget(self.monitors)
        left.addWidget(rule())
        self.sound=checked("直播声音")
        self.sound.toggled.connect(self.refresh)
        self.voice=checked("朗读译文",False)
        self.voice.setToolTip("本机合成并播放语音译文，排除本程序播放的声音。")
        self.voice.toggled.connect(self.refresh)
        left.addLayout(row(self.sound,None,self.voice))
        self.device=combo([(None,"系统播放声音（排除映译）")])
        self.device.setToolTip("读取所有应用的系统播放声音，排除本程序。不会使用麦克风。")
        self.dinput=button("权限",self.permissions_help,"textbtn")
        self.dinput.setFixedWidth(37)
        sound_row=row(self.device,self.dinput)
        sound_row.setStretch(0,1)
        left.addLayout(sound_row)
        self.note=label("","small")
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(36)
        left.addWidget(self.note)
        left.addWidget(rule())
        self.show_title=checked("标题字幕")
        self.show_screen=checked("屏幕字幕")
        self.show_audio=checked("语音字幕")
        self.show_title.setToolTip("画面上的新闻主标题。默认自动判断，也可以框选标题区域。")
        self.show_screen.setToolTip("新闻条、姓名、地点、角标和画面标注。默认忽略背景中的零散文字。")
        self.show_audio.setToolTip("只切换语音字幕的显示，语音识别和朗读保持不变")
        self.reset_btn=button("语音复位",self.reset_caption,"textbtn")
        self.size_btn=button("语音字号",lambda:self.show_size(self.size_btn),"textbtn")
        self.size_btn.setToolTip("拖动滑块调节语音字幕大小。也可右键点视频上的语音字幕。")
        self.reset_btn.setToolTip("清除手动位置，语音字幕自动避开画面文字")
        self.choose_title=button("框选标题",self.pick_title,"textbtn")
        self.choose_title.setToolTip("在直播画面中框选主标题所在区域，其余文字归入屏幕字幕")
        self.reset_title=button("自动判定",lambda:self.apply_title_area(None),"textbtn")
        self.reset_title.setToolTip("取消框选，恢复自动识别新闻标题")
        self.show_title.toggled.connect(self.change_layers)
        self.show_screen.toggled.connect(self.change_layers)
        self.show_audio.toggled.connect(self.change_layers)
        left.addLayout(row(self.show_title,None,self.show_screen,None,self.show_audio,gap=4))
        left.addLayout(row(self.choose_title,self.reset_title,None,self.size_btn,self.reset_btn,gap=9))
        left.addStretch()
        self.go=button("开始翻译",self.start_stop,"primary")
        left.addWidget(self.go)

        right,stack=make_panel(19,5)
        body.addWidget(right,1)
        self.tabs=QTabWidget()
        stack.addWidget(self.tabs)
        intro=QWidget()
        layout=QVBoxLayout(intro)
        layout.setContentsMargins(0,11,0,0)
        layout.setSpacing(10)
        self.canvas=Canvas()
        self.canvas.speech_zoom=self.speech_percent/100.
        layout.addWidget(self.canvas,1)
        self.sample_title=label("英文新闻示例","status")
        self.demo=button("试译整幅画面",self.preview,"light")
        layout.addLayout(row(self.sample_title,None,self.demo))
        layout.addWidget(rule())
        helper=label("语音字幕可拖动，双击复位，右键调字号。顶部中央可唤出控制条。\n新闻字幕默认过滤背景英文。按住 ⌥ 拖动或双击可调整画面译文。","small")
        helper.setWordWrap(True)
        helper.setMinimumHeight(36)
        layout.addWidget(helper)
        self.tabs.addTab(intro,"试译预览")
        records=QWidget()
        h=QVBoxLayout(records)
        h.setSpacing(8)
        h.setContentsMargins(0,11,0,0)
        self.log=QTextBrowser()
        self.log.setPlaceholderText("开始后，这里会按时间显示画面文字和语音的原文与译文。")
        self.log.document().setMaximumBlockCount(610)
        self.log.setOpenLinks(False)
        self.log.setOpenExternalLinks(False)
        h.addWidget(self.log)
        self.clear_button=button("清空",self.clear_log,"textbtn")
        self.save_button=button("导出双语记录",self.save_log,"light")
        self.count=label("0 条","small")
        h.addLayout(row(self.count,None,self.clear_button,self.save_button))
        self.tabs.addTab(records,"翻译记录")
        self.clear_log()
        self.status=label("就绪","status")
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        shortcuts=label("停止  ⌃⌥⌘S     ·     切换原文  ⌃⌥⌘T","small")
        if self.hotkeys and len(self.hotkeys.handlers)<2:
            shortcuts.setText("快捷键有冲突，请使用悬浮控制条")
        base.addLayout(row(self.status,shortcuts))
        self.status.setText("就绪  ·  仅在开始后读取所选画面和声音")

    def permissions_help(self):
        box=QMessageBox(self)
        box.setWindowTitle("映译 · 系统权限")
        box.setText("仅在开始翻译时需要屏幕与系统音频录制权限。")
        box.setInformativeText("请在“系统设置 → 隐私与安全性 → 屏幕与系统音频录制”中允许本机的映译 LiveLens Mac 版。授权后如系统提示，请退出并重新打开应用。试译示例无需授权。")
        go=box.addButton("打开系统设置",QMessageBox.ActionRole)
        box.addButton("返回",QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton()==go:
            QDesktopServices.openUrl(QUrl("x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"))

    def authorize(self, opt, region):
        sources=[]
        if opt.screen:
            x,y,w,h=opt.rect
            sources.append(f"主屏幕框选区域  ({x}, {y})  {w} × {h}" if region is not None
                           else f"整个主屏幕  {w} × {h}，包括可见的其他窗口")
        if opt.audio:
            sources.append("所有应用的系统播放声音，排除映译自身，不使用麦克风")
        if not sources:
            return False
        box=QMessageBox(self)
        box.setWindowTitle("映译 · 确认翻译来源")
        box.setText("确认你有权翻译以下内容")
        details="\n".join("• "+s for s in sources)
        if opt.audio and region is not None and opt.screen:
            details+="\n框选仅限制画面范围，系统声音不受框选限制。"
        elif opt.audio and not opt.screen:
            x,y,w,h=opt.rect
            area=f"框选区域  ({x}, {y})  {w} × {h}" if region is not None else "主屏幕"
            details+=f"\n语音字幕显示在{area}内。不读取画面，显示范围不限制系统声音。"
        details+="\n\n仅本机处理，不保存或上传录音录屏。字幕开关只影响显示，停止后结束采集。"
        box.setInformativeText(details)
        begin=box.addButton("允许并开始",QMessageBox.AcceptRole)
        cancel=box.addButton("取消",QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        if box.clickedButton()!=begin:
            return False
        if not (capture.has_permission() or capture.request_permission()):
            self.permissions_help()
            return False
        return True

    def set_status(self,s,details=None):
        self.status.setText(s)
        self.status.setToolTip(details or s)

    def pin_main(self, pinned):
        self.auto_main=not pinned
        self.main_hover=time.monotonic()
        self.keep_main.setText("取消固定" if pinned else "固定面板")
        self.set_auto_hide(self.auto_hide)

    def refresh(self):
        self.keep_main.setChecked(not self.auto_main)
        self.keep_main.setText("固定面板" if self.auto_main else "取消固定")
        self.keep_main.setVisible(self.session is not None)
        paused=self.session is None and not self.busy
        a,b=self.picture.isChecked(),self.sound.isChecked()
        self.show_title.setEnabled(a and not self.busy)
        self.choose_title.setEnabled(a and not self.busy)
        self.reset_title.setEnabled(a and self.title_area is not None and not self.busy)
        self.show_screen.setEnabled(a and not self.busy)
        self.show_audio.setEnabled(b and not self.busy)
        self.reset_btn.setEnabled(self.anchor is not None and not self.busy)
        voice=self.voice.isChecked() and b
        for w in (self.picture,self.sound,self.source,self.target,self.advanced):
            w.setEnabled(paused)
        for w in (self.monitors,self.choose):
            w.setEnabled((a or b) and paused)
            w.setToolTip("选择全屏或框选视频，限定文字识别和字幕显示范围。" if a else
                         "选择语音字幕的显示范围。只翻译声音时不读取画面。")
        self.voice.setEnabled(b and paused)
        self.device.setEnabled(b and paused and not voice)
        self.dinput.setEnabled(paused)
        self.go.setEnabled(not self.busy and (a or b))
        self.demo.setEnabled(paused)
        self.go.setText("停止翻译" if self.session else "开始翻译")
        if b and not a:
            self.note.setText("框选视频可定位语音字幕，不读取画面。仍会翻译所有应用的播放声音，排除映译自身。")
        elif voice:
            self.note.setText("翻译所有应用的系统声音，排除映译自身。使用内置离线语音朗读译文。")
        elif b:
            self.note.setText("读取系统播放声音，不使用麦克风。画面和声音均在本机处理。")
        elif a:
            self.note.setText("只识别所选画面。请让直播窗口保持可见，避免其他窗口遮住字幕。")
        else:
            self.note.setText("请选择至少一项翻译来源。")
        self.change_layers()

    def change_layers(self):
        title=self.picture.isChecked() and self.show_title.isChecked()
        screen=self.picture.isChecked() and self.show_screen.isChecked()
        audio=self.sound.isChecked() and self.show_audio.isChecked()
        if hasattr(self,"canvas"):
            self.canvas.title_on,self.canvas.screen_on,self.canvas.audio_on=title,screen,audio
            self.canvas.update()
        if not self.panel or not self.ontop:
            return
        # Button toggles update their own text. Matching check states do not re-emit.
        self.panel.title_btn.setChecked(title)
        self.panel.screen_btn.setChecked(screen)
        self.panel.audio_btn.setChecked(audio)
        self.ontop.set_layers(screen,audio,title)
        if self.session and not self.ontop.isVisible() and (title or screen or audio) and not self.title_picker:
            self.toggle()
        self.update_visibility()

    def update_visibility(self):
        if self.ontop and self.panel:
            visible=self.ontop.title_visible or self.ontop.screen_visible or self.ontop.audio_visible
            self.panel.eye.setEnabled(visible)
            self.panel.eye.setText("看原文" if self.ontop.isVisible() else "看译文")

    def remember_caption(self,anchor):
        self.anchor=anchor
        self.reset_btn.setEnabled(anchor is not None)
        if self.prefs is not None:
            if anchor is None:
                self.prefs.remove("subtitle")
            else:
                self.prefs.setValue("subtitle/x",anchor[0])
                self.prefs.setValue("subtitle/y",anchor[1])
            self.prefs.sync()
        self.set_status("已恢复语音字幕自动定位" if anchor is None else "已固定语音字幕位置  ·  双击字幕可恢复自动定位")

    def reset_caption(self):
        if self.ontop:
            self.ontop.reset_position()
        else:
            self.remember_caption(None)

    def locate_caption(self):
        if self.session and self.session.opt.audio:
            self.show_audio.setChecked(True)
            if not self.ontop.isVisible():
                self.toggle()
            self.ontop.reposition()

    def show_size(self,control):
        if not self.size_panel:
            self.size_panel=SpeechSize(self.speech_percent,self.change_size)
            self.size_panel.dismissed.connect(self.finish_size)
        if self.size_panel.isVisible():
            self.size_panel.hide()
            return
        if not self.size_panel.present(control):
            self.size_panel.hide()
            self.set_status("无法显示字号面板，请重新打开映译。")
            return
        self.change_size(self.speech_percent)

    def change_size(self,percent):
        self.speech_percent=percent
        self.canvas.speech_zoom=percent/100.
        self.canvas.update()
        if self.ontop:
            self.ontop.set_speech_size(percent,True)
        if self.prefs is not None:
            self.prefs.setValue("voice/sizePercent",percent)

    def finish_size(self):
        if self.ontop:
            self.ontop.set_speech_size(self.speech_percent)
        if self.prefs is not None:
            self.prefs.sync()

    def dismiss_size(self):
        if self.size_panel and self.size_panel.isVisible():
            self.size_panel.hide()

    def settings(self):
        self.dismiss_size()
        d=Settings(self)
        if d.exec():
            self.options={name:w.currentData() for name,w in d.opts.items()}
            self.dual=d.dual.isChecked()
            if self.news_only != d.news_only.isChecked():
                self.news_only=d.news_only.isChecked()
                self.reset_sample()
                self.show_screen.setToolTip("翻译字幕条、姓名、地点和角标，过滤零散背景文字。" if self.news_only
                                            else "当前翻译全部画面文字，可在更多选项中恢复新闻字幕筛选。")
            self.use_bar=d.bar.isChecked()
            self.auto_main=d.auto_main.isChecked()
            self.keep_main.setChecked(not self.auto_main)
            self.auto_update=d.auto_update.isChecked()
            if self.prefs is not None:
                self.prefs.setValue("updates/automatic",self.auto_update)
            self.set_auto_hide(d.auto_hide.isChecked())
        d.deleteLater()

    def open_comparison(self):
        folder=Path(sys._MEIPASS) if getattr(sys,"frozen",False) else Path(__file__).resolve().parents[1]
        file=folder/"译文对比.html"
        if not file.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(file))):
            QMessageBox.information(self,"映译 · 译文对比","请打开程序旁的「译文对比.html」查看中文翻译样例。")

    def open_release(self):
        if not QDesktopServices.openUrl(QUrl(updates.RELEASE_URL)):
            QMessageBox.information(self,"映译更新","请在浏览器中访问 "+updates.RELEASE_URL)

    def check_if_due(self):
        if self.auto_update and not self.session and updates.due(time.time(),self.last_check):
            self.check_now()

    def check_now(self):
        if self.checking or self.upgrade_dialog is not None:
            return
        self.checking=True
        self.last_check=int(time.time())
        if self.prefs is not None:
            self.prefs.setValue("updates/last",self.last_check)
            self.prefs.sync()
        self.update_text="正在检查独立 Mac 版更新…"
        self.update_message.emit(self.update_text)
        def fetch():
            try:
                data=updates.latest()
                result=(updates.compare(data,self.ocr_version),
                        update_download.choose_asset(data,VERSION))
            except Exception:
                result=None
            try:
                self.signals.checked.emit(result)
            except RuntimeError:
                pass  # Window closed while connecting
        threading.Thread(target=fetch,daemon=True).start()

    def checked_update(self,result):
        self.checking=False
        self.update_asset=None
        if isinstance(result,tuple):
            result,self.update_asset=result
            if not updates.TEAM_ID:
                self.update_asset=None
        self.update_link.setVisible(bool(result))
        if result is None:
            self.update_text="暂时无法连接 GitHub 或读取版本信息，离线翻译可继续使用。"
        else:
            self.new_version="、".join(result)
            self.update_link.setText("一键升级" if self.update_asset else "查看更新")
            self.update_link.setToolTip(self.new_version)
            self.update_text=("发现更新  ·  "+self.new_version if result else
                              f"未发现适用于独立 Mac 版 v{VERSION} 的新版本")
        self.update_message.emit(self.update_text)

    def offer_upgrade(self):
        if self.upgrade_dialog is not None or self.checking:
            return
        asset=self.update_asset
        if not asset:
            self.open_release()
            return
        if self.session is not None or self.busy:
            QMessageBox.information(self,"直播翻译正在运行","请先停止翻译，再选择一键升级。")
            return
        if not getattr(sys,"frozen",False):
            self.open_release()
            return
        if self.log_dirty and self.records:
            answer=QMessageBox.question(self,"保留翻译记录",
                "重启会清空尚未导出的翻译记录。要先导出吗？\n选择「否」将放弃这些记录。",
                QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.Cancel)
            if answer==QMessageBox.Cancel or (answer==QMessageBox.Yes and not self.save_log()):
                return
        kind="小更新包" if asset["patch"] else "完整包"
        confirm=QMessageBox(self)
        confirm.setWindowTitle("映译 · 一键升级")
        confirm.setText(f"升级到 LiveLens v{asset['version']}？")
        confirm.setInformativeText(f"从 GitHub 下载{kind}（约 {asset['size']/1000000:.1f} MB）。校验通过后自动安装并重启，保留现有设置。")
        go=confirm.addButton("升级并重启",QMessageBox.AcceptRole)
        confirm.addButton("稍后",QMessageBox.RejectRole)
        confirm.exec()
        if confirm.clickedButton()!=go:
            return
        self.begin_upgrade(asset)

    def begin_upgrade(self,asset):
        dialog=QProgressDialog("正在连接 GitHub…","取消",0,100,self)
        dialog.setWindowTitle("映译 · 正在升级")
        dialog.setWindowModality(Qt.ApplicationModal)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setMinimumWidth(380)
        dialog.setMinimumDuration(0)
        self.upgrade_cancel=stop=threading.Event()
        self.upgrade_dialog=dialog
        dialog.canceled.connect(stop.set)
        dialog.setValue(0)
        dialog.show()
        def fetch():
            try:
                staged=upgrade.prepare(asset,self.signals.upgrading.emit,stop)
            except Exception as exc:
                self.signals.prepared.emit(None,exc)
            else:
                self.signals.prepared.emit(staged,None)
        threading.Thread(target=fetch,name="LiveLens upgrade",daemon=True).start()

    def upgrade_progress(self,message,percent):
        dialog=self.upgrade_dialog
        if dialog and not self.upgrade_cancel.is_set():
            dialog.setLabelText(message+"…")
            dialog.setValue(percent)

    def upgrade_ready(self,prepared,error):
        dialog=self.upgrade_dialog
        stop=self.upgrade_cancel
        self.upgrade_dialog=None
        self.upgrade_cancel=None
        if dialog is not None:
            dialog.hide()
            dialog.deleteLater()
        if stop is None or stop.is_set() or isinstance(error,InterruptedError):
            if prepared:
                upgrade.cancel(prepared)
            self.set_status("已取消升级，当前版本保持不变")
            return
        if not error:
            try:
                if self.session or self.busy:
                    raise RuntimeError("请停止翻译后重试。")
                if self.prefs is not None:
                    self.prefs.sync()
                upgrade.commit(prepared)
            except Exception as exc:
                upgrade.cancel(prepared)
                error=exc
            else:
                self.close()
                return
        detail=str(error) if isinstance(error,(ValueError,RuntimeError)) else "请检查网络、磁盘空间和目录写入权限。"
        QMessageBox.warning(self,"未能升级",f"{detail}\n当前版本未更改。也可以从「更多选项」打开 GitHub 手动下载。")

    def set_auto_hide(self,enabled):
        self.auto_hide=enabled
        if self.prefs is not None:
            self.prefs.setValue("controls/autoHide",self.auto_hide)
            self.prefs.setValue("controls/autoMain",self.auto_main)
            self.prefs.sync()

    def recall_bar(self):
        if self.panel and self.session:
            self.panel.reveal()

    def screens_changed(self,*_):
        if self.session:
            self.stop()
        self.relist()

    def relist(self):
        self.monitors.blockSignals(True)
        self.monitors.clear()
        self.region=None
        self.title_area=None
        for i,s in enumerate([QApplication.primaryScreen()]):
            x,y,w,h=overlay.physical(s)
            self.monitors.addItem(f"全屏  ·  主显示器   {w} × {h}",i)
        self.monitors.blockSignals(False)
        if hasattr(self,"choose_title"):
            self.apply_title_area(None)

    def screen_chosen(self):
        self.choose.setText("重新框选" if self.monitors.currentIndex()>=1 else "框选视频")
        self.apply_title_area(None)

    def apply_title_area(self,area):
        self.title_area=area
        self.choose_title.setText("重选标题" if area else "框选标题")
        self.reset_title.setEnabled(area is not None and self.picture.isChecked())
        if self.ontop:
            self.ontop.set_title_area(area)
        if self.session:
            self.session.title_area=area
        self.set_status("框内为标题字幕，其余画面文字为屏幕字幕" if area else "正在按字号、位置和排版自动判断新闻标题")

    def pick_title(self):
        self.dismiss_size()
        if self.title_picker is not None:
            return
        screen=QApplication.primaryScreen()
        bounds=(self.region if self.monitors.currentIndex()>=1 else None)
        if bounds is None:
            bounds=screen.geometry().translated(-screen.geometry().topLeft())
        self.had_overlay=bool(self.ontop and self.ontop.isVisible())
        self.had_bar=bool(self.panel and self.panel.isVisible())
        if self.ontop:
            self.ontop.hide()
            self.panel.idle_timer.stop()
            self.panel.hide()
        self.hide()
        self.title_picker=overlay.Picker(screen,title_bounds=bounds)
        self.title_picker.picked.connect(self.title_picked)
        if self.session:
            overlay.exclude(self.title_picker)

    def title_picked(self,selection):
        picker=self.title_picker
        if picker is None:
            return
        self.title_picker=None
        bounds=picker.title_bounds
        picker.deleteLater()
        if selection is not None:
            self.apply_title_area(((selection.x()-bounds.x())/bounds.width(),
                                   (selection.y()-bounds.y())/bounds.height(),
                                   selection.width()/bounds.width(),selection.height()/bounds.height()))
        if self.ontop:
            if self.had_overlay:
                self.ontop.open()
            if self.had_bar:
                self.panel.reveal()
            if self.panel and self.panel.tracking and not self.panel.pin.isChecked():
                self.panel.idle_timer.start()
        self.restore()

    def pick(self):
        self.dismiss_size()
        screen=QApplication.primaryScreen()
        self.hide()
        self.picker=overlay.Picker(screen)
        self.picker.picked.connect(self.picked)

    def picked(self,rect):
        if rect:
            i=self.monitors.currentData()
            size=1
            if self.monitors.count()>size:
                self.monitors.removeItem(size)
            self.region=rect
            _,_,w,h=overlay.physical(QApplication.primaryScreen(),rect)
            self.monitors.addItem(f"框选  ·  主显示器   {w} × {h}",i)
            self.monitors.setCurrentIndex(size)
        self.picker.deleteLater()
        self.picker=None
        self.restore()

    def preview(self):
        if self.canvas.labels:
            self.reset_sample()
            return
        self.busy=True
        self.refresh()
        self.demo.setText("试译中…")
        self.set_status("正在本机识别英文示例，不读取桌面或声音")
        target=self.target.currentData()
        image=self.canvas.image.copy()
        news_only=self.news_only
        ident=self.serial
        def work():
            try:
                rgb=sample.to_pil(image)
                data=live_ocr.recognize(rgb,"en")
                if news_only:
                    data=NewsFilter().select(rgb,data)
                if not data:
                    raise RuntimeError("无法识别测试画面，请检查程序内置的英语文字识别包。")
                model=Translator()
                result=translate_frame(model,data,"en",target)
                line="Welcome to the morning news."
                spoken=(line,model.translate([line],"en",target)[0])
                self.signals.event.emit(ident,"sample",(result,spoken))
            except Exception as ex:
                self.signals.event.emit(ident,"error",str(ex))
        threading.Thread(target=work,daemon=True).start()

    def reset_sample(self,*args):
        self.canvas.labels=[]
        self.canvas.sample_speech=None
        self.canvas.title_ids=set()
        self.canvas.update()
        self.sample_title.setText("英文新闻示例")
        self.demo.setText("试译整幅画面")


    def start_stop(self):
        self.dismiss_size()
        if self.session:
            self.stop()
            return
        if self.busy:
            return
        screen=QApplication.primaryScreen()
        # The video rectangle also places speech captions when no pixels are captured.
        region=self.region if self.monitors.currentIndex()>=1 else None
        rect=overlay.physical(screen,region)
        opt=Options(rect,self.source.currentData(),self.target.currentData(),self.picture.isChecked(),
                    self.sound.isChecked(),self.device.currentData(),self.voice.isChecked() and self.sound.isChecked(),
                    self.options["speed"],self.options["chunk"],self.options["model"])
        if not (opt.audio or opt.screen):
            return
        if self.testing and self.test_source is None:
            return
        if not self.testing and not self.authorize(opt, region):
            self.set_status("未开始采集  ·  可使用试译预览")
            return
        self.serial+=1
        ident=self.serial
        self.seen=set()
        self.tabs.setCurrentIndex(1)
        self.ontop=overlay.Overlay(screen,rect,self.options["zoom"],self.dual,self.options["opacity"])
        self.ontop.set_speech_size(self.speech_percent)
        self.ontop.size_requested.connect(lambda:self.show_size(self.ontop.caption))
        self.ontop.set_title_area(self.title_area)
        self.ontop.set_anchor(self.anchor)
        self.ontop.position_changed.connect(self.remember_caption)
        self.ontop.enforce_exclusion=opt.screen and not self.testing
        self.ontop.exclusion_failed.connect(lambda:self.signals.event.emit(ident,"error","无法将语音字幕排除在画面识别之外，请检查系统桌面模式。"))
        self.panel=Bar(self.stop,self.toggle,self.restore)
        self.panel.setScreen(screen)
        self.panel.pin.setChecked(not self.auto_hide)
        self.panel.pin.toggled.connect(lambda pinned:self.set_auto_hide(not pinned))
        self.panel.exclusion_failed.connect(lambda:self.signals.event.emit(ident,"error","未能排除悬浮控制条，请检查 macOS 屏幕录制权限。"))
        self.panel.level.setVisible(opt.audio)
        self.panel.title_btn.setVisible(opt.screen)
        self.panel.screen_btn.setVisible(opt.screen)
        self.panel.audio_btn.setVisible(opt.audio)
        self.panel.font_size.setVisible(opt.audio)
        self.panel.font_size.clicked.connect(lambda:self.show_size(self.panel.font_size))
        self.panel.locate.setVisible(opt.audio)
        self.panel.locate.clicked.connect(self.locate_caption)
        self.change_layers()
        self.panel.title_btn.toggled.connect(self.show_title.setChecked)
        self.panel.screen_btn.toggled.connect(self.show_screen.setChecked)
        self.panel.audio_btn.toggled.connect(self.show_audio.setChecked)
        self.panel.adjustSize()
        geo=screen.availableGeometry()
        self.panel.move(geo.center().x()-self.panel.width()//2,geo.top()+10)
        self.hide()
        if not self.ontop.open() and opt.screen and not self.testing:
            self.stop()
            QMessageBox.critical(self,"无法排除翻译层","系统不能将译文排除在截屏之外。请检查 macOS 屏幕录制权限，或暂时关闭画面文字。")
            return
        if self.use_bar or not self.tray or not self.hotkeys or len(self.hotkeys.handlers)<2:
            self.panel.show()
            if not overlay.exclude(self.panel) and opt.screen and not self.testing:
                self.stop()
                QMessageBox.critical(self,"无法排除控制条","控制条会被录入画面，请在更多选项中关闭悬浮控制条后重试。")
                return
            self.panel.start_tracking(screen,opt.screen and not self.testing)
            if self.tray:
                self.recall.setEnabled(True)
        self.session=Session(opt,lambda name,payload:self.signals.event.emit(ident,name,payload), self.test_source,
                             news_only=self.news_only,title_area=self.title_area)
        self.update_visibility()
        self.timer.start()
        self.refresh()
        self.session.start()

    def tick(self):
        if self.session:
            seconds=int(time.monotonic()-self.session.epoch)
            self.panel.clock.setText(f"{seconds//60:02}:{seconds%60:02}")
            self.panel.adjustSize()
            if self.auto_main and self.isVisible() and not self.isMinimized():
                if (self.frameGeometry().contains(QCursor.pos()) or QApplication.activeModalWidget()
                        or QApplication.activePopupWidget() or QApplication.mouseButtons()!=Qt.NoButton):
                    self.main_hover=time.monotonic()
                elif time.monotonic()-self.main_hover>=3.0:
                    self.hide()

    def toggle(self):
        if self.session and self.title_picker is None:
            if not (self.ontop.audio_visible or self.ontop.screen_visible or self.ontop.title_visible):
                return
            if self.ontop.isVisible():
                self.ontop.hide()
            else:
                self.ontop.open()
            self.update_visibility()

    def restore(self):
        self.main_hover=time.monotonic()
        self.showNormal()
        overlay.exclude(self,enabled=self.session is not None)
        self.raise_()
        self.activateWindow()

    def stop(self,restore=True):
        self.dismiss_size()
        if self.title_picker is not None:
            self.title_picker.hide()
            self.title_picker.deleteLater()
            self.title_picker=None
        if self.session is None and self.ontop is None:
            return
        self.serial+=1
        self.timer.stop()
        self.reader.stop()
        if self.panel:
            self.panel.stop_tracking()
        if self.tray:
            self.recall.setEnabled(False)
        if self.session:
            self.session.close()
            self.retired.extend(self.session.threads)
            self.retired=[t for t in self.retired if t.is_alive()]
            self.session=None
        for widget in (self.ontop,self.panel):
            if widget:
                widget.hide()
                widget.deleteLater()
        self.ontop=self.panel=None
        self.refresh()
        self.set_status("已停止  ·  可在「翻译记录」中查看或导出原文和译文")
        if restore:
            self.restore()

    def handle(self,ident,name,data):
        if ident!=self.serial:
            return
        if name=="error":
            if self.busy:
                self.busy=False
                self.reset_sample()
                self.refresh()
            self.stop()
            self.set_status("运行出错，请检查翻译选项",data)
            if self.testing:
                self.test_error=data
            else:
                QMessageBox.warning(self,"无法继续翻译",data)
        elif name=="sample":
            self.busy=False
            labels,spoken=data
            self.canvas.labels=labels
            self.canvas.sample_speech=spoken
            self.canvas.title_ids=overlay.headline_indices(labels,1280,720)
            self.canvas.update()
            n=len(self.canvas.title_ids)
            self.sample_title.setText(f"标题 {n} 处  ·  其他文字 {len(labels)-n} 处  ·  示例语音字幕")
            self.demo.setText("查看原图")
            self.set_status("示例使用自动分类和示例对白，可切换三种字幕预览")
            self.refresh()
        elif not self.session:
            return
        elif name=="level":
            self.panel.level.setValue(round(100*data))
        elif name=="ready":
            self.panel.msg.setText("翻译中")
            self.set_status("正在翻译  ·  可最小化面板继续观看直播")
        elif name in ("screen_status","status","audio_status"):
            self.set_status(data)
        elif name=="frame":
            start,items=data
            self.ontop.set_labels(items)
            changed=set()
            for index,item in enumerate(items):
                kind="标题" if index in self.ontop.title_ids else "屏幕"
                key=(kind,item.raw,item.translated)
                if key not in self.seen and key not in changed and any(c.isalpha() for c in item.raw):
                    self.record(start,*key)
                changed.add(key)
            self.seen=changed
            self.panel.msg.setText(f"画面 {len(items)} 处" if items else
                                  ("等待新闻字幕" if self.news_only else "扫描中"))
        elif name=="speech_history":
            start,end,raw,out=data
            self.record(start,"语音",raw,out)
        elif name=="spoken":
            start,end,raw,out=data
            self.ontop.set_audio(raw,out)
            self.record(start,"语音",raw,out)
            self.set_status(f"语音译文已更新  ·  分段结束后用时 {time.monotonic()-end:.1f} 秒")

            if self.session.opt.voice and out.strip():
                try:
                    self.reader.speak(out, self.session.opt.target)
                except Exception:
                    self.set_status("朗读不可用，语音字幕仍在继续。请检查声音输出设备。")

    def record(self,started,tag,raw,translated):
        self.log_dirty=True
        wall=self.session.epoch_wall+started-self.session.epoch
        stamp=time.strftime("%H:%M:%S",time.localtime(wall))
        self.records.append((wall,stamp,tag,raw,translated))
        c={"标题":"#884205","屏幕":"#2354bc","语音":"#00856d"}.get(tag,"#435372")
        self.log.append(f'<div style="color:{c};font-size:12px">{stamp} &nbsp; {tag}</div>'
                        f'<div><b>{html.escape(translated)}</b></div>'
                        f'<div style="color:#64738a;font-size:12px">{html.escape(raw)}</div><br>')
        self.count.setText(f"{len(self.records)} 条")
        self.save_button.setEnabled(True)
        self.clear_button.setEnabled(True)

    def clear_log(self):
        self.log_dirty=False
        self.records.clear()
        self.log.clear()
        self.count.setText("0 条")
        self.save_button.setEnabled(False)
        self.clear_button.setEnabled(False)

    def save_log(self):
        if self.testing and self.test_export:
            path=str(self.test_export)
        else:
            path,_=QFileDialog.getSaveFileName(self,"导出双语记录",time.strftime("直播翻译-%Y%m%d-%H%M%S.txt"),"文本 (*.txt)")
        if not path:
            return
        try:
            text="\n\n".join(f"{stamp}  {kind}\n{orig}\n{val}" for _,stamp,kind,orig,val in sorted(self.records,key=lambda r:r[0]))
            Path(path).write_text(text,encoding="utf-8-sig")
            self.log_dirty=False
            self.set_status("已导出双语记录",path)
            return True
        except OSError as e:
            QMessageBox.warning(self,"无法导出",str(e))

    def closeEvent(self,event):
        if self.upgrade_dialog is not None:
            self.upgrade_cancel.set()
            event.ignore()
            return
        self.serial+=1
        self.stop(False)
        if self.tray:
            self.tray.hide()
        if self.hotkeys:
            self.hotkeys.shutdown()
        for t in self.retired:
            t.join(timeout=.15)
        event.accept()
        QApplication.instance().quit()


def validate(app,folder):
    """Exercise the packed GUI, offline models and OCR using generated fixtures only."""
    report={}
    dest=Path(folder).resolve()
    dest.mkdir(exist_ok=True,parents=True)
    try:
        window=Main(test=True)
        if getattr(sys, "frozen",False):
            capture._library(None)
            report["native_bridge"]=True
        from voice import render_local
        report["voice_bytes"]=len(render_local("Welcome to the morning news.", "en"))
        assert report["voice_bytes"]>2000
        window.ensurePolished()
        window.grab().save(str(dest/"window.png"))
        frame=window.canvas.image.copy()
        report["languages"]=live_ocr.languages()
        report["version"]=VERSION
        report["bundled_ocr"]=live_ocr.bundled_languages()
        assert len(report["bundled_ocr"])==30
        if report["bundled_ocr"]:
            assert set(report["bundled_ocr"])==set(LANGUAGES)
            for code in LANGUAGES:
                engine=live_ocr.PortableOCR(code)
                assert engine.api.GetLoadedLanguages()
                engine.api.End()
        report["monitors"]=[overlay.physical(s) for s in QApplication.screens()]
        t=time.monotonic()
        mt=Translator()
        report["news_zh"]=mt.translate(["Breaking news: A strong storm is approaching.",
            "The talks ended on Friday, two days earlier than expected."],"en","zh")
        assert report["news_zh"][0].startswith("突发新闻：")
        assert "强暴暴" not in report["news_zh"][0]
        assert "两天" in report["news_zh"][1]
        report["news_tw"]=mt.translate(["会议从周一推迟到周五。"],"zh","zh-TW")
        assert "會議" in report["news_tw"][0]
        rgb=sample.to_pil(frame)
        txts=NewsFilter().select(rgb,live_ocr.recognize(rgb,"en"))
        result=translate_frame(mt,txts,"en","zh")
        report["frame"]=list(zip([v.raw for v in result],[v.translated for v in result]))
        report["cold_frame_time"]=time.monotonic()-t
        assert len(result)>=7 and any(v.translated=="直播" for v in result)
        window.handle(0,"sample",(result,None))
        report["titles"]=[result[i].raw for i in sorted(window.canvas.title_ids)]
        assert len(report["titles"])==1 and "markets" in report["titles"][0].lower()
        window.grab().save(str(dest/"sample_gui.png"))
        speech=None
        import live_audio, numpy as np, soxr
        report["device_count"]=len(live_audio.devices())
        if (dest/"sample.wav").is_file():
            with wave.open(str(dest/"sample.wav")) as wf:
                assert wf.getnchannels()==1
                source=np.frombuffer(wf.readframes(wf.getnframes()),"<i2").astype("float32")/32768.
                audio=soxr.resample(source,wf.getframerate(),16000)
            model=Speech("base")
            t=time.monotonic()
            text,lang=model.transcribe(audio,"en")
            speech=text,mt.translate([text],lang,"zh")[0]
            assert "news" in text.lower()
            report["speech"]=speech
            report["speech_inference_time"]=time.monotonic()-t
        p=QPainter(frame)
        try:
            overlay.render(p,1280,720,result,speech,opacity=255)
        finally:
            p.end()
        frame.save(str(dest/"translated.png"))
        del mt
        if speech:
            del model
        from simulation import exercise
        exercise(window, sample.to_pil(window.canvas.image),dest,report)
        report["ok"]=True
        return 0
    except Exception:
        report["exception"]=traceback.format_exc()
        return 1
    finally:
        (dest/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")


def run():
    app=QApplication(sys.argv)
    app.setApplicationName("LiveLens")
    app.setApplicationDisplayName("映译 LiveLens Mac 版")
    app.setOrganizationDomain("com.ziningda.LiveLens.macdot")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLES)
    app.setWindowIcon(QIcon(QPixmap.fromImage(sample.mark())))
    if len(sys.argv)==3 and sys.argv[1]=="--check":
        return validate(app,sys.argv[2])
    if not app.primaryScreen():
        return 2
    if sys.argv[1:]==["--check-overlays"]:
        from simulation import check_overlays
        return check_overlays(Main(test=True))
    if sys.argv[1:]==["--news-fixture"]:
        import system_check
        return system_check.player(app)
    if len(sys.argv)==3 and sys.argv[1]=="--check-system":
        import system_check
        return system_check.run(app, Main(test=True),sys.argv[2])
    window=Main()
    window.show()
    app.aboutToQuit.connect(lambda:window.stop(False))
    if len(sys.argv)==4 and sys.argv[1] in ("--updated","--restored"):
        def ready():
            cleanup=upgrade.acknowledge(*sys.argv[1:])
            if cleanup:
                window.set_status(("已升级至 " if sys.argv[1]=="--updated" else "已恢复至 ")+f"LiveLens v{VERSION}")
                QTimer.singleShot(4000,lambda:threading.Thread(target=cleanup,daemon=True).start())
        QTimer.singleShot(150,ready)
    return app.exec()


if __name__=="__main__":
    sys.exit(run())
