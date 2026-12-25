"""Pair two closed-loop logs on the same planned scenarios, without dropping failures."""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import fmean


def validate(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(path, plan=False):
    rows = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        case = row["case"]
        validate(isinstance(case, str) and case and case not in rows, "missing or duplicate case")
        validate(isinstance(row["condition"], str) and row["condition"], "missing condition")
        validate(isinstance(row.get("factors", {}), dict), "factors must be an object")
        if not plan:
            validate(type(row["valid"]) is bool, "valid must be true or false")
            if row["valid"]:
                for field in ("action", "total"):
                    v = row[field]
                    validate(type(v) in (int, float) and 0 <= v <= 100, "expected scores in [0,100]")
                if "components" in row:
                    validate(all(type(v) in (int, float) and 0 <= v <= 100
                                 for v in row["components"].values()), "invalid action points")
                    validate(math.isclose(row["action"], sum(row["components"].values()), abs_tol=1e-6),
                             "components must sum to action points without time penalty")
        rows[case] = row
    return rows


def summarize(plan, run):
    valid = [run[k] for k in plan if k in run and run[k]["valid"]]
    n = len(valid)
    return dict(planned=len(plan), valid=n, missing=sum(k not in run for k in plan),
                invalid=sum(k in run and not run[k]["valid"] for k in plan),
                action_full=sum(r["action"] == 100 for r in valid),
                total_full=sum(r["total"] == 100 for r in valid),
                action_mean=fmean(r["action"] for r in valid) if n else None,
                action_min=min((r["action"] for r in valid), default=None),
                total_mean=fmean(r["total"] for r in valid) if n else None)


def compare(a, b, plan=None, by=()):
    supplied = plan is not None
    if not supplied:
        plan = {**a, **b}
    validate(bool(plan), "no cases")
    for run in (a, b):
        validate(run.keys() <= plan.keys(), "unplanned cases")
        for k, r in run.items():
            validate(r["condition"] == plan[k]["condition"]
                     and r.get("factors", {}) == plan[k].get("factors", {}), f"unmatched scene {k}")
    paired = [k for k in plan if a.get(k, {}).get("valid") and b.get(k, {}).get("valid")]
    delta = [b[k]["action"] - a[k]["action"] for k in paired]
    out = dict(denominator="explicit plan" if supplied else "observed union only",
               baseline=summarize(plan, a), candidate=summarize(plan, b),
               paired_valid=len(paired), paired_action_delta=fmean(delta) if delta else None,
               gained_full=[k for k in paired if a[k]["action"] < 100 == b[k]["action"]],
               lost_full=[k for k in paired if a[k]["action"] == 100 > b[k]["action"]],
               unpaired=[k for k in plan if not (a.get(k, {}).get("valid") and b.get(k, {}).get("valid"))])
    if by:
        buckets = defaultdict(dict)
        for k, item in plan.items():
            labels = {x: item["factors"][x] for x in by}
            buckets[json.dumps(labels, ensure_ascii=False, sort_keys=True)][k] = item
        out["slices"] = [{"factors": json.loads(k), "baseline": summarize(p, a),
                          "candidate": summarize(p, b)} for k, p in sorted(buckets.items())]
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("candidate", type=Path)
    cli.add_argument("--plan", type=Path, help="JSONL with case, condition and factors, including missing trials")
    cli.add_argument("--by", nargs="+", default=[], help="joint factor names, e.g. light color position")
    args = cli.parse_args()
    expected = load(args.plan, plan=True) if args.plan else None
    print(json.dumps(compare(load(args.baseline), load(args.candidate), expected, args.by),
                     ensure_ascii=False, indent=2, allow_nan=False))
