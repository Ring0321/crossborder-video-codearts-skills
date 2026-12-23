"""Calculate binary-rate comparisons with explicit sample and design gates."""
import argparse
import json
import math
from pathlib import Path

from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportion_confint, proportion_effectsize, proportions_ztest


def check(data):
    if data.get("version") != 1 or type(data.get("demo")) is not bool:
        raise ValueError("version=1 and demo boolean required")
    if not all(isinstance(data.get(key), str) and data[key].strip()
               for key in ("market", "metric", "denominator", "unit")):
        raise ValueError("comparison market, metric, denominator and unit required")
    alpha, power, baseline, mde = [data[key] for key in ("alpha", "power", "baseline", "minimum_effect")]
    if not 0 < alpha < 1 or not 0 < power < 1 or not 0 < baseline < 1 or not 0 < mde < 1 - baseline:
        raise ValueError("invalid alpha, power, baseline or positive minimum effect")
    variants = data["variants"]
    if len(variants) != 2 or variants[0].get("id") == variants[1].get("id"):
        raise ValueError("exactly two distinct variants required")
    rows = []
    for row in variants:
        successes, total = row["successes"], row["total"]
        if not row.get("id") or type(successes) is not int or type(total) is not int or not 0 <= successes <= total or total <= 0:
            raise ValueError("invalid binary observations")
        interval = proportion_confint(successes, total, alpha=alpha, method="wilson")
        rows.append({"id": row["id"], "successes": successes, "total": total,
                     "rate": successes / total, "wilson_interval": [float(v) for v in interval]})
    effect = abs(proportion_effectsize(baseline + mde, baseline))
    required = math.ceil(NormalIndPower().solve_power(effect_size=effect, alpha=alpha, power=power,
                                                        ratio=1.0, alternative="two-sided"))
    design = data.get("design", {})
    design_ok = (all(design.get(key) is True for key in ("randomized", "same_window", "same_metric", "independent_units"))
                 and isinstance(design.get("single_variable"), str) and bool(design["single_variable"].strip()))
    enough = all(row["total"] >= required for row in rows)
    p_value = None
    if not design_ok:
        status = "descriptive_only"
    elif not enough:
        status = "continue_sampling"
    elif sum(row["successes"] for row in rows) in (0, sum(row["total"] for row in rows)):
        status = "no_variance"
    else:
        _, p = proportions_ztest([row["successes"] for row in rows], [row["total"] for row in rows])
        p_value = float(p)
        status = "statistically_evaluated"
    return {"demo": data["demo"], "market": data["market"], "metric": data["metric"],
            "denominator": data["denominator"], "unit": data["unit"],
            "required_independent_units_per_arm": required, "design_satisfied": design_ok, "sample_sufficient": enough,
            "alpha": alpha, "power": power, "variants": rows,
            "rate_difference": rows[1]["rate"] - rows[0]["rate"],
            "two_sided_p_value": p_value, "status": status}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        result = check(json.loads(args.input.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

