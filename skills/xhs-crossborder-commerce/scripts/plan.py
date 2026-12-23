"""Evidence-linked product planning, localization, and Video Studio handoffs."""

import hashlib
import json
import re
from copy import deepcopy
from datetime import date
from pathlib import Path

from common import (InputError, array, choice, decimal_text, identifier, indexed,
                    iso_date, number, obj, references, require, text)
from metrics import METRIC_FIELDS, UNIT_LABELS, unit_economics
from studio import DURATIONS, FIELD_LIMITS, PROFILES, creative_fields, default_timeline, handoff_fields


RED_KINDS = ("red_note", "red_search", "red_analytics")
MARKET_KINDS = ("market_search", "market_review", "market_analytics", "customer_feedback")
SOURCE_KINDS = RED_KINDS + MARKET_KINDS + ("product_record", "material_record", "policy")
PERMISSIONS = ("public_reference", "owned", "authorized", "user_provided", "unknown")
FACT_KINDS = ("appearance", "usage", "material", "dimension", "performance", "certification", "price", "logistics", "returns", "other")
SOURCE_OWNERSHIP = ("owned", "authorized", "user_provided")
IMAGE_EXTENSIONS = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}


def market_code(value, label):
    value = text(value, label, 6)
    require(value == "GLOBAL" or re.fullmatch(r"[A-Z]{2}", value), f"{label} 请用两位市场代码（如 US、CN）或 GLOBAL")
    return value


def merge_case_evidence(data, patch):
    """Accept the native case-evidence fragment, without replacing previous evidence."""
    result = deepcopy(obj(data, "case"))
    patch = obj(patch, "case-evidence")
    require(type(patch.get("version")) is int and patch["version"] == 1, "case-evidence.version 应为 1")
    require(isinstance(patch.get("demo"), bool) and patch["demo"] == result.get("demo"), "案例与证据片段的真实/模拟标记必须一致")
    for field in ("sources", "needs"):
        existing = indexed(result.get(field, []), f"case.{field}")
        for key, value in indexed(patch.get(field, []), f"case-evidence.{field}").items():
            if key in existing:
                require(existing[key] == value, f"证据 ID {key} 已存在且内容不同，请保留原始记录并重新编号")
            else:
                existing[key] = deepcopy(value)
        result[field] = list(existing.values())
    return result


def normalize_reference_brief(brief, sample):
    brief = obj(brief, "reference-brief")
    require(brief.get("kind") == "xhs-crossborder-reference-brief" and type(brief.get("version")) is int and brief["version"] == 1,
            "reference-brief 格式不正确")
    require(isinstance(brief.get("demo"), bool) and brief["demo"] == sample, "案例与参考分析的真实/模拟标记必须一致")
    profiles = []
    for raw in array(brief.get("profiles", []), "reference-brief.profiles"):
        profile = obj(raw, "reference-brief.profile")
        count = profile.get("observed_reference_count")
        require(type(count) is int and count > 0, "参考结构样本数必须是正整数")
        source_ids = [identifier(sid, "reference source ID") for sid in array(profile.get("source_ids"), "source_ids")]
        reference_ids = [identifier(rid, "reference ID") for rid in array(profile.get("reference_ids"), "reference_ids")]
        require(bool(source_ids) and len(set(reference_ids)) == len(reference_ids) == count, "参考结构样本及 ID 数量不一致")
        result = {"market": market_code(profile.get("market"), "参考市场"), "locale": text(profile.get("locale"), "参考语言", 40),
                  "source_ids": list(dict.fromkeys(source_ids)), "reference_ids": reference_ids, "observed_reference_count": count}
        for field in ("median_duration", "median_shot_count", "median_first_shot_seconds", "median_shot_seconds"):
            raw_value = profile.get(field)
            if raw_value is None:
                result[field] = None
            else:
                require(not isinstance(raw_value, bool), f"{field} 必须为数字")
                result[field] = decimal_text(number(str(raw_value), field))
        for field in ("opening_hook_candidate_count", "closing_cta_candidate_count"):
            value = profile.get(field, 0)
            require(type(value) is int and 0 <= value <= count, f"{field} 不得超出参考样本数")
            result[field] = value
        profiles.append(result)
    return {"kind": "xhs-crossborder-reference-brief", "version": 1, "demo": sample, "profiles": profiles}


