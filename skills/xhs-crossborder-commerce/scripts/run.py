"""CLI for the five locally usable cross-border commerce assistant capabilities."""

import argparse
import csv
import importlib.metadata
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from common import InputError, require
from metrics import feedback_metrics
from plan import merge_case_evidence, merge_reference_brief, prepare
from reports import write_feedback, write_plan

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_RUNTIME = Path(os.environ.get("XHS_ASSISTANT_RUNTIME", str(SKILL_DIR.parent / ".runtime")))
EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def read_json(path, precise=False):
    path = Path(path)
    require(path.is_file(), f"找不到输入文件 {path}")
    raw = path.read_text(encoding="utf-8-sig")
    return json.loads(raw, parse_float=Decimal) if precise else json.loads(raw)


def runtime_paths(runtime):
    base = Path(runtime).resolve()
    return {"runtime": base, "embedding": base / "models" / "fastembed", "whisper": base / "models" / "whisper-tiny"}


def environment_status(runtime):
    paths = runtime_paths(runtime)
    packages = {}
    for module, distribution in (("fastembed", "fastembed"), ("scenedetect", "scenedetect"), ("cv2", "opencv-python"),
                                 ("rapidocr_onnxruntime", "rapidocr-onnxruntime"), ("faster_whisper", "faster-whisper"),
                                 ("statsmodels", "statsmodels"), ("numpy", "numpy"), ("huggingface_hub", "huggingface-hub"),
                                 ("av", "av"), ("ctranslate2", "ctranslate2"), ("onnxruntime", "onnxruntime")):
        installed = importlib.util.find_spec(module) is not None
        try:
            version = importlib.metadata.version(distribution) if installed else None
        except importlib.metadata.PackageNotFoundError:
            version = None
        packages[module] = {"available": installed, "version": version}
    model_files = ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
    whisper_ready = all((paths["whisper"] / name).is_file() and (paths["whisper"] / name).stat().st_size > 0 for name in model_files)
    embeddings = [p for p in paths["embedding"].rglob("*.onnx") if p.is_file() and p.stat().st_size > 0] if paths["embedding"].is_dir() else []
    return {"python": sys.version.split()[0], "runtime": str(paths["runtime"]), "packages": packages,
            "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe")),
            "whisper_model": {"path": str(paths["whisper"]), "files_present": whisper_ready},
            "embedding_model": {"cache": str(paths["embedding"]), "onnx_files_present": bool(embeddings), "model_name": EMBED_MODEL},
            "note": "模型文件存在只是环境预检；实际推理应使用 demo-all 或真实授权输入验证。"}


def setup_models(runtime):
    """Explicit model preparation command; runtime inference does not download models."""
    from huggingface_hub import snapshot_download
    from fastembed import TextEmbedding

    paths = runtime_paths(runtime)
    paths["whisper"].mkdir(parents=True, exist_ok=True)
    paths["embedding"].mkdir(parents=True, exist_ok=True)
    existing = environment_status(runtime)
    if not existing["whisper_model"]["files_present"]:
        snapshot_download("Systran/faster-whisper-tiny", local_dir=str(paths["whisper"]), token=False,
                          allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "README.md"])
    if existing["embedding_model"]["onnx_files_present"]:
        try:
            model = TextEmbedding(model_name=EMBED_MODEL, cache_dir=str(paths["embedding"]), threads=4, cuda=False, local_files_only=True)
        except (ValueError, RuntimeError, OSError):
            model = TextEmbedding(model_name=EMBED_MODEL, cache_dir=str(paths["embedding"]), threads=4, cuda=False)
    else:
        model = TextEmbedding(model_name=EMBED_MODEL, cache_dir=str(paths["embedding"]), threads=4, cuda=False)
    require(len(list(model.embed(["旅行小件收纳", "travel essentials organizer"]))) == 2, "向量模型预检失败")
    return environment_status(runtime)


