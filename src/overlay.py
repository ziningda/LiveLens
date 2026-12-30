"""Click-through desktop translation layer and region picker."""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import math
import sys
from PySide6.QtCore import Qt, Signal, QRect, QRectF, QPoint, QPointF, QTimer
from PySide6.QtGui import QPainter, QFont, QFontMetricsF, QPen, QColor
from PySide6.QtWidgets import QWidget, QApplication
from headlines import headline_indices
import mac_platform

if sys.platform == "win32":
    _user32 = ctypes.windll.user32
    _user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    _user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
else:
    _user32 = None


def exclude(widget, enabled=True):
    if mac_platform.IS_MAC:
        return mac_platform.exclude_from_capture(widget, enabled)
    if _user32 is None:
        return False
    return bool(_user32.SetWindowDisplayAffinity(widget.winId(), 0x11 if enabled else 0))


def configure_overlay(widget, shadow=False):
    if mac_platform.IS_MAC:
        return mac_platform.configure_overlay(widget, shadow)
    return True


def font(size, weight=600):
    f = QFont("PingFang SC" if mac_platform.IS_MAC else "Microsoft YaHei UI")
    f.setPixelSize(max(1, round(size)))
    f.setWeight(QFont.Weight(weight))
    return f


def physical(screen, region=None):
    # On Windows Qt scales monitor sizes, but keeps desktop origins in physical
    # pixels. macOS screen geometry and mss capture rectangles share one logical
    # desktop coordinate space; mss returns physical Retina pixels when the
    # nominal-resolution option is disabled in live_ocr._screen.
    origin = screen.geometry().topLeft()
    ratio = screen.devicePixelRatio()
    if region is None:
        region = QRect(QPoint(0, 0), screen.size())
    if mac_platform.IS_MAC:
        return (origin.x() + region.x(), origin.y() + region.y(),
                region.width(), region.height())
    return (origin.x() + round(region.x() * ratio), origin.y() + round(region.y() * ratio),
            round(region.width() * ratio), round(region.height() * ratio))


def display_rect(screen, region=None):
    """Screen-local physical pixels used by the transparent overlay layer."""
    ratio = screen.devicePixelRatio()
    if region is None:
        region = QRect(QPoint(0, 0), screen.size())
    return (round(region.x() * ratio), round(region.y() * ratio),
            round(region.width() * ratio), round(region.height() * ratio))


def screen_pixel_size(screen):
    _, _, width, height = display_rect(screen)
    return width, height


def boxes(labels, width, height, zoom, shown=None):
    """Allow text to grow only into the unoccupied space beside its own column."""
    results = []
    for idx,label in enumerate(labels):
        if shown is not None and idx not in shown:
            continue
        text = label.translated
        if not text or text.strip() == label.raw.strip():
            continue
        x, y, w, h = label.x, label.y, label.w, label.h
        mid = y + h / 2
        left, right = 0., float(width)
        low, high = 0., float(height)
        for other in labels:
            if other is label:
                continue
            ox, oy, ow, oh = other.x, other.y, other.w, other.h
            if min(y+h, oy+oh)-max(y, oy) >= .25*min(h,oh):
                if ox >= x+w-1:
                    right = min(right, (x+w+ox)/2-1)
                if ox+ow <= x+1:
                    left = max(left, (ox+ow+x)/2+1)
            elif ox < x+w+8 and ox+ow > x-8:
                if oy >= y+h-1:
                    high = min(high,(y+h+oy)/2-1)
                if oy+oh <= y+1:
                    low = max(low,(oy+oh+y)/2+1)
        room = max(1.,right-left)
        vroom = max(1.,high-low)
        pad = min(room*.07,max(3,h*.25))
        size = min(vroom*.78, max(14, h*1.04)*zoom)
        f = font(size)
        metric = QFontMetricsF(f)
        advance = max(1., metric.horizontalAdvance(text))
        if advance > room-2*pad:
            f = font(max(10, size*(room-2*pad)/advance))
            metric = QFontMetricsF(f)
            advance = max(1., metric.horizontalAdvance(text))
        bw = min(room, max(w+pad*2,advance+pad*2))
        bh = min(vroom, max(1.17*h, metric.height()+h*.15))
        x0 = max(left,min(x-pad,right-bw))
        y0 = max(low,min(mid-bh/2,high-bh))
        results.append((QRectF(x0, y0, bw, bh), text, f, pad, advance))
    return results


