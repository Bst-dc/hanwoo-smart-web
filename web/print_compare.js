// 전국 1:1 비교표 인쇄·내려받기 — 화면에 이미 불러온 출하성적 응답(d)으로 A4 한 장짜리 독립 HTML 을 만든다.
// 서버 호출 없이 브라우저에서 만들고, 새 탭에서 열어 인쇄하거나 HTML 파일로 내려받는다.
import { esc, num } from "./api.js?v=db1da54517";
import { INSIGHTS_CSS, gradesHtml, spreadHtml, yieldCauseHtml } from "./insights_view.js?v=db1da54517";

const CSS = `
/* 큰 글씨 안내문 모양(2026-12-10 사용자가 안티그래비티 시안 4번을 고름): 어르신 농가가 읽기 쉽게 글자·선을 크고 굵게.
   색은 검정·회색, 판정 글자만 좋음(남색)·보완(빨강). 기본 글자 16px(12pt), 위 '글자 크기'로 바꿀 수 있다. */
@page { size: A4; margin: 14mm 15mm; }
* { box-sizing: border-box; }
body { font-family: "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; color: #111; margin: 0; font-size: var(--fs, 16px); line-height: 1.55; }
.bar { padding: 10px 14px; background: #f3f4f6; border-bottom: 1px solid #d1d5db; display: flex; gap: 12px; align-items: center; font-size: 14px; }
.bar button { padding: 8px 14px; font-size: 14px; font-weight: 700; border: 0; border-radius: 8px; background: #222; color: #fff; cursor: pointer; }
.bar select { font-size: 14px; padding: 6px; }
.sheet { max-width: 180mm; margin: 0 auto; padding: 16px; }
.doc-head { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 3px solid #111; padding-bottom: 8px; margin-bottom: 12px; }
h1 { font-size: calc(var(--fs, 16px) * 1.9); margin: 0; letter-spacing: 1px; font-weight: 700; }
.doc-head .date { font-weight: 700; font-size: calc(var(--fs, 16px) - 1px); }
table { width: 100%; border-collapse: collapse; margin-bottom: 12px; font-variant-numeric: tabular-nums; }
th, td { border: 1px solid #333; padding: 6px 8px; text-align: center; }
th { background: #e6e6e6 !important; color: #111; font-weight: 700; word-break: keep-all; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.info { border: 2px solid #111; }
.info th { background: #efefef !important; width: 19%; }
.info td { width: 31%; text-align: left; font-weight: 700; }
h2 { font-size: calc(var(--fs, 16px) + 3px); font-weight: 700; margin: 16px 0 6px; padding-bottom: 3px; border-bottom: 2px solid #222; break-after: avoid; page-break-after: avoid; }
h2 .sub { font-size: calc(var(--fs, 16px) - 3px); font-weight: 400; color: #444; margin-left: 6px; }
.data { border-top: 2.5px solid #111; border-bottom: 2.5px solid #111; }
.data th, .data td { border-width: 1.5px; padding: 7px 10px; }
.data thead th { border-bottom: 2px solid #111; }
.data tbody th { background: none !important; text-align: left; padding-left: 12px; }
.data td.num { text-align: right; }
.data td.mine { font-weight: 700; background: #fafafa; }
.data td.judge { font-weight: 700; font-size: calc(var(--fs, 16px) + 1px); }
.good { color: #0a4b8c; } .mid { color: #333; } .fix { color: #b01818; }
.notes { list-style: none; margin: 6px 0 10px; padding-left: 4px; }
.notes li { margin-bottom: 5px; }
.notes:focus { outline: 2px solid #facc15; }
.doc-foot { margin-top: 14px; border-top: 1px solid #777; padding-top: 4px; font-size: calc(var(--fs, 16px) - 4px); color: #444; }
.note { color: #444; font-size: calc(var(--fs, 16px) - 3px); }
/* 추이 차트: 같은 크기 2열, 범례는 위에 한 번만 (선 모양은 2026-12 A안 그대로) */
.charts { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px 22px; margin-bottom: 8px; }
.page2 { break-before: page; page-break-before: always; }
.chart { border-top: 1.5px solid #333; padding-top: 6px; break-inside: avoid; }
.chart h3 { font-size: calc(var(--fs, 16px) - 1px); margin: 0 0 2px; text-align: left; font-weight: 700; }
.chart h3 small { color: #444; font-weight: 400; font-size: calc(var(--fs, 16px) - 3px); }
.chart div { position: relative; height: 190px; }
.legend { display: flex; gap: 18px; align-items: center; font-size: calc(var(--fs, 16px) - 2px); margin: 0 0 8px; }
.legend svg { vertical-align: middle; margin-right: 4px; }
@media (max-width: 640px) { .charts { grid-template-columns: 1fr; } }
tr { break-inside: avoid; }
thead { display: table-header-group; }          /* 표가 다음 쪽으로 넘어가면 머리글 줄을 다시 찍는다 */
h3 { break-after: avoid; page-break-after: avoid; }
th.rh { background: none !important; color: inherit; text-align: left; white-space: nowrap; }
td.l { text-align: left; white-space: nowrap; }
/* 최근 3년 표: 10칸이라 글자를 한 단계 줄여 A4 폭에 맞춘다. 연도 묶음(농가+전국)은 쪽 사이에서 갈라지지 않게 */
.trend { table-layout: fixed; font-size: calc(var(--fs, 16px) - 3px); border-top: 2.5px solid #111; border-bottom: 2.5px solid #111; }
.trend th, .trend td { padding: 4px 2px; }
.trend th { line-height: 1.25; }
.trend col.y { width: 9%; } .trend col.g { width: 6.5%; } .trend col.h { width: 8.5%; }
.trend tbody { break-inside: avoid; }
.trend tbody + tbody tr:first-child > * { border-top: 2px solid #111; }
.trend tr.farm td { font-weight: 700; }
.trend tr.nat td { color: #555; }
.cow-age th, .cow-age td { padding: 6px 6px; font-size: calc(var(--fs, 16px) - 2px); }
.cow-age tbody th { white-space: nowrap; }
.cow-age tr.nat th, .cow-age tr.nat td { color: #555; }
.cow-age tr.mine th, .cow-age tr.mine td { font-weight: 700; background: #fafafa; }
@page { @bottom-center { content: counter(page) " / " counter(pages); font-size: 9pt; color: #555; } }
@media print { .bar { display: none; } .sheet { padding: 0; max-width: none; } .chart div { height: 190px !important; } .notes:focus { outline: none; } * { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }
`;

