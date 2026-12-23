"""Validate an example collaboration event trace without changing application data."""
import argparse
import json
import re
from pathlib import Path


RULES = {
    ("draft", "edit"): ("planner", "draft"),
    ("draft", "submit"): ("planner", "assigned"),
    ("assigned", "start"): ("creator", "producing"),
    ("producing", "sample_ready"): ("creator", "awaiting_review"),
    ("awaiting_review", "approve"): ("reviewer", "approved"),
    ("awaiting_review", "reject"): ("reviewer", "producing"),
    ("approved", "deliver"): ("creator", "delivered"),
}


def check(data):
    if data.get("version") != 1:
        raise ValueError("unsupported event schema")
    status, version, digest = "draft", 0, None
    for index, event in enumerate(data["events"], 1):
        if event.get("expected_version") != version:
            raise ValueError(f"event {index}: stale version")
        action = event.get("action")
        rule = RULES.get((status, action))
        if rule is None or event.get("role") != rule[0]:
            raise ValueError(f"event {index}: role or state not allowed")
        if action == "sample_ready":
            candidate = event.get("output_sha256")
            if not isinstance(candidate, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", candidate):
                raise ValueError(f"event {index}: sample hash required")
            digest = candidate.lower()
        if action in {"approve", "deliver"} and event.get("output_sha256") != digest:
            raise ValueError(f"event {index}: different sample hash")
        if action == "reject":
            digest = None
        status = rule[1]
        version += 1
    return {"status": status, "version": version, "output_sha256": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(check(json.loads(args.input.read_text(encoding="utf-8-sig"))), indent=2))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

