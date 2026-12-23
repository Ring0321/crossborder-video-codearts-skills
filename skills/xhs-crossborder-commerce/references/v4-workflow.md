# v4 五项能力与输入规范

增强模块把授权消费资料、商品事实、原创短视频策划、网站任务、真实成片和运营观察连接到可复查的创意 ID。输入文件保持只读，每次执行使用新的输出目录。所有示范素材和数值均为本地自制模拟数据。

## 1. 运行环境

- 基础 `plan`、`keywords`、`feedback` 和明确概念标签的 `match --engine concepts` 使用 Python 标准库；增强模块已用独立 Python 3.13 环境验证。
- 增强依赖见 `requirements-enhanced.txt`。在 PATH 中提供可执行的 FFmpeg 和 FFprobe（`ffmpeg -version`、`ffprobe -version`）。
- 在 Skill 根目录新建虚拟环境，安装依赖。Windows PowerShell 示例（如已安装 uv）：

  ```powershell
  uv venv --python 3.13 ../.runtime/venv
  uv pip install --python ../.runtime/venv/Scripts/python.exe -r requirements-enhanced.txt
  ../.runtime/venv/Scripts/python.exe scripts/run.py setup-models
  ../.runtime/venv/Scripts/python.exe scripts/run.py doctor
  ../.runtime/venv/Scripts/python.exe scripts/run.py demo-all --output ../demo_all
  ```

  Linux/macOS 对应 Python 路径为 `../.runtime/venv/bin/python`。也可用标准 `python -m venv` 然后通过环境内 Python 执行 `-m pip install -r requirements-enhanced.txt`。

