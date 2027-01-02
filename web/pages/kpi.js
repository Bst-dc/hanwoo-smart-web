// 농가 컨설팅 KPI 보고서 화면 — 투입(활동) · 출하성적(전국비교) · 전/후 개선효과 · 농가 수익성 + A4 PDF 인쇄.
import { api, card, esc, num, table } from "../api.js?v=db1da54517";
import { destroyCharts, fmt1, keep, lineChart } from "../charts.js?v=db1da54517";
import { openKpiReportPrint } from "../print_kpi.js?v=db1da54517";

const MEMBERS = ["전체", "조합원", "비조합원"];
const GENDERS = ["거세", "암"];
const genderName = (g) => (g === "암" ? "암소" : "거세우");

let member = "전체";
let year = "전체";
let gender = "거세";

const won = (v) => (v === null || v === undefined ? "-" : `${Math.round(Number(v)).toLocaleString("ko-KR")}원`);
const signed = (v, unit = "", digits = 1) => {
  if (v === null || v === undefined) return "-";
  const n = Number(v);
  const sign = n > 0 ? "+" : n < 0 ? "-" : "";
  const body = digits === 0 ? Math.round(Math.abs(n)).toLocaleString("ko-KR") : Math.abs(n).toFixed(digits);
  return `${sign}${body}${unit}`;
};
const diffTone = (v, better = "up") => {
  if (v === null || v === undefined || Math.abs(Number(v)) < 0.05) return "text-muted";
  const good = better === "up" ? Number(v) > 0 : Number(v) < 0;
  return good ? "text-pos font-semibold" : "text-neg font-semibold";
};

function kpiTile(label, value, sub = "", subTone = "") {
  return `<div class="bg-white px-4 py-3">
    <div class="text-xs text-muted">${esc(label)}</div>
    <div class="kpi-value text-[24px] leading-tight font-semibold mt-1">${esc(value)}</div>
    ${sub ? `<div class="text-xs mt-1 ${subTone || "text-muted"}">${sub}</div>` : ""}</div>`;
}

const kpiRow = (cols, cells) =>
  `<div class="kpi-tiles grid ${cols} gap-px bg-line rounded-xl border border-line overflow-hidden">${cells}</div>`;

function seg(id, label, items, current, fmt = (x) => x) {
  return `<div id="${id}" class="seg-pill inline-flex rounded-lg border border-line bg-white p-0.5 text-sm" role="group" aria-label="${esc(label)}">${
    items.map((v) => `<button type="button" data-val="${esc(v)}" aria-pressed="${v === current}"
      class="px-3 py-1.5 rounded-md min-h-[34px] ${v === current ? "bg-brand text-white font-semibold" : "text-muted hover:text-ink"}">${esc(fmt(v))}</button>`).join("")
  }</div>`;
}

function perfTableHtml(p) {
  const columns = ["평가 지표", "관리 농가 평균", "전국 평균 (연도 가중)", "전국 대비 격차"];
  const rows = p.metrics.map((m) => [
    m.label,
    m.farm === null ? "-" : `${fmt1(m.farm)}${m.unit}`,
    m.national === null ? "-" : `${fmt1(m.national)}${m.unit}`,
    m.diff === null ? "-" : `<span class="${diffTone(m.diff, m.better)}">${esc(signed(m.diff, m.unit === "%" ? "%p" : m.unit))}</span>`,
  ]);
  return table({ columns, rows }, {
    align: { "평가 지표": "left", "관리 농가 평균": "right", "전국 평균 (연도 가중)": "right", "전국 대비 격차": "right" },
    raw: new Set(["전국 대비 격차"]),
  });
}

// 컨설팅 전·후 효과(2027-01 토론 결정): 첫 방문 12개월 뒤 출하부터, 전국 흐름(같은 해 전국값·같은 달 시세)을 뺀 변화만.
// 농가 5곳·후 30두(농가마다 전·후 각 5두)를 채우기 전에는 숫자 대신 '판단할 출하 아직 없음'.
export function effectWaitText(ba, gender) {
  const st = ba.status || {}, r = ba.rule || {};
  return {
    title: "판단할 출하 아직 없음",
    rule: `컨설팅 효과는 첫 방문 ${r.lag_months}개월 뒤에 나간 소부터 셉니다. 그 전에 나간 소는 컨설팅 전에 키운 소입니다. 농가마다 전·후 각 ${r.min_farm_heads}두 이상인 농가가 ${r.min_farms}곳, 후 출하가 ${r.min_after_heads}두 모이면 전국 흐름을 뺀 변화를 보여 줍니다.`,
    now: `지금(${genderName(gender)}): 방문 농가 ${num(st.visited_farms)}곳 · ${r.lag_months}개월이 지난 출하가 있는 농가 ${num(st.farms_with_after)}곳 ${num(st.after_heads)}두 · 조건을 채운 농가 ${num(st.eligible_farms)}곳 · 그중 단가 기록 ${num(st.priced_after_heads)}두 · 아직 ${r.lag_months}개월이 안 된 출하 ${num(st.waiting_heads)}두`,
  };
}

