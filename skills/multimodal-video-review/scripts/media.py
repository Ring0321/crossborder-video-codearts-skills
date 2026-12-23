"""Offline reference-video evidence and finished-video review.

Uses FFprobe, PySceneDetect (BSD-3-Clause), OpenCV (Apache-2.0), RapidOCR (Apache-2.0)
and faster-whisper (MIT) through their public interfaces. The local Whisper model
must already exist; this module never downloads a model or opens a remote video.
Visual similarity, text alignment and detected shot roles are review candidates.
"""

import hashlib
import json
import math
import re
import shutil
import subprocess
import unicodedata
from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from statistics import median

from common import InputError, array, choice, identifier, indexed, iso_date, obj, require, text


PERMISSIONS = ("owned", "licensed", "authorized")
MEDIA_SUFFIXES = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
REFERENCE_LIMITS = [
    "结构依据来自实际切点、抽样画面、语音转写及 OCR；镜头功能为候选判断。",
    "参考简报只有结构统计和来源编号，用于原创重组；详细文字证据仅留在本地分析。",
    "视频结构不能证明销量、留存或转化效果。真实成片与商家事实仍需人工验证。",
]


def finite_number(value, name, minimum=None, maximum=None):
    require(not isinstance(value, bool), f"{name} 需要有限数值")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise InputError(f"{name} 需要有限数值") from error
    require(math.isfinite(result), f"{name} 需要有限数值")
    require(minimum is None or result >= minimum, f"{name} 不得小于 {minimum}")
    require(maximum is None or result <= maximum, f"{name} 不得大于 {maximum}")
    return result


def rounded(value):
    return round(float(value), 3)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def market(value, label):
    result = text(value, label, 6)
    require(bool(re.fullmatch(r"[A-Z]{2}|GLOBAL", result)), f"{label} 需为两位大写市场代码或 GLOBAL")
    return result


def locale(value, label):
    result = text(value, label, 40)
    require(bool(re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})+", result)), f"{label} 需填写语言与市场，例如 en-US")
    return result


def local_media_path(value, base_dir):
    value = text(value, "file", 1200)
    require("://" not in value and not value.startswith(("\\\\", "//")), "视频须为用户提供的本地文件路径")
    path = Path(value).expanduser()
    path = (path if path.is_absolute() else base_dir / path).resolve()
    require(not str(path).startswith(("\\\\", "//")), "视频路径须解析为本地文件")
    require(path.suffix.lower() in MEDIA_SUFFIXES, "文件扩展名须为受支持的视频格式")
    require(path.is_file() and path.stat().st_size > 0, f"找不到有效本地视频 {path.name}")
    return path


def records(data, base_dir, kind):
    data = obj(data, "media manifest")
    require(type(data.get("version")) is int and data["version"] == 1, "媒体清单 version 必须为 1")
    require(isinstance(data.get("demo"), bool), "媒体清单 demo 必须为布尔值")
    items = indexed(data.get(kind, []), kind)
    require(bool(items), f"媒体清单的 {kind} 不能为空")
    result = []
    for rid, raw in items.items():
        record = dict(raw)
        record["id"] = rid
        record["permission"] = choice(raw.get("permission"), PERMISSIONS, f"{rid}.permission")
        record["source_id"] = identifier(raw.get("source_id"), f"{rid}.source_id")
        record["market"] = market(raw.get("market"), f"{rid}.market")
        record["locale"] = locale(raw.get("locale"), f"{rid}.locale")
        observed = iso_date(raw.get("observed_on"), f"{rid}.observed_on")
        require(observed <= date.today(), f"{rid}.observed_on 晚于当前日期")
        record["observed_on"] = observed.isoformat()
        path = local_media_path(raw.get("file"), Path(base_dir))
        record["file"] = path.name
        record["_path"] = path
        result.append(record)
    return result


