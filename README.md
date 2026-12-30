# 映译 LiveLens

在 Windows 或 macOS 上观看直播时，把画面中的文字和正在播放的声音翻译成你选择的语言。翻译在本机完成，保留原播放器和视频声音。

**[下载 Windows 免安装版 v1.1.0](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-1.1.0-Windows-x64-Portable.zip)**　·　[版本与校验值](https://github.com/ziningda/LiveLens/releases/tag/v1.1.0)　·　[使用说明](使用说明.md)

**[下载 Mac-Pro v1.1.0 · Apple Silicon](https://github.com/ziningda/LiveLens/releases/download/mac-pro-v1.1.0/LiveLens-Mac-Pro-1.1.0-macOS-arm64.zip)**　·　[版本与校验值](https://github.com/ziningda/LiveLens/releases/tag/mac-pro-v1.1.0)　·　[Mac 使用说明](使用说明-macOS.md)

**[下载 Mac v1.1.0 · Apple Silicon](https://github.com/ziningda/LiveLens/releases/download/mac-dot-v1.1.0/LiveLens-1.1.0-Mac-Dot-arm64.zip)**　·　[版本与校验值](https://github.com/ziningda/LiveLens/releases/tag/mac-dot-v1.1.0)　·　[Mac 版使用说明](https://github.com/ziningda/LiveLens/blob/mac-dot-v1.1.0/macdot/USAGE.md)

- **Mac-Pro** 适用于搭载 Apple 芯片的 Mac，要求 macOS 14.2 或更新版本。解压后把 `LiveLens.app` 拖到「应用程序」。本版使用临时签名，未经 Apple 公证。首次打开与权限设置请看 [Mac 使用说明](使用说明-macOS.md)。
- **Mac** 是从 Windows v1.1.0 独立移植的版本，支持 Apple 芯片，构建目标为 macOS 14 及以上。默认筛选新闻字幕条、角标和人名，支持浏览器全屏字幕及拖动滑块调节语音字号。使用临时签名，未经 Apple 公证。两款 Mac 应用都叫 `LiveLens.app`，请放在不同文件夹，避免替换。
- **Windows** 完整包约 1.57 GB，解压后约 1.88 GB。建议使用 Windows 11。
- 三个完整包均内置离线模型和 30 个画面识别包，仅供非商业使用。GitHub 的 Source code 压缩包供开发使用。

![模拟财经新闻上的三类字幕](界面示例.png)

## Windows 老用户升级到 v1.1.0

**[从 v1.0.0 升级](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-Update-1.0.0-to-1.1.0-Windows.zip)**　·　**[从 v1.0.1 升级](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-Update-1.0.1-to-1.1.0-Windows.zip)**

按原版本选择一个小更新包即可，无需重下模型或语言包。先导出需要保留的翻译记录，从托盘退出映译。解压小包，将里面 `LiveLens` 文件夹的全部内容复制到旧版 `LiveLens.exe` 旁。合并文件夹并替换同名文件，保留模型、识别包和 `LiveLens.ini`。补丁不能单独运行。

**以后可一键升级。** v1.1.0 会优先选择匹配的小包。确认后自动下载、校验、安装并重启。详见[更新记录](CHANGELOG.md)。

优化了 28 种外语译成中文时的新闻栏目名称、部分日期、金额和长句，支持本地简繁转换。主面板的「译文对比」可查看 256 组测试样本。语音字幕在停顿时提前识别，下一句识别与上一句翻译可以同时进行。没有停顿时，字幕仍会落后于讲话。

## 打开一场直播

1. Windows 解压后双击 `LiveLens.exe`。Mac 双击 `LiveLens.app`，根据提示为需要的功能授权。
2. 在播放器中打开视频，选择直播原文语言和目标语言。日语、韩语、法语等频道建议手动指定原文语言。自动模式主要适合中英混合画面。
3. 勾选「画面文字」并选择显示器或框选整个视频。勾选「直播声音」。Windows 可选择播放设备，Mac 读取所有应用的播放声音。
4. 点击「开始翻译」。把鼠标移到屏幕顶部中央可唤出悬浮控制条。要先看效果，可直接点击「试译整幅画面」。

![悬浮控制条的三个字幕开关](悬浮控制条.png)

| 独立开关 | 译文与操作 |
| --- | --- |
| 标题字幕 | 自动判断新闻主标题。分错时可手动框选标题区域 |
| 屏幕字幕 | 主标题之外的画面文字，包括人名、地点、侧栏、副标题和滚动新闻 |
| 语音字幕 | 根据播放声音生成字幕。可拖动、双击复位，或开启译文朗读 |

主面板和悬浮条都能自动隐藏。Windows 用 Ctrl + Alt，Mac-Pro 用 Control + Option（部分键盘还需 Fn）。按组合键加 **F9** 临时显示原画面，加 **F8** 停止。Mac 版使用 **Control + Option + Command + T** 切换原文与译文，**Control + Option + Command + S** 停止。翻译记录可导出双语文本。

## 离线语言支持

随包提供 30 个 [Tesseract 画面识别包](ocrpacks/SOURCE.md)，合计约 77 MB。系统已有对应 Windows OCR 时优先使用。翻译使用 Meta NLLB，语音识别使用 Whisper，可选 Tiny、Base、Small。Windows 和 Mac 版朗读使用 eSpeak NG，Mac-Pro 使用系统语音。使用完整包无需安装 Python、下载模型或提供 API 密钥。

简体中文、繁体中文、英语、日语、韩语、法语、西班牙语、德语、意大利语、葡萄牙语、俄语、阿拉伯语、印地语、泰语、越南语、印度尼西亚语、马来语、荷兰语、波兰语、土耳其语、乌克兰语、希腊语、希伯来语、波斯语、孟加拉语、瑞典语、丹麦语、捷克语、罗马尼亚语、芬兰语。

## 更新

在「更多选项」中可以立即检查更新，也可以关闭自动检查。默认每天最多查询一次 GitHub 上的最新正式版，按平台匹配发布包。检查更新不会自动安装。Windows 版发现新程序后，先停止翻译，再点「一键升级」；如果没有合适的补丁，会在确认前标明完整包的大小。下载校验未通过时不会安装，安装失败时尝试恢复旧版。Mac-Pro 只检查 Mac-Pro 正式版，点击「查看更新」后从相应发布页下载，退出应用后再替换。Mac 版只检查 `mac-dot-v` 标签的正式版，v1.1.0 需手动下载安装。断网仍可使用翻译。

Windows 完整包已经包含所有语言。Windows 用户需要单独修复画面识别时，下载[独立识别包](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-OCR-1.0.0.zip)，退出映译，将解压得到的 `ocrpacks` 文件夹放到 `LiveLens.exe` 旁替换原目录。

## 使用边界

- 程序不提供直播源。请只处理有权观看和翻译的内容。受保护的黑屏和被遮挡的画面无法读取。
- 画面捕获会读取所选范围内的可见文字。播放声音可能包含其他应用的通知。程序不使用麦克风，不上传直播内容，也不会自动保存录音或录屏。
- 语音按停顿分段，字幕会有延迟。快速滚动、低清画面、人名和口音可能导致遗漏或误译。自动分类出错时可以框选标题。
- Windows 版画面字幕要求 Windows 10 2004 或更新版本，朗读建议 Windows 11。Mac-Pro 要求 Apple Silicon 与 macOS 14.2 或更新版本，系统音频采集需要相应的屏幕录制/音频权限，详见 [使用说明-macOS.md](使用说明-macOS.md)。独立 Mac 版请参阅 [Mac 版使用说明](https://github.com/ziningda/LiveLens/blob/mac-dot-v1.1.0/macdot/USAGE.md)。

## 反馈与建议

遇到问题，或想让映译支持新的使用场景？登录 GitHub 后，可[提交使用问题或功能建议](https://github.com/ziningda/LiveLens/issues/new/choose)，也可以[查看已有反馈](https://github.com/ziningda/LiveLens/issues)。请说明软件版本、操作系统和芯片、语种和复现步骤。反馈会公开显示，请勿提交私人录屏、音频或翻译记录。

## 开发与许可

[构建和测试](BUILD.md) · [依赖与模型许可](第三方说明.md) · [更新记录](CHANGELOG.md)

本项目提供源码供查看和复现。第三方组件各自适用原许可。内置 NLLB 模型为 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)，限非商业用途。