// 판정 글자는 화면과 같다(서버 진단 문구 그대로). 여기서는 색만 정한다: 좋음=good, 보완 필요=fix, 나머지=mid.
const TONE = { "좋음": "good", "보완 필요": "fix" };
const judge = (t) => [t, TONE[t] || "mid"];

function compareTable(rows) {
  // 첫 칸은 줄 머리글(th scope=row) — 화면 읽기 프로그램이 값마다 어느 평가항목인지 알려 준다
  return `<table class="data"><colgroup><col style="width:30%"><col style="width:18%"><col style="width:18%"><col style="width:18%"><col style="width:16%"></colgroup>
    <thead><tr><th scope="col">항목</th><th scope="col">우리 농가</th><th scope="col">전국 평균</th><th scope="col">차이</th><th scope="col">판정</th></tr></thead><tbody>${rows.map((r) => {
    const [word, cls] = judge(r.diagnosis);
    return `<tr><th scope="row">${esc(r.item)}</th><td class="num mine">${esc(r.farm)}</td><td class="num">${esc(r.national)}</td><td class="num">${esc(r.diff)}</td><td class="judge ${cls}">${word}</td></tr>`; }).join("")}</tbody></table>`;
}

// 암소 월령별 성적: 전국(암소 전체) 한 줄 + 농가 암소 전체·36개월 미만·36~59개월·60개월 이상. 전국에는 월령 구분이 없다.
function cowAgeTable(ca) {
  const keys = ["carcass_weight", "bms", "ribeye", "backfat", "q1plus", "month_age"];
  const v = (x) => (x === null || x === undefined ? "-" : Number(x).toFixed(1));
  const head = ["구분", "두수", "도체중 (kg)", "근내지방도", "등심단면적 (㎠)", "등지방 (mm)", "1+이상 (%)", "월령"];
  const tr = (name, heads, r, cls) => `<tr class="${cls}"><th scope="row">${esc(name)}</th><td class="num">${heads}</td>${keys.map((k) => `<td class="num">${v(r[k])}</td>`).join("")}</tr>`;
  return `<table class="data cow-age"><colgroup><col style="width:24%"><col style="width:8%"><col span="6"></colgroup><thead><tr>${head.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>
    ${tr("전국 암소 전체", "-", ca.national, "nat")}
    ${ca.rows.map((r) => tr(r.band === "암소 전체" ? "우리 농가 전체" : `└ ${r.band}`, `${num(r.heads)}두`, r, r.band === "암소 전체" ? "mine" : "")).join("")}
  </tbody></table><p class="note">36·60개월은 윗구간에 넣었습니다. 전국 통계에는 월령 구분이 없어 전국은 암소 전체 평균만 적었습니다.${ca.unknown ? ` 월령이 없는 ${num(ca.unknown)}두는 구간에서 뺐습니다.` : ""}</p>`;
}

