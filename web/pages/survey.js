// 2단계 · 현장방문조사 — 방문 목록, 조사표 새로 쓰기·고치기.
// 양식(항목·선택지·기본값)은 서버(/api/surveys/form)가 기존 앱과 같게 준다. 여기서는 그리고 값을 모으기만 한다.
// 안 적은 칸은 null(미조사)로 저장한다. 사육형태(breedingType)에 맞지 않는 칸은 감춘다.
import { api, card, esc, flash, num, toast } from "../api.js?v=db1da54517";
import { clearDraft, fmtTime, listDrafts, mergeValues, readDraft, writeDraft } from "../survey_draft.js?v=db1da54517";

const st = { farmId: null, view: "list", visitId: null, values: null, meta: null, dirty: false, leaving: false, saving: false,
  legacy: { zero: [], unchecked: [] }, touched: new Set() };
// 옛 조사표(2027-01 토론 결정): 옛 0 은 빈칸으로 열고 안내, 예전 앱 기본값과 같은 값은 '옛 기록(미확인)' + '맞음' 단추.
// 손댄 칸(입력·단추·'맞음')을 모아 저장 때 _touched 로 보낸다. 예전 임시본을 되살리면 손댄 칸을 모르므로 보내지 않는다(null).
const touchedList = () => (st.touched ? [...st.touched] : null);
function touch(form, key) {
  if (!key || !st.touched) return;
  st.touched.add(key);
  form?.querySelectorAll(`[data-legacy-note="${key}"]`).forEach((x) => x.remove());
}
let FORM = null;                                    // 양식은 한 번만 받는다

const btn = "rounded-xl px-4 py-3 min-h-[48px] text-sm font-semibold disabled:opacity-50";
const inputCls = "w-full rounded-xl border border-line bg-white px-3 py-2";
const errBox = (m) => `<div class="rounded-xl border border-neg/40 bg-white p-3 mb-3 text-sm text-neg">${esc(m)}</div>`;

// 임시 저장: 입력하면 0.5초 뒤 브라우저 저장소에 남긴다 (농가 전환·신호 끊김·폰이 탭을 정리해도 이어서 쓰기). 서버 저장 성공·'저장하지 않고 나가기' 때 지운다.
const LS = (() => { try { return window.localStorage; } catch { return null; } })();
let draftTimer = null;
function flushDraft(form, farmId, visitId) {
  clearTimeout(draftTimer);
  if (!form?.isConnected || !st.values) return;      // 이미 다른 화면·다른 농가로 바뀌었으면 쓰지 않는다
  readInputs(form);
  writeDraft(LS, farmId, visitId, st.values, Date.now(), touchedList());
}
function scheduleDraft(form) {
  const farmId = st.farmId, visitId = st.meta?.id;    // 예약한 때의 농가·방문으로 쓴다
  clearTimeout(draftTimer);
  draftTimer = setTimeout(() => flushDraft(form, farmId, visitId), 500);
}
// 폰에서 다른 앱으로 넘어가면(브라우저가 탭을 정리할 수 있다) 기다리지 않고 바로 남긴다
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "hidden" || !st.dirty) return;
  const f = document.getElementById("sv-form");
  if (f) flushDraft(f, st.farmId, st.meta?.id);
});
// 다른 메뉴를 누르면 화면이 바뀌기 전에 바로 남긴다 — 0.5초 예약을 기다리면 방금 친 글자가 사라진다.
// 이 파일은 app.js 보다 먼저 읽히므로 app.js 의 화면 전환보다 먼저 돈다.
window.addEventListener("hashchange", () => {
  const f = document.getElementById("sv-form");
  if (f && st.dirty) flushDraft(f, st.farmId, st.meta?.id);
});

function warnLeave(e) { if (st.dirty) { e.preventDefault(); e.returnValue = ""; } }
function setDirty(v) {
  st.dirty = v;
  st.leaving = false;
  if (v) window.addEventListener("beforeunload", warnLeave); else window.removeEventListener("beforeunload", warnLeave);
  const badge = document.getElementById("sv-dirty");
  if (badge) badge.hidden = !v;
}

