const el = id => document.getElementById(id);
const show = (id, value) => {
  const node = el(id);
  if (node) node.textContent = value;
};

const STATE_META = {
  FREE: {
    label: "可登记",
    cls: "state-free",
    desc: "座位空置且传感器在线，刷卡或预约即可登记使用。"
  },
  RESERVED: {
    label: "等待预约人签到",
    cls: "state-reserved",
    desc: "已进入预约签到窗口，仅允许当前预约人刷卡签到。"
  },
  ACTIVE: {
    label: "已登记",
    cls: "state-active",
    desc: "座位正在使用中，本人重刷签退，他人刷卡记为争用。"
  },
  AWAY: {
    label: "暂离保留",
    cls: "state-away",
    desc: "检测到已离座，系统正在保留座位；超时未返回将释放。"
  },
  VERIFY: {
    label: "待核实",
    cls: "state-verify",
    desc: "当前处于离线、未稳定或有物体滞留状态，暂不放行或释放。"
  }
};

const LIGHTS = {
  green: { label: "绿灯", color: "#10b981", glow: "rgba(16, 185, 129, 0.36)" },
  red: { label: "红灯", color: "#ef4444", glow: "rgba(239, 68, 68, 0.36)" },
  yellow_blink: { label: "黄灯闪烁", color: "#f59e0b", glow: "rgba(245, 158, 11, 0.38)" },
  purple_verify: { label: "紫灯", color: "#8b5cf6", glow: "rgba(139, 92, 246, 0.36)" }
};

const MAX_POINTS = 45;
const THRESHOLD_CM = 50;
const SVG_NS = "http://www.w3.org/2000/svg";

let firstLoad = true;
let toastTimer = null;
let polling = false;
let queryTimer = null;
let lastDemoCards = ["", ""];
let lastKnownSig = "";
const distanceHistory = [];
const recentEventCards = [];
let latestStatus = null;

// Theme Manager
function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem("seat-theme", next);
  } catch {
    // Ignore storage errors in restricted contexts
  }
  const btn = el("theme-toggle");
  if (btn) {
    const label = next === "dark" ? "切换为浅色主题" : "切换为深色主题";
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
}

(function initTheme() {
  let saved = "light";
  try {
    saved = localStorage.getItem("seat-theme") || "light";
  } catch {
    saved = "light";
  }
  applyTheme(saved);
})();

el("theme-toggle").addEventListener("click", () => {
  const cur = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  applyTheme(cur === "dark" ? "light" : "dark");
  renderChart();
});

