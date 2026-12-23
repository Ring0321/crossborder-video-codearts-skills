# 案例与反馈输入格式

该格式供 Skill 整理用户资料并调用离线脚本。完整可运行样例见 `examples/demo_case.json`、`examples/demo_feedback.csv`。真实使用时将用户的商品图与案例 JSON 放在同一个私有工作目录，文件路径可以是绝对路径或相对案例 JSON 所在目录。所有模拟样例仅供验证逻辑。

## 1. 案例 JSON

| 顶层字段 | 格式与用途 |
| --- | --- |
| `version` | 整数 `1` |
| `demo` | 布尔值；`true` 为练习，`false` 为真实案例（`demo://` 来源不得用于真实案例） |
| `campaign` | 单个 SKU、目标市场、人群、经营方向的简要信息 |
| `product` | SKU、名称、事实条目、素材条目 |
| `sources` | 来源登记列表；每条包含 ID、来源类别、市场、日期、定位与权限 |
| `needs` | 小红书需求和当地验证来源的相互关系 |
| `variants` | 本地化视频方案、时间轴、事实及素材引用 |
| `unit_economics` | 可选，每单同币种变动成本试算输入 |
| `note` | 可选，原创小红书内容或运营复盘文案 |

各列表条目内的 `id` 使用英文字母、数字、下划线或连字符（最多 64 字），同列表唯一；引用须指向已登记 ID。输入示例含 4 个创意，分别演示可核对、探索及拦截。

### 1.1 目标及来源

`campaign` 字段 `title`、`direction`、`market`、`audience`、`goal` 必填；`client` 可空。`export` 表示中国商家面向海外市场，`import_to_xhs` 表示进口商品面向小红书中国用户。`market` 是单一两位代码，例如 US、GB、DE、JP、CN；进口小红书模式使用 CN。

每条 `sources` 示例：

```json
{
  "id": "M01",
  "kind": "market_search",
  "platform": "实际数据工具或来源渠道",
  "market": "US",
  "observed_on": "2026-12-20",
  "period": "实际观察时间窗及指标口径",
  "locator": "用户保存的资料路径或可复核的原始 HTTPS 链接",
  "permission": "user_provided",
  "summary": "真实观察摘要；没有查到的数据留为待补，不填写猜测数值。"
}
```

来源类别包括 `red_note`（笔记）、`red_search`（搜索）、`red_analytics`（授权运营数据）、`market_search`、`market_review`、`market_analytics`、`customer_feedback`、`product_record`（商品参数或凭证）、`material_record`（素材原始文件、许可记录）、`policy`（官方规则）。`permission` 可选 `public_reference`、`owned`、`authorized`、`user_provided`、`unknown`。`public_reference` 只用于简要观察和来源链接，制作使用素材须另有合法权利。

`market` 可为单一市场代码或 `GLOBAL`。`GLOBAL` 来源不计入某一目的市场需求证据；商品规格等通用事实可使用 `GLOBAL`。同一渠道来源避免使用不同别名制造伪独立证据。`observed_on` 为真实观察日期。旧来源应核对仍然有效；定量信息在 `period` 中写明时间范围和口径。

### 1.2 商品事实、素材、需求

`product.sku` 和 `product.name` 为文本。`facts` 逐条记录：

```json
{"id":"F01","kind":"appearance","statement":"商品实拍可见的颜色及形状","source_ids":["P01"],"confirmed":true}
```

`kind` 包括 `appearance`、`usage`、`material`、`dimension`、`performance`、`certification`、`price`、`logistics`、`returns`、`other`。一条事实仅描述一个可判定的商品属性，未知容量、防水性能等以单独条目设为 `confirmed:false`，勿混入已确认的用途描述。只有 `confirmed:true` 且至少关联一条用户提供、拥有或授权的 `product_record` 的事实计入已确认集合。至少应有产品外观事实，保障网站生成商品一致性。对价格、配送、功效、认证及促销等实际商品声明，源凭证须包含适用对象、条件与有效期；模型及用户需要核对实际文字是否符合声明依据。

`assets` 逐条记录：

```json
{"id":"A01","role":"main","file":"product-main.jpg","description":"用户实拍正面","rights":"owned","source_ids":["A01-SRC"]}
```