def probe_video(path):
    binary = shutil.which("ffprobe")
    require(bool(binary), "需要本地 FFprobe，请使用增强运行环境并配置 FFmpeg")
    try:
        completed = subprocess.run([binary, "-v", "error", "-protocol_whitelist", "file,pipe", "-show_streams", "-show_format", "-of", "json", str(path)],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired as error:
        raise InputError("FFprobe 未能在规定时间内读取视频") from error
    require(completed.returncode == 0, "FFprobe 无法解析本地视频")
    try:
        result = json.loads(completed.stdout)
    except ValueError as error:
        raise InputError("FFprobe 返回元数据无效") from error
    video = next((s for s in result.get("streams", []) if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    require(video is not None, "媒体中无有效视频流")
    audio = next((s for s in result["streams"] if s.get("codec_type") == "audio"), None)
    container = result.get("format", {})
    # Accept actual stored video containers, which excludes remote HLS/playlist inputs.
    format_name = container.get("format_name", "")
    require(bool(set(format_name.split(",")) & {"mp4", "mov", "m4v", "matroska", "webm", "avi"}), "不是受支持的本地视频容器")
    encoded_width = int(video.get("width", 0))
    encoded_height = int(video.get("height", 0))
    require(encoded_width > 0 and encoded_height > 0, "视频尺寸无效")
    rotate = next((s["rotation"] for s in video.get("side_data_list", []) if "rotation" in s),
                  video.get("tags", {}).get("rotate", 0))
    try:
        rotate = int(float(rotate)) % 360
    except (TypeError, ValueError, OverflowError):
        rotate = 0
    width, height = (encoded_height, encoded_width) if rotate in (90, 270) else (encoded_width, encoded_height)
    pixel_shape = video.get("sample_aspect_ratio", "1:1")
    try:
        pixel_ratio = float(Fraction(pixel_shape.replace(":", "/")))
    except (AttributeError, ValueError, ZeroDivisionError):
        pixel_ratio = 1.0
    if not math.isfinite(pixel_ratio) or pixel_ratio <= 0:
        pixel_ratio = 1.0
    display_ratio = width / height * (1 / pixel_ratio if rotate in (90, 270) else pixel_ratio)
    raw_durations = (video.get("duration"), container.get("duration"))
    duration = None
    for candidate in raw_durations:
        try:
            candidate = float(candidate)
        except (TypeError, ValueError):
            continue
        if math.isfinite(candidate) and candidate > 0:
            duration = candidate
            break
    require(duration is not None and rounded(duration) > 0, "媒体缺少有效时长")
    try:
        fps = float(Fraction(video.get("avg_frame_rate", "0/1")))
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {"width": width, "height": height, "encoded_width": encoded_width, "encoded_height": encoded_height,
            "rotation": rotate, "sample_aspect_ratio": pixel_shape, "display_aspect_ratio": rounded(display_ratio),
            "duration": rounded(duration), "fps": rounded(fps),
            "container": format_name, "major_brand": container.get("tags", {}).get("major_brand"), "video_codec": video.get("codec_name", ""),
            "audio_codec": audio.get("codec_name", "") if audio else None, "has_audio": audio is not None,
            "size_bytes": path.stat().st_size}


class MediaEngine:
    def __init__(self, whisper_model):
        self.whisper_model = Path(whisper_model).resolve()
        require((self.whisper_model / "model.bin").is_file(), "缺少完整本地 Whisper 模型 model.bin")
        require((self.whisper_model / "config.json").is_file(), "缺少本地 Whisper 模型 config.json")
        require((self.whisper_model / "tokenizer.json").is_file(), "缺少本地 Whisper tokenizer.json")
        require(any((self.whisper_model / filename).is_file() for filename in ("vocabulary.txt", "vocabulary.json")),
                "缺少本地 Whisper 词汇表")
        try:
            import cv2
            from rapidocr_onnxruntime import RapidOCR
            import scenedetect
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise InputError("缺少本地媒体分析依赖，请配置增强运行环境") from error
        self.cv2 = cv2
        self.scenedetect = scenedetect
        self.ocr_type = RapidOCR
        self.whisper_type = WhisperModel
        self.ocr = None
        self.asr = None

    def cuts(self, path, duration):
        # A cut detector reports candidate boundaries, not creative meaning.
        try:
            from scenedetect import ContentDetector
            scenes = self.scenedetect.detect(str(path), ContentDetector(threshold=27.0, min_scene_len=3),
                                               start_in_scene=True, show_progress=False)
        except Exception as error:
            raise InputError(f"PySceneDetect 无法分析视频镜头边界 ({type(error).__name__})") from error
        boundaries = sorted({rounded(start.seconds) for start, _ in scenes
                             if 0.01 < start.seconds < duration - 0.01})
        return boundaries

    def recognize(self, frame):
        if self.ocr is None:
            self.ocr = self.ocr_type(intra_op_num_threads=2, inter_op_num_threads=1)
        recognized, _ = self.ocr(frame)
        height, width = frame.shape[:2]
        result = []
        for box, content, confidence in recognized or []:
            confidence = float(confidence)
            if not math.isfinite(confidence):
                continue
            if not str(content).strip():
                continue
            coordinates = [[rounded(min(1, max(0, float(x) / width))), rounded(min(1, max(0, float(y) / height)))]
                           for x, y in box]
            result.append({"text": str(content), "confidence": rounded(confidence), "box": coordinates})
        return result

    def transcribe(self, path, metadata):
        if not metadata["has_audio"]:
            return {"status": "no_audio", "language": None, "language_probability": None, "segments": []}
        if self.asr is None:
            self.asr = self.whisper_type(str(self.whisper_model), device="cpu", compute_type="int8", cpu_threads=4,
                                         local_files_only=True)
        segments, info = self.asr.transcribe(str(path), beam_size=3, word_timestamps=True, temperature=0.0,
                                             condition_on_previous_text=False)
        result = []
        for segment in segments:
            start = max(0.0, float(segment.start))
            end = min(metadata["duration"], float(segment.end))
            if end <= start or not segment.text.strip():
                continue
            words = []
            for word in segment.words or []:
                if word.start is None or word.end is None or word.end < word.start:
                    continue
                probability = float(word.probability) if word.probability is not None else None
                words.append({"start": rounded(max(start, word.start)), "end": rounded(min(end, word.end)),
                              "word": word.word.strip(), "probability": rounded(probability) if probability is not None and math.isfinite(probability) else None})
            words = [word for word in words if word["end"] >= word["start"]]
            result.append({"start": rounded(start), "end": rounded(end), "text": segment.text.strip(), "words": words})
        probability = getattr(info, "language_probability", None)
        return {"status": "transcribed" if result else "no_speech_detected", "language": getattr(info, "language", None),
                "language_probability": rounded(probability) if probability is not None else None, "segments": result}


def intervals(cuts, duration):
    points = [0.0, *cuts, duration]
    return [{"start": rounded(start), "end": rounded(end), "duration": rounded(end - start)}
            for start, end in zip(points, points[1:]) if end > start]


def sampling_times(duration, cuts, sample_interval, planned_shots=()):
    sample_interval = finite_number(sample_interval, "sample_interval", 0.25)
    # Bound evenly distributed samples on long inputs; still include actual/planned shot centers.
    interval = max(sample_interval, duration / 120.0)
    timeline = {min(duration - 0.01, point * interval + interval / 2) for point in range(math.ceil(duration / interval))}
    for shot in [*intervals(cuts, duration), *planned_shots]:
        start, end = finite_number(shot["start"], "shot.start", 0), finite_number(shot["end"], "shot.end", 0)
        if end > start and start < duration:
            end = min(end, duration)
            timeline.add(start + (end - start) / 2)
    result = []
    for value in sorted(max(0, min(value, duration - 0.01)) for value in timeline):
        if not result or value - result[-1] >= 0.12:
            result.append(rounded(value))
    return result, rounded(interval)


def sample_video(engine, path, output, rid, metadata, cuts, sample_interval, planned_shots=(), matcher=None):
    cv2 = engine.cv2
    times, actual_interval = sampling_times(metadata["duration"], cuts, sample_interval, planned_shots)
    cap = cv2.VideoCapture(str(path))
    require(cap.isOpened(), "OpenCV 无法打开视频以抽样画面")
    target = output / "frames" / rid
    target.mkdir(parents=True, exist_ok=False)
    frames, errors, recognized_cache = [], [], {}
    try:
        for index, requested in enumerate(times, 1):
            cap.set(cv2.CAP_PROP_POS_MSEC, requested * 1000)
            ok, image = cap.read()
            if not ok or image is None:
                errors.append({"time": requested, "message": "未能解码该时刻画面"})
                continue
            measured = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            plausible = math.isfinite(measured) and 0 <= measured <= metadata["duration"] and abs(measured - requested) <= 0.5
            timestamp = rounded(measured if plausible else requested)
            # The sampled frame is a visual evidence image, not an original media export.
            height, width = image.shape[:2]
            scale = min(1.0, 960 / max(height, width))
            sample = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale)))) if scale < 1 else image
            jpg_ok, encoded = cv2.imencode(".jpg", sample, [cv2.IMWRITE_JPEG_QUALITY, 86])
            require(jpg_ok, "抽样画面无法写为证据图片")
            filename = target / f"{index:04d}.jpg"
            filename.write_bytes(encoded.tobytes())
            digest = hashlib.sha256(sample.tobytes()).hexdigest()
            try:
                if digest not in recognized_cache:
                    recognized_cache[digest] = engine.recognize(sample)
                ocr = recognized_cache[digest]
                ocr_status = "recognized" if ocr else "no_text_detected"
            except Exception as error:
                ocr, ocr_status = [], "failed"
                errors.append({"time": timestamp, "message": f"OCR 运行未完成 ({type(error).__name__})"})
            frame = {"time": timestamp, "requested_time": requested, "time_is_approximate": not plausible,
                     "image": filename.relative_to(output).as_posix(), "width": width, "height": height,
                     "ocr_status": ocr_status, "ocr": ocr}
            if matcher:
                frame["product_match"] = matcher.match(sample, timestamp, planned_shots)
            frames.append(frame)
    finally:
        cap.release()
    require(bool(frames), "视频没有可解码抽样画面")
    return frames, {"requested_interval": sample_interval, "actual_regular_interval": actual_interval,
                    "sample_attempts": len(times), "sampled_frames": len(frames), "errors": errors,
                    "coverage": "规则间隔、检测镜头及策划镜头中间抽样；未执行全帧逐字审核"}


