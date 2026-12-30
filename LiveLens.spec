# -*- mode: python ; coding: utf-8 -*-
"""Build with build.ps1. Large speech/translation models live next to the app."""
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH)
src = root / "src"
checking = os.environ.get("LIVELENS_PACK_CHECK") == "1"
entry = root / "pack_check.py" if checking else src / "main.py"
bridge = root / "build" / ("check" if checking else "release") / "VoiceBridge.exe"
icon = src / "lens.ico"
site = Path(sys.prefix) / "Lib" / "site-packages"

datas = [(str(bridge), ".")]
if icon.is_file():
    datas.append((str(icon), "."))
datas += collect_data_files("faster_whisper", includes=["assets/*.onnx"])
for name in ("faster-whisper", "ctranslate2", "tokenizers", "huggingface-hub"):
    datas += copy_metadata(name)

# Windows wheels load DLLs beside their Python package at runtime.
# PyInstaller's av/numpy hooks take care of av.libs and numpy.libs.
binaries = collect_dynamic_libs("ctranslate2")
datas += [(str(site/"opencc"/"clib"/"share"/"opencc"),"opencc/clib/share/opencc")]
for name in ("soxr.libs", "sentencepiece.libs", "tesserocr.libs", "opencc.libs"):
    directory = site / name
    if directory.is_dir():
        datas.append((str(directory), name))

if (src / "espeak-ng.dll").is_file():
    datas += [(str(src/"espeak-ng.dll"),"."),(str(src/"espeak-ng-data"),"espeak-ng-data")]
hidden = [
    "tesserocr", "tesserocr.tesserocr", "opencc", "opencc.clib.opencc_clib",
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
    "live_audio", "live_ocr", "engines", "mss.windows", "wave",
    "pyaudiowpatch", "_portaudiowpatch", "soxr", "sentencepiece",
    "faster_whisper", "ctranslate2", "av", "tokenizers", "onnxruntime",
]
# PyWinRT resolves projections on demand. Keep the table and Python package
# together even on installations that disable third-party analysis hooks.
for table in (site / "winrt").rglob("_table.pywinrt"):
    rel = table.parent.relative_to(site)
    hidden.append(".".join(rel.parts))
    datas.append((str(table), str(rel)))

a = Analysis(
    [str(entry)], pathex=[str(src)], binaries=binaries, datas=datas,
    hiddenimports=hidden, excludes=["tkinter", "torch", "tensorflow", "transformers"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="LiveLens", console=False,
    icon=str(icon) if icon.is_file() else None, upx=False, strip=False,
    disable_windowed_traceback=checking,
    version=str(root/"version.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="LiveLens", upx=False, strip=False)
