// 1단계 · 출하성적 비교분석 — 성적 입력(축평원 조회·엑셀), 전국 평균과 1:1 비교, 최근 3년 추이, 수익성 추정, 개체별 성적표.
// 숫자·진단 문구는 서버(/api/farms/{id}/shipments)가 기존 앱과 같은 규칙으로 만들어 준다. 여기서는 그리기만 한다.
import { api, card, esc, num, table } from "../api.js?v=db1da54517";
import { keep, lineChart } from "../charts.js?v=db1da54517";
import { renderInput } from "./shipment_input.js?v=db1da54517";
import { basisNoteText, compareSheetHtml, downloadCompareSheet, openCompareSheet } from "../print_compare.js?v=db1da54517";
import { INSIGHTS_CSS, gradesHtml, spreadHtml, summaryHtml, yieldCauseHtml } from "../insights_view.js?v=db1da54517";
const GOOD = new Set(["좋음"]);
const NEUTRAL = new Set(["-", "보통", "평균 수준", "두수 적음", "참고"]);      // 좋고 나쁨을 말하지 않는 판정
const GENDER_NAME = { 거세: "거세우", 암: "암소" };
const RECORD_PAGE = 50;

// 농가가 바뀌면 연도 선택은 처음(전체 누적)으로 돌린다. 성별은 그대로 둔다. inputOpen: 성적 입력 칸을 펼쳐 두었는지 (null 이면 아직 안 정함)
const filters = { farmId: null, year: "", gender: "", inputOpen: null };

function badge(text) {
  const tone = NEUTRAL.has(text) ? "bg-panel text-muted" : GOOD.has(text) ? "bg-brand-tint text-pos" : "bg-[#FBEDE8] text-neg";
  return `<span class="shrink-0 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ${tone}">${esc(text)}</span>`;
}

// 전국 1:1 비교: 넓은 화면이라 항목마다 한 줄 — 평가항목 · 농가 · 전국 · 격차 · 진단
function comparisonTable(rows) {
  const th = (t, cls = "text-right") => `<th class="py-2 px-2 ${cls} font-medium whitespace-nowrap">${t}</th>`;
  return `<div class="table-wrap sticky-first"><table class="w-full text-sm">
    <thead><tr class="text-xs text-muted border-b border-brand-line">${th("평가항목", "text-left")}${th("농가")}${th("전국")}${th("격차")}${th("진단")}</tr></thead>
    <tbody>${rows.map((r) => `<tr class="border-b border-line last:border-0">
      <td class="py-2.5 px-2 font-semibold whitespace-nowrap">${esc(r.item)}</td>
      <td class="py-2.5 px-2 text-right kpi-value font-semibold whitespace-nowrap">${esc(r.farm)}</td>
      <td class="py-2.5 px-2 text-right kpi-value text-muted whitespace-nowrap">${esc(r.national)}</td>
      <td class="py-2.5 px-2 text-right kpi-value font-semibold whitespace-nowrap ${NEUTRAL.has(r.diagnosis) || GOOD.has(r.diagnosis) ? "text-ink" : "text-neg"}">${esc(r.diff)}</td>
      <td class="py-2.5 px-2 text-right">${badge(r.diagnosis)}</td></tr>`).join("")}</tbody></table></div>
    <p class="text-xs text-muted mt-2">'평균 수준'은 차이가 작아 우연일 수 있는 경우입니다. 출하 두수가 적을수록 '평균 수준'의 폭이 넓어집니다. 5두 미만이면 판정하지 않습니다.</p>`;
}

// 전국보다 못한 항목과 함께 볼 마지막 현장조사 기록. 원인을 단정하지 않는다.
function surveyLinkCard(l) {
  if (!l) return "";
  const title = '<h3 class="font-bold">함께 볼 현장조사 기록</h3>';
  if (!l.visit) return card(`${title}<p class="text-sm text-muted mt-1">현장조사 기록이 없습니다. 조사를 입력하면 전국보다 낮은 항목 옆에 관련 기록을 보여 줍니다.</p>`);
  const missing = [...new Set(l.items.flatMap((i) => i.missing))];
  return card(`${title}<p class="text-xs text-muted mb-2">${num(l.visit.number)}차 방문(${esc(l.visit.date)}). 관련 있을 수 있는 기록을 모은 것이며, 원인으로 확인된 것은 아닙니다.</p>
    ${l.items.filter((i) => i.known.length).map((i) => `<div class="border-t border-line py-2">
      <div class="text-sm font-semibold">${esc(i.item)} <span class="text-neg text-xs">${esc(i.diagnosis)}</span></div>
      <dl class="flex flex-wrap gap-x-4 gap-y-1 text-sm mt-1">${i.known.map((k) => `<div><dt class="inline text-muted">${esc(k.label)}</dt> <dd class="inline font-semibold">${esc(k.value)}</dd></div>`).join("")}</dl></div>`).join("")}
    ${missing.length ? `<p class="text-sm border-t border-line pt-2"><b>다음 방문 때 확인할 것</b> <span class="text-muted">${esc(missing.join(", "))}</span></p>` : ""}`);
}

