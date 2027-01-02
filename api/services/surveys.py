"""2단계 · 현장방문조사 — 방문 목록, 조사표 읽기·새로 쓰기·고치기.

조사표는 field_surveys.survey_data 에 JSON 으로 들어 있다. 항목 이름(키)·선택지·새 조사표 기본값은
기존 앱(streamlit_app.py 메뉴 3)과 같다. 양식은 여기 FORM 한 곳에만 적고, 화면은 /api/surveys/form 을 받아 그린다.

기존 앱과 같은 저장 규칙:
- 고칠 때 저장된 값이 선택지에 없으면(예: 빈 칸 '') 화면은 '선택 안 함'으로 열고, 그대로 저장하면 원래 값을 지킨다.
- 양식에 없는 기존 키(엑셀에서 옮긴 _extra 등)는 지우지 않는다: {**기존, **새 값}.
- 날씨 칸은 저장된 값이 0·빈 값이면 지역의 기본 날씨로 채워 보여 준다.
- 새 방문은 그 농가의 마지막 회차 + 1, visits 와 field_surveys 를 함께 넣는다. 고치면 visits 의 날짜·조사자도 고친다.

2026-12-28 부터 다른 점 — 안 적은 칸을 사실처럼 저장하지 않는다:
- 새 조사표는 조사자·조사일자·농가 이름·번호·지역만 채우고 나머지는 모두 '미조사'(빈칸)로 연다.
  예전에는 0·'적정'·'무혈' 같은 기본값이 저장돼, 적지 않은 칸을 AI 리포트가 사실로 읽었다(폐사율 0 이 23건 중 23건).
- 숫자 칸의 빈칸은 None 으로 저장한다. 0 은 정말 0 일 때만 적는다. 새 양식으로 쓴 조사표에는 _form 표시를 남긴다
  (표시가 없는 예전 조사표의 0 은 미조사일 수 있다 — report_data.survey_for_prompt).
- 사육형태에 맞지 않는 칸(hide_for)은 화면에서 감추고, 새 조사표에는 저장하지 않는다.
"""
import json
import logging
import math
from datetime import date

log = logging.getLogger("consulting.surveys")

# 지역 날씨 — 값은 기상청 ASOS 일자료 통계(weather_history.py, 만드는 법은 build_weather_history.py).
#   조사표에 자동 기록되는 기준값 = 자료의 '가장 최근 해'(연말이 지나 자료를 새로 만들면 저절로 한 해씩 밀린다).
#   지점이 없는 시군은 가까운 관측소 값을 준용한다 (아래 출처 문구).
from .weather_history import BY_YEAR as WEATHER_BY_YEAR, YEARS as WEATHER_YEARS
WEATHER_YEAR = WEATHER_YEARS[-1]
WEATHER_SOURCES = {
    '대구': '대구 관측소 (직접)',
    '경산': '인접 대구 관측소 값 준용',
    '영천': '영천 관측소 (직접)',
    '구미': '구미 관측소 (직접)',
    '군위': '인접 의성 관측소 값 준용',
    '청도': '인접 밀양 관측소 값 준용',
    '고령': '인접 합천 관측소 값 준용',
    '성주': '인접 구미 관측소 값 준용',
    '합천': '합천 관측소 (직접)',
    '창녕': '인접 밀양 관측소 값 준용',
    '경주': '경주 관측소 (직접)',
    '의성': '의성 관측소 (직접)',
    '청송': '청송 관측소 (직접)',
    '안동': '안동 관측소 (직접)',
    '김천': '인접 구미 관측소 값 준용',
    '칠곡': '인접 구미 관측소 값 준용',
}
WEATHER = {r: {**WEATHER_BY_YEAR[WEATHER_YEAR][r], 'source': src} for r, src in WEATHER_SOURCES.items()}
REGIONS = list(WEATHER) + ['기타']

# 최근 3년 비교표 (읽기 전용 참고용 — 입력칸·저장 값과 무관). 연도는 weather_history.YEARS (위).
HISTORY_KEYS = ['avgTemp', 'highTemp', 'lowTemp', 'precip', 'humid', 'wind']


