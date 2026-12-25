"""Read-only evaluation monitoring, evidence checks and local status history."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from breakdown import enrich
from events import ALERTS, event_summary, parse_log
from metrics import describe, score_summary, timestamp
from portal import RemoteError, decode, identifier, require
from summary import write_summary


FINISHED = {"scored", "published", "cancelled", "canceled", "failed", "rejected",
            "invalid", "completed", "finished", "void", "voided"}
STOP = FINISHED | {"needs_info"}
TIMES = ("submittedAt", "queuedAt", "startedAt", "completedAt", "scoredAt", "publishedAt")
VISIBLE = ("id", "status", "dispatchStatus", "taskId", "taskName", "mode", "score",
           "attemptNo", "queuePosition", "progress", "currentRound", "maxRounds",
           "runRounds", "validRounds", "hasRoundReport", "updatedAt", *TIMES)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def dump(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False, newline="\n") as f:
            tmp = Path(f.name)
            json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def read(path, fallback=None):
    return decode(path.read_bytes()) if path.exists() else fallback


def visible(row):
    return {k: row[k] for k in VISIBLE if k in row and
            (row[k] is None or isinstance(row[k], (str, int, float, bool)))}


def advance(timeline, info, when):
    """Collapse repeated polls of the same status. Record both observation bounds."""
    status = info["status"]
    require(isinstance(status, str) and status, "Missing evaluation status")
    if timeline and timeline[-1]["status"] == status:
        timeline[-1]["last_seen"] = when
    else:
        timeline.append(dict(status=status, first_seen=when, last_seen=when))


def seconds(start, end):
    a, b = timestamp(start), timestamp(end)
    return round(b - a, 6) if a is not None and b is not None and b >= a else None


def lifecycle(records):
    """Separate server timestamp intervals and approximate client observations."""
    observations, official = defaultdict(list), defaultdict(list)
    visits, latest = Counter(), Counter()
    count = 0
    for item in records:
        count += 1
        info, timeline = item["platform"], item["timeline"]
        latest[info["status"]] += 1
        for i, row in enumerate(timeline):
            key = row["status"]
            visits[key] += 1
            if i + 1 < len(timeline):
                observations[key].append(seconds(row["first_seen"], timeline[i+1]["first_seen"]))
        pairs = list(zip(TIMES, TIMES[1:])) + [
            ("submittedAt", "startedAt"), ("startedAt", "scoredAt"), ("submittedAt", "scoredAt")]
        for a, b in pairs:
            if info.get(a) and info.get(b):
                official[a + " -> " + b].append(seconds(info[a], info[b]))
    return dict(submissions=count, latest_status=dict(latest), observed_entries=dict(visits),
                observed_transition_s={k: describe(v) for k, v in observations.items()},
                server_intervals_s={k: describe(v) for k, v in official.items()})


def archive_history(root, task_id=None):
    records = []
    for path in sorted(root.glob("EVAL-*/status.json")):
        item = read(path)
        require(item["platform"]["id"] == path.parent.name, "Status file identity mismatch")
        if task_id is None or item["platform"].get("taskId") == task_id:
            records.append(item)
    return lifecycle(records)


def round_report(client, source):
    meta = source.get("roundReport")
    if isinstance(meta, str):
        meta = decode(meta)
    if not meta and not source.get("hasRoundReport"):
        return None, False, {}
    meta = meta or {}
    require(isinstance(meta, dict), "Unsupported report metadata")
    partial = bool(meta.get("partial"))
    document = meta.get("document") or (meta if "rounds" in meta else None)
    verification = {"source": "inline"}
    if document is None:
        raw = client.report(source["id"], meta.get("runId") or "")
        digest = hashlib.sha256(raw).hexdigest()
        if meta.get("sha256"):
            require(digest == str(meta["sha256"]).lower().removeprefix("sha256:"),
                    "Round report SHA-256 mismatch")
        if meta.get("bytes") is not None:
            require(len(raw) == int(meta["bytes"]), "Round report length mismatch")
        document = decode(raw)
        if isinstance(document, dict) and "document" in document:
            document = document["document"]
        verification = dict(source="download", sha256=digest, bytes=len(raw),
                            digest_verified=bool(meta.get("sha256")))
    require(isinstance(document, dict) and isinstance(document.get("rounds"), list),
            "Expected a round report")
    if meta.get("rows") is not None:
        require(len(document["rounds"]) == int(meta["rows"]), "Round report row count mismatch")
    return document, partial or bool(document.get("partial")), verification


def detail_log(client, source):
    meta = source.get("logDetail")
    if not meta:
        return "", False
    if isinstance(meta, str):
        return meta, False
    require(isinstance(meta, dict), "Unsupported log metadata")
    obj = meta
    if "text" not in obj and meta.get("id"):
        obj = client.log(source["id"], meta["id"])
    require(isinstance(obj, dict) and isinstance(obj.get("text"), str), "Expected text log")
    return obj["text"], bool(meta.get("truncated") or obj.get("truncated"))


def analyze(document=None, text="", *, partial=False, truncated=False, intervals=(),
            full_score=100, points=None, traces=None, mapping=None, units=None):
    out = {}
    if document is not None:
        out["scores"] = score_summary(document, full_score, partial, points)
    if text:
        attempts, notices = parse_log(text)
        out["log"] = event_summary(attempts, out.get("scores"), intervals=intervals,
                                   truncated=truncated)
        out["log"]["notices"] = notices
    if traces is not None:
        out["events"] = event_summary(traces, out.get("scores"), intervals=intervals, structured=True)
    enrich(out, document, mapping, units, full_score)
    return out


def collect(client, source, folder, *, intervals=(), full_score=100, points=None,
            mapping=None, units=None):
    """Keep earlier valid evidence if a newly advertised report fails validation."""
    evidence = {"retrieved_at": utc(), "platform": visible(source)}
    issues = {}
    doc, partial, text, truncated = None, False, "", False
    try:
        doc, partial, check = round_report(client, source)
        evidence["verification"] = check
        if doc is not None:
            partial = partial or source["status"] not in {"scored", "published", "completed", "finished"}
            evidence["scores"] = score_summary(doc, full_score, partial, points)
            # Only retain the numeric round contract, never the account or raw logs.
            cleaned = {"summary": evidence["scores"]["official"],
                       "partial": evidence["scores"]["partial"], "rounds": []}
            for r in doc["rounds"]:
                fields = r.get("values") if r["valid"] else {}
                item = dict(round=r["round"], valid=r["valid"],
                            values={k: fields[k] for k in ("total", "components", "seed") if k in fields})
                if r.get("seed") is not None:
                    item["seed"] = r["seed"]
                cleaned["rounds"].append(item)
            dump(folder / "round-report.json", cleaned)
    except (RemoteError, ValueError, TypeError, KeyError) as exc:
        issues["report"] = str(exc) if isinstance(exc, RemoteError) else "Invalid report or integrity mismatch"
    try:
        text, truncated = detail_log(client, source)
        if text:
            attempts, warnings = parse_log(text)
            evidence["log"] = event_summary(attempts, evidence.get("scores"),
                                             intervals=intervals, truncated=truncated)
            evidence["log"]["notices"] = warnings
    except (RemoteError, ValueError, TypeError, KeyError) as exc:
        issues["log"] = str(exc) if isinstance(exc, RemoteError) else "Invalid log format"
    try:
        enrich(evidence, doc if "scores" in evidence else None, mapping, units, full_score)
    except (ValueError, KeyError, TypeError, OverflowError):
        issues["seeds"] = "Cannot reconcile seed evidence"
    evidence["alerts"] = [k for k in ALERTS if k in str(source.get("evaluationMessage") or "") or k in text]
    evidence["issues"] = issues
    dump(folder / ("incomplete.json" if issues else "stats.json"), evidence)
    return evidence


def observe(root, sid, source, when):
    require(source.get("id") == identifier(sid, "EVAL-"), "Evaluation ID mismatch")
    folder = root / sid
    previous = read(folder / "status.json", {})
    info = visible(source)
    require(info.get("status"), "No status on response")
    if previous:
        old = previous["platform"]
        require(old["id"] == sid and (not old.get("taskId") or
                info.get("taskId", old["taskId"]) == old["taskId"]), "Submission identity changed")
        # Retain earlier server timestamps missing in a later response.
        for k in (*TIMES, "taskId"):
            if old.get(k) and not info.get(k):
                info[k] = old[k]
    timeline = previous.get("timeline", [])
    advance(timeline, info, when)
    record = dict(platform=info, timeline=timeline)
    record["stages"] = lifecycle([record])
    dump(folder / "status.json", record)
    return record


def follow(client, root, sid, *, watch=False, poll=30, timeout=7200, brief=False,
           notify=None, sleep=time.sleep, clock=time.monotonic, **stats):
    require(poll >= 5 and timeout > 0, "Poll must be at least 5 seconds and timeout positive")
    deadline = clock() + timeout
    previous, failures = None, 0
    while True:
        try:
            src = client.status(sid)
            failures = 0
        except RemoteError as error:
            failures += 1
            if not watch or not error.temporary or failures >= 4 or clock() >= deadline:
                raise
            sleep(min(poll * failures, max(0, deadline - clock())))
            continue
        item = observe(root, sid, src, utc())
        info = item["platform"]
        changed = tuple(info.get(k) for k in ("status", "currentRound", "queuePosition", "score"))
        if notify and changed != previous:
            notify(info)
        previous = changed
        remaining = deadline - clock()
        stopped = info["status"] in STOP
        if not watch or stopped or remaining <= 0:
            item["timed_out"] = bool(watch and not stopped and remaining <= 0)
            if not brief:
                item["analysis"] = collect(client, src, root / sid, **stats)
                item["retrieved_at"] = item["analysis"]["retrieved_at"]
                name = "incomplete.md" if item["analysis"]["issues"] else "summary.md"
                write_summary(root / sid / name, item, replace=True)
            return item
        sleep(min(remaining, poll))
