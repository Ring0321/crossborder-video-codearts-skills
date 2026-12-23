"""Build copy-ready planning fields against Video Studio's checked source contract."""

from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlsplit

from common import choice, obj, require, text


STUDIO_HOME = "https://xhqishitong.cn/video-studio/home"
STUDIO_PLANNING = "https://xhqishitong.cn/video-studio/planning"
STUDIO_WORKFLOW = "https://xhqishitong.cn/video-studio/#workflow"
DURATIONS = (5, 6, 8, 10, 12, 15)
LANGUAGES = {"en": "英语", "zh": "中文", "de": "德语", "fr": "法语", "ja": "日语", "es": "西班牙语"}

# The ratios and durations here are production presets. Final publication is placement-specific.
PROFILES = {
    "tiktok_shop_us": {
        "label": "TikTok Shop US 商品短视频", "platform": "TikTok", "ratio": "9:16", "min_duration": 5,
        "guidance": "优先 15 秒，前段给出真实使用场景，说明一个已确认的卖点并提供适当商品引导。核对美国站内容与 AIGC 标识。",
    },
    "tiktok_infeed_ads": {
        "label": "TikTok In-Feed Ads", "platform": "TikTok", "ratio": "9:16", "min_duration": 5,
        "guidance": "竖屏优先，前 3 秒明确商品价值；字卡避开界面安全区。发布前按实际 Spark/Non-Spark 版位核对规格。",
    },
    "instagram_reels_ads": {
        "label": "Instagram Reels Ads", "platform": None, "ratio": "9:16", "min_duration": 5,
        "guidance": "竖屏、字幕清晰、使用可商用音频；按实际 Reels 广告版位检查安全区与像素。策划表支持填写该平台名，直接创作下拉未列出 Instagram。",
    },
    "amazon_sponsored_brands_video": {
        "label": "Amazon Sponsored Brands Video", "platform": "Amazon", "ratio": "16:9", "min_duration": 6,
        "guidance": "横屏 6 秒起，商品清晰、静音也能理解、目标站点语言一致；导出后按 1280×720、1920×1080 或实际版位支持尺寸与音频规则复核。",
    },
    "xiaohongshu_video_note": {
        "label": "小红书视频笔记", "platform": "小红书", "ratio": "9:16", "min_duration": 5,
        "guidance": "中文实用场景与真实商品细节，按当前客户端核对上传要求、商业合作披露及 AI 标识。9:16 为创作预设。",
    },
}

# Match public/web/planning-catalog.js in the inspected website checkout.
CREATIVE_TYPES = {
    "unboxing": ("开箱", ("packaging", "contents", "sequence"), ()),
    "detail": ("细节展示", ("parts", "detail_reference"), ("texture",)),
    "lifestyle": ("场景使用", ("location", "user", "action"), ()),
    "wear": ("穿戴演示", ("wear_reference", "angles", "motion"), ()),
    "problem": ("问题解决", ("problem", "solution", "proof"), ("limits",)),
    "brand": ("品牌展示", ("style", "message", "brand_assets"), ("ending",)),
}

FIELD_LIMITS = {
    "title": 120, "client": 120, "product": 200, "sku": 100, "need": 1600,
    "audience": 400, "selling_points": 1600, "must_keep": 1200, "scene": 800,
    "research": 2400, "script": 3000, "platform": 80, "language": 80, "links": 8000,
}
FIELD_LABELS = {
    "title": "资料标题", "client": "客户名称", "product": "商品名称", "sku": "商品编号 SKU",
    "need": "客户需求与交付目标", "audience": "目标受众", "platform": "投放平台",
    "language": "视频语言", "duration": "期望时长（秒）", "ratio": "画面比例",
    "selling_points": "已确认的商品卖点", "must_keep": "必须保留的外观与细节",
    "scene": "建议使用场景", "links": "参考视频 / 分享页链接", "research": "参考片观察与可借鉴内容",
    "script": "建议脚本 / 创意方向",
}


def default_timeline(duration):
    """Mirror the site default showcase/wear time plan used in planner handoff."""
    total = Decimal(duration)
    if duration <= 6:
        cuts = [Decimal(0), total]
    else:
        fractions = (Decimal("0.45"),) if duration <= 10 else (Decimal("0.30"), Decimal("0.75"))
        cuts = [Decimal(0), *(total * f for f in fractions), total]
        cuts = [cut.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) for cut in cuts]
    return list(zip(cuts, cuts[1:]))


def creative_fields(value):
    value = obj(value, "creative")
    key = choice(value.get("type"), tuple(CREATIVE_TYPES), "creative.type")
    _, required, optional = CREATIVE_TYPES[key]
    fields = obj(value.get("fields"), "creative.fields")
    require(set(fields) <= set(required + optional), "脚本专项字段包含当前类型不支持的字段")
    result = {field: text(fields.get(field, ""), f"creative.fields.{field}", 400, field in required)
              for field in required + optional}
    return {"type": key, "version": 1, "fields": result}


def public_links(sources):
    links = []
    for source in sources:
        locator = source["locator"]
        if source["permission"] != "public_reference" or any(char.isspace() for char in locator):
            continue
        try:
            url = urlsplit(locator)
            valid = url.scheme == "https" and url.netloc and not url.username and not url.password
        except ValueError:
            valid = False
        if valid and locator not in links:
            links.append(locator)
    return "\n".join(links)


