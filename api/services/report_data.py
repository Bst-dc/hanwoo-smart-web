"""AI 리포트에 넣을 데이터 모으기 — 기존 앱 메뉴 4(3단계 · AI 리포트)와 같은 계산.

- 성별(거세우·암소)마다: 전체 통계(SQL 그대로), 연도별 추이·등급 분포, 수익성 추정
- 농가의 마지막 방문 조사표
기존 앱과 다르게 한 곳: 조사표 안쪽(survey_data)의 영문 키도 한글 라벨로 바꾼다.
(기존 앱은 바깥 키만 바꿔서, 의도와 달리 조사 항목이 영문 키 그대로 Claude 에 들어갔다)
"""
import json
import logging
import re
from datetime import date

import pandas as pd

from .. import national_stats
from . import loss_analysis
from . import price_compare
from . import surveys

log = logging.getLogger("consulting.report_data")

YEAR_SPAN = 4                                          # 올해 포함 최근 몇 개 연도를 리포트에 넣는가 (기존 앱 PRINT_REPORT_YEARS 는 2023~2026 고정이었다)
GENDERS = [("거세", "거세우"), ("암", "암소")]

# AI(외부 서비스)로 보내지 않는 조사 칸. 이름은 대신 표시(FARM_TOKEN 등)를 보내고 리포트를 받은 뒤 서버에서 채운다.
PRIVATE_KEYS = {"investigator", "memberName", "memberId"}
FARM_TOKEN, CONSULTANT_TOKEN = "{{농가명}}", "{{컨설턴트}}"
# 엑셀에서 옮긴 추가 항목(_extra) 중 AI 에 보내는 것. 여기 없는 키는 보내지 않는다.
EXTRA_LABELS = {
    "waterSource": "급수원", "waterCleaningCycleDays": "물통 청소 주기(일)", "waterTroughHygiene": "물통 위생",
    "barnDisinfectMonthly": "축사 소독(회/월)", "separateCalvingBarn": "분만우사 분리", "restockMethod": "입식 방법",
    "calfBirthCount": "송아지 생산 두수", "estrusMethod": "발정 확인 방법", "firstBreedingAge": "초종부 월령",
    "conceptionRate": "수태율(%)", "semenCriteria": "정액 선택 기준", "vaccineProgram": "백신 프로그램",
    "footBath": "발판 소독", "vehicleDisinfect": "차량 소독", "accessControl": "출입 통제", "quarantineDays": "입식 격리(일)",
    "abortionRate": "유산율(%)", "bulkBinQty": "벌크빈 수", "autoFeederLines": "자동급이 라인 수",
}
# 예전 양식의 0·기본값 해석은 surveys.interpret 한 곳에 있다(2027-01). 예전 이름을 쓰던 곳을 위해 남겨 둔다.
OLD_ZERO_UNKNOWN = surveys.OLD_ZERO_UNKNOWN

