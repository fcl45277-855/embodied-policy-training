"""Match explicitly recorded seeds and translate trusted scoring units into credits."""

from __future__ import annotations

from collections import defaultdict
import csv
import io
import math
import re

from metrics import describe, numeric
from portal import decode, require


def integer(value, name):
    require(type(value) is int or (isinstance(value, str) and re.fullmatch(r"-?\d{1,32}", value)),
            f"Expected integer {name}")
    return int(value)


def seed_map(text):
    """CSV with a header or JSON Lines. One unambiguous mapping per round."""
    text = text.lstrip("\ufeff").strip()
    require(text, "Empty seed map")
    if text.startswith("{"):
        rows = [decode(s) for s in text.splitlines() if s.strip()]
    else:
        reader = csv.DictReader(io.StringIO(text))
        require(reader.fieldnames is not None and len(reader.fieldnames) == len(set(reader.fieldnames)),
                "Missing or duplicate CSV headers")
        rows = list(reader)
    out = {}
    for row in rows:
        require(isinstance(row, dict), "Expected round and seed")
        num = integer(row.get("round"), "round")
        require(num > 0 and num not in out, "Missing, invalid or duplicate round in seed map")
        out[num] = integer(row.get("seed"), "seed")
    require(out, "No seed mappings")
    return out


def unit_specs(items):
    specs = {}
    for item in items or []:
        key, sep, spec = item.partition("=")
        step, colon, cap = spec.partition(":")
        require(key and key not in specs and sep and step, "Use a unique field=points[:maximum]")
        points = float(step)
        maximum = integer(cap, "maximum") if colon else None
        require(numeric(points) and points > 0 and (maximum is None or maximum > 0),
                "A scoring unit and maximum must be positive")
        specs[key] = (points, maximum)
    return specs


def credits(rows, specs):
    result = {}
    for k, (step, cap) in specs.items():
        samples, inconsistent, absent = [], [], []
        for row in rows:
            value = row["components"].get(k)
            if value is None:
                absent.append(row["round"])
                continue
            ratio = value / step
            if (ratio < 0 or not math.isfinite(ratio) or
                    not math.isclose(ratio, round(ratio), rel_tol=0, abs_tol=1e-7) or
                    (cap is not None and round(ratio) > cap)):
                inconsistent.append(row["round"])
                continue
            count = round(ratio)
            row.setdefault("credits", {})[k] = count
            samples.append(count)
        result[k] = dict(points_per_credit=step, maximum_per_round=cap, total=sum(samples),
                         distribution=describe(samples), nonzero_rounds=sum(v > 0 for v in samples),
                         maximum_rounds=samples.count(cap) if cap is not None else None,
                         missing_rounds=absent, inconsistent_rounds=inconsistent)
    return result


def enrich(out, document=None, mapping=None, units=None, full_score=100):
    score = out.get("scores")
    sources = defaultdict(dict)
    for r in (document or {}).get("rounds", []):
        if not r["valid"]:
            continue
        for key, container in (("report", r), ("values", r["values"]),
                               ("components", r["values"].get("components") or {})):
            if container.get("seed") is not None:
                sources[r["round"]][key] = integer(container["seed"], "seed")
    for r in out.get("log", {}).get("rounds", []):
        if r.get("seed") is not None:
            sources[r["round"]]["log"] = r["seed"]
    for r in out.get("events", {}).get("rounds", []):
        if r.get("seed") is not None:
            sources[r["round"]]["events"] = r["seed"]
    for num, seed in (mapping or {}).items():
        sources[num]["map"] = seed
    if score is None:
        rows = [dict(round=r["round"], total=r["total"], components={}, observed_points=None)
                for r in out.get("log", {}).get("rounds", []) if "total" in r]
        if not rows:
            return
        out["log_scores"] = rows
    else:
        rows = score["rounds"]
    groups, conflicts, unknown = defaultdict(list), [], []
    for row in rows:
        num = row["round"]
        found = sources[num]
        row["seed"] = None
        row["seed_sources"] = list(found)
        distinct = set(found.values())
        if len(distinct) > 1:
            conflicts.append(num)
        elif distinct:
            row["seed"] = next(iter(distinct))
            groups[row["seed"]].append(row)
        else:
            unknown.append(num)
    out["seeds"] = dict(source="report" if score is not None else "log",
                        matched_rounds=sum(map(len, groups.values())), distinct=len(groups),
                        unknown_rounds=unknown, conflicting_rounds=conflicts,
                        unused_mapping_rounds=sorted(set(mapping or {}) - {r["round"] for r in rows}),
                        groups=[])
    for seed, members in sorted(groups.items()):
        values = [row["total"] for row in members]
        fields = sorted({k for r in members for k in r["components"]})
        out["seeds"]["groups"].append(dict(
            seed=seed, rounds=[r["round"] for r in members], total=describe(values),
            full=values.count(full_score),
            components={k: describe(r["components"].get(k) for r in members) for k in fields}))
    if units:
        out["credits"] = credits(rows, units)