def transcript_or_error(engine, path, metadata):
    try:
        return engine.transcribe(path, metadata)
    except Exception as error:
        return {"status": "failed", "language": None, "language_probability": None,
                "segments": [], "error": f"本地 ASR 运行未完成 ({type(error).__name__})"}


def text_at(transcript, start, end):
    parts = []
    for segment in transcript.get("segments", []):
        words = segment.get("words", [])
        if words:
            parts.extend(w["word"] for w in words if start <= (w["start"] + w["end"]) / 2 < end)
        elif start <= (segment["start"] + segment["end"]) / 2 < end:
            parts.append(segment["text"])
    return " ".join(parts).strip()


def shot_evidence(cuts, metadata, frames, transcript):
    shots = intervals(cuts, metadata["duration"])
    for index, shot in enumerate(shots):
        start, end = shot["start"], shot["end"]
        related = [frame for frame in frames if start <= frame["time"] < end]
        observed_voice = text_at(transcript, start, end)
        texts = list(dict.fromkeys(item["text"] for frame in related for item in frame["ocr"]))
        combined = f"{observed_voice} {' '.join(texts)}".casefold()
        roles = []
        if index == 0:
            roles.append("opening_position")
            if "?" in combined or "？" in combined or bool(re.search(r"\b(how|why|where|problem|tired of|hard to|everywhere)\b|困扰|怎么办|为什么|如何|找不到", combined)):
                roles.append("opening_hook_candidate")
        if index == len(shots) - 1:
            roles.append("closing_position")
            if re.search(r"\b(see|shop|check|explore|learn|details|buy|try|order)\b|详情|查看|了解|购买", combined):
                roles.append("closing_cta_candidate")
        if not roles:
            roles.append("middle_position")
        shot.update(number=index + 1, frames=[frame["image"] for frame in related],
                    transcript=observed_voice, observed_texts=texts, role_candidates=roles)
    return shots


def provenance(record):
    return {key: record[key] for key in ("id", "source_id", "market", "locale", "observed_on", "permission", "file")}