SURVEY_FIELD_LABELS = {
    "investigator": "조사자 성명", "visitDate": "조사일자",
    "memberName": "조합원명", "memberId": "조합원번호",
    "region": "지역", "farmType": "전업여부", "bizGoal": "농가 경영 목표(출하 전략)",
    "dailyAvgTemp": "연평균기온(℃)", "highTemp": "최고기온(℃)", "lowTemp": "최저기온(℃)",
    "annualPrecip": "평균강수량(연간, mm)", "avgWindSpeed": "평균풍속(m/s)", "avgHumidity": "평균상대습도(%)",
    "breedingType": "사육형태",
    "fatteningPenSize": "비육우방 크기", "fatteningPenDensity": "비육우방 밀도",
    "breedingPenSize": "번식우방 크기", "breedingPenDensity": "번식우방 밀도",
    "calfPenSize": "송아지우방 크기", "calfPenDensity": "송아지우방 밀도",
    "bulkBin": "벌크빈 보유", "autoFeeder": "자동급이시설", "tmr": "TMR 급여", "selfMix": "자가배합",
    "castrationAge": "거세시기(개월)", "castrationMethod": "거세방법",
    "floorCondition": "축사바닥 상태", "dewormingCount": "정기구충(회/년)",
    "waterQuality": "음수(물) 관리 실태", "manureScore": "소 분변 상태",
    "troughCleaning": "사조(밥통) 매일 청소 및 잔량 폐기 여부",
    "feedOrder": "급여순서", "feedFrequency": "급여횟수(회/일)", "forageQuality": "조사료 품질(질) 평가",
    "feed_matrix": "성장단계별(송아지/육성우/비육전기/비육후기/번식우) 배합사료·조사료·첨가제 급여 현황",
    "countCow": "번식우(암소) 두수", "countSteer": "거세우 두수", "countGrowing": "육성우 두수",
    "countCalf": "송아지 두수", "countOptimal": "적정 사육두수",
    "aiMethod": "인공수정 방법", "calvingInterval": "평균 분만간격(개월)", "mortalityRate": "최근 1년 폐사율(%)",
    "weaningAge": "송아지 이유 월령", "artificialRearing": "인공포유 여부",
    "consultingNotes": "현장 점검 소견 및 컨설팅사항",
    "finisherFeedKg": "비육후기 배합사료량(한 마리, 하루)", "finisherForage": "비육후기 조사료", "ventilation": "환기·송풍팬",
    "headsPerPen": "비육우방 한 칸 두수", "calfSource": "밑소 구입처", "ultrasound": "출하 전 초음파 선별",
}

STATS_SQL = """
SELECT
    COUNT(id) as total_count,
    ROUND(AVG(carcass_weight), 1) as avg_weight,
    ROUND(AVG(bms), 1) as avg_bms,
    ROUND(AVG(backfat), 1) as avg_backfat,
    ROUND(AVG(ribeye), 1) as avg_ribeye,
    ROUND(AVG(month_age), 1) as avg_month_age,
    ROUND(SUM(CASE WHEN grade_quality IN ('1++', '1+') THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) as rate_1plus_above,
    ROUND(SUM(CASE WHEN grade_yield = 'C' THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) as rate_c_grade
FROM shipment_records WHERE farm_id = ? AND gender = ?
"""


