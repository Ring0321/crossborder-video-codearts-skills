"""Check a v4 review report against an exact local video and known identity."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def check(report, video, sku, creative_id=None):
    if report.get("kind") != "xhs-crossborder-review" or report.get("version") != 1:
        raise ValueError("unsupported review report kind/version")
    if report.get("status") not in {"human_review", "blocked"}:
        raise ValueError("unsupported review status")
    if report.get("sku") != sku:
        raise ValueError("SKU does not match")
    if creative_id is not None and report.get("creative_id") != creative_id:
        raise ValueError("creative ID does not match")
    expected = report.get("output_sha256", "")
    if not isinstance(expected, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected):
        raise ValueError("invalid output SHA-256")
    with video.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected.lower():
        raise ValueError("video SHA-256 does not match")
    return {"identity_matched": True, "sku": sku, "creative_id_checked": creative_id is not None,
            "output_sha256": actual, "status": report["status"],
            "eligible_for_human_review": report["status"] == "human_review"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("video", type=Path)
    parser.add_argument("--sku", required=True)
    parser.add_argument("--creative-id")
    args = parser.parse_args()
    try:
        result = check(json.loads(args.report.read_text(encoding="utf-8-sig")), args.video, args.sku, args.creative_id)
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