def merge_reference_brief(data, brief):
    result = deepcopy(obj(data, "case"))
    result["reference_brief"] = normalize_reference_brief(brief, result.get("demo"))
    return result


def creative_identity(campaign, product, variant, facts, identity, sample):
    """Content-address an exact creative recipe; no local paths or output timestamps."""
    data = {"demo": sample, "sku": product["sku"], "product_name": product["name"], "market": campaign["market"],
            "direction": campaign["direction"], "audience": campaign["audience"], "variant_id": variant["id"],
            "need_id": variant["need_id"], "channel": variant["channel"], "locale": variant["locale"],
            "duration": variant["duration"], "ratio": variant["ratio"], "scene": variant["scene"], "cta": variant["cta"],
            "creative": variant["creative"], "shots": variant["shots"],
            "facts": [{"id": f["id"], "statement": f["statement"], "source_ids": f["source_ids"]} for f in facts],
            "identity": [{"id": f["id"], "statement": f["statement"]} for f in identity],
            "assets": [{"id": a["id"], "role": a["role"], "sha256": a["sha256"]} for a in variant["assets"]],
            "reference_patterns": variant["reference_patterns"]}
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def load_sources(items, sample):
    sources = indexed(items, "sources")
    for key, source in sources.items():
        source["kind"] = choice(source.get("kind"), SOURCE_KINDS, f"{key}.kind")
        source["permission"] = choice(source.get("permission"), PERMISSIONS, f"{key}.permission")
        source["platform"] = text(source.get("platform"), f"{key}.platform", 100)
        source["market"] = market_code(source.get("market"), f"{key}.market")
        observed = iso_date(source.get("observed_on"), f"{key}.observed_on")
        require(observed <= date.today(), f"{key}.observed_on 晚于当前日期")
        source["observed_on"] = observed.isoformat()
        source["locator"] = text(source.get("locator"), f"{key}.locator", 1000)
        require(sample or not source["locator"].lower().startswith("demo:"), f"真实案例不能把模拟来源 {key} 作为证据")
        source["summary"] = text(source.get("summary"), f"{key}.summary", 800)
        source["period"] = text(source.get("period", ""), f"{key}.period", 120, required=False)
    return sources


def image_dimensions(data):
    """Check the same basic header formats the production website accepts."""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"), "png"
    if data[:2] == b"\xff\xd8":
        index = 2
        while index + 8 < len(data):
            if data[index] != 255:
                index += 1
                continue
            marker = data[index + 1]
            if marker in (255, 216, 217):
                index += 1 if marker == 255 else 2
                continue
            length = int.from_bytes(data[index + 2:index + 4], "big")
            if length < 2 or index + 2 + length > len(data):
                break
            if marker in (192, 193, 194, 195, 197, 198, 199, 201, 202, 203, 205, 206, 207) and length >= 7:
                return int.from_bytes(data[index + 7:index + 9], "big"), int.from_bytes(data[index + 5:index + 7], "big"), "jpeg"
            index += 2 + length
    if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = data[12:16]
        if kind == b"VP8X":
            return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little"), "webp"
        if kind == b"VP8 ":
            return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF, "webp"
        if kind == b"VP8L" and data[20] == 47:
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1, "webp"
    raise InputError("图片头格式无法识别")


