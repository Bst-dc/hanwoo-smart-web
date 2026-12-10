// 전국 1:1 비교표 인쇄·내려받기 — 화면에 이미 불러온 출하성적 응답(d)으로 A4 한 장짜리 독립 HTML 을 만든다.
// 서버 호출 없이 브라우저에서 만들고, 새 탭에서 열어 인쇄하거나 HTML 파일로 내려받는다.
import { esc, num } from "./api.js?v=e250b77b09";
import { INSIGHTS_CSS, gradesHtml, spreadHtml, summaryHtml } from "./insights_view.js?v=e250b77b09";

const CSS = `
@page { size: A4; margin: 14mm; }
* { box-sizing: border-box; }
body { font-family: "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; color: #1f2937; margin: 0; font-size: var(--fs, 14px); }
.bar { padding: 10px 14px; background: #f3f4f6; border-bottom: 1px solid #d1d5db; display: flex; gap: 12px; align-items: center; }
.bar button { padding: 8px 14px; font-size: 14px; font-weight: 700; border: 0; border-radius: 8px; background: #166534; color: #fff; cursor: pointer; }
.sheet { max-width: 190mm; margin: 0 auto; padding: 16px; }
h1 { font-size: calc(var(--fs, 14px) + 8px); margin: 0 0 4px; }
h2 { font-size: calc(var(--fs, 14px) + 2px); margin: 16px 0 6px; border-left: 4px solid #166534; padding-left: 8px; }
.meta { color: #4b5563; margin-bottom: 4px; }
table { width: 100%; border-collapse: collapse; margin-bottom: 6px; }
th, td { border: 1px solid #9ca3af; padding: calc(var(--fs, 14px) * 0.45) 6px; text-align: center; }
th { background: #d4ebd9 !important; color: #14532d; font-weight: 700; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
td.l { text-align: left; white-space: nowrap; }
.neg { color: #b91c1c; font-weight: 700; }
/* 추이 차트 (2026-12 단정한 인쇄용): 상자·바탕색 없이 같은 크기 2열, 범례는 위에 한 번만 */
.charts { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px 22px; margin-bottom: 8px; }
.page2 { break-before: page; page-break-before: always; }
.chart { border-top: 1px solid #d1d5db; padding-top: 6px; break-inside: avoid; }
.chart h3 { font-size: 13px; margin: 0 0 2px; text-align: left; color: #1f2937; font-weight: 700; }
.chart h3 small { color: #6b7280; font-weight: 400; font-size: 12px; }
.chart div { position: relative; height: 190px; }
.legend { display: flex; gap: 18px; align-items: center; font-size: 12px; color: #374151; margin: 0 0 8px; }
.legend svg { vertical-align: middle; margin-right: 4px; }
@media (max-width: 640px) { .charts { grid-template-columns: 1fr; } }
.note { color: #6b7280; font-size: calc(var(--fs, 14px) - 2px); }
.bar select { font-size: 14px; padding: 6px; }
tr { break-inside: avoid; }
/* PDF 품질 (2026-12): 숫자 자릿수 정렬, 제목만 쪽 끝에 홀로 남지 않게, 연도 묶음(농가+전국)이 쪽 사이에서 갈라지지 않게 */
table { font-variant-numeric: tabular-nums; }
thead { display: table-header-group; }          /* 표가 다음 쪽으로 넘어가면 머리글 줄을 다시 찍는다 */
h2, h3 { break-after: avoid; page-break-after: avoid; }
th.rh { background: none !important; color: inherit; font-weight: 600; text-align: left; white-space: nowrap; }
.trend tbody { break-inside: avoid; }
.trend tbody + tbody tr:first-child > * { border-top: 2px solid #6b7280; }
th { word-break: keep-all; }                     /* 한글 머리글은 낱말 중간('출하두|수')이 아니라 띄어쓰기에서만 줄을 바꾼다 */
.trend { table-layout: fixed; font-size: calc(var(--fs, 14px) - 1px); }   /* 10칸이 A4 폭(190mm) 안에 들어가게 */
.trend th, .trend td { padding-left: 2px; padding-right: 2px; }
.trend th { line-height: 1.25; }
.trend col.y { width: 9%; } .trend col.g { width: 6.5%; } .trend col.h { width: 8.5%; }
.trend tr.farm td { font-weight: 700; }
.trend tr.nat td { background: #f3f4f6; color: #4b5563; }
@media print { th, td { padding: 2px 4px; } h2 { margin: 10px 0 4px; } .meta { margin-bottom: 2px; } .chart div { height: 190px !important; } * { -webkit-print-color-adjust: exact; print-color-adjust: exact; } .bar { display: none; } .sheet { padding: 0; max-width: none; } }
`;

