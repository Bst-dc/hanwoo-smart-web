"""전국 한우 도체성적 평균 — 기존 앱(streamlit_app.py 3번 구역 NATIONAL_STATS)과 같은 규칙.

1. KOSIS 통계청 API(축산물품질평가원 등급판정통계)에서 **월별**(prdSe=M) 자료를 받아 연도별 평균을 만든다 (24시간 캐시).
   - 2011년까지는 연간, 2011년부터는 월별로만 집계되므로 연간(prdSe=Y)으로 부르면 2011년 이후를 받을 수 없다(2026-12-11 확인).
   - 도체중·근내지방(BMS)·등지방·등심면적은 월 평균을 **월 도축 두수로 가중**해 연 평균을 낸다. 등급 비율은 월별 판정 두수를 합쳐 계산한다.
   - 지난 연도는 12개월이 다 있어야 쓰고, 가장 최근 연도는 있는 달만으로 누계를 낸다(예: 2026년 1~10월).
   - 주의: 도체성적 표(DT_APGS_011 '상세분석')는 판정한 소 전체가 아니라 일부만 담는다(2025년 거세 약 23%, 암 약 12%).
     그래서 도체중·BMS·등심면적이 통계연보(판정 전체)보다 조금 높다. 등급 비율 표(DT_APGS_002)는 판정 전체 기준이다.
     KOSIS 에는 판정 전체의 도체성적 표가 없다. 사용자 결정(2026-12-14)으로 2023~2025 의 도체중·BMS·등지방·등심은
     통계연보 값(YEARBOOK)을 쓰고, 연보가 없는 해(2026 등)는 '마지막 연보 값 + 상세분석의 같은 기간 변화분'으로 추정한다.
2. 기본값(BASELINE): KOSIS 를 못 받을 때 쓰는 고정값. 2023~2025 도체성적은 연보, 2026 도체성적은 위 추정치, 등급은 2026-12-11 KOSIS 월별 값.
   출하월령은 KOSIS 표에 없어서 예전 고정값 그대로다(2026은 2025 값).

기존 앱은 KOSIS 호출이 실패해도 말없이 기본값으로 넘어갔다. 여기서는 실패 이유를 기록(logging)하고,
화면이 "지금 보이는 전국 평균이 기본값인지 KOSIS 최신값인지" 알 수 있게 source 를 돌려준다.
"""
import copy
import json
import logging
import threading
import time
import urllib.request
from datetime import datetime

from . import config

log = logging.getLogger("consulting.national")

# 통계연보(판정 전체) 도체성적. 사용자 결정(2026-12-14)으로 2023~2025 의 이 네 지표는 KOSIS 상세분석 값 대신 이것을 쓴다.
# KOSIS 상세분석 표는 판정한 소의 일부만 담아 도체중·등심·BMS 가 조금 높게 나온다.
# 연보가 없는 해(2026 등)는 '마지막 연보 값 + 상세분석의 변화분'으로 추정한다(사용자 결정 2026-12-14, merge 참고).
# 사용자가 확인해 준 값(KOSIS·연보 계산과 다를 때 최우선). 키: (성별, 지표, 연도)
# 축산물품질평가원 소도체분석센터 '우리농장성적'의 전국 행(2026 누계, 사용자 확인 2026-12-22). 키: (성별, 지표, 연도)
MANUAL = {
    ("거세", "도체중", 2026): 486.6,
    ("거세", "BMS", 2026): 6.5,
    ("거세", "등지방", 2026): 12.5,
    ("거세", "단면적", 2026): 103.6,
}

# 손으로 넣은 해가 몇 월까지의 누계인지 (2027-01 토론 결정). 적지 않은 해는 12월까지(한 해 전체)로 본다.
# 예: 7월에 2027년 1~6월 누계를 BASELINE·MANUAL 에 넣으면 THROUGH[2027] = 6. 화면은 '전국 2027년(6월까지)'으로 적는다.
# 운영: 전국 누계는 적어도 7월(상반기)과 연말 두 번 넣는다 — 넣기 전까지 기본 화면은 전국값이 있는 마지막 해로 비교한다(shipments.pick_default).
THROUGH: dict[int, int] = {}