function basisNoteHtml(d) {
  const lines = basisNoteText(d);
  return lines.length ? `<div class="mt-4 rounded-xl border border-line bg-panel px-4 py-3 text-sm space-y-1">${lines.map((t) => `<p>${esc(t)}</p>`).join("")}</div>` : "";
}

// 암소 월령 구간별 성적 — 비교한 해와 최근 3년
function cowAgeCard(c) {
  if (!c?.rows?.length) return "";
  const v = (x) => (x === null || x === undefined ? "-" : Number(x).toFixed(1));
  const columns = ["구분", "두수", "도체중 (kg)", "BMS", "단면적 (㎠)", "등지방 (mm)", "1+이상 (%)", "월령"];
  const line = (name, heads, r) => [name, heads, v(r.carcass_weight), v(r.bms), v(r.ribeye), v(r.backfat), v(r.q1plus), v(r.month_age)];
  const tbl = (rows, nat) => table({ columns, rows: [...(nat ? [line("전국 암소 전체", "-", nat)] : []), ...rows.map((r) => line(r.band, `${num(r.heads)}두`, r))] },
    { align: { 구분: "left" } });
  const ys = c.recent_years;
  return card(`<h4 class="text-sm font-semibold mb-1">${c.year ? `${c.year}년` : "전체"}</h4>${tbl(c.rows, c.national)}
    ${ys.length > 1 ? `<h4 class="text-sm font-semibold mt-3 mb-1">최근 ${ys.length}년 합산 (${ys[0]}~${ys.at(-1)}년)</h4>${tbl(c.recent)}` : ""}
    <p class="text-xs text-muted mt-2">36·60개월은 윗구간에 넣었습니다. 전국 통계에는 월령 구분이 없습니다.${c.unknown ? ` 월령이 없는 ${num(c.unknown)}두는 뺐습니다.` : ""} 구간이 5두 미만이면 참고만 하세요.</p>`);
}

// 성숙도 때문에 등급이 내려간 개체 정리
function agedSection(a) {
  if (!a?.count) return "";
  const rows = a.items.map((i) => [i.animal_no, String(i.year ?? "-"), i.month_age, i.maturity ?? "미확인", i.bms, `${i.expected} → ${i.actual}`, i.weight, won(i.gap)]);
  return `<details class="mt-3 rounded-2xl bg-white border border-line p-4">
    <summary class="cursor-pointer font-semibold text-sm">성숙도 때문에 등급이 내려간 개체 ${num(a.count)}두 <span class="font-normal text-muted">(눌러서 펼치기)</span></summary>
    <p class="text-sm mt-2">${a.bands.map((b) => `${esc(b.label)} <b>${num(b.count)}두</b> (${won(b.gap)})`).join(" · ")}</p>
    <div class="mt-2">${table({ columns: ["이력번호", "도축연도", "월령", "성숙도", "BMS", "BMS 기준 → 실제", "도체중 (kg)", "참고 차액"], rows }, { align: { 이력번호: "left" } })}</div>
    <p class="text-xs text-muted mt-2">차액은 BMS 기준 등급을 받았다면의 값으로, 나이에 따른 하향이라 '놓친 돈'에는 넣지 않았습니다. 번식을 마친 암소를 언제 비육해 낼지 정할 때 참고하세요.${a.by_maturity < a.count ? ` 성숙도 '미확인' ${num(a.count - a.by_maturity)}두는 60개월 이상이라 성숙도 때문으로 본 것입니다.` : ""}</p></details>`;
}