function effectTableHtml(ba) {
  const columns = ["지표", "관리 농가 전→후 변화", "같은 기간 전국 변화", "전국 흐름을 뺀 변화"];
  const rows = ba.metrics.map((m) => [
    m.label,
    esc(signed(m.raw, m.unit)),
    esc(signed(m.national, m.unit)),
    `<b class="${diffTone(m.adjusted, m.better)}">${esc(signed(m.adjusted, m.unit))}</b>`,
  ]);
  return table({ columns, rows }, {
    align: { "지표": "left", [columns[1]]: "right", [columns[2]]: "right", [columns[3]]: "right" },
    raw: new Set([columns[3]]),
  });
}

function topFarmsTableHtml(top) {
  const columns = ["순위", "농가명", "지역", "최초 방문일", "전/후 두수", "1+ 이상 (전→후)", "전국 흐름을 뺀 1+ 변화", "단가 농가 몫"];
  const rows = top.map((f, i) => [
    `${i + 1}`,
    `<button type="button" class="kpi-pick text-brand underline font-semibold" data-id="${f.farm_id}">${esc(f.farm_name)}</button>`,
    f.region || "-",
    f.first_visit_date,
    `${num(f.before_heads)} / ${num(f.after_heads)}`,
    `${fmt1(f.before_q1plus)}% → <b>${fmt1(f.after_q1plus)}%</b>`,
    `<span class="${diffTone(f.adj_q1plus, "up")}">${esc(signed(f.adj_q1plus, "%p"))}</span>`,
    f.price_farm === undefined ? "-" : `<span class="${diffTone(f.price_farm, "up")}">${esc(signed(f.price_farm, "원/kg", 0))}</span>`,
  ]);
  return table({ columns, rows }, {
    align: { "순위": "center", "농가명": "left", "지역": "center", "최초 방문일": "center", "전/후 두수": "center", "1+ 이상 (전→후)": "right", "전국 흐름을 뺀 1+ 변화": "right", "단가 농가 몫": "right" },
    raw: new Set(["농가명", "1+ 이상 (전→후)", "전국 흐름을 뺀 1+ 변화", "단가 농가 몫"]),
  });
}

function gainTile(ec) {
  if (!ec.money_ready) {
    return kpiTile("추정 농가 소득 효과 (시세 변동 제외)", "-", `판단할 출하 아직 없음 · 조건을 채운 단가 기록 ${num(ec.priced_farms)}곳 ${num(ec.priced_after_heads)}두`);
  }
  const sub = `시세 변동 ${esc(signed(ec.gain_market, "원", 0))} · 농가 몫 ${esc(signed(ec.estimated_total_gain, "원", 0))} (kg당 ${esc(signed(ec.per_kg_farm, "원", 0))})`
    + (ec.uncertain ? "<br>두수가 적어 아직 우연과 구별되지 않습니다" : "");
  return kpiTile("추정 농가 소득 효과 (시세 변동 제외)", signed(ec.estimated_total_gain, "원", 0), sub, diffTone(ec.estimated_total_gain, "up"));
}

