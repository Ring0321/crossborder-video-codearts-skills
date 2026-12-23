---
name: media-artifact-contract
description: 用于在策划包、素材、生成任务、核验报告和创意记录之间建立可核对的 SKU、版本、SHA-256 关联，并在导入前拒绝错配。
---

# 成片摘要与交接契约

## 执行

1. 为交接对象保存 schema 版本、SKU、创意 ID、输入素材摘要、原生字段和目标输出摘要。生成任务替换成片时创建新的输出摘要。
2. 下载成片后以二进制流计算完整 SHA-256。质量报告和导入目标要比对同一摘要、SKU 及已知创意 ID。
3. 执行 `python scripts/check_binding.py REPORT.json VIDEO.mp4 --sku SKU --creative-id ID`，检查 v4 成片核验报告的结构和身份绑定。可按 [示例报告](assets/review-binding.example.json) 理解字段。
4. 错配时保留原任务与验收意见，解释具体不一致字段；匹配时把辅助核验作为新意见交给已有验收流程。报告状态为 blocked 时保持阻塞。
5. 在更换源商品图、脚本、成片文件或规划版本后重新生成关联记录。

## 验收

任意不同成片、SKU 或创意报告不可关联；绑定成功只表明身份一致，人工审批仍按业务规则执行。

