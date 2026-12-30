"""Regression coverage for the offline Chinese translation preview."""
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
import engines
import quality
import news_terms


class ChineseNews(unittest.TestCase):
    def test_midnight_noon_seconds(self):
        for source, expected in [
            ("Gate opens at 12:01 am.", "Gate opens at 00:01."),
            ("Start at 12PM", "Start at 12:00"),
            ("11:32:04 p.m.", "23:32:04."),
            ("1 p.m. The next train", "13:00. The next train"),
            ("I am on route A1. It is 23:30.", "I am on route A1. It is 23:30."),
            ("12.5 AM, 16 PM, 13:72 PM", "12.5 AM, 16 PM, 13:72 PM"),
        ]:
            self.assertEqual(quality._normalize(source, "en"),expected)

    def test_digits(self):
        self.assertEqual(quality._normalize("١٢٬٣٤٥٫٦٪", "ar"),"12,345.6%")
        self.assertEqual(quality._normalize("１２：３０ ۵ ৬ ९ ๑", "ja"),"12:30 5 6 9 1")
        self.assertEqual(quality._repair("成本12.35%，达23,450.25。","", "ko"),"成本12.35%，达23,450.25。")

    def test_automatic_labels_exact_only(self):
        self.assertEqual(news_terms.lookup_auto("速報","zh"),"突发新闻")
        self.assertEqual(news_terms.lookup_auto("Última hora","zh-TW"),"突發新聞")
        self.assertIsNone(news_terms.lookup_auto("速報に続き","zh"))
        self.assertIsNone(news_terms.lookup_auto("LIVE","fr"))
        for src,row in news_terms._ROWS.items():
            for aliases,expected in zip(row.split("|"),news_terms._ZH,strict=True):
                for variant in aliases.split("/"):
                    self.assertEqual(news_terms.lookup(variant,src,"zh"),expected[0])
                    self.assertEqual(news_terms.lookup(variant,src,"zh-TW"),expected[1])

    def test_separate_label_from_time(self):
        self.assertEqual(quality.prepare("BREAKING NEWS: Court sits at 2 pm.","en"),
                         ("突发新闻：",("Court sits at 14:00.",)))
        self.assertEqual(quality.prepare("15:27, 29 March","en"),("",("15:27, 29 March",)))
        self.assertEqual(quality.prepare("La météo: temps calme","fr")[0],"")
        self.assertEqual(quality.prepare("天気：明日は雨","ja")[0],"天气：")

    def test_conditions_keep_context(self):
        long="Unless the government and the union reach an agreement, the strike may last another week."
        self.assertEqual(len(quality.prepare(long,"en")[1]),2)
        for phrase in ("If it rains, stay in.",long.replace("government","government, parliament"),
                       long.replace("union",'"union"'),long.replace("Unless","Despite")):
            self.assertEqual(len(quality.prepare(phrase,"en")[1]),1)
        self.assertEqual(quality.finish(long,"en","zh","",("a","b"),["除非达成协议。","罢工可能继续。"]),
                         "除非达成协议，罢工可能继续。")
        self.assertEqual(quality.finish(long,"en","zh","",("a","b"),["缺失",""]),long)

    def test_negative_and_subject_safety(self):
        self.assertIn("not cancel",quality._normalize("They did not call off the strike.","en"))
        for phrase in ("We called off-duty officers.", "She called off the names.",
                       "The warning was not lifted.", "People leave at 9.", "What is live music?"):
            self.assertEqual(quality._normalize(phrase,"en"),phrase)
        self.assertEqual(quality._repair("学校不会关闭。","Classes are continuing.","en"),"学校不会关闭。")
        self.assertEqual(quality._repair("会议被推迟到周一到周五。","No date.","en"),"会议被推迟到周一到周五。")

    def test_precise_money(self):
        self.assertEqual(quality._repair("总额从850亿英 ?? 升至14亿英 ?? .","Total rose from £850 million to £1.4 billion.","en"),
                         "总额从8.5亿英镑升至14亿英镑。")
        self.assertEqual(quality._money("价值430亿欧元。","It is worth €430 million."),"价值4.3亿欧元。")
        self.assertEqual(quality._money("总价1250美元。","The total was $1,250.75."),"总价1250.75美元。")
        for raw,text in [("$20 and $30","30美元和20美元"),("£7.5m","700万美元"),
                         ("€40 million","不详"),("AUD $2.5 billion","25美元"),
                         ("$3 million and $2 million","5美元"),("£8.22 or less","8元"),
                         ("From $3 to $5 million","从3美元到5美元")]:
            self.assertEqual(quality._money(text,raw),text)

    def test_traditional_roundtrip(self):
        plain="会议将于周五14:05举行。"
        trad=quality.script(plain,"zh-TW")
        self.assertIn("會議",trad)
        self.assertEqual(quality.script(trad,"zh"),plain)

    def test_classifier(self):
        self.assertEqual(quality._repair("至少12架航班被取消。","Flights","en"),"至少12个航班被取消。")
        self.assertEqual(quality._repair("12架飞机","Planes","en"),"12架飞机")

    def test_batch_identity_and_cache(self):
        engine=engines.Translator.__new__(engines.Translator)
        engine._cache=OrderedDict()
        engine._lock=Lock()
        engine._model=Mock()
        engine._sp=SimpleNamespace(encode=lambda x,out_type:[x],decode=lambda l:"".join(l))
        engine._model.translate_batch.side_effect=lambda tokens,**kw:[
            SimpleNamespace(hypotheses=[[x[1]]]) for x in tokens]
        raw="Unless all the participants on both sides reach an agreement, the strike may last another week."
        texts=["LIVE",raw,"22:00","Forecast",raw]
        result=engine.translate(texts,"en","zh")
        self.assertEqual(result[0],"直播")
        self.assertEqual(result[1],result[4])
        self.assertEqual(result[2:4],["22:00","Forecast"])
        self.assertEqual(engine.translate(texts,"en","zh"),result)
        self.assertEqual(engine._model.translate_batch.call_count,1)
        self.assertEqual(len(engine._model.translate_batch.call_args.args[0]),3)
        self.assertEqual(engine.translate(["速報","简体字"],"auto","zh-TW"),["突發新聞","簡體字"])
        self.assertEqual(engine._model.translate_batch.call_count,1)
        nonchinese=["LIVE","At 2 pm.",raw]
        self.assertEqual(engine.translate(nonchinese,"en","fr"),nonchinese)
        self.assertEqual(engine._model.translate_batch.call_count,2)
        extra=[f"New line {i}" for i in range(6)]+[raw+" Next.",raw+" End."]
        results=engine.translate(extra,"en","zh")
        self.assertEqual(len(results),8)
        self.assertEqual(results[:6],extra[:6])
        self.assertEqual(engine._model.translate_batch.call_args.kwargs["max_batch_size"],8)
        self.assertEqual(len(engine._model.translate_batch.call_args.args[0]),10)


if __name__ == "__main__":
    unittest.main()