def engine_description(whisper_model):
    versions = {}
    for package in ("scenedetect", "opencv-python", "opencv-python-headless", "rapidocr-onnxruntime", "faster-whisper"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            continue
    return {"metadata": "FFprobe", "cuts": "PySceneDetect ContentDetector", "frames": "OpenCV",
            "asr": "faster-whisper local CPU int8", "ocr": "RapidOCR ONNX local",
            "local_whisper_model": Path(whisper_model).name, "package_versions": versions, "remote_requests": 0}


def reference_profiles(items):
    groups = defaultdict(list)
    for item in items:
        groups[(item["market"], item["locale"])].append(item)
    profiles = []
    for (group_market, group_locale), records_in_group in groups.items():
        unique = list({item["output_sha256"]: item for item in records_in_group}.values())
        durations = [shot["duration"] for item in unique for shot in item["shots"]]
        profiles.append({"market": group_market, "locale": group_locale,
                         "source_ids": list(dict.fromkeys(item["source_id"] for item in records_in_group)),
                         "reference_ids": [item["id"] for item in records_in_group],
                         "observed_reference_count": len(unique), "duplicate_record_count": len(records_in_group) - len(unique),
                         "median_duration": rounded(median(item["metadata"]["duration"] for item in unique)),
                         "median_shot_count": rounded(median(len(item["shots"]) for item in unique)),
                         "median_first_shot_seconds": rounded(median(item["shots"][0]["duration"] for item in unique)),
                         "median_shot_seconds": rounded(median(durations)),
                         "opening_hook_candidate_count": sum("opening_hook_candidate" in item["shots"][0]["role_candidates"] for item in unique),
                         "closing_cta_candidate_count": sum("closing_cta_candidate" in item["shots"][-1]["role_candidates"] for item in unique),
                         "observations": ["采用实际观察所得的镜头数量、时长及位置作为原创分镜的候选节奏。",
                                          "根据本商品已确认事实设计开场、使用展示与结束行动引导，并复核目标网站时间轴。"]})
    return profiles


def analyze_references(data, base_dir: Path, output: Path, whisper_model: Path, *, sample_interval=1.0):
    items = records(data, base_dir, "references")
    sample_interval = finite_number(sample_interval, "sample_interval", 0.25)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    engine = MediaEngine(whisper_model)
    results = []
    for record in items:
        path = record["_path"]
        metadata = probe_video(path)
        digest = sha256_file(path)
        cuts = engine.cuts(path, metadata["duration"])
        frames, sampling = sample_video(engine, path, output, record["id"], metadata, cuts, sample_interval)
        transcript = transcript_or_error(engine, path, metadata)
        require(sha256_file(path) == digest, f"参考视频 {record['id']} 在分析时发生变化")
        results.append({**provenance(record), "metadata": metadata, "output_sha256": digest,
                        "cuts": cuts, "frames": frames, "sampling": sampling, "transcript": transcript,
                        "shots": shot_evidence(cuts, metadata, frames, transcript), "demo": data["demo"]})
    profiles = reference_profiles(results)
    brief = {"version": 1, "kind": "xhs-crossborder-reference-brief", "demo": data["demo"],
             "profiles": profiles, "limits": REFERENCE_LIMITS}
    summary = {"version": 1, "demo": data["demo"], "engine": engine_description(whisper_model),
               "references": results, "profiles": profiles, "limits": REFERENCE_LIMITS}
    write_json(output / "reference_analysis.json", summary)
    write_json(output / "reference-brief.json", brief)
    lines = ["# 参考视频结构分析", "", "模拟素材演练" if data["demo"] else "授权本地参考素材分析", ""]
    for result in results:
        meta = result["metadata"]
        lines.extend([f"## {result['id']} · {result['market']} · {result['locale']}", "",
                      f"来源 `{result['source_id']}` · 权限 `{result['permission']}` · {result['observed_on']}",
                      f"实际尺寸 {meta['width']}×{meta['height']}，时长 {meta['duration']} 秒；检测到 {len(result['cuts'])} 个候选切点。",
                      f"抽样画面 {len(result['frames'])} 张，语音状态 {result['transcript']['status']}，OCR 失败/抽样缺项 {len(result['sampling']['errors'])} 项。", ""])
        for shot in result["shots"]:
            lines.extend([f"- {shot['number']}号镜头 {shot['start']}–{shot['end']} 秒，位置/功能候选 {', '.join(shot['role_candidates'])}。"])
            if shot["frames"]:
                lines.append(f"  [画面证据]({shot['frames'][0]})")
        lines.append("")
    lines.extend(["## 原创结构简报", "", "统计按市场与语言分离，重复媒体内容仅计一次。机器可读文件为 `reference-brief.json`。", ""])
    for profile in profiles:
        lines.append(f"- {profile['market']}/{profile['locale']} · {profile['observed_reference_count']} 份独立媒体 · 镜头数中位数 {profile['median_shot_count']} · 首镜头 {profile['median_first_shot_seconds']} 秒。")
    lines.extend(["", "## 证据用途", "", *["- " + value for value in REFERENCE_LIMITS], ""])
    (output / "参考视频结构分析.md").write_text("\n".join(lines), encoding="utf-8")
    return summary


def normalized_words(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.findall(r"[^\W_]+", value, flags=re.UNICODE)


def compact_text(value):
    return "".join(normalized_words(value))


def text_match(expected, observed):
    e, o = compact_text(expected), compact_text(observed)
    if not e or not o:
        return 0.0
    if e in o:
        return 1.0
    return rounded(SequenceMatcher(None, e, o, autojunk=False).ratio())


def phrase_match(phrase, observed):
    wanted = normalized_words(phrase)
    found = normalized_words(observed)
    if not wanted:
        return False
    if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", phrase):
        return "".join(wanted) in "".join(found)
    return any(found[i:i + len(wanted)] == wanted for i in range(len(found) - len(wanted) + 1))


def time_info(start, end=None):
    return {"start": rounded(start), "end": rounded(start if end is None else end)}


def issue(code, severity, message, timestamp=None, **evidence):
    result = {"code": code, "severity": severity, "message": message, **evidence}
    if timestamp is not None:
        result["time"] = timestamp
    return result


def review_context(record, plan, plan_dir):
    product = obj(plan.get("product"), "plan.product")
    variants = indexed(plan.get("variants", []), "plan.variants")
    vid = identifier(record.get("variant_id"), f"{record['id']}.variant_id")
    record["variant_id"] = vid
    require(vid in variants, f"找不到策划版本 {vid}")
    variant = variants[vid]
    require(variant.get("status") in ("pending_review", "exploratory") and variant.get("handoff"),
            f"策划版本 {vid} 缺少可交接的商品及素材依据")
    require(plan["campaign"]["market"] == record["market"] and variant["locale"] == record["locale"],
            f"{record['id']} 的市场与语言须对应策划版本 {vid}")
    record["target_resolution"] = choice(record.get("target_resolution", "768P"),
                                         ("480P", "768P", "2K"), "target_resolution")
    facts = indexed(product.get("facts", []), "plan.product.facts")
    watchlist = []
    for watch in array(record.get("watchlist", []), f"{record['id']}.watchlist"):
        watch = obj(watch, "watchlist")
        fid = identifier(watch.get("fact_id"), "watchlist.fact_id")
        require(fid in facts and facts[fid].get("supported") is False,
                f"watchlist 只允许关联已登记的未确认商品事实 {fid}")
        phrases = [text(phrase, "watchlist.phrase", 120) for phrase in array(watch.get("phrases"), "watchlist.phrases")]
        require(bool(phrases) and all(compact_text(p) for p in phrases), "watchlist.phrases 须含可匹配的文字")
        watchlist.append({"fact_id": fid, "fact_statement": facts[fid].get("statement", ""), "phrases": phrases})
    area = None
    if record.get("safe_area") is not None:
        raw = obj(record["safe_area"], "safe_area")
        area = {side: finite_number(raw.get(side), f"safe_area.{side}", 0, 1)
                for side in ("left", "top", "right", "bottom")}
        require(area["left"] < area["right"] and area["top"] < area["bottom"], "safe_area 矩形坐标顺序无效")
    canonical_assets = indexed(product.get("assets", []), "plan.product.assets")
    materials_dir = (Path(plan_dir) / "video-studio" / "materials").resolve()
    product_paths = {}
    for selected in array(variant.get("assets", []), "plan.variant.assets"):
        aid = identifier(obj(selected, "asset").get("id"), "asset.id")
        require(aid in canonical_assets, f"策划素材 {aid} 缺少商品记录")
        asset = canonical_assets[aid]
        require(asset.get("usable") and asset.get("rights") in ("owned", "licensed"), f"素材 {aid} 缺少已记录生成使用权")
        handoff = Path(text(asset.get("handoff_file"), "asset.handoff_file", 1000))
        path = (Path(plan_dir) / "video-studio" / handoff).resolve()
        require(not handoff.is_absolute() and materials_dir in path.parents and path.is_file(), f"素材 {aid} 缺少计划输出中的合法交接图片")
        require(sha256_file(path) == asset.get("sha256"), f"素材 {aid} 与策划 SHA-256 不符，请重新生成计划")
        if asset["role"] in ("main", "detail"):
            product_paths[aid] = path
    require(bool(product_paths), "策划版本缺少可核对的已授权商品主图或细节图")
    shots = array(variant.get("shots"), "plan.variant.shots")
    require(bool(shots), "策划版本缺少时序分镜")
    duration = finite_number(variant.get("duration"), "plan.variant.duration", 0.001)
    cursor = 0.0
    for index, shot in enumerate(shots, 1):
        shot = obj(shot, "shot")
        start = finite_number(shot.get("start"), f"shot {index}.start", 0)
        end = finite_number(shot.get("end"), f"shot {index}.end", 0)
        require(abs(start - cursor) < 1e-6 and end > start and end <= duration, "策划分镜时间轴不连续")
        cursor = end
    require(abs(cursor - duration) < 1e-6, "策划分镜未覆盖目标时长")
    ratio = text(variant.get("ratio"), "plan.variant.ratio", 15)
    require(bool(re.fullmatch(r"[1-9]\d*:[1-9]\d*", ratio)), "策划目标画幅格式无效")
    watched_facts = {entry["fact_id"] for entry in watchlist}
    unwatched_facts = [fid for fid, fact in facts.items() if fact.get("supported") is False and fid not in watched_facts]
    return variant, watchlist, area, product_paths, unwatched_facts


class ProductMatcher:
    """Conservative visual candidates: multi-scale reference patch matching plus color similarity.

    Good scores are evidence for inspection, not an object identity/classification claim.
    The matcher intentionally avoids a one-click approval even for an exact reference image.
    """

    def __init__(self, engine, paths):
        import numpy as np
        self.cv2, self.np, self.paths = engine.cv2, np, paths
        self.references = {}
        self.patch_cache = {}
        for aid, path in paths.items():
            image = self.cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), self.cv2.IMREAD_COLOR)
            require(image is not None, f"商品图 {aid} 无法解码")
            self.references[aid] = image

    def scaled_patches(self, aid, frame_width, frame_height):
        key = (aid, frame_width, frame_height)
        if key in self.patch_cache:
            return self.patch_cache[key]
        cv2, image = self.cv2, self.references[aid]
        height, width = image.shape[:2]
        max_width = min(frame_width, int(frame_height * width / height))
        candidates = []
        for fraction in (0.25, 0.35, 0.45, 0.55, 0.65, 0.72, 0.78, 0.83, 0.88, 0.9, 0.94, 0.97, 1.0):
            new_width = max(1, int(max_width * fraction))
            new_height = max(1, int(new_width * height / width))
            if new_width < 26 or new_height < 26 or new_height > frame_height:
                continue
            patch = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
            if float(gray.std()) < 8:
                continue
            candidates.append((patch, gray))
        self.patch_cache[key] = candidates
        return candidates

    def match(self, frame, timestamp, shots):
        cv2, np = self.cv2, self.np
        selected = next((s for s in shots if float(s["start"]) <= timestamp < float(s["end"])), None)
        choices = [aid for aid in selected.get("asset_ids", []) if aid in self.references] if selected else []
        choices = choices or list(self.references)
        height, width = frame.shape[:2]
        scale = min(1.0, 420 / max(height, width))
        frame = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)
        height, width = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        best = None
        for aid in choices:
            for patch, template in self.scaled_patches(aid, width, height):
                response = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
                _, correlation, _, location = cv2.minMaxLoc(response)
                if not math.isfinite(correlation):
                    continue
                x, y = location
                ph, pw = template.shape
                subimage = frame[y:y + ph, x:x + pw]
                patch_error = float(np.mean(cv2.absdiff(patch, subimage))) / 255
                color_similarity = max(0.0, 1.0 - patch_error)
                # A color or structural change reduces the candidate score.
                score = max(0.0, correlation) * color_similarity
                if best is None or score > best["score"]:
                    best = {"asset_id": aid, "score": score, "correlation": correlation,
                            "color_similarity": color_similarity,
                            "box": [rounded(x / width), rounded(y / height), rounded((x + pw) / width), rounded((y + ph) / height)]}
        if best is None:
            return {"time": timestamp, "status": "needs_review", "candidate": None,
                    "reason": "授权参考图或画面缺少可匹配纹理"}
        for key in ("score", "correlation", "color_similarity"):
            best[key] = rounded(best[key])
        return {"time": timestamp, "status": "similar_candidate" if best["score"] >= 0.80 else "needs_review",
                "candidate": best, "reason": "多尺度参考图与局部画面结构/颜色近似度；不同角度、裁切和遮挡可能降低得分，需人工核验"}


