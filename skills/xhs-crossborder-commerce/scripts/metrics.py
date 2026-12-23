"""Exact, user-input-based unit economics and creative feedback metrics."""

import csv
import re
from collections import defaultdict
from decimal import Decimal

from common import (InputError, choice, decimal_text, identifier, iso_date, number,
                    obj, ratio, require, rounded, text)


UNIT_FIELDS = (
    "sale_price", "discount", "product_cost", "packaging", "freight", "duty_tax",
    "platform_fee", "payment_fee", "expected_return_cost", "other_variable_cost", "ad_cost_per_order",
)
UNIT_LABELS = {
    "sale_price": "售价", "discount": "折扣", "product_cost": "进货成本", "packaging": "包装",
    "freight": "运输与保险", "duty_tax": "关税及不可抵扣税费", "platform_fee": "平台费",
    "payment_fee": "支付费", "expected_return_cost": "预期退货损失", "other_variable_cost": "其他变动成本",
    "ad_cost_per_order": "每单获客费用",
}


def currency_code(value, label="币种"):
    value = text(value, label, 3)
    require(re.fullmatch(r"[A-Z]{3}", value), f"{label} 请填写三位 ISO 币种代码，例如 USD")
    return value


def unit_economics(data):
    if data is None:
        return {"status": "未提供单品成本", "missing": list(UNIT_FIELDS)}
    data = obj(data, "unit_economics")
    currency = currency_code(data.get("currency"))
    values = {
        field: number(data[field], UNIT_LABELS[field]) if data.get(field) not in (None, "") else None
        for field in UNIT_FIELDS
    }
    missing = [field for field, value in values.items() if value is None]
    result = {"currency": currency, "inputs": {k: decimal_text(v) for k, v in values.items()}, "missing": missing}
    if values["sale_price"] is not None and values["discount"] is not None:
        require(values["discount"] <= values["sale_price"], "折扣不能大于售价，请使用每单实际金额")
    before_ads_fields = UNIT_FIELDS[:-1]
    if any(values[field] is None for field in before_ads_fields):
        return {**result, "status": "成本字段待补齐"}
    receipt = values["sale_price"] - values["discount"]
    costs = sum((values[field] for field in before_ads_fields[2:]), Decimal(0))
    contribution = receipt - costs
    result.update({
        "status": "按输入试算" if not missing else "缺获客费用，仅计算广告前贡献",
        "net_sale": decimal_text(receipt),
        "variable_cost_before_ads": decimal_text(costs),
        "contribution_before_ads": decimal_text(contribution),
        "break_even_cpa": decimal_text(contribution) if contribution >= 0 else None,
        "contribution_after_ads": (decimal_text(contribution - values["ad_cost_per_order"])
                                   if values["ad_cost_per_order"] is not None else None),
    })
    return result


# Each row is one creative in a specified observation window. Empty fields stay missing.
GROUP_FIELDS = (
    "test_id", "sample_type", "channel", "market", "locale", "placement", "objective", "audience",
    "start_date", "end_date", "attribution", "metric_definition", "currency", "changed_variable", "primary_metric",
)
LINK_FIELDS = ("creative_id", "output_sha256", "site_job_id", "site_version_id")
COUNT_FIELDS = ("impressions", "video_starts", "views_3s", "completions", "clicks", "click_orders", "orders")
MONEY_FIELDS = ("ad_spend", "attributed_revenue")
METRIC_FIELDS = {
    "ctr_pct": "点击率（点击/曝光）%",
    "hold_3s_pct": "3 秒观看率（3 秒观看/播放开始）%",
    "completion_pct": "完播率（完播/播放开始）%",
    "click_cvr_pct": "点击归因订单率（点击归因订单/点击）%",
    "cpa": "每归因订单广告成本",
    "roas": "归因成交金额/广告花费",
}


def optional_number(value, label, integer=False):
    if value is None or not value.strip():
        return None
    result = number(value.strip(), label)
    require(not integer or result == result.to_integral_value(), f"{label} 必须为非负整数")
    return result


