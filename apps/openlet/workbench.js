"use strict";

const $ = (s) => document.querySelector(s);
const icons = {
  x: "M6 6l12 12M6 18L18 6",
  menu: "M3 6h18M3 12h18M3 18h18",
  search: "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M16 16l5 5",
  upload: "M12 16V3M6 9l6-6 6 6M4 15v5h16v-5",
  download: "M12 3v13M6 10l6 6 6-6M4 16v5h16v-5",
  refresh: "M3 12a9 9 0 0 1 15.4-6.4L21 8M21 3v5h-5M21 12a9 9 0 0 1-15.4 6.4L3 16M3 21v-5h5",
  help: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M9 9a3 3 0 1 1 4 3c-1 .5-1 1.5-1 2M12 17v.1",
  globe: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M3 12h18M12 3c6 5 6 13 0 18-6-5-6-13 0-18",
  target: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 12h.01",
  chart: "M4 20V9M10 20V4M16 20v-7M22 20V7",
  median: "M4 6h16M4 18h16M7 12h10M12 9v6",
  done: "M20 7L10 17l-5-5M21 12a9 9 0 1 1-5-8.1",
  copy: "M8 8h12v13H8zM15 5V3H4v13h1",
  left: "M15 5l-7 7 7 7",
  right: "M9 5l7 7-7 7",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 11v5M12 7.8v.1",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l4 2",
};
const icon = (k) =>
  `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${icons[k]}"/></svg>`;
document.querySelectorAll("[data-i]").forEach((x) => (x.innerHTML = icon(x.dataset.i)));
const escapeMap = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (k) => escapeMap[k]);
const num = (v, d = 2) => (Number.isFinite(v) ? (+v.toFixed(d)).toString() : "—");
const pct = (v, n) => (n ? num((v * 100) / n, 1) + "%" : "—");
const dt = (t) =>
  t && Number.isFinite(Date.parse(t))
    ? new Date(t).toLocaleString("zh-CN", { hour12: false, timeZone: "Asia/Shanghai" })
    : "—";
const names = {
  edge: "推到边缘",
  bin: "进入收纳盒",
  bonus: "全部完成奖励",
  grasp: "抓取",
  reach: "定位",
  place: "放置",
  lever: "拨杆",
  base_arrivals: "到达",
  time_penalty: "超时扣分",
  over_sec: "超时秒数",
  left_lift: "左手提起",
  right_lift: "右手提起",
  scan: "扫描",
  sort: "分拣",
};
const label = (name) => (Object.hasOwn(names, name) ? names[name] : name);
const states = {
  queued_auto: "排队中",
  evaluating: "正在评测",
  scored: "已评分",
  published: "已发布",
  invalid: "评测作废",
  failed: "评测失败",
  cancelled: "已取消",
  canceled: "已取消",
  rejected: "已拒绝",
  needs_info: "待补充",
  pending_precheck: "等待预检",
  precheck_passed: "预检通过",
  queued_robot: "真机排队",
  local: "本地报告",
  completed: "已结束",
  finished: "已结束",
  void: "已作废",
  voided: "已作废",
};
const stateName = (key) => (Object.hasOwn(states, key) ? states[key] : key || "未确认");
const done = (key) => ["scored", "published"].includes(key);
const failed = (key) =>
  ["invalid", "failed", "void", "voided", "cancelled", "canceled", "rejected"].includes(key);
const ended = (key) => done(key) || failed(key) || ["finished", "completed", "needs_info"].includes(key);
const tone = (key) => (done(key) ? "ok" : failed(key) ? "bad" : key === "local" ? "" : "wait");
const badge = (k) => `<span class="tag ${tone(k)}"><i></i>${esc(stateName(k))}</span>`;
const note = (msg) => `<div class="notice">${icon("info")}<span>${esc(msg)}</span></div>`;
const empty = (heading, detail, act = "") =>
  `<div class="card empty"><h2>${esc(heading)}</h2>${esc(detail)}${act}</div>`;
const info = (k, v) => `<div class="listline"><span>${esc(k)}</span><b>${esc(v)}</b></div>`;
const box = (title, headers, rows) =>
  rows.length
    ? `<section class="card table-card"><div class="table-head"><h2>${esc(title)}</h2></div>
  <div class="scroll"><table><thead><tr>${headers.map((v) => `<th>${esc(v)}</th>`).join("")}</tr></thead>
  <tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></section>`
    : "";
const metric = (i, k, value, desc) =>
  `<div class="metric"><div class="label">${icon(i)}${esc(k)}</div><strong>${value}</strong><p>${esc(desc)}</p></div>`;
const demoItem = { id: "DEMO", taskName: "桌面物品分拣", status: "scored", demo: true };
const s = {
  records: [],
  imports: [],
  online: false,
  current: "",
  item: null,
  tab: "scores",
  group: "round",
  q: "",
  filter: "all",
  page: 0,
  sort: "round",
  desc: false,
  stat: "mean",
  auto: false,
  pending: 0,
};
const stats = () => s.item?.analysis || {};
const scores = () => stats().scores || {};
const cap = () => scores().full_score || 100;
const rows = () => scores().rounds || stats().log_scores || [];
const fields = () => Object.keys(scores().components || {});
const fullCount = () => rows().filter((r) => r.total === cap()).length;
const currentMeta = () => s.item?.platform || {};
const isRemote = () => s.current.startsWith("EVAL-");
const allRecords = () => [...s.imports.map((r) => r.platform), ...s.records, demoItem];
let toastTimer;
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 4100);
}