// 실제 받은 단가 대 출하한 달의 전국 평균
const signed = (v) => `${v > 0 ? "+" : ""}${num(v)}`;
function priceSection(p) {
  if (!p) return "";
  const tone = (v) => (v > 0 ? "text-pos" : v < 0 ? "text-neg" : "text-ink");
  const t = p.total;
  const sumTable = (first, list) => table({ columns: [first, "두수", "받은 단가", "그 달 평균", "차이 (원/kg)", "높음/낮음", "차액 합계", "전 등급 평균과"],
    rows: list.map((r) => [r.label, `${num(r.count)}두`, num(r.price), num(r.average), signed(r.diff), `${r.above} / ${r.below}`, won(r.diff_total), signed(r.vs_all)]) },
    { align: { [first]: "left" } });
  const animals = (title, list) => list.length ? `<h4 class="text-sm font-semibold mt-3 mb-1">${title}</h4>${table({ columns: ["이력번호", "출하월", "월령", "등급", "받은 단가", "그 달 평균", "차이 (원/kg)", "차액"],
    rows: list.map((i) => [i.animal_no, i.month, i.month_age, i.grade, num(i.price), num(i.average), signed(i.diff), won(i.amount)]) }, { align: { 이력번호: "left" } })}` : "";
  return `<h3 id="sh-sec-price" class="text-base font-bold mt-6 mb-1 scroll-mt-4">받은 단가 비교 <span class="text-sm font-normal text-muted">(${esc(GENDER_NAME[p.gender] || p.gender)} ${num(t.count)}두 · 출하한 달의 전국 평균과)</span></h3>
    ${card(`<p class="text-sm">같은 달·같은 등급의 전국 평균보다 1kg에 <b class="${tone(t.diff)}">${signed(t.diff)}원</b>, 모두 합쳐 <b class="${tone(t.diff_total)}">${won(t.diff_total)}</b>. 높게 받은 소 ${num(t.above)}두, 낮게 받은 소 ${num(t.below)}두.</p>
      ${p.by_year.length > 1 ? `<div class="mt-3">${sumTable("출하연도", p.by_year)}</div>` : ""}
      <div class="mt-3">${sumTable("월령", p.by_band)}</div>
      ${animals("평균보다 높게 받은 소", p.high)}${animals("평균보다 낮게 받은 소", p.low)}
      <p class="text-xs text-muted mt-2">단가와 차이는 도체중으로 가중한 평균입니다. '차이'는 같은 등급끼리, '전 등급 평균과'는 등급까지 합친 높고 낮음입니다. 월령별 전국 단가는 없어 월령은 묶어서만 보여 줍니다.${p.without_price ? ` 받은 단가가 없는 ${num(p.without_price)}두는 뺐습니다.` : ""}</p>`)}`;
}

function profitCard(p, count) {
  if (!p.available) return card('<p class="text-sm text-muted">도체중·등급 데이터(농가 또는 전국)가 없어 수익성을 추정할 수 없습니다.</p>');
  const plus = p.total >= 0, tone = p.few ? "text-ink" : plus ? "text-pos" : "text-neg";
  const head = `${plus ? "+" : ""}${num(p.per_head)}원`;
  const total = `${plus ? "+" : ""}${num(p.total)}원`;
  return card(`<h3 class="font-bold mb-2">추정 매출 차이 <span class="text-sm font-normal text-muted">(전국 평균 대비)</span></h3>
    <div class="grid grid-cols-2 gap-3">
      <div><div class="text-xs text-muted">두당</div><div class="kpi-value text-lg font-bold ${tone}">${head}</div></div>
      <div><div class="text-xs text-muted">총 출하 ${num(count)}두 기준</div><div class="kpi-value text-lg font-bold ${tone}">${total}</div></div>
    </div>
    <p class="text-xs text-muted mt-2">두당 농가 ${num(p.farm)}원, 전국 ${num(p.national)}원. 도체중 × 등급별 단가로 추정한 매출이며 실제 정산액이나 사료비는 넣지 않았습니다. ${esc(p.basis)}.${p.few ? " <b>5두 미만이라 크게 흔들릴 수 있습니다.</b>" : ""}</p>`);
}

function trendTable(t) {
  // 출하두수는 농가 줄에만 (전국 평균에는 두수가 없다)
  const columns = ["연도", "구분", "출하두수", ...t.metrics.map((m) => m.label)];
  const rows = t.table.flatMap((r) => [[`${r.year}년`, "농가", `${num(r.heads ?? 0)}두`, ...r.farm], [`${r.year}년`, "전국", "-", ...r.national]]);
  return table({ columns, rows }, { align: Object.fromEntries(columns.map((c, i) => [c, i < 2 ? "left" : "center"])) });
}

function recordsTable(records, shown) {
  const columns = ["이력번호", "성별", "도축일자", "도체중 (kg)", "육질", "육량", "BMS", "등지방 (mm)", "단면적 (㎠)", "월령"];
  const rows = records.slice(0, shown).map((r) => [r.animal_no, r.gender, r.date, r.carcass_weight, r.grade_quality, r.grade_yield, r.bms, r.backfat, r.ribeye, r.month_age]);
  return table({ columns, rows }, { align: { 이력번호: "left", 성별: "center", 도축일자: "center", 육질: "center", 육량: "center" } });
}