def check_format(record, metadata, variant):
    issues = []
    brand = (metadata.get("major_brand") or "").strip().casefold()
    if (Path(record["file"]).suffix.lower() != ".mp4" or "mp4" not in metadata["container"].split(",")
            or brand.startswith(("qt", "3g", "mj2", "m4a"))):
        issues.append(issue("format_container", "blocking", "网站成片核验要求 MP4 容器"))
    if abs(metadata["duration"] - float(variant["duration"])) > 0.5:
        issues.append(issue("format_duration", "blocking", f"实际 {metadata['duration']} 秒与策划 {variant['duration']} 秒偏差超过 0.5 秒"))
    numerator, denominator = [int(value) for value in variant["ratio"].split(":")]
    if abs(metadata["display_aspect_ratio"] / (numerator / denominator) - 1) > 0.02:
        issues.append(issue("format_ratio", "blocking", f"实际 {metadata['width']}×{metadata['height']}（显示宽高比 {metadata['display_aspect_ratio']}）与策划画幅 {variant['ratio']} 偏差超过 2%"))
    tier = record.get("target_resolution", "768P")
    width, height = metadata["width"], metadata["height"]
    # Match the current website worker/core.js inspection thresholds.
    resolution_passed = max(width, height) >= 1900 if tier == "2K" else min(width, height) >= (640 if tier == "768P" else 400)
    if not resolution_passed:
        issues.append(issue("format_resolution", "blocking", f"实际 {width}×{height} 未达网站 {tier} 制作档位尺寸下限"))
    return issues