def weather_history() -> dict:
    """{지역: {연도: {값…} 또는 None}} — 값이 아직 없는 해는 None."""
    out = {}
    for region, cur in WEATHER.items():
        row = {}
        for y in WEATHER_YEARS:
            v = (WEATHER_BY_YEAR.get(y) or {}).get(region)
            row[str(y)] = {k: v.get(k) for k in HISTORY_KEYS} if v else None
        out[region] = row
    return out


# 날씨 칸 → WEATHER 의 키
WEATHER_FIELDS = {'dailyAvgTemp': 'avgTemp', 'highTemp': 'highTemp', 'lowTemp': 'lowTemp',
                  'annualPrecip': 'precip', 'avgWindSpeed': 'wind', 'avgHumidity': 'humid'}

FEED_STAGES = ['송아지', '육성우', '비육전기', '비육후기', '번식우']
FEED_ROWS = ['배합사료 품목', '배합사료 급여수준', '조사료 품목', '조사료 급여수준', '첨가제 품목', '첨가제 급여수준']
FEED_LEVELS = ['낮음', '적정', '높음']

PEN_SIZE = ["5X10", "4X8", "3X6", "운동장", "계류", "기타"]
DENSITY = ["높음", "적정", "낮음"]
FORM_VERSION = 2                       # 빈칸을 '미조사'로 저장하는 양식
FORM_KEY = "_form"
FATTEN_ONLY = ["비육전문(거)", "비육전문(암)", "비육전문(거,암)"]   # 번식 칸을 감출 사육형태
BREED_ONLY = ["암소번식"]                                          # 비육 칸을 감출 사육형태
YES_NO = ["여", "부"]
YES_NO2 = ["예", "아니오"]
DEFAULT_INVESTIGATOR = "컨설턴트 배성태"   # 기존 앱과 같은 기본값


def _f(key, label, kind, default=None, options=None, **extra):
    """항목 하나. kind: text | date | select | radio | int | float | textarea | feed"""
    d = {"key": key, "label": label, "kind": kind, "default": default}
    if options is not None:
        d["options"] = options
    d.update(extra)
    return d


