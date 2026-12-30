"""Use offscreen Qt, the Mac adapters and the unmodified shared v1.1.0 tests."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root/"macdot"), str(root), str(root/"src"), str(root/"tests")]
os.environ.update(QT_QPA_PLATFORM="offscreen", ORT_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1")
from voice import render_local
import main, session, live_audio, live_ocr, overlay
with tempfile.TemporaryDirectory() as scratch:
    # The unchanged Windows news fixture requests these two Arial file names.
    fonts=Path(scratch)/"Fonts"
    fonts.mkdir()
    for fixture_name, native in (("arial.ttf","Arial.ttf"),("arialbd.ttf","Arial Bold.ttf")):
        (fonts/fixture_name).symlink_to(Path("/System/Library/Fonts/Supplemental") / native)
    os.environ["WINDIR"]=scratch
    fixture=Path(scratch)/"fixture.wav"
    fixture.write_bytes(render_local("Welcome to the morning news. Oil prices rose today.", "en"))
    os.environ["NEWS_TEST_WAV"]=str(fixture)
    loader=unittest.defaultTestLoader
    suite=loader.discover(str(root/"macdot/tests"))
    suite.addTests(loader.loadTestsFromNames([
        "test_engines","test_headlines","test_quality","test_news_terms",
        "test_speech_pipeline","test_update_download","test_updates",
    ]))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