YEARBOOK = {
    "거세": {
        "도체중": {2023: 467.0, 2024: 470.6, 2025: 478.1},
        "BMS": {2023: 6.2, 2024: 6.2, 2025: 6.3},
        "등지방": {2023: 12.7, 2024: 12.3, 2025: 12.4},
        "단면적": {2023: 97.7, 2024: 97.6, 2025: 100.3},
    },
    "암": {
        "도체중": {2023: 366.1, 2024: 371.0, 2025: 377.3},
        "BMS": {2023: 4.5, 2024: 4.6, 2025: 4.7},
        "등지방": {2023: 13.0, 2024: 12.7, 2025: 12.9},
        "단면적": {2023: 86.3, 2024: 87.2, 2025: 88.8},
    },
}

# 못 받을 때 쓰는 값. 2023~2025 도체성적은 YEARBOOK 과 같다. 2026 도체성적은 추정치(2025 연보 + KOSIS 상세분석 2025→2026 1~10월 변화분),
# 등급 비율은 2026-12-11 KOSIS 월별 자료(두수 가중 평균).
# 출하월령은 KOSIS 표에 없어 예전 고정값 그대로.
BASELINE = {
    "거세": {
        "도체중": {2023: 467.0, 2024: 470.6, 2025: 478.1, 2026: 486.6},
        "BMS": {2023: 6.2, 2024: 6.2, 2025: 6.3, 2026: 6.5},
        "등지방": {2023: 12.7, 2024: 12.3, 2025: 12.4, 2026: 12.5},
        "단면적": {2023: 97.7, 2024: 97.6, 2025: 100.3, 2026: 103.6},
        "출하월령": {2023: 31.1, 2024: 31.6, 2025: 31.7, 2026: 31.7},
        "grade_quality": {
            2023: {"1++": 39.1, "1+": 30.0, "1": 22.1, "2": 7.9, "3": 0.8, "1+이상": 69.1},
            2024: {"1++": 39.1, "1+": 29.8, "1": 22.1, "2": 8.2, "3": 0.8, "1+이상": 68.9},
            2025: {"1++": 41.5, "1+": 29.9, "1": 20.7, "2": 7.1, "3": 0.8, "1+이상": 71.3},
            2026: {"1++": 46.2, "1+": 28.4, "1": 18.6, "2": 6.0, "3": 0.7, "1+이상": 74.7},
        },
        "grade_yield": {
            2023: {"A": 29.3, "B": 50.9, "C": 19.7},
            2024: {"A": 32.2, "B": 49.0, "C": 18.8},
            2025: {"A": 33.6, "B": 49.6, "C": 16.7},
            2026: {"A": 34.1, "B": 49.8, "C": 16.0},
        },
    },
    "암": {
        "도체중": {2023: 366.1, 2024: 371.0, 2025: 377.3, 2026: 383.7},
        "BMS": {2023: 4.5, 2024: 4.6, 2025: 4.7, 2026: 4.7},
        "등지방": {2023: 13.0, 2024: 12.7, 2025: 12.9, 2026: 13.1},
        "단면적": {2023: 86.3, 2024: 87.2, 2025: 88.8, 2026: 90.0},
        "출하월령": {2023: 55.7, 2024: 53.4, 2025: 53.2, 2026: 53.2},
        "grade_quality": {
            2023: {"1++": 12.2, "1+": 19.9, "1": 27.2, "2": 26.2, "3": 14.2, "1+이상": 32.1},
            2024: {"1++": 14.7, "1+": 20.7, "1": 27.5, "2": 24.6, "3": 12.2, "1+이상": 35.4},
            2025: {"1++": 15.4, "1+": 21.5, "1": 27.4, "2": 23.7, "3": 11.7, "1+이상": 36.9},
            2026: {"1++": 16.8, "1+": 22.0, "1": 28.2, "2": 22.4, "3": 10.4, "1+이상": 38.8},
        },
        "grade_yield": {
            2023: {"A": 26.6, "B": 52.6, "C": 20.4},
            2024: {"A": 28.7, "B": 51.3, "C": 19.6},
            2025: {"A": 29.1, "B": 51.3, "C": 19.2},
            2026: {"A": 31.0, "B": 50.2, "C": 18.6},
        },
    },
}


# ---------- KOSIS 응답 해석 (외부 호출과 분리해서 시험할 수 있게 순수 함수로 둔다) ----------
GENDERS = ("거세", "암", "수")


