"""Local, CPU-only NLLB and Whisper adapters. Importing this module is cheap."""

from __future__ import annotations

import os
import re
import sys
from collections import OrderedDict
from functools import lru_cache
import logging
import quality
import news_terms
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np


# The keys are also valid Whisper codes except zh-TW, mapped to zh for ASR.
_SPECS = {
    "zh": ("简体中文", "zho_Hans"),
    "zh-TW": ("繁体中文", "zho_Hant"),
    "en": ("英语", "eng_Latn"),
    "ja": ("日语", "jpn_Jpan"),
    "ko": ("韩语", "kor_Hang"),
    "fr": ("法语", "fra_Latn"),
    "es": ("西班牙语", "spa_Latn"),
    "de": ("德语", "deu_Latn"),
    "it": ("意大利语", "ita_Latn"),
    "pt": ("葡萄牙语", "por_Latn"),
    "ru": ("俄语", "rus_Cyrl"),
    "ar": ("阿拉伯语", "arb_Arab"),
    "hi": ("印地语", "hin_Deva"),
    "th": ("泰语", "tha_Thai"),
    "vi": ("越南语", "vie_Latn"),
    "id": ("印度尼西亚语", "ind_Latn"),
    "ms": ("马来语", "zsm_Latn"),
    "nl": ("荷兰语", "nld_Latn"),
    "pl": ("波兰语", "pol_Latn"),
    "tr": ("土耳其语", "tur_Latn"),
    "uk": ("乌克兰语", "ukr_Cyrl"),
    "el": ("希腊语", "ell_Grek"),
    "he": ("希伯来语", "heb_Hebr"),
    "fa": ("波斯语", "pes_Arab"),
    "bn": ("孟加拉语", "ben_Beng"),
    "sv": ("瑞典语", "swe_Latn"),
    "da": ("丹麦语", "dan_Latn"),
    "cs": ("捷克语", "ces_Latn"),
    "ro": ("罗马尼亚语", "ron_Latn"),
    "fi": ("芬兰语", "fin_Latn"),
}
LANGUAGES = {code: label for code, (label, _) in _SPECS.items()}
_LANG_TAGS = {tag for _, tag in _SPECS.values()}
_ASR_MODELS = {"tiny", "base", "small"}

# Short standalone labels on a broadcast often have a different meaning from
# ordinary prose. Never substitute these inside a sentence or headline.
_ZH_NEWS = {
    "LIVE": ("直播", "直播"),
    "LIVE NOW": ("正在直播", "正在直播"),
    "ON AIR": ("播出中", "播出中"),
    "BBC NEWS": ("BBC 新闻", "BBC 新聞"),
    "BBC WORLD NEWS": ("BBC 世界新闻", "BBC 世界新聞"),
    "NEWS": ("新闻", "新聞"),
    "WORLD": ("国际", "國際"),
    "WORLD NEWS": ("国际新闻", "國際新聞"),
    "BREAKING": ("快讯", "快訊"),
    "BREAKING NEWS": ("突发新闻", "突發新聞"),
    "NEWS ALERT": ("新闻快讯", "新聞快訊"),
    "LATEST NEWS": ("最新消息", "最新消息"),
    "LATEST": ("最新消息", "最新消息"),
    "NEWS UPDATE": ("新闻快报", "新聞快報"),
    "TOP STORIES": ("要闻", "要聞"),
    "HEADLINES": ("新闻头条", "新聞頭條"),
    "ANALYSIS": ("分析", "分析"),
    "EXCLUSIVE": ("独家报道", "獨家報導"),
    "WEATHER": ("天气", "天氣"),
    "WEATHER FORECAST": ("天气预报", "天氣預報"),
    "SPORT": ("体育", "體育"),
    "SPORTS": ("体育", "體育"),
    "BUSINESS": ("财经", "財經"),
    "MARKETS": ("市场行情", "市場行情"),
    "MARKET UPDATE": ("市场动态", "市場動態"),
    "GOLD": ("黄金", "黃金"),
    "SILVER": ("白银", "白銀"),
    "COPPER": ("铜", "銅"),
    "CRUDE OIL": ("原油", "原油"),
    "BRENT CRUDE": ("布伦特原油", "布蘭特原油"),
    "NATURAL GAS": ("天然气", "天然氣"),
    "EARLIER": ("早些时候", "稍早"),
    "FILE": ("资料画面", "資料畫面"),
    "COMING UP": ("稍后播出", "稍後播出"),
}
_VALUE = re.compile(
    r"(?:(?:UTC|GMT|BST|EST|EDT|CET)\s*)?[$€£¥+\-−▲▼\d][\d\s:.,/%+\-−]*"
    r"(?:°[CF]?|AM|PM|UTC|GMT|BST|EST|EDT|CET|USD|GBP|EUR|JPY|CNY)?", re.I
)
_LABEL = re.compile(r"([A-Za-z ]+?)(\s*[:：]|\s+[$€£¥+\-−▲▼\d].*)?")


