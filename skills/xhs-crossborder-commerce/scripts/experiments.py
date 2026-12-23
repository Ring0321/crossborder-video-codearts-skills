"""Creative lineage, feedback library and pre-specified experiment analysis."""

import hashlib
import json
import math
import re
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal

from common import InputError, array, choice, identifier, number, obj, require, rounded, text
from metrics import GROUP_FIELDS, METRIC_FIELDS
from reports import table, write_json, write_text


PROPORTIONS = {
    "ctr_pct": ("clicks", "impressions"),
    "hold_3s_pct": ("views_3s", "video_starts"),
    "completion_pct": ("completions", "video_starts"),
    "click_cvr_pct": ("click_orders", "clicks"),
}


def digest(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def designs(data, demo):
    if data is None:
        return {}
    data = obj(data, "实验设计")
    require(type(data.get("version")) is int and data["version"] == 1 and data.get("demo") is demo,
            "实验设计 version/demo 与策划案例不一致")
    result = {}
    for entry in array(data.get("tests", []), "tests"):
        entry = obj(entry, "test")
        key = identifier(entry.get("test_id"), "test_id")
        require(key not in result, f"实验设计 ID 重复：{key}")
        kind = choice(entry.get("design"), ("randomized", "observational"), f"{key}.design")
        metric = choice(entry.get("metric"), tuple(METRIC_FIELDS), f"{key}.metric")
        normalized = {"test_id": key, "design": kind, "metric": metric}
        if kind == "randomized":
            for flag in ("randomization_confirmed", "independent_units_confirmed"):
                require(isinstance(entry.get(flag), bool), f"{key}.{flag} 必须为布尔值")
                normalized[flag] = entry[flag]
            for field in ("alpha", "power", "baseline_rate", "target_rate"):
                value = number(entry.get(field), f"{key}.{field}")
                require(0 < value < 1, f"{key}.{field} 须介于 0 和 1 之间")
                normalized[field] = str(value)
            require(Decimal(normalized["baseline_rate"]) != Decimal(normalized["target_rate"]), "基线与最小期望差异不能相同")
        result[key] = normalized
    return result


def review_records(review_summary, demo, sku, variants):
    if review_summary is None:
        return []
    summary = obj(review_summary, "review summary")
    require(type(summary.get("version")) is int and summary["version"] == 1 and summary.get("demo") is demo, "核验报告与案例的真实/模拟标记不一致")
    rows = []
    seen = set()
    for review in array(summary.get("reviews", []), "reviews"):
        review = obj(review, "review")
        rid = identifier(review.get("id"), "review.id")
        require(rid not in seen, f"核验报告 ID 重复：{rid}")
        seen.add(rid)
        vid = identifier(review.get("variant_id"), "review.variant_id")
        require(vid in variants and review.get("sku") == sku, f"核验记录 {rid} 不属于本商品或可交接方案")
        if review.get("creative_id") is not None:
            require(review["creative_id"] == variants[vid]["creative_id"], f"核验记录 {rid} 创意版本不匹配")
        output = text(review.get("output_sha256"), "output_sha256", 64).lower()
        require(re.fullmatch(r"[0-9a-f]{64}", output), f"核验记录 {rid} 缺合法成片 SHA-256")
        status = choice(review.get("status"), ("blocked", "human_review"), "review.status")
        rows.append({"id": rid, "variant_id": vid, "output_sha256": output, "status": status})
    return rows


def feedback_record(plan, variant, row, reviews):
    context = {field: row[field] for field in GROUP_FIELDS}
    output_hash = row.get("output_sha256")
    relevant = [r for r in reviews if r["variant_id"] == variant["id"]]
    linked = [r for r in relevant if output_hash and r["output_sha256"] == output_hash]
    if any(r["status"] == "blocked" for r in linked):
        status = "blocked"
    elif linked:
        status = "human_review"
    elif relevant:
        status = "output_unlinked"
    else:
        status = "unreviewed_output"
    creative = variant["creative_id"]
    record_id = digest({"creative_id": creative, "context": context, "variant_id": variant["id"],
                        "output_sha256": output_hash, "site_job_id": row.get("site_job_id"), "site_version_id": row.get("site_version_id")})
    return {"record_id": record_id, "creative_id": creative, "variant_id": variant["id"], "sku": plan["product"]["sku"],
            "need_id": variant["need_id"], "title": variant["title"], "context": context,
            "output_sha256": output_hash, "site_job_id": row.get("site_job_id"), "site_version_id": row.get("site_version_id"),
            "creative_link": "exact" if row.get("creative_id") else "variant_only", "review_status": status,
            "review_ids": [r["id"] for r in linked], "raw_counts": deepcopy(row["raw_counts"]),
            "raw_money": deepcopy(row["raw_money"]), "metrics": deepcopy(row["metrics"]),
            "creative_recipe": {"channel": variant["channel"], "market": plan["campaign"]["market"],
                                "locale": variant["locale"], "duration": variant["duration"], "ratio": variant["ratio"],
                                "creative": variant["creative"], "cta": variant["cta"], "shots": variant["shots"],
                                "fact_ids": variant["fact_ids"], "asset_sha256": [a["sha256"] for a in variant["assets"]]}}


def merge_library(previous, records):
    if previous is None:
        existing = {}
    else:
        library = obj(previous, "creative-library")
        require(type(library.get("version")) is int and library["version"] == 1, "创意库 version 必须为 1")
        existing = {}
        for raw in array(library.get("records", []), "creative-library.records"):
            record = deepcopy(obj(raw, "creative-library.record"))
            key = text(record.get("record_id"), "record_id", 64)
            require(re.fullmatch(r"[0-9a-f]{64}", key) and key not in existing, "创意库记录 ID 缺失或重复")
            existing[key] = record
    stable_fields = ("creative_id", "variant_id", "sku", "context", "output_sha256", "site_job_id", "site_version_id", "raw_counts", "raw_money", "metrics")
    for record in records:
        old = existing.get(record["record_id"])
        if old is not None:
            require(all(old.get(field) == record.get(field) for field in stable_fields),
                    "同一创意、成片和观察组已有不同的指标数据，请核对归因窗口及记录来源后再导入")
            review_ids = list(dict.fromkeys(old.get("review_ids", []) + record["review_ids"]))
            record["review_ids"] = review_ids
            if old.get("review_status") == "blocked" or record["review_status"] == "blocked":
                record["review_status"] = "blocked"
            elif old.get("review_status") == "human_review" and record["review_status"] in ("unreviewed_output", "output_unlinked"):
                record["review_status"] = "human_review"
        existing[record["record_id"]] = deepcopy(record)
    return {"version": 1, "records": list(existing.values())}


def infer_ab(rows, config, structure_verified):
    """Use statsmodels BSD-3 routines only when the user specifies an eligible trial."""
    if config is None or config["design"] == "observational":
        return {"inference_status": "observational", "inference_note": "当前为观察值。"}
    metric = config["metric"]
    if not config["randomization_confirmed"] or not config["independent_units_confirmed"] or not structure_verified:
        return {"inference_status": "design_unconfirmed", "inference_note": "随机分配、独立样本或单变量脚本结构尚未确认。"}
    if metric not in PROPORTIONS or len(rows) != 2:
        return {"inference_status": "not_two_binomial_arms", "inference_note": "推断限于两个独立版本的二项事件率。CPA、ROAS 或多个版本仍按观察值比较。"}
    numerator, denominator = PROPORTIONS[metric]
    counts = []
    for row in rows:
        a, b = row["raw_counts"].get(numerator), row["raw_counts"].get(denominator)
        if a is None or b is None or Decimal(b) <= 0 or Decimal(a) > Decimal(b):
            return {"inference_status": "invalid_binomial_counts", "inference_note": "需提供独立事件单位数及不超过单位数的成功事件数。"}
        counts.append((int(Decimal(a)), int(Decimal(b))))
    try:
        # Public BSD-3-Clause statsmodels API, not custom significance heuristics.
        from statsmodels.stats.power import NormalIndPower
        from statsmodels.stats.proportion import proportion_confint, proportion_effectsize, proportions_ztest
    except ImportError:
        return {"inference_status": "stats_runtime_missing", "inference_note": "请启用增强运行环境中的 statsmodels；当前仍可复盘观察值。"}
    alpha, power = float(config["alpha"]), float(config["power"])
    baseline, target = float(config["baseline_rate"]), float(config["target_rate"])
    effect = abs(proportion_effectsize(target, baseline))
    required = math.ceil(NormalIndPower().solve_power(effect_size=effect, alpha=alpha, power=power, ratio=1, alternative="two-sided"))
    intervals = []
    for row, (success, total) in zip(rows, counts):
        lower, upper = proportion_confint(success, total, alpha=alpha, method="wilson")
        intervals.append({"variant_id": row["variant_id"], "success": success, "n": total,
                          "rate_pct": round(success / total * 100, 4), "lower_pct": round(float(lower) * 100, 4),
                          "upper_pct": round(float(upper) * 100, 4)})
    result = {"statistics_engine": "statsmodels", "required_n_per_arm": required, "alpha": alpha, "power": power,
              "effect_threshold_pct_points": round(abs(target - baseline) * 100, 4), "intervals": intervals}
    if any(total < required for _, total in counts):
        return {**result, "inference_status": "insufficient_sample", "inference_note": "尚未达到预设样本量，继续按同一随机分配条件收集。"}
    if sum(success for success, _ in counts) in (0, sum(total for _, total in counts)):
        return {**result, "inference_status": "no_variation", "inference_note": "全部单位均未发生或均发生事件，无法用常规两比例 Z 检验区分。"}
    z_score, p_value = proportions_ztest([success for success, _ in counts], [total for _, total in counts], alternative="two-sided")
    if not math.isfinite(float(p_value)) or not math.isfinite(float(z_score)):
        return {**result, "inference_status": "no_variation", "inference_note": "统计量不可计算，保留观察值。"}
    rates = [success / total for success, total in counts]
    change = rates[1] - rates[0]
    result.update({"p_value": round(float(p_value), 8), "z_score": round(float(z_score), 6),
                   "difference_pct_points": round(change * 100, 4)})
    if p_value < alpha and abs(change) >= abs(target - baseline):
        return {**result, "inference_status": "supported_candidate", "inference_note": "在用户确认的随机试验和样本条件下观察到有统计依据且达到预设差异的候选。",
                "statistical_candidate_variant_id": rows[1 if change > 0 else 0]["variant_id"]}
    if p_value < alpha:
        return {**result, "inference_status": "below_effect_threshold", "inference_note": "观察到统计差异，但未达到预设经营差异阈值。"}
    return {**result, "inference_status": "no_clear_difference", "inference_note": "当前试验未得到明确差异，不能据此断言两个版本等效。"}


def build_iteration(plan, feedback, design=None, reviews=None, previous=None):
    plan = obj(plan, "策划报告")
    demo = plan.get("demo")
    require(isinstance(demo, bool), "策划报告缺少 demo 标记")
    campaign, product = obj(plan.get("campaign"), "campaign"), obj(plan.get("product"), "product")
    variants = {v["id"]: v for v in array(plan.get("variants", []), "variants") if v.get("status") != "blocked"}
    for variant in variants.values():
        require(isinstance(variant.get("creative_id"), str) and re.fullmatch(r"[0-9a-f]{64}", variant["creative_id"]),
                "请用 v4 的 plan 模式重新生成带 creative_id 的策划报告")
    config_by_id = designs(design, demo)
    reviewed = review_records(reviews, demo, product["sku"], variants)
    groups = defaultdict(list)
    records = []
    for row in array(feedback.get("rows"), "feedback.rows"):
        require(row.get("sample_type") == ("simulated" if demo else "actual"), "反馈与策划的真实/模拟标记必须一致")
        vid = identifier(row.get("variant_id"), "variant_id")
        require(vid in variants, f"反馈版本 {vid} 不属于本案例可交接的创意")
        variant = variants[vid]
        require((row["channel"], row["market"], row["locale"]) == (variant["channel"], campaign["market"], variant["locale"]),
                f"反馈版本 {vid} 的渠道、市场或语言与策划不一致")
        if row.get("creative_id") is not None:
            require(row["creative_id"] == variant["creative_id"], f"反馈版本 {vid} creative_id 不匹配")
        if variant.get("test"):
            require(row["test_id"] == variant["test"]["id"] and row["primary_metric"] == variant["test"]["primary_metric"] and row["changed_variable"] == variant["test"]["variable"],
                    f"反馈版本 {vid} 的预设测试、主指标或变化因素与策划不一致")
        record = feedback_record(plan, variant, row, reviewed)
        records.append(record)
        groups[tuple(row[field] for field in GROUP_FIELDS)].append((row, record))
    require(bool(records), "反馈暂无可复盘记录")
    library = merge_library(previous, records)
    active_records = {r["record_id"]: r for r in library["records"]}
    tests, next_tests = [], []
    structures = {item["test_id"]: item for item in plan.get("test_designs", [])}
    for key, entries in groups.items():
        context = dict(zip(GROUP_FIELDS, key))
        metric, test_id = context["primary_metric"], context["test_id"]
        config = config_by_id.get(test_id)
        if config is not None:
            require(config["metric"] == metric, f"实验设计 {test_id} 的主指标与反馈不一致")
        structure = structures.get(test_id)
        verified = bool(structure and structure["status"].startswith("脚本单变量结构已核对") and
                        set(structure["variant_ids"]) == {row["variant_id"] for row, _ in entries})
        rows = [row for row, _ in entries]
        current = [active_records[r["record_id"]] for _, r in entries]
        observation = {r["variant_id"]: r["metrics"].get(metric) for r in current}
        stats = infer_ab(rows, config, verified)
        tests.append({**context, "variant_ids": list(observation), "observations": observation,
                      "review_statuses": {r["variant_id"]: r["review_status"] for r in current}, **stats})

        followup = {"test_id": test_id, "market": context["market"], "channel": context["channel"], "sample_type": context["sample_type"],
                    "primary_metric": metric, "next_variable": "cta" if context["changed_variable"] == "hook" else "hook"}
        candidates = [r for r in current if r["metrics"].get(metric) is not None and r["review_status"] not in ("blocked", "output_unlinked")]
        if stats["inference_status"] == "supported_candidate":
            candidates = [r for r in candidates if r["variant_id"] == stats["statistical_candidate_variant_id"]]
        elif stats["inference_status"] != "observational" or len(candidates) < 2:
            candidates = []
        if any(r["review_status"] in ("blocked", "output_unlinked") for r in current):
            candidates = []
        if candidates:
            lowest_better = metric == "cpa"
            ordered = sorted(candidates, key=lambda r: Decimal(r["metrics"][metric]), reverse=not lowest_better)
            if len(ordered) == 1 or ordered[0]["metrics"][metric] != ordered[1]["metrics"][metric]:
                chosen = ordered[0]
                followup.update(candidate_variant_id=chosen["variant_id"], candidate_creative_id=chosen["creative_id"],
                                status="探索候选" if stats["inference_status"] == "observational" else "试验支持候选",
                                action="结合该版本的实际成片和人工验收，保留商品与受众，下一组仅改变所列变量。")
        if "status" not in followup:
            followup.update(status="继续验证", action="补齐同组数据、实验条件、实际成片 SHA 及复核记录；当前不指定下一版胜出创意。")
        next_tests.append(followup)
    return {"version": 1, "demo": demo, "library": library, "current_record_ids": [r["record_id"] for r in records],
            "tests": tests, "next_tests": next_tests}


def write_iteration(output, result):
    write_json(output / "creative-library.json", result["library"])
    write_json(output / "experiment_summary.json", {k: v for k, v in result.items() if k != "library"})
    write_json(output / "next_test.json", {"version": 1, "demo": result["demo"], "tests": result["next_tests"]})
    lines = ["# 创意试验与运营迭代", "", "**模拟数据练习**" if result["demo"] else "**商家反馈资料复盘**", "",
             f"累计创意观察记录 {len(result['library']['records'])} 条，本次 {len(result['current_record_ids'])} 条。", ""]
    for trial in result["tests"]:
        lines.extend((f"## {trial['test_id']} · {trial['market']} · {trial['channel']}", "",
                      f"{trial['start_date']} 至 {trial['end_date']}；主指标 {METRIC_FIELDS[trial['primary_metric']]}。", "",
                      trial["inference_note"], ""))
        lines.extend(table(("版本", "观察值", "成片核验关联"), [(v, val, trial["review_statuses"][v]) for v, val in trial["observations"].items()]))
        if "required_n_per_arm" in trial:
            lines.extend(("", f"预设每组所需样本量 {trial['required_n_per_arm']}，检验 alpha={trial['alpha']}、目标检验效能 {trial['power']}，经营差异阈值 {trial['effect_threshold_pct_points']} 个百分点。", ""))
            lines.extend(table(("版本", "成功事件", "独立单位", "观测率 %", "Wilson 区间下限 %", "上限 %"),
                               [(i["variant_id"], i["success"], i["n"], i["rate_pct"], i["lower_pct"], i["upper_pct"]) for i in trial["intervals"]]))
            if "p_value" in trial:
                lines.extend(("", f"两比例检验 p={trial['p_value']}；第二组减第一组 {trial['difference_pct_points']} 个百分点。"))
        lines.append("")
    lines.extend(("## 下一次验证", ""))
    for item in result["next_tests"]:
        lines.append(f"- {item['test_id']}（{item['status']}，{item['next_variable']}）：" +
                     (f"候选 {item['candidate_variant_id']}；" if item.get("candidate_variant_id") else "") + item["action"])
    lines.extend(("", "创意库按市场、语言、版位、观察期、成片 SHA 与反馈口径记录独立观察。真实费用、抽样方式及转化归因由使用者核实。", ""))
    write_text(output / "创意试验与运营迭代.md", "\n".join(lines))

