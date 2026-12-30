"""macOS overlay and picker. All screen and OCR geometry is in logical points."""
from __future__ import annotations
import math
from dataclasses import dataclass
from PySide6.QtCore import Qt, Signal, QRect, QRectF, QPoint, QPointF, QTimer
from PySide6.QtGui import QPainter, QFont, QFontMetricsF, QPen, QColor, QCursor
from PySide6.QtWidgets import QWidget, QApplication
from headlines import headline_indices


def exclude(widget, enabled=True):
    """Set up a Qt NSWindow after show(). Capture.swift excludes this entire app.

    NSWindowSharingNone is only a hint for legacy APIs, never our capture filter.
    Do not request any Screen Recording or Accessibility access here.
    """
    if QApplication.platformName() != "cocoa":
        return True
    import AppKit
    import objc

    view = objc.objc_object(c_void_p=int(widget.winId()))
    window = view.window()
    if window is None:
        return False
    if enabled and widget.windowType() == Qt.Tool:
        widget.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        order = getattr(widget, "overlay_order", None)
        if order is not None:
            # QNSPanel is an activating panel even with WA_ShowWithoutActivating.
            # In another app's fullscreen Space, AppKit then leaves it on the old
            # desktop despite CanJoinAllSpaces. Restore the mask on every show.
            if not window.isKindOfClass_(AppKit.NSPanel):
                return False
            mask = window.styleMask()
            if not mask & AppKit.NSWindowStyleMaskNonactivatingPanel:
                window.setStyleMask_(mask | AppKit.NSWindowStyleMaskNonactivatingPanel)
            window.setBecomesKeyOnlyIfNeeded_(True)
            # Qt uses the modal panel level for WindowStaysOnTopHint. Keep the
            # interactive captions and bar above OCR when Spaces reorders peers.
            window.setLevel_(AppKit.NSModalPanelWindowLevel + order)
        window.setHidesOnDeactivate_(False)
        window.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces |
            AppKit.NSWindowCollectionBehaviorCanJoinAllApplications |
            AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary |
            AppKit.NSWindowCollectionBehaviorTransient |
            AppKit.NSWindowCollectionBehaviorIgnoresCycle)
        if widget.windowFlags() & Qt.WindowTransparentForInput:
            window.setIgnoresMouseEvents_(True)
    window.setSharingType_(AppKit.NSWindowSharingNone if enabled else AppKit.NSWindowSharingReadOnly)
    return True


def font(size, weight=600):
    f = QFont("PingFang SC")
    f.setPixelSize(max(1, round(size)))
    f.setWeight(QFont.Weight(weight))
    return f


def physical(screen, region=None):
    # Keep the Windows caller's name. ScreenCaptureKit takes points; never apply
    # devicePixelRatio here, even if the frame supplied to OCR was Retina-sized.
    origin = screen.geometry().topLeft()
    if region is None:
        region = QRect(QPoint(0, 0), screen.size())
    return region.translated(origin).getRect()


@dataclass
class Row:
    index: int
    rect: QRectF
    text: str
    font: QFont
    pad: float
    advance: float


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
        results.append(Row(idx, QRectF(x0, y0, bw, bh), text, f, pad, advance))
    return results


def paint_rows(p, drawn, opacity):
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    for row in drawn:
        r, text, f, pad, advance = row.rect, row.text, row.font, row.pad, row.advance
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
    p.restore()


def render(p, width, height, labels, speech=None, zoom=1.0, bilingual=True, opacity=238, shown=None,
           speech_zoom=1.0):
    p.save()
    p.setClipRect(QRectF(0, 0, width, height))
    paint_rows(p, boxes(labels, width, height, zoom, shown), opacity)
    if speech:
        r, data = caption_layout(width, height, labels, speech, speech_zoom, bilingual)
        paint_caption(p, r, data, opacity)
    p.restore()