def load_product(raw, sources, parent):
    product = obj(raw, "product")
    product["sku"] = text(product.get("sku"), "product.sku", 100)
    product["name"] = text(product.get("name"), "product.name", 200)
    facts = indexed(product.get("facts", []), "product.facts")
    for key, fact in facts.items():
        fact["statement"] = text(fact.get("statement"), f"{key}.statement", 400)
        fact["kind"] = choice(fact.get("kind"), FACT_KINDS, f"{key}.kind")
        require(isinstance(fact.get("confirmed"), bool), f"{key}.confirmed 必须为布尔值")
        fact["source_ids"] = references(fact.get("source_ids", []), sources, f"{key}.source_ids")
        usable = [sid for sid in fact["source_ids"] if sources[sid]["kind"] == "product_record"
                  and sources[sid]["permission"] in SOURCE_OWNERSHIP]
        fact["supported"] = bool(fact["confirmed"] and usable)
        fact["product_evidence_ids"] = usable

    assets = indexed(product.get("assets", []), "product.assets")
    for key, asset in assets.items():
        asset["role"] = choice(asset.get("role"), ("main", "detail", "scene", "reference"), f"{key}.role")
        asset["rights"] = choice(asset.get("rights"), ("owned", "licensed", "reference_only", "unknown"), f"{key}.rights")
        asset["description"] = text(asset.get("description"), f"{key}.description", 400)
        asset["file"] = text(asset.get("file", ""), f"{key}.file", 1000, required=False)
        asset["source_ids"] = references(asset.get("source_ids", []), sources, f"{key}.source_ids")
        evidence = [sid for sid in asset["source_ids"] if sources[sid]["kind"] in ("material_record", "product_record")
                    and sources[sid]["permission"] in SOURCE_OWNERSHIP]
        reasons = []
        if asset["role"] == "reference" or asset["rights"] not in ("owned", "licensed") or not evidence:
            reasons.append("素材仅供参考或生成使用权缺少确认依据")
        size = 0
        if asset["file"]:
            candidate = Path(asset["file"]).expanduser()
            candidate = candidate if candidate.is_absolute() else parent / candidate
            try:
                if candidate.suffix.lower() not in IMAGE_EXTENSIONS or not candidate.is_file():
                    reasons.append("未找到可上传的 JPG / PNG / WebP 本地图片")
                else:
                    size = candidate.stat().st_size
                    if size == 0:
                        reasons.append("图片文件为空")
                    elif size > 8 * 1024 * 1024:
                        reasons.append("单张图片已超过网站本组图片 8 MiB 上限")
                    elif not reasons:
                        image = candidate.read_bytes()
                        width, height, kind = image_dimensions(image)
                        require(kind == IMAGE_EXTENSIONS[candidate.suffix.lower()], "图片实际格式与扩展名不一致")
                        require(384 <= width <= 4096 and 384 <= height <= 4096 and width * 5 >= height * 2 and width * 2 <= height * 5,
                                "图片需为 384–4096 像素且宽高比为 0.4–2.5")
                        asset.update({"dimensions": [width, height], "sha256": hashlib.sha256(image).hexdigest(),
                                      "_source_path": str(candidate.resolve())})
                        size = len(image)
            except InputError as error:
                reasons.append(str(error))
            except OSError:
                reasons.append("无法读取本地图片文件")
        else:
            reasons.append("尚未提供本地图片文件")
        asset["issues"] = reasons
        asset["file_bytes"] = size
        asset["usable"] = not reasons
    return product, facts, assets


