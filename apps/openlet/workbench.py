"""Local results viewer. All online calls are read-only and opt-in."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
import os
from pathlib import Path
import re
import threading
from urllib.parse import parse_qs, urlsplit
import webbrowser

from breakdown import seed_map, unit_specs
from events import parse_events
from portal import Client, RemoteError, decode, identifier, require
from tracking import analyze, follow, lifecycle, read, visible

HERE = Path(__file__).resolve().parent
FILES = {"/": ("index.html", "text/html"), "/theme.css": ("theme.css", "text/css"),
         "/workbench.js": ("workbench.js", "text/javascript")}
LIMIT = 24 * 1024**2
REPORT_NAME = re.compile(r"(EVAL-[\w-]+)-round-report(?: \(\d+\))?\.json", re.ASCII)


def browser_values(value):
    """JS numbers cannot distinguish consecutive 64-bit seeds. Leave CLI results numeric."""
    if isinstance(value, list):
        return [browser_values(v) for v in value]
    if isinstance(value, dict):
        return {k: str(v) if k == "seed" and type(v) is int and abs(v) >= 2**53
                else browser_values(v) for k, v in value.items()}
    return value


def example():
    """Synthetic and labelled. Exercise missing rows, repeated seeds and every tab."""
    rounds, events = [], []
    for i in range(1, 49):
        good = i not in (19, 41)
        missed = i in (3, 6, 7, 14, 26, 28, 34, 35, 42, 45)
        grasp = 2 if i in (3, 7, 28, 35) else 3
        placed = 1 if i in (7, 34) else 2 if missed else 3
        penalty = 5 if i in (1, 4, 9, 12, 17, 20, 23, 29, 36, 40, 44) else 0
        c = dict(reach=15, grasp=grasp*10, place=placed*15,
                 bonus=10 if placed == 3 else 0, time_penalty=-penalty)
        score = sum(c.values())
        rounds.append(dict(round=i, valid=good, seed=9000 + (i-1) % 32,
                           values=dict(total=score, components=c)))
        if good:
            t = 0.5 + (i*13 % 11) / 10
            events.append(dict(round=i, stage="定位", at_s=t))
            for j in range(grasp):
                t += 1.8 + (i+j) % 5 * 0.35
                events.append(dict(round=i, stage="抓取", at_s=round(t, 2)))
                if j < placed:
                    t += 2.4 + (i*j) % 6 * 0.25
                    events.append(dict(round=i, stage="放置", at_s=round(t, 2)))
    doc = {"rounds": rounds}
    stats = analyze(doc, traces=parse_events(events), intervals=[("抓取", "放置")],
                    units=unit_specs(["grasp=10:3", "place=15:3", "bonus=10:1"]))
    steps = ["queued_auto", "evaluating", "scored"]
    t0 = datetime(2026, 10, 10, 9, tzinfo=timezone(timedelta(hours=8)))
    stamps = [(t0 + timedelta(seconds=n)).isoformat() for n in (0, 175, 1624)]
    entry = dict(platform=dict(id="DEMO", taskName="桌面物品分拣", status="scored",
                               score=stats["scores"]["total"]["mean"], submittedAt=stamps[0],
                               startedAt=stamps[1], scoredAt=stamps[2]),
                 timeline=[dict(status=s, first_seen=t, last_seen=t) for s, t in zip(steps, stamps)],
                 analysis=stats, demo=True)
    entry["stages"] = lifecycle([entry])
    return entry


def imported(data):
    doc = data.get("report")
    if isinstance(doc, str):
        doc = decode(doc) if doc.strip() else None
    partial = bool(data.get("partial"))
    if isinstance(doc, dict) and "document" in doc:
        partial = partial or bool(doc.get("partial"))
        doc = doc["document"]
    if doc is not None:
        require(isinstance(doc, dict), "请使用逐轮 JSON 报告")
        partial = partial or bool(doc.get("partial"))
    text = data.get("log") or ""
    raw = data.get("events") or ""
    require(doc is not None or text or raw, "请选择逐轮报告、评测日志或事件文件")
    traces = None
    if raw:
        traces = parse_events([decode(s) for s in raw.splitlines() if s.strip()])
    mappings = seed_map(data["seeds"]) if data.get("seeds") else None
    units = unit_specs((data.get("units") or "").split())
    full = float(data.get("fullScore", 100))
    require(math.isfinite(full) and full > 0, "请填写正数满分值")
    stats = analyze(doc, text, partial=partial, truncated=bool(data.get("truncated")),
                    traces=traces, units=units, mapping=mappings, full_score=full)
    if not any(k in stats for k in ("scores", "events")):
        require(stats.get("log", {}).get("attempts_seen"), "没有识别到可分析的轮次")
    return dict(analysis=stats, platform={"id": "LOCAL", "status": "local",
                "taskName": str(data.get("name") or "本地报告")[:96]})


def batch_csv(items):
    """One row per report. Never pool different tasks or treat a local mean as a leaderboard score."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    fields = sorted({k for x in items for k in x["analysis"]["scores"]["components"]})
    writer.writerow(["文件", "文件名中的评测编号", "标为部分报告", "总轮数", "有效轮数", "无效轮数",
                     "平均分", "中位数", "最低分", "最高分", "满分值", "满分轮数", "满分率",
                     "已匹配种子轮数", "不同种子数", "未知种子轮数", "冲突种子轮数"] +
                    [f"分项.{k}.{stat}" for k in fields for stat in ("样本数", "均值", "中位数")])
    for entry in items:
        scores, seeds = entry["analysis"]["scores"], entry["analysis"]["seeds"]
        total = scores["total"]
        name = entry["filename"]
        if name.lstrip().startswith(("=", "+", "-", "@")):
            name = "'" + name
        writer.writerow([name, entry["file_id"], "是" if scores["partial"] else "否",
                         scores["run_rounds"], scores["valid_rounds"], len(scores["invalid_rounds"]),
                         total["mean"], total["median"], total["min"], total["max"],
                         scores["full_score"], total["full"],
                         f'{total["full"]/total["n"]:.2%}' if total["n"] else None,
                         seeds["matched_rounds"], seeds["distinct"], len(seeds["unknown_rounds"]),
                         len(seeds["conflicting_rounds"])] +
                        [scores["components"].get(k, {}).get(stat)
                         for k in fields for stat in ("n", "mean", "median")])
    return stream.getvalue()