# 양식 — 기존 앱의 순서·이름·선택지. 기본값은 비운다(None = 미조사). hide_for 는 그 사육형태일 때 감추는 칸
FORM = [
    {"title": "1. 조사 기본정보", "open": True, "fields": [
        _f("investigator", "조사자 성명", "text", DEFAULT_INVESTIGATOR),
        _f("visitDate", "조사일자", "date", None),
        _f("memberName", "조합원명", "text", ""),
        _f("memberId", "조합원번호", "text", ""),
        _f("region", "지역", "select", None, REGIONS, hint="농가에 등록된 지역입니다. 고르면 아래 날씨 정보가 그 지역 값으로 자동 기록됩니다"),
        _f("farmType", "전업여부", "radio", None, ["전업", "겸업"]),
        _f("breedingType", "사육형태", "select", None, ["일관사육", "암소번식", "비육전문(거)", "비육전문(암)", "비육전문(거,암)"],
           hint="고르면 이 농가에 해당 없는 칸(번식 또는 비육)은 숨겨집니다"),
        _f("bizGoal", "🎯 농가 경영 목표 (출하 전략)", "select", None,
           ["28개월 조기출하(회전율 최우선)", "30개월 이상 장기비육(육질 투플러스 최우선)", "복합"]),
    ]},
    {"title": f"2. 날씨 정보 ({WEATHER_YEAR}년 기준)", "open": True, "fields": [
        _f("dailyAvgTemp", "연평균기온 (℃)", "float", None),
        _f("highTemp", "최고기온 (℃)", "float", None),
        _f("lowTemp", "최저기온 (℃)", "float", None),
        _f("annualPrecip", "평균강수량 (연간) (mm)", "float", None),
        _f("avgWindSpeed", "평균풍속 (m/s)", "float", None),
        _f("avgHumidity", "평균상대습도 (%)", "float", None),
    ]},
    {"title": "3. 핵심 점검 (출하성적과 함께 볼 항목)", "open": True, "fields": [
        _f("finisherFeedKg", "비육후기 배합사료량 (한 마리, 하루)", "radio", None, ["8kg 미만", "8~10kg", "10kg 초과", "제한 없이 급여"], hide_for=BREED_ONLY),
        _f("finisherForage", "비육후기 조사료", "radio", None, ["볏짚 위주", "건초 위주(라이그라스·티모시 등)", "볏짚과 건초 섞음", "거의 안 줌"], hide_for=BREED_ONLY),
        _f("ventilation", "환기·송풍팬", "radio", None, ["좋음(팬 충분)", "보통(팬 있으나 부족)", "나쁨(팬 없음·공기 정체)"]),
        _f("headsPerPen", "비육우방 한 칸 두수", "radio", None, ["4두 이하", "5~6두", "7두 이상"], hide_for=BREED_ONLY),
        _f("calfSource", "밑소 구입처", "radio", None, ["자가생산", "고정 농가", "우시장", "섞여 있음"], hide_for=BREED_ONLY),
        _f("ultrasound", "출하 전 초음파 선별", "radio", None, ["함", "가끔", "안 함"], hide_for=BREED_ONLY),
    ]},
    {"title": "4. 축산 사육환경", "open": False, "fields": [
        _f("fatteningPenSize", "비육우방 크기", "select", None, PEN_SIZE, hide_for=BREED_ONLY),
        _f("fatteningPenDensity", "비육우방 밀도", "select", None, DENSITY, hide_for=BREED_ONLY),
        _f("breedingPenSize", "번식우방 크기", "select", None, PEN_SIZE, hide_for=FATTEN_ONLY),
        _f("breedingPenDensity", "번식우방 밀도", "select", None, DENSITY, hide_for=FATTEN_ONLY),
        _f("calfPenSize", "송아지우방 크기", "select", None, PEN_SIZE),
        _f("calfPenDensity", "송아지우방 밀도", "select", None, DENSITY),
        _f("bulkBin", "벌크빈", "radio", None, YES_NO),
        _f("autoFeeder", "자동급이시설", "radio", None, YES_NO),
        _f("tmr", "TMR 급여", "radio", None, YES_NO),
        _f("selfMix", "자가배합", "radio", None, YES_NO),
        _f("castrationAge", "거세시기 (개월)", "int", None),
        _f("castrationMethod", "거세방법", "radio", None, ["무혈", "유혈"]),
        _f("floorCondition", "축사바닥", "select", None, ["우수", "양호", "미흡"]),
        _f("dewormingCount", "정기구충 (회/년)", "int", None),
        _f("waterQuality", "💧 음수(물) 관리 실태", "select", None, ["매우 청결", "보통", "불량(이끼, 분변 오염 등)"]),
        _f("manureScore", "💩 소 분변 상태", "select", None, ["과도하게 묽음", "적정(모양 유지)", "과도하게 단단함"]),
        _f("troughCleaning", "🍽️ 사조(밥통) 매일 청소 및 잔량 폐기", "radio", None, YES_NO2),
    ]},
    {"title": "5. 사료급여", "open": False, "fields": [
        _f("feedOrder", "급여순서", "text", "", placeholder="예: 조사료 → 배합사료"),
        _f("feedFrequency", "급여횟수 (회/일)", "int", None),
        _f("forageQuality", "🌾 조사료의 품질(질) 평가", "select", None,
           ["우수(알팔파, 티모시 등 수입산 위주)", "보통(볏짚/라이그라스 혼합)", "미흡(수분 과다, 곰팡이 관찰)"]),
        _f("feed_matrix", "단계별 사료 품목·급여수준", "feed", None),
    ]},
    {"title": "6. 사육두수 현황", "open": False, "fields": [
        _f("countCow", "번식우(암소) (두)", "int", None, hide_for=FATTEN_ONLY),
        _f("countSteer", "거세우 (두)", "int", None, hide_for=BREED_ONLY),
        _f("countGrowing", "육성우 (두)", "int", None),
        _f("countCalf", "송아지 (두)", "int", None),
        _f("countOptimal", "적정 사육두수 (두)", "int", None),
    ]},
    {"title": "7. 번식관리 · 질병예방 · 특이사항", "open": False, "fields": [
        _f("aiMethod", "인공수정 방법", "radio", None, ["자가 수정", "수정사 의뢰"], hide_for=FATTEN_ONLY),
        _f("calvingInterval", "평균 분만간격 (개월)", "float", None, placeholder="예: 12.5", hide_for=FATTEN_ONLY),
        _f("mortalityRate", "최근 1년 폐사율 (%)", "float", None, max=100),
        _f("weaningAge", "송아지 이유 월령", "float", None, step=0.5, hide_for=FATTEN_ONLY),
        _f("artificialRearing", "인공포유 여부", "radio", None, YES_NO2, hide_for=FATTEN_ONLY),
        _f("consultingNotes", "현장 점검 소견 및 컨설팅사항", "textarea", ""),
    ]},
]
FIELDS = {f["key"]: f for s in FORM for f in s["fields"]}
TEXT_MAX = {"text": 100, "textarea": 5000, "feed": 100}