def demand_statuses(items, sources, campaign):
    needs = indexed(items, "needs")
    for key, need in needs.items():
        need["insight"] = text(need.get("insight"), f"{key}.insight", 500)
        need["search_terms"] = [text(term, f"{key}.search_terms", 120) for term in array(need.get("search_terms", []), f"{key}.search_terms")]
        red_ids = references(need.get("red_sources", []), sources, f"{key}.red_sources")
        eligible_red = [sid for sid in red_ids if sources[sid]["kind"] in RED_KINDS
                        and sources[sid]["market"] == "CN" and sources[sid]["permission"] != "unknown"]
        supports, opposes, unclear, excluded = [], [], [], []
        used_ids = set()
        kinds = MARKET_KINDS + (RED_KINDS if campaign["direction"] == "import_to_xhs" else ())
        for evidence in array(need.get("market_evidence", []), f"{key}.market_evidence"):
            evidence = obj(evidence, "market_evidence")
            sid = references([evidence.get("source_id")], sources, f"{key}.market_evidence")[0]
            require(sid not in used_ids, f"{key} 的市场证据重复：{sid}")
            used_ids.add(sid)
            stance = choice(evidence.get("stance"), ("support", "oppose", "unclear"), f"{sid}.stance")
            source = sources[sid]
            if source["kind"] not in kinds or source["market"] != campaign["market"] or source["permission"] == "unknown":
                excluded.append(sid)
                continue
            {"support": supports, "oppose": opposes, "unclear": unclear}[stance].append(sid)

        families, locators = set(), set()
        for sid in supports:
            source = sources[sid]
            family = source["platform"].casefold()
            locator = source["locator"].casefold()
            if family not in families and locator not in locators:
                families.add(family)
                locators.add(locator)
        if opposes:
            status, label = "conflict", "存在目标市场反向证据，需缩小人群或验证假设"
        elif len(families) >= 2 and eligible_red:
            status, label = "supported", "小红书线索与目标市场多来源相互支持（仍需实际销售验证）"
        elif supports:
            status, label = "preliminary", "存在目标市场初步证据，需补足小红书或独立当地来源"
        else:
            status, label = "unverified", "目标市场需求待验证，仅适合探索性创意"
        need.update({"status": status, "label": label, "eligible_red": eligible_red,
                     "red_excluded": [sid for sid in red_ids if sid not in eligible_red],
                     "supports": supports, "opposes": opposes, "unclear": unclear, "excluded": excluded,
                     "independent_support_count": len(families)})
    return needs