def csv_export(result):
    """One row per received round. No synthetic seed and no invalid score imputation."""
    stats = result.get("analysis", result)
    scores = stats.get("scores") or {}
    rows = scores.get("rounds", stats.get("log_scores", []))
    require(rows or scores.get("invalid_rounds"), "No scored rounds for export")
    fields = sorted({k for r in rows for k in r["components"]})
    units = sorted(stats.get("credits", {}))
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["round", "valid", "seed", "seed_state", "total", "observed_points"] +
                    ["component." + k for k in fields] + ["credit." + k for k in units])
    valid = {r["round"]: r for r in rows}
    conflicts = set(stats.get("seeds", {}).get("conflicting_rounds", []))
    for num in sorted(set(valid).union(scores.get("invalid_rounds", []))):
        if num not in valid:
            writer.writerow([num, False, None, "invalid", None, None] + [None]*(len(fields)+len(units)))
            continue
        r = valid[num]
        state = "conflict" if num in conflicts else ("known" if r["seed"] is not None else "unknown")
        writer.writerow([num, True, r["seed"], state, r["total"], r["observed_points"]] +
                        [r["components"].get(k) for k in fields] +
                        [r.get("credits", {}).get(k) for k in units])
    return stream.getvalue()


def compare_seeds(base, candidate):
    """One vote per common seed, keeping all trials behind each seed's median."""
    def extract(source):
        require(isinstance(source, dict), "Expected an analysis JSON file")
        data = source.get("analysis", source)
        scores = data.get("scores")
        require(scores and data.get("seeds", {}).get("source") == "report",
                "Compare two analyzed round reports with matched seeds")
        platform = data.get("platform") or source.get("platform") or {}
        grouped = {integer(g["seed"], "seed"): g for g in data["seeds"]["groups"]}
        return scores, platform, grouped

    left, pa, a = extract(base)
    right, pb, b = extract(candidate)
    if pa.get("taskId") and pb.get("taskId"):
        require(pa["taskId"] == pb["taskId"], "Cannot pair different tasks")
    require(left["full_score"] == right["full_score"], "Cannot pair different score scales")
    both = sorted(a.keys() & b.keys())
    pairs = []
    for seed in both:
        first, second = a[seed], b[seed]
        ta, tb = first["total"], second["total"]
        diff = round(tb["median"] - ta["median"], 6)
        changes = {}
        for k in sorted(first["components"].keys() & second["components"].keys()):
            before = first["components"][k]["median"]
            after = second["components"][k]["median"]
            if numeric(before) and numeric(after):
                changes[k] = round(after - before, 6)
        pairs.append(dict(seed=seed, before_n=ta["n"], after_n=tb["n"],
                          before_median=ta["median"], after_median=tb["median"], delta=diff,
                          before_min=ta["min"], after_min=tb["min"], component_deltas=changes))
    return dict(paired_seeds=len(pairs), delta=describe(p["delta"] for p in pairs),
                before_status=pa.get("status"), after_status=pb.get("status"),
                partial=bool(left["partial"] or right["partial"]),
                before_only=sorted(a.keys() - b.keys()), after_only=sorted(b.keys() - a.keys()),
                before_unmatched=left["valid_rounds"] - sum(g["total"]["n"] for g in a.values()),
                after_unmatched=right["valid_rounds"] - sum(g["total"]["n"] for g in b.values()),
                improved=[p["seed"] for p in pairs if p["delta"] > 0],
                regressed=[p["seed"] for p in pairs if p["delta"] < 0],
                lower_minimum=[p["seed"] for p in pairs if p["after_min"] < p["before_min"]],
                pairs=pairs)