def import_reports(data):
    files = data.get("reports")
    require(isinstance(files, list) and files, "请选择逐轮报告")
    require(not any(data.get(k) for k in ("log", "events", "seeds", "truncated")),
            "多份报告不能共用一份日志、事件文件或种子表。请单独导入。")
    options = {k: data[k] for k in ("fullScore", "partial", "units") if k in data}
    unit_specs((options.get("units") or "").split())
    items, seen, copies, variants, failed = [], {}, [], [], []
    for file in files:
        require(isinstance(file, dict) and isinstance(file.get("name"), str)
                and isinstance(file.get("report"), str), "报告需要文件名和 JSON 文本")
        name, raw = file["name"], file["report"]
        match = REPORT_NAME.fullmatch(name)
        sid = match[1] if match else None
        # Filename is a hint for de-duplication, never an authenticated platform status.
        if sid and raw in seen.get(sid, set()):
            copies.append(name)
            continue
        try:
            item = imported(dict(options, report=raw, name=sid or name.removesuffix(".json")))
            require("scores" in item["analysis"], "没有逐轮得分")
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            failed.append(name)
            continue
        if sid:
            if sid in seen and sid not in variants:
                variants.append(sid)
            seen.setdefault(sid, set()).add(raw)
        item.update(filename=name, file_id=sid)
        items.append(item)
    require(items, "未能读取任何逐轮报告。请检查 JSON 格式和计分设置。")
    return dict(items=items, copies=copies, variants=variants, failed=failed, csv=batch_csv(items))


