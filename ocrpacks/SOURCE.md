# 映译 LiveLens 离线画面识别语言包

采用 [Tesseract OCR 项目的 tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd) 数据，固定版本为 `87416418657359cb625c412a48b6e1d6d41c29bd`，按 [Apache License 2.0](https://github.com/tesseract-ocr/tessdata_fast/blob/87416418657359cb625c412a48b6e1d6d41c29bd/LICENSE) 提供。所选 30 个训练文件保持原样。每个文件的来源为该版本仓库根目录下的同名文件。

`languages.json` 记录程序中的语言代码与模型名称对应关系。`manifest.json` 记录每个文件的字节数、官方仓库 Git 对象标识和本地 SHA-256 校验值。核对时请使用随附的 Apache 2.0 许可证原文件。

开发人员可在包含本文件的目录中用 Python 3 运行以下命令。默认只检查本地数据，添加 `--download` 参数时才从官方仓库补齐缺失或损坏的数据。如果文件位于其他目录，可用 `--data-dir` 指定语言包目录，并用 `--license-file` 指定许可证路径。

```sh
python verify_ocr.py
python verify_ocr.py --download
```