- `setup-models` 仅从公开模型库准备 FastEmbed 多语言 MiniLM 与 Whisper tiny 缓存，首次需要联网并占用额外磁盘。常规推理使用本地模型；`--runtime <目录>` 或环境变量 `XHS_ASSISTANT_RUNTIME` 可指定其他缓存位置，其目录下须有 `models/fastembed` 与 `models/whisper-tiny`。许可证见[开源说明](#开源功能复用与许可证)。
- 可独立运行 `python -B -m unittest discover -s tests -v`。缺少增强依赖时真实模型测试会明确跳过；需要完整验收时先准备模型并确认没有跳过。若使用 `match --engine auto` 且向量运行不可用，报告明确记录原因并改用人工标准概念标签；指定 `embedding` 时缺模型会报错。

以下示例的 `python` 指已经准备好的虚拟环境内解释器。

## 2. 小红书关键词与需求匹配

使用完整的 [demo_insights.json](../examples/demo_insights.json) 作为模板。共同顶层字段是 `version:1`、`demo:false`（真实资料）或 `true`（模拟）。所有日期为实际观察日期；真实案例的 locator 应填写真实来源地址、来源文件或其他可复核记录。

| 字段 | 使用方法 |
| --- | --- |
| `keywords[]` | 每条包含唯一 `id`、`root`、`parent`、`term`、正整数 `level`、`market`、`locale`、`platform`、`observed_on`、`locator`、`permission`。第一级 parent 是词根，更深层可引用父条目 ID；实际看到名次时才填 `rank`。可选 `evidence.note`、`evidence.screenshot`，本地截图路径会计算 SHA-256。 |
| `observations[]` | 同样的来源字段，并提供 `kind`、实际观察简短 `text`、可选标准 `concept` 和 `search_terms`。国内锚点 kinds 为 `red_note/red_search/red_analytics`；海外证据为 `market_search/market_review/market_analytics/customer_feedback`。 |
| `target_markets` | 要验证的海外市场两位代码数组，例如 `["US","JP"]`；各市场独立。 |
| `similarity_threshold` | 0–1 语义候选阈值，示例 0.55。用自己的资料抽样核对阈值。 |
| `relations[]` | `anchor_id`、`source_id`、`stance`（support/oppose/unclear）、`confirmed` 布尔值及可选 note。由阅读原始证据的人确认方向，重复定位不会增加独立证据数。 |

permission 取 `public_reference`、`owned`、`authorized`、`user_provided`、`unknown`。许可未知的资料保留待核记录；已授权的运营数据由商家正常导出或手工取证。每段长文本先按实际语义划分短观察，模型截断上限为 128 tokens。

```bash
python scripts/run.py keywords --input insights.json --output keywords_01
python scripts/run.py keywords --input new_insights.json --previous keywords_01/keyword-library.json --output keywords_02
python scripts/run.py match --input insights.json --engine embedding --output demand_01
```

词库输出 `keyword-library.json`、`关键词库.csv`、`关键词库.md`，保留词根到层级词路径、同来源重复、观察时间、词面意图和购买/内容优先级。排名缺失保持缺失；优先级为词面启发式。跨语种输出 `demand-matches.json`、`demand-matches.csv`、`跨语种需求匹配.md` 及 `case-evidence.json`。实际 384 维多语言向量以余弦相似度筛选；相似但未经确认的关系保持 unclear，支持与反对均可进入证据片段。

读取证据片段，选择商品及市场适用的 `needs[].id`，写到原始策划 JSON 的 `variants[].need_id`。在 `plan` 中通过 `--evidence demand_01/case-evidence.json` 合并；已存在的相同 ID 可重复导入，内容冲突需核对和重新编号。关键词观测并不包含凭空推算的搜索量、购买率或销量。

## 3. 授权参考视频结构

参考 [demo_media.json](../examples/demo_media.json)。实际 `media.json` 设置 `version:1, demo:false`。为 `references[]` 每个视频设置 `id`、本地 `file`、`permission:owned|authorized|licensed`、`source_id`、`market`、`locale`、`observed_on`。支持本地视频容器，路径相对清单或为本地绝对路径。需要有分析该视频的权利。

```bash
python scripts/run.py reference --input media.json --output ref_01
python scripts/run.py plan --input case.json --evidence demand_01/case-evidence.json --reference-brief ref_01/reference-brief.json --output plan_01
```

`reference_analysis.json` 保存 FFprobe 元数据、PySceneDetect 切点秒数、OpenCV 抽样帧、RapidOCR 文字与坐标、faster-whisper 语音段落和词时间戳。相同文件哈希同一市场合并统计；按市场和 locale 输出镜头数、时长和开场/结尾功能候选。打开 `参考视频结构分析.md` 与 `frames/` 复核观测。精简的 `reference-brief.json` 仅携带结构统计、来源编号和原创方向，合入策划时仅使用同市场、同语言的数据。脚本仍应以本商品已确认事实和网站支持的具体时间线原创。

## 4. 网站交接与成片核验

策划输出每个可交接版本的 `video-studio/Vxx_studio-handoff.json`（`kind=xhs-crossborder-studio,version=1`），包含 `brief` 原生策划字段、`workflow` 原生工作流、`materials`（带 SHA-256 的图片清单）、`direct_creation` 商品/脚本/配置和证据编号。每次生成创意得到 64 位哈希 `creative_id`；商品事实、脚本、商品图片内容、版位和市场等变化会改变 ID。素材、工作流 JSON 和商品 CSV 可以独立交接。站内新增导入控件及已有页面操作见[网站交接指南](studio-integration.md)。

从视频工作台正常下载待核验 MP4 后，填写 `reviews[]`，公共字段与参考视频相同，另外填写：

- `variant_id` 对应 `summary.json` 中已交接的具体验收版本。 `target_resolution` 是实际制作档位 `480P`、`768P`、`2K`，默认采用现有策划接手的 768P 档位，其短边下限为 640 像素（480P 为 400；2K 长边为 1900）。同时核对 MP4、显示画幅与计划时长。
- `watchlist` 为 `[{"fact_id":"F04","phrases":["100% waterproof","waterproof"]}]` 形式的用户已知未确认事实和当地语观察词。漏填未确认事实会产生人工待核对提醒。按商品类别补充目标语同义表达、价格、促销、认证、功能或其他需查证声明。
- `safe_area` 是可选的实际版位安全矩形（例如 left=.05, top=.06, right=.95, bottom=.88，归一化 0–1），应按当前目标版位和叠加控件实际区域填入。

```bash
python scripts/run.py review --input generated_media.json --plan plan_01/summary.json --output qa_01
```

可用 `--sample-interval 1.0` 指定规则抽样间隔（秒，至少 0.25）；程序还从实际切点和计划分镜中抽样。输出 `review_summary.json`、`成片质量核验.md`、`frames/`、每片的 `*_studio-review.json` 和验收备注文本。`blocked` 表示发现需要处理的明确格式问题或观察词命中。`human_review` 表示进入人工复核。商品图片近似评分用于定位外观和遮挡候选，ASR/OCR 可能出现误识别和漏检。对重要功能、商标、字幕、语言、实际图片一致性和安全区须完整播放复核。导入网站的报告匹配成品哈希和 SKU，原生验收仍需人工选择并保存。

## 5. 创意试验与持续库

现有反馈 CSV 字段见[案例与反馈输入规范](input-format.md)，可加入 `creative_id`、`output_sha256`（实际 MP4 的 64 位 SHA-256）、`site_job_id`、`site_version_id`。旧 CSV 可继续运行，系统会区分按版本 ID 关联与确切创意/视频关联状态。运营结果由用户从实际业务系统导出，模拟样本标记 simulated。

可选设计清单见 [demo_experiment.json](../examples/demo_experiment.json)。顶层 version=1、demo 与策划相同。每项 `tests[]` 的 test_id 与预设相同，design 为 `observational` 或 `randomized`，metric 为主指标。随机试验需明确 `randomization_confirmed`、`independent_units_confirmed`（布尔值）和预先确定的 `alpha`、`power`、`baseline_rate`、`target_rate`（0–1 的值）。

```bash
python scripts/run.py feedback --input actual_feedback.csv --output feedback_01
python scripts/run.py iterate --input actual_feedback.csv --plan plan_01/summary.json --review-summary qa_01/review_summary.json --design design.json --output iteration_01
python scripts/run.py iterate --input next_feedback.csv --plan next_plan/summary.json --previous iteration_01/creative-library.json --output iteration_02
```

从各版本使用同渠道、市场、语言、版位、受众、时间窗口、币种、归因、主指标及单一改变因素的反馈计算观察值。只有两组独立二项率且确认随机及预设设计、达到预设样本要求时，才用 statsmodels 做样本量、Wilson 区间和两比例检验。未达到样本需求或条件不足时，记录继续验证。不同成片哈希的核验记录不会继承，相同观察组的冲突数据需核对后导入。成片被阻断或无法关联核验时暂停推荐创意。输出 `creative-library.json`（含脚本、分镜、事实、资产哈希、市场、指标等）、`experiment_summary.json`、`next_test.json`、运营迭代报告。将明确的新试验因素写入下一份策划，重复相同步骤。

## 开源功能复用与许可证

本版本实际调用下列公开库的真实算法及接口。直接改写的 MIT 代码保留原始版权与完整许可，受依赖许可证约束的 Python 包、模型和 FFmpeg 由运行环境安装。Skill ZIP 包含本项目源码、改写的分类规则、测试及自制素材。

| 项目及源码 | 实际用途 | 采用版本 / 许可 |
| --- | --- | --- |
| [dstmg/xiaohongshu-keyword-skill](https://github.com/dstmg/xiaohongshu-keyword-skill) | 改写 `scripts/build_ecommerce_workbook.py` 的电商关键词意图分类规则，加入原始来源、层级、校验及历史合并 | [MIT](https://github.com/dstmg/xiaohongshu-keyword-skill/blob/main/LICENSE)，源码 blob `d44d24ecd528766b7dd28e9d82709afc3ef6d50c`。原版权 Yao、dstmg 修改，完整 MIT 文本见 `scripts/insights.py`。 |
| [FastEmbed](https://github.com/qdrant/fastembed) 与 [Qdrant MiniLM ONNX 模型](https://huggingface.co/Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q) | 真实 CPU/ONNX 多语言 384 维向量与语义候选匹配 | 0.10.0；库与模型 Apache-2.0，测试模型快照 `faf4aa4225822f3bc6376869cb1164e8e3feedd0` |
| [PySceneDetect](https://github.com/Breakthrough/PySceneDetect) | ContentDetector 真实镜头边界 | 0.7.4，BSD-3-Clause |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 与 [Whisper tiny CTranslate2 模型](https://huggingface.co/Systran/faster-whisper-tiny) | 本地 CPU INT8 语音识别及时间戳 | 1.2.1，MIT；模型 MIT，测试模型权重 SHA-256 `dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1` |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) | 帧内文字及坐标识别 | rapidocr-onnxruntime 1.2.3，Apache-2.0 |
| [OpenCV](https://github.com/opencv/opencv) | 真实视频帧、参考图多尺度结构与颜色近似候选 | opencv-python 5.1.0.95，Apache-2.0 |
| [statsmodels](https://github.com/statsmodels/statsmodels) | 分组二项比例样本量、Wilson 置信区间和两比例检验 | 0.15.0，BSD-3-Clause |
| [FFmpeg](https://github.com/FFmpeg/FFmpeg)、[PyAV](https://github.com/PyAV-Org/PyAV)、[CTranslate2](https://github.com/OpenNMT/CTranslate2) | 视频规格探测、示范视频制作、音频解码及本地 Whisper 推理 | FFmpeg 按安装版 LGPL/GPL 配置；PyAV 17.0.1 BSD-3-Clause；CTranslate2 4.7.2 MIT |

`requirements-enhanced.txt` 固定了已实测的主要依赖版本，首次安装公开模型后可在本地运行。压缩包未附带这些依赖的二进制、模型权重或 FFmpeg。公开仓库的商业效果声明未用于本项目实测结论。
