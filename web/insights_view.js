// 출하성적 추가 분석 그리기 (2026-12) — 등급 분포 · 개체 편차 · 방문용 한 장 요약.
// 화면(pages/shipment.js)과 인쇄 창(print_compare.js)이 같은 HTML 을 쓴다. 숫자·문장은 서버(insights.py)가 만든다.
// 차트 모양은 인쇄 비교표 A안과 같다: 농가 남색, 전국 회색 점선, 꾸밈 없음. 좋고 나쁨은 색과 함께 ▲/▼ 글자로.
import { esc } from "./api.js?v=db1da54517";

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
.ins .cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr)); gap: 16px; }
.ins .cols > div { min-width: 0; }
.ins .tw { overflow-x: auto; -webkit-overflow-scrolling: touch; }   /* 폰: 표만 옆으로 넘기고 화면 전체는 밀리지 않게 */
.ins h4 { font-size: 13px; font-weight: 700; margin: 0 0 6px; }
.ins h4 small { color: #6b7280; font-weight: 400; }
.ins .note { color: #6b7280; font-size: 12px; margin: 8px 0 0; }
.ins .legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: #374151; margin: 0 0 6px; align-items: center; }
.ins .legend svg { display: inline-block; vertical-align: middle; margin-right: 4px; }   /* 화면 기본 스타일이 svg 를 블록으로 만들어 기호가 글자 위로 올라가는 것을 막는다 */
.ins .sw { display: inline-block; width: 10px; height: 10px; margin-right: 4px; vertical-align: -1px; }
.ins .hbar { border: 0; }
.ins .hbar td { border: 0; padding: 2px 4px; text-align: left; }
.ins .hbar td.lab { width: 40px; font-weight: 600; }
.ins .hbar td.num { width: 1%; text-align: right; font-size: 12px; color: #374151; white-space: nowrap; }
.ins .bars i { display: block; height: 9px; margin: 1px 0; border-radius: 0 2px 2px 0; }
.ins svg[role="img"] { display: block; max-width: 720px; }   /* 넓은 화면에서 점그래프 글자가 커지지 않게 */
.ins .data { border-top: 2.5px solid #111; border-bottom: 2.5px solid #111; }
.ins .read { margin: 6px 0 0; }
.ins .why { border: 2px solid #111; background: #f4f4f4; padding: 8px 12px; margin: 4px 0 6px; line-height: 1.55; }
.ins .why span { display: block; }
.ins .why b.wt { display: block; margin-bottom: 2px; }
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
@media print { .ins .cols, .ins .two { grid-template-columns: repeat(2, minmax(0, 1fr)); } .ins .yc svg { max-width: 370px; } .ins [contenteditable] { outline: none; } .ins th, .ins td { padding: 2px 4px; } .ins h4 { margin-bottom: 3px; } }
`;

// ── 2. 등급 분포 ───────────────────────────────────────────────
export function gradesHtml(g, gName, natLabel) {
  if (!g || !g.n) return "";
  const max = Math.max(1, ...g.quality.map((q) => Math.max(q.rate, q.national ?? 0)));
  const bar = (rate, color) => `<i style="width:${(rate / max) * 100}%;background:${color}"></i>`;
  const noNat = (q) => g.few || q.national === null || q.national === undefined;
  const rows = g.quality.map((q) => `<tr><td class="lab">${esc(q.grade)}</td>
      <td class="bars">${bar(q.rate, FARM)}${noNat(q) ? "" : bar(q.national, "#d1d5db")}</td>
      <td class="num"><b>${f1(q.rate)}%</b> (${q.count}두)${g.few ? "" : ` · ${noNat(q) ? "-" : `${f1(q.national)}%`}`}</td></tr>`).join("");
  const cmax = Math.max(1, ...g.cross.flat());
  const cell = (n) => { const a = n / cmax; return `<td style="background:rgba(30,64,175,${(a * 0.55).toFixed(2)});color:${a > 0.6 ? "#fff" : "#111827"}">${n || "·"}</td>`; };
  const yTotals = g.yield.map((y) => `<td><b>${y.count}</b></td>`).join("");
  const cross = `<table><thead><tr><th scope="col">육질 ↓ · 육량 →</th>${g.yield.map((y) => `<th scope="col">${y.grade}</th>`).join("")}<th scope="col">계</th></tr></thead><tbody>
      ${g.quality.map((q, i) => `<tr><th scope="row">${esc(q.grade)}</th>${g.cross[i].map(cell).join("")}<td><b>${q.count}</b></td></tr>`).join("")}
      <tr><th scope="row">계</th>${yTotals}<td><b>${g.n - g.other}</b></td></tr></tbody></table>`;
  const c = g.yield.find((y) => y.grade === "C");
  // 5두 미만이면 한 마리가 20%p 넘게 움직인다 — 두수만 보이고 전국보다 높다·낮다는 말하지 않는다(2027-01 토론 결정)
  const read = g.few
    ? `${g.n}두뿐이라 한 마리가 비율을 크게 바꿉니다. 전국과 견주지 않고 두수만 보여 드립니다.`
    : `1+ 이상은 <b>${f1(g.q1plus)}%</b>${g.nat_q1plus === null || g.nat_q1plus === undefined ? "" : `로 전국(${f1(g.nat_q1plus)}%)보다 ${g.q1plus >= g.nat_q1plus ? "높습니다" : "낮습니다"}`}. `
      + `육량 C는 <b>${f1(c.rate)}%</b>${c.national === null || c.national === undefined ? "" : `(전국 ${f1(c.national)}%)`}입니다.`;
  return `<div class="ins">
    <div class="cols"><div><h4>육질등급 비율 <small>(${esc(gName)} ${g.n}두 · ${esc(natLabel)})</small></h4>
      <div class="legend"><span><i class="sw" style="background:${FARM}"></i>농가</span>${g.few ? "" : `<span><i class="sw" style="background:#d1d5db"></i>전국</span>`}</div>
      <table class="hbar">${rows}</table></div>
    <div><h4>육질 × 육량 교차표 <small>(두수, 진할수록 많음)</small></h4>${cross}</div></div>
    <p class="note">${read}${g.other ? ` 등외 ${g.other}두는 교차표에서 뺐습니다.` : ""}</p>
    ${byYear(g.by_year)}</div>`;
}

// 연도별 육질등급 비율 — 농가 % 굵게, 아래 작은 글자로 그 해 전국 %
function byYear(list) {
  if (!list || list.length < 2) return "";
  const pc = (v) => (v === null || v === undefined ? "-" : `${f1(v)}%`);
  const rows = list.map((y) => `<tr><th scope="row">${y.year}년 <small style="color:#6b7280;font-weight:400">${y.n}두</small></th>
      ${y.quality.map((q) => `<td>${y.n ? `<b>${pc(q.rate)}</b>` : "-"}<br><small style="color:#6b7280">${pc(q.national)}</small></td>`).join("")}
      <td>${y.n ? `<b>${pc(y.q1plus)}</b>` : "-"}<br><small style="color:#6b7280">${pc(y.nat_q1plus)}</small></td></tr>`).join("");
  return `<h4 style="margin-top:14px">연도별 육질등급 비율 <small>(윗줄 농가, 아랫줄 그 해 전국)</small></h4>
    <div style="overflow-x:auto"><table><thead><tr><th scope="col">연도</th>${list[0].quality.map((q) => `<th scope="col">${esc(q.grade)}</th>`).join("")}<th scope="col">1+ 이상</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

// ── 3. 개체 편차 ───────────────────────────────────────────────
function niceStep(range) {
  const raw = range / 5, p = 10 ** Math.floor(Math.log10(raw)), n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}
// 연도 색 (2026-12-11 사용자가 '연도마다 다른 색'을 고름): 오래된 해 회색 → 가운데 해 주황 → 가장 최근 해 남색.
// 같은 남색 진하기 3단계는 점이 겹치면 구분이 안 되고 흑백 인쇄에서 거의 같은 회색이었다.
// 흑백으로 뽑아도 옅음(회색) → 중간(주황) → 진함(남색) 순서가 남게 명도 차례를 맞췄다. 3년을 넘으면 오래된 해는 가장 앞 색.
// 색각 이상 구분(ΔE 17 이상)은 검사기 통과. 회색은 흰 바탕과 대비가 2.5라 연도 범례를 항상 보이게 둔다.
const YEAR_COLORS = ["#9aa3b2", "#d9620f", "#1e3a8a"];
function yearColor(years) {
  const uniq = [...new Set(years)].sort();
  return (y) => YEAR_COLORS[Math.max(0, YEAR_COLORS.length - (uniq.length - uniq.indexOf(y)))];
}
// nats: 연도별 전국 값 [{year, value}] — 있으면 해마다 선을 긋고, 없으면 전국 평균 한 줄.
function strip(s, label, integer, nats) {
  const nlist = nats && nats.length ? nats.filter((n) => n.value !== null && n.value !== undefined)
    : (s.national === null || s.national === undefined ? [] : [{ year: null, value: s.national }]);
  const vals = s.values, all = [...vals, ...nlist.map((n) => n.value)];
  let lo = Math.min(...all), hi = Math.max(...all);
  if (integer) { lo = Math.floor(lo); hi = Math.ceil(hi); if (hi - lo < 4) { lo = Math.max(1, lo - 1); hi = Math.min(9, hi + 1); } }
  const step = integer ? 1 : niceStep(Math.max(hi - lo, 1));
  if (!integer) { lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step; }
  const W = 640, L = 24, R = 24, x = (v) => L + ((v - lo) / Math.max(hi - lo, 1e-9)) * (W - L - R);
  let g = "";
  for (let t = lo; t <= hi + 1e-9; t += step) g += `<line x1="${x(t)}" y1="20" x2="${x(t)}" y2="92" stroke="#eceef1"/><text x="${x(t)}" y="108" font-size="11" fill="#6b7280" text-anchor="middle">${+t.toFixed(1)}</text>`;
  // 점이 겹치지 않게 세로로 흩뜨린다 (값 순서대로 고정 — 다시 그려도 같은 자리)
  const color = yearColor(s.years || []);
  vals.forEach((v, i) => { g += `<circle cx="${x(v).toFixed(1)}" cy="${(40 + ((i * 0.618034) % 1) * 38).toFixed(1)}" r="4.5" fill="${s.years ? color(s.years[i]) : FARM}" fill-opacity="0.9" stroke="#fff" stroke-width="1"/>`; });
  // 전국 선: 연도마다 한 줄. 라벨은 아래쪽에 쌓고, 두 값이 가까우면 왼쪽·오른쪽으로 갈라 겹치지 않게 한다.
  const mx = x(s.avg);
  nlist.forEach((n, i) => {
    const nx = x(n.value), ly = 124 + i * 14, tag = n.year ? `${n.year} 전국` : "전국";
    // 가장 가까운 다른 연도 값과 90px 안이면 그 쪽 반대로 밀어 글자가 겹치지 않게 한다
    const others = nlist.filter((_, j) => j !== i).map((o) => x(o.value));
    const nearest = others.length ? others.reduce((a, b) => (Math.abs(b - nx) < Math.abs(a - nx) ? b : a)) : null;
    const near = nearest !== null && Math.abs(nearest - nx) < 90;
    const dir = nearest === null ? 0 : nx < nearest ? -1 : nx > nearest ? 1 : (i % 2 ? 1 : -1);   // 값이 같으면 번갈아 양쪽으로
    const anchor = near ? (dir < 0 ? "end" : "start") : "middle", tx = near ? nx + dir * 4 : nx;
    // 선 색 = 그 해 개체 점 색(범례의 연도 색과 같다). 선 끝 점과 아래 글자도 같은 색이라 어느 선이 몇 년도인지 색으로 이어진다.
    const col = (n.year && color(n.year)) || "#6b7280";
    g += `<line x1="${nx}" y1="22" x2="${nx}" y2="92" stroke="${col}" stroke-width="2.5" stroke-dasharray="${i ? "3 3" : "6 4"}"/>`
      + `<circle cx="${nx}" cy="22" r="4" fill="${col}"/>`
      + `<text x="${tx}" y="${ly}" font-size="11" font-weight="600" fill="${col}" text-anchor="${anchor}">● ${tag} ${f1(n.value)}</text>`;
  });
  g += `<line x1="${mx}" y1="22" x2="${mx}" y2="92" stroke="#111827" stroke-width="2"/><text x="${mx}" y="15" font-size="11" font-weight="700" fill="#111827" text-anchor="middle">농가 ${f1(s.avg)}</text>`;
  const H = Math.max(142, 130 + nlist.length * 14);
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="개체별 ${esc(label)} 분포: 평균 ${f1(s.avg)}, 최저 ${f1(s.min)}, 최고 ${f1(s.max)}">${g}</svg>`;
}

// 연도별 전국 값 목록 (by_year 가 없으면 빈 목록 → 전국 평균 한 줄)
const yearNats = (sp, key) => (sp.by_year || []).filter((y) => y[key]).map((y) => ({ year: y.year, value: y[key].national }));

export function spreadHtml(sp) {
  if (!sp) return "";
  if (!sp.has_data) return `<div class="ins"><p class="note">출하 두수가 ${sp.n}두라 편차를 보지 않습니다 (${sp.min_n}두 이상일 때 계산).</p></div>`;
  // 연도별 행: 그 해 농가 평균을 그 해 전국 값과 나란히 본다. 마지막 행은 전체(두 해 이상일 때 연도 평균과 비교).
  const cell = (v) => (v === null || v === undefined ? "-" : f1(v));
  const yearRow = (label, n, b, w) => `<tr><th scope="row">${label}</th><td>${n}</td><td>${b ? f1(b.avg) : "-"}</td><td>${cell(b?.national)}</td><td>${f1(w.avg)}</td><td>${cell(w.national)}</td><td>±${f1(w.sd)}</td></tr>`;
  const yrs = sp.by_year || [];
  const rows = yrs.map((y) => yearRow(`${y.year}년`, y.n, y.bms, y.weight)).join("")
    + (yrs.length > 1 ? yearRow("전체", sp.n, sp.bms, sp.weight) : "");
  // 하위 개체 표: 기준 칸(BMS 또는 도체중)을 굵게
  const bottomTable = (list, boldKey) => `<div class="tw"><table><thead><tr><th scope="col">이력번호</th><th scope="col">도축연도</th><th scope="col">BMS</th><th scope="col">도체중 (kg)</th><th scope="col">등급</th><th scope="col">등지방 (mm)</th><th scope="col">출하월령</th></tr></thead><tbody>
    ${list.map((b) => { const B = (k, v) => (k === boldKey ? `<b>${v}</b>` : v);
      return `<tr><td>${esc(b.animal_no)}</td><td>${b.year ?? "-"}</td><td>${B("bms", b.bms ?? "-")}</td><td>${B("carcass_weight", f1(b.carcass_weight))}</td><td>${esc(b.grade)}</td><td>${f1(b.backfat)}</td><td>${f1(b.month_age)}</td></tr>`; }).join("")}</tbody></table></div>`;
  const shownNote = (list, n) => (list.length < n ? ` · 낮은 ${list.length}두만 표시` : "");
  const bmsBottom = sp.bms_bottom && sp.bms_bottom.length
    ? `<h4 style="margin-top:12px">근내지방도 하위 20% (${sp.bms_bottom_n}두) <small>이 소들을 빼면 농가 평균 ${sgn(sp.bms_lift)}${shownNote(sp.bms_bottom, sp.bms_bottom_n)}</small></h4>${bottomTable(sp.bms_bottom, "bms")}` : "";
  const wBottom = `<h4 style="margin-top:12px">도체중 하위 20% (${sp.bottom_n}두) <small>이 소들을 빼면 농가 평균 ${sgn(sp.lift)} kg${shownNote(sp.bottom, sp.bottom_n)}</small></h4>${bottomTable(sp.bottom, "carcass_weight")}`;
  return `<div class="ins">
    <div class="legend"><span>개체(연도별)</span>${[...new Set(sp.weight.years || [])].sort().map((y) => `<span><i class="sw" style="background:${yearColor(sp.weight.years)(y)};border-radius:50%"></i>${y}년</span>`).join("")}
      <span><svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="#111827" stroke-width="2"/></svg>농가 평균</span>
      <span><svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="#6b7280" stroke-width="2.5" stroke-dasharray="6 4"/></svg>연도별 전국 평균 (점선 색 = 연도)</span></div>
    ${sp.bms ? `<h4>근내지방도 <small>(BMS · ${sp.bms.values.length}두)</small></h4>${strip(sp.bms, "근내지방도", true, yearNats(sp, "bms"))}` : ""}
    <h4>도체중 <small>(kg · ${sp.n}두)</small></h4>${strip(sp.weight, "도체중", false, yearNats(sp, "weight"))}
    <div class="tw"><table style="margin-top:8px"><thead><tr><th scope="col">연도</th><th scope="col">두수</th><th scope="col">BMS 농가</th><th scope="col">BMS 전국</th><th scope="col">도체중 농가 (kg)</th><th scope="col">도체중 전국 (kg)</th><th scope="col">도체중 편차</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${bmsBottom}
    ${wBottom}
    </div>`;
}

// ── 7. 육량등급 원인 ───────────────────────────────────────────────
// 가로 = 등심단면적, 세로 = 등지방두께, 점 크기 = 도체중, 모양·색 = 육량등급(A 속 빈 원, B 회색 원, C 빨간 마름모 — 흑백 인쇄에서도 구분).
// 점선 십자 = 전국 평균. 왼쪽 위(등지방 두껍고 등심 작은 쪽)에 C가 몰려 있는지 본다.
const NAT_LINE = "#6b7280", C_RED = "#b01818";
function yieldChart(yc) {
  const W = 640, H = 330, L = 50, Rm = 20, T = 16, B = 44, pw = W - L - Rm, ph = H - T - B;
  const nat = yc.national || {}, has = (v) => v !== null && v !== undefined;
  const xs = yc.points.map((p) => p.ribeye).concat(has(nat.ribeye) ? [nat.ribeye] : []);
  const ys = yc.points.map((p) => p.backfat).concat(has(nat.backfat) ? [nat.backfat] : []);
  const sx = niceStep(Math.max(Math.max(...xs) - Math.min(...xs), 1)), sy = niceStep(Math.max(Math.max(...ys) - Math.min(...ys), 1));
  const x0 = Math.floor(Math.min(...xs) / sx) * sx, x1 = Math.max(Math.ceil(Math.max(...xs) / sx) * sx, x0 + sx);
  const y0 = Math.max(0, Math.floor(Math.min(...ys) / sy) * sy), y1 = Math.max(Math.ceil(Math.max(...ys) / sy) * sy, y0 + sy);
  const X = (v) => L + ((v - x0) / (x1 - x0)) * pw, Y = (v) => T + ph - ((v - y0) / (y1 - y0)) * ph;
  const ws = yc.points.map((p) => p.weight), wmin = Math.min(...ws), wmax = Math.max(...ws);
  const rad = (w) => 3.6 + (wmax > wmin ? ((w - wmin) / (wmax - wmin)) * 5.4 : 2.7);
  let g = "";
  for (let t = x0; t <= x1 + 1e-9; t += sx) g += `<line x1="${X(t)}" y1="${T}" x2="${X(t)}" y2="${T + ph}" stroke="#eceef1"/><text x="${X(t)}" y="${T + ph + 16}" font-size="12" fill="#444" text-anchor="middle">${+t.toFixed(1)}</text>`;
  for (let u = y0; u <= y1 + 1e-9; u += sy) g += `<line x1="${L}" y1="${Y(u)}" x2="${L + pw}" y2="${Y(u)}" stroke="#eceef1"/><text x="${L - 6}" y="${Y(u) + 4}" font-size="12" fill="#444" text-anchor="end">${+u.toFixed(1)}</text>`;
  g += `<line x1="${L}" y1="${T + ph}" x2="${L + pw}" y2="${T + ph}" stroke="#333"/>`;
  if (has(nat.ribeye)) g += `<line x1="${X(nat.ribeye)}" y1="${T}" x2="${X(nat.ribeye)}" y2="${T + ph}" stroke="${NAT_LINE}" stroke-width="1.6" stroke-dasharray="5 4"/><text x="${X(nat.ribeye) + 4}" y="${T + 11}" font-size="12" fill="#444">전국 ${f1(nat.ribeye)}</text>`;
  if (has(nat.backfat)) g += `<line x1="${L}" y1="${Y(nat.backfat)}" x2="${L + pw}" y2="${Y(nat.backfat)}" stroke="${NAT_LINE}" stroke-width="1.6" stroke-dasharray="5 4"/><text x="${L + pw - 2}" y="${Y(nat.backfat) - 5}" font-size="12" fill="#444" text-anchor="end">전국 ${f1(nat.backfat)}</text>`;
  // 전국 선으로 4등분해 점이 가장 많은 칸을 옅게 칠하고 두수·비율을 적는다 (칸 이름은 등지방·등심 방향)
  if (has(nat.ribeye) && has(nat.backfat) && yc.points.length) {
    const names = { tl: "등지방 두껍고 등심 작은 쪽", tr: "등지방 두껍고 등심 큰 쪽", bl: "등지방 얇고 등심 작은 쪽", br: "등지방 얇고 등심 큰 쪽" };
    const cnt = { tl: 0, tr: 0, bl: 0, br: 0 };
    for (const p of yc.points) cnt[(p.backfat > nat.backfat ? "t" : "b") + (p.ribeye < nat.ribeye ? "l" : "r")]++;
    const key = Object.keys(cnt).reduce((a, b) => (cnt[b] > cnt[a] ? b : a));
    const left = key[1] === "l", top = key[0] === "t";
    const rx = left ? L : X(nat.ribeye), rw = left ? X(nat.ribeye) - L : L + pw - X(nat.ribeye);
    const ry = top ? T : Y(nat.backfat), rh = top ? Y(nat.backfat) - T : T + ph - Y(nat.backfat);
    const tx = left ? rx + 6 : rx + rw - 6, ty = top ? ry + 14 : ry + rh - 8;
    const pct = Math.round((cnt[key] / yc.points.length) * 100);
    g += `<rect x="${rx}" y="${ry}" width="${rw}" height="${rh}" fill="#fde68a" fill-opacity="0.35"/>`
      + `<text x="${tx}" y="${ty}" font-size="12" font-weight="700" fill="#111" text-anchor="${left ? "start" : "end"}" paint-order="stroke" stroke="#fff" stroke-width="3">${names[key]} · ${cnt[key]}두 (${pct}%)</text>`;
  }
  for (const grade of ["B", "A", "C"]) {       // C 를 맨 위에 그려 가려지지 않게
    for (const p of yc.points.filter((q) => q.grade === grade)) {
      const cx = X(p.ribeye).toFixed(1), cy = Y(p.backfat).toFixed(1), r = rad(p.weight);
      if (grade === "A") g += `<circle cx="${cx}" cy="${cy}" r="${r.toFixed(1)}" fill="#fff" stroke="#4b5563" stroke-width="1.8"/>`;
      else if (grade === "B") g += `<circle cx="${cx}" cy="${cy}" r="${r.toFixed(1)}" fill="#9ca3af" stroke="#fff" stroke-width="1"/>`;
      else { const d = r * 1.3; g += `<polygon points="${cx},${cy - d} ${+cx + d},${cy} ${cx},${+cy + d} ${cx - d},${cy}" fill="${C_RED}" stroke="#fff" stroke-width="1"/>`; }
    }
  }
  g += `<text x="${L + pw / 2}" y="${H - 6}" font-size="13" font-weight="700" text-anchor="middle">등심단면적 (㎠)</text>`
    + `<text transform="translate(13 ${T + ph / 2}) rotate(-90)" font-size="13" font-weight="700" text-anchor="middle">등지방두께 (mm)</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="등심단면적과 등지방두께 산점도. 육량 C등급 ${yc.c_count}두">${g}</svg>`;
}

// 육량등급이 갈리는 이유 — A에서 B로 떨어지는 이유, B에서 C로 떨어지는 이유를 각각 등지방·등심·도체중 몫(지수 몇 점)으로 보여 준다.
// 막대가 왼쪽 = 육량지수를 깎은 몫, 오른쪽 = 올린 몫. 가장 크게 깎은 요인은 이름을 굵게.
const sgn2 = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)}`;
const iga = (word) => { const c = word.charCodeAt(word.length - 1); return c >= 0xAC00 && c <= 0xD7A3 && (c - 0xAC00) % 28 ? "이" : "가"; };
const worstPart = (st) => st.parts.reduce((a, b) => (b.points < a.points ? b : a));
const shareOf = (st) => { const w = worstPart(st); return st.diff < 0 && w.points < 0 ? Math.round((w.points / st.diff) * 100) : null; };

function stepBars(st) {
  const W = 330, L = 104, R = 62, rowH = 38, top = 6, cx = L + (W - L - R) / 2, half = (W - L - R) / 2 - 4;
  const H = top + rowH * st.parts.length + 4, max = Math.max(0.5, ...st.parts.map((p) => Math.abs(p.points))), worst = worstPart(st);
  let g = `<line x1="${cx}" y1="${top}" x2="${cx}" y2="${top + rowH * st.parts.length}" stroke="#333" stroke-width="1.5"/>`;
  st.parts.forEach((p, i) => {
    const y = top + i * rowH, w = (Math.abs(p.points) / max) * half, x = p.points < 0 ? cx - w : cx, bold = p === worst && p.points < -0.05;
    g += `<text x="0" y="${y + 15}" font-size="14" font-weight="${bold ? 700 : 400}" fill="#111">${p.label}</text>`
      + `<text x="0" y="${y + 31}" font-size="11.5" fill="#444">${f1(p.from)} → ${f1(p.to)} ${p.unit}</text>`
      + `<rect x="${x.toFixed(1)}" y="${y + 8}" width="${Math.max(w, 1).toFixed(1)}" height="20" fill="${p.points < 0 ? "#374151" : "#9ca3af"}"/>`
      + `<text x="${W - 6}" y="${y + 23}" font-size="14" font-weight="700" text-anchor="end" fill="#111">${sgn2(p.points)}</text>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${st.from_grade}에서 ${st.to_grade}로 육량지수 ${sgn2(st.diff)}점: 등지방 ${sgn2(st.parts[0].points)}, 등심 ${sgn2(st.parts[1].points)}, 도체중 ${sgn2(st.parts[2].points)}">${g}</svg>`;
}

function factorsHtml(f) {
  if (!f || !f.steps.length) return "";
  const lines = f.steps.map((st) => {
    const w = worstPart(st), share = shareOf(st);
    return st.diff < 0
      ? `<span><b>${st.from_grade} → ${st.to_grade}</b> 가장 큰 이유는 <b>${w.label}</b>${share !== null && share > 0 && share <= 100 ? ` (내려간 ${f1(Math.abs(st.diff))}점의 약 ${share}%)` : ""}</span>`
      : `<span><b>${st.from_grade} → ${st.to_grade}</b> 에서는 육량지수가 내려가지 않았습니다</span>`;
  }).join("");
  const cols = f.steps.map((st) => {
    const small = Math.min(st.from_count, st.to_count) < 3 ? ' <small>(두수가 적어 참고)</small>' : "";
    return `<div><h4>${st.from_grade}(${st.from_count}두) → ${st.to_grade}(${st.to_count}두) <small>지수 ${f1(st.ab_index)} → ${f1(st.c_index)} (${sgn2(st.diff)}점)</small>${small}</h4>${stepBars(st)}</div>`;
  }).join("");
  return `<div class="why"><b class="wt">육량등급이 갈리는 이유</b>${lines}</div>
    <div class="cols" style="margin-top:8px">${cols}</div>
    <p class="note">막대 숫자 = 육량지수가 오르내린 점수. 등지방·도체중은 클수록 지수를 내리고, 등심은 클수록 올립니다. 기준 A ${f1(f.threshold_a)}·B ${f1(f.threshold_b)} (한우 ${esc(f.gender)}, 2019.12.1 시행). 실제 등급은 이력제 판정이 정답이고 아주 가벼운 소는 식과 어긋날 수 있습니다.</p>`;
}

export function yieldCauseHtml(yc) {
  if (!yc) return "";
  if (!yc.has_data) return `<div class="ins"><p class="note">육량등급·등지방·등심단면적이 모두 있는 소가 ${yc.n}두라 보지 않습니다 (${yc.min_n}두 이상일 때 계산).</p></div>`;
  const by = Object.fromEntries(yc.by_grade.map((x) => [x.grade, x]));
  const dot = (svg, text) => `<span>${svg}${text}</span>`;
  const legend = `<div class="legend">${dot(`<svg width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="#fff" stroke="#4b5563" stroke-width="1.8"/></svg>`, `A등급 ${by.A.count}두`)}
    ${dot(`<svg width="16" height="16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="#9ca3af"/></svg>`, `B등급 ${by.B.count}두`)}
    ${dot(`<svg width="16" height="16" aria-hidden="true"><polygon points="8,1 15,8 8,15 1,8" fill="${C_RED}"/></svg>`, `<b>C등급 ${by.C.count}두</b>`)}
    <span><svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="${NAT_LINE}" stroke-width="1.6" stroke-dasharray="5 4"/></svg>전국 평균</span><span>점이 클수록 도체중이 무겁습니다</span></div>`;
  const nat = yc.national || {};
  const table = `<div class="tw"><table class="data"><thead><tr><th scope="col">육량등급</th><th scope="col">두수</th><th scope="col">등지방 (mm)</th><th scope="col">등심단면적 (㎠)</th><th scope="col">도체중 (kg)</th></tr></thead><tbody>
    ${yc.by_grade.map((x) => `<tr><th scope="row">${x.grade}</th><td>${x.count}두</td><td>${f1(x.backfat)}</td><td>${f1(x.ribeye)}</td><td>${f1(x.weight)}</td></tr>`).join("")}
    <tr><th scope="row">전국 평균</th><td>-</td><td>${f1(nat.backfat)}</td><td>${f1(nat.ribeye)}</td><td>${f1(nat.weight)}</td></tr></tbody></table></div>`;
  const read = yc.diff
    ? `육량 C ${yc.c_count}두는 A·B보다 등지방이 평균 <b>${sgn(yc.diff.backfat)} mm</b>, 등심단면적이 <b>${sgn(yc.diff.ribeye)} ㎠</b>, 도체중이 <b>${sgn(yc.diff.weight)} kg</b> 차이 납니다.`
    : (yc.c_count ? "A·B등급 소가 없어 비교하지 않았습니다." : "육량 C등급 소가 없습니다.");
  const list = yc.c_items.length ? `<h4 style="margin-top:12px">육량 C등급 소 <small>(등지방이 두꺼운 순, ${yc.c_count}두 중 ${yc.c_items.length}두)</small></h4>
    <div class="tw"><table><thead><tr><th scope="col">이력번호</th><th scope="col">도축연도</th><th scope="col">등지방 (mm)</th><th scope="col">등심단면적 (㎠)</th><th scope="col">도체중 (kg)</th></tr></thead><tbody>
    ${yc.c_items.map((c) => `<tr><td>${esc(c.animal_no)}</td><td>${c.year ?? "-"}</td><td><b>${f1(c.backfat)}</b></td><td>${f1(c.ribeye)}</td><td>${f1(c.weight)}</td></tr>`).join("")}</tbody></table></div>` : "";
  return `<div class="ins">${factorsHtml(yc.factors)}<h4 style="margin-top:12px">소 한 마리씩 보기 <small>(점 하나가 한 마리)</small></h4>${legend}<div class="yc">${yieldChart(yc)}</div><h4>육량등급별 평균</h4>${table}<p class="read">${read}</p>${list}</div>`;
}

// ── 6. 방문용 한 장 요약 ────────────────────────────────────────
/** editable: 인쇄 창에서 문장을 고칠 수 있게 한다 ("다음 방문까지 목표" 칸은 2026-12-10 사용자 요청으로 뺐다) */
export function summaryHtml(s, { editable = false } = {}) {
  if (!s) return "";
  const ed = editable ? ' contenteditable="true"' : "";
  const kpi = (k) => `<div class="kpi"><div class="t">${esc(k.label)}</div>
      <div class="v">${f1(k.farm)} <small>${esc(k.unit)}</small></div>
      <div class="s">전국 ${f1(k.national)}${k.diff === null ? "" : k.good === null ? ` · ${sgn(k.diff)}` : ` · <span class="${k.good ? "good" : "bad"}">${sgn(k.diff)} ${k.good ? "▲" : "▼"}</span>`}</div></div>`;
  const list = (items) => `<ul${ed}>${items.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`;
  return `<div class="ins">
    <div class="kpis">${s.kpis.map(kpi).join("")}</div>
    <div class="two"><div><h4>잘된 점</h4>${s.good.length ? list(s.good) : '<p class="note">전국 평균보다 뚜렷하게 나은 항목이 없습니다.</p>'}</div>
      <div><h4>보완할 점</h4>${list(s.watch)}</div></div>
    <p class="note">▲ 전국보다 좋음, ▼ 전국보다 나쁨 (출하월령은 짧을수록 좋음). 표시가 없으면 평균 수준이거나 두수가 적어 판정하지 않은 것</p></div>`;
}
