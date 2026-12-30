"""Select broadcast graphics from OCR rectangles, without retaining any frames."""
from __future__ import annotations

import re
import unicodedata

import numpy as np
from PIL import Image

Line = tuple[str, int, int, int, int]

# Match complete controls only. "Play" alone is a control, "Play resumes" is news.
_CONTROL = re.compile(
    r"(?:play(?: video)?|pause|replay|resume|skip(?: ad[s]?)?|mute|unmute|volume|"
    r"(?:exit |enter )?full ?screen|full|screen|picture.in.picture|theat(?:er|re) mode|auto ?play|"
    r"settings|playback speed|quality|subtitles?(?:/cc)?|captions?|closed captions?|cc|"
    r"watch(?: later| now| on youtube)?|subscribe|subscribed|sign [iu]n|log in|register|"
    r"share|like|dislike|save|search|menu|home|next|previous|back|close|cancel|"
    r"you ?tube|recommended|comments?|accept(?: all)? cookies|"
    r"播放|暂停|全屏|退出全屏|字幕|设置|分享|订阅|静音|取消静音|登录|搜索|"
    r"(?:[0-9]+[.: ]?)+(?:p|x|kbps|fps|hd|p hd|k))", re.I)
_WEB = re.compile(r"(?:https?://|www\.|\b[\w.-]+\.(?:com|net|org|co\.uk|html?)(?:\b|/)|[\w.]+@\w+\.)", re.I)
_BADGE = re.compile(
    r"(?:live(?: now)?|on air|breaking(?: news)?|latest(?: news)?|headlines|news(?: alert| update)?|"
    r"bbc(?: news)?|cnn|sky news|al jazeera|reuters|直播|现场|現場|快讯|快訊|速報|生中継|"
    r"en direct|en vivo|directo|ao vivo|diretta|прямой эфир|مباشر)", re.I)
_SECTION = re.compile(r"(?:market|markets|weather|business|news|sport|sports|traffic|election) "
                      r"(?:update|report|forecast|results|headlines|news)", re.I)


def in_title_area(line, area, width, height):
    """Use the same centre/overlap rule as the title classifier."""
    if area is None:
        return False
    _, x, y, w, h = line
    a, b, c, d = area
    if c <= 0 or d <= 0:
        return False
    left, top, right, bottom = a*width, b*height, (a+c)*width, (b+d)*height
    dx = max(0., min(right, x+w) - max(left, x))
    dy = max(0., min(bottom, y+h) - max(top, y))
    return ((left <= x+w/2 <= right and top <= y+h/2 <= bottom)
            or dx*dy >= .55*w*h)


def _readable(text):
    if not text or len(text) > 240 or _WEB.search(text) or _CONTROL.fullmatch(text):
        return False
    letters = sum(ch.isalpha() for ch in text)
    if letters < 2 or letters < .42*len(text):
        return False
    if letters == 2 and text.upper() not in {"US","UK","UN","EU","PM","VP"}:
        if not any(unicodedata.east_asian_width(ch) in "WF" for ch in text):
            return False
    if re.search(r"(.)\1{4,}|[|_~^]{2,}|[{}<>\\�]", text):
        return False
    words = text.split()
    if text.isascii() and len(words) >= 3 and sum(len(w)==1 for w in words) > .6*len(words):
        return False
    return True


