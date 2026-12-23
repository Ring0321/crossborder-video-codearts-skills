"""Check confirmed product facts and rights-scoped local media hashes."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def need(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items, label):
    result = {}
    for row in items:
        identity = row.get("id")
        need(isinstance(identity, str) and identity and identity not in result, f"invalid or duplicate {label} ID")
        result[identity] = row
    return result


def sha256_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def image_signature(path):
    with path.open("rb") as stream:
        header = stream.read(12)
    if path.suffix.lower() == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        return header.startswith(b"\xff\xd8\xff")
    if path.suffix.lower() == ".webp":
        return header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return False


def check(data, base):
    need(data.get("version") == 1 and type(data.get("demo")) is bool, "version=1 and demo boolean required")
    need(isinstance(data.get("sku"), str) and data["sku"].strip(), "SKU required")
    sources = unique(data["sources"], "source")
    for row in sources.values():
        need(isinstance(row.get("locator"), str) and row["locator"].strip(), "source locator required")

    def source_ids(row, identity):
        ids = row.get("source_ids")
        need(isinstance(ids, list) and ids and all(s in sources for s in ids),
             f"{identity}: missing or unknown source")

    usable, unconfirmed, assets, withheld = [], [], [], []
    for identity, row in unique(data["facts"], "fact").items():
        need(type(row.get("confirmed")) is bool and isinstance(row.get("statement"), str)
             and row["statement"].strip(), f"{identity}: incomplete fact")
        source_ids(row, identity)
        target = usable if row["confirmed"] else unconfirmed
        target.append({"id": identity, "statement": row["statement"], "source_ids": row["source_ids"]})

    base = base.resolve()
    for identity, row in unique(data["assets"], "asset").items():
        need(row.get("role") in {"main", "detail", "scene", "reference"}, f"{identity}: invalid asset role")
        need(row.get("rights") in {"owned", "authorized", "licensed", "reference_only", "unknown"},
             f"{identity}: invalid rights")
        source_ids(row, identity)
        if row["role"] == "reference" or row["rights"] not in {"owned", "authorized", "licensed"}:
            withheld.append(identity)
            continue
        relative = Path(row["file"])
        need(not relative.is_absolute(), f"{identity}: asset path must be relative to manifest")
        path = (base / relative).resolve()
        need(path.is_relative_to(base) and path.is_file(), f"{identity}: missing or unsafe file")
        need(path.stat().st_size > 0, f"{identity}: empty file")
        need(image_signature(path), f"{identity}: unsupported or mislabeled image")
        digest = sha256_file(path)
        if "sha256" in row:
            supplied = row["sha256"]
            need(isinstance(supplied, str) and re.fullmatch(r"[a-fA-F0-9]{64}", supplied)
                 and supplied.lower() == digest, f"{identity}: SHA-256 mismatch")
        assets.append({"id": identity, "role": row["role"], "file": relative.as_posix(),
                       "sha256": digest, "rights": row["rights"], "source_ids": row["source_ids"]})
    need(any(item["role"] == "main" for item in assets), "authorized main asset required")
    return {"sku": data["sku"], "demo": data["demo"], "confirmed_facts": usable, "unconfirmed_facts": unconfirmed,
            "usable_assets": assets, "withheld_assets": withheld}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"))
        result = check(data, args.input.parent)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

