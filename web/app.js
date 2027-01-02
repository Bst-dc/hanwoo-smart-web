// 한우 스마트 컨설팅 화면 — 로그인, 농가 선택(왼쪽 사이드바, 좁은 화면은 위쪽 단추), 메뉴 전환(본문 위 탭)을 맡고 각 화면은 pages/*.js 가 그린다.
//   #/dashboard  #/shipment  #/survey  #/report  #/data
import { api, card, esc, state, store, toast } from "./api.js?v=db1da54517";
import { destroyCharts } from "./charts.js?v=db1da54517";
import { initFarmPicker, renderFarmPicker } from "./farmpicker.js?v=db1da54517";
import { renderDashboard } from "./pages/dashboard.js?v=db1da54517";
import { renderData } from "./pages/data.js?v=db1da54517";
import { renderKpi } from "./pages/kpi.js?v=db1da54517";
import { renderShipment } from "./pages/shipment.js?v=db1da54517";
import { renderReport } from "./pages/report.js?v=db1da54517";
import { renderSurvey } from "./pages/survey.js?v=db1da54517";

// ---------- 메뉴 ----------
// render 가 없는 메뉴는 아직 옮기는 중이다 (기존 Streamlit 앱에서 쓴다).
const TABS = [
  { id: "dashboard", label: "종합 현황", title: "종합 현황 대시보드" },
  { id: "shipment", label: "출하성적 비교", title: "1단계 · 출하성적 비교분석" },
  { id: "survey", label: "현장조사", title: "2단계 · 현장방문조사" },
  { id: "report", label: "AI 리포트", title: "3단계 · AI 리포트" },
  { id: "kpi", label: "컨설팅 KPI", title: "농가 컨설팅 KPI 보고서" },
  { id: "data", label: "데이터 관리", title: "데이터 관리 · 백업" },
];

const currentTab = () => TABS.find((t) => `#/${t.id}` === location.hash) || TABS[0];

function renderTabs() {
  const cur = currentTab();
  document.getElementById("tabs").innerHTML = TABS.map((t, i) =>
    // 12-15 s1: 개량KPN 메뉴처럼 항목 앞에 번호 동그라미(순서 1~5). 메뉴 글자는 짧게(단계 이름은 화면 제목 title 에 그대로)
    `<a role="tab" class="tab shrink-0 whitespace-nowrap px-4 py-2.5 text-sm border-b-2 border-transparent text-muted hover:text-ink" href="#/${t.id}" aria-selected="${t.id === cur.id}"><span class="tab-num" aria-hidden="true">${i + 1}</span><span class="tab-title">${esc(t.label)}</span></a>`).join("");
}

// ---------- 농가 선택 ----------
function renderFarmSelect() {
  renderFarmPicker();
}

function selectFarm(id) {
  state.farmId = id ? Number(id) : null;
  store.set("farmId", state.farmId ?? "");
  document.getElementById("flash").innerHTML = "";
  renderFarmSelect();
  renderPage();
}

async function loadFarms() {
  state.farms = (await api("/api/farms")).farms;
  const saved = Number(store.get("farmId"));
  state.farmId = state.farms.some((f) => f.id === saved) ? saved : null;
}

// ---------- 화면 그리기 ----------
const pageEl = () => document.getElementById("page");

function pending(tab) {
  return card(`<h2 class="text-lg font-bold mb-2">${esc(tab.title)}</h2>
    <p class="text-muted text-sm">이 화면은 아직 옮기는 중입니다. 기존 앱(consulting 주소)에서 사용하세요.</p>`);
}

