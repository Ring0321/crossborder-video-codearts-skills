"""Inspect a Python/FFmpeg environment and optionally exercise local models."""
import argparse
import importlib
import importlib.metadata
import json
import shutil
import subprocess
import sys
from pathlib import Path


PACKAGES = {
    "fastembed": "fastembed",
    "scenedetect": "scenedetect",
    "cv2": "opencv-python",
    "rapidocr_onnxruntime": "rapidocr-onnxruntime",
    "faster_whisper": "faster-whisper",
    "statsmodels": "statsmodels",
    "av": "av",
    "onnxruntime": "onnxruntime",
    "numpy": "numpy",
    "huggingface_hub": "huggingface-hub",
}


def inspect(runtime):
    packages = {}
    for module, distribution in PACKAGES.items():
        try:
            importlib.import_module(module)
            packages[module] = {"imported": True, "version": importlib.metadata.version(distribution)}
        except Exception as error:
            packages[module] = {"imported": False, "error_type": type(error).__name__}
    programs = {}
    for program in ("ffmpeg", "ffprobe"):
        executable = shutil.which(program)
        if executable:
            result = subprocess.run([executable, "-version"], capture_output=True, text=True, timeout=15)
            programs[program] = {"available": result.returncode == 0,
                                 "version": result.stdout.splitlines()[0] if result.stdout else None}
        else:
            programs[program] = {"available": False}
    embed = runtime / "models" / "fastembed"
    voice = runtime / "models" / "whisper-tiny"
    models = {
        "embedding_files": any(file.is_file() and file.stat().st_size for file in embed.rglob("*.onnx")),
        "whisper_files": all((voice / name).is_file() and (voice / name).stat().st_size > 0
                             for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")),
    }
    ready = all(result["imported"] for result in packages.values()) and all(
        result["available"] for result in programs.values()) and all(models.values())
    return {"python": sys.version.split()[0], "packages": packages, "programs": programs,
            "model_files": models, "ready": ready}


def smoke(runtime, media):
    from fastembed import TextEmbedding
    from faster_whisper import WhisperModel

    vectors = TextEmbedding(model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                            cache_dir=str(runtime / "models" / "fastembed"),
                            threads=2, cuda=False, local_files_only=True)
    values = list(vectors.embed(["旅行收纳", "travel organizer"]))
    if len(values) != 2 or len(values[0]) != 384 or len(values[1]) != 384:
        raise ValueError("unexpected embedding output")
    del vectors
    whisper = WhisperModel(str(runtime / "models" / "whisper-tiny"), device="cpu",
                           compute_type="int8", cpu_threads=2, local_files_only=True)
    segments, info = whisper.transcribe(str(media), beam_size=1)
    actual_segments = list(segments)
    return {"embedding_vectors": len(values), "embedding_dimensions": len(values[0]),
            "asr_segments": len(actual_segments), "asr_language": info.language}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--media", type=Path)
    args = parser.parse_args()
    result = inspect(args.runtime.resolve())
    if args.smoke:
        if not args.media or not args.media.is_file():
            parser.error("--smoke requires a local --media file")
        if not result["ready"]:
            result["smoke_error"] = "environment not ready"
        else:
            try:
                result["smoke"] = smoke(args.runtime.resolve(), args.media.resolve())
            except Exception as error:
                result["smoke_error"] = f"{type(error).__name__}: {error}"
                result["ready"] = False
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 2


if __name__ == "__main__":
    sys.exit(main())

