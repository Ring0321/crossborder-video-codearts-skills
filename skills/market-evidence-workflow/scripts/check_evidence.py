"""Validate evidence identities, provenance, and confirmed relations."""
import argparse
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path


def required(condition, message):
    if not condition:
        raise ValueError(message)


def check(data):
    required(data.get("version") == 1 and type(data.get("demo")) is bool,
             "version=1 and demo boolean required")
    observations = {}
    sources = defaultdict(list)
    permissions = {"owned", "authorized", "public_reference", "user_provided", "unknown"}
    for row in data["observations"]:
        key = row.get("id")
        required(isinstance(key, str) and key and key not in observations, "invalid or duplicate observation ID")
        market = row.get("market", "")
        required(isinstance(market, str) and re.fullmatch(r"[A-Z]{2}", market), f"{key}: invalid market")
        required(row.get("permission") in permissions, f"{key}: unknown permission value")
        required(row.get("kind") in {"domestic_anchor", "market_observation"}, f"{key}: invalid observation kind")
        required(row["kind"] != "domestic_anchor" or market == "CN", f"{key}: domestic anchor must be CN")
        date.fromisoformat(row["observed_on"])
        locator = row.get("locator")
        required(isinstance(locator, str) and locator.strip(), f"{key}: missing locator")
        required(isinstance(row.get("text"), str) and row["text"].strip(), f"{key}: missing observation text")
        required(data["demo"] or ".invalid" not in locator.casefold(), f"{key}: demo locator in real evidence")
        identity = (market, locator.strip())
        sources[identity].append(key)
        observations[key] = (row, identity)

    groups = defaultdict(lambda: defaultdict(set))
    pairs = set()
    for relation in data.get("relations", []):
        anchor, source = relation.get("anchor_id"), relation.get("source_id")
        required(anchor in observations and source in observations and anchor != source,
                 "relation must reference two existing observations")
        required((anchor, source) not in pairs, "duplicate evidence relation")
        pairs.add((anchor, source))
        anchor_row, _ = observations[anchor]
        source_row, source_key = observations[source]
        required(anchor_row["kind"] == "domestic_anchor" and source_row["kind"] == "market_observation",
                 "relation must link a domestic anchor to a market observation")
        stance = relation.get("stance")
        confirmed = relation.get("confirmed")
        required(stance in {"support", "oppose", "unclear"} and type(confirmed) is bool,
                 "invalid relation stance or confirmation")
        if not confirmed or anchor_row["permission"] == "unknown" or source_row["permission"] == "unknown":
            stance = "unclear"
        groups[(anchor, source_row["market"])][source_key].add(stance)

    summaries = []
    for (anchor, market), source_units in sorted(groups.items()):
        counts = {"support": 0, "oppose": 0, "unclear": 0, "mixed": 0}
        for stances in source_units.values():
            verified = stances - {"unclear"}
            category = next(iter(verified)) if len(verified) == 1 else ("mixed" if verified else "unclear")
            counts[category] += 1
        summaries.append({"anchor_id": anchor, "market": market, "independent_sources": len(source_units), **counts})
    return {
        "demo": data["demo"],
        "observations": len(observations),
        "independent_sources": len(sources),
        "duplicate_observations": [
            {"market": key[0], "locator": key[1], "ids": ids}
            for key, ids in sources.items() if len(ids) > 1
        ],
        "demand_evidence": summaries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        result = check(json.loads(args.input.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

