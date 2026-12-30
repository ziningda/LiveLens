# 构建映译 LiveLens

Windows 构建方法见下方原有章节；macOS（Apple Silicon）构建见文末「macOS（Apple Silicon）构建」，使用说明见 [使用说明-macOS.md](使用说明-macOS.md)。

使用 Windows 11 x64、Python 3.12 x64 和 PowerShell。构建脚本通过系统 .NET Framework 4 的 C# 编译器和 System.Speech 编译 VoiceBridge。先查看[第三方说明](第三方说明.md)，NLLB 翻译模型限非商业用途。

## 首次准备

在源码根目录执行以下命令。安装依赖和首次下载模型需要联网。使用独立的源码目录，避免把开发文件与日常使用的程序混在一起。

~~~powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe prepare_assets.py
.\venv\Scripts\python.exe prepare_assets.py --check
~~~

准备脚本会下载并校验以下资源。重复执行可补齐缺失的文件。加上 --check 仅核对本地文件，或用 --only models、--only ocr、--only voice 选择一组。

| 资源 | 源码运行位置 | 用途 |
| --- | --- | --- |
| NLLB 与 Whisper | src/models 下的 nllb、tiny、base、small | 本地翻译和语音识别 |
| Tesseract tessdata_fast | ocrpacks/tessdata | 30 种画面识别语言，系统有对应 Windows OCR 时优先使用系统引擎 |
| eSpeak NG | src/espeak-ng.dll 及 src/espeak-ng-data | 缺少对应 Windows 桌面语音时提供本地朗读 |

## 编译和启动

~~~powershell
.\build.ps1
.\dist\LiveLens\LiveLens.exe
~~~

生成物位于 dist\LiveLens。移动时请复制整个文件夹。要在源码下调试，先编译，再将语音桥接程序放在本地语音组件旁。

~~~powershell
Copy-Item -LiteralPath .\build\release\VoiceBridge.exe -Destination .\src\VoiceBridge.exe
.\venv\Scripts\python.exe .\src\main.py
~~~

## 从命令行验证

先用测试句生成英文音频，再执行单元测试和语言检查。测试文件使用源码根目录中的 sample.wav。

~~~powershell
$env:PYTHONUTF8 = '1'
.\src\VoiceBridge.exe en --sample sample.wav
$env:NEWS_TEST_WAV = 'sample.wav'
.\venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\venv\Scripts\python.exe -B lang-checks\verify_languages.py
.\venv\Scripts\python.exe -B lang-checks\verify_ocr_languages.py
.\venv\Scripts\python.exe -B lang-checks\verify_voices.py .\src\VoiceBridge.exe
~~~

- 翻译检查用一条示例新闻核对 30 种原文和目标语言，检查三档 Whisper 模型的语言标记。实际语音转写测试使用英文样本。
- 画面检查用浅色、深色模拟新闻条，分别检查默认识别和单独启用内置语言包的情况。测试机需要相应的 Windows 字体。可加 --render-only 先检查字体。
- 朗读检查输出各语言的 WAV 文件，核对长度与音量。这些测试只验证程序能处理示例，实际翻译、识别和发音质量需要另行评估。

以下两项桌面测试会短暂显示测试窗口。第一项使用模拟新闻与合成语音，覆盖三类开关、拖动和复位。第二项采样测试卡上的小区域，检查窗口排除和鼠标命中。运行时请避免其他窗口遮挡。

~~~powershell
.\venv\Scripts\python.exe -B tests\check_session.py
.\venv\Scripts\python.exe -B tests\check_exclusion.py
~~~

可在干净的构建目录中验证打包后的程序。自检将模拟画面和报告写入指定目录，检测到 sample.wav 时也会执行语音测试。

~~~powershell
New-Item -ItemType Directory -Force -Path .\build\validation | Out-Null
Copy-Item -LiteralPath .\sample.wav -Destination .\build\validation\sample.wav
Start-Process -FilePath .\dist\LiveLens\LiveLens.exe -ArgumentList '--check','build\validation' -Wait
Get-Content -LiteralPath .\build\validation\report.json -Encoding UTF8
~~~

## 代码入口

主面板、控制条和记录在 src/main.py。src/session.py 连接采集与处理队列。src/live_ocr.py 负责画面识别，src/headlines.py 区分主标题和其他文字，src/overlay.py 绘制字幕并处理拖动。src/live_audio.py 处理播放声音，src/VoiceBridge.cs 负责朗读和音频回环，src/engines.py 管理翻译和语音模型。src/quality.py 和 src/news_terms.py 处理中文翻译和栏目词表，OpenCC 提供简繁转换。发布包须包含译文对比.html、OpenCC 的运行库、词典及许可。

## 一键升级

`src/updates.py` 查询本项目的 GitHub 正式版。完整包命名保留 `LiveLens-版本-Windows-x64-Portable.zip`，使旧版能发现更新。补丁须命名为 `LiveLens-Update-旧版本-to-新版本-Windows.zip`，压缩包从 `LiveLens/` 开始，含新版 LiveLens.exe 和全部变化文件。只有升级不需要删除旧文件时才生成覆盖补丁。发布前把每个补丁应用到与之匹配的旧版副本，逐项核对结果与完整包一致，保留本地设置。