# ---------------------------------------------------------------- 옛 양식 해석 (2027-01 토론 결정 5E)
# 예전 양식(_form 표시 없음)은 안 적어도 0·기본값이 저장됐다. 화면·AI·조사 연결·CSV 가 모두 interpret() 한 곳으로 읽는다.
# - OLD_ZERO_UNKNOWN 칸의 0: 미조사(화면은 빈칸 + '예전 앱 기본값일 수 있음' 안내)
# - OLD_DEFAULTS 와 같은 값: '옛 기록(미확인)' — 화면에 '맞음' 단추, AI 에는 확인 안 된 값으로 보낸다
#   (익명 자료 23건: 급여횟수 2회 21건, 거세방법 '무혈' 21건, 인공포유 '아니오' 16/16건 — 예전 앱이 미리 골라 둔 값)
# 고쳐 저장할 때 화면이 '손댄 칸' 목록(_touched)을 보내면 새 양식(_form=2)으로 바꾸고, 원래 0 칸은 _legacy_zero,
# 손대지도 확인하지도 않은 옛 기본값 칸은 _legacy_unchecked 에 남긴다. 목록 없이 온 저장(배포 전 열어 둔 화면·예전 임시본)은
# 예전처럼 둔다(_form 을 붙이지 않는다) — 기본값 0 이 '정말 0'으로 굳지 않게.
OLD_ZERO_UNKNOWN = {"castrationAge", "dewormingCount", "feedFrequency", "countCow", "countSteer", "countGrowing", "countCalf",
                    "countOptimal", "calvingInterval", "mortalityRate", "weaningAge"}
OLD_DEFAULTS = {   # 예전 앱(04158a9 이전) 양식의 기본값 — 지역·조사자·날씨·글 칸은 뺐다
    "farmType": "전업", "bizGoal": "28개월 조기출하(회전율 최우선)", "breedingType": "일관사육",
    "fatteningPenSize": "5X10", "fatteningPenDensity": "적정", "breedingPenSize": "5X10", "breedingPenDensity": "적정",
    "calfPenSize": "5X10", "calfPenDensity": "적정", "bulkBin": "부", "autoFeeder": "부", "tmr": "부", "selfMix": "부",
    "castrationMethod": "무혈", "floorCondition": "양호", "waterQuality": "보통", "manureScore": "적정(모양 유지)",
    "troughCleaning": "예", "feedFrequency": 2, "forageQuality": "보통(볏짚/라이그라스 혼합)", "aiMethod": "자가 수정",
    "artificialRearing": "아니오",
}
LEGACY_ZERO_KEY = "_legacy_zero"
LEGACY_UNCHECKED_KEY = "_legacy_unchecked"
TOUCHED_KEY = "_touched"              # 화면이 저장 때만 보내는 '손댄 칸' 목록(저장하지 않는다)
META_KEYS = {FORM_KEY, LEGACY_ZERO_KEY, LEGACY_UNCHECKED_KEY}