def _frame(conn, sql, params) -> pd.DataFrame:
    cur = conn.execute(sql, params)
    cols = [c[0] for c in cur.description]
    df = pd.DataFrame([tuple(r) for r in cur.fetchall()], columns=cols)
    for c in cols:
        if c not in ("grade_quality", "grade_yield"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _r1(x):
    """기존 앱처럼 pandas 평균(numpy 값)을 numpy 방식으로 반올림한다. 파이썬 round(float) 와는 12.95 같은 값에서 0.1 차이가 난다."""
    return None if x is None or pd.isna(x) else float(round(x, 1))


def report_years(today: date | None = None) -> list[int]:
    """리포트에 넣을 연도: 올해를 끝으로 최근 YEAR_SPAN 개 (오름차순). 성적이 없는 해는 yearly_breakdown 이 건너뛴다."""
    end = (today or date.today()).year
    return list(range(end - YEAR_SPAN + 1, end + 1))


def yearly_breakdown(conn, farm_id, gender, stats, years=None) -> list[dict]:
    df =_frame(conn, """SELECT slaughter_year, carcass_weight, bms, backfat, ribeye, month_age, grade_quality, grade_yield
                         FROM shipment_records WHERE farm_id = ? AND gender = ?""", (farm_id, gender))
    nat = stats.get(gender, {})
    out = []
    for year in (years or report_years()):
        y = df[df["slaughter_year"] == year]
        n = len(y)
        if n == 0:
            continue
        avg = lambda col: _r1(y[col].mean()) if y[col].notna().any() else None   # noqa: E731
        q = {g: round((y["grade_quality"] == g).sum() * 100.0 / n, 1) for g in ["1++", "1+", "1", "2", "3"]}
        q["1+이상"] = round(y["grade_quality"].isin(["1++", "1+"]).sum() * 100.0 / n, 1)
        yp = {g: round((y["grade_yield"] == g).sum() * 100.0 / n, 1) for g in ["A", "B", "C"]}
        out.append({
            "year": year, "head_count": n,
            "carcass_weight_kg": {"농가": avg("carcass_weight"), "전국": nat.get("도체중", {}).get(year)},
            "bms": {"농가": avg("bms"), "전국": nat.get("BMS", {}).get(year)},
            "backfat_mm": {"농가": avg("backfat"), "전국": nat.get("등지방", {}).get(year)},
            "ribeye_cm2": {"농가": avg("ribeye"), "전국": nat.get("단면적", {}).get(year)},
            "month_age": {"농가": avg("month_age"), "전국": nat.get("출하월령", {}).get(year)},
            "grade_quality_pct": {"농가": q, "전국": nat.get("grade_quality", {}).get(year)},
            "grade_yield_pct": {"농가": yp, "전국": nat.get("grade_yield", {}).get(year)},
        })
    return out


def revenue_pair(grades: list, farm_weight, nat_grade: dict | None, nat_weight, table: dict):
    """(농가 두당 추정 매출, 전국 두당 추정 매출). 둘 다 '평균 도체중 × 등급 비율로 섞은 kg당 단가'이고 같은 단가표를 쓴다.
    전국 등급 비율의 합이 100% 에 못 미치는 몫은 등외로 본다(농가 쪽도 등외를 넣으므로).
    등급이 빈 소는 빼고(등외로 치면 매출이 깎여 차이의 부호까지 바뀐다), 단가표에 등외가 없으면 남는 몫 없이 아는 등급끼리 나눈다."""
    known = [table.get("등외" if g == "D" else g) for g in grades if g not in (None, "")]
    known = [p for p in known if p is not None]
    farm = float(farm_weight) * sum(known) / len(known) if farm_weight is not None and known else None
    nat = None
    shares = {g: float(p) for g, p in (nat_grade or {}).items() if g in table and p is not None}
    if nat_weight is not None and shares:
        rest = max(0.0, 100.0 - sum(shares.values())) if "등외" in table else 0.0
        total = sum(shares.values()) + rest
        nat = float(nat_weight) * (sum(table[g] * p for g, p in shares.items()) + table.get("등외", 0) * rest) / total if total else None
    return farm, nat


SMALL_N = 5


def profit_estimate(conn, farm_id, gender, stats, prices=None) -> dict:
    """전국과의 두당 추정 매출 차이. 농가와 전국을 '같은 해'로 비교한다(2026-12-28 — 예전에는 농가 전 기간 평균과 전국 최신 해를 비교했다).
    비교 연도는 농가 출하가 있고 전국 값도 있는 가장 최근 해. prices 를 주면 축평원을 묻지 않는다(시험용)."""
    df = _frame(conn, "SELECT slaughter_year, carcass_weight, grade_quality, total_price FROM shipment_records WHERE farm_id = ? AND gender = ?",
                (farm_id, gender))
    if df.empty:
        return {}
    nat = stats.get(gender, {})
    years = sorted((int(y) for y in df["slaughter_year"].dropna().unique() if nat.get("도체중", {}).get(int(y)) is not None), reverse=True)
    if not years:
        return {"계산_방식": "전국 값이 있는 해의 출하가 없어 비교하지 않음", "head_count": len(df)}
    year = years[0]
    df = df[df["slaughter_year"] == year]
    n = len(df)
    farm_w = _r1(df["carcass_weight"].mean()) if df["carcass_weight"].notna().any() else None
    nat_w = nat["도체중"][year]
    table, basis = loss_analysis.price_table(None, prices, gender)          # 화면 기본값과 같은 직전 12개월 표
    grades = [None if pd.isna(g) else g for g in df["grade_quality"]]
    farm_rev, nat_rev = revenue_pair(grades, farm_w, nat.get("grade_quality", {}).get(year), nat_w, table)
    out = {"계산_방식": "농가와 전국 모두 평균 도체중 × 등급 비율로 섞은 kg당 단가로 추정(실제 정산액이 아님)", "가격_기준": basis,
           "비교_연도": year, "head_count": n}
    if n < SMALL_N:
        out["주의"] = f"출하 {n}두로 적어 한두 마리에 크게 흔들림. 손익을 단정하지 말 것"
    real = df[df["total_price"].notna() & (df["total_price"] > 0)]
    if len(real):
        out["실제_정산액_참고"] = {"두수": len(real), "두당_평균원": int(round(real["total_price"].mean()))}
    if farm_w is not None:
        out["diff_weight_per_head_kg"] = round(farm_w - float(nat_w), 1)
    if farm_rev is not None and nat_rev is not None:
        diff = round(farm_rev - nat_rev)
        out.update({"farm_revenue_per_head_est": int(round(farm_rev)), "national_revenue_per_head_est": int(round(nat_rev)),
                    "diff_revenue_per_head": diff, "total_diff_revenue": diff * n})
    return out


def loss_years(conn, farm_id, gender, stats) -> list[int] | None:
    """놓친 돈에 넣을 해 — 출하성적 화면 기본값과 같게, 기본 비교 해(shipments.pick_default)를 끝으로 한 최근 3개 출하 연도.
    (예전에는 '올해를 끝으로 4년'이라 전국값이 없는 올해 며칠치 출하까지 들어가 화면과 기간이 달랐다.)"""
    from . import shipments          # shipments 가 이 모듈을 불러오므로 안에서 부른다
    cnt = {(int(r[0]), r[1]): int(r[2]) for r in conn.execute(
        "SELECT slaughter_year, gender, COUNT(*) FROM shipment_records WHERE farm_id = ? AND gender = ? AND slaughter_year IS NOT NULL "
        "GROUP BY slaughter_year, gender", (farm_id, gender)).fetchall()}
    y, _, _ = shipments.pick_default(cnt, gender, stats)
    if y is None:
        return None
    return sorted(sorted({yy for (yy, _) in cnt if yy <= y}, reverse=True)[:3])


def gender_data(conn, farm_id, stats, prices=None, years=None) -> dict:
    out = {}
    for gkey, glabel in GENDERS:
        row = conn.execute(STATS_SQL, (farm_id, gkey)).fetchone()
        if not row or not row[0]:
            continue                         # 그 성별 출하가 없으면 통째로 뺀다 (없는 데이터를 지어내지 않게)
        s = {k: row[i] for i, k in enumerate(["total_count", "avg_weight", "avg_bms", "avg_backfat", "avg_ribeye",
                                               "avg_month_age", "rate_1plus_above", "rate_c_grade"])}
        profit = profit_estimate(conn, farm_id, gkey, stats, prices)
        try:
            span = years or loss_years(conn, farm_id, gkey, stats) or report_years()
            loss = loss_analysis.for_prompt(loss_analysis.build(conn, farm_id, gkey, None, prices, years=span))
        except Exception as e:                   # noqa: BLE001 - 보조 분석이 실패해도 리포트는 만든다
            log.warning("놓친 돈 분석 실패 (%s)", type(e).__name__)
            loss = {}
        try:
            pc = price_compare.build(conn, farm_id, gkey)
            if pc:
                loss["받은단가_대_출하월_전국평균_원per_kg"] = {k: pc[k] for k in ("total", "by_year", "by_band")}
        except Exception as e:                   # noqa: BLE001
            log.warning("수취 단가 비교 실패 (%s)", type(e).__name__)
        out[glabel] = {"shipment_stats": s, "yearly_breakdown": yearly_breakdown(conn, farm_id, gkey, stats, years), "profit_data": profit,
                       "loss_data": loss}
    return out


def last_visit(conn, farm_id) -> dict | None:
    r = conn.execute("""SELECT v.id, v.visit_number, v.visit_date, s.survey_data, s.consult_notes, v.consultant_name
                        FROM visits v LEFT JOIN field_surveys s ON s.visit_id = v.id
                        WHERE v.farm_id = ? ORDER BY v.visit_date DESC, v.visit_number DESC LIMIT 1""", (farm_id,)).fetchone()
    # 회차가 아니라 방문일로 고른다 — 빠졌던 옛 조사표를 나중에 넣으면 회차가 가장 커도 최신 방문이 아니다
    if r is None:
        return None
    d = {"id": r[0], "visit_number": r[1], "visit_date": r[2], "survey_data": r[3], "consult_notes": r[4], "consultant_name": r[5]}
    if isinstance(d["survey_data"], str):
        try:
            d["survey_data"] = json.loads(d["survey_data"])
        except ValueError:
            pass
    return d


_PHONE = re.compile(r"(?<!\d)0\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}(?!\d)")
_ANIMAL = re.compile(r"(?<!\d)(?:410[ -]?)?002[ -]?\d{4}[ -]?\d{4}[ -]?\d(?!\d)")   # 12자리, 국가번호 410 을 붙인 15자리
_LONG_NO = re.compile(r"(?<!\d)\d{12,15}(?!\d)")                                      # 그 밖의 긴 번호(귀표·계좌 등)
_JUMIN = re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)")
_TITLES = {"컨설턴트", "조사자", "담당", "담당자", "팀장", "과장", "대리", "주임", "계장", "차장", "부장", "지도사", "님"}


