# -*- mode: python ; coding: utf-8 -*-
"""Local arm64 build. Only explicit language/model files enter the bundle."""
import os,sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, copy_metadata
from importlib.metadata import distributions

mac = Path(SPECPATH)
root = mac.parent
build = Path(os.environ["LIVELENS_BUILD"])
site = Path(sys.prefix) / "lib" / "python3.12" / "site-packages"
sys.path[:0] = [str(mac),str(root),str(root/"src")]
from prepare_assets import MODELS
from mac_updates import VERSION, BUNDLE as APP_ID

datas = [(str(root/"licenses"), "licenses"),
         (str(root/"第三方说明.md"), "."), (str(root/"译文对比.html"), "."),
         (str(mac/"NOTICE.md"), "."),
         (str(site/"opencc/clib/share/opencc"),"opencc/clib/share/opencc"),
         (str(site/"espeakng_loader/espeak-ng-data"),"espeakng_loader/espeak-ng-data")]
for group, (_, _, hashes) in MODELS.items():
    for file in hashes:
        datas.append((str(root/"src/models"/group/file), "models/"+group))
for name in ("LICENSE","manifest.json","SOURCE.md","version.txt","languages.json"):
    datas.append((str(root/"ocrpacks"/name),"ocrpacks"))
import json
for code in json.loads((root/"ocrpacks/languages.json").read_text()).values():
    datas.append((str(root/"ocrpacks/tessdata"/(code+".traineddata")),"ocrpacks/tessdata"))
for dist in distributions(path=[str(site)]):
    for file in dist.files or []:
        if ".dist-info" in str(file) and file.name.lower().startswith(("license","notice","copying")):
            datas.append((str(dist.locate_file(file)), f"licenses/mac/{dist.name}/{file.parent.name}"))
datas += collect_data_files("faster_whisper", includes=["assets/*.onnx"])
for name in ("faster-whisper","ctranslate2","tokenizers","huggingface-hub"):
    datas += copy_metadata(name)
binaries = [(str(build/"libCapture.dylib"), "native"),
            (str(site/"espeakng_loader/libespeak-ng.dylib"),"espeakng_loader")]
a = Analysis([str(mac/"main.py")], pathex=[str(mac), str(root), str(root/"src")],
             binaries=binaries, datas=datas, hiddenimports=[
                 "AppKit", "objc", "AVFoundation", "Foundation", "tesserocr.tesserocr",
                 "opencc.clib.opencc_clib", "faster_whisper.vad", "onnxruntime",
                 "ctranslate2", "av", "sentencepiece", "tokenizers", "certifi"],
             excludes=["tkinter","torch","tensorflow","transformers","winrt","pyaudiowpatch","mss"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz,a.scripts,[],exclude_binaries=True,name="LiveLens",console=False,
          upx=False,strip=False,target_arch="arm64",codesign_identity=None)
coll = COLLECT(exe,a.binaries,a.datas,name="LiveLens",upx=False,strip=False)
app = BUNDLE(coll, name="LiveLens.app", icon=str(build/"LiveLens.icns"), bundle_identifier=APP_ID,
             info_plist={
                 "CFBundleDisplayName":"映译 LiveLens Mac 版",
                 "CFBundleName":"映译 LiveLens Mac 版",
                 "CFBundleShortVersionString":VERSION, "CFBundleVersion":VERSION,
                 "CFBundleDevelopmentRegion":"zh_CN",
                 "LSMinimumSystemVersion":"14.0", "NSHighResolutionCapable":True,
                 "NSAudioCaptureUsageDescription":"翻译你选择的系统播放声音，不使用麦克风，不保存录音。",
                 "NSScreenCaptureUsageDescription":"仅在你开始翻译后识别所选画面或系统声音，不保存录屏。"
             })