def interpret(raw: dict) -> dict:
    """저장된 조사표 칸의 뜻. {"unknown": 미조사로 볼 칸, "unchecked": 옛 기록(미확인)으로 볼 칸, "zero": 원래 옛 0 이던 칸}.
    빈 값(None·'')이 미조사인 것은 여기 넣지 않는다(쓰는 쪽이 이미 빈 값으로 안다)."""
    raw = raw if isinstance(raw, dict) else {}
    if FORM_KEY not in raw:
        zero = {k for k in OLD_ZERO_UNKNOWN if raw.get(k) == 0}
        return {"unknown": zero, "unchecked": {k for k, d in OLD_DEFAULTS.items() if raw.get(k) == d and k not in zero},
                "zero": zero}
    marked = raw.get(LEGACY_UNCHECKED_KEY) if isinstance(raw.get(LEGACY_UNCHECKED_KEY), list) else []
    zero = raw.get(LEGACY_ZERO_KEY) if isinstance(raw.get(LEGACY_ZERO_KEY), list) else []
    return {"unknown": set(), "unchecked": {k for k in marked if k in OLD_DEFAULTS and raw.get(k) == OLD_DEFAULTS[k]},
            "zero": {k for k in zero if k in FIELDS}}


class SurveyError(ValueError):
    """사용자에게 그대로 보여 줄 입력 오류."""


def form_schema() -> dict:
    return {"sections": FORM, "weather": WEATHER, "weather_fields": WEATHER_FIELDS,
            "weather_years": WEATHER_YEARS, "weather_year": WEATHER_YEAR, "weather_history": weather_history(),
            "feed": {"stages": FEED_STAGES, "rows": FEED_ROWS, "levels": FEED_LEVELS}}


# ---------------------------------------------------------------- 읽기
def visits(conn, farm_id: int) -> list[dict]:
    rows = conn.execute("""
        SELECT v.id, v.visit_number, v.visit_date, v.consultant_name,
               CASE WHEN s.survey_data IS NOT NULL AND s.survey_data <> '' THEN 1 ELSE 0 END AS has_survey
        FROM visits v LEFT JOIN field_surveys s ON s.visit_id = v.id
        WHERE v.farm_id = ? ORDER BY v.visit_number""", (farm_id,)).fetchall()
    return [{"id": r[0], "visit_number": r[1], "visit_date": r[2], "investigator": r[3] or "", "has_survey": bool(r[4])} for r in rows]


def _stored(conn, farm_id: int, visit_id: int) -> tuple[dict, dict] | None:
    """(방문 정보, 저장된 survey_data dict). 이 농가의 방문이 아니면 None."""
    r = conn.execute("""
        SELECT v.id, v.visit_number, v.visit_date, v.consultant_name, s.survey_data
        FROM visits v LEFT JOIN field_surveys s ON s.visit_id = v.id
        WHERE v.id = ? AND v.farm_id = ?""", (visit_id, farm_id)).fetchone()
    if r is None:
        return None
    try:
        data = json.loads(r[4]) if r[4] else {}
    except (TypeError, ValueError):
        log.warning("조사표 JSON 을 읽지 못함: 방문 %s", visit_id)
        data = {}
    return {"id": r[0], "visit_number": r[1], "visit_date": r[2], "investigator": r[3] or ""}, data if isinstance(data, dict) else {}


def _empty_feed() -> dict:
    return {st: {row: "" for row in FEED_ROWS} for st in FEED_STAGES}


def _feed_for_form(saved) -> dict:
    """저장된 표를 양식 모양(5단계 × 6줄)으로 맞춘다. 빈 칸은 ''."""
    out = _empty_feed()
    if isinstance(saved, dict):
        for st in FEED_STAGES:
            col = saved.get(st) if isinstance(saved.get(st), dict) else {}
            for row in FEED_ROWS:
                v = col.get(row)
                out[st][row] = "" if v is None or (isinstance(v, float) and math.isnan(v)) else str(v)
    return out