def caption_layout(width, height, labels, speech, zoom, bilingual):
    """Find a legible caption position that avoids the OCR rows."""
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
    overlay_order = 1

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
        self.setAccessibleName("语音字幕，按住拖动，双击恢复自动位置，右键调节字号")

    def paintEvent(self,event):
        if self.data is None:
            return
        p = QPainter(self)
        try:
            r=QRectF(self.rect())
            paint_caption(p,r,self.data,self.owner.opacity)
            if self.underMouse() or self.offset is not None or self.owner.previewing:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#64e9cf"),1.5))
                pad=self.data[2]*.7
                p.drawRoundedRect(r.adjusted(1,1,-1,-1),pad,pad)
        finally:
            p.end()

    def enterEvent(self,event):
        self.update()

    def leaveEvent(self,event):
        self.update()

    def mousePressEvent(self,event):
        if event.button() == Qt.RightButton:
            self.owner.size_requested.emit()
            event.accept()
            return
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


class RowHandle(QWidget):
    """Only the hovered OCR row accepts input and only while Option is held.

    Leave the full overlay permanently click-through. Querying just the
    modifier state needs neither an event tap nor an Accessibility grant.
    """
    overlay_order = 2

    def __init__(self, owner):
        super().__init__(owner, Qt.Tool | Qt.FramelessWindowHint |
                        Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setScreen(owner.screen())
        self.owner = owner
        self.row = self.offset = None
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName("按住 Option 拖动译文，双击复位")
        self.poll = QTimer(self)
        self.poll.setInterval(50)
        self.poll.timeout.connect(self.track)

    def clear(self):
        self.row = self.offset = None
        self.setCursor(Qt.OpenHandCursor)
        self.hide()

    def track(self):
        if self.offset is not None:
            return
        if QApplication.queryKeyboardModifiers() & Qt.AltModifier:
            self.at_pointer(QCursor.pos())
        elif self.row is not None:
            self.clear()

    def at_pointer(self, pointer):
        pos = self.owner.mapFromGlobal(pointer)
        for row in reversed(self.owner.rows):
            if row.rect.contains(QPointF(pos)):
                self.row = row
                self.place()
                if not self.isVisible():
                    self.show()
                    if not exclude(self) and self.owner.enforce_exclusion:
                        self.clear()
                        self.owner.exclusion_failed.emit()
                return
        self.clear()

    def place(self):
        rect = self.row.rect.toAlignedRect().translated(self.owner.bounds().topLeft())
        self.setGeometry(rect.intersected(self.owner.bounds()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#64e9cf"), 1.5))
        painter.setBrush(QColor(100, 233, 207, 12))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 4, 4)
        painter.end()

    def mousePressEvent(self, event):
        if self.row and event.button() == Qt.LeftButton:
            self.offset = event.globalPosition() - self.row.rect.center()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event):
        if self.offset is not None:
            center = event.globalPosition() - self.offset
            self.owner.place_row(self.row, center)
            self.place()
            self.owner.update()
            event.accept()

    def mouseReleaseEvent(self, event):
        if self.offset is not None and event.button() == Qt.LeftButton:
            self.mouseMoveEvent(event)
            self.owner.save_row(self.row, self.row.rect.center())
            self.offset = None
            self.setCursor(Qt.OpenHandCursor)
            self.owner.flush_rows()
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if self.row and event.button() == Qt.LeftButton:
            self.owner.save_row(self.row, None)
            self.clear()
            self.owner.flush_rows()
            event.accept()


class Overlay(QWidget):
    overlay_order = 0
    position_changed = Signal(object)
    size_requested = Signal()
    exclusion_failed = Signal()
    def __init__(self, screen, rect, zoom, dual, opacity):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint |
                         Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setScreen(screen)
        self.setGeometry(QRect(*rect))
        self.region = rect
        self.zoom, self.dual, self.opacity = zoom, dual, opacity
        self.speech_zoom = 1.
        self.sizing = False
        self.labels, self.spoken = [], None
        self.title_visible = self.screen_visible = self.audio_visible = True
        self.title_ids=set()
        self.title_area=None
        self.anchor = None
        self.previewing = False
        self.caption = Caption(self)
        self.handle = RowHandle(self)
        self.rows = []
        self.row_positions = {}
        self.next_labels = None
        self.expire = QTimer(self)
        self.expire.setSingleShot(True)
        self.expire.timeout.connect(self.clear_audio)
        self.enforce_exclusion = False

    def open(self):
        self.show()
        ok=exclude(self)
        self._layout_rows()
        self._sync()
        return ok

    def hideEvent(self,event):
        self.handle.poll.stop()
        self.handle.clear()
        if self.next_labels is not None:
            self.flush_rows()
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
        self.handle.clear()
        self.flush_rows()
        self._sync()

    def set_title_area(self,area):
        self.title_area=area
        self.handle.clear()
        self.flush_rows()

    def shown(self):
        return visible_indices(self.labels,self.title_ids,self.title_visible,self.screen_visible)

    def visible_labels(self):
        ids=self.shown()
        return [label for idx,label in enumerate(self.labels) if idx in ids]

    def set_labels(self, labels):
        if self.handle.offset is not None:
            self.next_labels = labels
            return
        self.labels=labels
        self.title_ids=headline_indices(labels,*self.region[2:],self.title_area)
        self._layout_rows()
        if self.anchor is None and self.spoken:
            self._sync()

    def flush_rows(self):
        labels = self.next_labels if self.next_labels is not None else self.labels
        self.next_labels = None
        self.set_labels(labels)

    def _slot(self, row):
        # Remember position by layout, never by potentially private OCR text.
        # A small tolerance accommodates OCR jitter in subsequent frames.
        label = self.labels[row.index]
        x, y, title = label.x, label.y, row.index in self.title_ids
        for slot in reversed(self.row_positions):
            if slot[2] == title and abs(slot[0] - x) <= 8 and abs(slot[1] - y) <= 6:
                return slot
        return (x, y, title)

    def place_row(self, row, center):
        rect = row.rect
        rect.moveCenter(center)
        rect.moveLeft(max(0, min(rect.left(), self.width() - rect.width())))
        rect.moveTop(max(0, min(rect.top(), self.height() - rect.height())))

    def save_row(self, row, center):
        slot = self._slot(row)
        self.row_positions.pop(slot, None)
        if center is not None:
            if len(self.row_positions) >= 64:
                self.row_positions.pop(next(iter(self.row_positions)))
            self.row_positions[slot] = center

    def _layout_rows(self):
        self.rows = boxes(self.labels, *self.region[2:], self.zoom, self.shown())
        for row in self.rows:
            center = self.row_positions.get(self._slot(row))
            if center is not None:
                self.place_row(row, center)
        if self.rows and self.isVisible():
            self.handle.track()
            self.handle.poll.start()
        else:
            self.handle.poll.stop()
            self.handle.clear()
        self.update()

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

    def set_speech_size(self, percent, sizing=False):
        self.speech_zoom = max(50, min(200, percent)) / 100.
        self.sizing = sizing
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
        return QRect(*self.region)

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
        if not (self.audio_visible and self.isVisible() and (self.spoken or self.previewing or self.sizing)):
            self._hide_caption()
            return
        cap=self.caption
        if cap.offset is not None:
            return  # Avoid a layout jump while the next phrase arrives mid-drag.
        speech = self.spoken or (("Live news", "新闻直播 · 语音字幕") if self.sizing else
                                 ("","按住拖动语音字幕  ·  双击恢复自动位置"))
        _,_,w,h=self.region
        auto,cap.data=caption_layout(w,h,self.visible_labels(),speech,self.speech_zoom,self.dual)
        bounds=self.bounds()
        cx,cy=self.anchor or (auto.center().x()/w,auto.center().y()/h)
        center=QPointF(bounds.x()+cx*bounds.width(),bounds.y()+cy*bounds.height())
        self._place(center,math.ceil(auto.width()),math.ceil(auto.height()))
        if not cap.isVisible():
            cap.show()
            if not exclude(cap) and self.enforce_exclusion:
                cap.hide()
                self.exclusion_failed.emit()
                return
        cap.update()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            paint_rows(p, self.rows, self.opacity)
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
        exclude(self)
        self.raise_()
        self.activateWindow()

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