async function api(path, data) {
  const init = { headers: { "X-Workbench": "1" } };
  if (data) {
    init.method = "POST";
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(data);
  }
  let response;
  try {
    response = await fetch("/api/" + path, init);
  } catch {
    throw Error("无法连接本地工作台，请检查服务是否仍在运行。");
  }
  const body = await response.json();
  if (!response.ok) throw Error(body.error || "读取失败");
  return body;
}
function sidebar() {
  const f = $("#filterRuns").value.trim().toLowerCase();
  const list = allRecords().filter((r) =>
    [r.taskName, r.id, r.localName].join(" ").toLowerCase().includes(f),
  );
  $("#runCount").textContent = allRecords().length;
  $("#runs").innerHTML =
    list
      .map((r) => {
        const alias = r.demo
          ? "内置示例 · 模拟数据"
          : r.localName || (r.id.startsWith("review-") ? "本地分析文件" : r.id);
        const grade = done(r.status) && !r.demo ? num(r.score) : "";
        return `<button data-run="${esc(r.id)}" class="run ${s.current === r.id ? "on" : ""}">
      <span class="rname">${esc(r.taskName || r.taskId || "评测记录")}</span><span class="info">${esc(alias)}</span>
      <span class="bottom"><span class="${tone(r.status)}"><i></i>${r.demo ? "示例数据" : esc(stateName(r.status))}</span><b>${grade}</b></span></button>`;
      })
      .join("") || '<div class="side-note">没有匹配的评测</div>';
  $("#mode").classList.toggle("online", s.online);
  $("#mode span").textContent = s.online ? "官网只读查询已启用" : "本地模式";
}
function resetGrid() {
  Object.assign(s, {
    q: "",
    page: 0,
    filter: "all",
    sort: s.group === "seed" ? "seed" : "round",
    desc: false,
  });
}
function rail(show) {
  $("#rail").classList.toggle("show", show);
  $("#veil").hidden = !show;
}
function addRecord(rec) {
  const idx = s.records.findIndex((r) => r.id === rec.id);
  if (idx === -1) s.records.unshift(rec);
  else s.records[idx] = { ...s.records[idx], ...rec };
}
function setItem(id, item) {
  if (id !== s.current) {
    Object.assign(s, { tab: "scores", group: "round", stat: "mean", auto: false });
    resetGrid();
    if (!item.analysis?.scores && !item.analysis?.log_scores)
      s.tab = item.analysis?.events || item.analysis?.log ? "events" : "timeline";
  }
  s.current = id;
  s.item = item;
  if (id.startsWith("EVAL-")) addRecord(item.platform);
  if (ended(item.platform?.status)) s.auto = false;
  rail(false);
  sidebar();
  render();
}
async function select(id, fromSite = false) {
  const key = ++s.pending;
  const local = s.imports.find((x) => x.platform.id === id);
  const online = fromSite || (s.online && s.records.find((x) => x.id === id)?.remote);
  const item =
    local ||
    (id === "DEMO"
      ? await api("example")
      : online
        ? await api("lookup", { id })
        : await api("run?id=" + encodeURIComponent(id)));
  if (key === s.pending) setItem(id, item);
}
async function reload() {
  const index = await api("records");
  s.records = index.records;
  s.online = index.online;
  if (index.skipped) toast("有 " + index.skipped + " 个本地记录无法读取");
  sidebar();
  const current = allRecords().some((r) => r.id === s.current) ? s.current : allRecords()[0].id;
  await select(current);
}

