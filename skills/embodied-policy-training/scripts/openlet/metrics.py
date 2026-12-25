"""Round-level score summaries. Never substitute log events for the scored report."""

from __future__ import annotations

from datetime import datetime
import math
import re
from statistics import fmean, median

from portal import require


def numeric(v):
    return type(v) in (float, int) and math.isfinite(v)


def describe(values):
    data = [v for v in values if numeric(v)]
    if not data:
        return dict(n=0, median=None, mean=None, min=None, max=None)
    return dict(n=len(data), median=round(median(data), 6), mean=round(fmean(data), 6),
                min=round(min(data), 6), max=round(max(data), 6))


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        # Normalize nanosecond server timestamps for Python 3.10 as well.
        value = re.sub(r"\.(\d+)(?=Z|[+-])", lambda m: "." + m[1][:6].ljust(6, "0"), value)
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t.timestamp() if t.utcoffset() is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def is_time_field(key):
    return key in {"over_sec", "time_penalty", "duration", "elapsed", "time"} or key.endswith(
        ("_ms", "_sec", "_seconds", "_time", "_penalty"))


def score_summary(document, full_score=100, partial=False, points=None):
    """An absent field remains missing, even when some runs omit a zero bonus."""
    require(numeric(full_score) and full_score > 0, "Invalid full score")
    require(isinstance(document, dict) and isinstance(document.get("rounds"), list),
            "Expected a round report with a rounds array")
    rows = document["rounds"]
    seen, invalid, valid = set(), [], {}
    for row in rows:
        require(isinstance(row, dict), "Invalid round")
        num = row.get("round")
        require(type(num) is int and num >= 1 and num not in seen, "Invalid or duplicate round")
        seen.add(num)
        require(type(row.get("valid")) is bool, "Expected a boolean valid flag")
        if not row["valid"]:
            invalid.append(num)
            continue
        v = row.get("values")
        require(isinstance(v, dict) and numeric(v.get("total")), "Invalid valid-round total")
        c = v.get("components")
        c = {} if c is None else c
        require(isinstance(c, dict) and all(isinstance(k, str) and len(k) <= 96 and
                (n is None or numeric(n)) for k, n in c.items()), "Invalid component values")
        valid[num] = (v["total"], {k: n for k, n in c.items() if k != "seed"})
    official = document.get("summary") or {}
    require(isinstance(official, dict), "Invalid round summary")
    official = {k: v for k, v in official.items()
                if k in ("run_rounds", "valid_rounds", "average") and numeric(v)}
    alerts = []
    for k, actual in (("run_rounds", len(rows)), ("valid_rounds", len(valid))):
        if k in official and official[k] != actual:
            alerts.append(f"{k} disagrees with received rows")
            partial = True
    totals = [x for x, _ in valid.values()]
    if totals and "average" in official and abs(fmean(totals) - official["average"]) > 0.011:
        alerts.append("Official average differs from the mean of valid totals")
    keys = list(dict.fromkeys(k for _, c in valid.values() for k in c))
    if points is None:
        point_keys = [k for k in keys if not is_time_field(k)]
    else:
        require(points and len(points) == len(set(points)) and all(points), "Invalid point keys")
        point_keys = list(points)
        if set(points) - set(keys):
            alerts.append("Some requested point keys never occur")
    components = {}
    for key in dict.fromkeys(keys + point_keys):
        values = [c.get(key) for _, c in valid.values() if numeric(c.get(key))]
        components[key] = dict(**describe(values), missing=len(valid) - len(values),
                               positive_rounds=sum(v > 0 for v in values),
                               zero_rounds=values.count(0), negative_rounds=sum(v < 0 for v in values))
    # Explicit keys are required in full. In automatic mode show both the observed
    # subtotal and how many rows contain all known point keys.
    subtotals, complete = [], []
    per_round = []
    for num, (total, c) in sorted(valid.items()):
        vals = [c[k] for k in point_keys if numeric(c.get(k))]
        subtotal = sum(vals) if vals else None
        if vals and len(vals) == len(point_keys):
            complete.append(subtotal)
        if vals and (points is None or len(vals) == len(point_keys)):
            subtotals.append(subtotal)
        per_round.append(dict(round=num, total=total, components=c, observed_points=subtotal,
                              missing_points=[k for k in point_keys if not numeric(c.get(k))]))
    if point_keys and len(complete) < len(valid):
        alerts.append("Incomplete point fields. Observed subtotals may omit components.")
    return dict(official=official, partial=bool(partial), run_rounds=len(rows),
                valid_rounds=len(valid), invalid_rounds=invalid, full_score=full_score,
                total=dict(**describe(totals), full=totals.count(full_score)),
                point_keys=point_keys, point_mode="explicit" if points is not None else "observed",
                action_points=dict(**describe(subtotals), full=subtotals.count(full_score)),
                complete_action_points=dict(**describe(complete), full=complete.count(full_score)),
                components=components, rounds=per_round, alerts=alerts)