// 출하성적 분석앱이 보내 준 근내지방도 신호 — 없으면(컨설팅 농가가 아니거나 올해 판정 두수 부족) 그리지 않는다.
const fx = (v, d = 2) => (v === null || v === undefined ? "-" : Number(v).toFixed(d));
function alertCard(a) {
  if (!a) return "";
  const tone = a.tier === 3 ? "bg-[#FBEDE8] text-neg" : a.tier > 0 ? "bg-[#FFF4E0] text-[#8A5A00]" : "bg-brand-tint text-pos";
  const drop = a.drop === null ? "판정 불가 (직전 해 두수 부족)" : a.drop ? `<b class="text-neg">유의한 하락</b>` : "유의한 하락 없음";
  const prev = a.prev_bms === null ? "" : `직전 해 ${fx(a.prev_bms)} → ${fx(a.bms)} (${a.change > 0 ? "+" : ""}${fx(a.change)}) · `;
  return card(`<div class="flex items-center justify-between gap-2"><h3 class="font-bold">근내지방도 신호 <span class="text-sm font-normal text-muted">(${a.year}년)</span></h3>
      <span class="shrink-0 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ${tone}">전국 대비 ${esc(a.tier_label)}</span></div>
    <div class="kpi-value text-sm mt-2">농가 <b>${fx(a.bms)}</b> · 전국 ${fx(a.national, 1)} · 격차 <b class="${a.diff < 0 ? "text-neg" : "text-ink"}">${a.diff > 0 ? "+" : ""}${fx(a.diff)}</b> · ${num(a.n_head)}두</div>
    <div class="text-sm text-muted mt-1">${prev}${drop} · 위험 지수 ${fx(a.risk)}</div>
    <p class="text-xs text-muted mt-2">조합 출하성적 분석앱이 조합 전체 출하 자료(거세우)로 계산해 보낸 값입니다 (${esc(a.updated_at)} 갱신). 아래 1:1 비교와 자료 범위가 달라 숫자가 조금 다를 수 있습니다.</p>`);
}

// 놓친 돈 · 개월령별 출하 분석 — 모두 경락단가 × 도체중으로 추정한 값(실측 아님), 개월령 표는 사료비를 빼지 않은 매출이다.
const won = (v) => (v === null || v === undefined ? "-" : `${v < 0 ? "-" : ""}${num(Math.round(Math.abs(v) / 10000))}만원`);
function lossSection(l) {
  if (!l || !l.has_data) return "";
  const q = l.quality, f = l.fat, a = l.age;
  const stat = (label, big, sub) => `<div class="rounded-xl border border-line p-3"><div class="text-xs text-muted">${label}</div>
    <div class="kpi-value text-lg font-bold">${big}</div><div class="text-xs text-muted mt-0.5">${sub}</div></div>`;
  const down = q.downgraded, bord = q.borderline;
  const items = (list, kind) => list.length ? table({
    columns: ["이력번호", "BMS", kind === "down" ? "BMS 기준 → 실제" : "현재 → 한 단계 위", "도체중 (kg)", kind === "down" ? "추정 손실" : "추정 이득", ...(kind === "down" ? ["판정 항목"] : [])],
    rows: list.map((i) => [i.animal_no, i.bms, kind === "down" ? `${i.expected} → ${i.actual}` : `${i.grade} → ${i.next_grade}`, i.weight, won(kind === "down" ? i.loss : i.gain), ...(kind === "down" ? [i.detail || "-"] : [])]),
  }, { align: { 이력번호: "left" } }) : "";
  const bandRows = a.bands.map((b) => [b.label, `${num(b.count)}두${b.small_sample ? " (표본 적음)" : ""}`, b.avg_weight, won(b.avg_revenue), `${b.q1plus_rate}%`, `${b.c_rate}%`]);
  const steps = a.steps.length ? `<ul class="text-sm mt-2 space-y-1">${a.steps.map((s) =>
    `<li>${esc(s.from)} → ${esc(s.to)}: 두당 ${s.revenue_diff >= 0 ? "+" : ""}${won(s.revenue_diff)} / ${s.months_diff}개월 = <b>월 ${s.per_month >= 0 ? "+" : ""}${won(s.per_month)}</b></li>`).join("")}</ul>`
    : '<p class="text-sm text-muted mt-2">표본이 충분한 이웃 구간이 없어 월당 증가분은 계산하지 않았습니다.</p>';
  return `
    <h3 class="text-base font-bold mt-6 mb-1">놓친 돈 진단 <span class="text-sm font-normal text-muted">(${esc(GENDER_NAME[l.gender] || l.gender)} · ${esc(l.year ? `${l.year}년` : l.years?.length > 1 ? `${l.years[0]}~${l.years.at(-1)}년` : `${l.years?.[0] ?? ""}년`)} · 추정)</span></h3>
    ${card(`
      <div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
        ${stat("BMS보다 낮게 판정", `${num(down.count)}두`, `추정 손실 ${won(down.loss_total)}`)}
        ${stat("한 단계만 오르면 등급 상승", `${num(bord.count)}두`, `추정 이득 ${won(bord.gain_total)}`)}
        ${stat("육량 C등급 (과비)", `${f.c_rate}%`, `${num(f.c_count)}두 · 등지방 ${f.c_avg_backfat ?? "-"}mm (A·B ${f.ab_avg_backfat ?? "-"}mm)`)}
        ${stat("3등급 이하", `${q.low_grade.rate}%`, `${num(q.low_grade.count)}두`)}
      </div>
      ${q.aged?.count ? `<p class="text-sm mt-3">이와 별도로 나이 든 암소 <b>${num(q.aged.count)}두</b>는 성숙도 때문에 BMS보다 한 단계 낮은 등급을 받았습니다. 관리로 놓친 돈이 아니어서 금액에 넣지 않았습니다.</p>` : ""}
      ${down.items.length ? `<h4 class="text-sm font-semibold mt-4 mb-1">BMS보다 낮게 판정된 개체 (손실 큰 순)</h4>${items(down.items, "down")}` : ""}
      ${bord.items.length ? `<h4 class="text-sm font-semibold mt-4 mb-1">한 단계만 더 올랐으면 등급이 오를 개체 (이득 큰 순)</h4>${items(bord.items, "border")}` : ""}
      <p class="text-xs text-muted mt-3">${esc(l.price_basis)} × 도체중으로 추정한 값입니다. 육량등급은 경락단가표에 반영되지 않아 금액으로 바꾸지 않았습니다. ${q.unpriced_count ? `단가 자료가 없는 등급(${num(q.unpriced_count)}두)은 계산에서 뺐습니다.` : ""}</p>`)}
    <h3 class="text-base font-bold mt-6 mb-1">개월령별 출하 분석 <span class="text-sm font-normal text-muted">(사료비 제외 추정 매출)</span></h3>
    ${card(`${a.bands.length ? table({ columns: ["개월령", "두수", "도체중 (kg)", "두당 추정 매출", "1+이상", "육량 C"], rows: bandRows }, { align: { 개월령: "left" } }) : '<p class="text-sm text-muted">개월령이 입력된 출하 성적이 없습니다.</p>'}
      ${steps}
      <p class="text-xs text-muted mt-2">${esc(a.note)} 두수가 ${a.min_n}두 미만인 구간은 해석하지 마세요.</p>`)}`;
}

