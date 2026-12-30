"""Screen worker regressions. Uses only generated pictures."""
import threading
from unittest import TestCase
from unittest.mock import patch

from session import BroadcastRows, Options, Session
from test_news_filter import news_scene


class BroadcastTests(TestCase):
    def test_transient_center_text_and_explicit_area(self):
        selector = BroadcastRows()
        image, lines, expected = news_scene(lower="interview")
        first = selector.read(image, lines, None)
        self.assertIn("LIVE", [line[0] for line in first])
        self.assertNotIn("Nadia Malik", [line[0] for line in first])
        self.assertCountEqual(selector.read(image, lines, None), expected)
        self.assertEqual(selector.read(image, [], None), [])
        image, lines, expected = news_scene()
        chosen = selector.read(image, lines, (.14, .34, .21, .12))
        self.assertIn("OPEN DAILY", [line[0] for line in chosen])
        self.assertCountEqual(selector.read(image, lines, None), expected)

    def test_one_static_image_updates_without_second_ocr_pass(self):
        image, lines, expected = news_scene(lower="presenter")
        opt = Options((0, 0, *image.size),audio=False)
        sess = Session(opt,lambda *args:None,object())
        with patch("session.Recognizer") as engine:
            engine.return_value.read.return_value = lines
            worker = threading.Thread(target=sess._screen,daemon=True)
            worker.start()
            try:
                sess._image_in(image)
                first = sess.frames.get(timeout=1)[1]
                self.assertLess(len(first),len(expected))
                self.assertCountEqual(sess.frames.get(timeout=2)[1],expected)
                engine.return_value.read.assert_called_once()
            finally:
                sess.stop.set()
                worker.join(2)
        self.assertFalse(worker.is_alive())

    def test_news_filter_precedes_translation_and_can_be_disabled(self):
        image, lines, expected = news_scene()
        for news_only in (True, False):
            opt = Options((0, 0, *image.size),audio=False)
            sess = Session(opt,lambda *args:None,object(),news_only=news_only)
            with patch("session.Recognizer") as engine:
                engine.return_value.read.return_value = lines
                worker = threading.Thread(target=sess._screen,daemon=True)
                worker.start()
                try:
                    sess._image_in(image)
                    self.assertCountEqual(sess.frames.get(timeout=1)[1],expected if news_only else lines)
                    if news_only:
                        sess.title_area=(.14,.34,.21,.12)
                        self.assertIn("OPEN DAILY",[r[0] for r in sess.frames.get(timeout=1)[1]])
                        sess.title_area=None
                        self.assertCountEqual(sess.frames.get(timeout=1)[1],expected)
                    engine.return_value.read.assert_called_once()
                finally:
                    sess.stop.set()
                    worker.join(2)
