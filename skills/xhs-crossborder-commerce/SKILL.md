---
name: xhs-crossborder-commerce
description: 当用户需要从小红书笔记、搜索词或授权数据发现跨境电商机会，建立关键词库、中外需求语义匹配、拆解参考视频、制定当地语言短视频脚本，或在 xhqishitong.cn/video-studio 电商视频工作台制作、核验成片和复盘运营试验时使用。支持证据溯源、商品事实与素材校验、网站策划包和工作流导入、语音字幕及商品外观辅助核验、样本量与持续创意库。
---

# 小红书跨境电商助理 v4.0

帮助中小跨境卖家和电商创意策划师把消费需求转化为可拍摄、可复核、可交接的视频创意。在小红书整理需求、异议与使用情境，结合当地市场独立证据，再以已确认商品事实和可使用素材制作内容。视频工作台负责后续制作。

视频工作台入口 [电商视频工作台](https://xhqishitong.cn/video-studio/home)。`plan`、`keywords`、`feedback` 的基础功能使用 Python 标准库。增强功能复用 FastEmbed、PySceneDetect、RapidOCR、faster-whisper、OpenCV 和 statsmodels，已在 Python 3.13、FFmpeg 及本地模型环境中实测。策划、分析、成片检测均无需视频生成供应商密钥。

先读[增强模块使用与输入规范](references/v4-workflow.md)。需增强运行环境时安装 `requirements-enhanced.txt`，显式执行 `python scripts/run.py setup-models` 准备公开授权模型，以 `doctor` 查看依赖并用 `demo-all` 验证实际推理。已有缓存时推理离线执行。运行前明确指定可读文件和一个新的输出目录。

## 使用入口

| 用户需求 | 处理方法 |
| --- | --- |
| 我要做什么跨境商品、找到小红书用户需求 | 确定目标市场，从用户提供或授权的素材整理需求，按目标市场复核，给出下一步小规模验证优先级 |
| 批量整理搜索联想词、评论和跨境需求 | `keywords` 追加历史词库，按来源、词根、意图、市场分组；`match` 用已下载的多语种模型筛选当地语证据，保留人工确认的支持、反向及未确认关系 |
| 有同类短视频，希望提炼镜头节奏 | `reference` 分析授权参考 MP4 的镜头切点、语音、OCR、开场和结尾候选，按市场聚合结构 |
| 有商品图、笔记链接、商品参数，帮我写出海视频 | 建立事实与素材卡，生成当地语言脚本、字幕、可追溯分镜和网站交接文本 |
| 帮我在电商视频工作台用这套方案 | 导出真实兼容的工作流 JSON，按岗位提供策划表单或直接创作填法 |
| 核验网站生成的成片 | `review` 读取实际视频、策划和图片，核对规格、字幕/语音、商品近似候选、已知未确认声明、安全区；形成含成片 SHA-256 的核验意见 |
| 进口商品准备在小红书种草 | 选择 `import_to_xhs` 与 CN 市场，以中国用户场景及商品来源凭证策划中文笔记、国内视频 |
| 想知道报价能否覆盖变动成本、视频效果怎么样 | 填写同币种、同每单口径的成本，或提供实际反馈 CSV，由脚本计算 |
| 按实际效果沉淀创意和下一次试验 | `iterate` 关联创意记录、成片、质量报告和反馈，验证同口径比较与统计条件，并可追加到历史创意库 |

## 按用户需求执行

1. 明确商品类别、SKU、目标国家/地区、渠道、目标语言、受众、目标以及用户已有的商品事实与素材。默认中国商家出海 `export`；如果方向或商品尚不清楚先询问必要信息。用户只想探索时可以先返回研究清单或带明确标签的探索方案。
2. 查阅[小红书研究与使用规则](references/xiaohongshu-research.md)和[海外市场及渠道研究](references/market-channel-research.md)中当前需求所需部分。若可检索实时公开信息，记录来源、访问日期、市场、时间窗、指标口径和简明摘要；使用用户上传的授权文件或公开可读页面。遇到登录限制只整理已有材料并列出缺项。不要自动抓取受限笔记、猜测小红书账号能力或复用他人作品。小红书国内搜索、收藏、评论等只构成需求线索。目标市场使用当地语搜索、评论、广告创意或商家真实数据核验；保留反例和未知。对出口与进口小红书场景分别处理。
3. 逐条建立可确认的商品事实。每个事实只描述一个可核对属性，将已确认内容与未知属性拆为独立条目。商品图、可见外观、有效规格、使用场景及实际来源和权利要有记录。产品功效、认证、促销、配送、退换等声明必须由使用者提供对应证明并核实其适用范围和有效期。参考笔记的用户意见不能直接变成商品事实。没有确认依据则留作待核对项；不要将它写进正式脚本、字幕、演示画面或评价。原始文件保持只读。
4. 按[案例与反馈输入规范](references/input-format.md)整理本地 `case.json`。每个需求写入小红书来源 ID 与独立目的市场证据的支持/反向/未知关系，为待验证需求提供当地语 `search_terms` 检索候选。每个短视频方案明确版位、当地语言、场景、CTA、实际网站脚本类型及逐镜头 `fact_ids`、`asset_ids`。用当地自然口语、符合人群的情境和计量单位；准确价格及商标留待后期人工核对。优先 15 秒样片，第一镜头前 3 秒内体现钩子，按网站时间表连续分镜。Amazon Sponsored Brands Video 使用横屏预设并至少 6 秒。其他版位按资料中当前规则核验。
5. 有关键词、需求证据和参考视频时，先从用户提供的资料构造相应清单。

   ```bash
   python scripts/run.py keywords --input insights.json --output keyword_run
   python scripts/run.py match --input insights.json --engine embedding --output demand_run
   python scripts/run.py reference --input media.json --output reference_run
   ```

   阅读 `demand_run/case-evidence.json` 及证据来源，确认适用于当前商品和目标市场，从新增需求中选择 `need_id` 写入案例对应方案。向量相似度用于相关性筛选，只有原始资料确认的关系可支持或反对需求。关键词原始排名、日期、截图及使用权按真实记录填写。参考素材用于提炼节奏和镜头结构，放入原创策划的参考简报。

   运行离线校验并生成交接（没有增强输入时可省略两个可选参数）。

   ```bash
   python scripts/run.py plan --input ./case.json --evidence demand_run/case-evidence.json --reference-brief reference_run/reference-brief.json --output ./campaign_output
   ```

   用户只说试一下、没有数据时先演示：

   ```bash
   python scripts/run.py demo-all --output ./demo_all
   ```

   也可用 `plan --demo` 或 `feedback --demo` 单独演示基础模块。阅读 `summary.json`，说明需求证据状态、待核对事实和素材、阻塞项、探索方案与 `next_actions`。`pending_review` 表示证据关联及表单结构完整，仍待人工核对与样片；`exploratory` 表示目的市场需要继续验证；`blocked` 的方案不导出网站交接文件。按报告补齐输入后输出新目录。模拟资料始终标明模拟。

6. 按[网站实际交接指南](references/studio-integration.md)使用 `video-studio/` 下的工作流、商品 CSV、素材及策划交接包。如果网站已应用 v4 接入补丁，策划账号可选择「导入助理策划包」，导入 `Vxx_studio-handoff.json` 新建独立草稿，再上传清单对应图片并确认主图、脚本和制作人。现有网站支持直接创作的工作流与商品 CSV 导入，也可按交接文本填写策划草稿。制作人完整核对任务预览后发起样片；有权限的操作者确认生成和发布。

   从网站取得需要核验的实际 MP4，填写对应策划版本、文件路径、目标档位、许可、未确认事实观察词及版位安全区，并运行：

   ```bash
   python scripts/run.py review --input generated_media.json --plan campaign_output/summary.json --output qa_run
   ```

   `blocked` 表示检测到需处理的阻断项；`human_review` 进入人工复核。参考 `review_summary.json` 定位实际时间、文字、商品和规格问题。v4 接入版可在网站「成品对照验收」导入 `*_studio-review.json`；原有版本可粘贴对应验收备注文本。报告绑定成片 SHA-256 和 SKU，需对当前版本完整播放、核对、保存人工结论。

7. 需要运营复盘时，引导使用用户自己可访问的数据构造反馈 CSV，并运行：

   ```bash
   python scripts/run.py feedback --input ./feedback.csv --output ./feedback_output
   python scripts/run.py iterate --input ./feedback.csv --plan campaign_output/summary.json --review-summary qa_run/review_summary.json --design ./design.json --output ./iteration_output
   ```

   从 `feedback_summary.json` 引用各实际可计算指标，空值及零分母留为待补。依据 `experiment_summary.json` 区分同口径观察和满足预设随机、独立单位、两组二项率及样本量条件的检验，核对 `next_test.json`。使用 `--previous` 增量追加既有创意库。缺乏充分数据、核验被阻断或成片不对应时继续验证。单品贡献按 `unit_economics` 中用户确认的同币种逐项费用由 Decimal 计算。

## 输出文件

- `选品与短视频策划报告.md`、`summary.json`：需求证据、事实锁、逐镜头关联、成本情景、变体试验与待补数据。
- `keyword-library.json`、`关键词库.csv`、`demand-matches.json`、`case-evidence.json`：持续关键词路径、授权需求证据关系与可合入原案例的数据。
- `reference_analysis.json`、`reference-brief.json`、抽样帧：真实镜头边界、文字和语音证据及分市场原创结构参数。
- `video-studio/video-studio-workflow.json`、各版本 `*_studio-handoff.json`、`*_商品导入.csv`、`*_策划交接.txt`、`*_字段.json`：网站原生字段、工作流与追踪 ID。`materials/` 中包含选择的授权图片副本与对应 SHA-256。
- 可选 `小红书笔记草稿.md`：原创内容草稿，按实际商业关系和 AI 参与情形进行发布披露核对。仅在用户需要笔记时生成 `note` 字段。
- `运营反馈复盘.md`、`运营指标.csv`、`feedback_summary.json`：用户反馈数据的逐条计算、同口径比较及下一次试验依据。
- `review_summary.json`、`成片质量核验.md`、`*_studio-review.json`：本地成片分析、可定位问题与网站验收意见。
- `creative-library.json`、`experiment_summary.json`、`next_test.json`：创意迭代记录、试验条件及后续验证。

使用可靠来源，不夸大搜索热度、销量、成交归因或收益。保留客户、订单和私有素材的使用范围，外部分享前由用户自行检查。成片需核对商品真实性、完整播放、声音、字幕、标识、素材权利与实际平台版位规格。