角色为 `main`、`detail`、`scene`、`reference`。权利为 `owned`、`licensed`、`reference_only`、`unknown`。脚本核对本地生成用 JPG / JPEG / PNG / WebP 文件、图片头格式、384–4096 像素与 0.4–2.5 宽高比，以及记录的使用权及对应来源。每个方案只选一张主图，图数和总大小符合网站 9 张 / 8 MiB 限制。生成交接时在 `video-studio/materials/` 复制被选中的可用本地图片并保留 SHA-256；制作人可随交接文本一同获得素材。图片实际内容、权利有效性及成片仍由网站与人员核验。`reference` 图片或视频用作调研，不作为本技能生成素材。

`needs` 每个需求条目包含 `id`、`insight`、`red_sources` 和 `market_evidence`：

```json
{"id":"H01","insight":"待验证的使用场景","red_sources":["X01"],"search_terms":["local product keyword"],"market_evidence":[{"source_id":"M01","stance":"support"},{"source_id":"M02","stance":"oppose"}]}
```

`search_terms` 是供用户下一步查证的当地语检索候选列表，尚未实查的词只作为搜索输入。`stance` 为 `support`、`oppose`、`unclear`，由阅读源资料的人判断并保留反例。目标市场、来源类型及许可均匹配时才计入。进口模式允许中国小红书来源作为当地证据。出口模式的小红书国内线索与海外验证分轨。至少两个独立渠道和不同定位的支持来源加有效小红书线索，会标为多来源支持；有反向证据则标为冲突。单一支持为初步证据，没有当地支持则待验证。这个规则是资料完整性和创意优先级指标，不能直接推导销量。

### 1.3 视频方案

`variants` 每个方案必填 `id`、`need_id`、`channel`、`locale`、`duration`、`title`、`scene`、`cta`、`creative`、`shots`。

| `channel` | 当前生产预设 | 目的市场 |
| --- | --- | --- |
| `tiktok_shop_us` | 9:16、15 秒优先 | US |
| `tiktok_infeed_ads` | 9:16、15 秒优先 | 海外目标市场 |
| `instagram_reels_ads` | 9:16、15 秒优先；使用策划交接 | 海外目标市场 |
| `amazon_sponsored_brands_video` | 16:9、6 至 15 秒 | 海外 Amazon 目标市场 |
| `xiaohongshu_video_note` | 9:16、15 秒优先 | CN 进口小红书模式 |

`locale` 使用市场化语言代码，例如 `en-US`、`en-GB`、`de-DE`、`ja-JP`、`zh-CN`。网站策划字段为自由文本，直接创作页当前语言下拉为英语、中文、德语、法语、日语及西班牙语。其它语言或版位可经策划交接传入并人工核对，具体模型能力仍取决于账号。

当前网站普通策划交接按默认镜头时间生成提示词。模型先适配以下实际时间表，避免交接脚本与网站追加的镜头安排冲突。

| 时长（秒） | 镜头时间（秒） |
| --- | --- |
| 5 | 0–5 |
| 6 | 0–6 |
| 8 | 0–3.6、3.6–8 |
| 10 | 0–4.5、4.5–10 |
| 12 | 0–3.6、3.6–9、9–12 |
| 15 | 0–4.5、4.5–11.3、11.3–15 |

第一镜头内的前 3 秒仍可使用价值钩子。若在网站选用已确认的其它分镜或专用模板，重新核对其时间计划；本离线格式以实际默认交接为基准。发布规格按当前平台资料与实际导出检查。

`creative` 对应网站真实脚本类型。填齐所选类型的必填字段，每条不超过 400 字。

| 类型 | 必填 fields | 可选 fields |
| --- | --- | --- |
| `unboxing` 开箱 | `packaging`, `contents`, `sequence` | 无 |
| `detail` 细节展示 | `parts`, `detail_reference` | `texture` |
| `lifestyle` 场景使用 | `location`, `user`, `action` | 无 |
| `wear` 穿戴演示 | `wear_reference`, `angles`, `motion` | 无 |
| `problem` 问题解决 | `problem`, `solution`, `proof` | `limits` |
| `brand` 品牌展示 | `style`, `message`, `brand_assets` | `ending` |

`shots` 中的 `start`、`end` 为连续的时间值，`visual` 为原创镜头描述，`voice`、`overlay` 分别为当地语言的旁白、字幕（无则空字符串），`fact_ids`、`asset_ids` 引用已登记事实和图片。每个进入制作的镜头必须有来源明确的商品事实与可用素材。具体声明的自然语言语义仍需人工对照。举例：

