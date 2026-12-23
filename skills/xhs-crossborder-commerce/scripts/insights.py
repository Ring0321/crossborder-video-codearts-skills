"""Offline keyword library and cross-market demand matching.

The keyword-intent rules adapt classify() from the MIT-licensed
https://github.com/dstmg/xiaohongshu-keyword-skill/blob/main/scripts/build_ecommerce_workbook.py
source blob d44d24ecd528766b7dd28e9d82709afc3ef6d50c.

MIT License

Copyright (c) 2026 Yao
Copyright (c) 2026 dstmg (modifications)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import csv
import hashlib
import json
import math
import re
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path

from common import InputError, array, choice, identifier, iso_date, obj, require, text


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_REPOSITORY = "Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q"
MODEL_URL = "https://huggingface.co/" + MODEL_REPOSITORY
RULE_SOURCE = {
    "repository": "https://github.com/dstmg/xiaohongshu-keyword-skill",
    "source": "https://github.com/dstmg/xiaohongshu-keyword-skill/blob/main/scripts/build_ecommerce_workbook.py",
    "blob_sha": "d44d24ecd528766b7dd28e9d82709afc3ef6d50c",
    "license": "MIT",
    "copyright": "Copyright (c) 2026 Yao; Copyright (c) 2026 dstmg (modifications)",
}
RED_KINDS = ("red_note", "red_search", "red_analytics")
MARKET_KINDS = ("market_search", "market_review", "market_analytics", "customer_feedback")
PERMISSIONS = ("public_reference", "owned", "authorized", "user_provided", "unknown")
CONCEPT_ENGINE = "explicit_concepts"
INTENT_BASIS = "词面启发式；分值用于人工优先级参考。搜索量、购买概率和市场热度须有独立观测数据"


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def stable_id(prefix, payload):
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return prefix + hashlib.sha256(encoded).hexdigest()[:20]


def _envelope(data):
    data = obj(data, "输入")
    require(type(data.get("version")) is int and data["version"] == 1, "version 必须为整数 1")
    require(isinstance(data.get("demo"), bool), "demo 必须为布尔值")
    return data["demo"]


def _market(value, label):
    value = text(value, label, 6)
    require(value == "GLOBAL" or re.fullmatch(r"[A-Z]{2}", value), f"{label} 请用两位市场代码或 GLOBAL")
    return value


def _source_fields(row, demo):
    rid = identifier(row.get("id"), "记录 ID")
    observed = iso_date(row.get("observed_on"), f"{rid}.observed_on")
    require(observed <= date.today(), f"{rid}.observed_on 晚于当前日期")
    locator = text(row.get("locator"), f"{rid}.locator", 1000)
    require(demo or not locator.lower().startswith("demo:"), f"真实案例不能把模拟来源 {rid} 作为证据")
    locale = text(row.get("locale"), f"{rid}.locale", 40)
    require(re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})+", locale), f"{rid}.locale 如 zh-CN、en-US")
    return {
        "id": rid,
        "market": _market(row.get("market"), f"{rid}.market"),
        "locale": locale,
        "platform": text(row.get("platform"), f"{rid}.platform", 100),
        "observed_on": observed.isoformat(),
        "locator": locator,
        "permission": choice(row.get("permission"), PERMISSIONS, f"{rid}.permission"),
    }


def classify_keyword(term):
    """Adapted MIT rules from dstmg. Priorities are ordinal heuristics only."""
    rules = [
        (r"招聘|面试|工资", "非零售需求", 1, 1, "排除招聘等非商品运营需求"),
        (r"代理|加盟|经销", "渠道合作", 8, 3, "人工核实合作条件"),
        (r"上涨原因|涨价原因|行情", "行情信息", 4, 7, "核实行情来源与日期"),
        (r"在哪里买|哪里买|购买|下单|旗舰店|正品店", "购买渠道", 10, 6, "核实购买渠道、商品规格及履约条件"),
        (r"批发|供货|供应商|起订", "批量采购", 9, 6, "核实起订量、供货、包装与运费"),
        (r"退货|退款|售后|保修", "售后问题", 3, 8, "明确售后范围、条件及办理方式"),
        (r"坏了|故障|失败|怎么办|不能|不起|不出", "使用问题", 4, 9, "结合商品资料或实测整理排查步骤"),
        (r"区别|对比|测评|哪个牌子|哪种好|哪个好|怎么选", "选购比较", 7, 9, "比较可核实的参数、用途及适用限制"),
        (r"多少钱|价格|到手价|优惠", "价格优惠", 8, 6, "标明规格、价格日期及优惠条件"),
        (r"尺寸|规格|型号|材质|成分|参数|含量|保质|储存", "商品信息", 6, 8, "检查详情页是否回答规格、参数或保存问题"),
        (r"教程|做法|配方|怎么用|怎么做|安装|搭配|清洗", "使用方法", 4, 9, "提供经过核实的使用步骤与注意事项"),
        (r"\b(price|cost|discount|coupon)\b|価格|値段|割引", "价格优惠", 8, 6, "核实当地币种、售价和优惠条件"),
        (r"\b(how to|instructions|clean|install)\b|使い方|手入れ|取り付け", "使用方法", 4, 9, "核实使用方法和当地语言说明"),
        (r"\b(size|dimensions|material|specifications)\b|サイズ|寸法|素材", "商品信息", 6, 8, "核对已确认规格和实际材质"),
        (r"\b(compare|versus|best|review)\b|比較|選び方", "选购比较", 7, 9, "比较有来源的参数和适用场景"),
        (r"\b(refund|return|warranty)\b|返品|保証", "售后问题", 3, 8, "核实当地售后条件"),
    ]
    rule = next((r for r in rules if re.search(r[0], normalized(term))),
                (None, "待人工判断", 4, 4, "结合类目和商品资料确认用途"))
    return {"intent": rule[1], "purchase_priority": rule[2], "content_priority": rule[3],
            "suggested_action": rule[4], "intent_basis": INTENT_BASIS}


def _keyword_record(raw, demo, base_dir=None):
    raw = obj(raw, "keywords[]")
    record = _source_fields(raw, demo)
    rid = record["id"]
    root = text(raw.get("root"), f"{rid}.root", 120)
    term = text(raw.get("term"), f"{rid}.term", 120)
    level = raw.get("level")
    rank = raw.get("rank")
    require(type(level) is int and level >= 1, f"{rid}.level 必须为正整数")
    require(rank is None or type(rank) is int and rank >= 1, f"{rid}.rank 只能提供已见正整数名次或省略")
    parent = raw.get("parent") or (root if level == 1 else "")
    parent = text(parent, f"{rid}.parent", 120)
    if level == 1:
        require(normalized(parent) == normalized(root), f"{rid} 的第一级 parent 应为词根")
    evidence_raw = obj(raw.get("evidence", {}), f"{rid}.evidence")
    screenshot = text(evidence_raw.get("screenshot", ""), f"{rid}.evidence.screenshot", 1000, required=False)
    evidence = {"note": text(evidence_raw.get("note", ""), f"{rid}.evidence.note", 500, required=False),
                "screenshot": screenshot}
    if screenshot:
        evidence["screenshot_status"] = "记录路径，尚未核验本地文件"
        if base_dir is not None and "://" not in screenshot:
            candidate = Path(screenshot).expanduser()
            candidate = candidate if candidate.is_absolute() else Path(base_dir) / candidate
            try:
                if candidate.is_file():
                    digest = hashlib.sha256()
                    with candidate.open("rb") as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(chunk)
                    evidence.update(screenshot_status="本地文件已计算 SHA-256", screenshot_sha256=digest.hexdigest())
                else:
                    evidence["screenshot_status"] = "待核验：本地文件未找到"
            except OSError:
                evidence["screenshot_status"] = "待核验：本地文件无法读取"
    record.update(root=root, parent=parent, term=term, level=level, rank=rank, evidence=evidence)
    return record


def _keyword_identity(record):
    return {**{k: v for k, v in record.items() if k != "evidence"},
            "evidence": {k: record["evidence"].get(k, "") for k in ("note", "screenshot")}}


def _read_keyword_records(data, previous, base_dir, demo):
    records = {}
    if previous is not None:
        previous_demo = _envelope(previous)
        require(previous_demo == demo, "真实关键词库与模拟关键词库不能混合")
        for row in array(previous.get("source_records"), "历史库 source_records"):
            record = _keyword_record(row, demo)
            require(record["id"] not in records, "历史关键词库含重复记录 ID")
            # Preserve locally verified screenshot metadata from the prior capture.
            saved = row.get("evidence", {})
            saved_hash = saved.get("screenshot_sha256")
            if record["evidence"]["screenshot"]:
                if isinstance(saved_hash, str) and re.fullmatch(r"[0-9a-f]{64}", saved_hash):
                    record["evidence"].update(screenshot_status="本地文件已计算 SHA-256", screenshot_sha256=saved_hash)
                elif saved.get("screenshot_status") in ("待核验：本地文件未找到", "待核验：本地文件无法读取"):
                    record["evidence"]["screenshot_status"] = saved["screenshot_status"]
            records[record["id"]] = record
    for row in array(data.get("keywords", []), "keywords"):
        incoming = _keyword_record(row, demo, base_dir)
        rid = incoming["id"]
        existing = records.get(rid)
        if existing is None:
            records[rid] = incoming
            continue
        require(_keyword_identity(existing) == _keyword_identity(incoming), f"关键词记录 {rid} 已存在但内容不同；新增观察请使用新 ID")
        old_hash = existing["evidence"].get("screenshot_sha256")
        new_hash = incoming["evidence"].get("screenshot_sha256")
        require(not (old_hash and new_hash and old_hash != new_hash), f"关键词记录 {rid} 对应的证据文件已变化；新增观察请使用新 ID")
        if new_hash:
            records[rid] = incoming
    return records


def _scope(row):
    return (row["market"], normalized(row["locale"]), normalized(row["platform"]), normalized(row["root"]))


def _resolve_paths(records):
    paths, scoped = {}, defaultdict(list)
    for row in sorted(records.values(), key=lambda item: (item["level"], item["id"])):
        scope, rid, level = _scope(row), row["id"], row["level"]
        if level == 1:
            path = [row["root"], row["term"]]
        else:
            possible = scoped[(scope, level - 1)]
            parent = row["parent"]
            if parent in records:
                possible = [candidate for candidate in possible if candidate["id"] == parent]
            else:
                possible = [candidate for candidate in possible if normalized(candidate["term"]) == normalized(parent)]
            require(possible, f"关键词 {rid} 的 parent 不存在于同市场同词根上一层")
            distinct_paths = {tuple(normalized(value) for value in paths[candidate["id"]]) for candidate in possible}
            require(len(distinct_paths) == 1, f"关键词 {rid} 的 parent 路径不唯一，请引用父记录 ID")
            path = paths[possible[0]["id"]] + [row["term"]]
        # Parents come from the previous level, so repeated observed terms can
        # be retained without introducing a cycle in the record structure.
        paths[rid] = path
        scoped[(scope, level)].append(row)
    return paths


def build_keywords(data, previous=None, base_dir=None):
    """Replay or append source captures and aggregate by market, root and path."""
    demo = _envelope(data)
    records = _read_keyword_records(data, previous, base_dir, demo)
    paths = _resolve_paths(records)
    grouped = defaultdict(list)
    for rid, row in sorted(records.items()):
        key = (_scope(row), tuple(normalized(value) for value in paths[rid]))
        grouped[key].append(row)
    entries = []
    for key, group in sorted(grouped.items()):
        first = group[0]
        occurrences = {}
        for row in group:
            evidence_key = (row["observed_on"], normalized(row["locator"]), row["rank"])
            item = occurrences.setdefault(evidence_key, {"observed_on": row["observed_on"], "locator": row["locator"],
                                                        "rank": row["rank"], "source_ids": [], "eligible_source_ids": []})
            item["source_ids"].append(row["id"])
            if row["permission"] != "unknown":
                item["eligible_source_ids"].append(row["id"])
        eligible = [row for row in group if row["permission"] != "unknown"]
        path = paths[first["id"]]
        dates = sorted({row["observed_on"] for row in group})
        entries.append({"id": stable_id("KW-", key), "market": first["market"], "locale": first["locale"],
                        "platform": first["platform"], "root": path[0], "parent": path[-2], "term": path[-1],
                        "level": first["level"], "path": path, **classify_keyword(path[-1]),
                        "source_ids": [r["id"] for r in group], "eligible_source_ids": [r["id"] for r in eligible],
                        "independent_locator_count": len({normalized(r["locator"]) for r in eligible}),
                        "first_observed_on": dates[0], "last_observed_on": dates[-1], "observed_dates": dates,
                        "evidence_occurrences": sorted(occurrences.values(), key=lambda item: (item["observed_on"], normalized(item["locator"]), item["rank"] or 0))})
    market_codes = sorted({entry["market"] for entry in entries})
    markets = [{"market": market, "distinct_paths": sum(e["market"] == market for e in entries),
                "source_records": sum(r["market"] == market for r in records.values())} for market in market_codes]
    return {"version": 1, "demo": demo, "rule_source": dict(RULE_SOURCE), "markets": markets,
            "entries": entries, "source_records": [records[rid] for rid in sorted(records)]}


def _observation(raw, demo):
    raw = obj(raw, "observations[]")
    source = _source_fields(raw, demo)
    rid = source["id"]
    concept = raw.get("concept", raw.get("canonical_concept", raw.get("topic", "")))
    terms = [text(term, f"{rid}.search_terms", 120) for term in array(raw.get("search_terms", []), f"{rid}.search_terms")]
    source.update(kind=choice(raw.get("kind"), RED_KINDS + MARKET_KINDS, f"{rid}.kind"),
                  text=text(raw.get("text"), f"{rid}.text", 800),
                  period=text(raw.get("period", ""), f"{rid}.period", 120, required=False),
                  concept=text(concept, f"{rid}.concept", 160, required=False), search_terms=terms)
    return source


def _observations(data, demo):
    sources = {}
    for raw in array(data.get("observations", []), "observations"):
        source = _observation(raw, demo)
        rid = source["id"]
        require(rid not in sources or sources[rid] == source, f"观测记录 {rid} ID 相同、内容不同")
        sources[rid] = source
    return sources


def _target_markets(data, sources):
    if "target_markets" in data:
        markets = [_market(value, "target_markets") for value in array(data["target_markets"], "target_markets")]
        require(len(set(markets)) == len(markets), "target_markets 重复")
        require(not any(m in ("CN", "GLOBAL") for m in markets), "跨市场匹配的目标应为具体海外市场")
        return markets
    return sorted({s["market"] for s in sources.values() if s["market"] not in ("CN", "GLOBAL")})


def _relations(data, sources, anchor_ids, target_markets):
    records = []
    for raw in array(data.get("relations", []), "relations"):
        raw = obj(raw, "relations[]")
        anchor = identifier(raw.get("anchor_id"), "anchor_id")
        rid = identifier(raw.get("source_id"), "source_id")
        require(anchor in anchor_ids, f"关系锚点 {anchor} 不是可用的中国小红书观测")
        require(rid in sources, f"关系来源 {rid} 不存在")
        source = sources[rid]
        require(source["market"] in target_markets and source["kind"] in MARKET_KINDS and source["permission"] != "unknown",
                f"关系来源 {rid} 不属于目标市场可用的独立证据")
        stance = choice(raw.get("stance"), ("support", "oppose", "unclear"), "stance")
        require(isinstance(raw.get("confirmed"), bool), "relations.confirmed 必须为布尔值")
        record = {"anchor_id": anchor, "source_id": rid, "stance": stance, "confirmed": raw["confirmed"],
                  "note": text(raw.get("note", ""), "relations.note", 400, required=False)}
        if record not in records:
            records.append(record)
    return sorted(records, key=lambda r: (r["anchor_id"], r["source_id"], r["stance"], r["confirmed"], r["note"]))


def _matching_engine(records, model_cache, engine):
    choice(engine, ("auto", "embedding", "concepts"), "engine")
    reason = ""
    if engine != "concepts":
        try:
            require(model_cache is not None and Path(model_cache).is_dir(), "未提供已准备的本地 FastEmbed 模型缓存")
            from fastembed import TextEmbedding
            import numpy as np
            model = TextEmbedding(MODEL_NAME, cache_dir=str(model_cache), threads=4, cuda=False, local_files_only=True)
            vectors = np.asarray(list(model.embed([r["text"] for r in records], batch_size=32)), dtype=float)
            require(vectors.ndim == 2 and len(vectors) == len(records) and vectors.shape[1] == 384, "本地模型返回向量维度异常")
            norms = np.linalg.norm(vectors, axis=1)
            require(np.isfinite(vectors).all() and (norms > 0).all(), "本地模型返回无效向量")
            normalized_vectors = vectors / norms[:, None]
            embeddings = {record["id"]: vector for record, vector in zip(records, normalized_vectors)}
            return {"name": "fastembed", "requested": engine, "model": MODEL_NAME, "model_repository": MODEL_REPOSITORY,
                    "model_url": MODEL_URL, "model_license": "Apache-2.0", "dimensions": 384, "max_input_tokens": 128,
                    "local_only": True, "fallback_reason": None}, embeddings
        except Exception as error:
            reason = f"{type(error).__name__}: {str(error)[:400]}"
            if engine == "embedding":
                raise InputError(f"跨语种向量模式无法运行；请先准备本地模型缓存。{reason}") from error
    return {"name": CONCEPT_ENGINE, "requested": engine, "model": None, "dimensions": None,
            "local_only": True, "fallback_reason": reason or None,
            "basis": "仅比较用户填写的标准概念标签；标签缺失不进行推断"}, {}


def _similarity(anchors, target, engine, embeddings):
    if engine["name"] != "fastembed":
        matches = [anchor for anchor in anchors if anchor["concept"] and target["concept"] and
                   normalized(anchor["concept"]) == normalized(target["concept"])]
        return {"anchor_id": matches[0]["id"] if matches else None, "similarity": None, "concept_match": bool(matches)}
    target_vector = embeddings[target["id"]]
    best = max(((max(-1.0, min(1.0, float(embeddings[a["id"]] @ target_vector))), a["id"]) for a in anchors),
               key=lambda item: (item[0], item[1]))
    concept_match = any(a["concept"] and target["concept"] and normalized(a["concept"]) == normalized(target["concept"]) for a in anchors)
    return {"anchor_id": best[1], "similarity": round(best[0], 6), "concept_match": concept_match}


def _source_key(source):
    return (source["market"], normalized(source["platform"]), normalized(source["locator"]), normalized(source["text"]))


def _match_row(anchors, source, engine, embeddings, relations, threshold):
    eligible = source["permission"] != "unknown" and source["kind"] in MARKET_KINDS
    row = {"source_id": source["id"], "eligible": eligible, "candidate": False, "stance": "unclear",
           "relations": relations, "relation_conflict": False, "similarity": None, "concept_match": False,
           "anchor_id": None}
    if not eligible:
        row["reason"] = "来源许可或类型待核验"
        return row
    row.update(_similarity(anchors, source, engine, embeddings))
    geometric_candidate = (row["similarity"] is not None and row["similarity"] >= threshold) if engine["name"] == "fastembed" else row["concept_match"]
    confirmed = {r["stance"] for r in relations if r["confirmed"]}
    row["relation_conflict"] = "support" in confirmed and "oppose" in confirmed
    # If two confirmed readings disagree, preserve the confirmed counterevidence in the planner gate.
    if "oppose" in confirmed:
        row["stance"] = "oppose"
    elif "support" in confirmed:
        row["stance"] = "support"
    row["candidate"] = bool(geometric_candidate or relations)
    if row["relation_conflict"]:
        row["reason"] = "人工确认的支持与反向判断并存；策划保留反向证据待复核"
    elif row["stance"] != "unclear":
        row["reason"] = "有明确人工确认关系"
    elif geometric_candidate:
        row["reason"] = "文本语义候选，待人工判定" if engine["name"] == "fastembed" else "同一显式标签候选，待人工判定"
    elif relations:
        row["reason"] = "有待确认的人工关系记录"
    else:
        row["reason"] = "没有达到候选条件"
    return row


def _excerpt(value, max_units):
    raw = value.encode("utf-16-le")
    if len(raw) <= max_units * 2:
        return value
    return raw[:(max_units - 1) * 2].decode("utf-16-le", errors="ignore") + "…"


def match_demands(data, model_cache=None, engine="auto"):
    """Match Chinese seed observations to overseas candidate evidence locally.

    Similarity (or user-supplied concept labels) indicates topical relevance only.
    Confirmed user relations determine support or opposition.
    """
    demo = _envelope(data)
    sources = _observations(data, demo)
    markets = _target_markets(data, sources)
    anchors = sorted((r for r in sources.values() if r["market"] == "CN" and r["kind"] in RED_KINDS
                      and r["permission"] != "unknown"), key=lambda row: row["id"])
    require(anchors, "至少提供一条可用的中国小红书观测作为需求锚点")
    anchor_ids = {r["id"] for r in anchors}
    relation_records = _relations(data, sources, anchor_ids, markets)
    raw_threshold = data.get("similarity_threshold", 0.55)
    try:
        require(not isinstance(raw_threshold, bool), "similarity_threshold 必须为数值")
        threshold = float(raw_threshold)
    except (TypeError, ValueError) as error:
        raise InputError("similarity_threshold 必须为 0 到 1 的数值") from error
    require(math.isfinite(threshold) and 0 <= threshold <= 1, "similarity_threshold 必须为 0 到 1 的有限数值")
    targets = sorted((r for r in sources.values() if r["market"] in markets), key=lambda r: r["id"])
    engine_data, embeddings = _matching_engine(anchors + [r for r in targets if r["permission"] != "unknown" and r["kind"] in MARKET_KINDS],
                                               model_cache, engine)
    groups = defaultdict(list)
    for anchor in anchors:
        key = ("concept", normalized(anchor["concept"])) if anchor["concept"] else ("source_id", anchor["id"])
        groups[key].append(anchor)
    duplicate_ids = defaultdict(list)
    for source in sorted(sources.values(), key=lambda row: row["id"]):
        duplicate_ids[_source_key(source)].append(source["id"])

    need_rows, case_needs = [], []
    for key, group in sorted(groups.items()):
        lead = group[0]
        nid = stable_id("INS-", key)
        group_ids = {r["id"] for r in group}
        terms = sorted({term for anchor in group for term in anchor["search_terms"]}, key=normalized)
        by_market, evidence = [], []
        for market in markets:
            matches = []
            for source in (s for s in targets if s["market"] == market):
                linked = [r for r in relation_records if r["source_id"] == source["id"] and r["anchor_id"] in group_ids]
                row = _match_row(group, source, engine_data, embeddings, linked, threshold)
                row.update(duplicate_source_ids=duplicate_ids[_source_key(source)], locator=source["locator"],
                           observed_on=source["observed_on"], locale=source["locale"], text=source["text"])
                matches.append(row)
                if row["candidate"] and row["eligible"]:
                    evidence.append({"source_id": row["source_id"], "stance": row["stance"]})
            candidates = [r for r in matches if r["candidate"] and r["eligible"]]
            by_market.append({"market": market, "candidate_count": len(candidates),
                              "distinct_candidate_locator_count": len({normalized(r["locator"]) for r in candidates}),
                              "confirmed_support_ids": [r["source_id"] for r in candidates if r["stance"] == "support"],
                              "confirmed_oppose_ids": [r["source_id"] for r in candidates if r["stance"] == "oppose"],
                              "matches": matches})
        need = {"id": nid, "concept": lead["concept"] or None, "insight": _excerpt(lead["text"], 500),
                "anchor_ids": [r["id"] for r in group], "anchor_locator_count": len({normalized(r["locator"]) for r in group}),
                "search_terms": terms, "markets": by_market}
        need_rows.append(need)
        case_needs.append({"id": nid, "insight": need["insight"], "red_sources": need["anchor_ids"],
                           "search_terms": terms, "market_evidence": evidence})
    observations = []
    case_sources = []
    for rid in sorted(sources):
        source = sources[rid]
        observations.append({**source, "duplicate_source_ids": duplicate_ids[_source_key(source)]})
        case_sources.append({**{k: source[k] for k in ("id", "market", "platform", "observed_on", "locator", "permission", "kind", "period", "locale")},
                             "summary": source["text"]})
    return {"version": 1, "demo": demo, "engine": engine_data, "similarity_threshold": threshold if engine_data["name"] == "fastembed" else None,
            "target_markets": markets, "observations": observations, "needs": need_rows,
            "case_evidence": {"version": 1, "demo": demo, "sources": case_sources, "needs": case_needs}}


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _csv_safe(value):
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _write_csv(path, headings, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=headings)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _csv_safe(row.get(k)) for k in headings})


def _md(value):
    if value is None:
        return "—"
    if isinstance(value, list):
        value = "、".join(str(part) for part in value)
    return str(value).replace("|", "\\|").replace("\n", " ")


def write_keywords(output: Path, result):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    _write_json(output / "keyword-library.json", result)
    fields = ("id", "market", "locale", "platform", "root", "parent", "term", "path", "level", "intent", "purchase_priority",
              "content_priority", "intent_basis", "suggested_action", "source_ids", "eligible_source_ids", "independent_locator_count",
              "first_observed_on", "last_observed_on", "observed_dates", "evidence_occurrences")
    _write_csv(output / "关键词库.csv", fields, result["entries"])
    lines = ["# 小红书关键词与需求库", "", "数据类型：" + ("合成示例" if result["demo"] else "用户提供的本地记录"),
             "", "词面分类和建议优先级属于启发式规则。名次仅引用输入记录；缺失名次保留空值。",
             "", f"共 {len(result['entries'])} 条独立展开路径，{len(result['source_records'])} 条来源记录。",
             "", "| 市场 | 语言 | 展开路径 | 意图类别 | 独立位置 | 首次与最近观察 | 来源 ID | 建议行动 |",
             "|---|---|---|---|---:|---|---|---|"]
    for entry in result["entries"]:
        line = (entry["market"], entry["locale"], " → ".join(entry["path"]), entry["intent"],
                entry["independent_locator_count"], entry["first_observed_on"] + " / " + entry["last_observed_on"],
                entry["source_ids"], entry["suggested_action"])
        lines.append("| " + " | ".join(_md(v) for v in line) + " |")
    lines.extend(["", "## 来源明细", "", "| ID | 平台 | 市场 | 观察日期 | 原始位置 | 记录名次 | 使用权 | 截图与核验 |",
                  "|---|---|---|---|---|---|---|---|"])
    for row in result["source_records"]:
        evidence = row["evidence"]
        screenshot = " / ".join(value for value in (evidence["screenshot"], evidence.get("screenshot_status", "")) if value)
        values = (row["id"], row["platform"], row["market"], row["observed_on"], row["locator"], row["rank"], row["permission"], screenshot or None)
        lines.append("| " + " | ".join(_md(v) for v in values) + " |")
    lines.extend(["", "[分类规则开源来源](" + RULE_SOURCE["source"] + ")（MIT；已保留版权与许可声明）。", ""])
    (output / "关键词库.md").write_text("\n".join(lines), encoding="utf-8")


def write_matches(output: Path, result):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    _write_json(output / "demand-matches.json", result)
    _write_json(output / "case-evidence.json", result["case_evidence"])
    rows = [{"need_id": n["id"], "concept": n["concept"], "market": m["market"], **r}
            for n in result["needs"] for m in n["markets"] for r in m["matches"]]
    _write_csv(output / "demand-matches.csv", ("need_id", "concept", "market", "source_id", "locale", "locator", "observed_on", "text",
                                                      "anchor_id", "eligible", "similarity", "concept_match", "candidate", "stance", "relation_conflict",
                                                      "duplicate_source_ids", "reason", "relations"), rows)
    engine = result["engine"]
    lines = ["# 跨语种需求匹配", "", "数据类型：" + ("合成示例" if result["demo"] else "用户提供的本地记录"), "",
             f"匹配模式：{engine['name']}。", "" if engine["model"] is None else f"模型：{engine['model']}（本地推理，最多 {engine['max_input_tokens']} 个输入 token）。",
             "相似度表示主题关联候选，关系方向依据人工确认，未知关系保留待核验。每个市场单独记录。", ""]
    if engine["fallback_reason"]:
        lines.extend(["向量模式未启用原因：" + engine["fallback_reason"], ""])
    for need in result["needs"]:
        lines.extend([f"## {need['id']} · {_md(need['concept'] or '独立需求')}", "", _md(need["insight"]), "",
                      "中国小红书来源：" + _md(need["anchor_ids"]), ""])
        for market in need["markets"]:
            lines.extend([f"### {market['market']} · {market['candidate_count']} 条候选，{market['distinct_candidate_locator_count']} 个不同来源位置", "",
                          "| 来源 | 语言 | 语义相似度 | 候选 | 观察方向 | 判断依据 |",
                          "|---|---|---:|---|---|---|"])
            for m in market["matches"]:
                values = (m["source_id"], m["locale"], m["similarity"], "是" if m["candidate"] else "否", m["stance"], m["reason"])
                lines.append("| " + " | ".join(_md(v) for v in values) + " |")
            if not market["matches"]:
                lines.append("| — | — | — | — | 待补 | 没有该市场观测 |")
            lines.append("")
    lines.extend(["## 原始来源记录", "", "| ID | 平台 | 市场/语言 | 观察日期 | 原始位置 | 使用权 | 原文摘录 |",
                  "|---|---|---|---|---|---|---|"])
    for row in result["observations"]:
        values = (row["id"], row["platform"], row["market"] + "/" + row["locale"], row["observed_on"], row["locator"], row["permission"], row["text"])
        lines.append("| " + " | ".join(_md(v) for v in values) + " |")
    lines.extend(["", "`case-evidence.json` 可以交给策划模块合并。策划时按单一目标市场重新核对，待核验候选不计作支持证据。", ""])
    (output / "跨语种需求匹配.md").write_text("\n".join(lines), encoding="utf-8")
