---
name: multimodal-video-review
description: 用于对已生成的实际视频结合策划、商品图、语言、字幕、声明及安全区进行辅助检查，并生成绑定成片内容摘要的人工验收报告。
---

# 成片多模态质量核验

## 运行

准备 Python 3.13、FFmpeg/FFprobe、本地 Whisper 模型与 [媒体依赖](requirements.txt)。使用跨境助理生成的当前 `summary.json` 及其关联商品素材，参考 [核验输入示例](assets/review.example.json)。

```bash
python scripts/review.py media.json --plan summary.json --whisper-model /path/to/whisper-tiny --output result_review
```

该脚本使用实际 v4 媒体引擎，探测规格、抽样、OCR、语音识别及商品外观近似候选，将核验结果绑定真实 MP4 的 SHA-256、SKU 与创意编号。

## 核验流程

1. 先验证成片是否对应当前创意和目标规格。读取原策划分镜、商品图哈希、已确认声明及字幕和旁白。
2. 对阻塞问题提供具体时间、证据和修正建议；抽样失败、转写缺口、近似度偏低和语言对照等定位为需人工确认。
3. 只有脚本明确支持的事实可出现在正式验收意见中；视觉近似、OCR、ASR 的结果不足以独立证明商品身份或最终授权。
4. 检查输出 `*_studio-review.json` 和核验报告，在适用网站导入后完整人工播放，按原有角色权限进行验收。

## 验收

正常素材进入人工验收，阻塞问题有定位；报告匹配实际成片摘要，新的成片需新的核验结果。

