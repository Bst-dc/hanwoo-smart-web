// 농가 컨설팅 KPI 보고서 A4 인쇄 · HTML 내려받기.
// 이미 불러온 /api/kpi 응답(d)으로 A4 2쪽 분량의 독립 HTML 보고서를 만들어 새 탭에서 연다.
import { esc, num } from "./api.js?v=975dd79305";

const fmt1 = (v) => (v === null || v === undefined ? "-" : Number(v).toFixed(1));
const won = (v) => (v === null || v === undefined ? "-" : `${Math.round(Number(v)).toLocaleString("ko-KR")}원`);
const signed = (v, unit = "", digits = 1) => {
  if (v === null || v === undefined) return "-";
  const n = Number(v);
  const sign = n > 0 ? "+" : n < 0 ? "-" : "";
  const body = digits === 0 ? Math.round(Math.abs(n)).toLocaleString("ko-KR") : Math.abs(n).toFixed(digits);
  return `${sign}${body}${unit}`;
};
const toneCls = (v, better = "up") => {
  if (v === null || v === undefined || Math.abs(Number(v)) < 0.05) return "mid";
  const good = better === "up" ? Number(v) > 0 : Number(v) < 0;
  return good ? "good" : "fix";
};

const CSS = `
@page { size: A4; margin: 12mm 14mm; @bottom-center { content: counter(page) " / " counter(pages); font-size: 9pt; color: #555; } }
* { box-sizing: border-box; }
body { font-family: "Pretendard Variable", Pretendard, "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; color: #161A19; margin: 0; font-size: var(--fs, 13.5px); line-height: 1.5; background: #fff; }
.bar { padding: 10px 16px; background: #f3f4f6; border-bottom: 1px solid #d1d5db; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 14px; }
.bar button { padding: 8px 14px; font-size: 13.5px; font-weight: 700; border: 0; border-radius: 8px; background: #1E2423; color: #fff; cursor: pointer; }
.bar button.sub { background: #fff; color: #161A19; border: 1px solid #cbd5e1; }
.bar select { font-size: 13.5px; padding: 6px 8px; border-radius: 6px; border: 1px solid #cbd5e1; }
.sheet { max-width: 184mm; margin: 0 auto; padding: 14px 10px 24px; }
.doc-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 12px; border-bottom: 2.5px solid #161A19; padding-bottom: 8px; margin-bottom: 12px; }
.doc-head .org { font-size: 11.5px; font-weight: 600; color: #59605F; letter-spacing: .02em; }
.doc-head h1 { font-size: calc(var(--fs, 13.5px) * 1.65); margin: 2px 0 0; font-weight: 700; letter-spacing: -.02em; }
.doc-head .meta { text-align: right; font-size: 12px; color: #4B5563; line-height: 1.5; }
.doc-head .meta b { color: #161A19; }
.kpi-strip { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 14px; }
.kpi-box { border: 1.5px solid #D1D5DB; border-radius: 8px; padding: 9px 11px; background: #FAFBFD; }
.kpi-box .k { font-size: 11px; color: #59605F; font-weight: 600; }
.kpi-box .v { font-size: calc(var(--fs, 13.5px) * 1.45); font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }
.kpi-box .s { font-size: 11px; color: #4B5563; margin-top: 2px; }
h2 { font-size: calc(var(--fs, 13.5px) + 1.5px); font-weight: 700; margin: 14px 0 6px; padding-bottom: 4px; border-bottom: 1.5px solid #161A19; display: flex; justify-content: space-between; align-items: baseline; break-after: avoid; page-break-after: avoid; }
h2 small { font-size: 11.5px; font-weight: 500; color: #59605F; }
table { width: 100%; border-collapse: collapse; margin-bottom: 10px; font-variant-numeric: tabular-nums; font-size: calc(var(--fs, 13.5px) - 0.5px); }
th, td { border: 1px solid #CBD5E1; padding: 5px 8px; text-align: center; }
th { background: #EEF2F7 !important; color: #1E2423; font-weight: 700; word-break: keep-all; }
td.l, th.l { text-align: left; }
td.r { text-align: right; }
td.b { font-weight: 700; }
.good { color: #0B5F58; font-weight: 700; }
.fix { color: #B4321F; font-weight: 700; }
.mid { color: #4B5563; }
.econ-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 10px; }
.econ-card { border: 1.5px solid #CBD5E1; border-radius: 8px; padding: 9px 11px; }
.econ-card.hi { background: #F1F8F4 !important; border-color: #1F6B5E; }
.econ-card .k { font-size: 11px; color: #4B5563; font-weight: 600; }
.econ-card .v { font-size: calc(var(--fs, 13.5px) * 1.35); font-weight: 700; margin-top: 2px; }
.econ-card .s { font-size: 11px; color: #4B5563; margin-top: 2px; }
.page2 { break-before: page; page-break-before: always; }
.empty { color: #59605F; font-size: 12.5px; padding: 10px; border: 1px dashed #CBD5E1; border-radius: 6px; text-align: center; margin-bottom: 10px; }
.doc-foot { margin-top: 12px; border-top: 1px solid #94A3B8; padding-top: 6px; font-size: 11px; color: #59605F; display: flex; justify-content: space-between; gap: 12px; }
tr { break-inside: avoid; }
thead { display: table-header-group; }
@media print {
  .bar { display: none; }
  .sheet { padding: 0; max-width: none; }
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
`;