function render() {
  const p = currentMeta(),
    a = stats(),
    local = p.status === "local",
    demo = s.item.demo;
  $("#name").textContent = p.taskName || p.taskId || "评测详情";
  $("#status").innerHTML = badge(p.status);
  const sid = demo ? "演示场景" : local ? s.item.filename || "本地导入" : p.id;
  $("#subtitle").innerHTML =
    `${demo ? '<span class="demo">模拟数据</span>' : ""}<span class="mono">${esc(sid)}</span>
    ${isRemote() ? '<button data-act="copy" aria-label="复制评测编号">' + icon("copy") + "</button>" : ""}
    ${p.submittedAt ? `<span>·</span>提交于 ${esc(dt(p.submittedAt))}（北京时间）` : ""}
    ${done(p.status) ? `<span>·</span>${demo ? "示例" : "官方"}成绩 ${num(p.score)}` : ""}`;
  $("#tabs")
    .querySelectorAll("[data-tab]")
    .forEach((b) => {
      b.classList.toggle("selected", b.dataset.tab === s.tab);
      b.setAttribute("aria-pressed", String(b.dataset.tab === s.tab));
    });
  $("#watchControls").innerHTML = isRemote()
    ? `${!ended(p.status) ? `<label><input type="checkbox" id="auto" ${s.auto ? "checked" : ""}>每 30 秒刷新</label>` : ""}
    <button data-act="refresh" class="link">${icon("refresh")}刷新${s.online ? "官网" : "本地记录"}</button>`
    : s.item.batch
      ? `<button data-act="batchCsv" class="link">${icon("download")}导出本批汇总 · ${s.item.batch.size} 份</button>`
      : "";
  const msgs = [];
  if (s.item.batch) msgs.push(...s.item.batch.notices);
  if (failed(p.status)) msgs.push("本次作品没有有效官方成绩。下面仅展示采集到的记录。");
  if (scores().alerts?.length)
    msgs.push("部分分项缺失或汇总与逐轮数据不一致。分项小计仅包含有记录的字段，请核对原始报告。");
  if (s.item.stale) msgs.push("当前状态已变化。这些统计来自上一次读取，请刷新官网记录。");
  if (scores().partial || a.log?.truncated)
    msgs.push("报告尚不完整或日志有截断。统计只覆盖收到的记录。");
  if (a.seeds?.conflicting_rounds?.length)
    msgs.push("发现 " + a.seeds.conflicting_rounds.length + " 轮种子冲突，已从种子统计中排除。");
  if (Object.keys(a.issues || {}).length) msgs.push("部分评测证据读取失败，请用相同编号重新查询。");
  if (a.alerts?.length) msgs.push("日志提示 · " + a.alerts.join("、"));
  if (!a.scores && a.log_scores?.length) msgs.push("得分来自日志中的结算记录，尚未与逐轮报告核对。");
  $("#message").innerHTML = msgs.map(note).join("");
  $("#content").innerHTML =
    s.tab === "scores" ? overview() : s.tab === "events" ? eventView() : timeline();
  if ($("#grid")) {
    renderTable();
    drawChart();
  }
}
function overview() {
  const r = rows(),
    n = r.length,
    a = stats(),
    score = scores(),
    values = r.map((r) => r.total).sort((a, b) => a - b);
  if (!n && !score.run_rounds)
    return empty(
      "还没有有效轮次",
      "可以查看提交进度，或导入含逐轮得分的报告。",
      '<button class="btn" data-act="import">导入数据</button>',
    );
  const avg = n ? values.reduce((p, x) => p + x, 0) / n : null;
  const median = n ? (values[Math.floor(n / 2)] + values[Math.floor((n - 1) / 2)]) / 2 : null;
  const full = fullCount(),
    max = cap(),
    all = score.run_rounds ?? n;
  return `<div class="kpis">
    ${metric("chart", "平均得分", num(avg) + "<small> / " + num(max) + "</small>", "有效 " + n + " 轮，共 " + all + " 轮")}
    ${metric("median", "得分中位数", num(median), "最低 " + num(values[0]) + "  ·  最高 " + num(values.at(-1)))}
    ${metric("target", "满分率", pct(full, n), full + " 轮满分，" + (n - full) + " 轮未满分")}
    ${metric("done", "已识别种子", num(a.seeds?.distinct), a.seeds?.matched_rounds ? "匹配 " + a.seeds.matched_rounds + " / " + n + " 轮" : "请补充日志或种子表")}
  </div>
  <div class="panels">
    <section class="card panel"><div class="between"><h2>逐轮得分</h2>
      <div class="legend"><span><i></i>总分</span><span><i class="dashed"></i>中位数 ${num(median)}</span></div>
    </div>
    <div id="chart" class="chart"></div>
    <div class="chart-info"><span>点击数据点查看该轮详情</span><span>${(score.invalid_rounds || []).length} 轮无效</span></div>
    </section>
    <section class="card panel" id="components">${components()}</section>
  </div>
  <section class="card table-card">
    <div class="table-head">
      <div class="row"><h2>成绩明细</h2><div class="switch">
        <button data-group="round" class="${s.group === "round" ? "on" : ""}">按轮次</button>
        <button data-group="seed" class="${s.group === "seed" ? "on" : ""}">按种子</button></div></div>
      <div class="row"><label class="find">${icon("search")}<input aria-label="查找轮次或种子" id="find" placeholder="轮次或种子" type="search" value="${esc(s.q)}"></label>
      <select id="filter" aria-label="筛选成绩">
        ${[
          ["all", "全部成绩"],
          ["lost", "未满分"],
          ["full", "满分"],
          ["invalid", "无效轮"],
          ["unknown", "未知种子"],
        ]
          .filter(([k]) => s.group === "round" || !["invalid", "unknown"].includes(k))
          .map(([k, v]) => `<option value="${k}" ${s.filter === k ? "selected" : ""}>${v}</option>`)
          .join("")}</select>
      <button class="btn slim" id="export" data-act="export">${icon("download")}导出 CSV</button></div>
    </div><div id="grid"></div>
  </section>`;
}
function components() {
  const map = scores().components || {},
    keys = scores().point_keys || [],
    stat = s.stat;
  const top = Math.max(1, ...keys.map((k) => map[k]?.max || 0));
  const colors = ["#3268ee", "#16a58e", "#7772de", "#ed9b3c", "#3c9fca"];
  return `<div class="between"><h2>分项得分</h2><div class="switch">
    <button class="${stat === "mean" ? "on" : ""}" data-stat="mean">均值</button>
    <button class="${stat === "median" ? "on" : ""}" data-stat="median">中位数</button></div></div>
    ${
      keys.length
        ? `<div class="bars">${keys
            .map((k, i) => {
              const v = map[k]?.[stat],
                width = Number.isFinite(v) ? Math.min(100, Math.max(0, (v / top) * 100)) : 0;
              return `<div title="${esc(k)}"><div class="bar-label"><span>${esc(label(k))}</span>
        <b>${num(v)}<em>n=${num(map[k]?.n)}</em></b></div><div class="bar"><i style="width:${width}%;--bar:${colors[i % 5]}"></i></div></div>`;
            })
            .join("")}</div><p class="small">条长按分值比较，缺失项未计入。</p>`
        : '<p class="empty compact">没有分项字段</p>'
    }`;
}
function drawChart() {
  const node = $("#chart");
  if (!node || !s.item) return;
  const data = rows();
  if (!data.length) {
    node.innerHTML = '<div class="empty">暂无有效成绩</div>';
    return;
  }
  const w = Math.max(200, node.clientWidth),
    h = node.clientHeight,
    x0 = 37,
    x1 = w - 15,
    y0 = 15,
    y1 = h - 28;
  const minRound = Math.min(1, ...data.map((r) => r.round)),
    last = Math.max(scores().run_rounds || 1, ...data.map((r) => r.round));
  const high = Math.max(cap(), ...data.map((r) => r.total)),
    low = Math.min(0, ...data.map((r) => r.total));
  const x = (v) =>
    last === minRound ? (x0 + x1) / 2 : x0 + ((v - minRound) * (x1 - x0)) / (last - minRound);
  const y = (v) => y0 + ((high - v) / (high - low)) * (y1 - y0);
  const v = data.map((r) => r.total).sort((a, b) => a - b),
    mid = (v[Math.floor(v.length / 2)] + v[Math.floor((v.length - 1) / 2)]) / 2;
  const path = data
    .map(
      (r, i) =>
        (i === 0 || data[i - 1].round + 1 !== r.round ? "M" : "L") + x(r.round) + "," + y(r.total),
    )
    .join(" ");
  const step = Math.max(1, Math.ceil((last - minRound) / (w / 62)));
  let plot = "";
  for (let i = 0; i < 5; i++) {
    const val = low + ((high - low) * i) / 4,
      pos = y(val);
    plot += `<line class="grid" x1="${x0}" x2="${x1}" y1="${pos}" y2="${pos}"/>
      <text x="${x0 - 9}" y="${pos + 4}" text-anchor="end">${num(val, 1)}</text>`;
  }
  const ticks = [minRound];
  for (let i = step; i < last; i += step)
    if (x(i) - x(minRound) > 28 && x(last) - x(i) > 28) ticks.push(i);
  if (last !== minRound) ticks.push(last);
  plot += ticks
    .map((i) => `<text x="${x(i)}" y="${h - 5}" text-anchor="middle">${Number(i)}</text>`)
    .join("");
  plot += `<line x1="${x0}" x2="${x1}" y1="${y(mid)}" y2="${y(mid)}" stroke="#d88418" stroke-width="1.6" stroke-dasharray="5 5"/>
    <path d="${path}" fill="none" stroke="#487af5" stroke-width="1.85" stroke-linejoin="round"/>`;
  plot += data
    .map(
      (r) => `<circle class="dot" data-dot="${Number(r.round)}" cx="${x(r.round)}" cy="${y(r.total)}"
    r="${data.length > 70 ? 2.7 : 3.3}" fill="#3268ee" stroke="#fff" stroke-width="1"/>`,
    )
    .join("");
  node.innerHTML = `<svg role="img" aria-label="各轮得分折线图，明细见下方表格" viewBox="0 0 ${w} ${h}">${plot}</svg>`;
}