def _model_dir(name: str) -> Path:
    app = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    paths = [app / "models" / name]
    if hasattr(sys, "_MEIPASS"):
        paths.append(Path(sys._MEIPASS) / "models" / name)
    repo = ("JustFrederik--nllb-200-distilled-600M-ct2-int8"
            if name == "nllb" else f"Systran--faster-whisper-{name}")
    default_cache = Path.home() / ".cache" / "huggingface" / "hub"
    hf_home = Path(os.environ.get("HF_HOME", default_cache.parent))
    cache = Path(os.environ.get("HF_HUB_CACHE", hf_home / "hub"))
    for root in dict.fromkeys((cache, default_cache)):
        hub = root / ("models--" + repo)
        try:
            revision = (hub / "refs" / "main").read_text(encoding="utf-8").strip()
            if re.fullmatch("[0-9a-f]{40}", revision):
                paths.append(hub / "snapshots" / revision)
        except OSError:
            pass
        paths.extend(sorted((hub / "snapshots").glob("*")))

    required = ["model.bin", "config.json"]
    required.extend(["sentencepiece.bpe.model", "shared_vocabulary.txt"]
                    if name == "nllb" else ["tokenizer.json", "vocabulary.txt"])
    for folder in paths:
        if all((folder / item).is_file() for item in required):
            return folder
    raise RuntimeError(f"未找到完整的离线模型 {name}。请将模型文件放到 {paths[0]}。")


_SCRIPT_HINTS = [
    (re.compile(characters), code)
    for characters, code in [
        ("[ぁ-ヿｦ-ﾝ]", "ja"), ("[가-힣ㄱ-ㅎ]", "ko"), ("[一-鿿㐀-䶿]", "zh"),
        ("[іїєґІЇЄҐ]", "uk"), ("[А-яЁё]", "ru"), ("[א-ת]", "he"),
        ("[گپچژ]", "fa"), ("[ء-ي]", "ar"), ("[अ-ह]", "hi"), ("[অ-হ]", "bn"),
        ("[ก-ฮ]", "th"), ("[Α-ω]", "el"), ("[ạ-ỹăơư]", "vi"),
        ("[ß]", "de"), ("[ñ¿¡]", "es"), ("[ãõ]", "pt"), ("[ğış]", "tr"),
    ]
]
_WORD_HINTS = {
    "en": "the of and to a in from at on news for live with is as are",
    "fr": "le la les de des du et dans une sur pour est au aux avec",
    "es": "los las del de la el una que en por para con es noticias",
    "it": "della di le il gli che per una un con nel alla notizie",
    "pt": "o os dos das da as em uma por para com que ao",
    "de": "der den das die ein im von und mit zu auf für ist eine",
    "nl": "het de een van in met voor zijn op en",
}


@lru_cache(maxsize=128)
def _guess_language(text: str) -> str:
    """OCR fallback for short labels. Explicit source selection is more reliable."""
    lower = text.lower()
    for pattern, code in _SCRIPT_HINTS:
        if pattern.search(lower):
            return code
    words = set(re.findall(r"[^\W\d_]+", lower))
    return max(_WORD_HINTS, key=lambda code: len(words.intersection(_WORD_HINTS[code].split())))


def _clean(text: str) -> str:
    return " ".join(text.replace("\u200b", "").replace("\ufeff", "").split())


def _news_label(text: str, target: str) -> str | None:
    salutation = re.fullmatch(r"Good (morning|afternoon|evening|night)[.!]?", text, re.I)
    if salutation:
        return {"morning": "早上好", "afternoon": "下午好", "evening": "晚上好",
                "night": "晚安"}[salutation[1].lower()] + "。"
    match = _LABEL.fullmatch(text)
    if match:
        term, suffix = match.groups()
        if term.upper() in _ZH_NEWS:
            if suffix and suffix.strip() not in (":", "：") and not _VALUE.fullmatch(suffix.strip()):
                return None
            return _ZH_NEWS[term.upper()][target == "zh-TW"] + (suffix or "")
    return None


def _typography(value: str, target: str) -> str:
    if target in ("zh", "zh-TW"):
        # Preserve decimal points, timestamps, URLs and Latin abbreviations.
        value = re.sub(r"(?<=[一-鿿])[,!?:.] *",
                       lambda m: m[0][0].translate(str.maketrans(",!?:.", "，！？：。")), value)
    return value