def form_values(existing: dict, today: date) -> dict:
    """화면에 채울 값. 기존 앱 gv/gi/wv 와 같은 규칙.
    선택 항목: 저장된 값이 선택지에 있으면 그 값, 키는 있는데 선택지에 없으면 None(선택 안 함), 키가 없으면 기본값."""
    vals = {}
    for key, f in FIELDS.items():
        kind = f["kind"]
        if kind in ("select", "radio"):
            v = existing.get(key, f["default"])
            vals[key] = v if v in f["options"] else (None if key in existing else f["default"])
        elif kind == "date":
            v = str(existing.get("visitDate") or "")[:10]
            try:
                vals[key] = date.fromisoformat(v).isoformat()
            except ValueError:
                vals[key] = today.isoformat()
        elif kind == "int":
            try:
                vals[key] = int(existing.get(key))
            except (TypeError, ValueError):
                vals[key] = None
        elif kind == "float":
            try:
                vals[key] = float(existing.get(key))
            except (TypeError, ValueError):
                vals[key] = None
        elif kind == "feed":
            vals[key] = _feed_for_form(existing.get(key))
        else:
            v = existing.get(key, f["default"])
            vals[key] = "" if v is None else str(v)
    # 날씨: 저장된 값이 0·빈 값이면 지역 기본값 (기존 앱 wv)
    wd = WEATHER.get(vals["region"] or "", {})
    for key, wkey in WEATHER_FIELDS.items():
        saved = existing.get(key)
        if saved in (None, 0, 0.0, ""):
            vals[key] = float(wd[wkey]) if wkey in wd else None        # 날씨 자료가 없는 지역은 빈칸
    return vals


def read(conn, farm_id: int, visit_id: int, today: date) -> dict | None:
    got = _stored(conn, farm_id, visit_id)
    if got is None:
        return None
    meta, existing = got
    vals = form_values(existing, today)
    info = interpret(existing)
    for k in info["unknown"]:
        vals[k] = None                                   # 옛 0 은 빈칸으로 연다 — 정말 0 이면 농가에 물어 다시 적는다
    legacy = {"zero": sorted(k for k in info["zero"] if vals.get(k) is None), "unchecked": sorted(info["unchecked"])}
    return {"visit": meta, "values": vals, "empty": not existing, "legacy": legacy,
            "extra_keys": sorted(k for k in existing if k not in FIELDS and k not in META_KEYS)}


def blank(today: date, farm: dict | None = None) -> dict:
    """새 조사표. farm({name, code, region})의 이름·번호·지역만 미리 채운다. 등록 지역이 양식에 없으면 비워 둔다(예전엔 늘 '대구'였다)."""
    start = {}
    if farm:
        start = {"memberName": farm.get("name") or "", "memberId": farm.get("code") or ""}
        if farm.get("region") in REGIONS:
            start["region"] = farm["region"]
    return {"visit": None, "values": form_values(start, today), "empty": True, "extra_keys": [], "legacy": {"zero": [], "unchecked": []}}


def not_applicable(values: dict) -> set:
    """사육형태에 맞지 않아 묻지 않는 칸."""
    kind = values.get("breedingType")
    return {k for k, f in FIELDS.items() if kind and kind in f.get("hide_for", ())}