def configure_parser():
    parser = argparse.ArgumentParser(description="小红书跨境电商助理 v4.0：证据洞察、策划、媒体核验和运营迭代")
    sub = parser.add_subparsers(dest="command", required=True)
    for command, description, example in (
        ("plan", "生成证据策划与网站真实交接", "demo_case.json"),
        ("feedback", "复盘单变量创意指标", "demo_feedback.csv"),
        ("keywords", "整理小红书关键词与持续需求库", "demo_insights.json"),
        ("match", "跨语种消费需求匹配", "demo_insights.json"),
        ("reference", "分解有权使用的参考视频", "demo_media.json"),
        ("review", "核对真实生成成片、商品、声音和文字", "demo_media.json"),
        ("iterate", "创意试验、样本充分性与持续反馈库", "demo_feedback.csv"),
    ):
        child = sub.add_parser(command, help=description)
        sources = child.add_mutually_exclusive_group(required=True)
        sources.add_argument("--input", type=Path, help="本地案例 JSON 或反馈 CSV")
        sources.add_argument("--demo", action="store_true", help="使用附带的模拟数据")
        child.add_argument("--output", type=Path, required=True, help="新建的报告输出目录")
        child.set_defaults(example=example)
        if command == "plan":
            child.add_argument("--evidence", type=Path, help="match 生成的 case-evidence.json")
            child.add_argument("--reference-brief", type=Path, help="reference 生成的结构简报")
        if command in ("keywords", "iterate"):
            child.add_argument("--previous", type=Path, help="上一批库文件 JSON，追加证据")
        if command in ("match", "reference", "review"):
            child.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME, help="本地增强运行环境目录")
        if command == "match":
            child.add_argument("--engine", choices=("auto", "embedding", "concepts"), default="auto")
        if command in ("reference", "review"):
            child.add_argument("--sample-interval", type=float, default=1.0, help="采样关键帧间隔（秒）")
        if command in ("review", "iterate"):
            child.add_argument("--plan", type=Path, required=True, help="plan 输出的 summary.json")
        if command == "iterate":
            child.add_argument("--design", type=Path, help="预先确定的实验设计 JSON")
            child.add_argument("--review-summary", type=Path, help="实际成片核验报告 review_summary.json")
    for command, help_text in (("doctor", "检查本机依赖和模型资源"), ("setup-models", "显式下载公开授权的本地模型"),
                               ("demo-all", "用五项真实程序能力完成一套模拟业务演练")):
        child = sub.add_parser(command, help=help_text)
        child.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
        if command == "demo-all":
            child.add_argument("--output", type=Path, required=True)
    return parser


def stage_output(output, writer):
    output = Path(output).resolve()
    require(not output.exists(), f"输出目录已存在：{output}。请指定一个新目录，保留已有结果。")
    require(SKILL_DIR / "examples" not in (output, *output.parents), "请将输出放在 examples 之外")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="xhs-v4-", dir=output.parent) as temporary:
        staging = Path(temporary) / "deliverable"
        staging.mkdir()
        result = writer(staging)
        require(not output.exists(), f"输出目录已被创建：{output}")
        staging.rename(output)
    return result


def run_file(args, source, output):
    if args.command == "plan":
        data = read_json(source, precise=True)
        if args.evidence:
            data = merge_case_evidence(data, read_json(args.evidence, precise=True))
        if args.reference_brief:
            data = merge_reference_brief(data, read_json(args.reference_brief))
        result = prepare(data, source.parent)
        result["input_reference"] = "examples/demo_case.json" if args.demo else str(source)
        require(not args.demo or result["demo"], "演示案例应标记 demo=true")
        write_plan(output, result)
        return f"策划完成：{len(result['variants'])} 个版本，{sum(v['status'] == 'blocked' for v in result['variants'])} 个需补充。"
    if args.command == "feedback":
        result = feedback_metrics(source)
        result["input_reference"] = "examples/demo_feedback.csv" if args.demo else str(source)
        require(not args.demo or all(r["sample_type"] == "simulated" for r in result["rows"]), "演示反馈须标记 simulated")
        write_feedback(output, result)
        return f"反馈复盘完成：{len(result['rows'])} 行，{len(result['comparisons'])} 个同口径组。"
    if args.command == "keywords":
        from insights import build_keywords, write_keywords
        data = read_json(source)
        require(not args.demo or data.get("demo") is True, "演示数据应标记 demo=true")
        result = build_keywords(data, previous=read_json(args.previous) if args.previous else None, base_dir=source.parent)
        write_keywords(output, result)
        return "关键词与消费需求库已更新。"
    if args.command == "match":
        from insights import match_demands, write_matches
        data = read_json(source)
        require(not args.demo or data.get("demo") is True, "演示数据应标记 demo=true")
        result = match_demands(data, model_cache=runtime_paths(args.runtime)["embedding"], engine=args.engine)
        write_matches(output, result)
        return "跨语种需求匹配与证据片段已生成。"
    if args.command in ("reference", "review"):
        from media import analyze_references, review_videos
        data = read_json(source)
        require(not args.demo or data.get("demo") is True, "演示媒体应标记 demo=true")
        model = runtime_paths(args.runtime)["whisper"]
        if args.command == "reference":
            analyze_references(data, source.parent, output, model, sample_interval=args.sample_interval)
            return "参考视频结构分析已完成。"
        plan_path = args.plan.resolve()
        review_videos(data, source.parent, read_json(plan_path), plan_path.parent, output, model, sample_interval=args.sample_interval)
        return "成片核验与可导入网站的审核意见已生成。"
    from experiments import build_iteration, write_iteration
    result = feedback_metrics(source)
    plan = read_json(args.plan)
    design = read_json(args.design) if args.design else (read_json(SKILL_DIR / "examples" / "demo_experiment.json") if args.demo else None)
    iteration = build_iteration(plan, result, design=design, reviews=read_json(args.review_summary) if args.review_summary else None,
                                previous=read_json(args.previous) if args.previous else None)
    write_iteration(output, iteration)
    return f"运营迭代完成：{len(iteration['current_record_ids'])} 条观察，{len(iteration['tests'])} 个试验组。"


