# 项目复用示例

下列任务使用现有代码、模拟业务数据或用户明确提供的真实资料。各示例可在安装相应技能后作为智能体任务输入。

## 1. 海外需求与策划

> 为一个已授权收纳包整理中文搜索观察和英语市场需求。按 market-evidence-workflow 去重、保留反例，再用 product-fact-and-asset 验证商品图片与宣传事实，调用 xhs-crossborder-commerce 生成当地语言策划与脚本。

预期：证据编号、目标市场、确认事实与输入素材、创意 ID、独立网站交接包。未经确认的声明保持待核。

## 2. 视频与验收

> 导入一段有分析权利的参考视频，拆解真实镜头；以当前商品及计划分析另一段样片，检验核验报告是否与真实成片 SHA-256 相符。

使用 reference-video-structure、multimodal-video-review、media-artifact-contract、offline-model-runtime。预期：切点、抽样、转写和质量报告的实际输出；错误摘要被拒绝；完整人工验收由网站既有角色操作。

## 3. 运营迭代

> 对两条不同开场但其余变量一致的创意，用相同市场及时间窗的有效观看数据估计所需样本量、区间和结论。

使用 creative-experiment-analysis。模拟数据可运行 assets/experiment.example.json；真实结论须绑定实际创意和统计口径。

## 4. 已有网站接入 AI 分析

> 给一个已在使用的短视频制作网站新增耗时分析能力，复用原账号和创作页面。需要保留角色和历史任务。

使用 role-based-video-workflow、native-skill-integration、async-analysis-sidecar、secure-media-ingest。预期：接入契约、单任务生命周期、权限和上传正反例、有效状态恢复。使用本库的参考队列和 ZIP 检查工具可验证核心机制，按目标项目实际实现适配。

## 5. 生产发布与验收

> 对候选版本构建可核验的发布包，建立可回滚版本，确认健康，并复测原有流程和新增分析结果。

使用 git-release-provenance、staged-service-rollout、health-backup-rollback、regression-evidence-review。预期：实际文件摘要、备份校验、预发布及线上业务验证记录。先核对授权范围、服务基线与数据库类型。

## 6. 团队迁移

> 在另一个项目中仅导入媒体上传、任务队列与回归测试技能，保留原有同名技能。先预览，再执行，并检查实际目录。

执行 import_skills.py 的 --dry-run 和重复 --skill 参数，核对实际导入文件及历史保留结果。

