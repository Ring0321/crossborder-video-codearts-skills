---
name: reference-video-structure
description: 用于对拥有分析权利的本地参考视频执行镜头检测、关键帧、OCR 与语音转写，提炼可用于原创制作的镜头节奏。
---

# 参考视频结构分析

## 运行

准备 Python 3.13、FFmpeg/FFprobe、本地 Whisper tiny CTranslate2 模型和 [媒体依赖](requirements.txt)。可使用跨境助理的模型准备命令，也可从模型原项目取得经过校验的本地模型。此分析命令只使用本地模型。

按照 [媒体清单示例](assets/reference.example.json) 登记文件、授权、市场、语言和日期。在技能目录执行：

```bash
python scripts/analyze.py reference.json --whisper-model /path/to/whisper-tiny --output result_reference
```

脚本使用实际 v4 媒体引擎调用 PySceneDetect、RapidOCR、faster-whisper 与 OpenCV。输出 `reference_analysis.json`、`reference-brief.json`、画面抽样及结构报告。

## 解释与复用

1. 检查 FFprobe 规格和真实切点；抽样与 ASR/OCR 缺项保持显式状态。
2. 按市场及语言汇总开场、演示、结束的结构候选；相同文件哈希在相同市场去重。
3. 将结构作为原创脚本节奏参考，商品事实、脚本内容和素材来源仍由当前商品独立确认。
4. 输出镜头时间、功能候选、画面及语音定位和抽样局限。

## 验收

本地授权素材可被实际解码；输入摘要分析前后相同；结构报告保留真实切点和缺项。