def feedback_metrics(path):
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"variant_id", *GROUP_FIELDS, *COUNT_FIELDS, *MONEY_FIELDS}
        require(reader.fieldnames is not None and len(set(reader.fieldnames)) == len(reader.fieldnames), "反馈表头为空或重复")
        require(required <= set(reader.fieldnames), "反馈表缺少字段：" + ", ".join(sorted(required - set(reader.fieldnames))))
        raw_rows = list(reader)

    require(bool(raw_rows), "反馈表没有数据行")
    groups = defaultdict(list)
    rows = []
    seen = set()
    for line, raw in enumerate(raw_rows, 2):
        require(None not in raw, f"反馈表第 {line} 行有多余的列")
        context = {field: text(raw[field], f"第 {line} 行 {field}", 300) for field in GROUP_FIELDS}
        variant_id = identifier(raw["variant_id"], f"第 {line} 行 variant_id")
        linkage = {field: text(raw.get(field) or "", f"第 {line} 行 {field}", 120, required=False) or None for field in LINK_FIELDS}
        for field in ("creative_id", "output_sha256"):
            if linkage[field] is not None:
                require(re.fullmatch(r"[a-fA-F0-9]{64}", linkage[field]), f"第 {line} 行 {field} 必须为 64 位 SHA-256")
                linkage[field] = linkage[field].lower()
        identifier(context["test_id"], f"第 {line} 行 test_id")
        currency_code(context["currency"])
        choice(context["sample_type"], ("simulated", "actual"), "sample_type")
        choice(context["primary_metric"], tuple(METRIC_FIELDS), "primary_metric")
        require(iso_date(context["start_date"], "start_date") <= iso_date(context["end_date"], "end_date"), "观察期起始日期晚于结束日期")
        key = tuple(context[field] for field in GROUP_FIELDS)
        require((key, variant_id) not in seen, f"同组反馈重复出现版本 {variant_id}，请先合并或更正")
        seen.add((key, variant_id))
        counts = {f: optional_number(raw[f], f"第 {line} 行 {f}", integer=True) for f in COUNT_FIELDS}
        money = {f: optional_number(raw[f], f"第 {line} 行 {f}") for f in MONEY_FIELDS}
        for part, whole in (("views_3s", "video_starts"), ("completions", "video_starts")):
            if counts[part] is not None and counts[whole] is not None:
                require(counts[part] <= counts[whole], f"第 {line} 行 {part} 超过播放开始数，请核对指标定义")
        metrics = {
            "ctr_pct": ratio(counts["clicks"], counts["impressions"], 100),
            "hold_3s_pct": ratio(counts["views_3s"], counts["video_starts"], 100),
            "completion_pct": ratio(counts["completions"], counts["video_starts"], 100),
            "click_cvr_pct": ratio(counts["click_orders"], counts["clicks"], 100),
            "cpa": ratio(money["ad_spend"], counts["orders"]),
            "roas": ratio(money["attributed_revenue"], money["ad_spend"]),
        }
        row = {**context, **linkage, "variant_id": variant_id, "input_row": line,
               "raw_counts": {k: decimal_text(v) for k, v in counts.items()},
               "raw_money": {k: decimal_text(v) for k, v in money.items()},
               "metrics": {k: rounded(v) for k, v in metrics.items()},
               "missing_metrics": [k for k, v in metrics.items() if v is None]}
        rows.append(row)
        groups[key].append((row, metrics))

    comparisons = []
    for key, entries in groups.items():
        context = dict(zip(GROUP_FIELDS, key))
        metric = context["primary_metric"]
        usable = [(r, m[metric]) for r, m in entries if m[metric] is not None]
        result = {**context, "variants": [r["variant_id"] for r, _ in entries],
                  "available_variants": [r["variant_id"] for r, _ in usable]}
        if len(usable) != len(entries) or len(usable) < 2:
            result["status"] = "同口径可比版本不足，补充数据后复盘"
        else:
            direction = -1 if metric == "cpa" else 1
            best_value = max(value * direction for _, value in usable) * direction
            result["status"] = "观察值比较（未检验因果或统计显著性）"
            result["observed_best"] = [r["variant_id"] for r, value in usable if value == best_value]
            result["observed_values"] = {r["variant_id"]: rounded(value) for r, value in usable}
        comparisons.append(result)
    return {"rows": rows, "comparisons": comparisons, "metric_labels": METRIC_FIELDS}

