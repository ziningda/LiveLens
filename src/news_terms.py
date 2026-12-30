"""Exact, locale-specific broadcast labels. Never rewrite words within a sentence."""
from __future__ import annotations

import unicodedata


# Column order is shared by all rows; "/" separates equivalent captions.
_ZH = (
    ("直播", "直播"), ("突发新闻", "突發新聞"), ("最新消息", "最新消息"),
    ("独家报道", "獨家報導"), ("天气", "天氣"), ("天气预报", "天氣預報"),
    ("体育", "體育"), ("经济", "經濟"), ("国际新闻", "國際新聞"),
    ("财经", "財經"),
)
_ROWS = {
    # live | breaking | latest | exclusive | weather | forecast | sport | economy | world news | business
    "en": "Live|Breaking News|Latest News|Exclusive|Weather|Weather Forecast|Sport/Sports|Economy|World News/International News|Business/Business News",
    "ja": "生中継/生放送/ライブ中継|速報/ニュース速報/緊急速報|最新ニュース/最新情報|独占取材/独占報道|天気|天気予報|スポーツ|経済|国際ニュース/海外ニュース|ビジネス/ビジネスニュース",
    "ko": "생중계/생방송|속보/긴급 속보|최신 뉴스/최신뉴스|단독 보도/단독|날씨|일기예보/일기 예보|스포츠|경제|국제 뉴스/국제뉴스|비즈니스",
    "fr": "En direct/Direct|Alerte info/Info urgente|Dernières nouvelles/Dernières infos|Exclusif/Exclusivité/En exclusivité|Météo|Prévisions météo/Prévisions météorologiques|Sport/Sports|Économie|Actualités internationales/Informations internationales|Finance/Actualité financière",
    "es": "En vivo/En directo|Última hora/Noticias de última hora|Últimas noticias|Exclusiva/En exclusiva|El tiempo|Pronóstico del tiempo/Previsión del tiempo|Deportes|Economía|Noticias internacionales/Noticias del mundo|Negocios/Finanzas",
    "de": "Live/Liveübertragung|Eilmeldung/Eilmeldungen|Neueste Nachrichten/Aktuelle Nachrichten|Exklusiv|Wetter|Wettervorhersage/Wetterprognose|Sport|Wirtschaft|Weltnachrichten/Internationale Nachrichten|Finanzen",
    "it": "In diretta/Diretta|Ultim'ora/Ultim’ora|Ultime notizie|Esclusiva/In esclusiva|Meteo|Previsioni del tempo/Previsioni meteo|Sport|Economia|Notizie dal mondo/Notizie internazionali|Finanza",
    "pt": "Ao vivo/Em direto|Última hora/Notícia de última hora|Últimas notícias|Exclusivo/Exclusiva|Meteorologia|Previsão do tempo|Esportes/Desporto|Economia|Notícias internacionais/Notícias do mundo|Negócios/Finanças",
    "ru": "Прямой эфир/В прямом эфире|Срочные новости/Экстренный выпуск|Последние новости|Эксклюзив|Погода|Прогноз погоды|Спорт|Экономика|Мировые новости/Новости мира|Бизнес/Деловые новости",
    "ar": "مباشر/بث مباشر/على الهواء مباشرة|عاجل/خبر عاجل/أخبار عاجلة|آخر الأخبار/أحدث الأخبار|حصري/تقرير حصري|الطقس/حالة الطقس|توقعات الطقس|الرياضة/رياضة|الاقتصاد/اقتصاد|أخبار العالم/أخبار دولية|أخبار المال والأعمال/مال وأعمال",
    "hi": "लाइव/सीधा प्रसारण|ब्रेकिंग न्यूज़/ब्रेकिंग न्यूज|ताज़ा खबरें/ताजा खबरें|एक्सक्लूसिव|मौसम|मौसम का पूर्वानुमान|खेल समाचार|अर्थव्यवस्था|विश्व समाचार/अंतरराष्ट्रीय समाचार|कारोबार/व्यापार समाचार",
    "th": "ถ่ายทอดสด/รายการสด|ข่าวด่วน|ข่าวล่าสุด|เอ็กซ์คลูซีฟ/รายงานเอ็กซ์คลูซีฟ|สภาพอากาศ|พยากรณ์อากาศ|กีฬา|เศรษฐกิจ|ข่าวต่างประเทศ/ข่าวโลก|ธุรกิจ/ข่าวธุรกิจ",
    "vi": "Trực tiếp/Phát sóng trực tiếp|Tin nóng/Tin khẩn|Tin mới nhất|Độc quyền|Thời tiết|Dự báo thời tiết|Thể thao|Kinh tế|Tin thế giới/Tin tức quốc tế|Kinh doanh/Tài chính",
    "id": "Siaran langsung/Liputan langsung|Berita kilat/Breaking news|Berita terbaru/Berita terkini|Eksklusif|Cuaca|Prakiraan cuaca|Olahraga|Ekonomi|Berita dunia/Berita internasional|Bisnis/Berita bisnis",
    "ms": "Siaran langsung/Secara langsung|Berita tergempar|Berita terkini/Berita terbaru|Eksklusif|Cuaca|Ramalan cuaca|Sukan|Ekonomi|Berita dunia/Berita antarabangsa|Perniagaan/Berita perniagaan",
    "nl": "Live/Rechtstreeks|Breeknieuws/Breaking news|Laatste nieuws/Het laatste nieuws|Exclusief|Het weer|Weersverwachting/Weerbericht|Sport|Economie|Wereldnieuws/Internationaal nieuws|Zakelijk nieuws/Financiën",
    "pl": "Na żywo|Pilne wiadomości/Pilne|Najnowsze wiadomości|Tylko u nas|Pogoda|Prognoza pogody|Sport|Gospodarka|Wiadomości ze świata|Biznes/Finanse",
    "tr": "Canlı/Canlı yayın|Son dakika/Son dakika haberleri|Son haberler/En son haberler|Özel haber|Hava durumu|Hava tahmini|Spor|Ekonomi|Dünya haberleri|Finans/İş dünyası",
    "uk": "Прямий ефір/У прямому ефірі|Термінові новини|Останні новини|Ексклюзив|Погода|Прогноз погоди|Спорт|Економіка|Новини світу/Світові новини|Бізнес",
    "el": "Ζωντανά/Σε απευθείας μετάδοση|Έκτακτη είδηση/Έκτακτες ειδήσεις|Τελευταίες ειδήσεις|Αποκλειστικό|Καιρός|Πρόγνωση καιρού|Αθλητικά|Οικονομία|Διεθνείς ειδήσεις|Επιχειρήσεις",
    "he": "בשידור חי/שידור חי|מבזק חדשות/חדשות מתפרצות|חדשות אחרונות|בלעדי|מזג האוויר|תחזית מזג האוויר|ספורט|כלכלה|חדשות העולם/חדשות מהעולם|עסקים",
    "fa": "پخش زنده|خبر فوری/اخبار فوری|آخرین اخبار|گزارش اختصاصی|آب و هوا/آب‌وهوا|پیش‌بینی هوا/پیش بینی هوا|ورزش|اقتصاد|اخبار جهان/اخبار بین‌الملل|اخبار مالی",
    "bn": "সরাসরি সম্প্রচার/লাইভ|ব্রেকিং নিউজ/জরুরি সংবাদ|সর্বশেষ খবর/সর্বশেষ সংবাদ|এক্সক্লুসিভ|আবহাওয়া|আবহাওয়ার পূর্বাভাস|খেলাধুলা/খেলার খবর|অর্থনীতি|আন্তর্জাতিক সংবাদ/বিশ্ব সংবাদ|ব্যবসা/বাণিজ্য",
    "sv": "Direktsändning/Direkt|Extra nyhet/Breaking news|Senaste nytt/Senaste nyheterna|Exklusivt|Väder|Väderprognos|Sport|Ekonomi|Utrikesnyheter/Världsnyheter|Näringsliv",
    "da": "Direkte/Live|Breaking news|Seneste nyt/Seneste nyheder|Eksklusivt|Vejret|Vejrudsigt|Sport|Økonomi|Udlandsnyheder/Verdensnyheder|Erhverv",
    "cs": "Živě/Přímý přenos|Mimořádná zpráva/Mimořádné zprávy|Nejnovější zprávy|Exkluzivně|Počasí|Předpověď počasí|Sport|Ekonomika|Zprávy ze světa|Byznys/Finance",
    "ro": "În direct/Transmisiune în direct|Știre de ultimă oră/Ultimă oră|Ultimele știri|Exclusiv/În exclusivitate|Vremea|Prognoza meteo|Sport|Economie|Știri internaționale/Știri externe|Afaceri",
    "fi": "Suora lähetys/Suorana|Uutishälytys/Ylimääräinen uutislähetys|Tuoreimmat uutiset/Viimeisimmät uutiset|Yksinoikeudella|Sää|Sääennuste|Urheilu|Talous|Ulkomaan uutiset/Ulkomaanuutiset|Talousuutiset",
}