def linked_demo_feedback(source, target, plan, reviews):
    """Attach real fixture hashes to synthetic feedback using the same creative IDs as the plan."""
    variants = {v["id"]: v for v in plan["variants"] if v["status"] != "blocked"}
    reviewed_for_example = {r["variant_id"]: r for r in reviews.get("reviews", []) if r["status"] == "human_review"}
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        names = list(reader.fieldnames)
        rows = list(reader)
    for column in ("creative_id", "output_sha256"):
        if column not in names:
            names.append(column)
    for row in rows:
        variant = variants[row["variant_id"]]
        row["creative_id"] = variant["creative_id"]
        row["output_sha256"] = reviewed_for_example.get(variant["id"], {}).get("output_sha256", "")
    with target.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)


def full_demo(output, runtime):
    from experiments import build_iteration, write_iteration
    from insights import build_keywords, match_demands, write_keywords, write_matches
    from media import analyze_references, review_videos

    examples = SKILL_DIR / "examples"
    paths = runtime_paths(runtime)
    dirs = {name: output / name for name in ("01_关键词库", "02_跨语种需求", "03_参考视频结构", "04_策划与网站交接", "05_成片质量核验", "06_运营迭代")}
    for directory in dirs.values():
        directory.mkdir()
    insight_data = read_json(examples / "demo_insights.json")
    keywords = build_keywords(insight_data, base_dir=examples)
    write_keywords(dirs["01_关键词库"], keywords)
    match = match_demands(insight_data, model_cache=paths["embedding"], engine="embedding")
    write_matches(dirs["02_跨语种需求"], match)
    media_data = read_json(examples / "demo_media.json")
    analyze_references(media_data, examples, dirs["03_参考视频结构"], paths["whisper"])
    case = merge_case_evidence(read_json(examples / "demo_case.json", precise=True), read_json(dirs["02_跨语种需求"] / "case-evidence.json", precise=True))
    case = merge_reference_brief(case, read_json(dirs["03_参考视频结构"] / "reference-brief.json"))
    # The sample's opening variants are generated for a newly imported demand hypothesis.
    patch = match["case_evidence"]
    candidates = [n for n in patch["needs"] if "INS-X01" in n["red_sources"]]
    require(bool(candidates), "演示需求证据片段没有小红书锚点")
    sample_need = candidates[0]["id"]
    for variant in case["variants"]:
        if variant["id"] in ("V01", "V02"):
            variant["need_id"] = sample_need
    plan_dir = dirs["04_策划与网站交接"]
    plan = prepare(case, examples)
    plan["input_reference"] = "examples/demo_case.json + demo insight/reference research"
    write_plan(plan_dir, plan)
    require(all(v["status"] != "blocked" for v in plan["variants"] if v["id"] in ("V01", "V02", "V03")), "演示策划应形成三个可交接版本")
    reviews = review_videos(media_data, examples, plan, plan_dir, dirs["05_成片质量核验"], paths["whisper"])
    linked = dirs["06_运营迭代"] / "模拟成片关联反馈.csv"
    linked_demo_feedback(examples / "demo_feedback.csv", linked, plan, reviews)
    feedback = feedback_metrics(linked)
    design = read_json(examples / "demo_experiment.json")
    iteration = build_iteration(plan, feedback, design=design, reviews=reviews)
    write_iteration(dirs["06_运营迭代"], iteration)
    return "五项能力完整演练结束；报告、策划包、素材、成片核验与创意库均已生成。"


def main():
    args = configure_parser().parse_args()
    try:
        if args.command == "doctor":
            print(json.dumps(environment_status(args.runtime), ensure_ascii=False, indent=2))
            return 0
        if args.command == "setup-models":
            print(json.dumps(setup_models(args.runtime), ensure_ascii=False, indent=2))
            return 0
        if args.command == "demo-all":
            result = stage_output(args.output, lambda stage: full_demo(stage, args.runtime))
        else:
            source = ((SKILL_DIR / "examples" / args.example) if args.demo else args.input).resolve()
            require(source.is_file(), f"找不到输入文件 {source}")
            result = stage_output(args.output, lambda stage: run_file(args, source, stage))
        print(result)
        print(f"输出目录：{args.output.resolve()}")
        return 0
    except (InputError, OSError, ValueError, ArithmeticError, ImportError, RuntimeError) as error:
        print(f"任务错误：{error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

