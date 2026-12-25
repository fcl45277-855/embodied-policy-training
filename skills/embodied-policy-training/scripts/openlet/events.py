"""Parse individual evaluation attempts. Keep log wall time separate from simulator time."""

from __future__ import annotations

from collections import Counter, defaultdict
import re

from breakdown import integer

from metrics import describe, numeric, timestamp
from portal import require

PREPARE = re.compile(r"准备评测第\s*(\d+)\s*轮")
ROUND = re.compile(r"第\s*(\d+)\s*轮\b")
ATTEMPT = re.compile(r"尝试\s*(\d+)\s*/")
SEED = re.compile(r"\bseed\s*=\s*(-?\d+)")
STAMP = re.compile(r"^\s*\[?(\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))\]?")
SCORE = re.compile(r"(?:得分(?:变化)?|加分)[：:]\s*([^|]+)")
ITEM = re.compile(r"([^、，,;；|]+?)\s*([+-]\s*\d+(?:\.\d+)?)\s*(?:分)?(?=[、，,;；|]|$)")
END = re.compile(r"本轮结束[：:]\s*(-?\d+(?:\.\d+)?)\s*分")
SIM = re.compile(r"(?:task|任务)\s*\d+\s*结束[：:]\s*-?[\d.]+\s*分[，,]\s*(\d+(?:\.\d+)?)\s*秒", re.I)
INFER = re.compile(r"action infer time\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(ms|s)\b", re.I)
ALERTS = ("EvaluationDeferred", "Traceback (most recent call last)", "未达到选手配置上限",
          "本次运行未完成", "自动重试", "模型动作证据不足", "容器启动失败",
          "ModuleNotFoundError", "out of memory", "发布失败")


def trial(num, attempt, run, seed=None):
    return dict(round=num, attempt=attempt, run=run, seed=seed, settled=False, events=[])


def stage_name(name):
    require(isinstance(name, str) and 0 < len(name.strip()) <= 72 and name.isprintable(),
            "Invalid stage label")
    return name.strip()


def parse_log(text):
    """A new preparation creates a distinct attempt, including a repeated round."""
    require(isinstance(text, str), "Expected text log")
    attempts, current, run, warnings = [], None, 1, Counter()
    for line in text.splitlines():
        stamp = STAMP.match(line)
        now = timestamp(stamp[1]) if stamp else None
        prep = PREPARE.search(line)
        m = prep or ROUND.search(line)
        num = int(m[1]) if m else None
        attempt = ATTEMPT.search(line)
        seed = SEED.search(line)
        if prep or (num and (not current or current["round"] != num)):
            if current and (num < current["round"] or
                            (num == 1 == current["round"] and current["settled"])):
                run += 1
            idx = int(attempt[1]) if attempt else 1
            current = trial(num, idx, run, int(seed[1]) if seed else None)
            if prep:
                current["prepared"] = True
                current["_t0"] = now
            attempts.append(current)
        if current is None:
            continue
        if seed and current["seed"] is not None and int(seed[1]) != current["seed"]:
            warnings["seed_mismatch"] += 1
            current["seed_conflict"] = True
            continue
        if seed and current["seed"] is None and (m or "场景" in line):
            current["seed"] = int(seed[1])
        start = current.get("_t0")
        elapsed = round(now - start, 6) if now is not None and start is not None else None
        if elapsed is not None and elapsed < current.get("_last", 0):
            warnings["non_monotonic_clock"] += 1
            elapsed = None
        if elapsed is not None:
            current["_last"] = elapsed
        finish = SIM.search(line)
        if finish:
            current["sim_elapsed_s"] = float(finish[1])
        infer = INFER.search(line)
        if infer and not current["settled"]:
            current.setdefault("_inference_ms", []).append(
                float(infer[1]) * (1000 if infer[2].lower() == "s" else 1))
        score = SCORE.search(line) if num else None
        if score and not current["settled"]:
            parts = ITEM.findall(score[1].strip())
            if not parts:
                warnings["unparsed_score_lines"] += 1
            for name, amount in parts:
                points = float(re.sub(r"\s", "", amount))
                current["events"].append(dict(stage=stage_name(name), points=points, at_s=elapsed))
        end = END.search(line)
        if end:
            current.update(settled=True, total=float(end[1]), settle_wall_s=elapsed)
    warnings.update({marker: text.count(marker) for marker in ALERTS if marker in text})
    return attempts, dict(warnings)