def _threads() -> int:
    # Leave cores for the other pipeline, screen capture, and the player.
    return min(4, max(1, (os.cpu_count() or 4) // 3))


class Translator:
    """Batch by requested language, cache stable parts of a changing news frame."""

    def __init__(self):
        model_dir = _model_dir("nllb")
        try:
            import ctranslate2
            import sentencepiece

            self._sp = sentencepiece.SentencePieceProcessor(
                model_proto=(model_dir / "sentencepiece.bpe.model").read_bytes()
            )
            self._model = ctranslate2.Translator(
                str(model_dir), device="cpu", compute_type="int8",
                inter_threads=1, intra_threads=_threads(),
            )
        except Exception as exc:
            raise RuntimeError(f"无法加载离线翻译模型，请检查模型文件和运行库。{exc}") from exc
        self._cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._lock = Lock()

    def translate(self, texts: list[str], source: str, target: str) -> list[str]:
        if source not in _SPECS and source != "auto":
            raise ValueError(f"不支持的原文语言 {source}")
        if target not in _SPECS:
            raise ValueError(f"不支持的译文语言 {target}")
        output = [_clean(text) for text in texts]
        pending: dict[tuple[str, str, str], list[int]] = {}
        with self._lock:
            for i, raw in enumerate(output):
                if not any(char.isalpha() for char in raw) or _VALUE.fullmatch(raw):
                    continue  # Preserve clocks, scores, percentages and punctuation.
                if source=="auto" and target in quality.CHINESE:
                    auto_label=news_terms.lookup_auto(raw,target)
                    if auto_label:
                        output[i]=auto_label
                        continue
                src = _guess_language(raw) if source == "auto" else source
                if target in quality.CHINESE and src in quality.CHINESE:
                    if target!=src or source=="auto":
                        output[i]=quality.script(raw,target)
                    continue
                if src == target:
                    continue
                if target in quality.CHINESE:
                    label = news_terms.lookup(raw,src,target) or (_news_label(raw,target) if src=="en" else None)
                    if label:
                        output[i] = label
                        continue
                key = src, target, raw
                if key in self._cache:
                    output[i] = self._cache[key]
                    self._cache.move_to_end(key)
                else:
                    pending.setdefault(key, []).append(i)

        if not pending:
            return output
        chinese = target in quality.CHINESE
        target_tag = _SPECS["zh" if chinese else target][1]
        tokens, prepared = [], []
        for src, _, text in pending:
            prefix, parts = quality.prepare(text,src) if chinese else ("",(text,))
            prepared.append((prefix,parts))
            for part in parts:
                tokens.append([_SPECS[src][1], *self._sp.encode(part,out_type=str), "</s>"])
        results = self._model.translate_batch(
            tokens, target_prefix=[[target_tag] for _ in tokens],
            beam_size=1, max_batch_size=8,
            max_decoding_length=min(384, max(24, max(map(len, tokens)) * 3)),
            no_repeat_ngram_size=4, disable_unk=True,
        )
        decoded = iter(_typography(_clean(self._sp.decode(
                     [token for token in result.hypotheses[0] if token not in _LANG_TAGS])),target)
                       for result in results)
        final=[]
        for key,(prefix,parts) in zip(pending,prepared,strict=True):
            values=[next(decoded) for _ in parts]
            value=(quality.finish(key[2],key[0],target,prefix,parts,values) if chinese else values[0])
            final.append(value or key[2])
        with self._lock:
            for key, value in zip(pending,final,strict=True):
                for i in pending[key]:
                    output[i] = value
                self._cache[key] = value
                if len(self._cache) > 512:
                    self._cache.popitem(last=False)
        return output


class Speech:
    """Transcribe an already-segmented mono float32 phrase at 16 kHz."""

    def __init__(self, model: str = "base"):
        if model not in _ASR_MODELS:
            raise ValueError(f"不支持的语音模型 {model}")
        folder = _model_dir(model)
        try:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                str(folder), device="cpu", compute_type="int8",
                local_files_only=True, cpu_threads=_threads(), num_workers=1,
            )
        except Exception as exc:
            raise RuntimeError(f"无法加载离线语音模型 {model}，请检查模型文件和运行库。{exc}") from exc
        self._vad = None
        try:
            from faster_whisper.vad import get_speech_timestamps, get_vad_model

            get_vad_model()
            self._vad = get_speech_timestamps
        except Exception as exc:
            # Whisper still performs its own no-speech filtering if the optional
            # ONNX runtime or VAD asset is not bundled.
            logging.getLogger(__name__).info("语音检测将使用 Whisper 自带过滤器。%s", exc)

    def transcribe(self, audio: np.ndarray, source: str = "auto") -> tuple[str, str]:
        import numpy as np

        if source not in _SPECS and source != "auto":
            raise ValueError(f"不支持的语音语言 {source}")
        samples = np.ascontiguousarray(audio, dtype=np.float32)
        if samples.ndim != 1:
            raise ValueError("语音输入必须为 16000 Hz 单声道。")
        if samples.size < 1600 or not np.isfinite(samples).all() or np.max(np.abs(samples)) < 1e-4:
            return "", source
        if self._vad is not None and not self._vad(
            samples, threshold=0.35, min_speech_duration_ms=120, min_silence_duration_ms=400,
        ):
            return "", source
        language = None if source == "auto" else ("zh" if source == "zh-TW" else source)
        segments, info = self._model.transcribe(
            samples, language=language, task="transcribe", beam_size=1,
            temperature=0.0, without_timestamps=True, condition_on_previous_text=False,
            vad_filter=False, no_repeat_ngram_size=4,
        )
        transcript = _clean("".join(segment.text for segment in segments))
        detected = info.language if info.language in _SPECS else "auto"
        return transcript, detected