function trendTable(t) {
  // 출하두수는 농가 줄에만 (전국 평균에는 두수가 없다)
  // 연도마다 tbody 하나(농가·전국 두 줄): 연도 칸을 두 줄에 걸쳐 한 번만 적고, 쪽이 바뀌어도 두 줄이 갈라지지 않게 한다.
  const head = ["연도", "구분", "출하두수", ...t.metrics.map((m) => m.label)];
  const cell = (v) => `<td>${esc(v === null || v === undefined || v === "" ? "-" : v)}</td>`;
  const body = t.table.map((r) => `<tbody>
    <tr class="farm"><th scope="rowgroup" rowspan="2" class="rh">${esc(r.year)}년</th><td class="l">농가</td>${cell(`${(r.heads ?? 0).toLocaleString("ko-KR")}두`)}${r.farm.map(cell).join("")}</tr>
    <tr class="nat"><td class="l">전국</td>${cell("-")}${r.national.map(cell).join("")}</tr></tbody>`).join("");
  const cols = `<colgroup><col class="y"><col class="g"><col class="h">${t.metrics.map(() => "<col>").join("")}</colgroup>`;
  return `<table class="trend">${cols}<thead><tr>${head.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>${body}</table>`;
}

// 추이 차트 7개 (2026-12 단정한 인쇄용). 모두 같은 크기의 선 차트를 2열로 한 쪽에 모은다.
// 농가 = 진한 남색 실선·속이 찬 점, 전국 평균 = 회색 점선·속이 빈 점 (흑백 인쇄에서도 선 모양으로 구분).
// 숫자는 마지막 연도 값만 적는다(연도별 값은 바로 위 종합 비교표에 있다). 값이 모두 없는 지표는 그리지 않는다.
const CHARTS = [
  { key: "bms", name: "근내지방도", unit: "BMS" },
  { key: "carcass_weight", name: "도체중", unit: "kg" },
  { key: "backfat", name: "등지방두께", unit: "mm" },
  { key: "ribeye", name: "등심단면적", unit: "㎠" },
  { key: "month_age", name: "출하월령", unit: "개월" },
  { key: "c_grade", name: "C등급 출현율", unit: "%" },
  { key: "q1plus", name: "1+등급 이상 출현율", unit: "%" },
];
const FARM = "#1e40af", NAT = "#6b7280";

