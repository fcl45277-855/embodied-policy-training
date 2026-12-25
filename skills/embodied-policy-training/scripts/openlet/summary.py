"""Self-contained, local Markdown views of the same diagnostics returned by the CLI."""

from __future__ import annotations

import html
import os
from pathlib import Path
import tempfile


def cell(value):
    if value is None or value == "":
        return "—"
    if isinstance(value, float):
        return f"{value:.6f}".rstrip("0").rstrip(".")
    text = html.escape(" ".join(str(value).split()), quote=False)
    for char in "\\|[]*_~<>!#":
        text = text.replace(char, "\\" + char)
    return text.replace(chr(96), "&#96;")


def table(lines, heading, headers, rows):
    if not rows:
        return
    lines.extend([f"## {heading}", "", "| " + " | ".join(headers) + " |",
                  "|" + "---|" * len(headers)])
    for row in rows:
        lines.append("| " + " | ".join(cell(v) for v in row) + " |")
    lines.append("")


def dist(name, stats):
    return (name, stats["n"], stats["median"], stats["mean"], stats["min"], stats["max"])


COLUMNS = ["项目", "样本数", "中位数", "均值", "最小值", "最大值"]


def history_lines(lines, history):
    table(lines, "平台状态", ["状态", "观测到的进入次数", "当前停在此处的作品数"], [
        (name, count, history["latest_status"].get(name, 0))
        for name, count in history["observed_entries"].items()])
    for key, title in [("server_intervals_s", "平台记录的耗时（秒）"),
                       ("observed_transition_s", "本机轮询观测的时间差（秒）")]:
        table(lines, title, COLUMNS, [dist(name, s) for name, s in history[key].items()])
    if history["observed_transition_s"]:
        lines.extend(["本机时间差从首次看到一个状态算到首次看到下一个状态。"
                      "轮询间隔和停查都可能影响它，不能据此推定官方排队时长。", ""])


def score_lines(lines, scores):
    n, full = scores["valid_rounds"], scores["total"]["full"]
    rate = f"{100*full/n:.2f}%" if n else "—"
    if scores["partial"]:
        lines.extend(["**逐轮数据不完整或尚未最终确认。下列统计仅涉及已收到的轮次。**", ""])
    lines.extend([f"收到 {scores['run_rounds']} 轮，有效 {n} 轮，无效 {len(scores['invalid_rounds'])} 轮。"
                  f"其中 {full} 轮拿到满分，满分率 {rate}。", ""])
    table(lines, "有效轮次得分", COLUMNS + ["满分次数"], [
        (*dist(label, scores[key]), scores[key]["full"]) for label, key in (
            ("总分", "total"), ("动作分项小计", "action_points"),
            ("动作分项齐全的轮次", "complete_action_points"))])
    table(lines, "逐项统计", ["字段", "样本数", "缺失", "正数轮", "零值轮", "负数轮", "中位数", "均值"], [
        (name, s["n"], s["missing"], s["positive_rounds"], s["zero_rounds"],
         s["negative_rounds"], s["median"], s["mean"]) for name, s in scores["components"].items()])
    keys = "、".join(cell(k) for k in scores["point_keys"]) or "未提供"
    lines.extend([f"动作分项为 {keys}。分项按各自原单位统计。缺失值不按零分处理。", ""])
    if scores["alerts"]:
        lines.extend([f"- {cell(msg)}" for msg in scores["alerts"]] + [""])
    if scores["invalid_rounds"]:
        lines.extend(["无效轮次为 " + "、".join(map(str, scores["invalid_rounds"])) + "。", ""])


