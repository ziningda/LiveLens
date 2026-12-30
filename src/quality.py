"""Low-latency Chinese broadcast text preparation. No network or second decoding pass."""
from __future__ import annotations

import re
from decimal import Decimal
from threading import local
import unicodedata

import news_terms

CHINESE = ("zh", "zh-TW")
_local = local()


def script(text: str, target: str) -> str:
    # Keep phrase dictionaries private to the OCR and speech workers.
    key = "s2tw" if target == "zh-TW" else "t2s"
    converter = getattr(_local, key, None)
    if converter is None:
        from opencc import OpenCC
        converter = OpenCC(key)
        setattr(_local,key,converter)
    return converter.convert(text)


_DIGITS = {ord(chr(base + i)): str(i) for base in
           (0x660, 0x6F0, 0x966, 0x9E6, 0xE50, 0xFF10) for i in range(10)}
_DIGITS.update(str.maketrans("٫٬٪％：", ".,%%:"))
_DIGITS.update({ord(c): None for c in "\u200e\u200f\u061c"})
_TIME = re.compile(
    r"(?<![\w:./-])(1[0-2]|0?[1-9])(?::([0-5]\d)(:[0-5]\d)?)?[\s\u202f]*"
    r"([ap])\.?\s?m\b\.?",re.I|re.ASCII)
_PREFIX = re.compile(r"^([^:：]{1,65})[:：]\s*(\S.*)$")
_DELAY = re.compile(r"(?:被)?(推迟|延迟|延期)(?:了)?(?:从|到|至|由)(周[一二三四五六日天]|星期[一二三四五六日天])(?:到|至)(周[一二三四五六日天]|星期[一二三四五六日天])")
_DAY = r"(?:الاثنين|الإثنين|الثلاثاء|الأربعاء|الخميس|الجمعة|السبت|الأحد)"
_TRANSIT = re.compile(r"\b(train|trains|bus|buses|coach|coaches|ferry|ferries|flight|flights|plane|planes|ship|ships)\s+leave(s?)\s+at\s+(?=\d)", re.I)
_EN_MONEY = re.compile(
    r"(?<![\w+−-])([£€$])\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?"
    r"(?:\s*(thousand|million|billion|trillion|bn|mn|[mbk]))?(?![\w]|\.\d|,\d)", re.I)
_CN_MONEY = re.compile(
    r"(?<![\d.,])\d[\d,.千百十万亿]{0,32}\s*(美元|欧元|英镑|英\s*\?\?)")
_UNITS = {"thousand":3, "k":3, "m":6, "mn":6, "million":6,
          "billion":9, "b":9, "bn":9, "trillion":12, "":0}
_CURRENCY = {"£":"英镑", "€":"欧元", "$":"美元"}


def _money(text, raw):
    # Only repair unambiguous 1:1 matches or explicit 'from A to B' ranges.
    # Never guess an amount from a different clause or restore a missing amount.
    matches = list(_EN_MONEY.finditer(raw))
    if not 1 <= len(matches) <= 2 or len(matches)!=sum(raw.count(c) for c in _CURRENCY):
        return text
    found = list(_CN_MONEY.finditer(text))
    if len(matches)!=len(found) or re.search(r"\b(?:CAD|AUD|NZD|HKD|SGD|Canadian|Australian)\b",raw,re.I):
        return text
    if len(matches)==2:
        if not (re.search(r"\bfrom\s*$", raw[:matches[0].start()],re.I) and
                raw[matches[0].end():matches[1].start()].strip().lower()=="to" and
                re.search(r"[从由]\s*$", text[:found[0].start()]) and
                re.fullmatch(r"\s*(?:上升|下降|增加|降低|涨|升|跌|降)?[至到]\s*",
                             text[found[0].end():found[1].start()]) and
                bool(matches[0][4])==bool(matches[1][4])):
            return text
    for source, dest in zip(reversed(matches),reversed(found)):
        symbol, integer, fraction, scale = source.groups()
        currency = _CURRENCY[symbol]
        if not dest[1].startswith(currency[0]) or len(integer)+len(fraction or "")>17:
            continue
        power = _UNITS[(scale or "").lower()]
        number = Decimal(integer.replace(",","")+(fraction or "")).scaleb(power)
        exp, unit = (12,"万亿") if number>=10**12 else (8,"亿") if number>=10**8 else (
            (4,"万") if number>=10**4 else (0,""))
        value = format(number.scaleb(-exp),"f")
        if "." in value:
            value = value.rstrip("0").rstrip(".")
        text = text[:dest.start()]+value+unit+currency+text[dest.end():]
    return re.sub(r"(英镑|美元|欧元)\s*\.$",r"\1。",text)


