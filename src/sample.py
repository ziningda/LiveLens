"""Original, generated news test card for running the real local OCR pipeline."""
import math
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainter, QPainterPath, QImage, QFont, QColor, QPen, QLinearGradient


def mark(side=128):
    im = QImage(side, side, QImage.Format_ARGB32)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(side/96,side/96)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#2856dc"))
    p.drawRoundedRect(QRectF(0,0,96,96),23,23)
    p.setPen(QPen(QColor("#ffffff"),6,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    for x,y,d,h in [(20,23,1,1),(76,23,-1,1),(20,73,1,-1),(76,73,-1,-1)]:
        p.drawPolyline([QPointF(x+d*12,y), QPointF(x,y),QPointF(x,y+h*11)])
    p.setPen(QPen(QColor("#9bfff1"),6,Qt.SolidLine,Qt.RoundCap))
    for x,sz in [(32,5),(43,14),(54,8),(65,3)]:
        p.drawLine(x,48-sz,x,48+sz)
    p.end()
    return im


def newscard():
    im = QImage(1280,720,QImage.Format_RGB32)
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    def box(x,y,w,h,c):
        p.fillRect(x,y,w,h,QColor(c))
    def txt(x,base,s,sz,c="#ffffff",bold=True):
        f=QFont("Arial")
        f.setBold(bold)
        f.setPixelSize(sz)
        p.setFont(f)
        p.setPen(QColor(c))
        p.drawText(x,base,s)
    g=QLinearGradient(0,0,1270,425)
    g.setColorAt(0,QColor("#102d4e"))
    g.setColorAt(1,QColor("#07162e"))
    p.fillRect(0,0,1280,720,g)
    for x in range(30,1280,96):
        box(x,95,1,365,"#25405a")
    for y in range(101,467,56):
        box(28,y,1224,1,"#25405a")
    line=QPainterPath(QPointF(28,410))
    for i in range(1,132):
        x=28+i*9.36
        y=414-2.12*i+22*math.sin(.15*i)+11*math.sin(.65*i)+7*math.sin(2.33*i)+47*math.exp(-((i-88)/6)**2)
        line.lineTo(x,y)
    area=QPainterPath(line)
    area.lineTo(x,470)
    area.lineTo(28,470)
    area.closeSubpath()
    g=QLinearGradient(0,160,0,470)
    g.setColorAt(0,QColor(36,225,187,140))
    g.setColorAt(1,QColor(36,225,187,0))
    p.fillPath(area,g)
    p.setPen(QPen(QColor("#42ecc5"),5,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    p.drawPath(line)
    p.setBrush(QColor("#a5ffe9"))
    p.drawEllipse(QPointF(x,y),7,7)
    box(30,26,141,56,"#cd2141")
    txt(63,67,"LIVE",36)
    txt(194,67,"London",38)
    txt(1135,67,"12:30",38)
    txt(44,182,"MARKET UPDATE",42)
    txt(43,278,"8,425.60",78)
    txt(380,272,"+1.8%",44,"#5bf3cf")
    box(0,468,1280,105,"#f7fafc")
    txt(29,541,"European stock markets rise",57,"#0c213b")
    box(0,573,1280,72,"#a91f36")
    txt(32,620,"Investors look ahead to the next central bank meeting",34)
    box(0,645,1280,75,"#07182d")
    box(0,645,197,75,"#df2947")
    txt(31,692,"LATEST",31)
    txt(222,692,"Gold prices reach a new record",33,bold=False)
    p.end()
    return im


def to_pil(im):
    from PIL import Image
    im = im.convertToFormat(QImage.Format_RGB888)
    return Image.frombytes("RGB",(im.width(),im.height()),bytes(im.constBits()),"raw","RGB",im.bytesPerLine())