function viewRows() {
  const seedMode = s.group === "seed",
    unknown = new Set(stats().seeds?.conflicting_rounds || []);
  const headers = seedMode
    ? [
        ["seed", "种子"],
        ["count", "轮数"],
        ["total", "中位数"],
        ["min", "最低"],
        ["max", "最高"],
        ["full", "满分次数"],
      ]
    : [
        ["round", "轮次"],
        ["seed", "种子"],
        ["total", "总分"],
        ["observed_points", "动作分项小计"],
      ];
  fields().forEach((k, i) => headers.push(["col" + i, label(k) + (seedMode ? " 中位数" : "")]));
  const credits = Object.keys(stats().credits || {});
  if (!seedMode) credits.forEach((k, i) => headers.push(["n" + i, label(k) + " 次数"]));
  let data;
  if (seedMode) {
    data = (stats().seeds?.groups || []).map((g) => ({
      seed: g.seed,
      count: g.total.n,
      total: g.total.median,
      min: g.total.min,
      max: g.total.max,
      full: g.full,
      key: g.seed,
      allFull: g.full === g.total.n,
      rounds: g.rounds,
      parts: g.components,
    }));
  } else {
    data = rows().map((r) => ({
      ...r,
      key: r.round,
      allFull: r.total === cap(),
      conflict: unknown.has(r.round),
      parts: r.components,
    }));
    for (const round of scores().invalid_rounds || []) data.push({ round, key: round, invalid: true });
  }
  for (const r of data) {
    fields().forEach((key, i) => (r["col" + i] = seedMode ? r.parts?.[key]?.median : r.parts?.[key]));
    credits.forEach((key, i) => (r["n" + i] = r.credits?.[key]));
  }
  data = data.filter((r) => {
    if (s.filter === "invalid" && !r.invalid) return false;
    if (s.filter === "lost" && (r.invalid || r.allFull)) return false;
    if (s.filter === "full" && !r.allFull) return false;
    if (s.filter === "unknown" && (r.invalid || r.seed != null)) return false;
    const q = s.q.trim();
    return !q || [r.seed, ...(r.rounds || [r.round])].some((v) => v != null && String(v).includes(q));
  });
  data.sort((a, b) => {
    const u = a[s.sort],
      v = b[s.sort];
    if (u == null || v == null) return (u == null) - (v == null);
    if (s.sort === "seed" && /^-?\d+$/.test(u) && /^-?\d+$/.test(v)) {
      const left = BigInt(u),
        right = BigInt(v);
      return (s.desc ? -1 : 1) * ((left > right) - (left < right));
    }
    return (s.desc ? -1 : 1) * (u - v);
  });
  return { data, headers };
}
function renderTable() {
  const { data, headers } = viewRows(),
    size = 10,
    pages = Math.max(1, Math.ceil(data.length / size));
  s.page = Math.min(s.page, pages - 1);
  $("#export").disabled = !data.length;
  if (!data.length) {
    const unknown = s.group === "seed" && !stats().seeds?.distinct;
    $("#grid").innerHTML =
      `<div class="empty">${unknown ? "没有可核对的种子。请配合本次运行的详细日志或 round,seed 文件导入。" : "没有符合当前筛选条件的记录"}</div>`;
    return;
  }
  const show = (r, k) => {
    if (k === "round") return "第 " + num(r.round) + " 轮";
    if (k === "seed" && r.seed == null)
      return `<span class="dim">${r.invalid ? "—" : r.conflict ? "冲突" : "未知"}</span>`;
    if (k === "seed") return esc(r.seed);
    if (k === "total")
      return r.invalid
        ? '<span class="tag bad">无效</span>'
        : `<span class="${r.total === cap() ? "mark" : "warn"}">${num(r.total)}</span>`;
    return num(r[k]);
  };
  $("#grid").innerHTML = `<div class="scroll"><table><thead><tr>
    ${headers.map(([k, v]) => `<th><button data-sort="${k}">${esc(v)} ${s.sort === k ? (s.desc ? "↓" : "↑") : ""}</button></th>`).join("")}
    </tr></thead><tbody>${data
      .slice(s.page * size, s.page * size + size)
      .map(
        (r) =>
          `<tr data-row="${esc(r.key)}" tabindex="0">${headers.map(([k]) => `<td>${show(r, k)}</td>`).join("")}</tr>`,
      )
      .join("")}
    </tbody></table></div><div class="pager between"><span>共 ${data.length} 条</span><div class="row">
      <button data-page="-1" aria-label="上一页" ${s.page ? "" : "disabled"}>${icon("left")}</button>
      ${s.page + 1} / ${pages}
      <button data-page="1" aria-label="下一页" ${s.page + 1 < pages ? "" : "disabled"}>${icon("right")}</button>
    </div></div>`;
}
function saveCsv() {
  const { headers, data } = viewRows(),
    round = s.group === "round";
  const quote = (v) => {
    let str = String(v ?? "");
    if (typeof v === "string" && /^\s*[+=@-]/.test(str) && !/^-\d+$/.test(str)) str = "'" + str;
    return '"' + str.replaceAll('"', '""') + '"';
  };
  const items = [headers.map(([k, v]) => v).concat(round ? ["状态", "种子状态"] : ["轮号"])];
  for (const r of data) {
    const values = headers.map(([k]) => r[k]);
    if (round)
      values.push(
        r.invalid ? "无效" : "有效",
        r.invalid ? "" : r.conflict ? "冲突" : r.seed == null ? "未知" : "已匹配",
      );
    else values.push(r.rounds.join("/"));
    items.push(values);
  }
  downloadCsv(
    "evaluation-" + s.group + ".csv",
    items.map((row) => row.map(quote).join(",")).join("\r\n"),
  );
  toast("已导出筛选后的 " + data.length + " 条记录");
}
function downloadCsv(name, csv) {
  const blob = new Blob(["\ufeff", csv], {
    type: "text/csv;charset=utf-8",
  });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function trace(label, meta, value) {
  return `<div class="trace"><div class="between"><b>${esc(label)}</b><span>${esc(value)}</span></div><div class="small">${esc(meta)}</div></div>`;
}
function eventView() {
  const a = stats();
  let html = "";
  if (a.credits) {
    html += box(
      "按计分规则折算",
      ["分项", "每次分值", "得分次数", "每轮中位数", "达到上限的轮数", "缺失轮数", "异常轮数"],
      Object.entries(a.credits).map(([k, v]) => [
        label(k),
        num(v.points_per_credit),
        v.total,
        num(v.distribution.median),
        num(v.maximum_rounds),
        v.missing_rounds.length,
        v.inconsistent_rounds.length,
      ]),
    );
  }
  for (const [k, title] of [
    ["log", "评测日志"],
    ["events", "自定义事件"],
  ]) {
    const g = a[k];
    if (!g) continue;
    const from =
      k === "log" ? "时间从该轮准备评测起算，包含初始化等待。" : "采用事件文件里记录的相对时间。";
    html += `<h2 class="stage-group">${title}</h2><div class="card body-note">共观察 ${num(g.attempts_seen)} 次尝试，含 ${num(g.extra_attempts)} 次额外尝试。纳入 ${num(g.sample_rounds)} 轮。${from} 无时间戳时只计次数。</div>`;
    if (g.unmatched_valid_rounds?.length)
      html += note(
        "未匹配到 " +
          g.unmatched_valid_rounds.length +
          " 个有效回合。其中有 " +
          g.score_mismatch_rounds.length +
          " 个回合与日志不一致。",
      );
    const stages = Object.entries(g.stages || {});
    html += box(
      "阶段事件",
      ["事件名称", "事件总数", "覆盖轮数", "每轮次数中位数", "时间样本数", "发生时间中位数 (秒)"],
      stages.map(([name, t]) => [
        name,
        t.events,
        t.rounds,
        num(t.count_per_round.median),
        t.at_s.n,
        num(t.at_s.median, 3),
      ]),
    );
    html += box(
      "每次事件的时间",
      ["事件名称", "第几次", "覆盖轮数", "时间样本数", "中位数 (秒)", "均值 (秒)"],
      stages.flatMap(([name, t]) =>
        t.occurrences.map((x) => [
          name,
          x.index,
          x.rounds,
          x.at_s.n,
          num(x.at_s.median, 3),
          num(x.at_s.mean, 3),
        ]),
      ),
    );
    const timing = (pair) => [
      pair.start + " → " + pair.end,
      pair.duration_s.n,
      num(pair.duration_s.median, 3),
      num(pair.duration_s.mean, 3),
      num(pair.duration_s.min, 3),
      num(pair.duration_s.max, 3),
    ];
    for (const [prop, heading] of [
      ["intervals", "指定阶段间隔"],
      ["adjacent_positive_stages", "相邻正向事件间隔"],
    ]) {
      html += box(
        heading,
        ["阶段", "样本数", "中位数 (秒)", "均值 (秒)", "最短 (秒)", "最长 (秒)"],
        g[prop].map(timing),
      );
    }
    if (k === "log") {
      html += box(
        "运行计时",
        ["项目", "样本数", "中位数", "平均"],
        [
          ["准备到结算（秒）", g.prepare_to_settle_wall_s],
          ["仿真耗时（秒）", g.sim_duration_s],
          ["推理（毫秒）", g.inference_ms],
        ].map(([key, val]) => [key, val.n, num(val.median, 3), num(val.mean, 3)]),
      );
    }
  }
  return (
    html ||
    empty(
      "缺少阶段事件",
      "请配合本次评测的日志或事件文件重新导入。只有逐轮得分时不能推断动作时间。",
      '<button class="btn" data-act="import">导入数据</button>',
    )
  );
}
function timeline() {
  const t = s.item.timeline || [],
    h = s.item.stages || {};
  if (!t.length)
    return empty(
      "没有提交进度记录",
      "本地报告只有轮次数据。可从左侧选择提交记录，或按官网评测编号查询。",
      '<button class="btn" data-act="lookup">官网查询</button>',
    );
  const stamps = Object.entries(h.server_intervals_s || {});
  const names = {
    submittedAt: "提交",
    queuedAt: "排队",
    startedAt: "开始",
    completedAt: "结束",
    scoredAt: "评分",
    publishedAt: "发布",
  };
  return (
    `<section class="card panel table-card"><h2>状态变化</h2><p class="small">按北京时间显示本机首次看到该状态的时刻，实际发生时间可能更早。</p>
    ${t.map((x) => trace(stateName(x.status), dt(x.first_seen), x.last_seen && x.last_seen !== x.first_seen ? "最后观测 " + dt(x.last_seen) : "")).join("")}</section>` +
    box(
      "服务端时间差",
      ["阶段", "记录数", "中位数（秒）"],
      stamps.map(([k, x]) => [
        k
          .split(" -> ")
          .map((i) => names[i] || i)
          .join(" → "),
        x.n,
        num(x.median, 3),
      ]),
    ) +
    box(
      "本机轮询观测",
      ["状态", "观测到的次数", "到下一状态的中位时间（秒）"],
      Object.entries(h.observed_entries || {}).map(([k, count]) => [
        stateName(k),
        count,
        num(h.observed_transition_s?.[k]?.median, 3),
      ]),
    )
  );
}

function dialog(title, body) {
  $("#modalTitle").textContent = title;
  $("#body").innerHTML = body;
  if (!$("#modal").open) $("#modal").showModal();
  $("#modal").scrollTop = 0;
}
function detail(id, seedMode = false) {
  if (seedMode) {
    const g = stats().seeds?.groups?.find((x) => String(x.seed) === id);
    if (!g) return;
    dialog(
      "种子 " + id,
      `<p>共 ${g.total.n} 轮，得分中位数 ${num(g.total.median)}，满分 ${num(g.full)} 轮。</p>
      ${g.rounds
        .map(
          (
            n,
          ) => `<div class="listline"><button data-detail="${Number(n)}" class="link">第 ${num(n)} 轮 ${icon("right")}</button>
      <b>${num(rows().find((r) => r.round === n)?.total)} 分</b></div>`,
        )
        .join("")}`,
    );
    return;
  }
  const r = rows().find((x) => x.round === id);
  if (!r) {
    dialog("第 " + id + " 轮", "<p>该轮被标为无效，没有计入得分与时间统计。</p>");
    return;
  }
  const sources = {
    map: "对照表",
    report: "报告",
    log: "评测日志",
    events: "事件文件",
    components: "分项字段",
    values: "轮次数据",
  };
  const seedText =
    r.seed != null
      ? "种子 " + r.seed
      : stats().seeds?.conflicting_rounds?.includes(id)
        ? "种子来源冲突"
        : "种子未知";
  let body = `<div class="scoreline"><div><h2>${esc(seedText)}</h2><small>${esc(r.seed_sources?.map((x) => sources[x] || x).join(" · ") || "没有可核对的种子记录")}</small></div>
    <strong>${num(r.total)}<small> / ${num(cap())}</small></strong></div>`;
  for (const k of fields()) body += info(label(k) + "  ·  " + k, num(r.components?.[k]));
  if (r.credits)
    body +=
      "<h3>按规则折算的得分次数</h3>" +
      Object.entries(r.credits)
        .map(([k, n]) => info(label(k), num(n)))
        .join("");
  let found = false;
  for (const [key, name] of [
    ["log", "日志事件"],
    ["events", "自定义事件"],
  ]) {
    const ev = stats()[key]?.rounds.find((x) => x.round === id);
    if (!ev) continue;
    found = true;
    body += `<h3>${name} · 第 ${num(ev.attempt)} 次尝试</h3>`;
    if (ev.sim_elapsed_s != null) body += info("仿真耗时", num(ev.sim_elapsed_s) + " 秒");
    for (const x of ev.events)
      body += trace(
        x.stage,
        x.at_s == null ? "无时间戳" : num(x.at_s, 3) + " 秒",
        x.points == null ? "" : num(x.points) + " 分",
      );
  }
  if (!found) body += "<h3>阶段记录</h3><p>这一轮没有匹配到事件日志。</p>";
  dialog("第 " + num(id) + " 轮", body);
}
function importForm() {
  const file = (key, title, type) =>
    `<label class="field">${title}<input type="file" accept="${type}" id="file-${key}" ${key === "report" ? "multiple" : ""}></label>`;
  dialog(
    "导入本地数据",
    `<form id="importForm">
    <p>同时选多份逐轮报告，可以导出汇总表。要配日志或种子表，请每次只选一份报告。文件只在本机处理，刷新页面后会清空导入记录。</p>
    ${file("report", "逐轮报告 · JSON，可多选", ".json")}
    ${file("log", "详细日志 · 可选", ".txt,.log")}
    ${file("seeds", "种子对照表 · CSV 或 JSONL，含 round 和 seed", ".csv,.jsonl")}
    <details><summary>事件文件、计分规则和其他设置</summary>
    ${file("events", "事件记录 · JSONL，含 round、stage、at_s", ".jsonl")}
    <label class="field">满分<input id="fullScore" value="100" type="number" min="0.001" step="any" required></label>
    <label class="field">每次得分与每轮上限<small>按规则填写，空格分隔</small>
      <input id="units" placeholder="例如 edge=20:3 bin=10:3 bonus=10:1"></label>
    <label class="check"><input type="checkbox" id="partial">报告只包含部分轮次</label>
    <label class="check"><input type="checkbox" id="truncated">日志有截断</label>
    </details>
    <div class="error" role="alert"></div><button class="btn accent" type="submit">开始分析</button></form>`,
  );
}
function lookupForm() {
  if (!s.online) {
    dialog(
      "启用官网只读查询",
      `<p>当前工作台仅分析本机文件。请在本机终端为进程配置一个已有的官网会话，使用 <code>OPENLET_TOKEN</code> 或 <code>OPENLET_COOKIE</code>。不需要把凭据粘贴到网页中。</p>
      <p>停止本地服务后，运行 <code>python openlet.py web --online --open</code>。工作台只从官网读取数据，提交功能单独使用命令行。</p>
      <button class="btn accent" data-act="import">改为导入本地报告</button>`,
    );
    return;
  }
  dialog(
    "查询官网评测",
    `<form id="lookupForm">
    <p>从当前账号读取已有评测，不会提交新作品。状态和统计会存入本机评测目录。</p>
    <label class="field">评测编号<input id="sid" pattern="EVAL-[A-Za-z0-9_\\-]+" placeholder="EVAL-…" required></label>
    <div class="error" role="alert"></div>
    <button class="btn accent" type="submit">查询这次评测</button>
    <button type="button" data-act="account" class="btn" style="width:100%;margin-top:9px">读取我的提交列表</button>
  </form>`,
  );
}
function help() {
  dialog(
    "使用评测工作台",
    `<p>通过“导入数据”读取逐轮报告和同一笔评测的日志。轮号不等于随机种子。可提供带有 <code>round,seed</code> 两列的 CSV 文件，或从带有种子的评测日志中匹配。</p>
    <h3>查看问题轮次</h3><p>点击得分曲线上的点或成绩明细中的行。按种子查看时，分项列显示该种子有效轮次的中位数。“未满分”会找出至少一次没有满分的种子。</p>
    <h3>提交和查询</h3><p>在项目根目录执行 <code>python openlet.py submit --help</code> 查看提交参数。授权提交后保留同一个输出目录。网页只能查询已有评测。</p>
    <h3>如何保留导入结果</h3><p>使用明细表导出 CSV。也可以在启动服务时加 <code>--review 文件路径</code>，直接载入逐轮报告或分析 JSON。</p>`,
  );
}
async function processForm(form) {
  if (form.id === "lookupForm") {
    const id = $("#sid").value.trim();
    await select(id, true);
    $("#modal").close();
    return;
  }
  const data = {
    fullScore: Number($("#fullScore").value),
    partial: $("#partial").checked,
    truncated: $("#truncated").checked,
    units: $("#units").value.trim(),
  };
  const reports = Array.from($("#file-report").files);
  const extra = ["log", "events", "seeds"].filter((k) => $("#file-" + k).files.length);
  if (reports.length > 1 && (extra.length || data.truncated))
    throw Error("多份报告不能共用日志、事件或种子表。请只选一份报告，或移除附加文件和日志截断标记。");
  const size = reports
    .concat(extra.map((key) => $("#file-" + key).files[0]))
    .reduce((n, f) => n + f.size, 0);
  if (size > 24 * 1024 * 1024) throw Error("文件过大，请分批导入，或用命令行离线分析。");
  let items, batch;
  if (reports.length > 1) {
    data.reports = await Promise.all(
      reports.map(async (f) => ({ name: f.name, report: await f.text() })),
    );
    const result = await api("batch", data);
    items = result.items;
    const notices = [];
    if (result.copies.length)
      notices.push("已跳过同编号、同内容的副本 " + result.copies.length + " 份。");
    if (result.failed.length)
      notices.push("这些报告未能读取，未计入汇总表。" + result.failed.join("、"));
    if (result.variants.length)
      notices.push("以下编号的报告内容有差异，已分别保留。" + result.variants.join("、"));
    batch = { size: items.length, csv: result.csv, notices };
  } else {
    for (const key of ["report", ...extra]) {
      const file = $("#file-" + key).files[0];
      if (!file) continue;
      data[key] = await file.text();
      if (!data.name) data.name = file.name.replace(/\.[^.]*$/, "").slice(0, 92);
    }
    items = [await api("import", data)];
  }
  items.forEach((item, i) => {
    item.platform.id = "file-" + (s.imports.length + i);
    const a = item.analysis;
    const count = a.scores?.run_rounds ?? a.log?.sample_rounds ?? a.events?.sample_rounds ?? 0;
    item.platform.localName = batch
      ? count + " 轮 · 均分 " + num(a.scores.total.mean) + " · 中位数 " + num(a.scores.total.median)
      : "本次导入 · " + count + " 轮";
    item.batch = batch;
  });
  s.imports = items.concat(s.imports);
  s.pending++;
  $("#filterRuns").value = "";
  setItem(items[0].platform.id, items[0]);
  $("#modal").close();
  toast(batch ? "已在本机分析 " + items.length + " 份报告" : "已在本机完成分析");
}

let refreshing = false;
async function refresh() {
  if (refreshing || !isRemote()) return;
  refreshing = true;
  try {
    await select(s.current, s.online);
  } finally {
    refreshing = false;
  }
}
async function click(el) {
  const d = el.dataset;
  if (d.run) {
    await select(d.run);
    return;
  }
  if (d.tab) {
    s.tab = d.tab;
    render();
    return;
  }
  if (d.group) {
    s.group = d.group;
    resetGrid();
    render();
    return;
  }
  if (d.stat) {
    s.stat = d.stat;
    $("#components").innerHTML = components();
    return;
  }
  if (d.sort) {
    s.desc = s.sort === d.sort ? !s.desc : false;
    s.sort = d.sort;
    s.page = 0;
    renderTable();
    return;
  }
  if (d.page) {
    s.page += Number(d.page);
    renderTable();
    return;
  }
  if (d.dot || d.row || d.detail) {
    $("#hint").hidden = true;
    if (d.row && s.group === "seed") detail(d.row, true);
    else detail(Number(d.dot || d.row || d.detail));
    return;
  }
  if (el.id === "help") {
    help();
    return;
  }
  if (el.id === "sync") {
    await reload();
    toast("已更新本地记录");
    return;
  }
  switch (d.act) {
    case "dismiss":
      $("#modal").close();
      break;
    case "lookup":
      lookupForm();
      break;
    case "import":
      importForm();
      break;
    case "export":
      saveCsv();
      break;
    case "batchCsv":
      downloadCsv("evaluation-summary.csv", s.item.batch.csv);
      toast("已导出本批 " + s.item.batch.size + " 份报告的汇总表");
      break;
    case "rail":
      rail(true);
      break;
    case "closeRail":
      rail(false);
      break;
    case "copy":
      await navigator.clipboard.writeText(currentMeta().id);
      toast("编号已复制");
      break;
    case "refresh":
      await refresh();
      toast("已刷新");
      break;
    case "account": {
      const res = await api("account", {});
      for (const x of [...res.records].reverse()) addRecord({ ...x, remote: true });
      $("#modal").close();
      $("#filterRuns").value = "";
      sidebar();
      if (matchMedia("(max-width: 1000px)").matches) rail(true);
      toast("读取到 " + res.records.length + " 个提交");
      break;
    }
  }
}
function errorMessage(err) {
  const line = $("#body .error");
  if ($("#modal").open && line) line.textContent = err.message;
  else toast(err.message);
}
document.addEventListener("click", (e) => {
  if (e.target === $("#veil")) {
    rail(false);
    return;
  }
  const el = e.target.closest("button,[data-row],[data-dot]");
  if (el) click(el).catch(errorMessage);
});
document.addEventListener("submit", (e) => {
  e.preventDefault();
  const btn = e.target.querySelector("button[type=submit]");
  btn.disabled = true;
  e.target.querySelector(".error").textContent = "";
  processForm(e.target)
    .catch(errorMessage)
    .finally(() => (btn.disabled = false));
});
document.addEventListener("input", (e) => {
  if (e.target.id === "filterRuns") sidebar();
  if (e.target.id === "find") {
    s.q = e.target.value;
    s.page = 0;
    renderTable();
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "filter") {
    s.filter = e.target.value;
    s.page = 0;
    renderTable();
  }
  if (e.target.id === "auto") s.auto = e.target.checked;
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") rail(false);
  if (e.key === "Enter" && e.target.matches("tr[data-row]")) click(e.target).catch(errorMessage);
});
document.addEventListener("pointermove", (e) => {
  const dot = e.target.closest("[data-dot]"),
    hint = $("#hint");
  if (!dot) {
    hint.hidden = true;
    return;
  }
  const r = rows().find((r) => r.round === Number(dot.dataset.dot));
  if (!r) return;
  hint.textContent =
    "第 " + r.round + " 轮 · 种子 " + (r.seed ?? "未知") + "\n总分 " + num(r.total) + " / " + num(cap());
  hint.hidden = false;
  hint.style.left = Math.max(4, Math.min(innerWidth - hint.offsetWidth - 8, e.clientX + 14)) + "px";
  hint.style.top = Math.max(4, e.clientY - hint.offsetHeight - 10) + "px";
});
window.addEventListener("resize", drawChart);
setInterval(() => {
  if (s.auto && !document.hidden && !$("#modal").open)
    refresh().catch((e) => {
      s.auto = false;
      render();
      errorMessage(e);
    });
}, 30000);
reload().catch((err) => {
  $("#content").innerHTML = empty(
    "不能读取评测记录",
    err.message,
    '<button class="btn" data-run="DEMO">查看示例数据</button>',
  );
});