def _period(row) -> str:
    """PRD_DE 글자. 연간 'YYYY' 또는 월별 'YYYYMM' 이 아니면 빈 글자."""
    prd = str(row.get("PRD_DE") or "").strip()
    return prd if prd.isdigit() and len(prd) in (4, 6) else ""


def _usable_years(months_by_year: dict, latest_year: int) -> set:
    """월별 자료에서 쓸 연도: 12개월이 다 있는 해 + 가장 최근 해(있는 달만으로 누계)."""
    return {y for y, ms in months_by_year.items() if len(ms) >= 12 or y == latest_year}


def parse_detail(rows) -> dict:
    """도체성적 상세(도체중·근내지방·등지방·등심면적 + 두수) 행 → {성별: {지표: {연도: 값}}}

    연간 행(PRD_DE=YYYY)은 그대로 쓰고, 월별 행(YYYYMM)은 월 평균을 **월 도축 두수로 가중**해 연 평균을 낸다.
    """
    out = {g: {} for g in GENDERS}
    metric_map = {"도체중": "도체중", "근내지방": "BMS", "등지방": "등지방", "등심면적": "단면적"}
    monthly: dict = {g: {} for g in GENDERS}                   # 성별 → {YYYYMM: {"두수": n, 지표: 값}}
    for row in rows:
        if row.get("C1_NM") != "한우":
            continue
        gender, prd, metric = row.get("C2_NM"), _period(row), row.get("C3_NM")
        if gender not in out or not prd:
            continue
        try:
            val = float(row.get("DT"))
        except (TypeError, ValueError):
            continue
        if len(prd) == 4:                                       # 연간 행
            if metric in metric_map:
                out[gender].setdefault(metric_map[metric], {})[int(prd)] = round(val, 1)
        elif metric == "두수":
            monthly[gender].setdefault(prd, {})["두수"] = val
        elif metric in metric_map:
            monthly[gender].setdefault(prd, {})[metric_map[metric]] = val
    all_years = {int(m[:4]) for g in monthly.values() for m in g}
    if all_years:
        latest = max(all_years)
        for gender, months in monthly.items():
            by_year: dict = {}
            for m in months:
                by_year.setdefault(int(m[:4]), []).append(m)
            for year in _usable_years(by_year, latest):
                for metric in metric_map.values():
                    num = den = 0.0
                    for m in by_year[year]:
                        v, heads = months[m].get(metric), months[m].get("두수")
                        if v is None or not heads or heads <= 0:
                            continue
                        num += v * heads
                        den += heads
                    if den > 0:
                        out[gender].setdefault(metric, {})[year] = round(num / den, 1)
    return out


def parse_grades(rows) -> dict:
    """등급별 판정 두수 행 → {성별: {"grade_quality": {연도: {...}}, "grade_yield": {연도: {...}}}}

    연간(YYYY)·월별(YYYYMM) 행을 받는다. 같은 연도의 두수를 모두 합쳐 출현율(%)을 낸다. 월별은 지난 연도는 12개월이 다 있어야 쓴다.
    """
    counts: dict = {}
    months_seen: dict = {g: {} for g in GENDERS}                # 성별 → {연도: {달}} (월별 행만)
    for row in rows:
        if row.get("C1_NM") != "한우":
            continue
        gender, prd = row.get("C2_NM"), _period(row)
        if gender not in GENDERS or not prd:
            continue
        try:
            val = float(row.get("DT"))
        except (TypeError, ValueError):
            continue
        year = int(prd[:4])
        if len(prd) == 6:
            months_seen[gender].setdefault(year, set()).add(prd)
        grade = row.get("C3_NM") or ""
        by_gender = counts.setdefault(year, {g: {} for g in GENDERS})[gender]
        if grade == "전체":
            by_gender["total"] = by_gender.get("total", 0) + val
        elif len(grade) >= 2 and grade not in ("등외", "D"):
            q_grade, y_grade = grade[:-1], grade[-1]            # "1++A" → "1++", "A"
            by_gender[q_grade] = by_gender.get(q_grade, 0) + val
            by_gender[y_grade] = by_gender.get(y_grade, 0) + val

    latest_monthly = max((y for g in months_seen.values() for y in g), default=None)
    out = {g: {} for g in GENDERS}
    for year, genders in counts.items():
        for gender, c in genders.items():
            monthly = months_seen[gender].get(year)
            if monthly is not None and not (len(monthly) >= 12 or year == latest_monthly):
                continue                                         # 12개월이 안 되는 지난 연도는 쓰지 않는다
            total = c.get("total", 0)
            if total <= 0:
                continue
            gq = {q: round(c.get(q, 0) / total * 100, 1) for q in ["1++", "1+", "1", "2", "3"]}
            gq["1+이상"] = round((c.get("1++", 0) + c.get("1+", 0)) / total * 100, 1)
            out[gender].setdefault("grade_quality", {})[year] = gq
            out[gender].setdefault("grade_yield", {})[year] = {y: round(c.get(y, 0) / total * 100, 1) for y in ["A", "B", "C"]}
    return out