def check_watchlist(frames, transcript, watchlist):
    def observed_subtitles(frame, phrase):
        items = frame["ocr"]
        matching = next((item for item in items if phrase_match(phrase, item["text"])), None)
        if matching is not None:
            return matching
        # OCR may split one subtitle into neighboring boxes. Retain both boxes as evidence.
        for first, second in zip(items, items[1:]):
            combined = f"{first['text']} {second['text']}"
            if phrase_match(phrase, combined):
                points = first["box"] + second["box"]
                left, top = min(p[0] for p in points), min(p[1] for p in points)
                right, bottom = max(p[0] for p in points), max(p[1] for p in points)
                return {"text": combined, "confidence": min(first["confidence"], second["confidence"]),
                        "box": [[left, top], [right, top], [right, bottom], [left, bottom]]}
        return None

    issues = []
    for entry in watchlist:
        for phrase in entry["phrases"]:
            asr_hits = [s for s in transcript["segments"] if phrase_match(phrase, s["text"])]
            if not asr_hits:
                for first, second in zip(transcript["segments"], transcript["segments"][1:]):
                    combined = f"{first['text']} {second['text']}"
                    if second["start"] - first["end"] <= 0.6 and phrase_match(phrase, combined):
                        asr_hits.append({"start": first["start"], "end": second["end"], "text": combined})
            if asr_hits:
                first = asr_hits[0]
                issues.append(issue("unconfirmed_claim", "blocking", f"语音命中未确认事实 {entry['fact_id']} 的观察词 {phrase}",
                                    time_info(first["start"], first["end"]), fact_id=entry["fact_id"],
                                    evidence={"channel": "asr", "phrase": phrase, "observed_text": first["text"], "hits": len(asr_hits),
                                              "fact_statement": entry.get("fact_statement", "")}))
            ocr_hits = []
            for frame in frames:
                item = observed_subtitles(frame, phrase)
                if item is not None:
                    ocr_hits.append((frame, item))
            if ocr_hits:
                frame, item = ocr_hits[0]
                issues.append(issue("unconfirmed_claim", "blocking", f"画面文字命中未确认事实 {entry['fact_id']} 的观察词 {phrase}",
                                    time_info(frame["time"]), fact_id=entry["fact_id"],
                                    evidence={"channel": "ocr", "phrase": phrase, "observed_text": item["text"],
                                              "confidence": item["confidence"], "image": frame["image"], "box": item["box"],
                                              "hits": len(ocr_hits), "fact_statement": entry.get("fact_statement", "")}))
    return issues


