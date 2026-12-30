# 映译 LiveLens v1.0.0

首次公开发布，适用于 Windows x64，推荐 Windows 11。

**请下载 LiveLens-1.0.0-Windows-x64-Portable.zip**（约 1.57 GB）。完整解压后，双击 LiveLens.exe。请保留同目录的 _internal、models、ocrpacks 文件夹。GitHub 自动生成的 Source code 文件只用于开发。

- 新闻主标题、画面其他文字、语音字幕可分别开启。标题可自动判定或手动框选。
- 语音字幕可拖动并记住位置，主面板及悬浮条支持自动隐藏。
- 内置 30 个画面识别包、离线翻译模型、三档语音识别模型和备用合成语音。
- 每天最多检查一次 GitHub 正式版，可在「更多选项」关闭或手动检查。程序和识别包分别比较版本。
- LiveLens-OCR-1.0.0.zip 是独立的识别包，供单独更新或修复。下载完整免安装包后无需再下载它。
- 按 Ctrl + Alt + F8 停止，按 Ctrl + Alt + F9 临时查看原画面。

下载后可用 PowerShell 的 `Get-FileHash .\LiveLens-1.0.0-Windows-x64-Portable.zip -Algorithm SHA256` 与同名 .sha256 文件核对。程序暂未进行代码签名。

模型仅供非商业使用。自动翻译可能延迟或出错。详见[操作说明](https://github.com/ziningda/LiveLens/blob/v1.0.0/使用说明.md)与[第三方说明](https://github.com/ziningda/LiveLens/blob/v1.0.0/第三方说明.md)。