function chartsBlock(t) {
  const specs = CHARTS.filter((c) => t.series[c.key] && [...t.series[c.key].farm, ...t.series[c.key].national].some((v) => v != null));
  if (!specs.length) return { html: "", script: "" };
  const data = specs.map((c) => ({ farm: t.series[c.key].farm, national: t.series[c.key].national }));
  const json = JSON.stringify({ labels: t.years.map((y) => `${y}년`), charts: data, farm: FARM, nat: NAT }).replace(/</g, "\\u003c");
  const card = (c, i) => `<div class="chart"><h3>${esc(c.name)} <small>(${esc(c.unit)})</small></h3><div><canvas id="c${i}" role="img" aria-label="${esc(c.name)} 연도별 농가·전국 평균 추이"></canvas></div></div>`;
  const key = (color, dash, filled) => `<svg width="26" height="10" aria-hidden="true"><line x1="1" y1="5" x2="25" y2="5" stroke="${color}" stroke-width="2"${dash ? ' stroke-dasharray="5 4"' : ""}/><circle cx="13" cy="5" r="3.5" fill="${filled ? color : "#fff"}" stroke="${color}" stroke-width="${filled ? 0 : 1.6}"/></svg>`;
  const legend = `<div class="legend"><span>${key(FARM, false, true)}농가</span><span>${key(NAT, true, false)}전국 평균</span></div>`;
  const html = `${legend}<div class="charts">${specs.map(card).join("")}</div>`;
  const script = `<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<script>
(function () {
  var D = ${json};
  if (typeof Chart === "undefined") { Array.prototype.forEach.call(document.querySelectorAll(".charts, .legend"), function (e) { e.style.display = "none"; }); return; }
  // 끝값 숫자: 마지막 점 오른쪽에 적는다. 농가·전국 숫자가 세로로 13px 안에 붙으면 위아래로 벌려 겹치지 않게 한다.
  var endLabels = { id: "endLabels", afterDatasetsDraw: function (ch) {
    var ctx = ch.ctx, items = [];
    ch.data.datasets.forEach(function (ds, di) {
      var last = -1; ds.data.forEach(function (v, i) { if (v != null) last = i; });
      if (last < 0) return;
      var pt = ch.getDatasetMeta(di).data[last];
      items.push({ x: pt.x + 8, y: pt.y, text: Number(ds.data[last]).toFixed(1), color: di === 0 ? "#111827" : "#4b5563", bold: di === 0 });
    });
    if (items.length === 2 && Math.abs(items[0].y - items[1].y) < 13) {
      var up = items[0].y <= items[1].y ? items[0] : items[1], down = up === items[0] ? items[1] : items[0];
      var mid = (up.y + down.y) / 2; up.y = mid - 6.5; down.y = mid + 6.5;
    }
    ctx.save(); ctx.textAlign = "left"; ctx.textBaseline = "middle";
    items.forEach(function (it) { ctx.font = (it.bold ? "bold " : "") + "11px 'Malgun Gothic', sans-serif"; ctx.fillStyle = it.color; ctx.fillText(it.text, it.x, it.y); });
    ctx.restore(); } };
  // PDF 선명도: 캔버스를 화면 배율보다 크게(최소 3배) 그려 둔다. 1배로 그리면 PDF·인쇄에서 글자와 선이 흐리다.
  var DPR = Math.max(window.devicePixelRatio || 1, 3), charts = [];
  // 인쇄 미리보기는 쪽 폭이 화면과 달라, 바뀐 칸 크기에 맞춰 다시 그린다 (안 하면 차트가 늘어나거나 잘린다)
  function fit() { charts.forEach(function (ch) { ch.resize(); }); }
  window.addEventListener("beforeprint", fit);
  window.addEventListener("afterprint", fit);
  if (window.matchMedia) window.matchMedia("print").addEventListener("change", fit);
  D.charts.forEach(function (c, i) {
    charts.push(new Chart(document.getElementById("c" + i), {
      type: "line", plugins: [endLabels],
      data: { labels: D.labels, datasets: [
        { label: "농가", data: c.farm, borderColor: D.farm, backgroundColor: D.farm, borderWidth: 2, tension: 0, pointRadius: 4, pointBackgroundColor: D.farm, pointBorderColor: "#fff", pointBorderWidth: 1.5, order: 1 },
        { label: "전국 평균", data: c.national, borderColor: D.nat, backgroundColor: "#fff", borderWidth: 2, borderDash: [5, 4], tension: 0, pointRadius: 3.5, pointBackgroundColor: "#fff", pointBorderColor: D.nat, pointBorderWidth: 1.6, order: 2 } ] },
      options: { responsive: true, maintainAspectRatio: false, animation: false, devicePixelRatio: DPR, layout: { padding: { top: 8, right: 4 } },
        plugins: { legend: { display: false }, tooltip: { enabled: true } },
        // offset: 첫·끝 연도의 점을 칸 가운데로 들여, 끝값 숫자가 들어갈 자리를 오른쪽에 남긴다
        scales: { x: { offset: true, ticks: { font: { size: 11 }, color: "#374151" }, grid: { display: false }, border: { color: "#9ca3af" } },
                  y: { grace: "20%", ticks: { font: { size: 10 }, color: "#6b7280", maxTicksLimit: 5 }, grid: { color: "#eceef1" }, border: { display: false } } } }
    }));
  });
})();
</script>`;
  return { html, script };
}

