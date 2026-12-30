# 映译 LiveLens Mac 版 · 本机试用

本版本源自 Windows v1.1.0。NLLB 量化翻译模型依据 CC BY-NC 4.0 提供，仅限非商业用途。模型作者、量化版本、原文链接及第三方声明见同目录的《第三方说明.md》和 licenses。该文件提到的 Windows 采集及语音接口仅适用于 Windows。

本版使用 Apple ScreenCaptureKit、AVFoundation 和 Carbon 快捷键接口，使用 Tesseract 和 30 个 tessdata_fast 识别包。朗读使用 espeakng-loader 0.2.4 的 macOS arm64 动态库及 eSpeak NG 1.52.0 数据，遵循 GNU GPL v3 或更高版本。参见 licenses/GPL3-LICENSE.txt 和 [对应上游源代码](https://github.com/espeak-ng/espeak-ng/tree/1.52.0)。PyObjC 桥接模块和运行库许可见 licenses/mac。本机试用包未经正式签名和公证，尚未审定对外分发所需的全部许可与对应源代码。

开始翻译前请确认你有权处理所选内容。系统回放包括所有应用的播放声音，框选仅限制画面。隐私信息只在本机内存中处理，停止后可自行导出本次双语文本，退出不留历史。更新检查只访问 GitHub，可在更多选项关闭。
