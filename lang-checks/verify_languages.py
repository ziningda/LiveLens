"""Offline language smoke test. Run with python -B, from any working directory.

Verifies the shipped model files, 30 source and 30 target selections against a
single synthetic news headline, all Whisper language tokens, and synthetic
English speech recognition. Does not try to score translation quality.
"""
from pathlib import Path
import argparse
import gc
import json
import os
import re
import sys
import wave

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import numpy as np
import soxr
import engines
from faster_whisper.tokenizer import Tokenizer

EXAMPLES = {
    "zh": "今天石油价格上涨了。",
    "zh-TW": "今天石油價格上漲了。",
    "en": "Oil prices rose today.",
    "ja": "今日、原油価格が上昇しました。",
    "ko": "오늘 유가가 상승했습니다.",
    "fr": "Les prix du pétrole ont augmenté aujourd'hui.",
    "es": "Los precios del petróleo subieron hoy.",
    "de": "Die Ölpreise sind heute gestiegen.",
    "it": "I prezzi del petrolio sono aumentati oggi.",
    "pt": "Os preços do petróleo subiram hoje.",
    "ru": "Сегодня цены на нефть выросли.",
    "ar": "ارتفعت أسعار النفط اليوم.",
    "hi": "आज तेल की कीमतें बढ़ीं।",
    "th": "วันนี้ราคาน้ำมันปรับตัวสูงขึ้น",
    "vi": "Giá dầu đã tăng hôm nay.",
    "id": "Harga minyak naik hari ini.",
    "ms": "Harga minyak meningkat hari ini.",
    "nl": "De olieprijzen zijn vandaag gestegen.",
    "pl": "Ceny ropy dzisiaj wzrosły.",
    "tr": "Petrol fiyatları bugün yükseldi.",
    "uk": "Сьогодні ціни на нафту зросли.",
    "el": "Οι τιμές του πετρελαίου αυξήθηκαν σήμερα.",
    "he": "מחירי הנפט עלו היום.",
    "fa": "قیمت نفت امروز افزایش یافت.",
    "bn": "আজ তেলের দাম বেড়েছে।",
    "sv": "Oljepriserna steg i dag.",
    "da": "Oliepriserne steg i dag.",
    "cs": "Ceny ropy dnes vzrostly.",
    "ro": "Prețurile petrolului au crescut astăzi.",
    "fi": "Öljyn hinta nousi tänään.",
}

SCRIPTS = {
    "zh": "[一-鿿]", "zh-TW": "[一-鿿]", "ja": "[ぁ-ヿ一-鿿]", "ko": "[가-힣]",
    "ru": "[а-яА-Я]", "uk": "[а-яА-ЯіїєґІЇЄҐ]", "ar": "[\u0600-\u06ff]",
    "fa": "[\u0600-\u06ff]", "hi": "[\u0900-\u097f]", "th": "[\u0e00-\u0e7f]",
    "bn": "[\u0980-\u09ff]", "he": "[\u0590-\u05ff]", "el": "[\u0370-\u03ff]",
}


def check_text(src, dst, example, translated):
    assert translated and translated != example, (src, dst, example, translated)
    assert re.search(SCRIPTS.get(dst, "[a-zA-Z]"), translated), (src, dst, translated)
    assert "⁇" not in translated and "�" not in translated, (src, dst, translated)


def translation_checks(models, report):
    assert set(EXAMPLES) == set(engines.LANGUAGES)
    words = set((models / "nllb" / "shared_vocabulary.txt").read_text(encoding="utf-8").splitlines())
    assert all(tag in words for _, tag in engines._SPECS.values())
    translator = engines.Translator()
    for code, text in EXAMPLES.items():
        other = "en" if code != "en" else "zh"
        from_code = translator.translate([text], code, other)[0]
        into_code = translator.translate([EXAMPLES[other]], other, code)[0]
        report["translations"][code] = {
            "example": text, "paired_with": other,
            "from_language": from_code, "into_language": into_code
        }
        print(code, "to", other, from_code, "from", other, into_code, flush=True)
        check_text(code, other, text, from_code)
        check_text(other, code, EXAMPLES[other], into_code)
    for src, dst in (("zh", "zh-TW"), ("zh-TW", "zh")):
        converted = translator.translate([EXAMPLES[src]], src, dst)[0]
        print(src, "to", dst, converted)
        report["chinese_script"][dst] = converted


def speech_checks(wav, report):
    with wave.open(str(wav), "rb") as audio:
        assert audio.getnchannels() == 1 and audio.getsampwidth() == 2
        signal = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
        samples = soxr.resample(signal.astype(np.float32)/32768, audio.getframerate(), 16000)
    for model in ("tiny", "base", "small"):
        recognizer = engines.Speech(model)
        decoder = recognizer._model
        tokens = {}
        for code in EXAMPLES:
            mapped = "zh" if code == "zh-TW" else code
            assert mapped in decoder.supported_languages, (model, code)
            tokenizer = Tokenizer(decoder.hf_tokenizer, decoder.model.is_multilingual,
                                  task="transcribe", language=mapped)
            assert tokenizer.language is not None
            assert decoder.hf_tokenizer.id_to_token(tokenizer.language) == f"<|{mapped}|>"
            tokens[code] = mapped
        text, lang = recognizer.transcribe(samples, "en")
        print(model, len(tokens), "speech selections", lang, text, flush=True)
        assert lang == "en" and re.search("[a-z]", text.lower())
        report["speech"][model] = {"mapping": tokens, "english_fixture": text}
        del recognizer, decoder, tokenizer
        gc.collect()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", type=Path, default=ROOT / "src" / "models")
    parser.add_argument("--wav", type=Path, default=ROOT / "sample.wav")
    args = parser.parse_args()
    # Avoid passing by accident if the model exists only in the developer cache.
    engines._model_dir = lambda name: args.models / name
    report = {"translations": {}, "chinese_script": {}, "speech": {}, "complete": False}
    try:
        translation_checks(args.models, report)
        gc.collect()
        speech_checks(args.wav, report)
        report["complete"] = True
    finally:
        (BASE / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
