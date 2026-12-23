"""Readable deliverables and transparent audit data."""

import csv
import hashlib
import json
import shutil
from pathlib import Path

from metrics import GROUP_FIELDS, LINK_FIELDS, METRIC_FIELDS, UNIT_LABELS
from studio import LANGUAGES, PROFILES, STUDIO_HOME, STUDIO_PLANNING, handoff_text


ASSET_DIR = Path(__file__).resolve().parent.parent / "assets"


def write_text(path, content):
    path.write_text(content, encoding="utf-8")


def write_json(path, data):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n")


def cell(value):
    if value is None or value == "":
        return "待补"
    return str(value).replace("|", "\\|").replace("\n", " ")


def table(headers, rows):
    return ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |",
            *["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]]


def csv_cell(value):
    # Preserve formula-like user labels as literal text when opened in a spreadsheet.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def economics_lines(result):
    lines = [result["status"], ""]
    if result.get("currency"):
        lines.extend((f"计价币种 {result['currency']}，均为每单输入情景。", ""))
        lines.extend(table(("费用项", "金额"), [(UNIT_LABELS[key], value) for key, value in result["inputs"].items()]))
        lines.append("")
    if "contribution_before_ads" in result:
        lines.extend(table(("计算项", "金额"), [("折后收入", result["net_sale"]),
                                                ("广告前变动成本", result["variable_cost_before_ads"]),
                                                ("广告前单品贡献", result["contribution_before_ads"]),
                                                ("可承受每单广告成本上限", result["break_even_cpa"] if result["break_even_cpa"] is not None else "广告前贡献已为负，无可行非负获客费用"),
                                                ("广告后单品贡献", result["contribution_after_ads"])]))
        lines.append("")
    if result["missing"]:
        lines.append("待补费用项：" + "、".join(UNIT_LABELS[name] for name in result["missing"]) + "。")
    lines.append("费用、税费、价格与币种由商家输入核实。结果为单品变动贡献试算，固定费用、汇率变化、最终结算等需按实际情况另核。")
    return lines


def campaign_markdown(result):
    campaign, product = result["campaign"], result["product"]
    variants = result["variants"]
    status_count = {key: sum(v["status"] == key for v in variants) for key in ("pending_review", "exploratory", "blocked")}
    lines = [f"# {campaign['title']}｜跨境电商创意策划", "",
             "**模拟数据练习，非真实市场观察。**" if result["demo"] else "**本案例需人工核对原始证据与素材。**", "",
             f"商品 {product['name']}（{product['sku']}），目标市场 {campaign['market']}，目标受众 {campaign['audience']}。",
             f"目标：{campaign['goal']}。", "",
             f"共 {len(variants)} 个方案，{status_count['pending_review']} 个等待人工核对及样片，{status_count['exploratory']} 个探索样片，{status_count['blocked']} 个需补资料。", "",
             "## 一、消费需求与目标市场复核", ""]
    for need in result["needs"]:
        lines.extend((f"### {need['id']} {need['insight']}", "", need["label"], "",
                      f"小红书有效线索：{', '.join(need['eligible_red']) or '待补'}。",
                      f"目标市场支持：{', '.join(need['supports']) or '待补'}；反向证据：{', '.join(need['opposes']) or '无已录入'}；独立支持来源 {need['independent_support_count']} 组。"))
        if need["red_excluded"] or need["excluded"] or need["unclear"]:
            lines.append("待核验或排除来源：" + ", ".join(need["red_excluded"] + need["excluded"] + need["unclear"]) + "。")
        lines.append("")
    if not result["needs"]:
        lines.extend(("先记录小红书场景线索，补充目标市场需求证据。", ""))
    if result["next_actions"]:
        lines.extend(("### 下一步操作", "", *[f"- {item}" for item in result["next_actions"]], ""))
    lines.extend(("## 二、产品事实与素材", ""))
    lines.extend(table(("事实 ID", "商品事实", "依据", "核对状态"),
                       [(f["id"], f["statement"], ", ".join(f["source_ids"]), "已记录确认依据" if f["supported"] else "待确认，不进入镜头")
                        for f in product["facts"]]))
    lines.extend(("", "素材文件以输入案例 JSON 所在目录为相对路径基准。", ""))
    lines.extend(table(("素材 ID", "用途", "原始文件", "交接素材", "权利及文件状态"),
                       [(a["id"], a["role"], a["file"], ("video-studio/" + a["handoff_file"]) if a.get("handoff_file") else "", "已记录授权且文件可用" if a["usable"] else "；".join(a["issues"]))
                        for a in product["assets"]]))
    lines.extend(("", "## 三、渠道脚本与逐镜头交接", ""))
    for variant in variants:
        lines.extend((f"### {variant['id']} {variant['title']}", "", f"**{variant['status_label']}**", ""))
        if variant["status"] == "blocked":
            lines.extend(f"- {issue}" for issue in variant["issues"])
            lines.extend(("", "补充相关依据或调整字段后重新生成交接文件。", ""))
            continue
        lines.extend((f"{PROFILES[variant['channel']]['label']} · {variant['locale']} · {variant['duration']} 秒 · {variant['ratio']}", "",
                      variant["profile_guidance"], ""))
        if variant.get("creative_id"):
            lines.extend((f"创意记录 ID `{variant['creative_id']}`。", ""))
        if variant.get("reference_patterns"):
            lines.extend(("参考结构样本仅用于独立策划，原始画面与台词并入本地审核记录。", ""))
        lines.extend(table(("时间（秒）", "原创画面", "旁白", "字幕", "商品事实", "素材"),
                           [(f"{s['start']}–{s['end']}", s["visual"], s["voice"], s["overlay"], ", ".join(s["fact_ids"]), ", ".join(s["asset_ids"]))
                            for s in variant["shots"]]))
        lines.extend(("", f"结束引导：{variant['cta']}", "",
                      f"[打开策划交接文本](video-studio/{variant['id']}_策划交接.txt) · [字段数据](video-studio/{variant['id']}_字段.json) · [网站策划包](video-studio/{variant['id']}_studio-handoff.json) · [商品导入 CSV](video-studio/{variant['id']}_商品导入.csv)", ""))
    lines.extend(("## 四、创意变体试验", ""))
    if result["test_designs"]:
        lines.extend(table(("测试", "变化因素", "主指标", "版本", "检查"),
                           [(t["test_id"], t["variable"], METRIC_FIELDS[t["primary_metric"]], ", ".join(t["variant_ids"]), t["status"])
                            for t in result["test_designs"]]))
        lines.append("")
    else:
        lines.extend(("目前以单条创意为主，可在同市场、同目标、同投放条件下设计开场或结束引导的配对测试。", ""))
    lines.extend(("## 五、单品费用与贡献情景", "", *economics_lines(result["unit_economics"]), "", "## 六、网站制作与验收", "",
                  f"[视频生成工作台]({STUDIO_HOME}) · [策划协作]({STUDIO_PLANNING})", "",
                  "- 制作人可在直接创作页导入 [通用工作流 JSON](video-studio/video-studio-workflow.json)，再填写商品、上传主图、复制对应脚本及选定规格。",
                  "- 策划岗位可复制交接文本至原生表单；采用 v4 本地网站集成版本时，也可导入对应的 Skill 策划包建立新草稿，再上传 materials/ 目录图片、确认脚本并交接。",
                  "- 预览任务后核对商品事实、图片尺寸与版位。真实生成、计费、成片验收及发布均由网站和操作者完成。", "",
                  "## 七、证据登记", ""))
    lines.extend(table(("ID", "来源", "市场/日期", "证据概要", "定位", "使用方式"),
                       [(s["id"], f"{s['platform']} / {s['kind']}", f"{s['market']} / {s['observed_on']} {s['period']}",
                         s["summary"], s["locator"], s["permission"]) for s in result["sources"]]))
    lines.extend(("", "以上来源摘要由使用者提供或经实际检索整理。模型与脚本的结构核验无法代替对原始证据、语言表达、成片及发布规则的人工核对。", ""))
    return "\n".join(lines)


def note_markdown(note, sample):
    lines = [f"# {note['title']}", "",
             "**模拟数据草稿，仅用于演示。**" if sample else "**小红书笔记编辑草稿**", ""]
    if note["issues"]:
        lines.extend(("待补：" + "；".join(note["issues"]), ""))
    lines.extend([paragraph["text"] + "\n" for paragraph in note["paragraphs"]])
    lines.extend((" ".join(tag if tag.startswith("#") else "#" + tag for tag in note["tags"]), ""))
    labels = {"own_product": "自营商品，按平台当前要求标注商业内容。",
              "paid_cooperation": "品牌或付费合作，请明确披露关系并使用相应发布功能。",
              "none": "已记录无商业合作关系，发布前按实际关系复核。",
              "unknown": "商业关系待确认。"}
    lines.extend(("## 发布前自查（编辑提示，相应信息需按平台实际功能披露）", "", labels[note["relationship"]]))
    if note["ai_assisted"]:
        lines.append("已记录 AI 辅助创作，含生成合成内容时需主动声明并使用平台提供的标识功能。")
    lines.extend(("", "本地核对记录："))
    lines.extend(f"- 第 {i} 段：事实 {', '.join(p['fact_ids']) or '无'}；来源 {', '.join(p['source_ids']) or '无'}。"
                 for i, p in enumerate(note["paragraphs"], 1))
    return "\n".join(lines) + "\n"


def write_plan(output, result):
    studio_dir = output / "video-studio"
    studio_dir.mkdir()
    shutil.copyfile(ASSET_DIR / "video-studio-workflow.json", studio_dir / "video-studio-workflow.json")
    workflow = json.loads((studio_dir / "video-studio-workflow.json").read_text(encoding="utf-8"))
    selected = {asset["id"] for variant in result["variants"] if variant["status"] != "blocked" for asset in variant["assets"]}
    if selected:
        (studio_dir / "materials").mkdir()
    for asset in result["product"]["assets"]:
        source = asset.pop("_source_path", None)
        if asset["id"] not in selected:
            continue
        name = asset["id"] + Path(asset["file"]).suffix.lower()
        image = Path(source).read_bytes()
        if hashlib.sha256(image).hexdigest() != asset["sha256"]:
            raise ValueError(f"素材 {asset['id']} 在分析后已发生变化，请重新检查案例")
        (studio_dir / "materials" / name).write_bytes(image)
        asset["handoff_file"] = "materials/" + name
    for variant in result["variants"]:
        if variant["status"] == "blocked":
            continue
        write_text(studio_dir / (variant["id"] + "_策划交接.txt"), handoff_text(variant, result["demo"]))
        write_json(studio_dir / (variant["id"] + "_字段.json"), variant["handoff"])
        brief = variant["handoff"]
        profile = PROFILES[variant["channel"]]
        variant["studio_package"] = "video-studio/" + variant["id"] + "_studio-handoff.json"
        product_fields = {"name": brief["product"], "sku": brief["sku"], "selling_points": brief["selling_points"],
                          "scene": brief["scene"], "must_keep": brief["must_keep"]}
        bridge = {"kind": "xhs-crossborder-studio", "version": 1, "creative_id": variant["creative_id"],
                  "variant_id": variant["id"], "demo": result["demo"], "brief": brief, "workflow": workflow,
                  "materials": [{"id": a["id"], "role": a["role"], "file": a["handoff_file"], "sha256": a["sha256"]}
                                for a in variant["assets"]],
                  "direct_creation": {"product": product_fields, "script": {"name": variant["title"], "text": brief["script"]},
                                      "config": {"platform": profile["platform"], "language": LANGUAGES.get(variant["locale"].split("-")[0]),
                                                 "duration": brief["duration"], "ratio": brief["ratio"]}},
                  "evidence": {"need_id": variant["need_id"], "demand_status": variant["demand_status"],
                               "fact_ids": variant["fact_ids"], "reference_patterns": variant.get("reference_patterns", [])}}
        write_json(studio_dir / (variant["id"] + "_studio-handoff.json"), bridge)
        with (studio_dir / (variant["id"] + "_商品导入.csv")).open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(product_fields))
            writer.writeheader()
            # This CSV is consumed by the site's literal product importer. The full original
            # fields remain in the JSON and brief; spreadsheet-sensitive leading signs are escaped.
            writer.writerow({k: csv_cell(v) for k, v in product_fields.items()})
    write_text(output / "选品与短视频策划报告.md", campaign_markdown(result))
    if result["note"] is not None:
        write_text(output / "小红书笔记草稿.md", note_markdown(result["note"], result["demo"]))
    write_json(output / "summary.json", result)