# ---------------------------------------------------------------- 저장
def clean(values: dict) -> dict:
    """화면에서 온 값을 검사해 저장할 모양으로. None 은 '선택 안 함'(원래 값 유지)으로 남긴다."""
    out = {}
    for key, f in FIELDS.items():
        if key not in values:
            raise SurveyError(f"'{f['label']}' 값이 빠졌습니다.")
        v, kind = values[key], f["kind"]
        if v is None and kind in ("select", "radio"):
            out[key] = None
        elif kind in ("select", "radio"):
            if v not in f["options"]:
                raise SurveyError(f"'{f['label']}' 선택지에 없는 값입니다: {v}")
            out[key] = v
        elif kind == "date":
            try:
                out[key] = date.fromisoformat(str(v)).isoformat()
            except ValueError:
                raise SurveyError("조사일자를 YYYY-MM-DD 형식으로 넣어주세요.") from None
        elif kind in ("int", "float") and v in (None, ""):
            out[key] = None                                    # 미조사
        elif kind in ("int", "float"):
            try:
                n = float(v)
            except (TypeError, ValueError):
                raise SurveyError(f"'{f['label']}'에는 숫자를 넣어주세요.") from None
            if math.isnan(n) or math.isinf(n) or abs(n) > 1e7:
                raise SurveyError(f"'{f['label']}' 값이 너무 크거나 잘못되었습니다.")
            if key not in WEATHER_FIELDS and n < 0:
                raise SurveyError(f"'{f['label']}'에는 0 이상의 숫자를 넣어주세요.")
            if n > f.get("max", 1e7):
                raise SurveyError(f"'{f['label']}' 값은 {f['max']} 이하여야 합니다.")
            if kind == "int" and n != int(n):
                raise SurveyError(f"'{f['label']}'에는 정수를 넣어주세요.")
            out[key] = int(n) if kind == "int" else n
        elif kind == "feed":
            if not isinstance(v, dict):
                raise SurveyError("사료급여 표 모양이 잘못되었습니다.")
            fm = {}
            for st in FEED_STAGES:
                col = v.get(st) if isinstance(v.get(st), dict) else {}
                fm[st] = {}
                for row in FEED_ROWS:
                    cell = "" if col.get(row) is None else str(col.get(row)).strip()
                    if len(cell) > TEXT_MAX["feed"]:
                        raise SurveyError(f"사료급여 표 '{st} {row}' 글이 너무 깁니다.")
                    if "급여수준" in row and cell not in ("", *FEED_LEVELS):
                        raise SurveyError(f"사료급여 표 '{st} {row}'는 낮음/적정/높음 중에서 골라주세요.")
                    fm[st][row] = cell
            out[key] = fm
        else:
            s = "" if v is None else str(v)
            if len(s) > TEXT_MAX[kind]:
                raise SurveyError(f"'{f['label']}' 글이 너무 깁니다 (최대 {TEXT_MAX[kind]}자).")
            out[key] = s
    return out


def merge(existing: dict, cleaned: dict) -> dict:
    """선택 안 함(None): 원래 값이 양식 선택지에 있던 것이면 지우고(''), 선택지에 없는 옛 값이면 그대로 둔다.
    숫자의 빈칸은 None(미조사). 양식에 없는 키는 남긴다."""
    def keep(k, v):
        if v is not None or FIELDS[k]["kind"] in ("int", "float"):
            return v
        old = existing.get(k, "")
        return "" if old in FIELDS[k]["options"] else old
    return {**existing, **{k: keep(k, v) for k, v in cleaned.items()}}


def upgrade_legacy(existing: dict, s: dict, touched) -> dict:
    """옛 조사표를 고쳐 저장할 때(위 '옛 양식 해석' 참고). touched: 화면이 보낸 손댄 칸 목록, 없으면(None) 예전처럼 둔다."""
    info = interpret(existing)
    if not isinstance(touched, list):
        # 목록 없이 온 저장: 예전 양식 그대로 둔다. 화면이 빈칸으로 보여 준 옛 0 은 원래 0 으로 되돌려 기록을 잃지 않는다.
        return {**s, **{k: existing[k] for k in info["zero"] if FORM_KEY not in existing and s.get(k) is None}}
    if FORM_KEY in existing and not info["unchecked"] and not info["zero"]:
        return s
    touched = {k for k in touched if isinstance(k, str) and k in FIELDS}
    out = dict(s)
    if FORM_KEY not in existing:
        for k in info["zero"] - touched:
            out[k] = None                  # 손대지 않은 옛 0 칸: 0 이 와도(화면 오류 등) 미조사로 — '정말 0'으로 굳히지 않는다
        if info["zero"]:
            out[LEGACY_ZERO_KEY] = sorted(info["zero"])
        out[FORM_KEY] = FORM_VERSION
    left = sorted(k for k in info["unchecked"] - touched if out.get(k) == OLD_DEFAULTS[k])
    if left:
        out[LEGACY_UNCHECKED_KEY] = left
    else:
        out.pop(LEGACY_UNCHECKED_KEY, None)
    return out


