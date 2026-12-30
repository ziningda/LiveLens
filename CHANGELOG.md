# 映译 LiveLens Mac-Pro v1.1.0

[下载 Apple Silicon 版](https://github.com/ziningda/LiveLens/releases/download/mac-pro-v1.1.0/LiveLens-Mac-Pro-1.1.0-macOS-arm64.zip) · [Mac 使用说明](使用说明-macOS.md) · [校验文件](https://github.com/ziningda/LiveLens/releases/download/mac-pro-v1.1.0/LiveLens-Mac-Pro-1.1.0-macOS-arm64.zip.sha256)

感谢 [@NotMeee](https://github.com/NotMeee) 贡献首个 Mac 桌面版本。Mac-Pro 是版本名，搭载 Apple 芯片并运行 macOS 14.2 或以上系统的 Mac 均可使用。

- 支持标题、其他画面文字与语音字幕的独立开关，保留字幕拖动、控制条自动隐藏和双语记录导出。
- 画面识别优先使用 Apple Vision，内置 30 个 Tesseract 识别包。包含 NLLB、三档 Whisper 模型和中文简繁转换。
- 通过 Core Audio 读取系统播放声音，使用 macOS 系统语音朗读。首次使用请按系统提示授权。
- Mac-Pro 独立检查更新并打开对应发布页。Windows v1.1.0 及现有一键升级继续可用。
- 本版为临时签名，未经 Apple 公证。翻译模型仅供非商业用途。

---

# 映译 LiveLens v1.1.0 · Windows 免安装版

## 下载映译 LiveLens v1.1.0

| 你当前的版本 | 下载一个文件即可 |
| --- | --- |
| 首次使用或旧版文件缺失 | [Windows 免安装版（约 1.57 GB）](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-1.1.0-Windows-x64-Portable.zip) |
| v1.0.0 | [从 v1.0.0 直接升级（约 11 MB）](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-Update-1.0.0-to-1.1.0-Windows.zip) |
| v1.0.1 | [从 v1.0.1 直接升级（约 10 MB）](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-Update-1.0.1-to-1.1.0-Windows.zip) |

**首次使用**请将完整包解压到可写目录，双击 `LiveLens.exe`。建议使用 Windows 11 的 64 位系统。无需登录或填写 API 密钥。

**从旧版升级**请先导出需保留的翻译记录，从托盘退出映译。解压对应的小更新包，把里面 `LiveLens` 文件夹的全部内容复制到旧版 `LiveLens.exe` 旁，合并文件夹并替换同名文件。保留原来的 `_internal`、`models`、`ocrpacks` 和 `LiveLens.ini`。小更新包不能单独运行。v1.0.0 和 v1.0.1 这次需要手动升级，均可直达 v1.1.0。

## 以后可以一键升级

- 默认每天最多检查一次正式更新。可在「更多选项」关闭自动检查或点「立即检查」。
- 有新程序时，先停止翻译，点「一键升级」。程序优先选择匹配的小包，缺少对应补丁时会标明完整包的大小。确认后自动下载、校验、安装并重启。
- 未导出的翻译记录会先提醒。下载校验失败时保持原版，安装或启动失败时尝试恢复旧版。更新时请保持应用目录及其上级目录可写，关闭其他映译窗口。
- 识别包仍为 v1.0.0，无需重下。[独立识别包](https://github.com/ziningda/LiveLens/releases/download/v1.1.0/LiveLens-OCR-1.0.0.zip) 仅供修复。各压缩包均提供同名 SHA-256 校验文件。

## 中文翻译和语音字幕

本版包含 v1.0.1 的翻译优化。28 种外语译成中文时，改进了新闻栏目、部分时间、金额和条件句。语音在停顿时提前识别，确认分段和音频一致后复用结果。主面板的「译文对比」提供 256 组新旧译文。

同一段两句英文合成播报每版回放 4 次，v1.0.0 到 v1.0.1 的平均出字等待由 1.38 秒降至 1.02 秒。另测 24 句英文，8 句一批的平均翻译时间由 1.489 秒变为 1.563 秒。实际直播仍会受语速、背景音和电脑负载影响。复杂长句仍可能漏译。

翻译全程在本地完成。检查或安装更新时会连接 GitHub。程序未做代码签名，内置翻译模型限非商业使用。

[使用说明](https://github.com/ziningda/LiveLens/blob/v1.1.0/使用说明.md) · [第三方许可](https://github.com/ziningda/LiveLens/blob/v1.1.0/第三方说明.md) · [反馈问题和建议](https://github.com/ziningda/LiveLens/issues/new/choose) · [历史版本](https://github.com/ziningda/LiveLens/releases)

---

# 映译 LiveLens v1.0.1 · Windows 免安装版

## 选择下载

- **已在使用 v1.0.0**　[下载 Windows 小更新包（11.1 MB）](https://github.com/ziningda/LiveLens/releases/download/v1.0.1/LiveLens-Update-1.0.0-to-1.0.1-Windows.zip)。先导出需要保留的翻译记录，再从托盘退出映译。解压更新包，打开里面的 `LiveLens` 文件夹，将其中的全部内容复制到旧版 `LiveLens.exe` 所在目录，合并文件夹并替换同名文件。请保留原来的 `models`、`_internal`、`ocrpacks` 和 `LiveLens.ini`。补丁无法单独运行。
- **首次使用或旧版文件不完整**　[下载 Windows 免安装版（约 1.57 GB）](https://github.com/ziningda/LiveLens/releases/download/v1.0.1/LiveLens-1.0.1-Windows-x64-Portable.zip)。完整解压后双击 `LiveLens.exe`，无需登录或配置 API 密钥。建议使用 Windows 11 的 64 位系统。
- **识别包仍为 v1.0.0**　两种方式都不需要另下语言包。[独立识别包（约 41 MB）](https://github.com/ziningda/LiveLens/releases/download/v1.0.1/LiveLens-OCR-1.0.0.zip) 仅供修复。

## 这次更新了什么

- 完善 28 种外语译成中文时的新闻栏目名称，改进部分时间、金额、航班和条件句的译法。加入本地简繁转换。
- 语音识别空闲时利用停顿提前识别。确认分段且音频一致后才采用结果。翻译上一句时可以识别下一句，保留原有 Base 语音模型及默认分段时长。
- 缩短短句在画面上的停留时间。若某句严重积压且下一句已识别好，过时译文只保留在翻译记录中。
- 主面板新增「译文对比」，可离线查看 256 组新旧译文及耗时。翻译仍在本机完成，没有接入付费在线服务。

## 实测和限制

在同一台电脑上，用一段含两个短句的合成英文新闻按原速回放，每版各 4 次。两版断句、原文和译文一致，从保留的音频片段结束到程序发出字幕的平均等待时间由 1.38 秒降至 1.02 秒。该结果不含播放设备和界面绘制延迟。另用 24 句英文独立测试，单句翻译平均从 0.527 秒变为 0.516 秒，每批 8 句平均从 1.489 秒变为 1.563 秒。

连续快读、嘈杂背景或复杂长句仍可能导致延迟和漏译。以上结果仅代表测试样本。内置翻译模型仅限非商业使用。程序未进行代码签名，可使用附件中的同名 `.sha256` 核对下载文件。

[使用说明](https://github.com/ziningda/LiveLens/blob/v1.0.1/使用说明.md) · [第三方许可](https://github.com/ziningda/LiveLens/blob/v1.0.1/第三方说明.md) · [反馈问题和建议](https://github.com/ziningda/LiveLens/issues/new/choose) · [返回 v1.0.0](https://github.com/ziningda/LiveLens/releases/tag/v1.0.0)

---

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