def check_overlays_and_voice(shots, frames, transcript):
    overlays, voices, issues = [], [], []
    for index, shot in enumerate(shots, 1):
        start, end = float(shot["start"]), float(shot["end"])
        voice = shot.get("voice", "").strip()
        actual = text_at(transcript, start, end)
        score = text_match(voice, actual) if voice else None
        if not voice and not actual:
            status = "not_expected"
        elif voice and transcript["status"] == "transcribed" and score >= 0.8:
            status = "observed_candidate"
        else:
            status = "needs_review"
        voices.append({"shot": index, "start": start, "end": end, "expected": voice,
                       "observed": actual, "text_similarity": score, "status": status})
        if status == "needs_review":
            issues.append(issue("voice_unverified", "review", f"第 {index} 镜头语音与预期内容需人工核对", time_info(start, end),
                                evidence={"expected": voice, "observed": actual, "asr_status": transcript["status"]}))

        overlay = shot.get("overlay", "").strip()
        best_score, best_text, best_frame = 0.0, "", None
        for frame in frames:
            if not start <= frame["time"] < end or not frame["ocr"]:
                continue
            literals = [item["text"] for item in frame["ocr"]]
            for value in [*literals, " ".join(literals)]:
                measured = text_match(overlay, value)
                if measured > best_score:
                    best_score, best_text, best_frame = measured, value, frame["image"]
        status = "not_expected" if not overlay else "observed_candidate" if best_score >= 0.8 else "needs_review"
        overlays.append({"shot": index, "start": start, "end": end, "expected": overlay, "observed": best_text,
                         "text_similarity": best_score if overlay else None, "frame": best_frame, "status": status})
        if status == "needs_review":
            issues.append(issue("overlay_unverified", "review", f"第 {index} 镜头策划字幕未被抽样 OCR 充分核对", time_info(start, end),
                                evidence={"expected": overlay, "observed": best_text, "image": best_frame}))
    return overlays, voices, issues


def check_safe_area(frames, area):
    if area is None:
        return []
    hits = {}
    for frame in frames:
        for item in frame["ocr"]:
            if item["confidence"] < 0.5 or not item["box"]:
                continue
            if any(x < area["left"] or x > area["right"] or y < area["top"] or y > area["bottom"] for x, y in item["box"]):
                hits.setdefault(compact_text(item["text"]), (frame, item))
    return [issue("safe_area", "review", "检测文字候选超出所填安全区，需核对真实版位及文字用途", time_info(frame["time"]),
                  evidence={"observed_text": item["text"], "image": frame["image"], "box": item["box"], "area": area})
            for frame, item in hits.values()]


def review_note(record, metadata, issues, status):
    status_text = "暂停交付并核对拦截证据" if status == "blocked" else "等待人工验收"
    lines = [f"本地媒体核验 {record['variant_id']} · {record['id']} · {status_text}"]
    if metadata:
        lines.append(f"实测 {metadata['width']}×{metadata['height']}，{metadata['duration']} 秒。")
    if issues:
        visual_codes = {"safe_area", "product_visual_candidate"}
        ranked = sorted(issues, key=lambda i: (i["severity"] != "blocking", i["code"] not in visual_codes))
        selected, seen = [], set()
        for item in ranked:
            if item["code"] == "unconfirmed_claim":
                key = (item.get("fact_id"), item.get("evidence", {}).get("channel"))
                if key in seen:
                    continue
                seen.add(key)
            selected.append(item)
        for item in selected[:5]:
            at = f"（{item['time']['start']} 秒）" if "time" in item else ""
            lines.append(f"{'拦截' if item['severity'] == 'blocking' else '待核对'} · {item['message']}{at}")
        remaining = len(issues) - min(5, len(selected))
        if remaining:
            lines.append(f"其余 {remaining} 项见核验报告。")
    else:
        lines.append("抽样检查暂未发现列入清单的拦截问题。")
    lines.append("商品真实性、实际声音及字幕需结合已确认事实和原片人工验收；未自动通过。")
    note = "\n".join(lines)
    if len(note.encode("utf-16-le")) // 2 > 800:
        note = note.encode("utf-16-le")[:1550].decode("utf-16-le", errors="ignore") + "…完整事项见核验报告。"
    return note