function pickFarmCard(farms, onPickFarm) {
  return card(`<h2 class="text-lg font-bold mb-1">1단계 · 출하성적 비교분석</h2>
    <p class="text-sm text-muted mb-3">먼저 컨설팅할 농가를 고르세요. (농가 목록에서 골라도 됩니다)</p>
    <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">${farms.map((f) => `
      <button data-farm="${f.id}" class="pick w-full text-left rounded-xl border border-line bg-white p-3 hover:bg-panel active:bg-panel">
        <span class="font-semibold">${esc(f.name)}</span><span class="text-xs text-muted ml-2">${esc(f.region)} · 출하성적 ${num(f.shipments)}두</span></button>`).join("")}</div>`);
}

export async function renderShipment(el, { farm, farms, onPickFarm, onSaved = async () => {}, isCurrent = () => true }) {
  if (!farm) {
    el.innerHTML = pickFarmCard(farms, onPickFarm);
    el.querySelectorAll(".pick").forEach((b) => b.addEventListener("click", () => onPickFarm(b.dataset.farm)));
    return;
  }
  if (filters.farmId !== farm.id) Object.assign(filters, { farmId: farm.id, year: "", inputOpen: null });

  el.innerHTML = '<p class="text-sm text-muted">불러오는 중…</p>';
  const q = new URLSearchParams();
  if (filters.year) q.set("year", filters.year);
  if (filters.gender) q.set("gender", filters.gender);
  const d = await api(`/api/farms/${farm.id}/shipments?${q}`);
  if (!isCurrent()) return;           // 기다리는 사이 다른 화면으로 옮겼으면 그리지 않는다

  const yearCaption = filters.year ? `${filters.year}년` : "전체 누적";             // 개체별 성적표 범위
  const cmpCaption = filters.year ? `${filters.year}년` : (d.cmp_year ? `${d.cmp_year}년` : "전체 누적");   // 전국 비교 범위
  const gName = GENDER_NAME[d.cmp_gender] || d.cmp_gender;
  const seg = (val, label) => `<button data-g="${val}" class="gseg px-4 py-2 min-h-[44px] ${val ? "border-l border-line" : ""} ${filters.gender === val ? "bg-brand text-white font-semibold" : "bg-white text-muted"}" aria-pressed="${filters.gender === val}">${label}</button>`;

  let body;
  if (!d.has_data) {
    body = card(`<p class="text-sm text-muted">${filters.year ? `${esc(filters.year)}년에 등록된 ${esc(gName)} 출하 성적이 없습니다. 다른 연도나 성별을 골라보세요.` : "등록된 출하 성적이 없습니다. 위 '출하성적 입력'에서 이력번호 조회나 엑셀로 성적을 먼저 입력해주세요."}</p>`);
  } else {
    if (!document.getElementById("ins-css")) document.head.insertAdjacentHTML("beforeend", `<style id="ins-css">${INSIGHTS_CSS}</style>`);
    const ins = d.insights;
    // 추가 분석: 전체 누적이면 추이와 같은 해들(전국은 그 해들을 농가 두수로 가중), 연도를 고르면 그 해 한 해(2027-01)
    const yrs = ins?.years || [];
    const span = yrs.length > 1 ? `${yrs[0]}~${yrs.at(-1)}년` : yrs.length ? `${yrs[0]}년` : "전체";
    const natLabel = yrs.length > 1 ? `${yrs[0]}~${yrs.at(-1)}년 두수 가중` : `${yrs[0] ?? ""}년`;
    const scope = ins ? `${esc(GENDER_NAME[ins.gender] || ins.gender)} · ${span} ${num(ins.n)}두 · 전국은 ${natLabel}` : "";
    const grades = gradesHtml(ins?.grades, GENDER_NAME[ins?.gender] || "", `전국 ${natLabel}`);
    const spread = spreadHtml(ins?.spread);
    const yieldCause = yieldCauseHtml(ins?.yield_cause);
    // 화면이 길어(PC 7천 px) 위에 구역 바로가기를 둔다(12-17). 깊은 분석(육량 원인·개체별 편차)은 처음에 접어 둔다.
    const est = (d.national_source?.estimated?.[d.cmp_gender] || []).includes(d.national_year) ? " · 도체성적은 추정치" : "";
    const natThrough = d.national_source?.through?.[String(d.national_year)];
    const natCaption = `전국 ${d.national_year}년${natThrough ? `(${natThrough}월까지)` : ""} 평균${est}`;
    const basisNote = basisNoteHtml(d);
    const jumps = [["sh-sec-summary", "요약", ins?.summary], ["sh-sec-compare", "전국 비교", 1], ["sh-sec-trend", "추이", 1],
      ["sh-sec-grades", "등급 분포", grades], ["sh-sec-yield", "육량 원인", yieldCause], ["sh-sec-spread", "개체별 편차", spread],
      ["sh-sec-cow", "월령별", d.cow_age?.rows?.length], ["sh-sec-price", "받은 단가", d.price_compare], ["sh-sec-loss", "놓친 돈", d.loss?.has_data], ["sh-records-title", "개체별 성적표", 1]].filter((j) => j[2]);
    const fold = (id, title, inner, sc = scope) => `<details id="${id}" class="mt-6 rounded-2xl bg-white border border-line p-4 scroll-mt-4">
        <summary class="cursor-pointer"><h3 class="inline text-base font-bold">${title}</h3> <span class="text-sm font-normal text-muted">(${sc})<span class="fold-hint"> · 눌러서 펼치기</span></span></summary>
        <div class="mt-3">${inner}</div></details>`;
    body = `
      <nav class="flex gap-2 mt-4 text-sm overflow-x-auto sm:flex-wrap sm:overflow-visible" style="scrollbar-width:none" aria-label="구역 바로가기">${jumps.map(([id, label]) =>
        `<a href="#${id}" data-jump="${id}" class="flex-none whitespace-nowrap rounded-full border border-line bg-white px-3 py-1.5 text-muted hover:text-ink">${label}</a>`).join("")}</nav>
      ${basisNote}
      ${ins?.summary ? `<h3 id="sh-sec-summary" class="text-base font-bold mt-5 mb-1 scroll-mt-4">요약 <span class="text-sm font-normal text-muted">(${esc(gName)} 기준 · ${esc(cmpCaption)} · ${esc(natCaption)})</span></h3>
      ${card(summaryHtml(ins.summary))}` : ""}
      <h3 id="sh-sec-compare" class="text-base font-bold mt-5 mb-1 scroll-mt-4">전국 1:1 비교 <span class="text-sm font-normal text-muted">(${esc(gName)} 기준 · ${esc(cmpCaption)} · ${esc(natCaption)})</span></h3>
      ${d.gender_forced ? `<p class="text-xs text-muted mb-2">※ 성별 '전체'여도 전국 비교는 성별이 섞이지 않게 ${esc(gName)} 출하분만으로 계산합니다. 아래 개체별 성적표에는 전체 개체가 나옵니다.</p>` : ""}
      <div class="grid gap-3 xl:grid-cols-[3fr_2fr] items-start">
        <div class="space-y-3 min-w-0">${card(comparisonTable(d.comparison))}${surveyLinkCard(d.survey_link)}</div>
        <div class="space-y-3">
          ${profitCard(d.profit, d.total_count)}
          <div class="grid grid-cols-2 gap-2">
            <button id="sh-print" class="rounded-xl border border-line bg-white px-3 py-2 min-h-[44px] text-sm font-semibold active:bg-panel">비교표 인쇄</button>
            <button id="sh-dl" class="rounded-xl border border-line bg-white px-3 py-2 min-h-[44px] text-sm font-semibold active:bg-panel">비교표 내려받기</button>
          </div>
        </div>
      </div>

      ${d.cow_age?.rows?.length ? `<h3 id="sh-sec-cow" class="text-base font-bold mt-6 mb-1 scroll-mt-4">암소 월령별 성적</h3>${cowAgeCard(d.cow_age)}` : ""}

      <h3 id="sh-sec-trend" class="text-base font-bold mt-6 mb-2 scroll-mt-4">연도별 추이 <span class="text-sm font-normal text-muted">(${d.trend.years.length > 1 ? `${d.trend.years[0]}~${d.trend.years.at(-1)}년` : `${d.trend.years[0]}년`})</span></h3>
      ${card(`
        <div class="flex flex-wrap items-center gap-3 mb-3">
          <div id="sh-view" class="inline-flex rounded-xl border border-line overflow-hidden text-sm" role="group" aria-label="추이 보기 방식">
            <button data-v="all" class="px-4 py-2 min-h-[44px]">전체 항목</button>
            <button data-v="one" class="px-4 py-2 min-h-[44px] border-l border-line">한 항목 크게</button>
          </div>
          <div id="sh-one-pick" class="hidden items-center gap-2">
            <label class="text-sm text-muted" for="sh-metric">평가항목</label>
            <select id="sh-metric" class="rounded-xl border border-line bg-white px-3 py-2">
              ${d.trend.metrics.map((m) => `<option value="${m.key}">${esc(m.label)}</option>`).join("")}</select>
          </div>
        </div>
        <div id="sh-all" class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          ${d.trend.metrics.map((m) => `<div class="rounded-xl border border-line p-2 min-w-0">
            <div class="text-sm font-semibold px-1">${esc(m.label)}</div>
            <div class="relative" style="height:190px"><canvas id="sh-mini-${m.key}" role="img" aria-label="${esc(m.label)} 추이"></canvas></div></div>`).join("")}
        </div>
        <div id="sh-one" class="relative hidden" style="height:280px"><canvas id="sh-trend" role="img" aria-label="최근 연도별 평가항목 추이"></canvas></div>`)}
      <details class="mt-3 rounded-2xl bg-white border border-line p-4">
        <summary class="cursor-pointer font-semibold text-sm">최근 ${d.trend.years.length}년 전국 1:1 종합 비교표</summary>
        <div class="mt-3">${trendTable(d.trend)}</div>
      </details>
      ${grades ? `<h3 id="sh-sec-grades" class="text-base font-bold mt-6 mb-1 scroll-mt-4">등급 분포 <span class="text-sm font-normal text-muted">(${scope})</span></h3>${card(grades)}` : ""}
      ${yieldCause ? fold("sh-sec-yield", "육량등급 원인", yieldCause) : ""}
      ${spread ? fold("sh-sec-spread", "개체별 편차", spread, yrs.length > 1 ? scope.replace(`전국은 ${natLabel}`, "전국은 연도별 선") : scope) : ""}
      ${priceSection(d.price_compare)}
      <div id="sh-sec-loss" class="scroll-mt-4">${lossSection(d.loss)}${agedSection(d.loss?.quality?.aged)}</div>`;
  }

  el.innerHTML = `
    ${d.alert ? `<div class="mb-3">${alertCard(d.alert)}</div>` : ""}
    <details id="sh-input" class="rounded-2xl bg-white border border-line p-4" ${(filters.inputOpen ?? farm.shipments === 0) ? "open" : ""}>
      <summary class="cursor-pointer font-semibold">출하성적 입력 <span class="text-sm font-normal text-muted">(축평원 이력번호 조회 · 엑셀 업로드)</span></summary>
      <div id="sh-input-box" class="mt-3"></div>
    </details>

    <div class="flex flex-wrap items-end gap-3 mt-4">
      <div class="w-full sm:w-56">
        <label class="block text-sm text-muted mb-1" for="sh-year">비교 연도</label>
        <select id="sh-year" class="w-full rounded-xl border border-line bg-white px-3 py-2">
          <option value="">전체 (누적)</option>${d.years.map((y) => `<option value="${y}" ${String(y) === String(filters.year) ? "selected" : ""}>${y}년</option>`).join("")}</select>
      </div>
      <div class="seg-pill inline-flex rounded-xl border border-line overflow-hidden text-sm" role="group" aria-label="성별">${seg("", "전체")}${seg("거세", "거세")}${seg("암", "암")}</div>
    </div>
    ${body}
    <h3 id="sh-records-title" class="text-base font-bold mt-6 mb-2 scroll-mt-4">개체별 출하 성적표 <span class="text-sm font-normal text-muted">(${esc(yearCaption)}, 총 ${num(d.records.length)}두)</span></h3>
    <div id="sh-records"></div>`;

  // ---- 동작 연결 ----
  const reload = () => renderShipment(el, { farm, farms, onPickFarm, onSaved, isCurrent });
  const inputBox = el.querySelector("#sh-input");
  inputBox.addEventListener("toggle", () => { filters.inputOpen = inputBox.open; });
  renderInput(el.querySelector("#sh-input-box"), { farm, onSaved });
  el.querySelector("#sh-year").addEventListener("change", (e) => { filters.year = e.target.value; reload(); });
  el.querySelectorAll(".gseg").forEach((b) => b.addEventListener("click", () => { filters.gender = b.dataset.g; reload(); }));
  // 구역 바로가기: 주소의 # 은 화면 탭을 바꾸므로 쓰지 않고 그 구역으로 굴린다. 접힌 구역이면 펼친다.
  el.querySelectorAll("[data-jump]").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    const t = el.querySelector(`#${a.dataset.jump}`);
    if (!t) return;
    if (t.tagName === "DETAILS") t.open = true;
    t.scrollIntoView({ behavior: "smooth", block: "start" });
  }));

  let shown = RECORD_PAGE;
  const drawRecords = () => {
    const box = el.querySelector("#sh-records");
    if (!d.records.length) { box.innerHTML = '<p class="text-sm text-muted">해당 개체가 없습니다.</p>'; return; }
    box.innerHTML = recordsTable(d.records, shown) + (d.records.length > shown
      ? `<button id="sh-more" class="mt-2 w-full rounded-xl border border-line bg-white py-3 text-sm font-semibold active:bg-panel">더 보기 (${num(Math.min(RECORD_PAGE, d.records.length - shown))}두 · 남은 ${num(d.records.length - shown)}두)</button>` : "");
    box.querySelector("#sh-more")?.addEventListener("click", () => { shown += RECORD_PAGE; drawRecords(); });
  };
  drawRecords();

  if (!d.has_data) { keep("sh-trend", null); d.trend?.metrics?.forEach((m) => keep(`sh-mini-${m.key}`, null)); }   // 성적이 없는 화면으로 바뀌면 이전 차트를 정리한다
  else {
    const sheet = () => compareSheetHtml(d, { gName, yearCaption: cmpCaption });
    el.querySelector("#sh-print").addEventListener("click", () => openCompareSheet(sheet()));
    el.querySelector("#sh-dl").addEventListener("click", () =>
      downloadCompareSheet(sheet(), `${d.farm.name}_전국비교표_${cmpCaption.replace(/\s/g, "")}.html`));
    const sel = el.querySelector("#sh-metric");
    const labels = d.trend.years.map((y) => `${y}년`);
    const metricLabel = (key) => d.trend.metrics.find((m) => m.key === key).label;
    let view = "all";
    const draw = () => {
      el.querySelectorAll("#sh-view button").forEach((b) => {
        const on = b.dataset.v === view;
        b.className = `px-4 py-2 min-h-[44px] ${b.dataset.v === "one" ? "border-l border-line" : ""} ${on ? "bg-brand text-white font-semibold" : "bg-white text-muted"}`;
        b.setAttribute("aria-pressed", on);
      });
      const all = view === "all";
      el.querySelector("#sh-all").classList.toggle("hidden", !all);       // 숨긴 캔버스는 크기가 0 이라 보일 때 그린다
      el.querySelector("#sh-one").classList.toggle("hidden", all);
      el.querySelector("#sh-one-pick").classList.toggle("hidden", all);
      el.querySelector("#sh-one-pick").classList.toggle("flex", !all);
      if (all) {
        keep("sh-trend", null);
        d.trend.metrics.forEach((m) => {
          const s = d.trend.series[m.key];
          keep(`sh-mini-${m.key}`, lineChart(el.querySelector(`#sh-mini-${m.key}`), { labels, farm: s.farm, national: s.national, yTitle: "", metric: m.key }));
        });
      } else {
        d.trend.metrics.forEach((m) => keep(`sh-mini-${m.key}`, null));
        const s = d.trend.series[sel.value];
        keep("sh-trend", lineChart(el.querySelector("#sh-trend"), { labels, farm: s.farm, national: s.national, yTitle: metricLabel(sel.value), metric: sel.value }));
      }
    };
    el.querySelectorAll("#sh-view button").forEach((b) => b.addEventListener("click", () => { view = b.dataset.v; draw(); }));
    sel.addEventListener("change", draw);
    draw();
  }
}