def _english_news(text):
    # Restore omitted auxiliaries only at the start of short passive headlines.
    text = re.sub(r"^((?:[a-z-]+ ){0,3}(?:warnings?|restrictions?|bans?|sanctions?|alerts?)) lifted(?=$|[.!]| (?:in|after|across|for|on|as|by|at|following)\b)",
                  lambda m:m[1]+(" have" if m[1].lower().endswith("s") else " has")+" been lifted",
                  text, flags=re.I) if not re.search(r"\b(?:was|were|been|is|are|has|have|had|not)\b",text,re.I) else text
    text = re.sub(r"\b(call|calls|called|calling) off(?= (?:(?:the|a|an|its|their|planned|nationwide) ){0,2}(?:strikes?|talks|meetings?|protests?|marches?|visits?|search|matches|games?|flights?|elections?)\b)",
                  lambda m:{"call":"cancel","calls":"cancels","called":"cancelled","calling":"cancelling"}[m[1].lower()],text,flags=re.I)
    text = re.sub(r"\bCabinet split over\b","Cabinet ministers divided over",text)
    text = re.sub(r"(?<=\d) GMT\b", " Greenwich Mean Time",text)
    if re.search(r"\b(?:first|last|next|express|passenger|freight) train (?:is due |scheduled )?to leave at\b",text,re.I):
        text=re.sub(r"\bto leave at\b","to depart at",text,count=1,flags=re.I)
    # Preserve both the quoted sentence and the attribution in one model pass.
    text = re.sub(r'^("[^"]+|“[^”]+),(["”])\s+(said|added|explained|replied|reported)\b',
                  lambda m:m[1]+"."+m[2]+" "+m[3].capitalize(),text,flags=re.I)
    # A single relative clause between a subject and its verb frequently cuts
    # off the predicate in a ticker. Avoid lists, numbers and nested quotations.
    text = re.sub(r"^((?:The|A|An) [\w' -]{2,46}), (which|who) ([^,;:.!?]{3,65}), ((?:is|are|was|were|has|have|will|can|may|could|would|had) )",
                  lambda m:m[1]+" "+("that" if m[2]=="which" else "who")+" "+m[3]+" "+m[4],text)
    text = re.sub(r", (up|down) (\d+(?:\.\d+)? (?:cents|pence|points)) on (\w+)['’]s close\b",
                  lambda m:". "+m[1].capitalize()+" "+m[2]+" compared with "+m[3]+"'s closing price",text,flags=re.I)
    return text
# Only separate leading conditions with an unambiguous boundary and a full main clause.
_CONDITION = {
    "en": r"unless|provided that|if|even if|as long as",
    "fr": r"si|à moins que|même si", "es":r"si|a menos que|aunque",
    "de":r"wenn|falls|sofern", "it":r"se|a meno che", "pt":r"se|a menos que",
    "nl":r"als|tenzij", "ru":r"если|даже если", "uk":r"якщо|навіть якщо",
    "ar":r"إذا|إن لم|ما لم", "fa":r"اگر", "he":r"אם", "hi":r"अगर|यदि",
    "el":r"αν|εάν", "id":r"jika|kalau", "ms":r"jika|sekiranya", "fi":r"jos",
    "pl":r"jeśli|jeżeli", "cs":r"pokud|jestliže", "ro":r"dacă", "sv":r"om",
    "da":r"hvis", "vi":r"nếu", "bn":r"যদি",
}
_CONDITION = {key:re.compile(r"^(?:"+pat+r")\s",re.I) for key,pat in _CONDITION.items()}
_RAIN = {
    "en":"heavy rain","fr":"fortes pluies","es":"fuertes lluvias","de":"starke regen",
    "it":"forti piogge","pt":"fortes chuvas","nl":"zware regen","sv":"kraftiga regnet",
    "da":"kraftige regn","ru":"сильный дождь","uk":"сильний дощ","ja":"大雨","ko":"폭우",
    "el":"έντονες βροχοπτώσεις","ar":"الأمطار الغزيرة","he":"הגשם הכבד","fa":"باران شدید",
    "hi":"भारी बारिश","bn":"ভারী বৃষ্টি","vi":"mưa lớn","ms":"hujan lebat","id":"hujan deras",
    "pl":"ulewne deszcze","tr":"şiddetli yağmur","ro":"ploile abundente","cs":"silný déšť",
    "th":"ตกหนัก","fi":"rankkasade",
}