export async function renderKpi(el, ctx) {
  const { isCurrent = () => true, onPickFarm } = ctx;
  el.innerHTML = '<p class="text-muted text-sm py-8 text-center">컨설팅 KPI 보고서를 집계하는 중…</p>';

  const load = () => api(`/api/kpi?${new URLSearchParams({ member, year, gender })}`);
  let d = await load();
  if (!isCurrent()) return;
  // 성별·구분을 바꾼 뒤 고른 연도나 구분이 새 목록에 없으면 값을 보정하고 다시 조회한다(안 그러면 드롭다운과 화면 내용이 어긋난다)
  const fixedMember = d.member_options && !d.member_options.includes(member) ? "전체" : member;
  const fixedYear = ["전체", ...d.available_years.map(String)].includes(year) ? year : "전체";
  if (fixedMember !== member || fixedYear !== year) {
    member = fixedMember; year = fixedYear;
    d = await load();
    if (!isCurrent()) return;
  }

  const { activity: a, performance: p, before_after: ba, economics: ec } = d;
  const q1plus = p.metrics.find((m) => m.key === "q1plus");
  const q1pp = p.metrics.find((m) => m.key === "q1pp");
  const weight = p.metrics.find((m) => m.key === "carcass_weight");
  const age = p.metrics.find((m) => m.key === "month_age");

  const yearOptions = ["전체", ...d.available_years.map(String)];

  el.innerHTML = `<div class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-2">
        ${seg("kpi-member", "농가 구분", d.member_options || MEMBERS, member)}
        ${seg("kpi-gender", "성별", GENDERS, gender, genderName)}
        <select id="kpi-year" aria-label="기준 연도" class="rounded-lg border border-line bg-white px-3 py-1.5 text-sm min-h-[38px]">
          ${yearOptions.map((y) => `<option value="${esc(y)}" ${y === year ? "selected" : ""}>${y === "전체" ? "전체 기간" : `${y}년`}</option>`).join("")}
        </select>
      </div>
      <button type="button" id="kpi-print-btn" class="rounded-lg bg-brand text-white px-4 py-2 min-h-[40px] text-sm font-semibold">A4 보고서 인쇄 / PDF</button>
    </div>

    <p class="text-xs text-muted">연도 선택은 <b>출하 성적</b>, <b>컨설팅 방문 건수</b>, <b>AI 리포트 수</b>에 적용됩니다. 지속관리율, 전·후 개선 효과, 수익성의 전·후 비교는 항상 전체 기간입니다.</p>

    ${card(`
      <h2 class="text-base font-semibold mb-3">컨설팅 활동 현황 (투입 KPI)</h2>
      ${kpiRow("grid-cols-2 lg:grid-cols-4",
        kpiTile("관리 농가 수", `${num(a.total_farms)}호`, `총 사육규모 ${num(a.total_heads_raised)}두`) +
        kpiTile("컨설팅 방문 건수", `${num(a.total_visits)}회`, `누적 ${num(a.all_visits)}회 · 농가당 평균 ${fmt1(a.avg_visits_per_farm)}회`) +
        kpiTile("2회 이상 지속관리율", a.repeat_rate === null ? "-" : `${fmt1(a.repeat_rate)}%`, `${num(a.repeat_farms)} / ${num(a.visited_farms)}호 재방문`) +
        kpiTile("현장조사 · AI 리포트", `${num(a.survey_farms)}호 / ${num(a.report_count)}건`, `현장조사 완료율 ${a.survey_rate === null ? "-" : `${fmt1(a.survey_rate)}%`}`)
      )}
    `)}

    ${card(`
      <h2 class="text-base font-semibold mb-3">출하 성적 & 전국 평균 비교 (품질·생산성 KPI · ${esc(genderName(gender))} ${num(p.heads)}두)</h2>
      ${kpiRow("grid-cols-2 lg:grid-cols-4",
        kpiTile("1+ 이상 출현율", q1plus?.farm === null ? "-" : `${fmt1(q1plus.farm)}%`, `전국 대비 ${signed(q1plus?.diff, "%p")}`, diffTone(q1plus?.diff, "up")) +
        kpiTile("1++ 출현율", q1pp?.farm === null ? "-" : `${fmt1(q1pp.farm)}%`, `전국 대비 ${signed(q1pp?.diff, "%p")}`, diffTone(q1pp?.diff, "up")) +
        kpiTile("평균 도체중", weight?.farm === null ? "-" : `${fmt1(weight.farm)}kg`, `전국 대비 ${signed(weight?.diff, "kg")}`, diffTone(weight?.diff, "up")) +
        kpiTile("평균 출하월령", age?.farm === null ? "-" : `${fmt1(age.farm)}개월`, `전국 대비 ${signed(age?.diff, "개월")}`, diffTone(age?.diff, "down"))
      )}
      <div class="mt-4">${perfTableHtml(p)}</div>
      ${p.yearly.length >= 2 ? `
        <div class="mt-5">
          <div class="text-sm font-semibold mb-2">연도별 1+ 이상 출현율 추이 (관리 농가 vs 전국 평균)</div>
          <div class="h-60"><canvas id="kpi-trend-chart"></canvas></div>
        </div>` : ""}
    `)}

    ${card(`
      <h2 class="text-base font-semibold mb-1">컨설팅 전·후 개선 효과 (성과 KPI)</h2>
      <p class="text-xs text-muted mb-3">농가마다 <b>첫 방문 직전 12개월</b> 출하와 <b>첫 방문 12개월 뒤</b> 출하를 견주고, 같은 기간 전국의 변화(시세·전국 성적 흐름)를 뺐습니다. 농가별 변화를 후 두수로 가중해 합쳤습니다.</p>
      ${ba.ready ? `
        ${kpiRow("grid-cols-2 lg:grid-cols-4",
          kpiTile("개선 농가", ba.improved_rate === null ? "-" : `${fmt1(ba.improved_rate)}%`, `${num(ba.improved_farms)} / ${num(ba.comparable_farms)}호 (전국 흐름을 뺀 1+ 기준)`) +
          ba.metrics.map((m) => kpiTile(`${m.label} 변화`, signed(m.adjusted, m.unit), `농가 ${esc(signed(m.raw, m.unit))} − 전국 ${esc(signed(m.national, m.unit))}`, diffTone(m.adjusted, m.better))).join("")
        )}
        <div class="mt-4">${effectTableHtml(ba)}</div>
        ${ba.top_farms.length ? `
          <div class="mt-5">
            <div class="text-sm font-semibold mb-2">개선 농가 TOP ${ba.top_farms.length} (농가명 클릭 시 상세 이동)</div>
            ${topFarmsTableHtml(ba.top_farms)}
          </div>` : ""}
      ` : (() => { const w = effectWaitText(ba, gender); return `<div class="rounded-lg border border-line bg-panel px-4 py-3">
          <div class="text-sm font-semibold">${esc(w.title)}</div>
          <p class="text-xs text-muted mt-1">${esc(w.rule)}</p>
          <p class="text-xs mt-2">${esc(w.now)}</p></div>`; })()}
    `)}

    ${card(`
      <h2 class="text-base font-semibold mb-3">농가 수익성 · 경제적 파급효과 (수익성 KPI)</h2>
      <p class="text-xs text-muted mb-3">평균 단가·수취액은 기록된 ${num(ec.priced_heads)}두 기준입니다(${num(ec.min_priced_heads)}두 미만이면 "-"). 소득 효과는 위 전·후 비교와 같은 조건을 채운 농가의 단가 기록만 씁니다: 받은 단가의 전·후 변화를 같은 달 전국 시세 변화와 농가 몫으로 나누고, 농가 몫 × 후 두수 × 후 평균 도체중을 더했습니다.</p>
      ${kpiRow("grid-cols-1 md:grid-cols-3",
        kpiTile("평균 경락단가", ec.avg_price_per_kg ? `${num(ec.avg_price_per_kg)}원/kg` : "-", `${num(ec.priced_heads)}두 기준`) +
        kpiTile("두당 평균 수취액", won(ec.avg_total_price), `${num(ec.priced_heads)}두 기준`) +
        gainTile(ec)
      )}
    `)}
  </div>`;

  // 연도별 1+ 이상 출현율 차트
  const canvas = el.querySelector("#kpi-trend-chart");
  if (canvas && p.yearly.length >= 2) {
    destroyCharts();
    keep("kpiTrend", lineChart(canvas, {
      labels: p.yearly.map((r) => `${r.year}년`),
      farm: p.yearly.map((r) => r.q1plus),
      national: p.yearly.map((r) => r.nat_q1plus),
      yTitle: "1+ 이상 출현율 (%)",
      metric: "q1plus",
      farmLabel: member === "전체" ? "관리 농가" : `${member} 농가`,
    }));
  }

  // 필터 이벤트
  el.querySelectorAll("#kpi-member button").forEach((b) =>
    b.addEventListener("click", () => { member = b.dataset.val; renderKpi(el, ctx); }));
  el.querySelectorAll("#kpi-gender button").forEach((b) =>
    b.addEventListener("click", () => { gender = b.dataset.val; renderKpi(el, ctx); }));
  el.querySelector("#kpi-year")?.addEventListener("change", (e) => {
    year = e.target.value;
    renderKpi(el, ctx);
  });
  el.querySelector("#kpi-print-btn")?.addEventListener("click", () => openKpiReportPrint(d));
  el.querySelectorAll(".kpi-pick").forEach((b) =>
    b.addEventListener("click", () => {
      if (onPickFarm) {
        location.hash = "#/shipment";
        onPickFarm(b.dataset.id);
      }
    }));
}
