# 在 Windows 上构建映译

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