def scrub_numbers(v: str) -> str:
    """주민번호·이력번호·긴 번호·전화번호를 표시로 바꾼다."""
    v = _ANIMAL.sub("(개체번호 삭제)", _JUMIN.sub("(번호 삭제)", v))
    return _PHONE.sub("(연락처 삭제)", _LONG_NO.sub("(번호 삭제)", v))


def redactor(conn, farm_id: int, visit: dict | None):
    """글 속의 이 농가 이름·번호·연락처·주소와 조사자 이름을 표시로 바꾸는 함수. dict·list 안의 글자도 모두 바꾼다."""
    r = conn.execute("SELECT farm_name, owner_name, farm_code, phone, address FROM farms WHERE id = ?", (farm_id,)).fetchone()
    raw = (visit or {}).get("survey_data")
    raw = raw if isinstance(raw, dict) else {}
    pairs = []
    if r:
        pairs += [(r[0], FARM_TOKEN), (r[1], FARM_TOKEN), (r[2], "(번호 삭제)"), (r[3], "(연락처 삭제)"), (r[4], "(주소 삭제)")]
    pairs += [(raw.get("memberName"), FARM_TOKEN), (raw.get("memberId"), "(번호 삭제)"),
              (raw.get("investigator"), CONSULTANT_TOKEN), ((visit or {}).get("consultant_name"), CONSULTANT_TOKEN)]
    # '컨설턴트 홍길동'·'홍길동 컨설턴트' 로 적힌 조사자는 직함을 뺀 이름만 따로 적힌 곳도 지운다
    pairs += [(w, b) for a, b in list(pairs) if a and b == CONSULTANT_TOKEN and len(str(a).split()) > 1
              for w in str(a).split() if w not in _TITLES]
    # 조사표 글에 적힌 다른 농가 이름·대표자(세 글자 이상)
    pairs += [(n, "(다른 농가)") for n in farm_names(conn)]
    # 두 글자 이상만, 긴 것부터. 한 번에 훑어 바꿔 이미 바꾼 표시를 다시 건드리지 않는다.
    # 앞뒤가 영문·숫자면 바꾸지 않는다 — 조합원번호 '28' 이 '28개월' 을 지우지 않게.
    table = {}
    for a, b in pairs:
        a = str(a or "").strip()
        if len(a) >= (4 if a.isdigit() else 2):                 # 숫자만인 번호는 네 자리 이상만(두세 자리는 두수·월령과 구분이 안 된다)
            table.setdefault(a, b)                  # 먼저 적힌 것(이 농가 표시)이 이긴다
    names = re.compile("(?<![0-9A-Za-z])(?:" + "|".join(re.escape(a) for a in sorted(table, key=len, reverse=True)) + ")(?![0-9A-Za-z])") if table else None

    def fix(v):
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fix(x) for x in v]
        if not isinstance(v, str):
            return v
        v = scrub_numbers(v)                                       # 번호를 먼저 — 이름 표에 든 짧은 번호가 긴 번호 일부를 바꾸지 않게
        if names:
            v = names.sub(lambda m: table[m.group(0)], v)
        return v
    return fix


