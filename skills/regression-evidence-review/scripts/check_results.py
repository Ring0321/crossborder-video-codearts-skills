"""Check required test outcomes against observed evidence and declared coverage."""
import argparse
import json
from pathlib import Path


def indexed(items, key):
    result = {}
    for item in items:
        name = item.get(key)
        if not isinstance(name, str) or not name or name in result:
            raise ValueError(f"missing or duplicate {key}")
        result[name] = item
    return result


def check(data):
    if data.get("version") != 1:
        raise ValueError("unsupported results schema")
    cases = indexed(data["cases"], "id")
    observed = indexed(data["results"], "case_id")
    if not cases or observed.keys() - cases.keys():
        raise ValueError("empty cases or unknown result IDs")
    problems, passed, counts = [], [], {}
    for case_id, case in cases.items():
        if type(case.get("required")) is not bool:
            raise ValueError(f"{case_id}: required must be boolean")
        result = observed.get(case_id, {})
        status = result.get("status", "missing")
        if status not in {"passed", "failed", "skipped", "not_run", "missing"}:
            raise ValueError(f"{case_id}: invalid result status")
        counts[status] = counts.get(status, 0) + 1
        reasons = []
        if status != "passed":
            reasons.append(status)
        if result.get("executed") is not True:
            reasons.append("execution unverified")
        if not isinstance(result.get("evidence"), str) or not result["evidence"].strip():
            reasons.append("no evidence reference")
        for field in ("environment", "input_type"):
            if field in case and result.get(field) != case[field]:
                reasons.append(f"{field} mismatch")
        if reasons:
            problems.append({"id": case_id, "required": case["required"], "reasons": reasons})
        else:
            passed.append(case_id)
    required_count = sum(case["required"] for case in cases.values())
    if required_count == 0:
        raise ValueError("at least one required acceptance case needed")
    return {"ready": not any(item["required"] for item in problems), "cases": len(cases),
            "required": required_count, "verified_passed": passed, "status_counts": counts, "gaps": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        result = check(json.loads(args.input.read_text(encoding="utf-8-sig")))
    except (OSError, TypeError, ValueError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