`src/update_download.py` 选择匹配当前版本的附件并核验下载。程序只接受 GitHub 报告的 SHA-256、文件大小和官方地址。没有合适的小包时显示完整包大小，请用户确认。`src/update_files.py` 检查 ZIP 路径、文件范围和目录，再备份替换。`src/upgrade.py` 在应用同级临时目录运行更新助手，等待主进程退出，安装并核对重启信号，异常时尝试回滚。升级时请勿手动中断进程或删除备份。

## macOS（Apple Silicon）构建

要求 macOS 14.2 或更新版本（建议 macOS 15）、Apple Silicon、Xcode Command Line Tools（Swift 6 编译器）和 Python 3.12。Python 3.12 可用 `brew install python@3.12` 安装。macOS 版不需要 Windows 专用依赖，也无需 eSpeak NG 或 C# VoiceBridge。

### 1. 环境与离线资源

~~~bash
python3.12 -m venv venv
source venv/bin/activate
python -m pip install -r requirements-macos.txt
python prepare_assets.py --only models
python prepare_assets.py --only ocr
python prepare_assets.py --only models --check
python prepare_assets.py --only ocr --check
~~~

模型和 OCR 数据位于 `src/models` 与 `ocrpacks/tessdata`，均被 Git 忽略。无法直连 GitHub/Hugging Face 时可先配置系统代理或 `HTTPS_PROXY`。准备脚本按固定哈希校验全部运行时文件。

### 2. 构建与打包

~~~bash
chmod +x build_macos.sh
./build_macos.sh --check
./build_macos.sh --check --zip
~~~

脚本依次：

1. 把 `src/macos/LiveLensAudio.swift` 编译为 `src/LiveLensAudio`，并运行 `--probe` 验证 Core Audio 进程 tap。
2. 校验模型与 30 个 OCR 包。
3. 用 PyInstaller 按 `LiveLens-mac.spec` 生成 `dist/macos/LiveLens.app`。
4. 把模型、OCR 数据、版本和许可说明放入应用包，执行 ad-hoc 签名。
5. `--check` 时用打包后的 `LiveLens` 执行 `--check build/macos-validation`，生成截图与 `report.json`；`--zip` 时额外生成 `dist/macos/LiveLens-Mac-Pro-1.1.0-macOS-arm64.zip` 及 `.sha256`。

GitHub Actions 的 `Mac-Pro · Apple Silicon` 工作流运行 `./build_macos.sh --headless --check --zip`。它以合成画面和语音验证字幕，执行音频桥的 `--voices` 并在解压后重复自检，不打开桌面或系统录音。真实录音和窗口排除请在已解锁并授权的 Mac 上按下文验证。构建产物只用于审核，不会自动发布。

Mac-Pro 的版本来自 `src/updates.py` 中的 `MAC_VERSION`。使用独立标签 `mac-pro-vX.Y.Z` 和 `LiveLens-Mac-Pro-X.Y.Z-macOS-arm64.zip` 附件，发布时保留 Windows 版本为 Latest。Mac 客户端仅提示下载正式的 Mac-Pro 版本。

完整应用包约 1.6–2 GB。首次从 Finder 打开未公证的本地构建时，系统可能要求在“隐私与安全性”中放行；屏幕录制与系统音频采集权限也需要用户在系统设置中授权。

### 3. 从源码运行

~~~bash
QT_QPA_PLATFORM=cocoa PYTHONPATH=src venv/bin/python src/main.py
~~~

源码运行前先执行一次 `build_macos.sh` 或至少完成 Swift 编译，使 `src/LiveLensAudio` 存在。

### 4. macOS 验证命令

~~~bash
mkdir -p build/macos-validation
say -v Samantha -o build/macos-validation/sample.wav \
  --data-format=LEI16@16000 "Good evening. Welcome to the world news."

QT_QPA_PLATFORM=offscreen PYTHONPATH=src:tests venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:tests venv/bin/python tests/check_mac_session.py
PYTHONPATH=src:tests venv/bin/python tests/check_mac_audio.py build/macos-validation/sample.wav
QT_QPA_PLATFORM=cocoa PYTHONPATH=src:tests venv/bin/python tests/check_mac_exclusion.py
~~~

- 离屏单元测试覆盖更新、头条分类、字幕图层、自动隐藏、Vision/Tesseract OCR、NLLB/Whisper 适配与音频切句。
- `check_mac_session.py` 使用合成画面和合成语音运行完整 GUI 工作线程、翻译、记录及控制条。
- `check_mac_audio.py` 通过系统实际播放 WAV，验证进程 tap 采集、朗读自排除、Whisper 与 NLLB；运行前请保持系统音量可听且关闭明显干扰音源。
- `check_mac_exclusion.py` 需要已解锁的真实桌面，验证 Retina 截图、窗口自排除、鼠标穿透和语音字幕拖动窗口；屏幕锁定时脚本会明确跳过像素测试。

### 5. macOS 代码入口

- `src/mac_platform.py`：AppKit 窗口自排除/全屏 Space 行为、Carbon 全局快捷键、屏幕录制权限检查。
- `src/mac_ocr.py`：Apple Vision 适配；`src/live_ocr.py` 按平台选择 Vision、Tesseract 或 Windows OCR。
- `src/macos/LiveLensAudio.swift`：Core Audio 进程 tap + `AVSpeechSynthesizer`，Python 通过 stdin/stdout 管道驱动。
- `src/session.py`：macOS 分支解析桥接程序 JSON 头，将原生 Float32 系统音频送入 `Phrases` 与 Whisper。
- `LiveLens-mac.spec`、`build_macos.sh`、`requirements-macos.txt`：独立 macOS 打包与开发入口。