def review_videos(data, base_dir: Path, plan, plan_dir: Path, output: Path, whisper_model: Path, *, sample_interval=1.0):
    items = records(data, base_dir, "reviews")
    sample_interval = finite_number(sample_interval, "sample_interval", 0.25)
    plan = obj(plan, "plan summary")
    require(plan.get("version") == 1 and isinstance(plan.get("demo"), bool) and plan["demo"] == data["demo"],
            "策划与核验的模拟/真实数据标记必须一致")
    contexts = {record["id"]: review_context(record, plan, plan_dir) for record in items}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    engine = MediaEngine(whisper_model)
    results = []
    for record in items:
        variant, watchlist, area, product_paths, unwatched_facts = contexts[record["id"]]
        digest = sha256_file(record["_path"])
        metadata = None
        cuts, shots, frames, overlays, voices, matches = [], [], [], [], [], []
        transcript = {"status": "not_analyzed", "segments": []}
        sampling = {}
        issues = []
        if unwatched_facts:
            issues.append(issue("watchlist_incomplete", "review", "部分未确认商品事实尚未填写语音或画面观察词，需人工逐项核验",
                                evidence={"unwatched_fact_ids": unwatched_facts}))
        try:
            metadata = probe_video(record["_path"])
        except InputError as error:
            issues.append(issue("format_invalid", "blocking", str(error)))
        if metadata is not None:
            issues.extend(check_format(record, metadata, variant))
            try:
                cuts = engine.cuts(record["_path"], metadata["duration"])
            except InputError as error:
                issues.append(issue("cuts_incomplete", "review", str(error)))
            matcher = ProductMatcher(engine, product_paths)
            try:
                frames, sampling = sample_video(engine, record["_path"], output, record["id"], metadata, cuts,
                                                sample_interval, variant["shots"], matcher)
            except InputError as error:
                sampling = {"errors": [{"message": str(error)}]}
            transcript = transcript_or_error(engine, record["_path"], metadata)
            shots = shot_evidence(cuts, metadata, frames, transcript)
            issues.extend(check_watchlist(frames, transcript, watchlist))
            issues.extend(check_safe_area(frames, area))
            overlays, voices, alignment_issues = check_overlays_and_voice(variant["shots"], frames, transcript)
            issues.extend(alignment_issues)
            matches = [frame["product_match"] for frame in frames]
            product_review = [frame for frame in frames if frame["product_match"]["status"] == "needs_review"]
            if product_review:
                first = product_review[0]
                issues.append(issue("product_visual_candidate", "review", f"{len(product_review)} 张抽样画面缺少充分商品图近似候选，需核对商品外观或素材角度",
                                    time_info(first["time"]), evidence={"image": first["image"], "candidate": first["product_match"]["candidate"],
                                                                       "sample_times": [f["time"] for f in product_review]}))
            expected_language = variant["locale"].split("-")[0]
            observed_language = transcript.get("language")
            probability = transcript.get("language_probability")
            if observed_language and observed_language != expected_language and probability is not None and probability >= 0.65:
                issues.append(issue("locale_candidate", "review", f"ASR 语言候选 {observed_language} 与策划语言 {expected_language} 不一致，待人工确认"))
            if transcript["status"] == "failed":
                issues.append(issue("asr_incomplete", "review", transcript["error"]))
            if sampling["errors"]:
                issues.append(issue("sampling_incomplete", "review", f"画面抽样或 OCR 有 {len(sampling['errors'])} 项缺口"))
        require(sha256_file(record["_path"]) == digest, f"成片 {record['id']} 在核验时发生变化")
        status = "blocked" if any(item["severity"] == "blocking" for item in issues) else "human_review"
        note = review_note(record, metadata, issues, status)
        bridge = {"kind": "xhs-crossborder-review", "version": 1, "variant_id": variant["id"],
                  "sku": plan["product"]["sku"], "output_sha256": digest, "status": status,
                  "note": note, "issues": issues}
        if variant.get("creative_id") is not None:
            bridge["creative_id"] = variant["creative_id"]
        review_file = f"{record['id']}_studio-review.json"
        write_json(output / review_file, bridge)
        (output / f"{record['id']}_验收备注.txt").write_text(note + "\n", encoding="utf-8")
        candidate_count = sum(match["status"] == "similar_candidate" for match in matches)
        results.append({**provenance(record), **bridge, "demo": data["demo"], "metadata": metadata,
                        "target_resolution": record["target_resolution"],
                        "cuts": cuts, "shots": shots, "frames": frames, "sampling": sampling, "transcript": transcript,
                        "product_match": {"method": "OpenCV 多尺度参考图结构与颜色近似候选", "samples": matches,
                                          "candidate_count": candidate_count, "sample_count": len(matches),
                                          "needs_review_count": len(matches) - candidate_count,
                                          "threshold": 0.8, "limits": "不同角度、背景、遮挡及分辨率可影响得分；不是商品身份认定或自动放行依据"},
                        "voice_checks": voices, "overlay_checks": overlays, "watchlist": watchlist, "safe_area": area,
                        "review_file": review_file})
    summary = {"version": 1, "demo": data["demo"], "engine": engine_description(whisper_model), "reviews": results,
               "limits": ["拦截命中表示暂停交付并复核，不自动判定违法。", "无拦截只表示已执行所列抽样，所有成片需要人工验收。",
                          "抽样 OCR/语音转写及模板近似存在漏检和误检，安全区按输入目标版位判断。"]}
    write_json(output / "review_summary.json", summary)
    lines = ["# 成片质量核验", "", "模拟素材演练" if data["demo"] else "用户授权成片的本地证据核验", ""]
    for result in results:
        lines.extend([f"## {result['id']} · 策划 {result['variant_id']}", "", result["note"], "",
                      f"- 成片 SHA-256 `{result['output_sha256']}`", f"- [网站核验文件]({result['review_file']})", ""])
        lines.extend(f"- `{entry['code']}` · {entry['severity']} · {entry['message']}" +
                     (f" · [证据画面]({entry['evidence']['image']})" if entry.get("evidence", {}).get("image") else "")
                     for entry in result["issues"])
        lines.append("")
    lines.extend(["## 人工验收范围", "", *["- " + value for value in summary["limits"]], ""])
    (output / "成片质量核验.md").write_text("\n".join(lines), encoding="utf-8")
    return summary