class Archive:
    def __init__(self, root, *, online=False, reviews=(), client=None):
        self.root, self.online, self.reviews = root, online, reviews
        self.client = client or Client()
        self.sync = threading.Lock()

    def local(self, sid):
        identifier(sid, "EVAL-")
        folder = self.root / sid
        require(not folder.is_symlink() and folder.is_dir(), "没有该评测的本地记录")
        paths = [folder / name for name in ("status.json", "stats.json", "incomplete.json")]
        require(not any(p.is_symlink() for p in paths), "不读取链接文件")
        current = read(paths[0])
        require(current and current["platform"]["id"] == sid, "评测编号不一致")
        files = [p for p in paths[1:] if p.exists()]
        if files:
            data = read(max(files, key=lambda p: p.stat().st_mtime_ns))
            require(data["platform"]["id"] == sid, "统计文件的编号不一致")
            current["analysis"] = data
            current["stale"] = data["platform"].get("status") != current["platform"].get("status")
        return current

    def review(self, sid):
        key = int(sid.removeprefix("review-"))
        require(0 <= key < len(self.reviews), "找不到这份本地报告")
        path = self.reviews[key]
        obj = read(path)
        require(isinstance(obj, dict), "不支持的本地文件")
        if "rounds" in obj or "document" in obj:
            return imported({"report": obj, "name": path.stem})
        require("scores" in obj or "log" in obj or "events" in obj, "请提供逐轮报告或分析结果")
        return dict(analysis=obj, platform=obj.get("platform") or
                    {"id": "LOCAL", "status": "local", "taskName": path.stem[:96]})

    def index(self):
        listing = []
        for i, path in enumerate(self.reviews):
            listing.append(dict(id=f"review-{i}", taskName=path.stem[:96], status="local"))
        skipped = 0
        for file in sorted(self.root.glob("EVAL-*/status.json"), reverse=True):
            try:
                if file.is_symlink() or file.parent.is_symlink():
                    continue
                info = visible(read(file)["platform"])
                require(identifier(info.get("id"), "EVAL-") == file.parent.name, "ID mismatch")
                listing.append(info)
            except (ValueError, TypeError, OSError, KeyError):
                skipped += 1
        return dict(online=self.online, records=listing, skipped=skipped)

    def api(self, path, query, data=None):
        if data is None:
            if path == "/api/records":
                return self.index()
            if path == "/api/example":
                return example()
            if path == "/api/run":
                sid = query["id"][0]
                return self.review(sid) if sid.startswith("review-") else self.local(sid)
            raise ValueError("Unknown query")
        if path == "/api/import":
            return imported(data)
        if path == "/api/batch":
            return import_reports(data)
        require(self.online and path in ("/api/lookup", "/api/account"), "未启用官网只读查询")
        with self.sync:
            if path == "/api/account":
                return {"records": [visible(r) for r in self.client.overview()["evaluationSubmissions"]]}
            sid = identifier(data.get("id"), "EVAL-")
            return follow(self.client, self.root, sid)


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalResults"
    sys_version = ""

    def log_message(self, *_args):
        pass

    def respond(self, code, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(browser_values(body), allow_nan=False, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def handle_call(self, post=False):
        try:
            host = self.headers.get("Host")
            port = self.server.server_port
            origin = self.headers.get("Origin")
            if (host not in (f"127.0.0.1:{port}", f"localhost:{port}")
                    or (origin and origin != "http://" + host)):
                return self.respond(403, {"error": "只接受本机同源请求"})
            url = urlsplit(self.path)
            if not post and url.path in FILES:
                name, kind = FILES[url.path]
                return self.respond(200, (HERE / name).read_bytes(), kind)
            if not url.path.startswith("/api/"):
                return self.respond(404, {"error": "Not found"})
            if self.headers.get("X-Workbench") != "1":
                return self.respond(403, {"error": "请从本机工作台访问"})
            data = None
            if post:
                require(self.headers.get_content_type() == "application/json", "请使用 JSON 请求")
                size = int(self.headers.get("Content-Length", 0))
                require(0 < size <= LIMIT, "单次导入请控制在 24 MB 内")
                data = decode(self.rfile.read(size))
                require(isinstance(data, dict), "请求应为 JSON 对象")
            answer = self.server.archive.api(url.path, parse_qs(url.query), data)
            return self.respond(200, answer)
        except (ConnectionError, BrokenPipeError):
            return
        except RemoteError as error:
            return self.respond(502, {"error": f"官网暂时未返回有效结果。{error}"})
        except (json.JSONDecodeError, UnicodeError):
            return self.respond(400, {"error": "请检查文件是否为 UTF-8，JSON 或 JSONL 格式是否正确。"})
        except ValueError as error:
            return self.respond(400, {"error": str(error)[:160]})
        except (OSError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            return self.respond(400, {"error": "无法读取所选记录。请检查编号和文件格式。"})

    def do_GET(self):
        self.handle_call()

    def do_POST(self):
        self.handle_call(post=True)


def make_server(archive, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.archive = archive
    return server


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=Path("runs/openlet"))
    cli.add_argument("--review", action="append", type=Path, default=[],
                     help="also show a local round report or analysis JSON, repeatable")
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--online", action="store_true", help="allow read-only access to your account")
    cli.add_argument("--open", action="store_true", help="open the local page in a browser")
    args = cli.parse_args(argv)
    if not 0 <= args.port <= 65535:
        cli.error("Invalid port")
    if args.online and not (bool(os.environ.get("OPENLET_COOKIE")) ^ bool(os.environ.get("OPENLET_TOKEN"))):
        cli.error("Online queries require exactly one valid local session variable.")
    if any(not f.is_file() for f in args.review):
        cli.error("Review file missing")
    try:
        server = make_server(Archive(args.out, online=args.online, reviews=args.review), args.port)
    except OSError:
        cli.error("Local port unavailable. Use --port 0 for an available port.")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("OpenLET results:", url, flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