// ---------------------------------------------------------------- 칸 그리기
function seg(key, options, value, extraAttr = "") {
  return `<div class="flex flex-wrap gap-2" role="group">${options.map((o) => `
    <button type="button" data-seg="${esc(key)}" data-val="${esc(o)}" ${extraAttr}
      class="seg px-3 py-2 min-h-[44px] rounded-xl border text-sm ${value === o ? "bg-brand text-white border-brand font-semibold" : "bg-white border-line text-muted"}"
      aria-pressed="${value === o}">${esc(o)}</button>`).join("")}</div>`;
}

function legacyNote(f, v) {
  if (st.touched?.has(f.key)) return "";
  if (st.legacy.zero.includes(f.key) && (v === null || v === undefined)) {
    return `<p data-legacy-note="${f.key}" class="text-xs text-muted mt-1"><b class="text-ink">예전 기록 0</b> · 예전 앱 기본값일 수 있어요. 농가에 물어보고 적기</p>`;
  }
  if (st.legacy.unchecked.includes(f.key)) {
    return `<p data-legacy-note="${f.key}" class="text-xs text-muted mt-1 flex flex-wrap items-center gap-2"><span><b class="text-ink">옛 기록(미확인)</b> · 예전 앱 기본값과 같은 값</span>
      <button type="button" data-confirm="${f.key}" class="rounded-lg border border-line bg-white px-3 py-1.5 min-h-[36px] text-ink font-semibold">맞음</button></p>`;
  }
  return "";
}