def analyze_variant(raw, campaign, product, facts, assets, needs, sources, sample, reference_profiles=()):
    variant = dict(raw)
    vid = variant["id"]
    need_id = references([variant.get("need_id")], needs, f"{vid}.need_id")[0]
    need = needs[need_id]
    profile_id = choice(variant.get("channel"), tuple(PROFILES), f"{vid}.channel")
    profile = PROFILES[profile_id]
    require(profile_id != "tiktok_shop_us" or campaign["market"] == "US", "TikTok Shop US 版位用于美国市场")
    require((profile_id == "xiaohongshu_video_note") == (campaign["direction"] == "import_to_xhs"),
            "进口小红书模式请选小红书视频笔记；出海模式请选目标海外版位，中文笔记使用 note 字段")
    variant["locale"] = text(variant.get("locale"), f"{vid}.locale", 40)
    require(re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})+", variant["locale"]), "locale 请填写 en-US、zh-CN 等市场化语言代码")
    duration = variant.get("duration")
    require(type(duration) is int and duration in DURATIONS and duration >= profile["min_duration"],
            f"{vid}.duration 请选择网站支持且适合该版位的 5/6/8/10/12/15 秒档位")
    variant["title"] = text(variant.get("title"), f"{vid}.title", 80)
    variant["scene"] = text(variant.get("scene"), f"{vid}.scene", 800)
    variant["cta"] = text(variant.get("cta"), f"{vid}.cta", 200)
    variant["creative"] = creative_fields(variant.get("creative"))

    issues, shots, selected_facts, selected_assets = [], [], [], []
    cursor = number(0, "start")
    for index, shot in enumerate(array(variant.get("shots", []), f"{vid}.shots"), 1):
        shot = obj(shot, f"{vid}.shots[{index}]")
        start = number(shot.get("start"), f"镜头 {index} start")
        end = number(shot.get("end"), f"镜头 {index} end")
        require(start == cursor and start < end <= duration, f"镜头 {index} 时间需从 {cursor} 秒连续开始且结束在 {duration} 秒以内")
        cursor = end
        fids = references(shot.get("fact_ids", []), facts, f"镜头 {index} fact_ids")
        aids = references(shot.get("asset_ids", []), assets, f"镜头 {index} asset_ids")
        if not fids or not aids:
            issues.append(f"镜头 {index} 缺少商品事实或素材引用")
        for fid in fids:
            if not facts[fid]["supported"]:
                issues.append(f"镜头 {index} 的事实 {fid} 缺少已确认商品依据")
            if fid not in selected_facts:
                selected_facts.append(fid)
        for aid in aids:
            if not assets[aid]["usable"]:
                issues.append(f"镜头 {index} 的素材 {aid}：{'；'.join(assets[aid]['issues'])}")
            if aid not in selected_assets:
                selected_assets.append(aid)
        shots.append({"start": decimal_text(start), "end": decimal_text(end),
                      "visual": text(shot.get("visual"), f"镜头 {index} visual", 500),
                      "voice": text(shot.get("voice", ""), f"镜头 {index} voice", 240, required=False),
                      "overlay": text(shot.get("overlay", ""), f"镜头 {index} overlay", 200, required=False),
                      "fact_ids": fids, "asset_ids": aids})
    require(bool(shots) and cursor == duration, f"{vid} 分镜需完整覆盖 0–{duration} 秒")
    expected_timeline = default_timeline(duration)
    actual_timeline = [(number(shot["start"], "start"), number(shot["end"], "end")) for shot in shots]
    if actual_timeline != expected_timeline:
        schedule = "、".join(f"{start}–{end}" for start, end in expected_timeline)
        issues.append(f"当前网站默认策划交接镜头时间为 {schedule} 秒。请调整分镜，使实际生成提示词与交接脚本一致")
    identity = [f for f in facts.values() if f["kind"] == "appearance" and f["supported"]]
    if not identity:
        issues.append("缺少已确认的商品外观与结构事实")
    if sum(assets[aid]["role"] == "main" and assets[aid]["usable"] for aid in selected_assets) != 1:
        issues.append("所选生成素材需有且仅有一张已授权主图")
    if len(selected_assets) > 9 or sum(assets[aid]["file_bytes"] for aid in selected_assets) > 8 * 1024 * 1024:
        issues.append("所选商品图超过网站 9 张 / 8 MB 生成素材总限额")

    test = None
    if variant.get("test") is not None:
        test = obj(variant["test"], f"{vid}.test")
        test = {"id": identifier(test.get("id"), "test.id"),
                "variable": choice(test.get("variable"), ("hook", "cta"), "test.variable"),
                "primary_metric": choice(test.get("primary_metric"), tuple(METRIC_FIELDS), "test.primary_metric")}

    reference_patterns = [p for p in reference_profiles if p["market"] == campaign["market"] and p["locale"].casefold() == variant["locale"].casefold()]
    result = {**variant, "shots": shots, "need_id": need_id, "test": test, "ratio": profile["ratio"],
              "demand_status": need["status"], "demand_label": need["label"], "profile_guidance": profile["guidance"],
              "fact_ids": selected_facts, "assets": [assets[aid] for aid in selected_assets], "issues": issues,
              "reference_patterns": reference_patterns}
    source_ids = list(dict.fromkeys(need["eligible_red"] + need["supports"] + need["opposes"] + need["unclear"]))
    if not issues:
        try:
            available_facts = [facts[fid] for fid in selected_facts]
            result["handoff"] = handoff_fields(campaign, product, need, result,
                                                available_facts, identity,
                                                [sources[sid] for sid in source_ids], sample)
            result["creative_id"] = creative_identity(campaign, product, result, available_facts, identity, sample)
            brief = result["handoff"]
            brief["need"] = text(brief["need"] + f"\n创意记录 ID：{result['creative_id']}；版本：{vid}", "客户需求与交付目标", FIELD_LIMITS["need"])
            if reference_patterns:
                lines = []
                for ref in reference_patterns:
                    ids = ",".join(ref["reference_ids"][:5])
                    lines.append(f"参考结构 {ids}（{ref['observed_reference_count']} 条），镜头数中位 {ref['median_shot_count']}，开场时长中位 {ref['median_first_shot_seconds']} 秒。")
                addition = "\n" + "\n".join(lines) + "\n仅参考可见结构，使用原创商品素材及已确认事实。"
                try:
                    brief["research"] = text(brief["research"] + addition, "参考片观察", FIELD_LIMITS["research"], required=False)
                except InputError:
                    result["reference_in_brief"] = False
                else:
                    result["reference_in_brief"] = True
        except InputError as error:
            issues.append(str(error))
            result.pop("handoff", None)
            result.pop("creative_id", None)
    if issues:
        result.update(status="blocked", status_label="需补充事实、素材或策划字段")
    elif need["status"] == "supported":
        result.update(status="pending_review", status_label="证据与表单完整，等待人工核对及样片")
    else:
        result.update(status="exploratory", status_label="探索样片方案，需继续验证需求")
    return result