const GN = { 거세: "거세우", 암: "암소" };

// 비교 해·성별을 바꾼 까닭과 올해 진행 중 출하(2027-01 토론 결정) — 화면과 인쇄물이 같은 말을 쓴다
export function basisNoteText(d) {
  const lines = [];
  if (d.cmp_note) lines.push(d.cmp_note);
  const p = d.in_progress;
  if (p) {
    const parts = [p.steer ? `거세 ${p.steer}두` : "", p.cow ? `암소 ${p.cow}두` : ""].filter(Boolean).join("·");
    lines.push(`${p.year}년 출하는 진행 중(${parts})입니다. 전국값이 ${p.national_last}년까지만 있어 ${p.year}년 전국값이 나오면 판정합니다. 지금 보려면 연도에서 ${p.year}년을 고르세요.`);
  }
  return lines;
}

/** d: /api/farms/{id}/shipments 응답, ctx: { gName, yearCaption } */
export function compareSheetHtml(d, { gName, yearCaption }) {
  const f = d.farm;
  // 추정 수익성은 인쇄본에서 뺐다(2026-12-10 사용자 요청). 화면에는 그대로 있다.
  const ch = chartsBlock(d.trend);
  const today = new Date().toLocaleDateString("ko-KR");
  // 문서 순서: 1 전국 평균과 비교 · (암소면) 암소 월령별 성적 · 2 잘된 점 · 3 보완할 점 · 4 최근 3년 성적 · 5 연도별 변화(차트) · 6 등급 분포 · 7 육량등급 원인 · 8 개체별 편차
  const ins = d.insights;
  // 등급 분포·개체 편차: 전체 누적이면 추이와 같은 해들(전국은 농가 두수 가중), 연도를 고르면 그 해 한 해(2027-01)
  const yrs = ins?.years || [];
  const span = yrs.length > 1 ? `${yrs[0]}~${yrs.at(-1)}년` : yrs.length ? `${yrs[0]}년` : "전체";
  const natLabel = yrs.length > 1 ? `${span} 두수 가중` : `${yrs[0] ?? ""}년`;
  const scope = ins ? `${span} 출하 ${esc(GN[ins.gender] || ins.gender)} ${num(ins.n)}두, 전국은 ${natLabel}` : "";
  // 뒷장 쪽마다 어느 소 이야기인지 적는다 — 앞장과 기간이 같은지 농가가 바로 알게
  const pageTag = ins ? `<p class="pg-tag">${esc(f.name)} · ${span} ${esc(GN[ins.gender] || ins.gender)} ${num(ins.n)}두</p>` : "";
  const natThrough = d.national_source?.through?.[String(d.national_year)];
  const notesTop = basisNoteText(d);
  let no = 0;
  const h2 = (title, sub = "") => `<h2>${++no}. ${title}${sub ? `<span class="sub">(${sub})</span>` : ""}</h2>`;
  const sum = ins?.summary;
  // 문장은 인쇄 전에 눌러 고칠 수 있다
  const notes = (items) => `<ul class="notes" contenteditable="true">${items.map((t, k) => `<li>${k + 1}) ${esc(t)}</li>`).join("")}</ul>`;
  const grades = gradesHtml(ins?.grades, GN[ins?.gender] || "", `전국 ${natLabel}`);
  const spread = spreadHtml(ins?.spread);
  const yieldCause = yieldCauseHtml(ins?.yield_cause);
  const trendYears = d.trend.years.length > 1 ? `${d.trend.years[0]}~${d.trend.years.at(-1)}년` : `${d.trend.years[0]}년`;
  const body = [
    notesTop.length ? `<div class="basis-note">${notesTop.map((t) => `<p>${esc(t)}</p>`).join("")}</div>` : "",
    `${h2("전국 평균과 성적 비교", `${esc(d.cmp_year)}년 ${esc(GN[d.cmp_gender] || d.cmp_gender)} ${num(d.total_count)}두 · 전국 ${esc(d.national_year)}년${natThrough ? `(${natThrough}월까지)` : ""} 평균${(d.national_source?.estimated?.[d.cmp_gender] || []).includes(d.national_year) ? " · 도체성적은 추정치" : ""}`)}${compareTable(d.comparison)}`,
    d.cow_age?.rows?.length ? `${h2("암소 월령별 성적", "도축 월령 36개월 미만 · 36~59개월 · 60개월 이상")}${cowAgeTable(d.cow_age)}` : "",
    sum ? `${h2("잘된 점")}${sum.good.length ? notes(sum.good) : '<p class="notes">전국 평균보다 나은 항목이 없습니다.</p>'}` : "",
    sum ? `${h2("보완할 점")}${notes(sum.watch)}` : "",
    `${h2(`${trendYears} 성적`, "연도마다 그 해 전국 평균과 비교")}${trendTable(d.trend)}`,
    // 큰 글씨라 1쪽이 넘친다 — 차트는 새 쪽을 강제하지 않고 3년 표 뒤에 이어 흐르게 둔다(차트 하나는 쪽 사이에서 갈라지지 않음)
    ch.html ? `${h2("연도별 변화", trendYears)}${ch.html}` : "",
    grades ? `<div class="page2">${pageTag}${h2("등급 분포", scope)}${grades}</div>` : "",
    yieldCause ? `<div class="page2">${pageTag}${h2("육량등급 원인", scope)}${yieldCause}</div>` : "",
    spread ? `<div class="page2">${pageTag}${h2("개체별 편차", yrs.length > 1 ? scope.replace(`전국은 ${natLabel}`, "전국은 연도별 선") : scope)}${spread}</div>` : "",
  ].join("\n");
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(f.name)} 한우 출하성적 비교표</title><style>${CSS}${INSIGHTS_CSS}${DOC_INS_CSS}</style></head><body>
<div class="bar"><button onclick="window.print()">인쇄 (A4)</button><label>글자 크기 <select onchange="document.documentElement.style.setProperty('--fs', this.value)"><option value="14px">작게</option><option value="16px" selected>보통</option><option value="18px">크게</option><option value="20px">아주 크게</option></select></label><span>문장은 눌러서 고칠 수 있습니다. 인쇄 창에서 'PDF로 저장'을 고르면 파일로도 받습니다.</span></div>
<div class="sheet">
<div class="doc-head"><h1>한우 출하성적 비교표</h1><div class="date">출력일: ${esc(today)}</div></div>
<table class="info"><tr><th scope="row">농가명</th><td>${esc(f.name)}${f.region ? ` (${esc(f.region)})` : ""}</td><th scope="row">조합원번호</th><td>${esc(f.code || "미등록")}</td></tr>
  <tr><th scope="row">출하 구분</th><td>${esc(gName)} (${esc(yearCaption)})</td><th scope="row">출하 두수</th><td>${num(d.total_count)}두</td></tr></table>