def farm_names(conn) -> list[str]:
    """등록된 농가·대표자 이름(세 글자 이상). 컨설턴트 노트에 적힌 다른 농가 이름을 지울 때 쓴다."""
    names = {str(x).strip() for r in conn.execute("SELECT farm_name, owner_name FROM farms").fetchall() for x in (r[0], r[1]) if x}
    return sorted((n for n in names if len(n) >= 3), key=lambda n: (-len(n), n))


def _empty(v) -> bool:
    return v is None or v == "" or (isinstance(v, dict) and all(_empty(x) for x in v.values()))


def survey_for_prompt(visit: dict | None, redact=None) -> dict:
    """AI 에 보낼 조사표. 양식에 있는 칸만 보내고(모르는 키는 버림) 이름·번호는 뺀다.
    안 적은 칸은 값 대신 '조사하지_않은_항목' 목록으로 알려, AI 가 빈칸을 사실로 읽지 않게 한다."""
    if not visit:
        return {}
    raw = visit.get("survey_data")
    raw = raw if isinstance(raw, dict) else {}
    info = surveys.interpret(raw)
    skip = PRIVATE_KEYS | surveys.not_applicable(raw)
    known, missing, unchecked = {}, [], {}
    for k in surveys.FIELDS:
        if k in skip or k in surveys.WEATHER_FIELDS:       # 날씨는 아래 3년 표로 준다
            continue
        v = raw.get(k)
        if k == "feed_matrix" and isinstance(v, dict):
            v = {st: {r: x for r, x in col.items() if not _empty(x)} for st, col in v.items() if isinstance(col, dict) and not _empty(col)}
        if _empty(v) or k in info["unknown"]:
            missing.append(SURVEY_FIELD_LABELS[k])
        elif k in info["unchecked"]:
            unchecked[SURVEY_FIELD_LABELS[k]] = v
        else:
            known[SURVEY_FIELD_LABELS[k]] = v
    extra = raw.get("_extra") if isinstance(raw.get("_extra"), dict) else {}
    known.update({lab: extra[k] for k, lab in EXTRA_LABELS.items() if not _empty(extra.get(k)) and extra.get(k) not in (0, "0")})
    if not _empty(visit.get("consult_notes")):
        known["예전 컨설팅 기록"] = visit["consult_notes"]
    out = {"방문회차": visit.get("visit_number"), "조사일자": visit.get("visit_date"), "조사한_항목": known, "조사하지_않은_항목": missing}
    if unchecked:   # 예전 앱이 미리 골라 두던 값과 같아, 실제로 물어본 값인지 모른다 — 사실로 단정하지 말 것
        out["옛_기록_확인_안_됨"] = unchecked
    hist = surveys.weather_history().get(raw.get("region"))
    if hist:   # 조사표에 저장된 날씨는 한 해(기준 연도) 값이라, 그 지역의 최근 3년 연도별 값을 대신 준다
        label = {"avgTemp": "연평균기온(℃)", "highTemp": "최고기온(℃)", "lowTemp": "최저기온(℃)",
                 "precip": "연강수량(mm)", "humid": "평균상대습도(%)", "wind": "평균풍속(m/s)"}
        out["지역 최근 3년 날씨(연도별)"] = {f"{y}년": {label[k]: v for k, v in vals.items()} for y, vals in hist.items() if vals}
    return redact(out) if redact else out
