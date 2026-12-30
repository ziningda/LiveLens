"""Partition OCR rows using broadcast layout, with an optional explicit title band."""
from __future__ import annotations

from statistics import median
import unicodedata


def _in_area(line, rect):
    left, top, right, bottom = rect
    x, y, w, h = line.x, line.y, line.w, line.h
    if w <= 0 or h <= 0:
        return False
    if left <= x+w/2 <= right and top <= y+h/2 <= bottom:
        return True
    dx = max(0, min(right, x+w) - max(left, x))
    dy = max(0, min(bottom, y+h) - max(top, y))
    return dx*dy >= .55*w*h


def _quality(line, width, height, ordinary):
    """Score potential anchor rows. A frame need not contain a headline."""
    text = " ".join(line.raw.split())
    chars = sum(c.isalpha() for c in text)
    wide = sum(c.isalpha() and unicodedata.east_asian_width(c) in "WF" for c in text)
    x, w, h = line.x/width, line.w/width, line.h/height
    y = (line.y+line.h/2)/height
    if chars < 4 or w < .155 or h < .027 or h > .27 or y > .925:
        return 0
    # Reject numeric scores, clocks, narrow badges and vertical side panels.
    if chars < sum(c.isdigit() for c in text) or x > .49 or w < h*2.0:
        return 0
    if y > .88 and (w > .78 or h < .047):
        return 0
    if y < .10 and w < .30 and h < .058:
        return 0
    words = text.split()
    if wide < 4 and len(words) <= 3 and w < .36:
        # Short title-case name or place, e.g. the guest's name on a strap.
        if all(word.istitle() for word in words) or (len(words) == 1 and chars < 10):
            return 0
        if len(words) < 3 and w < .30 and h < .058:
            return 0
    center = abs(x+w/2-.5) < .06
    lower = .59 <= y <= .92
    sentence_end = text.endswith((".", "。", "…", "!", "！", "؟", "”"))
    if lower and center and (h < .041 or sentence_end and h < .062):
        return 0
    if h < .037 and (line.h < ordinary*1.15 or w < .34):
        return 0
    if w < .235 and h < .047:
        return 0
    # Prefer large, left-aligned news banners over a line of spoken dialogue.
    score = min(h, .11)*100 + min(w,.65)*3
    if x < .14:
        score += .8
    if lower or y < .26:
        score += .6
    if lower and center and x > .12:
        score -= 1.2
    if sentence_end:
        score -= 1.2
    if h < .045 and line.h < ordinary*1.09:
        score -= .8
    return score


def _same_title(a, b, width):
    """A wrapped title or OCR-split continuation has similar type and spacing."""
    h = max(a.h,b.h)
    if min(a.h,b.h) < .78*h:
        return False
    cy = abs((a.y+a.h/2)-(b.y+b.h/2))
    if cy < h*.45:
        gap = max(a.x,b.x)-min(a.x+a.w,b.x+b.w)
        return -.03*width <= gap <= 1.3*h
    aligned = (abs(a.x-b.x) <= .048*width or
               abs((a.x+a.w/2)-(b.x+b.w/2)) <= .052*width)
    return aligned and .72*h <= cy <= 1.78*h


def headline_indices(labels, width, height, area=None) -> set[int]:
    """Return indices into labels. An explicit normalized (x,y,w,h) wins outright."""
    if width <= 0 or height <= 0 or not labels:
        return set()
    if area is not None:
        x, y, w, h = area
        if w <= 0 or h <= 0:
            return set()
        rect = x*width, y*height, (x+w)*width, (y+h)*height
        return {i for i,row in enumerate(labels) if _in_area(row, rect)}

    ordinary = median([row.h for row in labels if row.h > 0] or [height*.03])
    scores = [_quality(row,width,height,ordinary) for row in labels]
    best = max(range(len(labels)), key=scores.__getitem__)
    if scores[best] < 5.65:
        return set()
    anchors = {best}
    # Allow two genuinely prominent, widely separated headline bands.
    opposite = [i for i,r in enumerate(labels)
                if abs(r.y-labels[best].y) > height*.39 and r.w >= width*.38
                and r.h >= .8*labels[best].h and scores[i] >= max(7, scores[best]*.85)]
    if opposite:
        anchors.add(max(opposite, key=scores.__getitem__))
    result = set(anchors)
    for i, row in enumerate(labels):
        if (i in anchors or row.w < .09*width or row.y+row.h/2 > .93*height
                or sum(c.isalpha() for c in row.raw) < 4):
            continue
        if any(_same_title(labels[j],row,width) for j in anchors):
            result.add(i)
    return result
