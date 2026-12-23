# 开源功能复用与许可证

本版本实际调用下列公开库的真实算法及接口。直接改写的 MIT 代码保留原始版权与完整许可，受依赖许可证约束的 Python 包、模型和 FFmpeg 由运行环境安装。Skill ZIP 包含本项目源码、改写的分类规则、测试及自制素材。

| 项目及源码 | 实际用途 | 采用版本 / 许可 |
| --- | --- | --- |
| [dstmg/xiaohongshu-keyword-skill](https://github.com/dstmg/xiaohongshu-keyword-skill) | 改写 `scripts/build_ecommerce_workbook.py` 的电商关键词意图分类规则，加入原始来源、层级、校验及历史合并 | [MIT](https://github.com/dstmg/xiaohongshu-keyword-skill/blob/main/LICENSE)，源码 blob `d44d24ecd528766b7dd28e9d82709afc3ef6d50c`。原版权 Yao、dstmg 修改，完整 MIT 文本见 `skills/xhs-crossborder-commerce/scripts/insights.py`。 |
| [FastEmbed](https://github.com/qdrant/fastembed) 与 [Qdrant MiniLM ONNX 模型](https://huggingface.co/Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q) | 真实 CPU/ONNX 多语言 384 维向量与语义候选匹配 | 0.10.0；库与模型 Apache-2.0，测试模型快照 `faf4aa4225822f3bc6376869cb1164e8e3feedd0` |
| [PySceneDetect](https://github.com/Breakthrough/PySceneDetect) | ContentDetector 真实镜头边界 | 0.7.4，BSD-3-Clause |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 与 [Whisper tiny CTranslate2 模型](https://huggingface.co/Systran/faster-whisper-tiny) | 本地 CPU INT8 语音识别及时间戳 | 1.2.1，MIT；模型 MIT，测试模型权重 SHA-256 `dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1` |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | 帧内文字及坐标识别 | rapidocr-onnxruntime 1.2.3，Apache-2.0 |
| [OpenCV](https://github.com/opencv/opencv) | 真实视频帧、参考图多尺度结构与颜色近似候选 | opencv-python 5.1.0.95，Apache-2.0 |
| [statsmodels](https://github.com/statsmodels/statsmodels) | 分组二项比例样本量、Wilson 置信区间和两比例检验 | 0.15.0，BSD-3-Clause |
| [FFmpeg](https://github.com/FFmpeg/FFmpeg)、[PyAV](https://github.com/PyAV-Org/PyAV)、[CTranslate2](https://github.com/OpenNMT/CTranslate2) | 视频规格探测、示范视频制作、音频解码及本地 Whisper 推理 | FFmpeg 按安装版 LGPL/GPL 配置；PyAV 17.0.1 BSD-3-Clause；CTranslate2 4.7.2 MIT |

`requirements-enhanced.txt` 固定了已实测的主要依赖版本，首次安装公开模型后可在本地运行。压缩包未附带这些依赖的二进制、模型权重或 FFmpeg。公开仓库的商业效果声明未用于本项目实测结论。

本库独立媒体结构分析和成片核验技能所带 common.py 与 media.py 文件直接来自完整 v4 Skill，保持同一字节版本。其余新增参考工具使用 Python 标准库或已注明的依赖。示例视频和图片为自制模拟素材。