def _clock(match):
    hour, minute, seconds, half = match.groups()
    hour = int(hour)%12 + (12 if half.lower()=="p" else 0)
    stop = "." if match[0].endswith(".") and (match.end()==len(match.string) or
            re.match(r"\s+[A-Z][a-z]",match.string[match.end():])) else ""
    return f"{hour:02}:{minute or '00'}{seconds or ''}{stop}"


def _normalize(text, src):
    text = unicodedata.normalize("NFC",text).translate(_DIGITS)
    # English "I am" is never a clock; require digits and a meridiem.
    if src=="en" or re.search(r"\d\s*[AP]\.?M\b",text):
        text = _TIME.sub(_clock,text)
    if src=="en":
        text = _english_news(text)
        text = _TRANSIT.sub(lambda m:m[1]+" depart"+m[2]+" at ",text)
        # Separate a supplemental time comparison without splitting a thousands group.
        text = re.sub(r",\s+((?:\d+|[a-z]+)\s+(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\s+(?:earlier|later|sooner)\s+than\b)",
                      lambda m:". "+m[1][0].upper()+m[1][1:], text, flags=re.I)
    elif src=="ja":
        text = re.sub(r"(?<=便が)欠航(?:しました|となりました)", "キャンセルされました", text)
    elif src=="ko":
        # Distinguish crude/oil prices from the similarly spelled unrelated nouns.
        text = re.sub(r"(?<!\w)유가(?=(?:가|는|를|의)?\s*(?:급등|급락|하락|상승|인상|폭락|반등|변동))", "석유 가격", text)
    elif src=="cs":
        # In Czech, "let" can denote a flight or a number of years.
        if re.search(r"zruš|odlož|zpožd|letišt|leteck",text,re.I):
            text = re.sub(r"\bletů\b","leteckých spojů",text)
    elif src=="ar":
        text = re.sub(r"\b(من|إلى) يوم ("+_DAY+r")\b",r"\1 \2",text)
    elif src=="sv":
        text = re.sub(r"\b(bekräftat|bekräftar|bekräfta) uppgiften\b",r"\1 informationen",text)
    return text


def prepare(raw: str, src: str) -> tuple[str,tuple[str,...]]:
    """Keep record identity while batching all translated parts in the original call."""
    prefix=""
    match = _PREFIX.match(raw)
    if match:
        label=news_terms.lookup(match[1],src,"zh")
        if label:
            prefix=label+"："
            raw=match[2]
    text=_normalize(raw,src)
    cond=_CONDITION.get(src)
    # Splitting short dependent clauses can remove needed context. Only split
    # longer statements, keeping decimal and quoted commas within their phrases.
    if cond and cond.match(text) and len(text)>=80 and not re.search(r'["“”«»()]',text):
        clauses=re.split(r"[,،]\s+",text)
        if len(clauses)==2 and min(map(len,clauses))>=14 and min(len(c.split()) for c in clauses)>=3:
            return prefix,tuple(clauses)
    return prefix,(text,)


