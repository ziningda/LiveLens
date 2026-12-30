"""Use template geometry and generated text only, never desktop input."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from session import Label
from headlines import headline_indices


def row(text, x, y, w, h):
    return Label(text,'',x,y,w,h)


class Headlines(unittest.TestCase):
    def test_market_chart_at_different_resolutions(self):
        # Measured English OCR bounds from sample.newscard at 1280 x 720.
        parts=[("LIVE",66,40,76,27), ("London",197,40,134,27), ("12:30",1138,40,93,27),
               ("MARKET UPDATE",46,152,357,30), ("8,425.60",46,222,297,68), ("+1.8%",382,240,122,34),
               ("European stock markets rise",33,500,773,52),
               ("Investors look ahead to the next central bank meeting",34,595,865,32),
               ("Gold prices reach a new record",223,667,455,32), ("LATEST",33,670,116,23)]
        for scale in (.5,1,1.5,3):
            labels=[row(s,*[round(v*scale) for v in rect]) for s,*rect in parts]
            self.assertEqual(headline_indices(labels,1280*scale,720*scale),{6})

    def test_wrapped_banner(self):
        lines = [row("台北",34,35,95,40),row("強風警報持續",105,682,473,57),
                 row("沿岸交通將受影響",109,764,609,53),row("交通部提醒旅客注意安全",104,871,656,31),
                 row("其他新聞：各地交通恢復正常",90,1014,688,30)]
        self.assertEqual(headline_indices(lines,1920,1080),{1,2})

    def test_two_bands(self):
        labels=[row('ENERGY PRICES FALL',190,80,960,62),row('Paris',33,22,90,25),
                row('NEW AGREEMENT SIGNED',164,802,1078,64)]
        self.assertEqual(headline_indices(labels,1920,1080),{0,2})

    def test_no_banner(self):
        labels=[row('NEWS',21,10,147,45),row('18:05',1100,12,150,52),
                row('I am here with a guest.',305,476,670,32),row('Avery Baker',75,568,307,40),
                row('Reporter',74,621,137,22),row('Today in the city',43,670,869,28)]
        self.assertEqual(headline_indices(labels,1280,720),set())
        self.assertEqual(headline_indices([],1280,720),set())
        self.assertEqual(headline_indices([row('Small caption',56,456,511,21)],1280,720),set())

    def test_table(self):
        labels=[row(word,x,210+i*56,212,28) for i,word in enumerate(('Silver','Copper','Aluminum'))
                for x in (72,496,895)]
        self.assertFalse(headline_indices(labels,1280,720))

    def test_manual_area_replaces_automatic(self):
        lines=[row('WATER LEVELS RISING',30,66,792,64),row('Small type',231,824,215,18),
               row('12:35',125,819,63,30)]
        self.assertEqual(headline_indices(lines,1600,900),{0})
        self.assertEqual(headline_indices(lines,1600,900,(.06,.89,.3,.06)),{1,2})
        self.assertFalse(headline_indices(lines,1600,900,(.8,.9,.2,.1)))

    def test_generated_bulletin(self):
        import live_ocr
        from test_live_ocr import bulletin
        if not any(tag.startswith("en") for tag,_ in live_ocr.languages()):
            self.skipTest("Windows English OCR not installed")
        im=bulletin()
        lines=[row(s,*rect) for s,*rect in live_ocr.recognize(im,'en')]
        picked=[lines[i].raw for i in headline_indices(lines,*im.size)]
        self.assertEqual(len(picked),1)
        self.assertIn('Leaders',picked[0])


if __name__=='__main__':
    unittest.main()