function field(f, v) {
  const id = `sv-${f.key}`;
  const label = `<label class="block text-sm text-muted mb-1" for="${id}">${esc(f.label)}</label>`;
  const hint = (f.hint ? `<p class="text-xs text-muted mt-1">${esc(f.hint)}</p>` : "") + legacyNote(f, v);
  switch (f.kind) {
    case "text":
      return `<div>${label}<input id="${id}" data-key="${f.key}" class="${inputCls}" value="${esc(v)}" placeholder="${esc(f.placeholder || "")}" maxlength="100" autocomplete="off">${hint}</div>`;
    case "date":
      return `<div>${label}<input id="${id}" data-key="${f.key}" type="date" class="${inputCls}" value="${esc(v)}" required></div>`;
    case "textarea":
      return `<div>${label}<textarea id="${id}" data-key="${f.key}" rows="5" class="${inputCls}" maxlength="5000">${esc(v)}</textarea></div>`;
    case "int":
    case "float":
      return `<div>${label}<input id="${id}" data-key="${f.key}" data-kind="${f.kind}" type="number" inputmode="${f.kind === "int" ? "numeric" : "decimal"}"
        step="${f.kind === "int" ? 1 : f.step || "any"}" class="${inputCls} kpi-value" value="${v ?? ""}" placeholder="${esc(f.placeholder || "미조사")}">${hint}</div>`;
    case "select":
      return `<div>${label}<select id="${id}" data-key="${f.key}" class="${inputCls}">
        <option value="" ${v === null ? "selected" : ""}>(미조사)</option>
        ${f.options.map((o) => `<option ${o === v ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>${hint}</div>`;
    case "radio":
      return `<div><span class="block text-sm text-muted mb-1">${esc(f.label)}</span>${seg(f.key, f.options, v)}${legacyNote(f, v)}</div>`;
    case "feed":
      return feedCards(v);
    default:
      return "";
  }
}

// 사료급여 표(5단계 × 배합사료·조사료·첨가제): 단계마다 카드 하나, 넓은 화면에서는 카드 안에서 세 품목을 옆으로 나란히
function feedCards(m) {
  const items = ["배합사료", "조사료", "첨가제"];
  return `<div><span class="block text-sm text-muted mb-2">단계별 사료 품목 · 급여수준</span><div class="space-y-3">${FORM.feed.stages.map((stage) => `
    <div class="rounded-xl border border-line p-3">
      <div class="font-semibold text-sm mb-2">${esc(stage)}</div>
      <div class="grid gap-3 lg:grid-cols-3">${items.map((it) => `
        <div>
          <span class="block text-xs font-semibold text-muted mb-1">${it}</span>
          <input data-feed="${esc(stage)}" data-row="${it} 품목" class="${inputCls} text-sm" value="${esc(m[stage][`${it} 품목`])}" placeholder="${it} 품목" aria-label="${esc(stage)} ${it} 품목" maxlength="100">
          <div class="mt-1.5">${seg(`feed:${stage}:${it} 급여수준`, FORM.feed.levels, m[stage][`${it} 급여수준`] || null)}</div>
        </div>`).join("")}</div>
    </div>`).join("")}</div>
    <p class="text-xs text-muted mt-1">급여수준은 누른 것을 한 번 더 누르면 지워집니다.</p></div>`;
}

// ---------------------------------------------------------------- 목록
function draftCard(d) {
  const drafts = listDrafts(LS, d.farm.id);
  if (!drafts.length) return "";
  const label = (x) => {
    if (x.visitId === null) return "새 방문조사";
    const v = d.visits.find((y) => y.id === x.visitId);
    return v ? `${num(v.visit_number)}차 방문조사 고치기` : "지워진 방문의 조사표";
  };
  return `<div class="rounded-2xl border border-neg/40 bg-white p-3 mt-3 text-sm">
    <p class="font-semibold">저장하지 않은 조사표가 있습니다</p>
    ${drafts.map((x) => `<div class="flex flex-wrap items-center justify-between gap-2 mt-2">
      <span>${esc(label(x))} <span class="text-muted kpi-value">· ${fmtTime(x.at)} 임시 저장</span></span>
      <span class="flex gap-2">
        <button data-draft-resume="${x.visitId ?? "new"}" class="${btn} bg-brand text-white">이어서 쓰기</button>
        <button data-draft-discard="${x.visitId ?? "new"}" class="${btn} border border-line bg-white">버리기</button></span></div>`).join("")}
  </div>`;
}

function listView(d) {
  const next = d.visits.length ? Math.max(...d.visits.map((v) => v.visit_number)) + 1 : 1;
  const hasNewDraft = !!readDraft(LS, d.farm.id, null);
  return `
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h2 class="text-xl font-semibold">2단계 · 현장방문조사</h2>
      <button id="sv-new" class="${btn} w-full sm:w-auto bg-brand text-white">＋ 새 방문조사 작성 (${num(next)}차)${hasNewDraft ? " — 임시 저장본 이어서" : ""}</button>
    </div>
    ${draftCard(d)}
    <details class="mt-3 rounded-2xl bg-white border border-line p-4">
      <summary class="cursor-pointer text-sm font-semibold">종이 조사표로 현장에서 적고 나중에 입력하기</summary>
      <p class="text-xs text-muted mt-2">A4 로 인쇄해 손으로 적은 뒤, 위 '새 방문조사 작성'에 같은 순서로 옮겨 입력하세요. ${esc(d.farm.name)} 농가의 이름·번호·지역은 미리 적혀 나옵니다.</p>
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-2 mt-3">
        <a class="${btn} text-center border border-line bg-white" href="/api/surveys/sheet?farm_id=${d.farm.id}&inline=1" target="_blank" rel="noopener">인쇄용 열기 (${esc(d.farm.name)})</a>
        <a class="${btn} text-center border border-line bg-white" href="/api/surveys/sheet?farm_id=${d.farm.id}">파일로 내려받기</a>
        <a class="${btn} text-center border border-line bg-white" href="/api/surveys/sheet?inline=1" target="_blank" rel="noopener">빈 양식 열기</a>
        <a class="${btn} text-center border border-line bg-white" href="/api/surveys/sheet">빈 양식 내려받기</a>
      </div>
    </details>
    <h3 class="text-base font-bold mt-5 mb-2">방문 기록 <span class="text-sm font-normal text-muted">${num(d.visits.length)}회</span></h3>
    ${d.visits.length ? `<div class="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">${d.visits.slice().reverse().map((v) => `
      <button data-visit="${v.id}" class="open w-full text-left rounded-2xl bg-white border border-line p-4 hover:bg-panel active:bg-panel">
        <div class="flex items-center justify-between gap-2">
          <span class="font-semibold">${num(v.visit_number)}차 방문</span>
          <span class="rounded-full px-2 py-0.5 text-[11px] font-semibold ${v.has_survey ? "bg-[#E9F6EE] text-pos" : "bg-[#EEF2F7] text-muted"}">${v.has_survey ? "작성 완료" : "비어 있음"}</span>
        </div>
        <div class="text-sm text-muted mt-1.5 kpi-value">${esc(v.visit_date)} · ${esc(v.investigator || "조사자 미입력")}</div>
      </button>`).join("")}</div>`
      : card('<p class="text-sm text-muted">아직 방문 기록이 없습니다. 위 버튼으로 첫 방문조사를 작성하세요.</p>')}`;
}

// ---------------------------------------------------------------- 최근 3년 날씨 비교표 (읽기 전용 참고용 — 입력칸·저장 값과 무관)
const WX_COLS = [["avgTemp", "평균기온", "℃", 1], ["highTemp", "최고기온", "℃", 1], ["lowTemp", "최저기온", "℃", 1], ["precip", "강수량", "mm", 0], ["humid", "습도", "%", 1]];
function weatherHistoryHtml(region) {
  const hist = (FORM.weather_history || {})[region];
  const years = FORM.weather_years || [];
  if (!hist) return `<p class="text-xs text-muted">이 지역은 날씨 자료가 없어 비교표를 보여 줄 수 없습니다. 위 칸에 직접 적어 주세요.</p>`;
  const src = (FORM.weather[region] || {}).source;
  const cell = (v, unit, dg) => (v == null ? '<span class="text-muted">준비 중</span>' : `${Number(v).toLocaleString("ko-KR", { minimumFractionDigits: dg, maximumFractionDigits: dg })}<span class="text-[11px] text-muted"> ${unit}</span>`);
  return `<div class="table-wrap sticky-first"><table class="w-full text-sm">
      <thead class="bg-panel text-muted text-xs"><tr><th class="text-left font-medium px-2 py-1.5">연도</th>${WX_COLS.map(([, n]) => `<th class="text-right font-medium px-2 py-1.5 whitespace-nowrap">${n}</th>`).join("")}</tr></thead>
      <tbody>${years.map((y) => { const r = hist[String(y)]; return `<tr class="border-t border-line"><td class="px-2 py-1.5 font-medium whitespace-nowrap">${y}년</td>${WX_COLS.map(([k, , u, dg]) => `<td class="kpi-value text-right px-2 py-1.5 whitespace-nowrap">${cell(r ? r[k] : null, u, dg)}</td>`).join("")}</tr>`; }).join("")}</tbody></table></div>
    <p class="text-xs text-muted mt-1.5">참고용 표입니다. 지역을 고르면 값이 자동으로 바뀝니다.${src ? ` 출처: ${esc(src)}.` : ""}</p>`;
}

// 날씨 자료가 없는 지역('기타' 등)은 자동으로 채울 값이 없으므로 입력칸을 열어 직접 적게 한다
const wxManual = (region) => !!region && !FORM.weather[region];

// ---------------------------------------------------------------- 조사표
// 적은 칸 수 — 접힌 묶음도 얼마나 적었는지 보이게 한다
const filled = (v) => !(v === null || v === undefined || v === "");
const hiddenFor = (f) => !!f.hide_for?.includes(st.values.breedingType);
function countText(s) {
  const fs = s.fields.filter((f) => !hiddenFor(f));
  let n = 0, all = 0;
  fs.forEach((f) => {
    if (f.kind !== "feed") { all += 1; n += filled(st.values[f.key]) ? 1 : 0; return; }
    const cells = Object.values(st.values[f.key] || {}).flatMap((c) => Object.values(c));
    all += 1; n += cells.some(filled) ? 1 : 0;                  // 사료표는 한 칸으로 센다
  });
  return `${n}/${all}칸 적음`;
}
function refreshForm(form) {                                   // 사육형태에 맞지 않는 칸은 감추고, 적은 칸 수를 고친다
  FORM.sections.forEach((s, i) => {
    s.fields.forEach((f) => { if (f.hide_for) form.querySelector(`[data-field="${f.key}"]`)?.classList.toggle("hidden", hiddenFor(f)); });
    const c = form.querySelector(`[data-count="${i}"]`);
    if (c) c.textContent = countText(s);
  });
}

function formView(farm) {
  const title = st.meta ? `${st.meta.visit_number}차 방문조사 고치기` : "새 방문조사 작성";
  return `
    <div class="flex items-center justify-between gap-2">
      <button id="sv-back" class="${btn} border border-line bg-white">← 목록</button>
      <span id="sv-dirty" class="text-xs font-semibold text-neg" ${st.dirty ? "" : "hidden"}>저장 안 한 변경 있음</span>
    </div>
    <h2 class="text-lg font-bold mt-3">${esc(title)}</h2>
    <p class="text-sm text-muted">${esc(farm.name)} 농가${st.meta ? "" : " · 저장하면 다음 회차로 들어갑니다"}</p>
    ${st.extra ? `<p class="text-xs text-muted mt-1">엑셀에서 옮긴 추가 항목은 이 화면에 없지만, 저장해도 그대로 남습니다.</p>` : ""}
    ${st.legacy.zero.length || st.legacy.unchecked.length ? `<div class="mt-2 rounded-xl border border-line bg-panel px-3 py-2 text-xs">
      <b>예전 앱에서 만든 조사표입니다.</b> 예전 앱은 안 적은 칸도 0·기본값으로 저장했습니다.
      0 이던 칸(${st.legacy.zero.length}칸)은 빈칸으로 열었으니 농가에 물어 정말 0 이면 0 을 적으세요.
      기본값과 같은 칸(${st.legacy.unchecked.length}칸)은 '옛 기록(미확인)'으로 표시했습니다. 농가에 확인했으면 '맞음'을 누르세요. 누르지 않아도 저장되고, 미확인으로 남습니다.</div>` : ""}
    <form id="sv-form" class="mt-3 space-y-3" novalidate>
      ${FORM.sections.map((s, i) => `
        <details class="rounded-2xl bg-white border border-line p-4" ${s.open ? "open" : ""}>
          <summary class="cursor-pointer font-semibold">${esc(s.title)}${i === 1 ? "" : ` <span data-count="${i}" class="text-xs font-normal text-muted">${countText(s)}</span>`}</summary>
          ${i === 2 ? '<p class="text-xs text-muted mt-2">모르는 칸은 비워 두세요. 빈칸은 \'미조사\'로 저장되고, 0 은 정말 0 일 때만 적습니다. 누른 단추를 한 번 더 누르면 지워집니다.</p>' : ""}
          ${i === 1 ? `<p class="text-xs text-muted mt-2">지역을 고르면 그 지역의 날씨가 자동으로 기록됩니다 (저장 값은 ${FORM.weather_year}년 기준, AI 리포트에는 최근 3년 값이 쓰임).</p>` : ""}
          <div ${i === 1 ? 'id="wx-inputs"' : ""} class="mt-3 grid gap-4 ${i === 1 && !wxManual(st.values.region) ? "hidden " : ""}${s.fields.some((f) => f.kind === "feed" || f.kind === "textarea") ? "" : "sm:grid-cols-2 lg:grid-cols-3"}">${s.fields.map((f) => `<div data-field="${f.key}" class="min-w-0${hiddenFor(f) ? " hidden" : ""}">${field(f, st.values[f.key])}</div>`).join("")}</div>
          ${i === 1 ? `<div class="mt-4"><div class="text-sm font-medium mb-1.5">최근 3년 비교</div><div id="wx-history">${weatherHistoryHtml(st.values.region)}</div></div>` : ""}
        </details>`).join("")}
      <div class="savebar z-10 rounded-2xl bg-white/95 border border-line p-3 shadow-lg">
        <button id="sv-save" type="submit" class="${btn} w-full bg-brand text-white">${st.meta ? "고친 내용 저장" : "방문조사 저장"}</button>
      </div>
    </form>`;
}

function readInputs(form) {
  form.querySelectorAll("[data-key]").forEach((el) => {
    const k = el.dataset.key;
    if (el.tagName === "SELECT") st.values[k] = el.value === "" ? null : el.value;
    else if (el.dataset.kind) st.values[k] = el.value === "" ? null : Number(el.value);
    else st.values[k] = el.value;
  });
  form.querySelectorAll("[data-feed]").forEach((el) => { st.values.feed_matrix[el.dataset.feed][el.dataset.row] = el.value; });
}

// 필수 칸이 비었을 때: 그 칸이 든 접힌 섹션을 열고, 칸으로 이동해 초점을 주고, 붉은 테두리로 표시한다.
// (예전에는 화면 맨 위에 문구만 띄워서, 접힌 섹션을 하나씩 열어 비어 있는 칸을 찾아야 했다)
function showMissing(form, f) {
  const section = FORM.sections.find((s) => s.fields.includes(f));
  form.querySelectorAll(".field-missing").forEach((x) => x.classList.remove("field-missing"));
  const input = form.querySelector(`[data-key="${f.key}"]`);
  if (!input) {
    flash(errBox(`'${f.label}' 칸이 비어 있습니다. 값을 넣어주세요.`));
    window.scrollTo(0, 0);
    return;
  }
  flash(errBox(`'${f.label}' 칸이 비어 있습니다${section ? ` (${section.title})` : ""}. 칸으로 이동했으니 값을 넣어주세요.`));
  const details = input.closest("details");
  if (details) details.open = true;
  input.classList.add("field-missing");
  input.scrollIntoView({ block: "center", behavior: "smooth" });
  input.focus({ preventScroll: true });
}

function bindForm(el, farm, rerender) {
  const form = el.querySelector("#sv-form");
  form.addEventListener("input", (e) => { e.target.classList?.remove("field-missing"); touch(form, e.target.dataset?.key); setDirty(true); scheduleDraft(form); });
  form.addEventListener("change", () => { readInputs(form); refreshForm(form); });
  form.addEventListener("change", (e) => {
    touch(form, e.target.dataset?.key);
    setDirty(true);
    scheduleDraft(form);
    if (e.target.dataset.key === "region") {               // 지역을 바꾸면 그 지역 날씨로 채운다
      const wd = FORM.weather[e.target.value] || {};
      Object.entries(FORM.weather_fields).forEach(([k, wk]) => {
        const box = form.querySelector(`[data-key="${k}"]`);
        if (box) box.value = wd[wk] ?? "";
      });
      form.querySelector("#wx-inputs")?.classList.toggle("hidden", !wxManual(e.target.value));
      const hist = form.querySelector("#wx-history");
      if (hist) hist.innerHTML = weatherHistoryHtml(e.target.value);
    }
  });
  // 버튼 묶음은 화면을 다시 그리지 않고 제자리에서 색만 바꾼다 (펼친 칸·스크롤이 그대로 남게)
  form.querySelectorAll(".seg").forEach((b) => b.addEventListener("click", () => {
    const key = b.dataset.seg, val = b.dataset.val;
    let now;
    if (key.startsWith("feed:")) {                          // 급여수준: 같은 것을 또 누르면 지운다
      const [, stage, row] = key.split(":");
      now = st.values.feed_matrix[stage][row] === val ? "" : val;
      st.values.feed_matrix[stage][row] = now;
    } else {
      now = st.values[key] === val ? null : val;             // 같은 것을 또 누르면 미조사로 되돌린다
      st.values[key] = now;
      touch(form, key);
    }
    b.parentElement.querySelectorAll(".seg").forEach((x) => {
      const on = x.dataset.val === now;
      x.setAttribute("aria-pressed", on);
      x.classList.toggle("bg-brand", on); x.classList.toggle("text-white", on); x.classList.toggle("border-brand", on); x.classList.toggle("font-semibold", on);
      x.classList.toggle("bg-white", !on); x.classList.toggle("border-line", !on); x.classList.toggle("text-muted", !on);
    });
    refreshForm(form);
    setDirty(true);
    scheduleDraft(form);
  }));
  // '맞음': 옛 기본값을 농가에 확인했다 — 값은 그대로 두고 확인한 칸으로 남긴다
  form.querySelectorAll("[data-confirm]").forEach((b) => b.addEventListener("click", () => {
    touch(form, b.dataset.confirm);
    setDirty(true);
    scheduleDraft(form);
  }));
  el.querySelector("#sv-back").addEventListener("click", (e) => {
    if (st.dirty && !st.leaving) {                          // 확인 창은 쓰지 않고 버튼으로 한 번 더 묻는다
      st.leaving = true;
      e.target.textContent = "저장하지 않고 나가기";
      e.target.classList.add("text-neg", "border-neg");
      return;
    }
    clearTimeout(draftTimer);
    clearDraft(LS, st.farmId, st.meta?.id);               // '저장하지 않고 나가기'를 골랐으니 임시본도 버린다
    setDirty(false);
    Object.assign(st, { view: "list", visitId: null, values: null, meta: null });
    rerender();
    window.scrollTo(0, 0);
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (st.saving) return;
    readInputs(form);
    const missing = FORM.sections.flatMap((s) => s.fields).find((f) => f.kind === "date" && !st.values[f.key]);   // 날짜 말고는 비워도 된다(미조사)
    if (missing) { showMissing(form, missing); return; }
    const saveBtn = el.querySelector("#sv-save");
    const draftIds = [st.farmId, st.meta?.id];
    clearTimeout(draftTimer);
    writeDraft(LS, ...draftIds, st.values, Date.now(), touchedList());   // 저장이 실패(신호 끊김)해도 지금 값이 남게
    st.saving = true; saveBtn.disabled = true; saveBtn.textContent = "저장 중…";
    const payload = { values: { ...st.values, _touched: touchedList() } };
    try {
      const r = st.meta
        ? await api(`/api/farms/${farm.id}/visits/${st.meta.id}`, { method: "PUT", body: JSON.stringify(payload) })
        : await api(`/api/farms/${farm.id}/visits`, { method: "POST", body: JSON.stringify(payload) });
      clearDraft(LS, ...draftIds);                         // 서버에 들어갔으니 임시본은 지운다
      setDirty(false);
      const b = r.backup;
      flash(`<div class="rounded-xl border border-brand-line bg-brand-tint p-3 mb-3 text-sm"><b>${esc(r.farm)}</b> 농가 ${r.duplicate ? `${num(r.visit_number)}차 방문조사로 이미 저장돼 있어 새로 만들지 않았습니다.` : `${num(r.visit_number)}차 방문조사를 ${st.meta ? "고쳐" : ""} 저장했습니다.`}
        <div class="text-xs ${b.ok === false ? "text-neg" : "text-muted"} mt-1">${esc(b.message)}</div></div>`);
      Object.assign(st, { view: "list", visitId: null, values: null, meta: null });
      await rerender(true);
      window.scrollTo(0, 0);
    } catch (ex) {
      const why = ex.network || ex instanceof TypeError ? "서버에 연결하지 못했습니다(신호 확인)" : ex.message;   // 통신 실패(api.js 가 network 로 표시)는 짧은 문구로 보인다
      flash(errBox(`${why} — 입력한 내용은 이 기기에 임시 저장돼 있습니다. 신호가 잡히면 다시 저장하세요.`));
      window.scrollTo(0, 0);
    } finally {
      st.saving = false;
      if (saveBtn.isConnected) { saveBtn.disabled = false; saveBtn.textContent = `${st.meta ? "고친 내용 저장" : "방문조사 저장"}`; }
    }
  });
}

// ---------------------------------------------------------------- 묶음
export async function renderSurvey(el, { farm, farms, onPickFarm, onSaved = async () => {}, isCurrent = () => true }) {
  if (!farm) {
    el.innerHTML = card(`<h2 class="text-lg font-bold mb-1">2단계 · 현장방문조사</h2>
      <p class="text-sm text-muted mb-3">먼저 조사할 농가를 고르세요. (농가 목록에서 골라도 됩니다)</p>
      <div class="mb-4 rounded-xl border border-line bg-panel p-3">
        <p class="text-sm font-semibold mb-2">종이 조사표 (농가를 고르지 않고 빈 양식)</p>
        <div class="grid grid-cols-2 gap-2 sm:max-w-md">
          <a class="rounded-xl border border-line bg-white px-3 py-2 min-h-[44px] flex items-center justify-center text-sm font-semibold" href="/api/surveys/sheet">빈 양식 내려받기</a>
          <a class="rounded-xl border border-line bg-white px-3 py-2 min-h-[44px] flex items-center justify-center text-sm font-semibold" href="/api/surveys/sheet?inline=1" target="_blank" rel="noopener">빈 양식 열어 인쇄</a>
        </div>
      </div>
      <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">${farms.map((f) => `
        <button data-farm="${f.id}" class="pick w-full text-left rounded-xl border border-line bg-white p-3 hover:bg-panel active:bg-panel">
          <span class="font-semibold">${esc(f.name)}</span><span class="text-xs text-muted ml-2">${esc(f.region)} · 방문 ${num(f.visits)}회</span></button>`).join("")}</div>`);
    el.querySelectorAll(".pick").forEach((b) => b.addEventListener("click", () => onPickFarm(b.dataset.farm)));
    return;
  }
  if (st.farmId !== farm.id) {
    const old = el.querySelector("#sv-form");
    if (st.dirty && old) {                                 // 저장 안 한 조사표는 지우기 전에 임시본으로 — 그 농가로 돌아오면 '이어서 쓰기'
      flushDraft(old, st.farmId, st.meta?.id);
      toast("저장하지 않은 조사표를 임시 저장했습니다. 그 농가로 돌아가면 이어서 쓸 수 있습니다.");
    }
    setDirty(false);
    Object.assign(st, { farmId: farm.id, view: "list", visitId: null, values: null, meta: null });
  }

  const rerender = async (afterSave = false) => {
    if (afterSave) { await onSaved(); return; }               // 농가 목록(방문 수)까지 새로 받는다
    return renderSurvey(el, { farm, farms, onPickFarm, onSaved, isCurrent });
  };

  if (st.view === "form") {
    el.innerHTML = formView(farm);
    bindForm(el, farm, rerender);
    return;
  }

  el.innerHTML = '<p class="text-sm text-muted">불러오는 중…</p>';
  const [d, form] = await Promise.all([api(`/api/farms/${farm.id}/visits`), FORM ? Promise.resolve(FORM) : api("/api/surveys/form")]);
  FORM = form;
  if (!isCurrent()) return;
  el.innerHTML = listView(d);
  const open = async (values, meta, extra, legacy = null, touched = []) => {
    Object.assign(st, { view: "form", values, meta, extra, legacy: legacy || { zero: [], unchecked: [] },
      touched: Array.isArray(touched) ? new Set(touched) : null });
    setDirty(false);
    await rerender();
    window.scrollTo(0, 0);
  };
  const resume = async (key) => {
    try {
      if (key === "new") {
        const dr = readDraft(LS, farm.id, null);
        await open(dr ? mergeValues(structuredClone(d.blank.values), dr.values) : structuredClone(d.blank.values), null, false);
        if (dr) setDirty(true);
        return;
      }
      const dr = readDraft(LS, farm.id, Number(key));
      const v = await api(`/api/farms/${farm.id}/visits/${key}`);
      await open(dr ? mergeValues(v.values, dr.values) : v.values, v.visit, v.extra_keys.length > 0, v.legacy, dr ? dr.touched : []);
      if (dr) setDirty(true);
    } catch (ex) { flash(errBox(ex.message)); }
  };
  el.querySelector("#sv-new").addEventListener("click", () => resume("new"));
  el.querySelectorAll("[data-draft-resume]").forEach((b) => b.addEventListener("click", () => resume(b.dataset.draftResume)));
  el.querySelectorAll("[data-draft-discard]").forEach((b) => b.addEventListener("click", async () => {
    const k = b.dataset.draftDiscard;
    clearDraft(LS, farm.id, k === "new" ? null : Number(k));
    await rerender();
  }));
  el.querySelectorAll(".open").forEach((b) => b.addEventListener("click", async () => {
    try {
      const v = await api(`/api/farms/${farm.id}/visits/${b.dataset.visit}`);
      await open(v.values, v.visit, v.extra_keys.length > 0, v.legacy);
    } catch (ex) { flash(errBox(ex.message)); }
  }));
}