def parse_events(rows):
    """Structured input uses elapsed seconds on a single caller-declared clock."""
    groups = {}
    for row in rows:
        num, idx, run = (row.get("round"), row.get("attempt", 1), row.get("run", 1))
        require(all(type(v) is int and v > 0 for v in (num, idx, run)), "Bad event identity")
        valid = row.get("valid", True)
        key = run, num, idx
        group = groups.setdefault(key, trial(num, idx, run))
        if row.get("seed") is not None:
            value = integer(row["seed"], "seed")
            require(group["seed"] in (None, value), "Conflicting seeds within one attempt")
            group["seed"] = value
        require(type(valid) is bool and (not group["events"] or valid == group["settled"]),
                "Inconsistent validity in event trace")
        at = row.get("at_s")
        require(numeric(at) and at >= 0 and
                (not group["events"] or at >= group["events"][-1]["at_s"]),
                "Event times must be finite, nonnegative and ordered within each trace")
        points = row.get("points")
        require(points is None or numeric(points), "Invalid event points")
        group["settled"] = valid
        group["events"].append(dict(stage=stage_name(row["stage"]), at_s=at, points=points))
    return [groups[k] for k in sorted(groups)]


def matched(attempts, report):
    """Use the latest observed run, never add gains from a failed retry."""
    target = {r["round"]: r["total"] for r in report["rounds"]} if report is not None else None
    latest = {}
    if attempts:
        run = max(row["run"] for row in attempts)
        for row in attempts:
            if row["run"] == run:
                latest[row["round"]] = row
    chosen, mismatches = [], []
    for num, row in sorted(latest.items()):
        if not row["settled"] or (target is not None and num not in target):
            continue
        if row.get("seed_conflict") or (target is not None and "total" in row and row["total"] != target[num]):
            mismatches.append(num)
            continue
        chosen.append(row)
    missing = sorted(set(target) - {r["round"] for r in chosen}) if target is not None else []
    return chosen, mismatches, missing


def duration_pairs(events, a, b):
    """Each end consumes the most recent unmatched start. No cross-round matches."""
    prev = None
    for event in events:
        name = event["stage"]
        if name == b and prev is not None:
            if event["at_s"] is not None and event["at_s"] >= prev:
                yield event["at_s"] - prev
            prev = None
        if name == a:
            prev = event["at_s"]


def event_summary(attempts, report=None, *, intervals=(), truncated=False, structured=False):
    rows, mismatches, missing = matched(attempts, report)
    stages, transitions, inferences = {}, defaultdict(list), []
    counts = Counter()
    occurrences = defaultdict(lambda: defaultdict(list))
    details = []
    for row in rows:
        events = row["events"]
        counts.update({event["stage"] for event in events})
        by_name = Counter()
        previous = None
        for event in events:
            label = event["stage"]
            by_name[label] += 1
            occurrences[label][by_name[label]].append(event)
            if event["points"] is None or event["points"] > 0:
                if previous is not None:
                    a, b = previous["at_s"], event["at_s"]
                    if a is not None and b is not None and b >= a:
                        transitions[(previous["stage"], label)].append(b - a)
                previous = event
        inferences.extend(row.get("_inference_ms", []))
        details.append({k: v for k, v in row.items() if not k.startswith("_")})
    for name, series in occurrences.items():
        samples = [e for group in series.values() for e in group]
        per_round = [sum(e["stage"] == name for e in r["events"]) for r in rows]
        stages[name] = dict(events=len(samples), rounds=counts[name],
                            count_per_round=describe(per_round),
                            at_s=describe(e["at_s"] for e in samples),
                            points_per_event=describe(e["points"] for e in samples),
                            occurrences=[dict(index=i, rounds=len(group),
                                              at_s=describe(e["at_s"] for e in group))
                                         for i, group in series.items()])
    spans = []
    for a, b in intervals:
        times = [d for r in rows for d in duration_pairs(r["events"], a, b)]
        spans.append(dict(start=a, end=b, duration_s=describe([] if truncated else times)))
    repeated = Counter((r["run"], r["round"]) for r in attempts)
    return dict(clock="provided_elapsed_s" if structured else "wall_s_from_round_preparation",
                truncated=truncated, sample_rounds=len(rows), attempts_seen=len(attempts),
                settled_attempts=sum(r["settled"] for r in attempts),
                runs_seen=len({r["run"] for r in attempts}),
                extra_attempts=sum(n - 1 for n in repeated.values()),
                observations_in_all_attempts=sum(len(r["events"]) for r in attempts),
                score_mismatch_rounds=mismatches, unmatched_valid_rounds=missing,
                sim_duration_s=describe(r.get("sim_elapsed_s") for r in rows),
                prepare_to_settle_wall_s=describe(r.get("settle_wall_s") for r in rows),
                inference_ms=describe(inferences), stages=stages, intervals=spans,
                adjacent_positive_stages=[] if truncated else [
                    dict(start=a, end=b, duration_s=describe(d))
                    for (a, b), d in sorted(transitions.items())], rounds=details)
