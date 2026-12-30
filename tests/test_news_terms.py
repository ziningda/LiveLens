"""Exact standalone TV captions in each non-Chinese source locale."""
from pathlib import Path
import sys
import unittest
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from engines import LANGUAGES
from news_terms import lookup


class NewsTerms(unittest.TestCase):
    def test_live_all_28(self):
        captions = {
            "en":"LIVE", "ja":"生中継", "ko":"생방송", "fr":"EN DIRECT",
            "es":"En vivo", "de":"Live", "it":"In diretta", "pt":"Ao vivo",
            "ru":"ПРЯМОЙ ЭФИР", "ar":"بث مباشر", "hi":"सीधा प्रसारण",
            "th":"ถ่ายทอดสด", "vi":"TRỰC TIẾP", "id":"Siaran langsung",
            "ms":"Secara langsung", "nl":"Rechtstreeks", "pl":"Na żywo",
            "tr":"CANLI YAYIN", "uk":"Прямий ефір", "el":"ΖΩΝΤΑΝΑ",
            "he":"שידור חי", "fa":"پخش زنده", "bn":"সরাসরি সম্প্রচার",
            "sv":"Direktsändning", "da":"Direkte", "cs":"Živě",
            "ro":"În direct", "fi":"Suora lähetys",
        }
        self.assertEqual(set(captions), set(LANGUAGES) - {"zh","zh-TW"})
        for language, label in captions.items():
            with self.subTest(language=language):
                self.assertEqual(lookup(label, language, "zh"), "直播")
                self.assertEqual(lookup(label, language, "zh-TW"), "直播")

    def test_sections_and_script(self):
        for lang, label, simple, traditional in [
            ("ar","عاجل","突发新闻","突發新聞"),
            ("ja","最新ニュース","最新消息","最新消息"),
            ("ko","단독 보도","独家报道","獨家報導"),
            ("fr","MÉTÉO","天气","天氣"),
            ("fi","Sääennuste","天气预报","天氣預報"),
            ("pt","Esportes","体育","體育"),
            ("el","ΟΙΚΟΝΟΜΙΑ","经济","經濟"),
            ("es","Noticias internacionales","国际新闻","國際新聞"),
            ("tr","İŞ DÜNYASI","财经","財經"),
        ]:
            with self.subTest(language=lang):
                self.assertEqual(lookup(label,lang,"zh"),simple)
                self.assertEqual(lookup(label,lang,"zh-TW"),traditional)

    def test_typographic_variants(self):
        self.assertEqual(lookup(" Ｂｒｅａｋｉｎｇ　ＮＥＷＳ ： ","en","zh-TW"),"突發新聞：")
        self.assertEqual(lookup(" En \t direct : ","fr","zh"),"直播:")
        self.assertEqual(lookup(unicodedata.normalize("NFD","Météo"),"fr","zh"),"天气")
        self.assertEqual(lookup("ｽﾎﾟｰﾂ","ja","zh"),"体育")

    def test_no_substrings_or_wrong_direction(self):
        for label in ("","live::","live video","We live in Paris.","sports car",
                      "Breaking News: talks resume","Business is booming","Latest news!"):
            self.assertIsNone(lookup(label,"en","zh"),label)
        self.assertIsNone(lookup("Météo","en","zh"))
        self.assertIsNone(lookup("Sports","en","fr"))
        self.assertIsNone(lookup("Live","auto","zh"))
        self.assertIsNone(lookup("天气","zh","zh-TW"))


if __name__ == "__main__":
    unittest.main()