def create(conn, farm_id: int, values: dict) -> dict:
    s = merge({}, clean(values))
    for k in not_applicable(s):                            # 사육형태에 맞지 않는 칸은 미조사로
        s[k] = None if FIELDS[k]["kind"] in ("int", "float") else ""
    s[FORM_KEY] = FORM_VERSION
    # 축사에서 저장 응답만 끊기면 화면은 '다시 저장'을 권하고, 같은 조사표가 한 번 더 온다.
    # 같은 농가·같은 조사일자에 내용까지 똑같은 방문이 이미 있으면 새 차수를 만들지 않고 그것을 돌려준다.
    same_day = conn.execute("""SELECT v.id, v.visit_number, fs.survey_data FROM visits v JOIN field_surveys fs ON fs.visit_id = v.id
                               WHERE v.farm_id = ? AND v.visit_date = ?""", (farm_id, s["visitDate"])).fetchall()
    for vid, vno, raw in same_day:
        try:
            if json.loads(raw) == json.loads(json.dumps(s, ensure_ascii=False)):
                log.info("같은 방문조사가 다시 와서 새로 만들지 않음: 농가 %s, %s차 (방문 %s)", farm_id, vno, vid)
                return {"visit_id": vid, "visit_number": vno, "duplicate": True}
        except (TypeError, ValueError):
            continue
    try:
        v_no = conn.execute("SELECT COALESCE(MAX(visit_number), 0) + 1 FROM visits WHERE farm_id = ?", (farm_id,)).fetchone()[0]
        v_id = conn.execute("INSERT INTO visits (farm_id, visit_number, visit_date, consultant_name) VALUES (?, ?, ?, ?) RETURNING id",
                            (farm_id, v_no, s["visitDate"], s["investigator"])).fetchone()[0]
        conn.execute("INSERT INTO field_surveys (visit_id, survey_data) VALUES (?, ?)", (v_id, json.dumps(s, ensure_ascii=False)))
        conn.commit()
    except Exception:
        conn.rollback()
        log.exception("새 방문조사 저장 실패 — 되돌림 (농가 %s)", farm_id)
        raise
    log.info("새 방문조사 저장: 농가 %s, %s차 (방문 %s)", farm_id, v_no, v_id)
    return {"visit_id": v_id, "visit_number": v_no}


def update(conn, farm_id: int, visit_id: int, values: dict) -> dict | None:
    got = _stored(conn, farm_id, visit_id)
    if got is None:
        return None
    meta, existing = got
    s = merge(existing, clean(values))
    s = {k: v for k, v in s.items() if k in existing or v not in (None, "")}  # 나중에 생긴 칸을 비워 두면 덧붙이지 않는다
    s.update({k: existing[k] for k in not_applicable(s) if k in existing})   # 화면에 안 보인 칸은 건드리지 않는다
    s = upgrade_legacy(existing, s, values.get(TOUCHED_KEY))
    try:
        conn.execute("UPDATE visits SET visit_date = ?, consultant_name = ? WHERE id = ?", (s["visitDate"], s["investigator"], visit_id))
        conn.execute("""INSERT INTO field_surveys (visit_id, survey_data) VALUES (?, ?)
                        ON CONFLICT(visit_id) DO UPDATE SET survey_data = excluded.survey_data""",
                     (visit_id, json.dumps(s, ensure_ascii=False)))
        conn.commit()
    except Exception:
        conn.rollback()
        log.exception("방문조사 수정 저장 실패 — 되돌림 (방문 %s)", visit_id)
        raise
    log.info("방문조사 수정 저장: 농가 %s, 방문 %s", farm_id, visit_id)
    return {"visit_id": visit_id, "visit_number": meta["visit_number"]}