function compareTable(rows) {
  // 첫 칸은 줄 머리글(th scope=row) — 화면 읽기 프로그램이 값마다 어느 평가항목인지 알려 준다
  return `<table><thead><tr><th scope="col">평가항목</th><th scope="col">농가</th><th scope="col">전국 평균</th><th scope="col">격차</th><th scope="col">진단</th></tr></thead><tbody>${rows.map((r) =>
    `<tr><th scope="row" class="rh">${esc(r.item)}</th><td>${esc(r.farm)}</td><td>${esc(r.national)}</td><td class="${String(r.diff).startsWith("-") ? "neg" : ""}">${esc(r.diff)}</td><td>${esc(r.diagnosis)}</td></tr>`).join("")}</tbody></table>`;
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

/** d: /api/farms/{id}/shipments 응답, ctx: { gName, yearCaption } */
export function compareSheetHtml(d, { gName, yearCaption }) {
  const f = d.farm;
  // 추정 수익성은 인쇄본에서 뺐다(2026-12-10 사용자 요청). 화면에는 그대로 있다.
  const ch = chartsBlock(d.trend);
  const today = new Date().toLocaleDateString("ko-KR");
  // 추가 분석(2026-12): 한 장 요약은 1쪽 맨 위, 등급 분포·개체 편차는 차트 다음 쪽.
  const ins = d.insights;
  // 추가 분석은 최근 3년(추이와 같은 해들) — 전국 값은 그 해들의 평균
  const yrs = ins?.years || [];
  const span = yrs.length > 1 ? `최근 ${yrs.length}년(${yrs[0]}~${yrs.at(-1)})` : yrs.length ? `${yrs[0]}년` : "전체";
  const natLabel = yrs.length > 1 ? `${yrs.length}년 평균` : `${yrs[0] ?? ""}년`;
  const scope = ins ? `${esc(GN[ins.gender] || ins.gender)} · ${span} ${num(ins.n)}두 · 전국은 ${natLabel}` : "";
  const summary = ins?.summary ? `<h2>한눈에 보기 <span class="note">(${esc(gName)} 기준 · ${esc(yearCaption)} · 전국 ${esc(d.national_year)}년 평균)</span></h2>${summaryHtml(ins.summary, { editable: true })}` : "";
  const grades = gradesHtml(ins?.grades, GN[ins?.gender] || "", `전국 ${natLabel}`);
  const spread = spreadHtml(ins?.spread);
  // 3년치라 한 쪽에 다 들어가지 않는다 — 등급 분포와 개체 편차를 각각 새 쪽에서 시작
  const extra = (grades ? `<div class="page2"><h2>등급 분포 <span class="note">(${scope})</span></h2>${grades}</div>` : "")
    + (spread ? `<div class="page2"><h2>개체 편차 — 얼마나 고르게 키웠나 <span class="note">(${scope})</span></h2>${spread}</div>` : "");
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(f.name)} 전국 1:1 비교표</title><style>${CSS}${INSIGHTS_CSS}</style></head><body>
<div class="bar"><button onclick="window.print()">인쇄 (A4)</button><label>글자 크기 <select onchange="document.documentElement.style.setProperty('--fs', this.value)"><option value="12px">작게</option><option value="14px" selected>보통</option><option value="16px">크게</option><option value="18px">아주 크게</option></select></label><span>인쇄 창에서 'PDF로 저장'을 고르면 파일로도 받을 수 있습니다.</span></div>
<div class="sheet">
<h1>출하성적 전국 1:1 비교표</h1>
<div class="meta"><b>${esc(f.name)}</b> (조합원번호 ${esc(f.code || "미등록")}, ${esc(f.region || "지역 미입력")}) · 출력일 ${esc(today)}</div>
<div class="meta">${esc(gName)} 기준 · ${esc(yearCaption)} · 전국 ${esc(d.national_year)}년 평균 · 총 ${num(d.total_count)}두</div>
${summary}
<h2>전국 1:1 비교 <span class="note">(${esc(gName)} 기준 · ${esc(yearCaption)} · 전국 ${esc(d.national_year)}년 평균)</span></h2>${compareTable(d.comparison)}
<h2>최근 ${d.trend.years.length}년 전국 1:1 종합 비교표 (${d.trend.years[0]}~${d.trend.years.at(-1)}년) <span class="note">(${esc(gName)} 기준 · 연도별 각각 계산 · 전국 평균도 해당 연도)</span></h2>${trendTable(d.trend)}
${ch.html ? `<div class="page2"><h2>성적 변화 추이 (농가 vs 전국) <span class="note">(${esc(gName)} 기준)</span></h2>${ch.html}</div>` : ""}
${extra}
<p class="note">대구축협 한우 스마트 컨설팅 · 전국 평균은 축평원/KOSIS 자료 기준</p>
</div>${ch.script}</body></html>`;
}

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