// Helpers
function fmtTime(t, withDate = true) {
  const d = new Date(t * 1000);
  return d.toLocaleString("zh-CN", withDate
    ? { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }
    : { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function fmtDuration(sec) {
  const s = Math.max(0, Math.ceil(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function fmtUptime(ms) {
  if (ms == null || Number.isNaN(ms)) return "运行 --:--:--";
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return `运行 ${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function notify(message, isError = false) {
  const out = el("toast");
  out.textContent = message;
  out.className = isError ? "is-error" : "is-ok";
  out.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { out.hidden = true; }, 3200);
}

async function post(path, body) {
  try {
    const r = await fetch("/api/" + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    const data = await r.json();
    if (!r.ok) {
      notify(data.error || "操作失败", true);
      return;
    }
    notify(path === "reservations" ? "预约已提交" : "常用演示卡已保存");
    refresh();
  } catch {
    notify("无法连接服务，请确认后台是否正常运行", true);
  }
}

// Dynamic Reader UID Autocomplete & Quick-Fill Chips
function updateReaderChipActive() {
  const current = el("owner").value.trim().toUpperCase();
  el("reader-chips").querySelectorAll(".chip").forEach(chip => {
    chip.classList.toggle("is-active", chip.dataset.uid === current && current.length > 0);
  });
}

function rebuildKnownCards() {
  const s = latestStatus;
  if (!s) return;

  const demoSet = new Set([s.a, s.b].filter(Boolean).map(v => v.toUpperCase()));
  const all = [];
  const seen = new Set();
  const push = uid => {
    if (!uid) return;
    const norm = String(uid).trim().toUpperCase();
    if (!norm || seen.has(norm)) return;
    seen.add(norm);
    all.push(norm);
  };

  push(s.a);
  push(s.b);
  if (s.session?.card_uid) push(s.session.card_uid);
  for (const r of (s.reservations || [])) push(r.card_uid);
  for (const c of recentEventCards) push(c);

  const extras = all.filter(u => !demoSet.has(u)).slice(0, 3);
  const sig = `${all.join(",")}|${s.a}|${s.b}|${extras.join(",")}`;
  if (sig === lastKnownSig) {
    updateReaderChipActive();
    return;
  }
  lastKnownSig = sig;

  // Autocomplete datalist contains every known card UID
  const datalist = el("known-cards");
  datalist.replaceChildren(...all.map(uid => {
    const opt = document.createElement("option");
    opt.value = uid;
    return opt;
  }));

  // Quick-fill chips: demo A, demo B, plus up to 3 recently seen custom UIDs
  const chips = [
    { uid: s.a, label: `A · ${s.a}` },
    { uid: s.b, label: `B · ${s.b}` },
    ...extras.map(uid => ({ uid, label: uid }))
  ].filter(item => item.uid);

  el("reader-chips").replaceChildren(...chips.map(item => {
    const btn = makeEl("button", "chip", item.label);
    btn.type = "button";
    btn.dataset.uid = item.uid.toUpperCase();
    btn.title = `填入卡号 ${item.uid}`;
    return btn;
  }));
  updateReaderChipActive();
}

el("reader-chips").addEventListener("click", e => {
  const btn = e.target.closest("[data-uid]");
  if (!btn) return;
  el("owner").value = btn.dataset.uid;
  updateReaderChipActive();
});

el("owner").addEventListener("input", updateReaderChipActive);

el("start-now").addEventListener("click", () => {
  el("start").value = "";
  notify("已设为立即开始预约");
});

el("duration-chips").addEventListener("click", e => {
  const btn = e.target.closest("[data-seconds]");
  if (!btn) return;
  el("duration").value = btn.dataset.seconds;
  updateDurationChips();
});

function updateDurationChips() {
  const current = String(el("duration").value);
  el("duration-chips").querySelectorAll(".chip").forEach(chip => {
    chip.classList.toggle("is-active", chip.dataset.seconds === current);
  });
}

el("duration").addEventListener("input", updateDurationChips);

el("filter-chips").addEventListener("click", e => {
  const btn = e.target.closest("[data-q]");
  if (!btn) return;
  el("query").value = btn.dataset.q;
  updateFilterChips();
  refreshEvents();
});

function updateFilterChips() {
  const q = el("query").value.trim();
  el("filter-chips").querySelectorAll(".chip").forEach(chip => {
    chip.classList.toggle("is-active", chip.dataset.q === q);
  });
}

el("query").addEventListener("input", () => {
  updateFilterChips();
  clearTimeout(queryTimer);
  queryTimer = setTimeout(refreshEvents, 180);
});

el("cards").addEventListener("submit", e => {
  e.preventDefault();
  post("cards", { a: el("a").value.trim(), b: el("b").value.trim() });
});

el("reserve").addEventListener("submit", e => {
  e.preventDefault();
  const cardUid = el("owner").value.trim().toUpperCase();
  if (!cardUid) {
    el("owner").focus();
    notify("请输入预约卡号 UID", true);
    return;
  }
  const startVal = el("start").value;
  const start = startVal ? new Date(startVal).getTime() / 1000 : Date.now() / 1000;
  post("reservations", {
    card_uid: cardUid,
    start,
    end: start + Number(el("duration").value)
  });
});

// Event Badge Classification
function reasonClass(reason) {
  if (!reason) return "";
  if (reason.includes("争用") || reason.includes("冲突")) return "is-conflict";
  if (reason.includes("签退")) return "is-checkout";
  if (reason.includes("签到") || reason.includes("上线") || reason.includes("空置") || reason.includes("返回")) return "is-checkin";
  if (reason.includes("暂离")) return "is-away";
  if (reason.includes("预约")) return "is-reserve";
  if (reason.includes("核实") || reason.includes("离线") || reason.includes("超时")) return "is-verify";
  return "";
}

function makeEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  return node;
}

// Pure-Frontend Real-time SVG Distance Chart
function renderChart() {
  const svg = el("distance-chart");
  if (!svg) return;
  svg.replaceChildren();

  const W = 320;
  const H = 80;
  const padT = 8;
  const padB = 9;
  const padL = 6;
  const padR = 6;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const validValues = distanceHistory.map(p => p.cm).filter(v => v != null);
  const maxCm = Math.max(100, Math.ceil((Math.max(THRESHOLD_CM, ...validValues, 60) + 10) / 10) * 10);
  const toY = cm => padT + (1 - Math.min(maxCm, Math.max(0, cm)) / maxCm) * plotH;
  const count = distanceHistory.length;
  const stepX = count > 1 ? plotW / (MAX_POINTS - 1) : 0;
  const startIndex = Math.max(0, MAX_POINTS - count);
  const toX = idx => padL + (startIndex + idx) * stepX;

  const isDark = document.documentElement.dataset.theme === "dark";
  const gridColor = isDark ? "rgba(162,184,177,0.12)" : "rgba(20,42,37,0.08)";
  const lineColor = isDark ? "#2dd4bf" : "#0f6353";
  const areaColor = isDark ? "rgba(45,212,191,0.16)" : "rgba(15,99,83,0.12)";
  const threshColor = isDark ? "#fbbf24" : "#c97a10";
  const textColor = isDark ? "#98b0a8" : "#647a74";

  for (const frac of [0.25, 0.75]) {
    const gy = padT + frac * plotH;
    svg.appendChild(svgEl("line", {
      x1: padL, y1: gy, x2: W - padR, y2: gy,
      stroke: gridColor, "stroke-width": 1
    }));
  }

  const ty = toY(THRESHOLD_CM);
  svg.appendChild(svgEl("line", {
    x1: padL, y1: ty, x2: W - padR, y2: ty,
    stroke: threshColor, "stroke-width": 1.2, "stroke-dasharray": "4 3", opacity: 0.9
  }));
  const tLabel = svgEl("text", {
    x: padL + 2, y: ty - 3, fill: threshColor,
    "font-size": 8.5, "font-family": "ui-monospace, Consolas, monospace"
  });
  tLabel.textContent = `${THRESHOLD_CM} cm`;
  svg.appendChild(tLabel);

  show("chart-meta", `${validValues.length}/${distanceHistory.length} 有效`);

  if (validValues.length === 0) {
    const empty = svgEl("text", {
      x: W / 2, y: H / 2 + 4, fill: textColor,
      "text-anchor": "middle", "font-size": 10.5
    });
    empty.textContent = "等待 B 板有效测距样本…";
    svg.appendChild(empty);
    return;
  }

  const segments = [];
  let current = [];
  distanceHistory.forEach((p, idx) => {
    if (p.cm != null) {
      current.push({ x: toX(idx), y: toY(p.cm), cm: p.cm });
    } else if (current.length) {
      segments.push(current);
      current = [];
    }
  });
  if (current.length) segments.push(current);

  const baselineY = padT + plotH;
  segments.forEach(seg => {
    if (seg.length >= 2) {
      const pts = seg.map(p => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
      const areaPts = `${seg[0].x.toFixed(1)},${baselineY} ${pts} ${seg[seg.length - 1].x.toFixed(1)},${baselineY}`;
      svg.appendChild(svgEl("polygon", { points: areaPts, fill: areaColor }));
      svg.appendChild(svgEl("polyline", {
        points: pts, fill: "none", stroke: lineColor,
        "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"
      }));
    }
  });

  const lastSeg = segments[segments.length - 1];
  const lastPt = lastSeg[lastSeg.length - 1];
  svg.appendChild(svgEl("circle", { cx: lastPt.x, cy: lastPt.y, r: 5, fill: lineColor, opacity: 0.22 }));
  svg.appendChild(svgEl("circle", { cx: lastPt.x, cy: lastPt.y, r: 2.6, fill: lineColor }));
}

// Render Helpers
function renderStatus(s) {
  latestStatus = s;
  const meta = STATE_META[s.state] || STATE_META.VERIFY;
  show("clock", fmtTime(s.now, true));
  show("state", meta.label);
  show("state-code", s.state);
  show("state-desc", meta.desc);
  show("limit", s.checkin);

  const hero = el("hero-card");
  hero.className = `card card-hero ${meta.cls}`;

  const netPill = el("net-pill");
  if (!s.online) {
    netPill.className = "status-pill is-offline";
    show("net", "B 板离线 · 暂停释放");
    show("hero-sub", "离线保护已开启");
  } else if (s.fresh) {
    netPill.className = "status-pill is-online";
    show("net", "B 板在线 · 采样正常");
    show("hero-sub", "实时同步中");
  } else {
    netPill.className = "status-pill is-stale";
    show("net", "采样中断 · 暂停释放");
    show("hero-sub", "数据已陈旧");
  }

  el("stepper").querySelectorAll("li").forEach(li => {
    li.classList.toggle("is-current", li.dataset.state === s.state);
  });

  const box = el("countdown-box");
  const nextRes = s.reservations[0];
  let phaseLabel = "当前无倒计时";
  let metaText = "预约或签到后自动计时";
  let remaining = null;
  let total = 1;

  if (s.session && s.expires != null) {
    if (s.state === "AWAY" && s.session.away_since != null) {
      phaseLabel = "暂离剩余";
      total = Math.max(1, s.expires - s.session.away_since);
    } else {
      phaseLabel = "使用剩余";
      total = Math.max(1, s.expires - s.session.start);
    }
    remaining = Math.max(0, s.expires - s.now);
    metaText = `截止 ${fmtTime(s.expires, false)}`;
  } else if (nextRes && nextRes.start <= s.now) {
    const expiry = Math.min(nextRes.start + s.checkin, nextRes.end);
    phaseLabel = "签到剩余";
    total = Math.max(1, expiry - nextRes.start);
    remaining = Math.max(0, expiry - s.now);
    metaText = `${nextRes.card_uid} · 截止 ${fmtTime(expiry, false)}`;
  } else if (nextRes) {
    metaText = `下一场 ${fmtTime(nextRes.start, false)} 开始`;
  }

  show("countdown-label", phaseLabel);
  show("countdown-meta", metaText);
  if (remaining != null) {
    box.classList.remove("is-idle");
    show("timer", fmtDuration(remaining));
    show("timer-sec", `(${Math.ceil(remaining)} 秒)`);
    const pct = Math.max(0, Math.min(100, (remaining / total) * 100));
    el("countdown-fill").style.width = `${pct.toFixed(1)}%`;
  } else {
    box.classList.add("is-idle");
    show("timer", "--:--");
    show("timer-sec", "");
    el("countdown-fill").style.width = "0%";
  }

  show("session-card", s.session ? s.session.card_uid : "—");
  show("session-deadline", s.session ? fmtTime(s.session.deadline, true) : "暂无有效登记");
  const seatedEl = el("session-seated");
  if (s.session) {
    seatedEl.textContent = s.session.seated ? "已落座" : "待落座";
    seatedEl.className = s.session.seated ? "mini-pill is-ok" : "mini-pill is-warn";
  } else {
    seatedEl.textContent = "—";
    seatedEl.className = "mini-pill";
  }

  const desiredMeta = LIGHTS[s.desired];
  const actualMeta = s.fresh ? LIGHTS[s.actual] : null;
  show("lamp-desired", desiredMeta ? desiredMeta.label : "未知");
  show("lamp-actual", actualMeta ? actualMeta.label : "未知");

  const lamp = el("lamp");
  if (actualMeta) {
    lamp.style.background = actualMeta.color;
    lamp.style.boxShadow = `0 0 0 4px ${actualMeta.glow}, 0 0 14px ${actualMeta.glow}`;
    lamp.classList.toggle("is-blink", s.actual === "yellow_blink");
  } else {
    lamp.style.background = "var(--c-offline)";
    lamp.style.boxShadow = "0 0 0 4px rgba(100, 116, 139, 0.14)";
    lamp.classList.remove("is-blink");
  }

  const syncEl = el("lamp-sync");
  if (!s.fresh) {
    syncEl.textContent = "未知";
    syncEl.className = "mini-pill";
  } else if (s.actual === s.desired) {
    syncEl.textContent = "已同步";
    syncEl.className = "mini-pill is-ok";
  } else {
    syncEl.textContent = "同步中";
    syncEl.className = "mini-pill is-warn";
  }

  show("uptime", fmtUptime(s.reading?.uptime_ms));
  const hasValidDist = Boolean(s.fresh && s.reading?.valid && s.reading.distance_cm != null);
  show("distance-val", hasValidDist ? Number(s.reading.distance_cm).toFixed(1) : "--");
  show("distance-unit", hasValidDist ? "cm" : "无有效距离");

  const physEl = el("physical-pill");
  if (s.physical === 1) {
    physEl.textContent = "占用";
    physEl.className = "mini-pill is-busy";
  } else if (s.physical === 0) {
    physEl.textContent = "空置";
    physEl.className = "mini-pill is-ok";
  } else {
    physEl.textContent = "判定中";
    physEl.className = "mini-pill is-verify";
  }

  const streak = Math.max(0, Math.min(3, Number(s.streak || 0)));
  el("streak-dots").querySelectorAll("i").forEach((dot, idx) => {
    dot.classList.toggle("is-filled", idx < streak);
  });
  show("streak-text", `${streak}/3`);

  distanceHistory.push({
    ts: s.now,
    cm: hasValidDist ? Number(s.reading.distance_cm) : null
  });
  if (distanceHistory.length > MAX_POINTS) distanceHistory.shift();
  renderChart();

  if (firstLoad) {
    el("a").value = s.a;
    el("b").value = s.b;
    if (!el("owner").value.trim()) el("owner").value = s.a;
    firstLoad = false;
  }
  if (lastDemoCards[0] !== s.a || lastDemoCards[1] !== s.b) {
    lastDemoCards = [s.a, s.b];
  }
  rebuildKnownCards();

  show("upcoming-count", String(s.reservations.length));
  if (s.reservations.length === 0) {
    el("upcoming").replaceChildren(makeEl("p", "empty-hint", "暂无待签到预约"));
  } else {
    el("upcoming").replaceChildren(...s.reservations.map(x => {
      const row = makeEl("div", "upcoming-item");
      row.append(
        makeEl("span", "uid-tag", x.card_uid),
        makeEl("span", "time-range", `${fmtTime(x.start, true)} → ${fmtTime(x.end, false)}`)
      );
      return row;
    }));
  }
}

async function refreshEvents() {
  try {
    const q = el("query").value.trim();
    const logs = await (await fetch("/api/events?q=" + encodeURIComponent(q))).json();

    // Collect recently seen card UIDs for autocomplete & quick-fill chips
    recentEventCards.length = 0;
    for (const x of logs) {
      if (x.card_uid) recentEventCards.push(x.card_uid);
    }
    rebuildKnownCards();

    show("events-count", String(logs.length));
    if (logs.length === 0) {
      const tr = document.createElement("tr");
      const td = makeEl("td", "table-empty", "没有匹配的事件记录");
      td.colSpan = 5;
      tr.appendChild(td);
      el("rows").replaceChildren(tr);
      return;
    }

    el("rows").replaceChildren(...logs.map(x => {
      const tr = document.createElement("tr");
      tr.appendChild(makeEl("td", "cell-time", fmtTime(x.ts, true)));
      tr.appendChild(makeEl("td", "cell-card", x.card_uid || "—"));

      const reasonTd = document.createElement("td");
      reasonTd.appendChild(makeEl("span", `reason-badge ${reasonClass(x.reason)}`, x.reason || "—"));
      tr.appendChild(reasonTd);

      const flowTd = document.createElement("td");
      const oldLabel = STATE_META[x.old_state]?.label || x.old_state || "—";
      const newLabel = STATE_META[x.new_state]?.label || x.new_state || "—";
      const flow = makeEl("span", "flow-pill");
      flow.append(
        makeEl("span", "", oldLabel),
        makeEl("span", "flow-arrow", "→"),
        makeEl("span", "flow-to", newLabel)
      );
      flowTd.appendChild(flow);
      tr.appendChild(flowTd);

      const idVal = x.event_id || "—";
      const idTd = makeEl("td", x.event_id ? "cell-id is-copyable" : "cell-id", idVal);
      idTd.title = x.event_id ? `点击复制：${x.event_id}` : "";
      if (x.event_id) {
        idTd.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(x.event_id);
            notify("事件 ID 已复制");
          } catch {
            notify("复制失败，请手动选中复制", true);
          }
        });
      }
      tr.appendChild(idTd);

      return tr;
    }));
  } catch {
    // Handled gracefully by main refresh status
  }
}

async function refresh() {
  if (polling) return;
  polling = true;
  try {
    const s = await (await fetch("/api/status")).json();
    renderStatus(s);
    await refreshEvents();
  } catch {
    const netPill = el("net-pill");
    netPill.className = "status-pill is-offline";
    show("net", "无法连接服务");
  } finally {
    polling = false;
  }
}

renderChart();
refresh();
setInterval(refresh, 1000);