def _key(text: str, src: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    if src == "tr":
        text = text.replace("I", "ı").replace("İ", "i")
    if src == "el":
        # Greek all-caps captions commonly omit tonos.
        text = unicodedata.normalize("NFD", text).replace("\u0301", "")
    return " ".join(text.casefold().split())


_LABELS = {
    src: {_key(label, src): translation
          for aliases, translation in zip(row.split("|"), _ZH, strict=True)
          for label in aliases.split("/")}
    for src, row in _ROWS.items()
}

# Most short titles have no words useful for language detection. Match only
# unambiguous whole labels in automatic mode, never an arbitrary part of a line.
_known = {}
for _language, _row in _ROWS.items():
    for _group, _translation in zip(_row.split("|"), _ZH, strict=True):
        for _label in _group.split("/"):
            _known.setdefault(_key(_label,"auto"),set()).add(_translation)
_AUTO = {key:next(iter(choices)) for key,choices in _known.items() if len(choices)==1}


def lookup_auto(text: str, target: str) -> str | None:
    if target not in ("zh","zh-TW") or len(text)>96:
        return None
    text = text.strip()
    colon = text[-1:] if text.endswith((":", "：")) else ""
    pair = _AUTO.get(_key(text.removesuffix(colon), "auto"))
    return pair[target=="zh-TW"]+colon if pair else None


def lookup(text: str, src: str, target: str) -> str | None:
    """Return the exact label in the requested Chinese script, or defer to MT."""
    if target not in ("zh", "zh-TW") or src not in _LABELS or len(text) > 96:
        return None
    text = text.strip()
    colon = text[-1:] if text.endswith((":", "：")) else ""
    pair = _LABELS[src].get(_key(text.removesuffix(colon), src))
    return pair[target == "zh-TW"] + colon if pair else None
