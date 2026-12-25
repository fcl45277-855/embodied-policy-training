"""Optional OpenLET online simulation adapter. Run a subcommand with --help."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import zipfile

from breakdown import compare_seeds, csv_export, seed_map, unit_specs
from delivery import deliver, package_info
from events import parse_events
from portal import Client, RemoteError, decode, require
from summary import write_summary
from tracking import analyze, archive_history, dump, follow, read, visible


def interval(value):
    a, sep, b = value.partition(":")
    if not sep or not a.strip() or not b.strip():
        raise argparse.ArgumentTypeError("Use Start:End for a stage pair")
    return a.strip(), b.strip()


def evidence_args(p):
    p.add_argument("--interval", action="append", type=interval, default=[],
                   help="Start:End event pair, repeat for several pairs")
    p.add_argument("--full-score", type=float, default=100)
    p.add_argument("--points", nargs="+", help="require these point fields for the action subtotal")
    p.add_argument("--seeds", type=Path, help="CSV or JSONL round-to-seed mapping for this run")
    p.add_argument("--unit", action="append", help="field=points[:maximum] from the scoring rules")
    p.add_argument("--csv", type=Path, help="new CSV of rounds, seeds and component scores")


def output_arg(p):
    p.add_argument("--out", type=Path, default=Path("runs/openlet"),
                   help="persistent evidence and receipt directory, reuse for retries")


def watch_args(p):
    output_arg(p)
    p.add_argument("--poll", type=int, default=30, help="seconds between status reads, minimum 5")
    p.add_argument("--timeout", type=int, default=7200, help="watch duration in seconds")
    p.add_argument("--brief", action="store_true", help="read status only, skip report and log")
    evidence_args(p)


def parser():
    main = argparse.ArgumentParser(description=__doc__)
    sub = main.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tasks", help="list public tasks, no login")
    sub.add_parser("teams", help="list confirmed registrations")
    ls = sub.add_parser("list", help="list account submissions")
    ls.add_argument("--task-id")
    for key in ("check", "submit"):
        p = sub.add_parser(key, help="local artifact checks" if key == "check" else
                           "preview or register one authorized simulation package")
        p.add_argument("package", type=Path)
        p.add_argument("--layout", choices=("sim", "file"), default="sim",
                       help="sim checks an image ZIP, file only for tasks accepting other formats")
        p.add_argument("--sha256", required=key == "submit", help="verified package digest")
        if key == "submit":
            for field in ("task-id", "team-id", "title", "description"):
                p.add_argument("--" + field, required=True)
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--dry-run", action="store_true", help="account checks only, no upload")
            g.add_argument("--agree-rules", action="store_true",
                           help="register once with the user's explicit approval and rule acceptance")
            p.add_argument("--wait-slot", type=int, default=0, help="seconds to wait for previous work")
            p.add_argument("--watch", action="store_true", help="follow the receipt through scoring")
            watch_args(p)
    for key in ("status", "watch"):
        p = sub.add_parser(key, help="read once" if key == "status" else "follow until result or timeout")
        p.add_argument("id")
        watch_args(p)
    h = sub.add_parser("history", help="aggregate saved status observations and server timestamps")
    output_arg(h)
    h.add_argument("--task-id")
    h.add_argument("--markdown", type=Path, help="new Markdown filename")
    compare = sub.add_parser("compare-seeds", help="pair two analyzed reports by seed")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.add_argument("--save", type=Path)
    a = sub.add_parser("analyze", help="offline analysis of a report, a log or a stage file")
    for key in ("report", "log", "events", "save"):
        a.add_argument("--" + key, type=Path)
    a.add_argument("--partial", action="store_true")
    a.add_argument("--markdown", type=Path, help="new Markdown filename")
    a.add_argument("--truncated", action="store_true")
    evidence_args(a)
    return main


def notify(message):
    print(json.dumps(message, ensure_ascii=False, allow_nan=False), file=sys.stderr, flush=True)


def run(args, client=None):
    client = client or Client()
    if args.cmd == "tasks":
        fields = ("id", "name", "eventSlug", "mode", "status", "dailyLimit", "timezone",
                  "openAt", "closeAt", "maxScore", "offlineOnly")
        return [{k: r[k] for k in fields if k in r} for r in client.tasks()]
    if args.cmd == "teams":
        return [dict(id=r["id"], teamName=r["teamName"]) for r in client.teams()]
    if args.cmd == "list":
        rows = client.overview()["evaluationSubmissions"]
        return [dict(visible(r), title=r.get("title")) for r in rows
                if not args.task_id or r.get("taskId") == args.task_id]
    if args.cmd == "compare-seeds":
        paired = compare_seeds(read(args.baseline), read(args.candidate))
        if args.save:
            require(not args.save.exists(), "Use a new --save filename")
            dump(args.save, paired)
        return paired
    if args.cmd == "history":
        result = archive_history(args.out, args.task_id)
        if args.markdown:
            write_summary(args.markdown, result)
        return result
    if args.cmd in ("check", "submit"):
        info = package_info(args.package, layout=args.layout, expected=args.sha256)
        if args.cmd == "check":
            return {k: v for k, v in info.items() if k != "stamp"}
    require(math.isfinite(args.full_score) and args.full_score > 0, "Invalid full score")
    stats = dict(full_score=args.full_score, points=args.points, intervals=args.interval,
                 units=unit_specs(args.unit),
                 mapping=seed_map(args.seeds.read_text(encoding="utf-8-sig")) if args.seeds else None)
    if args.csv:
        require(not args.csv.exists(), "Use a new --csv filename")
        require(not getattr(args, "brief", False) and (args.cmd != "submit" or args.watch),
                "CSV requires evidence collection")
        require(all(args.csv.resolve() != p.resolve() for p in (
            getattr(args, "save", None), getattr(args, "markdown", None)) if p),
                "Choose separate output paths")
    if args.cmd == "analyze":
        require(args.report or args.log or args.events, "Pass --report, --log or --events")
        doc = read(args.report) if args.report else None
        require(not args.report or isinstance(doc, dict), "Missing report or invalid document")
        if doc and "document" in doc:
            doc = dict(doc["document"], partial=bool(doc.get("partial") or doc["document"].get("partial")))
        text = args.log.read_text(encoding="utf-8-sig") if args.log else ""
        traces = None
        if args.events:
            rows = [decode(line) for line in args.events.read_text(encoding="utf-8-sig").splitlines()
                    if line.strip()]
            require(rows and all(isinstance(x, dict) for x in rows), "Expected JSONL event records")
            traces = parse_events(rows)
        result = analyze(doc, text, partial=args.partial or bool((doc or {}).get("partial")),
                         truncated=args.truncated, traces=traces, **stats)
        if args.markdown:
            require(not args.markdown.exists() and (not args.save or
                    args.save.resolve() != args.markdown.resolve()), "Use a new --markdown filename")
        if args.save:
            require(not args.save.exists(), "Use a new --save filename")
            dump(args.save, result)
        if args.markdown:
            write_summary(args.markdown, result)
        return result
    require(args.timeout > 0 and args.poll >= 5, "Check --timeout and --poll before submission")
    follow_args = dict(poll=args.poll, timeout=args.timeout, brief=args.brief, notify=notify, **stats)
    if args.cmd == "submit":
        require(not (args.dry_run and (args.watch or args.wait_slot)),
                "A dry run never waits or submits")
        result = deliver(client, args.out, args.package, info, task_id=args.task_id,
                         team_id=args.team_id, title=args.title, description=args.description,
                         agree=args.agree_rules, dry_run=args.dry_run, poll=args.poll,
                         wait_slot=args.wait_slot, notify=notify)
        if args.watch:
            notify(result)
            result["tracking"] = follow(client, args.out, result["platform"]["id"],
                                        watch=True, **follow_args)
        return result
    return follow(client, args.out, args.id, watch=args.cmd == "watch", **follow_args)


def compact(value):
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items() if k not in ("rounds", "timeline", "log_scores")
                or not isinstance(v, list)}
    if isinstance(value, list):
        return [compact(v) for v in value]
    return value


def main():
    cli = parser()
    args = cli.parse_args()
    try:
        result = run(args)
        if getattr(args, "csv", None):
            tracked = result.get("tracking", result)
            data = tracked.get("analysis", tracked)
            if data.get("scores", {}).get("run_rounds") or data.get("log_scores"):
                content = csv_export(tracked)
                args.csv.parent.mkdir(parents=True, exist_ok=True)
                with args.csv.open("x", encoding="utf-8-sig", newline="") as out:
                    out.write(content)
            else:
                result["csv_skipped"] = "No scored rounds available yet"
        print(json.dumps(compact(result), ensure_ascii=False, indent=2, allow_nan=False))
        if isinstance(result, dict):
            tracked = result.get("tracking", result)
            if tracked.get("timed_out") or tracked.get("analysis", {}).get("issues"):
                return 3
        return 0
    except (ValueError, RuntimeError, RemoteError) as error:
        cli.error(str(error))
    except (OSError, TypeError, KeyError, AttributeError, OverflowError, zipfile.BadZipFile) as error:
        cli.error(f"{type(error).__name__}: check local inputs, permissions and platform response format")


if __name__ == "__main__":
    sys.exit(main())