def test_designs(variants):
    groups = {}
    for variant in variants:
        if variant.get("test") and variant["status"] != "blocked":
            groups.setdefault(variant["test"]["id"], []).append(variant)
    results = []
    for test_id, entries in groups.items():
        base = entries[0]
        variable = base["test"]["variable"]
        stable_fields = ("channel", "locale", "duration", "need_id", "scene", "creative", "ratio", "test")
        stable = all(all(v[key] == base[key] for key in stable_fields) for v in entries[1:])
        if variable == "hook":
            stable = stable and all(v["cta"] == base["cta"] and v["shots"][1:] == base["shots"][1:]
                                    and v["shots"][0]["end"] == base["shots"][0]["end"] for v in entries[1:])
            changes = {str(v["shots"][0]) for v in entries}
        else:
            stable = stable and all(v["shots"][:-1] == base["shots"][:-1]
                                    and v["shots"][-1]["start"] == base["shots"][-1]["start"] for v in entries[1:])
            changes = {v["cta"] for v in entries}
        controlled = len(entries) >= 2 and stable and len(changes) == len(entries)
        results.append({"test_id": test_id, "variable": variable, "primary_metric": base["test"]["primary_metric"],
                        "variant_ids": [v["id"] for v in entries],
                        "status": "脚本单变量结构已核对，实际投放保持同组条件" if controlled else "待调整版本与单变量设置"})
    return results


def note_draft(raw, facts, sources):
    if raw is None:
        return None
    note = obj(raw, "note")
    title = text(note.get("title"), "note.title", 100)
    relationship = choice(note.get("relationship"), ("own_product", "paid_cooperation", "none", "unknown"), "note.relationship")
    require(isinstance(note.get("ai_assisted"), bool), "note.ai_assisted 必须为布尔值")
    problems, paragraphs = [], []
    for index, raw_paragraph in enumerate(array(note.get("paragraphs"), "note.paragraphs"), 1):
        paragraph = obj(raw_paragraph, "note.paragraphs")
        fids = references(paragraph.get("fact_ids", []), facts, f"note 段落 {index} fact_ids")
        sids = references(paragraph.get("source_ids", []), sources, f"note 段落 {index} source_ids")
        if any(not facts[fid]["supported"] for fid in fids) or any(sources[sid]["permission"] == "unknown" for sid in sids):
            problems.append(f"段落 {index} 存在待确认依据")
        paragraphs.append({"text": text(paragraph.get("text"), f"note 段落 {index}", 1000), "fact_ids": fids, "source_ids": sids})
    require(bool(paragraphs), "小红书笔记至少需要一段正文")
    tags = [text(tag, "note.tags", 40) for tag in array(note.get("tags", []), "note.tags")]
    if relationship == "unknown":
        problems.append("商业关系待确认")
    return {"title": title, "paragraphs": paragraphs, "tags": tags, "relationship": relationship,
            "ai_assisted": note["ai_assisted"], "issues": problems}