def render(p, width, height, labels, speech=None, zoom=1.0, bilingual=True, opacity=238, shown=None):
    p.save()
    p.setClipRect(QRectF(0, 0, width, height))
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.setPen(Qt.NoPen)
    drawn = boxes(labels, width, height, zoom,shown)
    for r, text, f, pad, advance in drawn:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(7, 19, 33, opacity))
        radius = min(7, r.height()*.12)
        p.drawRoundedRect(r, radius, radius)
        p.save()
        p.setFont(f)
        p.setPen(QColor("#fcfdff"))
        p.translate(r.center())
        # Keep a rare long label within the original row, even in dense scoreboards.
        p.scale(min(1., (r.width()-2*pad)/advance), min(1., r.height()/QFontMetricsF(f).height()))
        p.drawText(QRectF(-advance/2-2,-r.height(),advance+4,2*r.height()),Qt.AlignCenter,text)
        p.restore()
    if speech:
        r, data = caption_layout(width, height, labels, speech, zoom, bilingual)
        paint_caption(p, r, data, opacity)
    p.restore()


def caption_layout(width, height, labels, speech, zoom, bilingual):
    """Compute in native pixels, exactly as for text detected in the video."""
    orig, trans = speech
    extra = orig if bilingual and orig != trans else ""
    pad = max(4, min(width, height)*.018)
    max_width = max(24, width*.88 - 2*pad)
    flags = Qt.AlignCenter | Qt.TextWordWrap | Qt.TextWrapAnywhere
    size = min(height*.061, max(18, width*.0225))*zoom
    for _ in range(12):
        f1, f2 = font(size), font(size*.71,400)
        a = QFontMetricsF(f1).boundingRect(QRectF(0,0,max_width,10000),int(flags),trans)
        b = QFontMetricsF(f2).boundingRect(QRectF(0,0,max_width,10000),int(flags),extra) if extra else QRectF()
        bh = a.height()+b.height()+(2.4 if extra else 2)*pad
        if bh < height*.37 or size <= 10:
            break
        size *= .87
    bw = min(width, max(a.width(),b.width()) + 2.5*pad)
    bh = min(height, bh)
    possible = []
    avoid = [QRectF(i.x,i.y,i.w,i.h) for i in labels]
    for pct in ([.63,.54,.73,.43,.84,.32,.2,.1,.92] if labels else [.84]):
        r = QRectF((width-bw)/2,max(0,min(height-bh,height*pct-bh/2)),bw,bh)
        covered = [r.intersected(t) for t in avoid]
        possible.append((sum(t.width()*t.height() for t in covered),r))
    r = min(possible,key=lambda q:q[0])[1]
    return r, (trans, extra, pad, f1, f2, a.height(), b.height(), flags)


def paint_caption(p,r,data,opacity):
    trans,extra,pad,f1,f2,ha,hb,flags = data
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    p.setBrush(QColor(6,16,28,opacity))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(r,pad*.7,pad*.7)
    p.setPen(QColor("#78f6da"))
    p.setFont(f1)
    p.drawText(QRectF(r.left(),r.top()+pad,r.width(),ha),flags,trans)
    if extra:
        p.setPen(QColor("#f1f6fa"))
        p.setFont(f2)
        p.drawText(QRectF(r.left(),r.bottom()-pad-hb,r.width(),hb),flags,extra)


