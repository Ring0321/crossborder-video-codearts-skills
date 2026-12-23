# 跨境电商视频 · 云码道研发技能库

**Crossborder Video CodeArts Skills**

本库源于跨境电商视频工作台及小红书跨境电商助理 v4.0 的需求研究、AI 媒体处理、平台开发、正式发布与验证实践。提供 **16 项独立可发现的 Skills、1 个项目研发智能体参考配置、批量导入工具、可执行示例和回归测试**。

- [GitHub](https://github.com/Ring0321/crossborder-video-codearts-skills)
- [GitCode](https://gitcode.com/ring0258/crossborder-video-codearts-skills)
- [跨境电商视频工作台](https://xhqishitong.cn/video-studio/)
- [公开 Skill 目录](catalog.json) · [研发智能体配置](agents/crossborder-video-dev.md) · [复用案例](examples/reuse-cases.md) · [实际验证记录](VALIDATION.md)

## 技能目录

### 跨境业务与内容研发（4 项）

| Skill | 用途 |
| --- | --- |
| [跨境内容智能策划](skills/xhs-crossborder-commerce/SKILL.md) | 完整 v4 助理，关键词、语义、策划、视频、核验及创意反馈实际 CLI |
| [跨境市场证据核验](skills/market-evidence-workflow/SKILL.md) | 来源去重、跨市场支持/反例与证据清单验证 |
| [商品事实与素材授权](skills/product-fact-and-asset/SKILL.md) | SKU 事实、素材权利、文件与 SHA-256 校验 |
| [运营试验与创意迭代](skills/creative-experiment-analysis/SKILL.md) | 真实 statsmodels 样本量、二项指标置信区间与试验条件 |

### AI 视频与模型工程（4 项）

| Skill | 用途 |
| --- | --- |
| [参考视频结构分析](skills/reference-video-structure/SKILL.md) | 复用真实媒体引擎的分镜、关键帧、OCR、ASR |
| [成片多模态质量核验](skills/multimodal-video-review/SKILL.md) | 规格、字幕/语言、商品近似、声明与人工验收 |
| [成片摘要与交接契约](skills/media-artifact-contract/SKILL.md) | 核验报告与实际视频 SHA-256、SKU、创意绑定 |
| [离线模型与运行环境](skills/offline-model-runtime/SKILL.md) | 实际依赖导入、FFmpeg、模型缓存及离线推理 |

### 平台研发与集成（4 项）

| Skill | 用途 |
| --- | --- |
| [多角色工作流与状态校验](skills/role-based-video-workflow/SKILL.md) | 策划、制作、审核、版本及视频关联状态 |
| [原生接口与 Skill 接入](skills/native-skill-integration/SKILL.md) | 原生字段、代理、转换、旧路径和正反例 |
| [独立分析服务与异步任务](skills/async-analysis-sidecar/SKILL.md) | SQLite 参考队列、原子认领、资源和所有者隔离 |
| [媒体上传与压缩包边界](skills/secure-media-ingest/SKILL.md) | 文件安全、ZIP 路径、容量、权限及任务隔离 |

### 云端交付与研发质量（4 项）

| Skill | 用途 |
| --- | --- |
| [Git 与发布一致性核对](skills/git-release-provenance/SKILL.md) | 准确暂存、源码/ZIP/远端提交及哈希 |
| [隔离预发布与正式上线](skills/staged-service-rollout/SKILL.md) | 独立环境、版本切换及原业务回归 |
| [健康监控、备份与回滚](skills/health-backup-rollback/SKILL.md) | SQLite 一致备份、健康及应用回滚验证 |
| [回归测试与真实验收](skills/regression-evidence-review/SKILL.md) | 执行证据、环境与数据类型、未覆盖项 |

## 来源和能力范围

- 小红书跨境电商助理为真实上线版本的完整可执行 Skill，30 项原始文件与 v4.0 安装包及已部署代码逐文件一致，含自制演示素材。参考视频和成片核验技能复用同版本媒体引擎，可分别运行。
- 其余技能依据项目研发实践提炼。提供针对证据、商品素材、二项比例试验、工作流、任务队列、ZIP、源码发布、SQLite 备份和测试结果的独立参考工具；原生接入及隔离部署提供可适配的契约与配置示例。
- 公开内容使用自制模拟素材、通用工程模板和经核对的 Skill 源码。生产账号、真实商品和视频数据、密钥、完整业务库以及生产服务配置保存在原项目。
- 工程参考实现的本地测试和完整 v4 助理的生产使用证据分别记载于 [验证记录](VALIDATION.md)。

## 项目级使用

按华为云码道的项目级目录与 Skill 格式，将所需 `skills/<名称>/` 目录复制至目标项目的 `.codeartsdoer/skills/`，保持引用目录结构；IDE 中确认已识别后启用。

使用本库批量导入（Python 3.10+）

```bash
python tools/import_skills.py <目标项目目录> --dry-run
python tools/import_skills.py <目标项目目录> --agent
python tools/import_skills.py <目标项目目录> --skill secure-media-ingest
```

目标项目须已存在，重复导入保留已有同名技能和智能体。可重复指定 `--skill`，未指定时导入全部技能；`--agent` 可一并安装参考智能体。

项目中可按具体任务调用技能，参考 [复用案例](examples/reuse-cases.md)。媒体和模型 Skill 需要各自声明的 Python 依赖、本地模型、FFmpeg 与 FFprobe；其他工具大多使用标准库。执行完整 v4 助理时参见其 [增强模块工作流](skills/xhs-crossborder-commerce/references/v4-workflow.md)。

## 自检

测试二项指标分析前安装 `skills/creative-experiment-analysis/requirements.txt`，完整 Skill 的增强运行环境见其输入规范。

```bash
python tools/validate_library.py
python -B -m unittest discover -s tests -v
```

额外的模型能力验证命令与实际结果参见 [验证记录](VALIDATION.md)。第三方依赖、原 MIT 分类代码及模型许可参见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

格式及导入方式依据华为云官方 [码道 CLI 技能指南](https://support.huaweicloud.com/usermanual-cli/codeartsagent_cli_0019.html)、[IDE 技能指南](https://support.huaweicloud.com/intl/zh-cn/usermanual-codeartsagent/codeartsagent_ug_0024.html)。