def event_lines(lines, group, source):
    lines.extend([f"## {source}的统计范围", "",
                  f"观察到 {group['attempts_seen']} 次尝试，其中额外尝试 {group['extra_attempts']} 次。"
                  f"符合统计条件的轮次有 {group['sample_rounds']} 轮。", ""])
    if group["truncated"]:
        lines.extend(["**日志被截断。事件次数仅表示当前可见记录，不计算跨缺口的阶段间隔。**", ""])
    if group["unmatched_valid_rounds"] or group["score_mismatch_rounds"]:
        lines.extend([f"未匹配的有效轮次有 {len(group['unmatched_valid_rounds'])} 轮，"
                      f"其中结算分数不一致的有 {len(group['score_mismatch_rounds'])} 轮。", ""])
    if group["clock"] == "wall_s_from_round_preparation":
        lines.extend(["事件时间从该轮准备评测起算，包含启动等待。仿真时长单独列出。", ""])
        table(lines, "计时记录", COLUMNS, [
            dist("准备到结算的墙钟时间（秒）", group["prepare_to_settle_wall_s"]),
            dist("仿真时长（秒）", group["sim_duration_s"]), dist("单次推理（毫秒）", group["inference_ms"])])
    else:
        lines.extend(["事件时间采用自定义文件中从本轮起点算起的秒数。", ""])
    stages = group["stages"]
    table(lines, source + "的阶段事件", ["事件", "总次数", "覆盖轮数", "每轮次数中位数",
          "有时间的次数", "发生时间中位数（秒）"], [
              (key, s["events"], s["rounds"], s["count_per_round"]["median"],
               s["at_s"]["n"], s["at_s"]["median"]) for key, s in stages.items()])
    table(lines, source + "中同一事件的各次时间", ["事件", "第几次", "覆盖轮数", "时间样本数",
          "中位数（秒）", "均值（秒）"], [
              (key, e["index"], e["rounds"], e["at_s"]["n"], e["at_s"]["median"], e["at_s"]["mean"])
              for key, s in stages.items() for e in s["occurrences"]])
    for section, key in [("指定阶段间隔", "intervals"), ("相邻正向事件间隔", "adjacent_positive_stages")]:
        table(lines, source + "的" + section + "（秒）", COLUMNS, [
            dist(f"{r['start']} → {r['end']}", r["duration_s"]) for r in group[key]])
    if group.get("notices"):
        table(lines, "日志提示", ["提示", "出现次数"], list(group["notices"].items()))


def render(result):
    lines = ["# 仿真评测记录", ""]
    if "platform" in result:
        platform = result["platform"]
        table(lines, "当前评测", ["编号", "任务", "平台状态", "平台记录分数", "查询时间"], [
            (platform["id"], platform.get("taskName") or platform.get("taskId"),
             platform["status"], platform.get("score"), result.get("retrieved_at"))])
        if platform["status"] not in {"scored", "published"}:
            lines.extend(["平台当前未确认有效成绩。逐轮统计不能代替平台结论。", ""])
    if "observed_entries" in result:
        history_lines(lines, result)
    if "stages" in result:
        history_lines(lines, result["stages"])
    data = result.get("analysis", result)
    if data.get("issues"):
        lines.extend(["**部分证据读取或校验失败，请凭原编号重新查询。**", ""])
    if data.get("alerts"):
        lines.extend(["检测到 " + "、".join(cell(s) for s in data["alerts"]) + "。", ""])
    if "scores" in data:
        score_lines(lines, data["scores"])
    if "credits" in data:
        table(lines, "按计分规则折算的得分次数", ["分项", "每次分值", "累计次数", "可折算轮数",
              "每轮中位数", "达到上限轮数", "缺失轮数", "不符合规则"], [
                  (k, s["points_per_credit"], s["total"], s["distribution"]["n"],
                   s["distribution"]["median"], s["maximum_rounds"],
                   len(s["missing_rounds"]), len(s["inconsistent_rounds"]))
                  for k, s in data["credits"].items()])
        lines.extend(["折算次数表示获得了几次计分，不能说明一共尝试了几次。", ""])
    if "seeds" in data:
        info = data["seeds"]
        lines.extend(["## 随机种子", "", f"已匹配 {info['matched_rounds']} 轮，共 {info['distinct']} 个种子。"
                      f"未知 {len(info['unknown_rounds'])} 轮，冲突 {len(info['conflicting_rounds'])} 轮。", ""])
        table(lines, "按种子查看成绩", ["种子", "轮号", "有效次数", "中位数", "最低分", "最高分", "满分次数"], [
            (g["seed"], "、".join(map(str, g["rounds"])), g["total"]["n"], g["total"]["median"],
             g["total"]["min"], g["total"]["max"], g["full"]) for g in info["groups"]])
    for key, label in (("log", "日志"), ("events", "自定义事件")):
        if key in data:
            event_lines(lines, data[key], label)
    if "scores" in data and "log" not in data and "events" not in data:
        lines.extend(["只有逐轮报告。没有动作事件记录，无法确定各次动作的具体时间。", ""])
    lines.append("表中的 — 表示没有可计算的数据。零分与缺失值分别统计。")
    return "\n".join(lines) + "\n"


def write_summary(path, result, *, replace=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = render(result)
    if not replace:
        with path.open("x", encoding="utf-8", newline="\n") as out:
            out.write(body)
        return
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False, newline="\n") as out:
            tmp = Path(out.name)
            out.write(body)
            out.flush()
            os.fsync(out.fileno())
        tmp.replace(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