def merge(baseline: dict, live: dict | None) -> dict:
    """기본값 위에 KOSIS 값을 덮어쓰고(같은 연도) 없는 지표는 추가한 새 사본을 돌려준다. (거세 2026 BMS 수동 보정 6.5 는 KOSIS 실제 6.6 을 받게 되어 없앴다.)"""
    merged = copy.deepcopy(baseline)
    for gender, metrics in (live or {}).items():
        if gender not in merged:
            continue
        for metric, years_data in metrics.items():
            if metric in merged[gender]:
                merged[gender][metric].update(years_data)
            else:
                merged[gender][metric] = years_data
    for gender, metrics in YEARBOOK.items():
        for metric, book in metrics.items():
            target = merged.setdefault(gender, {}).setdefault(metric, {})
            target.update(book)                                     # 연보가 있는 해는 연보가 이긴다
            # 연보 뒤의 해: 마지막 연보 값 + KOSIS 상세분석의 (그 해 − 마지막 연보 해) 변화분. 상세분석은 일부 표본이라
            # 수준은 높게 나오지만 해마다의 변화는 쓸 만하다. KOSIS 에 두 해가 다 없으면 기본값(추정치)을 그대로 둔다.
            last = max(book)
            kosis = (live or {}).get(gender, {}).get(metric, {})
            for year, val in kosis.items():
                if year <= last:
                    continue
                if last in kosis:
                    target[year] = round(book[last] + (val - kosis[last]), 1)
                elif year in baseline.get(gender, {}).get(metric, {}):
                    target[year] = baseline[gender][metric][year]   # 상세분석 값을 그대로 두지 않는다
                else:
                    target.pop(year, None)
    # 2026 거세 도체성적은 축산물품질평가원 소도체분석센터 값(MANUAL)이다. KOSIS 상세분석·추정과 달라 마지막에 덮어쓴다.
    for (gender, metric, year), val in MANUAL.items():
        merged.setdefault(gender, {}).setdefault(metric, {})[year] = val
    return merged


# ---------- KOSIS 호출 ----------
_KOSIS_URL = ("https://kosis.kr/openapi/Param/statisticsParameterData.do?method=getList&apiKey={key}&itmId={item}"
              "&objL1=ALL&objL2=ALL&objL3=ALL&objL4=&objL5=&objL6=&objL7=&objL8=&format=json&jsonVD=Y&prdSe=M&newEstPrdCnt={cnt}"
              "&outputFields=TBL_NM+OBJ_NM+NM+ITM_NM+UNIT_NM+PRD_SE+PRD_DE+LST_CHN_DE+&orgId=323&tblId={tbl}")
MONTHS = 60          # 최근 60개월(5년)을 받아 연도별로 모은다
KOSIS_TIMEOUT = 15   # 월별 60개월 응답은 연간보다 크다(정상은 두 표 합쳐 4~5초). 느릴 때 요청이 오래 붙잡히지 않게 15초에서 끊는다


def _get_json(url: str):
    with urllib.request.urlopen(url, timeout=KOSIS_TIMEOUT) as res:
        return json.loads(res.read().decode("utf-8"))