let renderToken = 0;
async function renderPage() {
  const token = ++renderToken;       // 느린 화면이 늦게 도착해 새 화면을 덮어쓰지 않게 한다
  renderTabs();
  const tab = currentTab();
  const el = pageEl();
  try {
    destroyCharts();                  // 다른 화면으로 가면 이전 차트를 정리한다
    const isCurrent = () => token === renderToken;
    const onPickFarm = (id) => {
      selectFarm(id);
      toast(`${state.farms.find((f) => f.id === state.farmId).name} 선택`);
    };
    const farm = state.farms.find((f) => f.id === state.farmId) || null;
    // 성적을 저장하면 농가 목록의 두수가 바뀌므로 목록부터 다시 받는다
    const onSaved = async () => { await loadFarms(); renderFarmSelect(); await renderPage(); };
    if (tab.id === "dashboard") await renderDashboard(el, { farms: state.farms, farmId: state.farmId, isCurrent, onPickFarm });
    else if (tab.id === "shipment") await renderShipment(el, { farm, farms: state.farms, isCurrent, onPickFarm, onSaved });
    else if (tab.id === "survey") await renderSurvey(el, { farm, farms: state.farms, isCurrent, onPickFarm, onSaved });
    else if (tab.id === "report") await renderReport(el, { farm, farms: state.farms, isCurrent, onPickFarm });
    else if (tab.id === "kpi") await renderKpi(el, { farms: state.farms, farmId: state.farmId, isCurrent, onPickFarm });
    else if (tab.id === "data") await renderData(el, { farm, farms: state.farms, isCurrent, onPickFarm, onSaved });
    else el.innerHTML = pending(tab);
  } catch (e) {
    if (token === renderToken) {
      // 오류만 남기고 끝내지 않는다 — 폰으로 현장에서 쓰다 통신이 끊겨도 같은 화면을 바로 다시 불러올 수 있게 한다.
      el.innerHTML = `<div role="alert" class="rounded-xl border border-neg/40 bg-white p-4 text-sm">
        <p class="text-neg">${esc(e.message)}</p>
        <button type="button" id="retry-page" class="mt-3 rounded-lg bg-brand text-white px-4 py-2 min-h-[44px] text-sm font-semibold">다시 시도</button></div>`;
      el.querySelector("#retry-page").addEventListener("click", () => renderPage());
    }
  }
}

// ---------- 로그인 ----------
function showLogin() {
  document.getElementById("app").classList.add("hidden");
  document.getElementById("login").classList.remove("hidden");
  document.getElementById("logout").classList.add("hidden");      // 로그아웃 단추는 머리글에 있어 따로 숨긴다
  document.getElementById("login-pw").focus();
}

async function showApp(status) {
  await loadFarms();                 // 먼저 받는다 — 신호가 약해 실패하면 지금 화면에 오류를 보이고 빈 화면으로 두지 않는다
  document.getElementById("login").classList.add("hidden");
  document.getElementById("app").classList.remove("hidden");
  document.getElementById("logout").classList.toggle("hidden", !status.password_required);
  renderFarmSelect();
  await renderPage();
}

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("login-pw");
  const err = document.getElementById("login-error");
  err.classList.add("hidden");
  try {
    const s = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ password: input.value }) });
    input.value = "";
    await showApp(s);
  } catch (ex) {
    err.textContent = ex.message;
    err.classList.remove("hidden");
  }
});

document.getElementById("logout").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" });
  location.hash = "#/dashboard";
  showLogin();
});

initFarmPicker({ onSelect: selectFarm });
state.onUnauthorized = showLogin;
window.addEventListener("hashchange", () => { document.getElementById("flash").innerHTML = ""; renderPage(); });

// 처음 열 때 통신이 끊기면(축사 등) 로그인 창도 본문도 숨은 빈 화면이 되지 않게, 오류와 '다시 시도'를 보인다.
function bootError(e, retry) {
  let box = document.getElementById("boot-error");
  if (!box) {
    box = document.createElement("div");
    box.id = "boot-error";
    box.setAttribute("role", "alert");
    box.className = "max-w-md mx-4 sm:mx-auto mt-10 rounded-xl border border-neg/40 bg-white p-4 text-sm";
    document.body.appendChild(box);
  }
  box.innerHTML = `<p class="text-neg">${esc(e.message)}</p>
    <button type="button" class="mt-3 rounded-lg bg-brand text-white px-4 py-2 min-h-[44px] text-sm font-semibold">다시 시도</button>`;
  box.querySelector("button").addEventListener("click", () => { box.remove(); retry(); });
}

(async function start() {
  try {
    const s = await api("/api/auth/status");
    if (s.logged_in) await showApp(s);
    else showLogin();
  } catch (e) {
    bootError(e, start);
  }
})();
