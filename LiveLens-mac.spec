# -*- mode: python ; coding: utf-8 -*-
"""Build the standalone macOS LiveLens.app with build_macos.sh."""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)

root = Path(SPECPATH)
src = root / "src"
icon = src / "lens.icns"
bridge = src / "LiveLensAudio"
site = Path(sys.prefix) / "lib" / "python3.12" / "site-packages"

datas = [(str(bridge), ".")]
if icon.is_file():
    datas.append((str(icon), "."))
datas += collect_data_files("faster_whisper", includes=["assets/*.onnx"])
opencc_share = site / "opencc" / "clib" / "share" / "opencc"
if opencc_share.is_dir():
    datas.append((str(opencc_share), "opencc/clib/share/opencc"))
for name in ("faster-whisper", "ctranslate2", "tokenizers", "huggingface-hub",
             "sentencepiece", "tesserocr", "soxr", "OpenCC"):
    try:
        datas += copy_metadata(name)
    except Exception:
        pass

binaries = collect_dynamic_libs("ctranslate2")
binaries += collect_dynamic_libs("onnxruntime")

hidden = [
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
    "live_audio", "live_ocr", "engines", "mss", "mss.darwin", "wave",
    "soxr", "sentencepiece", "faster_whisper", "ctranslate2", "av",
    "tokenizers", "onnxruntime", "tesserocr", "tesserocr.tesserocr",
    "opencc", "opencc.clib", "opencc.clib.opencc_clib",
    "mac_platform", "mac_ocr",
]
for name in ("Vision", "Quartz", "AppKit", "Foundation", "CoreML", "objc"):
    hidden += collect_submodules(name)
hidden += collect_submodules("opencc")

a = Analysis(
    [str(src / "main.py")],
    pathex=[str(src)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=[
        "tkinter", "torch", "tensorflow", "transformers",
        "winrt", "pyaudiowpatch", "_portaudiowpatch",
    ],
)
pyz = PYZ(a.pure)
exe = COLLECT(
    EXE(
        pyz, a.scripts, [], exclude_binaries=True, name="LiveLens",
        console=False, icon=str(icon) if icon.is_file() else None,
        upx=False, strip=False, target_arch=None,
    ),
    a.binaries, a.datas,
    name="LiveLens", upx=False, strip=False,
)
app = BUNDLE(
    exe,
    name="LiveLens.app",
    icon=str(icon) if icon.is_file() else None,
    bundle_identifier="com.livelens.desktop",
    version="1.1.0",
    info_plist={
        "CFBundleDisplayName": "映译 LiveLens",
        "CFBundleName": "LiveLens",
        "CFBundleShortVersionString": "1.1.0",
        "CFBundleVersion": "1.1.0",
        "LSMinimumSystemVersion": "14.2",
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
        "NSMicrophoneUsageDescription":
            "LiveLens 使用 Core Audio 进程回环读取系统播放声音并排除自身朗读，不使用麦克风。",
        "NSHumanReadableCopyright": "LiveLens 1.1.0 · 本地离线直播翻译",
        "LSApplicationCategoryType": "public.app-category.utilities",
    },
)