${body}
<p class="doc-foot">대구축협 한우 컨설팅. 자료: 축산물품질평가원 등급판정 결과, 전국 평균은 축산물품질평가원·KOSIS 통계.</p>
</div>${ch.script}</body></html>`;
}

// 문서용으로 추가 분석 표를 본문 표와 같은 모양(회색 머리글·진한 선)으로 맞춘다
const DOC_INS_CSS = `
.pg-tag { margin: 0 0 4px; text-align: right; font-size: calc(var(--fs, 16px) - 4px); color: #444; }
.basis-note { margin: 10px 0 0; padding: 8px 10px; border: 1px solid #999; font-size: calc(var(--fs, 16px) - 2px); }
.basis-note p { margin: 2px 0; }
.ins { font-size: calc(var(--fs, 16px) - 3px); }
.ins th, .ins td { border-color: #333; }
.ins thead th { background: #e6e6e6 !important; color: #111; }
.ins h4 { font-size: calc(var(--fs, 16px) - 1px); }
.ins h4 small, .ins .note { color: #444; }
@media print { .ins { line-height: 1.35; } .ins svg[role="img"] { max-width: 600px; } .ins .read { display: none; } }   /* 개체별 편차·육량 원인이 한 쪽에 들어가게. 육량 원인은 위 결론 상자와 평균표가 같은 내용을 말해 한 줄 설명은 뺀다 */
`;

export function openCompareSheet(html) {
  const url = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
  const w = window.open(url, "_blank");
  if (!w) location.href = url;                 // 팝업이 막히면 현재 탭에서 연다
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function downloadCompareSheet(html, filename) {
  const url = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