def _repair(text, original, src):
    if src=="en":
        if re.search(r"\b(?:strong|severe|powerful|intense) storms?\b",original,re.I):
            text=text.replace("强暴暴","强风暴").replace("强烈的暴风暴","强风暴")
        if any(c in original for c in _CURRENCY):
            text=_money(text,original)
        if re.search(r"\b(?:annual |net |quarterly )?profits?\b", original, re.I) and not re.search(r"\binterest\b",original,re.I):
            text=text.replace("年利回收","年度利润").replace("年度净利 ??","年度净利润").replace("利息","利润")
        if re.search(r"\bclose\b",original,re.I) and re.search(r"\b(?:cents|pence|points)\b",original,re.I):
            text=text.replace("关闭价格","收盘价")
        if re.search(r"\bpowerful earthquake\b",original,re.I):
            text=text.replace("强大的地震","强震")
    # Narrow news-specific classifiers. Keep the number, sign and units unchanged.
    text=re.sub(r"(?<=\d)(?:架|次|趟|个)航班", "个航班",text)
    text=re.sub(r"(?<=\d)架飞行(?=被取消|已取消|取消了)", "个航班",text)
    text=re.sub(r"(?<=\d)架列车", "列列车",text)
    if src=="en" and re.search(r"\b(?:last|final) train\b",original,re.I):
        text=text.replace("最后的火车","末班列车").replace("最后一班火车","末班列车")
    if src=="en" and _TRANSIT.search(original):
        text=re.sub(r"((?:列车|火车|巴士|公交车|渡轮|航班|飞机)的?)上班时间",r"\1出发时间",text)
    if src in _RAIN and _RAIN[src].casefold() in original.casefold():
        text=re.sub(r"强烈的雨|强雨", "大雨",text)
        text=re.sub(r"^如果(?:继续下来的大雨|继续下雨|(?:大雨|雨)继续(?:下去|下来|下降))(?=，)",
                    "如果大雨持续",text)
        # "fall" can be mistaken for a decline even in a weather bulletin.
        if "雨" not in text and re.search(r"continu|συνεχισ|ادامه",original,re.I):
            text=re.sub(r"^如果继续下降(?=，)", "如果大雨持续",text)
        text=re.sub(r"学校((?:明天|今天|可能|将|会|临时|暂时|或|要|于|也)*)关闭",r"学校\1停课",text)
        if src in ("ja","ko") and ("休校" in original or "휴교" in original):
            text=re.sub(r"学校((?:明天|今天|可能|将|会)*)休息",r"学校\1停课",text)
        text=re.sub(r"学校可能会于?(明天|今天|后天)停课",r"学校\1可能会停课",text)
        text=text.replace("如果大量的雨继续下来，","如果大雨持续，")
    if "推迟" in text or "延期" in text or "延迟" in text:
        # Distinguish rescheduling from a date range ("postponed until Mon–Fri").
        hint={"ar":("من ","إلى "), "ko":("에서","로"), "vi":("từ ","sang "),
              "id":("dari ","ke "), "he":("מיום ","ליום "), "fa":("از ","به "),
              "cs":(" z "," na "), "el":("από ","για "), "hi":(" से "," तक "),
              "fi":("sta ","hin")}.get(src)
        if "从" in text or hint and all(x in original for x in hint):
            text=_DELAY.sub(r"从\2\1到\3",text)
        text=re.sub(r"从((?:周|星期)[一二三四五六日天])到((?:周|星期)[一二三四五六日天])(?:被)?(推迟|延期|延迟)(?=了?[。！？]?$)",
                    r"从\1\3到\2",text)
    text=re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])","",text)
    # Never convert separators inside prices, URLs, percentages or clock times.
    text=re.sub(r"(?<=[\d%])[,;](?=\s*[一-鿿])",lambda m:"，" if m[0]=="," else "；",text)
    text=re.sub(r"(?<=[\d%])\.$","。",text)
    return text


def finish(original,src,target,prefix,parts,values):
    if not all(values):
        return original
    if len(parts)>1:
        first=values[0].rstrip("，,。.!！；;")
        text=first+"，"+values[1].lstrip("，,")
    else:
        text=values[0]
    text=prefix+_repair(text,original,src)
    return script(text,target) if target=="zh-TW" else text