def handoff_fields(campaign, product, need, variant, facts, identity, sources, sample):
    profile = PROFILES[variant["channel"]]
    language = LANGUAGES.get(variant["locale"].split("-")[0], variant["locale"])
    creative = variant["creative"]
    script_lines = [
        f"目的版位：{profile['label']}；目标市场：{campaign['market']}；语言：{variant['locale']}；{variant['duration']} 秒，{profile['ratio']}。",
        "商品以提供的主图、细节图及确认事实为准，保留外观与结构；以下为本次原创脚本。",
    ]
    for shot in variant["shots"]:
        script_lines.append(f"{shot['start']}–{shot['end']} 秒｜画面：{shot['visual']}"
                            + (f"｜旁白：{shot['voice']}" if shot["voice"] else "")
                            + (f"｜字幕：{shot['overlay']}" if shot["overlay"] else ""))
    script_lines.extend((f"结束引导：{variant['cta']}", profile["guidance"],
                         "精确字幕、价格、标识和披露信息留待实际成片校验。避免生成未证实功能、客户评价或平台界面。"))
    research_lines = [f"小红书需求：{need['insight']}", f"市场证据状态：{need['label']}"]
    research_lines.extend(f"[{s['id']}] {s['platform']}（{s['market']}，{s['observed_on']}）{s['summary']}" for s in sources)
    research_lines.append("参考资料用于提炼使用场景与内容结构，原作者镜头、台词、音乐需取得相应权利。")
    fields = {
        "title": ("演练 · " if sample else "") + f"{product['name']} · {variant['title']}", "client": campaign.get("client", ""),
        "product": product["name"], "sku": product["sku"],
        "need": ("模拟案例，资料与市场数据用于练习。\n" if sample else "") + f"{campaign['goal']}\n目标版位：{profile['label']}\n需求证据状态：{need['label']}\n{variant['title']}",
        "audience": campaign["audience"], "platform": profile["label"],
        "language": f"{language} / {variant['locale']}", "duration": variant["duration"], "ratio": profile["ratio"],
        "selling_points": "\n".join(f["statement"] for f in facts),
        "must_keep": "\n".join(f["statement"] for f in identity),
        "scene": variant["scene"], "links": public_links(sources), "research": "\n".join(research_lines),
        "script": "\n".join(script_lines), "creative": creative,
    }
    for field, limit in FIELD_LIMITS.items():
        fields[field] = text(fields[field], f"网站字段（{FIELD_LABELS[field]}）", limit,
                             required=field in ("title", "product", "sku", "need", "script"))
    return fields


def handoff_text(result, sample):
    fields = result["handoff"]
    profile = PROFILES[result["channel"]]
    direct_language = LANGUAGES.get(result["locale"].split("-")[0])
    lines = ["小红书跨境电商助理｜策划交接", "模拟数据练习" if sample else "当前案例（需由操作者核对）",
             f"版本：{result['id']} | {result['status_label']}",
             f"创意记录 ID：{result.get('creative_id', '')}",
             f"策划入口：{STUDIO_PLANNING}", f"工作台：{STUDIO_HOME}",
             f"v4 网站集成版本可导入 {result['id']}_studio-handoff.json 创建草稿。以下字段也可直接复制到既有网站策划表单。另行上传选定商品图，确认脚本后由制作人接手。", ""]
    for key in FIELD_LABELS:
        value = fields[key]
        lines.extend((f"【{FIELD_LABELS[key]}】", str(value) if value else "（可不填）", ""))
    creative_name = CREATIVE_TYPES[fields["creative"]["type"]][0]
    lines.extend((f"【脚本类型】{creative_name}", *[f"{k}：{v}" for k, v in fields["creative"]["fields"].items()],
                  "", "【商品素材（需在网站上传）】"))
    lines.extend(f"{a['id']}｜{a['role']}｜{a.get('handoff_file', a['file'])}｜{a['description']}" for a in result["assets"])
    lines.append("materials/ 路径相对本交接文本所在目录。图片仅复制本次已记录使用权且被选中的生成素材。")
    lines.extend(("", "【直接创作】"))
    if profile["platform"] and direct_language:
        lines.extend((f"投放平台下拉：{profile['platform']}；语言下拉：{direct_language}；{fields['duration']} 秒；{fields['ratio']}。",
                      f"基于现有批量商品导入入口可导入 {result['id']}_商品导入.csv。",
                      f"自定义工作流入口：{STUDIO_WORKFLOW}。可导入同目录的 video-studio-workflow.json；导入会保存当前工作流。"))
    else:
        lines.append("建议经策划协作交接，当前直接创作的固定下拉选项无法精确表示该版位或语言。")
    lines.extend(("默认先选 768P 生产档位并预览，需要时选择账号支持的更高档位；发布规格以实际成片核对。",
                  "先确认素材、分镜与生成费用，再由有权限的制作人发起生成。", "",
                  "【逐镜头事实与素材核对】"))
    for shot in result["shots"]:
        lines.append(f"{shot['start']}–{shot['end']} 秒｜事实 {', '.join(shot['fact_ids'])}｜素材 {', '.join(shot['asset_ids'])}")
    lines.extend(("", "成片逐项对照已确认事实、商品主图和当前发布规则；旁白、字幕与画面需人工确认。"))
    return "\n".join(lines) + "\n"