class Caption(QWidget):
    """Only this small window consumes mouse events. The OCR layer stays click-through."""
    def __init__(self, owner):
        super().__init__(owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setScreen(owner.screen())
        self.owner = owner
        self.data = None
        self.offset = None
        self.dragged = False
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName("语音字幕，按住拖动，双击恢复自动位置")

    def paintEvent(self,event):
        if self.data is None:
            return
        p = QPainter(self)
        try:
            ratio = self.owner.devicePixelRatioF()
            p.scale(1/ratio,1/ratio)
            r=QRectF(0,0,self.width()*ratio,self.height()*ratio)
            paint_caption(p,r,self.data,self.owner.opacity)
            if self.underMouse() or self.offset is not None or self.owner.previewing:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#64e9cf"),max(1.,1.5*ratio)))
                pad=self.data[2]*.7
                p.drawRoundedRect(r.adjusted(ratio,ratio,-ratio,-ratio),pad,pad)
        finally:
            p.end()

    def enterEvent(self,event):
        self.update()

    def leaveEvent(self,event):
        self.update()

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.offset=event.globalPosition()-QRectF(self.geometry()).center()
            self.dragged=False
            self.setCursor(Qt.ClosedHandCursor)
            self.owner.expire.stop()
            self.update()
            event.accept()

    def mouseMoveEvent(self,event):
        if self.offset is not None:
            center=event.globalPosition()-self.offset
            if not self.dragged and (center-QRectF(self.geometry()).center()).manhattanLength()<2:
                return
            self.dragged=True
            self.owner._move_to(center)
            event.accept()

    def mouseReleaseEvent(self,event):
        if self.offset is None or event.button()!=Qt.LeftButton:
            return
        self.mouseMoveEvent(event)
        self.end_drag()
        self.owner._sync()
        self.owner._restart_timer()
        event.accept()

    def end_drag(self):
        self.offset=None
        self.setCursor(Qt.OpenHandCursor)
        if self.dragged:
            self.dragged=False
            self.owner.position_changed.emit(self.owner.anchor)
        self.update()

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.end_drag()
            self.owner.reset_position()
            event.accept()


def visible_indices(labels, title_ids, title_visible, screen_visible):
    # The layers form an exact partition. Keep hidden text for the collision checks.
    if title_visible and screen_visible:
        return set(range(len(labels)))
    if title_visible:
        return set(title_ids)
    if screen_visible:
        return set(range(len(labels))) - title_ids
    return set()


class Overlay(QWidget):
    position_changed = Signal(object)
    exclusion_failed = Signal()
    def __init__(self, screen, rect, zoom, dual, opacity):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint |
                         Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.region = rect
        self.zoom, self.dual, self.opacity = zoom, dual, opacity
        self.labels, self.spoken = [], None
        self.title_visible = self.screen_visible = self.audio_visible = True
        self.title_ids=set()
        self.title_area=None
        self.anchor = None
        self.previewing = False
        self.caption = Caption(self)
        self.expire = QTimer(self)
        self.expire.setSingleShot(True)
        self.expire.timeout.connect(self.clear_audio)
        self.enforce_exclusion = False

    def open(self):
        self.show()
        configure_overlay(self, shadow=False)
        ok=exclude(self)
        self._sync()
        return ok

    def hideEvent(self,event):
        self._hide_caption()
        super().hideEvent(event)

    def _hide_caption(self):
        if self.caption.offset is not None:
            self.caption.end_drag()
            self._restart_timer()
        self.caption.hide()

    def set_layers(self, screen_visible, audio_visible, title_visible=None):
        self.title_visible = bool(screen_visible if title_visible is None else title_visible)
        self.screen_visible, self.audio_visible = bool(screen_visible), bool(audio_visible)
        if not self.audio_visible:
            self.previewing=False
        self.update()
        self._sync()

    def set_title_area(self,area):
        self.title_area=area
        self.set_labels(self.labels)

    def shown(self):
        return visible_indices(self.labels,self.title_ids,self.title_visible,self.screen_visible)

    def visible_labels(self):
        ids=self.shown()
        return [label for idx,label in enumerate(self.labels) if idx in ids]

    def set_labels(self, labels):
        self.labels=labels
        self.title_ids=headline_indices(labels,*self.region[2:],self.title_area)
        if self.title_visible or self.screen_visible:
            self.update()
        if self.anchor is None and self.spoken:
            self._sync()

    def clear_audio(self):
        self.expire.stop()
        self.spoken = None
        self.previewing = False
        self._sync()

    def _restart_timer(self):
        if self.caption.offset is None and (self.previewing or self.spoken):
            # Small captions need less time, while long lines must stay readable.
            # New speech always replaces the previous caption immediately.
            if self.previewing:
                self.expire.start(10000)
            else:
                value = self.spoken[1]
                units = sum(1 if ord(c)<128 else 2 for c in value)
                self.expire.start(min(6500,max(2100,800+units*60)))

    def set_audio(self, raw, val):
        self.spoken = (raw, val)
        self.previewing = False
        self._restart_timer()
        self._sync()

    def reposition(self):
        # Also make the window available to drag during silence.
        if not self.audio_visible:
            return
        self.previewing = not self.spoken
        self._restart_timer()
        self._sync()

    def reset_position(self):
        self.set_anchor(None)
        self.position_changed.emit(None)
        self._restart_timer()

    def set_anchor(self, anchor):
        self.anchor = None if anchor is None else tuple(max(0., min(1., n)) for n in anchor)
        self._sync()

    def bounds(self):
        # Window geometry and the pointer are logical. The captured rect is physical.
        ratio = self.devicePixelRatioF()
        origin = self.screen().geometry().topLeft()
        x,y,w,h = self.region
        left, top = math.ceil(x/ratio), math.ceil(y/ratio)
        width = max(1, math.floor((x+w)/ratio)-left)
        height = max(1, math.floor((y+h)/ratio)-top)
        return QRect(origin.x()+left,origin.y()+top,width,height)

    def _place(self, center, width, height):
        bounds=self.bounds()
        width, height=min(width,bounds.width()),min(height,bounds.height())
        x=min(bounds.right()+1-width,max(bounds.left(),round(center.x()-width/2)))
        y=min(bounds.bottom()+1-height,max(bounds.top(),round(center.y()-height/2)))
        self.caption.setGeometry(x,y,width,height)

    def _move_to(self,center):
        self._place(center,self.caption.width(),self.caption.height())
        center=QRectF(self.caption.geometry()).center()
        b=self.bounds()
        self.anchor=((center.x()-b.left())/b.width(),(center.y()-b.top())/b.height())

    def _sync(self):
        if not (self.audio_visible and self.isVisible() and (self.spoken or self.previewing)):
            self._hide_caption()
            return
        cap=self.caption
        if cap.offset is not None:
            return  # Avoid a layout jump while the next phrase arrives mid-drag.
        speech = self.spoken or ("","按住拖动语音字幕  ·  双击恢复自动位置")
        _,_,w,h=self.region
        auto,cap.data=caption_layout(w,h,self.labels,speech,self.zoom,self.dual)
        ratio=self.devicePixelRatioF()
        bounds=self.bounds()
        cx,cy=self.anchor or (auto.center().x()/w,auto.center().y()/h)
        center=QPointF(bounds.x()+cx*bounds.width(),bounds.y()+cy*bounds.height())
        self._place(center,math.ceil(auto.width()/ratio),math.ceil(auto.height()/ratio))
        if not cap.isVisible():
            cap.show()
            configure_overlay(cap, shadow=False)
            if not exclude(cap) and self.enforce_exclusion:
                cap.hide()
                self.exclusion_failed.emit()
                return
        cap.update()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            if self.title_visible or self.screen_visible:
                ratio = self.devicePixelRatioF()
                x,y,w,h = self.region
                p.scale(1/ratio,1/ratio)
                p.translate(x, y)
                render(p,w,h,self.labels,zoom=self.zoom,opacity=self.opacity,shown=self.shown())
        finally:
            p.end()


class Picker(QWidget):
    picked = Signal(object)
    def __init__(self,screen,title_bounds=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(Qt.CrossCursor)
        self.first = None
        self.region = QRect()
        self.title_bounds=title_bounds
        self.show()
        self.raise_()
        self.activateWindow()
        configure_overlay(self, shadow=False)

    def paintEvent(self,event):
        p = QPainter(self)
        p.fillRect(self.rect(),QColor(6,20,34,118))
        if self.title_bounds is not None:
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(self.title_bounds,QColor(6,20,34,38))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#63f2cc"),2,Qt.DashLine))
            p.drawRect(self.title_bounds.adjusted(1,1,-2,-2))
        if not self.region.isEmpty():
            p.setCompositionMode(QPainter.CompositionMode_Source)
            p.fillRect(self.region,QColor(0,0,0,1))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#51efcb"),2))
            p.drawRect(self.region.adjusted(0,0,-1,-1))
        hint = QRect((self.width()-400)//2,22,400,40)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#112034"))
        p.drawRoundedRect(hint,10,10)
        p.setFont(font(14))
        p.setPen(Qt.white)
        text="拖动框选整个视频画面，松开确认" if self.title_bounds is None else "仅框选新闻标题，松开确认"
        p.drawText(hint,Qt.AlignCenter,text+"    ·    Esc 取消")
        p.end()

    def mousePressEvent(self,e):
        if e.button() == Qt.RightButton:
            self.done(None)
        elif e.button() == Qt.LeftButton:
            self.first = e.position().toPoint()

    def mouseMoveEvent(self,e):
        if self.first is not None:
            bounds=self.rect() if self.title_bounds is None else self.title_bounds
            self.region = QRect(self.first,e.position().toPoint()).normalized().intersected(bounds)
            self.update()

    def mouseReleaseEvent(self,e):
        if self.first is not None:
            self.mouseMoveEvent(e)
            minw,minh=(80,45) if self.title_bounds is None else (20,8)
            self.done(self.region if self.region.width()>=minw and self.region.height()>=minh else None)

    def keyPressEvent(self,e):
        if e.key() == Qt.Key_Escape:
            self.done(None)

    def closeEvent(self,e):
        if self.isVisible():
            self.picked.emit(None)
        e.accept()

    def done(self, selection):
        self.hide()
        self.picked.emit(selection)