```json
{"start":0,"end":6,"visual":"展示参考图可见的商品与真实使用动作","voice":"See the product details.","overlay":"Product details","fact_ids":["F01"],"asset_ids":["A01"]}
```

可选 `test` 对象为 `{"id":"TEST-HOOK","variable":"hook","primary_metric":"hold_3s_pct"}`。同测试至少两个创意，主指标、渠道、语言、时长、需求、场景与脚本类型一致。`hook` 配对允许第一镜头变化，后续镜头及 CTA 保持相同；`cta` 配对允许结尾变化。脚本结构匹配后仍需在实际投放保持同组条件。

### 1.4 费用与小红书笔记

`unit_economics` 采用同一三位币种 `currency`，下列字段都是每单实际或用户明确给出的情景值，用十进制字符串输入（无费用时由用户明确填 `"0"`，未知留空）：`sale_price`, `discount`, `product_cost`, `packaging`, `freight`（含运输保险）, `duty_tax`（不可抵扣税费）, `platform_fee`, `payment_fee`, `expected_return_cost`, `other_variable_cost`, `ad_cost_per_order`。脚本算折后收入、广告前变动成本和贡献、广告成本上限及广告后单品贡献；缺数据时保留未计算项。税率、HS 编码、价格、币种和可抵扣性使用商家确认记录。

`note` 可额外生成小红书内容稿。字段 `title`、`paragraphs`（列表，每项 `text`、`fact_ids`、`source_ids`）、`tags`（列表）、`relationship`（`own_product`、`paid_cooperation`、`none`、`unknown`）、`ai_assisted`（布尔值）。正文只写用户真实经历或明确的模拟/假设，按商业关系、素材许可和 AI 内容标识进行发布前核对。未知关系保留待确认提示。

## 2. 反馈 CSV

使用 `examples/demo_feedback.csv` 的表头作为模板（UTF-8，允许 BOM）。每行是同平台同一观察期内一个创意的汇总。不要将模拟样本标成真实数据。

| 字段 | 说明 |
| --- | --- |
| `variant_id`, `test_id` | 创意版本与配对测试 ID |
| `sample_type` | `simulated` 或 `actual` |
| `channel`, `market`, `locale`, `placement` | 同一渠道和版位、国家/地区、语言 |
| `objective`, `audience` | 广告/内容目标与实际受众 |
| `start_date`, `end_date` | 同一观察日期范围 YYYY-MM-DD |
| `attribution`, `metric_definition`, `currency` | 平台实际归因设置、指标定义、三位币种 |
| `changed_variable`, `primary_metric` | 预设变化因素与目标指标 |
| `impressions`, `video_starts`, `views_3s`, `completions`, `clicks`, `click_orders`, `orders` | 非负整数；未获得填空，明确零才填 0。`click_orders` 必须是点击归因订单。 |
| `ad_spend`, `attributed_revenue` | 观察期、同币种实际花费和归因成交金额 |
| `creative_id`, `output_sha256`, `site_job_id`, `site_version_id`（可选，v4） | 关联完整创意标识、实际成片二进制 SHA-256 和原生网站任务或版本。两个哈希如填写均为 64 位十六进制字符，成片复核只匹配同一哈希。 |

主指标取 `ctr_pct`、`hold_3s_pct`、`completion_pct`、`click_cvr_pct`、`cpa`、`roas`。脚本按点击/曝光、3 秒观看或完播/播放开始、点击归因订单/点击、花费/归因订单、归因成交金额/花费分别计算。比率乘 100 显示百分比，CPA 与 ROAS 保留两位小数。空值或零分母不填假结果。跨时段、市场、版位、指标定义、币种及实际/模拟样本分别比较；同组的较优观察值用于形成下一轮假设，证据强度以实际试验设计和样本为准。

## 3. 运行与修复

在技能文件夹执行 `python scripts/run.py plan --input <case.json> --output <新目录>` 或 `python scripts/run.py feedback --input <feedback.csv> --output <新目录>`。脚本输入只读；每次交付新目录，确保此前结果仍可审查。Windows 上可用 `py -3` 替代 `python`。

v4 增量关键词和跨语种证据、参考视频、成片核验及迭代的实际 JSON 模板和运行方式见[增强模块使用与输入规范](v4-workflow.md)。`plan` 可使用 `--evidence` 合入需求证据片段、通过 `--reference-brief` 合入结构简报。同市场、同语言的简报会进入真实策划交接。