def fetch_live(key: str) -> tuple[dict, list[str]]:
    """KOSIS 에서 월별 두 표를 받아 {성별: {지표: ...}} 로 돌려준다. 실패한 부분은 빼고 이유를 목록으로 같이 돌려준다."""
    live: dict = {}
    problems: list[str] = []
    for label, item, tbl, parser in (("도체성적 상세", "13103112721T1+", "DT_APGS_011", parse_detail),
                                     ("등급 판정 두수", "13103112713T1+", "DT_APGS_002", parse_grades)):
        try:
            rows = _get_json(_KOSIS_URL.format(key=key, item=item, tbl=tbl, cnt=MONTHS))
            if not isinstance(rows, list):
                raise ValueError(f"예상과 다른 응답: {str(rows)[:120]}")      # 키 오류 등은 {"err": ...} 로 온다
            parsed = parser(rows)
            if not any(parsed.get(g) for g in GENDERS):
                raise ValueError("한우 거세·암 행이 하나도 없음")
            for gender, metrics in parsed.items():
                live.setdefault(gender, {}).update(metrics)
        except Exception as e:  # noqa: BLE001 — 외부 서비스 오류는 화면을 막지 않고 기본값으로 넘어가되 이유를 남긴다
            problems.append(f"{label}: {type(e).__name__}: {str(e).replace(key, '***')}")      # 키가 주소에 있어 오류 글에서 지운다
            log.warning("KOSIS %s 호출 실패 — 기본값을 씁니다: %s", label, type(e).__name__)
    return live, problems


# ---------- 24시간 캐시 ----------
CACHE_SECONDS = 24 * 60 * 60
# 사용자 결정(2026-12-23): 전국 평균은 BASELINE·YEARBOOK·MANUAL 에 저장된 값만 쓴다(KOSIS 를 부르지 않는다).
# 배포 직후·24시간마다 KOSIS 를 받느라 첫 화면이 5~7초 걸렸다. 새 값은 BASELINE 에 손으로 넣는다.
# True 로 바꾸면 예전처럼 KOSIS 월별 자료를 받아 BASELINE 과 합친다.
LIVE_KOSIS = False
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "stats": None, "source": None}


def get() -> tuple[dict, dict]:
    """(전국 통계, 출처 정보). 출처: {"kosis": "live" | "partial" | "baseline", "problems": [...]}"""
    now = time.time()
    with _lock:
        if _cache["stats"] is not None and now - _cache["at"] < CACHE_SECONDS:
            return _cache["stats"], _cache["source"]
        key = config.secret("KOSIS_API_KEY") if LIVE_KOSIS else None
        if not LIVE_KOSIS:
            stats, source = merge(BASELINE, None), {"kosis": "fixed", "problems": []}
        elif not key:
            log.warning("KOSIS_API_KEY 가 없어 전국 평균은 기본값만 씁니다.")
            stats, source = merge(BASELINE, None), {"kosis": "baseline", "problems": ["KOSIS_API_KEY 없음"]}
        else:
            live, problems = fetch_live(key)
            state = "baseline" if not live else ("partial" if problems else "live")
            stats, source = merge(BASELINE, live), {"kosis": state, "problems": problems}
        # 실패(baseline)는 오래 붙잡지 않고 10분 뒤 다시 시도한다
        source["estimated_years"] = estimated_years(stats)
        source["estimated"] = {g: estimated_years(stats, g) for g in YEARBOOK}     # 성별마다 (거세 2026 은 확인값 MANUAL 이라 추정이 아니다)
        source["through"] = {str(y): m for y, m in THROUGH.items() if m < 12}        # 한 해 전체가 아닌 해: {연도: 마지막 달}
        _cache.update(at=now - (CACHE_SECONDS - 600 if source["kosis"] == "baseline" else 0), stats=stats, source=source)
        return stats, source


def estimated_years(stats: dict, gender: str | None = None) -> list[int]:
    """도체성적이 추정치인 해(마지막 연보 해보다 뒤이고, 확인값 MANUAL 로 덮지 않은 지표가 있는 해). 화면이 '추정'이라고 표시하는 데 쓴다.
    gender 를 주면 그 성별만."""
    last = max(y for metrics in YEARBOOK.values() for book in metrics.values() for y in book)
    years = {y for g in YEARBOOK if gender in (None, g) for m in YEARBOOK[g] for y in stats.get(g, {}).get(m, {})
             if isinstance(y, int) and y > last and (g, m, y) not in MANUAL}
    return sorted(years)


def latest_year(stats: dict, gender: str, metric: str = "도체중"):
    """전국 통계에서 해당 성별·지표의 가장 최근 연도(올해 이하). 없으면 None"""
    years = [y for y in stats.get(gender, {}).get(metric, {}) if isinstance(y, int) and y <= datetime.now().year]
    return max(years) if years else None