def next_actions(campaign, needs, variants, economics):
    actions = []
    for need in needs:
        if need["status"] == "supported":
            actions.append(f"{need['id']}：以核对后的样片测试真实当地用户反馈，保留日期、版位和观察指标。")
        else:
            terms = "、".join(need["search_terms"]) or "先翻译实际品类词、问题词和场景词"
            actions.append(f"{need['id']}：在 {campaign['market']} 取得当地搜索、同类商品评论或授权运营数据。检索候选词 {terms}；保留反向及无结果记录。")
    for variant in variants:
        if variant["status"] == "blocked":
            actions.append(f"{variant['id']}：补确认商品资料与许可、修正分镜或删去不成立的卖点，重新检查后再交接。")
    if economics.get("currency") and economics["missing"]:
        actions.append("成本：向供应商、物流、平台或商家补充 " + "、".join(UNIT_LABELS[k] for k in economics["missing"]) + " 的每单同币种数据。")
    if "contribution_before_ads" in economics and economics["break_even_cpa"] is None:
        actions.append("成本：广告前单品贡献为负，先核对售价与变动成本情景，再考虑付费创意测试。")
    if any(v["status"] != "blocked" for v in variants):
        actions.append("视频：上传已核对的商品主图和细节图，预览对应分镜，确认素材权限、真实卖点和实际生成费用。")
    return actions


def prepare(data, parent):
    data = obj(data, "case")
    require(type(data.get("version")) is int and data["version"] == 1, "案例格式 version 必须为 1")
    require(isinstance(data.get("demo"), bool), "demo 必须为布尔值（演示案例 true，真实案例 false）")
    campaign = obj(data.get("campaign"), "campaign")
    campaign["direction"] = choice(campaign.get("direction"), ("export", "import_to_xhs"), "campaign.direction")
    campaign["market"] = market_code(campaign.get("market"), "campaign.market")
    require(campaign["market"] != "GLOBAL", "请先明确一个目标国家或地区")
    require((campaign["market"] == "CN") == (campaign["direction"] == "import_to_xhs"), "进口小红书模式的市场为 CN，出海模式请填目标海外市场")
    for field, limit in (("title", 120), ("audience", 400), ("goal", 1000)):
        campaign[field] = text(campaign.get(field), f"campaign.{field}", limit)
    campaign["client"] = text(campaign.get("client", ""), "campaign.client", 120, required=False)
    sources = load_sources(data.get("sources", []), data["demo"])
    product, facts, assets = load_product(data.get("product"), sources, parent)
    needs = demand_statuses(data.get("needs", []), sources, campaign)
    reference_brief = normalize_reference_brief(data["reference_brief"], data["demo"]) if data.get("reference_brief") is not None else None
    reference_profiles = reference_brief["profiles"] if reference_brief else []
    variants = []
    for raw in indexed(data.get("variants", []), "variants").values():
        try:
            variants.append(analyze_variant(raw, campaign, product, facts, assets, needs, sources, data["demo"], reference_profiles))
        except InputError as error:
            variants.append({"id": raw["id"], "title": str(raw.get("title", "")), "channel": raw.get("channel"),
                             "status": "blocked", "status_label": "策划字段待调整", "issues": [str(error)]})
    economics = unit_economics(data.get("unit_economics"))
    return {"version": 1, "skill_version": "4.0", "demo": data["demo"], "campaign": campaign,
            "product": {"sku": product["sku"], "name": product["name"], "facts": list(facts.values()), "assets": list(assets.values())},
            "sources": list(sources.values()), "needs": list(needs.values()), "variants": variants, "reference_brief": reference_brief,
            "test_designs": test_designs(variants), "unit_economics": economics,
            "next_actions": next_actions(campaign, list(needs.values()), variants, economics),
            "note": note_draft(data.get("note"), facts, sources)}