def _band(image, line):
    """Return evidence of a horizontal bar immediately surrounding the text.

    Sample at most 64 x 128 points, regardless of the display resolution. A
    graphic introduces an aligned colour discontinuity across most columns.
    A translucent strap may vary considerably *along* its length, so compare
    each column with itself, not with an assumed solid colour or palette.
    """
    _, x, y, w, h = line
    # Inside the scene, distinguish tightly padded annotations from oversized
    # backing boards, such as a storefront sign or lettering on a vehicle.
    tight = .24 < (y+h/2)/image.height < .57 and w < .30*image.width
    reach = max(4, round(h*(.88 if tight else 1.65)))
    top, bottom = max(0, y-reach), min(image.height, y+h+reach)
    cols, rows = min(64, w), min(128, bottom-top)
    sample = image.resize((cols, rows), Image.Resampling.NEAREST, box=(x,top,x+w,bottom))
    pixels = np.asarray(sample if sample.mode=="RGB" else sample.convert("RGB"), dtype=np.int16)
    pitch = (bottom-top)/rows
    # Repeating windows, fences and railings can look like both a line of
    # letters and a stack of horizontal straps to OCR. Their vertical stripes
    # have no cross-strokes, counters or curves inside the glyph bounds.
    lo = round((y-top+h*.12)/pitch)
    hi = round((y-top+h*.88)/pitch)
    ink = pixels[lo:hi]
    if len(ink) >= 3:
        strokes = np.ptp(ink, axis=0).max(axis=1)
        if (strokes > 38).mean() < .16 and np.ptp(ink, axis=(0,1)).max() > 30:
            return False, False
    # Two samples apart still detects rescaled and anti-aliased boundaries.
    steps = max(1, min(3, round(h*.08/pitch)))
    change = pixels[steps:] - pixels[:-steps]
    # Require an edge with a consistent colour direction. Unrelated texture
    # across the line is unlikely to have the same signed jump in most columns.
    support = np.maximum((change >= 20).mean(axis=1), (change <= -20).mean(axis=1)).max(axis=1)
    positions = top + (np.arange(len(change)) + .5 + steps/2) * pitch
    margin = max(1., .06*h)
    above = support[positions <= y+margin].max(initial=0.)
    below = support[positions >= y+h-margin].max(initial=0.)
    if max(above,below) < .67:
        return False, False
    # At a frame edge the other boundary of a ticker may be cropped off.
    boxed = (min(above,below) >= .62 or
             (above >= .75 and image.height-y-h <= h) or
             (below >= .75 and y <= h))
    return bool(boxed), bool(max(above,below) >= .83)


def _next_to(line, badge):
    _, x,y,w,h = line
    _, a,b,c,d = badge
    size = max(h,d)
    gap = max(a-x-w,x-a-c)
    return (abs(y+h/2-b-d/2) <= .55*size and -.25*size <= gap <= 3.8*size
            and min(h,d) >= .48*size)


class NewsFilter:
    """Stateless first pass. Preserve OCR order, text and original coordinates."""

    def select(self, image: Image.Image, lines: list[Line], title_area=None) -> list[Line]:
        width, height = image.size
        if not lines or width <= 0 or height <= 0:
            return []
        keep, candidates, controls = set(), [], []
        for index, line in enumerate(lines):
            raw, x, y, w, h = line
            if w <= 0 or h <= 0 or not raw.strip():
                continue
            if in_title_area(line,title_area,width,height):
                keep.add(index)
                continue
            if (x < 0 or y < 0 or x+w > width or y+h > height or
                    h < max(5, height*.012) or h > height*.16 or w < h*1.12):
                continue
            text = " ".join(raw.split()).strip(" |•▶▸")
            if _readable(text):
                candidates.append((index, line, text))
            elif len(controls) < 40 and (_CONTROL.fullmatch(text) or _WEB.search(text)):
                controls.append((y+h/2,h))

        # Keep noisy pages bounded. A densely typeset page is not a telecast.
        if len(candidates) > 40:
            return [line for i,line in enumerate(lines) if i in keep]
        # A web navigation strip can also say LIVE or NEWS. Ignore the whole
        # baseline if two distinct controls were recognised alongside it.
        if len(controls) >= 2:
            candidates = [
                entry for entry in candidates
                if sum(abs(entry[1][2]+entry[1][4]/2-cy) <= .55*ch for cy,ch in controls) < 2
            ]
        dense = len(candidates) > 15
        badges = []
        for i, line, text in candidates:
            _, x,y,w,h = line
            cy = (y+h/2)/height
            side = x < .27*width or x+w > .73*width
            if (cy < .24 or cy > .60) and side and _BADGE.fullmatch(text):
                badges.append(line)
                if not dense or _band(image,line)[0]:
                    keep.add(i)

        for i, line, text in candidates:
            if i in keep:
                continue
            _, x,y,w,h = line
            cy = (y+h/2)/height
            lower = cy >= .57
            upper = cy <= .24
            wide = w >= .18*width
            if not dense and (upper or lower):
                if any(_next_to(line,badge) for badge in badges):
                    keep.add(i)
                    continue
                if badges and _SECTION.fullmatch(text) and wide and h >= .03*height:
                    keep.add(i)
                    continue
            box, edge = _band(image,line)
            if dense:
                if box and lower and w >= .25*width and h >= .023*height:
                    keep.add(i)
            elif box:
                # Small fragments in the middle of a scene are rarely graphics.
                if lower or upper or (w >= .065*width and w >= 3*h and h >= .018*height):
                    keep.add(i)
            elif edge and lower and wide and w >= 6*h:
                # A multi-line lower third often has only one visible boundary
                # near each line. Don't promote plain large text in the scene.
                keep.add(i)

        return [line for i,line in enumerate(lines) if i in keep]