const genderName = (g) => (g === "암" ? "암소" : "거세우");

export function buildKpiReportHtml(d) {
  const { filters, activity: a, performance: p, before_after: ba, economics: ec } = d;
  const q1plus = p.metrics.find((m) => m.key === "q1plus");
  const periodLabel = filters.year === "전체" ? "전체 기간" : `${filters.year}년`;
  const condText = `${filters.member} · ${periodLabel} · ${genderName(filters.gender)}`;

  const perfRows = p.metrics.map((m) => {
    const cls = toneCls(m.diff, m.better);
    return `<tr>
      <th class="l" scope="row">${esc(m.label)}</th>
      <td class="r b">${m.farm === null ? "-" : `${fmt1(m.farm)}${esc(m.unit)}`}</td>
      <td class="r">${m.national === null ? "-" : `${fmt1(m.national)}${esc(m.unit)}`}</td>
      <td class="r ${cls}">${m.diff === null ? "-" : signed(m.diff, m.unit === "%" ? "%p" : m.unit)}</td>
    </tr>`;
  }).join("");

  const baRows = ba.comparable_farms > 0 ? [
    ["1+ 이상 출현율", ba.before.q1plus, ba.after.q1plus, ba.delta.q1plus, "%", "%p", "up", 1],
    ["1++ 출현율", ba.before.q1pp, ba.after.q1pp, ba.delta.q1pp, "%", "%p", "up", 1],
    ["평균 도체중", ba.before.carcass_weight, ba.after.carcass_weight, ba.delta.carcass_weight, "kg", "kg", "up", 1],
    ["근내지방도 (BMS)", ba.before.bms, ba.after.bms, ba.delta.bms, "점", "점", "up", 1],
    ["평균 출하월령", ba.before.month_age, ba.after.month_age, ba.delta.month_age, "개월", "개월", "down", 1],
    ["평균 경락단가", ba.before.price_per_kg, ba.after.price_per_kg, ba.delta.price_per_kg, "원/kg", "원", "up", 0],
    ["두당 평균 수취액", ba.before.total_price, ba.after.total_price, ba.delta.total_price, "원", "원", "up", 0],
  ].map(([label, bef, aft, dlt, u, du, better, dg]) => {
    const fVal = (v) => (v === null || v === undefined ? "-" : dg === 0 ? `${Math.round(v).toLocaleString("ko-KR")}${u}` : `${fmt1(v)}${u}`);
    return `<tr>
      <th class="l" scope="row">${esc(label)}</th>
      <td class="r">${fVal(bef)}</td>
      <td class="r b">${fVal(aft)}</td>
      <td class="r ${toneCls(dlt, better)}">${signed(dlt, du, dg)}</td>
    </tr>`;
  }).join("") : "";

  const topRows = ba.top_farms.map((f, i) => `<tr>
    <td>${i + 1}</td>
    <td class="l b">${esc(f.farm_name)}</td>
    <td>${esc(f.region || "-")}</td>
    <td>${esc(f.first_visit_date)}</td>
    <td>${num(f.before_heads)} / ${num(f.after_heads)}</td>
    <td class="r">${fmt1(f.before_q1plus)}% → <b>${fmt1(f.after_q1plus)}%</b> <span class="${toneCls(f.delta_q1plus, "up")}">(${signed(f.delta_q1plus, "%p")})</span></td>
    <td class="r">${fmt1(f.before_weight)} → <b>${fmt1(f.after_weight)}kg</b></td>
    <td class="r">${f.delta_total === null ? "-" : `<span class="${toneCls(f.delta_total, "up")}">${signed(f.delta_total, "원", 0)}</span>`}</td>
  </tr>`).join("");

  const body = `
<div class="bar">
  <button type="button" onclick="window.print()">인쇄 / PDF 저장</button>
  <button type="button" class="sub" id="dl-btn">HTML 내려받기</button>
  <label style="margin-left:auto">글자 크기
    <select onchange="document.body.style.setProperty('--fs', this.value)">
      <option value="12.5px">작게</option>
      <option value="13.5px" selected>보통 (추천)</option>
      <option value="15px">크게</option>
    </select>
  </label>
</div>
<div class="sheet">
  <div class="doc-head">
    <div>
      <div class="org">대구축협 지도컨설팅 · 한우 스마트 컨설팅</div>
      <h1>농가 컨설팅 KPI 성과 보고서</h1>
    </div>
    <div class="meta">
      <div>조회 조건: <b>${esc(condText)}</b></div>
      <div>작성일: <b>${esc(d.generated_at)}</b></div>
    </div>
  </div>

  <div class="kpi-strip">
    <div class="kpi-box">
      <div class="k">관리 농가 / 방문</div>
      <div class="v">${num(a.total_farms)}호</div>
      <div class="s">기간 방문 ${num(a.total_visits)}회 · 지속관리 ${a.repeat_rate === null ? "-" : `${fmt1(a.repeat_rate)}%`}</div>
    </div>
    <div class="kpi-box">
      <div class="k">1+ 이상 출현율 (${esc(genderName(filters.gender))})</div>
      <div class="v">${q1plus?.farm === null || q1plus?.farm === undefined ? "-" : `${fmt1(q1plus.farm)}%`}</div>
      <div class="s ${toneCls(q1plus?.diff, "up")}">전국 대비 ${q1plus?.diff === null || q1plus?.diff === undefined ? "-" : signed(q1plus.diff, "%p")} (${num(p.heads)}두)</div>
    </div>
    <div class="kpi-box">
      <div class="k">컨설팅 전·후 개선 농가</div>
      <div class="v">${ba.improved_rate === null ? "-" : `${fmt1(ba.improved_rate)}%`}</div>
      <div class="s">${num(ba.improved_farms)} / ${num(ba.comparable_farms)}호 (1+이상 ${signed(ba.delta.q1plus, "%p")})</div>
    </div>
    <div class="kpi-box">
      <div class="k">두당 평균 수취액</div>
      <div class="v">${won(ec.avg_total_price)}</div>
      <div class="s">경락단가 ${ec.avg_price_per_kg ? `${num(ec.avg_price_per_kg)}원/kg` : "-"}</div>
    </div>
  </div>

  <h2>1. 컨설팅 활동 현황 (투입 KPI) <small>누적 사육규모 ${num(a.total_heads_raised)}두</small></h2>
  <table>
    <thead><tr><th>관리 농가 수</th><th>1회 이상 방문</th><th>2회 이상 지속관리</th><th>지속관리율</th><th>방문 건수(기간/누적)</th><th>현장조사 완료</th><th>AI 리포트</th></tr></thead>
    <tbody><tr>
      <td class="b">${num(a.total_farms)}호</td>
      <td>${num(a.visited_farms)}호</td>
      <td>${num(a.repeat_farms)}호</td>
      <td class="b">${a.repeat_rate === null ? "-" : `${fmt1(a.repeat_rate)}%`}</td>
      <td>${num(a.total_visits)} / ${num(a.all_visits)}회</td>
      <td>${num(a.survey_farms)}호 (${a.survey_rate === null ? "-" : `${fmt1(a.survey_rate)}%`})</td>
      <td>${num(a.report_count)}건 (${num(a.report_farms)}호)</td>
    </tr></tbody>
  </table>

  <h2>2. 출하 성적 및 전국 평균 비교 (품질·생산성 KPI) <small>${esc(genderName(filters.gender))} · ${num(p.farms)}호 · ${num(p.heads)}두 기준</small></h2>
  <table>
    <colgroup><col style="width:34%"><col style="width:22%"><col style="width:22%"><col style="width:22%"></colgroup>
    <thead><tr><th class="l">평가 지표</th><th>관리 농가 평균</th><th>전국 평균(연도 가중)</th><th>전국 대비 격차</th></tr></thead>
    <tbody>${perfRows}</tbody>
  </table>

  <div class="page2">
    <h2>3. 컨설팅 전·후 개선 효과 (성과 KPI) <small>최초 방문일 기준 전·후 출하 비교 가능 ${num(ba.comparable_farms)}호 (전 ${num(ba.before.heads)}두 → 후 ${num(ba.after.heads)}두)</small></h2>
    ${ba.small_sample && ba.comparable_farms > 0 ? `<div class="empty">참고용: 비교 가능 ${num(ba.comparable_farms)}호·컨설팅 후 ${num(ba.after.heads)}두로 표본이 적고, 방문 뒤 출하된 소는 대부분 컨설팅 전에 키운 소입니다.</div>` : ""}
    ${ba.comparable_farms > 0 ? `
    <table>
      <colgroup><col style="width:34%"><col style="width:22%"><col style="width:22%"><col style="width:22%"></colgroup>
      <thead><tr><th class="l">핵심 지표</th><th>컨설팅 전</th><th>컨설팅 후</th><th>전·후 변화</th></tr></thead>
      <tbody>${baRows}</tbody>
    </table>` : `<div class="empty">최초 방문일 기준 전·후 출하성적이 모두 등록된 비교 대상 농가가 아직 없습니다.</div>`}

    <h2>4. 농가 수익성 · 경제적 파급효과 <small>단가·수취액 기록 ${num(ec.priced_heads)}두 기준 (${num(ec.min_priced_heads)}두 미만이면 평균 생략)</small></h2>
    <div class="econ-grid">
      <div class="econ-card">
        <div class="k">평균 경락단가 (${esc(periodLabel)})</div>
        <div class="v">${ec.avg_price_per_kg ? `${num(ec.avg_price_per_kg)}원/kg` : "-"}</div>
        <div class="s">전·후 변화: ${signed(ec.delta_price_per_kg, "원/kg", 0)}</div>
      </div>
      <div class="econ-card">
        <div class="k">두당 평균 수취액 (${esc(periodLabel)})</div>
        <div class="v">${won(ec.avg_total_price)}</div>
        <div class="s">전·후 변화: ${signed(ec.delta_total_price_per_head, "원/두", 0)}</div>
      </div>
      <div class="econ-card hi">
        <div class="k">추정 총 농가 소득 증대 효과</div>
        <div class="v ${toneCls(ec.estimated_total_gain, "up")}">${ec.estimated_total_gain === null ? "-" : signed(ec.estimated_total_gain, "원", 0)}</div>
        <div class="s">두당 증가액 × 컨설팅 후 ${num(ec.after_priced_heads)}두</div>
      </div>
    </div>

    <h2>5. 우수 개선 농가 사례 TOP 5 <small>1+ 이상 출현율 개선 폭 순</small></h2>
    ${ba.top_farms.length ? `
    <table>
      <thead><tr><th>순위</th><th class="l">농가명</th><th>지역</th><th>최초 방문일</th><th>두수(전/후)</th><th>1+ 이상 출현율 (전→후)</th><th>도체중 (전→후)</th><th>두당 수취액 변화</th></tr></thead>
      <tbody>${topRows}</tbody>
    </table>` : `<div class="empty">우수 개선 농가 사례를 집계할 전·후 비교 데이터가 아직 없습니다.</div>`}

    <div class="doc-foot">
      <span>※ 전국 평균은 농가 출하 연도 비중에 맞춘 가중평균(축평원 KOSIS·통계연보 기준)입니다.</span>
      <span>한우 스마트 컨설팅 (consulting.bst84.win)</span>
    </div>
  </div>
</div>
<script>
document.getElementById("dl-btn").addEventListener("click", function () {
  var blob = new Blob([document.documentElement.outerHTML], { type: "text/html;charset=utf-8" });
  var a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "한우_컨설팅_KPI_보고서_${esc(d.generated_at)}.html";
  a.click();
});
</script>`;

  return `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>농가 컨설팅 KPI 보고서 (${esc(d.generated_at)})</title><style>${CSS}</style></head><body>${body}</body></html>`;
}

export function openKpiReportPrint(d) {
  const html = buildKpiReportHtml(d);
  const w = window.open("", "_blank");
  if (!w) {
    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `한우_컨설팅_KPI_보고서_${d.generated_at}.html`;
    a.click();
    return false;
  }
  w.document.open();
  w.document.write(html);
  w.document.close();
  return true;
}
