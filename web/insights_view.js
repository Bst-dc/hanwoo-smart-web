// 출하성적 추가 분석 그리기 (2026-12) — 등급 분포 · 개체 편차 · 방문용 한 장 요약.
// 화면(pages/shipment.js)과 인쇄 창(print_compare.js)이 같은 HTML 을 쓴다. 숫자·문장은 서버(insights.py)가 만든다.
// 차트 모양은 인쇄 비교표 A안과 같다: 농가 남색, 전국 회색 점선, 꾸밈 없음. 좋고 나쁨은 색과 함께 ▲/▼ 글자로.
import { esc } from "./api.js?v=e250b77b09";

const FARM = "#1e40af";
const f1 = (v) => (v === null || v === undefined ? "-" : Number(v).toFixed(1));
const sgn = (v) => (v === null || v === undefined ? "-" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}`);

export const INSIGHTS_CSS = `
.ins { font-variant-numeric: tabular-nums; }
.ins table { width: 100%; border-collapse: collapse; }
.ins th, .ins td { border: 1px solid #d1d5db; padding: 4px 6px; text-align: center; }
.ins thead th { background: #eef6f0; color: #14532d; font-weight: 700; word-break: keep-all; }
.ins tbody th { text-align: left; font-weight: 600; background: none !important; color: inherit; }
.ins thead th { background: #eef6f0 !important; }
.ins .cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; }
.ins h4 { font-size: 13px; font-weight: 700; margin: 0 0 6px; }
.ins h4 small { color: #6b7280; font-weight: 400; }
.ins .note { color: #6b7280; font-size: 12px; margin: 8px 0 0; }
.ins .legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: #374151; margin: 0 0 6px; align-items: center; }
.ins .sw { display: inline-block; width: 10px; height: 10px; margin-right: 4px; vertical-align: -1px; }
.ins .hbar { border: 0; }
.ins .hbar td { border: 0; padding: 2px 4px; text-align: left; }
.ins .hbar td.lab { width: 40px; font-weight: 600; }
.ins .hbar td.num { width: 1%; text-align: right; font-size: 12px; color: #374151; white-space: nowrap; }
.ins .bars i { display: block; height: 9px; margin: 1px 0; border-radius: 0 2px 2px 0; }
.ins svg[role="img"] { display: block; max-width: 720px; }   /* 넓은 화면에서 점그래프 글자가 커지지 않게 */
.ins .good { color: #15803d; font-weight: 700; } .ins .bad { color: #b91c1c; font-weight: 700; }
.ins .kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 6px 0 12px; }
.ins .kpi { border-top: 2px solid ${FARM}; padding-top: 6px; }
.ins .kpi .t { font-size: 12px; color: #4b5563; }
.ins .kpi .v { font-size: 24px; font-weight: 700; color: #111827; line-height: 1.2; }
.ins .kpi .v small { font-size: 12px; color: #6b7280; font-weight: 400; }
.ins .kpi .s { font-size: 12px; color: #4b5563; }
.ins .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; }
.ins .two ul { margin: 4px 0 0; padding-left: 18px; list-style: disc; } .ins .two li { margin: 3px 0; }
.ins [contenteditable]:focus { outline: 2px solid #facc15; }
@media (max-width: 640px) { .ins .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media print { .ins .cols, .ins .two { grid-template-columns: 1fr 1fr; } .ins [contenteditable] { outline: none; } .ins th, .ins td { padding: 2px 4px; } .ins h4 { margin-bottom: 3px; } }
`;

// ── 2. 등급 분포 ───────────────────────────────────────────────
export function gradesHtml(g, gName, natLabel) {
  if (!g || !g.n) return "";
  const max = Math.max(1, ...g.quality.map((q) => Math.max(q.rate, q.national ?? 0)));
  const bar = (rate, color) => `<i style="width:${(rate / max) * 100}%;background:${color}"></i>`;
  const rows = g.quality.map((q) => `<tr><td class="lab">${esc(q.grade)}</td>
      <td class="bars">${bar(q.rate, FARM)}${q.national === null || q.national === undefined ? "" : bar(q.national, "#d1d5db")}</td>
      <td class="num"><b>${f1(q.rate)}%</b> (${q.count}두) · ${q.national === null || q.national === undefined ? "-" : `${f1(q.national)}%`}</td></tr>`).join("");
  const cmax = Math.max(1, ...g.cross.flat());
  const cell = (n) => { const a = n / cmax; return `<td style="background:rgba(30,64,175,${(a * 0.55).toFixed(2)});color:${a > 0.6 ? "#fff" : "#111827"}">${n || "·"}</td>`; };
  const yTotals = g.yield.map((y) => `<td><b>${y.count}</b></td>`).join("");
  const cross = `<table><thead><tr><th scope="col">육질 ↓ · 육량 →</th>${g.yield.map((y) => `<th scope="col">${y.grade}</th>`).join("")}<th scope="col">계</th></tr></thead><tbody>
      ${g.quality.map((q, i) => `<tr><th scope="row">${esc(q.grade)}</th>${g.cross[i].map(cell).join("")}<td><b>${q.count}</b></td></tr>`).join("")}
      <tr><th scope="row">계</th>${yTotals}<td><b>${g.n - g.other}</b></td></tr></tbody></table>`;
  const c = g.yield.find((y) => y.grade === "C");
  const read = `1+ 이상은 <b>${f1(g.q1plus)}%</b>${g.nat_q1plus === null || g.nat_q1plus === undefined ? "" : `로 전국(${f1(g.nat_q1plus)}%)보다 ${g.q1plus >= g.nat_q1plus ? "높습니다" : "낮습니다"}`}. `
    + `육량 C는 <b>${f1(c.rate)}%</b>${c.national === null || c.national === undefined ? "" : `(전국 ${f1(c.national)}%)`}입니다.`
    + (c.national !== null && c.national !== undefined && c.rate > c.national && g.q1plus >= (g.nat_q1plus ?? 0) ? " 육질은 좋은데 육량 C가 많으면 비육 후기 등지방 관리를 봐야 합니다." : "");
  return `<div class="ins">
    <div class="cols"><div><h4>육질등급 비율 <small>(${esc(gName)} ${g.n}두 · ${esc(natLabel)})</small></h4>
      <div class="legend"><span><i class="sw" style="background:${FARM}"></i>농가</span><span><i class="sw" style="background:#d1d5db"></i>전국</span></div>
      <table class="hbar">${rows}</table></div>
    <div><h4>육질 × 육량 교차표 <small>(두수, 진할수록 많음)</small></h4>${cross}</div></div>
    <p class="note">${read}${g.other ? ` 등외·등급 없음 ${g.other}두는 비율에는 넣고 교차표에서는 뺐습니다.` : ""}</p>
    ${byYear(g.by_year)}</div>`;
}

// 연도별 육질등급 비율 — 농가 % 굵게, 아래 작은 글자로 그 해 전국 %
function byYear(list) {
  if (!list || list.length < 2) return "";
  const pc = (v) => (v === null || v === undefined ? "-" : `${f1(v)}%`);
  const rows = list.map((y) => `<tr><th scope="row">${y.year}년 <small style="color:#6b7280;font-weight:400">${y.n}두</small></th>
      ${y.quality.map((q) => `<td>${y.n ? `<b>${pc(q.rate)}</b>` : "-"}<br><small style="color:#6b7280">${pc(q.national)}</small></td>`).join("")}
      <td>${y.n ? `<b>${pc(y.q1plus)}</b>` : "-"}<br><small style="color:#6b7280">${pc(y.nat_q1plus)}</small></td></tr>`).join("");
  return `<h4 style="margin-top:14px">연도별 육질등급 비율 <small>(굵은 글자 농가 · 아래 작은 글자 그 해 전국)</small></h4>
    <table><thead><tr><th scope="col">연도</th>${list[0].quality.map((q) => `<th scope="col">${esc(q.grade)}</th>`).join("")}<th scope="col">1+ 이상</th></tr></thead><tbody>${rows}</tbody></table>`;
}

// ── 3. 개체 편차 ───────────────────────────────────────────────
function niceStep(range) {
  const raw = range / 5, p = 10 ** Math.floor(Math.log10(raw)), n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}
// 연도 색: 같은 남색의 진하기만 바꾼다(옅을수록 오래된 해). 3년을 넘으면 오래된 해는 가장 옅은 색.
const YEAR_SHADES = ["#9db0e6", "#5a78d1", FARM];
function yearColor(years) {
  const uniq = [...new Set(years)].sort();
  return (y) => YEAR_SHADES[Math.max(0, YEAR_SHADES.length - (uniq.length - uniq.indexOf(y)))];
}
function strip(s, label, integer) {
  const vals = s.values, all = [...vals, ...(s.national === null || s.national === undefined ? [] : [s.national])];
  let lo = Math.min(...all), hi = Math.max(...all);
  if (integer) { lo = Math.floor(lo); hi = Math.ceil(hi); if (hi - lo < 4) { lo = Math.max(1, lo - 1); hi = Math.min(9, hi + 1); } }
  const step = integer ? 1 : niceStep(Math.max(hi - lo, 1));
  if (!integer) { lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step; }
  const W = 640, L = 24, R = 24, x = (v) => L + ((v - lo) / Math.max(hi - lo, 1e-9)) * (W - L - R);
  let g = "";
  for (let t = lo; t <= hi + 1e-9; t += step) g += `<line x1="${x(t)}" y1="20" x2="${x(t)}" y2="92" stroke="#eceef1"/><text x="${x(t)}" y="108" font-size="11" fill="#6b7280" text-anchor="middle">${+t.toFixed(1)}</text>`;
  // 점이 겹치지 않게 세로로 흩뜨린다 (값 순서대로 고정 — 다시 그려도 같은 자리)
  const color = yearColor(s.years || []);
  vals.forEach((v, i) => { g += `<circle cx="${x(v).toFixed(1)}" cy="${(40 + ((i * 0.618034) % 1) * 38).toFixed(1)}" r="4.5" fill="${s.years ? color(s.years[i]) : FARM}" fill-opacity="0.85" stroke="#fff" stroke-width="1"/>`; });
  const nx = s.national === null || s.national === undefined ? null : x(s.national), mx = x(s.avg);
  if (nx !== null) g += `<line x1="${nx}" y1="22" x2="${nx}" y2="92" stroke="#6b7280" stroke-width="2" stroke-dasharray="5 4"/><text x="${nx}" y="15" font-size="11" fill="#4b5563" text-anchor="middle">전국 ${f1(s.national)}</text>`;
  const below = nx !== null && Math.abs(mx - nx) < 60;
  g += `<line x1="${mx}" y1="22" x2="${mx}" y2="92" stroke="#111827" stroke-width="2"/><text x="${mx}" y="${below ? 122 : 15}" font-size="11" font-weight="700" fill="#111827" text-anchor="middle">농가 ${f1(s.avg)}</text>`;
  return `<svg viewBox="0 0 ${W} 126" width="100%" role="img" aria-label="개체별 ${esc(label)} 분포: 평균 ${f1(s.avg)}, 최저 ${f1(s.min)}, 최고 ${f1(s.max)}">${g}</svg>`;
}

export function spreadHtml(sp) {
  if (!sp) return "";
  if (!sp.has_data) return `<div class="ins"><p class="note">출하 두수가 ${sp.n}두라 편차를 보지 않습니다 (${sp.min_n}두 이상일 때 계산).</p></div>`;
  const line = (label, s) => (s ? `<tr><th scope="row">${label}</th><td>${f1(s.avg)}</td><td>±${f1(s.sd)}</td><td>${f1(s.min)}</td><td>${f1(s.max)}</td></tr>` : "");
  // 하위 개체 표: 기준 칸(BMS 또는 도체중)을 굵게
  const bottomTable = (list, boldKey) => `<table><thead><tr><th scope="col">이력번호</th><th scope="col">도축연도</th><th scope="col">BMS</th><th scope="col">도체중 (kg)</th><th scope="col">등급</th><th scope="col">등지방 (mm)</th><th scope="col">출하월령</th></tr></thead><tbody>
    ${list.map((b) => { const B = (k, v) => (k === boldKey ? `<b>${v}</b>` : v);
      return `<tr><td>${esc(b.animal_no)}</td><td>${b.year ?? "-"}</td><td>${B("bms", b.bms ?? "-")}</td><td>${B("carcass_weight", f1(b.carcass_weight))}</td><td>${esc(b.grade)}</td><td>${f1(b.backfat)}</td><td>${f1(b.month_age)}</td></tr>`; }).join("")}</tbody></table>`;
  const shownNote = (list, n) => (list.length < n ? ` · 낮은 ${list.length}두만 표시` : "");
  const bmsBottom = sp.bms_bottom && sp.bms_bottom.length
    ? `<h4 style="margin-top:12px">근내지방도 하위 20% (${sp.bms_bottom_n}두) <small>— 이 소들을 빼면 농가 평균이 <b class="good">${sgn(sp.bms_lift)}</b> 오릅니다${shownNote(sp.bms_bottom, sp.bms_bottom_n)} · BMS가 같으면 도체중이 가벼운 소부터</small></h4>${bottomTable(sp.bms_bottom, "bms")}` : "";
  const wBottom = `<h4 style="margin-top:12px">도체중 하위 20% (${sp.bottom_n}두) <small>— 이 소들을 빼면 농가 평균이 <b class="good">${sgn(sp.lift)} kg</b> 오릅니다${shownNote(sp.bottom, sp.bottom_n)}</small></h4>${bottomTable(sp.bottom, "carcass_weight")}`;
  return `<div class="ins">
    <div class="legend"><span>점 하나가 한 마리:</span>${[...new Set(sp.weight.years || [])].sort().map((y) => `<span><i class="sw" style="background:${yearColor(sp.weight.years)(y)};border-radius:50%"></i>${y}년</span>`).join("")}
      <span><svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="#111827" stroke-width="2"/></svg>농가 평균</span>
      <span><svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="#6b7280" stroke-width="2" stroke-dasharray="5 4"/></svg>전국 평균</span></div>
    ${sp.bms ? `<h4>근내지방도 <small>(BMS · ${sp.bms.values.length}두)</small></h4>${strip(sp.bms, "근내지방도", true)}` : ""}
    <h4>도체중 <small>(kg · ${sp.n}두)</small></h4>${strip(sp.weight, "도체중", false)}
    <table style="margin-top:8px"><thead><tr><th scope="col"></th><th scope="col">평균</th><th scope="col">편차 (표준편차)</th><th scope="col">최저</th><th scope="col">최고</th></tr></thead>
      <tbody>${line("BMS", sp.bms)}${line("도체중 (kg)", sp.weight)}</tbody></table>
    ${bmsBottom}
    ${wBottom}
    <p class="note">점이 좁게 모일수록 고르게 키운 것입니다. 하위 개체의 출하월령·등급이 한쪽에 몰려 있으면 원인을 좁히기 쉽습니다.</p></div>`;
}

// ── 6. 방문용 한 장 요약 ────────────────────────────────────────
/** editable: 인쇄 창에서 문장을 고칠 수 있게 한다 ("다음 방문까지 목표" 칸은 2026-12-10 사용자 요청으로 뺐다) */
export function summaryHtml(s, { editable = false } = {}) {
  if (!s) return "";
  const ed = editable ? ' contenteditable="true"' : "";
  const kpi = (k) => `<div class="kpi"><div class="t">${esc(k.label)}</div>
      <div class="v">${f1(k.farm)} <small>${esc(k.unit)}</small></div>
      <div class="s">전국 ${f1(k.national)}${k.diff === null ? "" : ` · <span class="${k.good ? "good" : "bad"}">${sgn(k.diff)} ${k.good ? "▲" : "▼"}</span>`}</div></div>`;
  const list = (items) => `<ul${ed}>${items.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`;
  return `<div class="ins">
    <div class="kpis">${s.kpis.map(kpi).join("")}</div>
    <div class="two"><div><h4>잘하고 있는 점</h4>${s.good.length ? list(s.good) : '<p class="note">전국 평균보다 나은 항목이 없습니다.</p>'}</div>
      <div><h4>함께 볼 점</h4>${list(s.watch)}</div></div>
    <p class="note">문장은 자료에서 규칙으로 뽑았습니다(AI 아님).${editable ? " 인쇄 전에 문장을 눌러 고칠 수 있습니다." : ""} ▲는 좋은 쪽, ▼는 나쁜 쪽입니다(출하월령은 짧을수록 좋음).</p></div>`;
}