def write_feedback(output, result):
    rows = result["rows"]
    lines = ["# 短视频运营反馈复盘", "", "以输入表中的实际观察口径计算。模拟样本与真实数据分别比较。", "",
             "## 按创意记录", ""]
    lines.extend(table(("版本", "渠道", "市场", "数据类型", *METRIC_FIELDS.values()),
                       [(r["variant_id"], r["channel"], r["market"], r["sample_type"],
                         *(r["metrics"][metric] for metric in METRIC_FIELDS)) for r in rows]))
    lines.extend(("", "CPA 按各行币种显示；分母缺失或为零时记为待补。", "", "## 同口径观察", ""))
    for group in result["comparisons"]:
        lines.extend((f"### {group['test_id']} · {group['channel']} · {group['market']}", "",
                      f"{group['sample_type']}，{group['start_date']} 至 {group['end_date']}，{group['attribution']}，{group['currency']}。",
                      f"观察对象 {group['audience']}，变化因素 {group['changed_variable']}，主指标 {METRIC_FIELDS[group['primary_metric']]}。",
                      group["status"], ""))
        if "observed_best" in group:
            values = ", ".join(f"{vid}={value}" for vid, value in group["observed_values"].items())
            lines.extend((f"观察值 {values}。当前观察值较优版本 {'、'.join(group['observed_best'])}。",
                          "复核曝光、归因方式、实际内容、预算和投放条件，结合原始样本继续验证。", ""))
    lines.extend(("同组键包含市场、渠道、版位、目标、受众、观察期、归因、指标定义、币种、变化因素和主指标。网站制作与店铺成交归因需使用授权导出的真实数据。", ""))
    write_text(output / "运营反馈复盘.md", "\n".join(lines))
    with (output / "运营指标.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=["variant_id", *GROUP_FIELDS, *LINK_FIELDS, *rows[0]["raw_counts"], *rows[0]["raw_money"], *METRIC_FIELDS])
        writer.writeheader()
        for row in rows:
            data = {"variant_id": row["variant_id"], **{k: row[k] for k in GROUP_FIELDS}, **{k: row.get(k) for k in LINK_FIELDS},
                    **row["raw_counts"], **row["raw_money"], **row["metrics"]}
            writer.writerow({k: csv_cell(v) for k, v in data.items()})
    write_json(output / "feedback_summary.json", result)

