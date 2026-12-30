# 映译 LiveLens Mac 版

[Mac 使用说明](USAGE.md) · [Mac 独立下载](https://github.com/ziningda/LiveLens/releases/tag/mac-dot-v1.1.0)

从 Windows 标签 `v1.1.0`（`59dc91fb173609c4f1a95ba2413c35bb422bb661`）独立移植。分支为 `feature/macos-dot`。本目录包含 Mac 的代码、构建和测试。仓库根目录的文档、`src` 和 Windows 构建方式保留原样。NLLB 仅限非商业使用，许可见 [NOTICE.md](NOTICE.md)。

## 在 Mac 上调试

本机使用 Apple Silicon、macOS 27.4、Command Line Tools、Swift 6.4.4、Python 3.12 arm64。构建目标最低 macOS 14，仅在本机系统测试。需要可用的 macOS 15 及以上 SDK。下列命令从仓库根目录运行。建议只在新建的隔离环境里安装依赖。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r macdot/requirements.txt
python prepare_assets.py --only models
python prepare_assets.py --only ocr
python prepare_assets.py --only models --check
python prepare_assets.py --only ocr --check
export BUILD_ROOT="$(mktemp -d "$TMPDIR/livelens-macdot.XXXXXXXX")"
PYTHON="$(command -v python)" bash macdot/build.sh
open "$BUILD_ROOT/dist/LiveLens.app"
```

构建脚本只校验模型与识别包。下载由前两条资源准备命令执行，切勿运行默认的 Windows 语音准备。macOS 语音使用原生 arm64 动态库。为避免云盘给 framework 添加 Finder 元数据，先在系统临时目录完成签名。构建不会安装、推送或发布。调试时可把本次构建的 `libCapture.dylib` 复制到 `macdot/native/`，执行 `python macdot/main.py`。源码启动与打包应用属于不同的系统授权身份，优先从打包应用试用。

## 模块

- `main.py` 由同标签的 Qt 控制面板、悬浮条、记录和升级窗口移植，偏好独立保存。三种字幕的开关仅控制可见性。采集范围在启动前确认，停止时撤销数据流。切换采集源需先停止。
- `native/Capture.swift` 通过 ScreenCaptureKit 的主显示器过滤器和源矩形裁剪，过滤当前进程窗口和声音。音频仅来自系统播放混音，框选不限制系统声音。程序不申请麦克风权限，不将媒体写入磁盘。授权失效、屏幕变化或无法排除程序自身都会停采。
- `capture.py` 将 Swift 的有界缓冲转换为图像和 16 kHz 单声道 PCM。`live_ocr.py` 复用 Tesseract 与原版排版，增加浅底标题、阿拉伯语文字条和中文分段修复。`overlay.py` 用 Qt 逻辑点统一坐标，普通文字区域鼠标穿透。
- `news_filter.py` 默认在翻译前按字幕条边缘、文字位置、相邻角标和控件特征筛选 OCR 行。手框标题优先。`session.BroadcastRows` 对画面中部标注核对连续两帧，静止画面可复用上次识别结果。移动新闻条和上下角标直接通过版式判断，不等待两帧。无字幕时清空旧译文。测试素材由 `tests/test_news_filter.py` 本地生成。
- `main.SpeechSize` 是单独的非激活面板。点主面板「语音字号」、悬浮条「字号」或右键点语音字幕打开。滑块调节 50% 到 200%，缩放只作用于语音译文与双语原文，长句自动缩小以适配显示范围。位置复位和字号复位独立。偏好键为 `voice/sizePercent`。
- `session.py` 继承原始会话的字幕翻译、停顿提前识别与顺序交接。共用原始 `engines.py`、`quality.py`、`news_terms.py`、`headlines.py`，保留小批量、缓存、数字金额修复、简繁转换及过期语音只入记录等策略。`voice.py` 通过 eSpeak NG 合成本机语言，AVAudioPlayer 在本进程播放，避免另开系统播放器。
- `hotkeys.py` 注册 Control + Option + Command + S 停止、Control + Option + Command + T 切换原文。若冲突可用控制条或菜单栏。
- `mac_updates.py` 每天按需读取 GitHub 正式版列表，拒绝其他平台渠道、预发布版、错误地址、大小或摘要不符、签名或身份不匹配的包。仅在用户确认后安装。暂存后做 APFS 原子交换，以新应用确认启动为成功依据，失败时交换回退。v1.1.0 使用临时签名，未公证。此版本可检查更新，安装需手动下载替换。

## 离线回归

```sh
python -B macdot/tests/run.py
python -B macdot/tests/check_ocr_languages.py
swiftc -swift-version 5 -target arm64-apple-macos14.0 -module-cache-path "$BUILD_ROOT/swift-cache" macdot/native/Capture.swift macdot/tests/CaptureChecks.swift -o "$BUILD_ROOT/test-capture"
"$BUILD_ROOT/test-capture"
mkdir -p "$BUILD_ROOT/check"
QT_QPA_PLATFORM=offscreen "$BUILD_ROOT/dist/LiveLens.app/Contents/MacOS/LiveLens" --check "$BUILD_ROOT/check"
```

最后一项通过打包入口使用 Qt 控件、模拟画面和本机合成语音验证整个会话。检查目录仅供测试，写入示例图、合成文本和 JSON 报告。如果另放 16 位单声道的合成新闻测试文件 `sample.wav`，还会进行独立的 Whisper 测试。真实系统采集须在授权的设备上由用户明确选择来源。不要提交任何检查产物。

### 全屏视频上的字幕

在浏览器打开本地的静音测试视频。在终端用打包入口运行下面的命令。出现语音字幕后切回浏览器，点击播放器的全屏按钮。在全屏状态停留至少 6 秒，然后退出并再次进入全屏。

```sh
"$BUILD_ROOT/dist/LiveLens.app/Contents/MacOS/LiveLens" --check-overlays
```

该检查只向翻译流程注入内置模拟新闻及合成语音，不申请录屏权限。首次译文出现后显示约 12 秒。第 6 秒重新显示语音字幕及悬浮条，打开字号调节框并设为 140%，测试全屏中出现的新窗口。终端按时间输出本进程的布尔值。浏览器处于前台且全屏动画结束时，`inactive`、`ocr`、`speech`、`bar`、`title`、`body`、`inside` 均应为 true。重显稳定后 `renewed`、`sizing`、`enlarged` 也应为 true。

Qt 报告窗口可见时，原生面板仍可能留在另一个桌面。检查同时核对 AppKit 的当前空间、遮挡状态和非激活面板标记。只开声音时，视频选区用于定位语音字幕，画面采集仍关闭。进入全屏不会自动扩大用户选择的识别区域。

## 同步和打包

仅快进同步 `feature/macos-dot`。提交前核对远端头、公开文件和本地测试，不强推。源码分支不包含安装包、模型权重、设置、密钥或测试数据。Windows 和 Mac-Pro 保持独立。

构建完成后选择一个全新的仓库外目录运行下列命令。打包工具会审查本机路径、校验模型和语言包、保留框架相对链接、检查深度签名，按应用更新器规则解压回测并生成 ZIP 和 SHA-256 校验文件。此命令不会上传。

```sh
python -B macdot/package_release.py --app "$BUILD_ROOT/dist/LiveLens.app" --output "$BUILD_ROOT/release"
```

发布标签为 `mac-dot-vX.Y.Z`，整包为 `LiveLens-X.Y.Z-Mac-Dot-arm64.zip`，ZIP 根目录为 `LiveLens.app/`。面向用户的名称为 **Mac**。GitHub 发布时设置 `make_latest=false`，核对三个平台的下载入口及校验值。v1.1.0 采用临时签名，手动安装。启用一键安装前须固定开发团队 ID、完成 Developer ID 签名与公证，再使用临时副本演练升级及回退。

## 经用户确认的真机检查

仅在使用者明确同意测试系统播放混音和模拟新闻卡后运行。暂停其他音频，在应用内按「开始测试」，并由本人完成系统授权。首次授权如需重启，则重新运行命令。使用者可随时点击悬浮条的「停止」。

```sh
check_folder="$(mktemp -d "$TMPDIR/livelens-check.XXXXXXXX")"
open -n -W "$BUILD_ROOT/dist/LiveLens.app" --args --check-system "$check_folder/status.json"
cat "$check_folder/status.json"
```

这项检查由一个临时子进程展示固定模拟新闻卡，播放两次合成英语。测试专用视频流在系统层同时限制子进程、窗口标题、边界和源矩形，匹配失败即中止。另一条只读系统播放的流使用正常采集过滤器，排除本进程。测试上限约 20 秒，只写布尔结果，不写识别文本、媒体或截屏。朗读标志仅证明系统播放器成功开始播放。测试不验证真实全屏，也不能证明所有环境中都没有回声。

### 独立播放器复测

本机测试中，程序自己的新闻卡子进程播报时，`system_audio` 为 `false`。使用其他应用播放同一句合成新闻后，系统回放、英语识别、中文翻译与朗读检查均通过。保留应用的声音排除设置，使用独立播放器模拟浏览器直播。以下命令在开发环境中只生成固定英文样句。请使用新的结果目录，先暂停其他声音并确认测试范围。

```sh
check_folder="$(mktemp -d "$TMPDIR/livelens-news.XXXXXXXX")"
PYTHONPATH=macdot python -B -c 'from voice import render_local; import sys; sys.stdout.buffer.write(render_local("Here is the latest news from London.", "en"))' > "$check_folder/news.wav"
open -n "$BUILD_ROOT/dist/LiveLens.app" --args --check-system "$check_folder/status.json"
```

按「开始测试」并看到模拟新闻卡后，立即在同一终端执行下面的播放命令。若取消测试，跳过播放。

```sh
sleep 2
/usr/bin/afplay "$check_folder/news.wav"
sleep 5
/usr/bin/afplay "$check_folder/news.wav"
```

等测试窗口关闭后用 `cat "$check_folder/status.json"` 核对所有标志。不要将合成样本、测试报告或用户设置纳入提交。
