"""Reconcile a 3-box alignment round report locally. Uses the standard library."""

import argparse
from collections import Counter
import json
from math import isclose, isfinite
from pathlib import Path
import sys


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(x):
    return type(x) in (int, float) and isfinite(x)


def audit(report, expected=None):
    """Check the recorded rounds, without inferring object identities or seeds."""
    summary, rows = report["summary"], report["rounds"]
    check(isinstance(summary, dict) and isinstance(rows, list), "bad report structure")
    check(type(summary["run_rounds"]) is int and summary["run_rounds"] == len(rows),
          "run_rounds disagrees with the number of rows")
    check(expected is None or (type(expected) is int and expected > 0), "invalid expected count")
    ids, rejected = set(), []
    totals, patterns = Counter(), Counter()
    maxima = {"edge": 60, "bin": 30, "bonus": 10}
    earned = Counter()
    short = Counter()
    for row in rows:
        i = row["round"]
        check(type(i) is int and i > 0 and i not in ids, "invalid or repeated round")
        ids.add(i)
        check(type(row["valid"]) is bool, f"round {i}: valid must be a boolean")
        if not row["valid"]:
            rejected.append(i)
            continue
        values = row["values"]
        points = values["components"]
        check(isinstance(points, dict) and points.keys() == maxima.keys(),
              f"round {i}: expected edge, bin and bonus only")
        for key, top in maxima.items():
            value = points[key]
            unit = 20 if key == "edge" else 10
            check(number(value) and 0 <= value <= top and value % unit == 0,
                  f"round {i}: bad {key} points")
            earned[key] += int(value)
            short[key] += int(value < top)
        e, b, bonus = (int(points[k]) for k in maxima)
        check(bonus == 10 * int(e == 60 and b == 30), f"round {i}: inconsistent completion bonus")
        total = sum(points.values())
        check(number(values["total"]) and total == values["total"], f"round {i}: total mismatch")
        totals[int(total)] += 1
        patterns[(e, b, bonus)] += 1
    n = sum(totals.values())
    check(type(summary["valid_rounds"]) is int and summary["valid_rounds"] == n,
          "valid_rounds disagrees with the validity flags")
    average = sum(earned.values()) / n if n else None
    if n:
        check(number(summary["average"]) and isclose(average, summary["average"], abs_tol=.00500001),
              "average disagrees with valid totals")
    result = {
        "recorded": len(rows), "valid": n, "invalid_rounds": sorted(rejected),
        "expected_valid": expected, "count_matches": n == expected if expected else None,
        "full": totals[100], "valid_mean": average,
        "edge_boxes": earned["edge"] // 20, "bin_boxes": earned["bin"] // 10,
        "box_opportunities": 3 * n,
        "points_lost": {key: top * n - earned[key] for key, top in maxima.items()},
        "rounds_below_max_by_component": {k: short[k] for k in maxima},
        "score_counts": dict(sorted(totals.items())),
        "profiles": [dict(edge=e, bin=b, bonus=c, count=count)
                     for (e, b, c), count in patterns.most_common()],
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--expected", type=int, help="confirmed target number of valid rounds")
    args = parser.parse_args(argv)
    try:
        result = audit(json.loads(args.report.read_text(encoding="utf-8-sig")), args.expected)
    except (KeyError, ValueError, TypeError, OSError, OverflowError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    if result["count_matches"] is False or not result["valid"]:
        print("No valid rounds or expected count not reached. Check the evaluation exit reason.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
