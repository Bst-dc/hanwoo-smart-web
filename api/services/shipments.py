"""1단계 · 출하성적 비교분석(조회·분석) — 기존 앱(streamlit_app.py '메뉴 2')과 같은 SQL·같은 규칙.

농가 한 곳의 출하성적을 전국 평균과 1:1로 비교하고(진단 문구 포함), 최근 3년 추이, 수익성 추정, 개체별 성적표를 만든다.
표에 보이는 숫자 글자는 기존 앱의 f1()과 똑같이 서버에서 만든다 (JS 와 Python 의 반올림이 달라지지 않게).
"""
import logging
import math
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import national_stats
from . import insights, loss_analysis, price_compare, report_data, survey_link

log = logging.getLogger("consulting.shipments")

# 농가 평균을 구하는 공식 (기존 앱 stats_row 의 SQL). 성별 조건은 호출 쪽에서 붙인다.
STATS_SELECT = """
SELECT
    COUNT(id) AS total_count,
    ROUND(AVG(carcass_weight), 1) AS avg_weight,
    ROUND(AVG(bms), 1) AS avg_bms,
    ROUND(AVG(ribeye), 1) AS avg_ribeye,
    ROUND(AVG(backfat), 1) AS avg_backfat,
    ROUND(SUM(CASE WHEN grade_quality IN ('1++', '1+') THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS rate_1plus_above,
    ROUND(SUM(CASE WHEN grade_yield = 'C' THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS rate_c_grade,
    ROUND(AVG(month_age), 1) AS avg_month_age
FROM shipment_records
"""

VALUES_SELECT = "SELECT carcass_weight, bms, ribeye, backfat, month_age, grade_quality FROM shipment_records"

YEARLY_SELECT = """
SELECT slaughter_year AS year,
    ROUND(AVG(carcass_weight), 1) AS carcass_weight,
    ROUND(AVG(bms), 1) AS bms,
    ROUND(AVG(ribeye), 1) AS ribeye,
    ROUND(AVG(backfat), 1) AS backfat,
    ROUND(SUM(CASE WHEN grade_quality IN ('1++', '1+') THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS q1plus,
    ROUND(SUM(CASE WHEN grade_yield = 'C' THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS c_grade,
    ROUND(AVG(month_age), 1) AS month_age,
    COUNT(id) AS heads
FROM shipment_records
"""

RECORDS_SELECT = """
SELECT animal_no, gender, slaughter_date, carcass_weight, grade_quality, grade_yield, bms, backfat, ribeye, month_age
FROM shipment_records
"""

TREND_METRICS = [
    ("carcass_weight", "도체중 (kg)"), ("bms", "BMS"), ("ribeye", "단면적 (㎠)"), ("backfat", "등지방 (mm)"),
    ("q1plus", "1+ 이상 출현율 (%)"), ("c_grade", "C등급 출현율 (%)"), ("month_age", "출하월령 (개월)"),
]

# 판정(2026-12-28): 몇 두 안 되거나, 차이가 소마다 들쭉날쭉한 정도에 견줘 작으면 우수·미흡으로 단정하지 않는다.
MIN_JUDGE = 5               # 이 두수 미만이면 '두수 적음'
FEW, SIMILAR, REFER = "두수 적음", "평균 수준", "참고"
GOOD, NORMAL, FIX = "좋음", "보통", "보완 필요"         # 화면·인쇄물이 같은 말을 쓴다(2026-12-29)
# 표준편차의 하한 — 몇 두가 우연히 비슷하면 편차가 0 에 가까워져 작은 차이도 크게 보인다. 조합 농가 안 편차의 하위 25% 값(2026-12-28 집계).
MIN_SD = {"거세": {"carcass_weight": 41, "bms": 1.5, "ribeye": 9, "backfat": 3.7, "month_age": 1.2},
          "암": {"carcass_weight": 38, "bms": 1.5, "ribeye": 10, "backfat": 3.6, "month_age": 13}}


def _f1(v) -> str:
    """기존 앱 f1(): 값이 없으면 '-', 있으면 소수 첫째 자리 글자."""
    return "-" if v is None else f"{float(v):.1f}"


def _num(v):
    return None if v is None else float(v)


def _diff(a, b):
    """농가값이나 전국값이 없으면 None (예전엔 0 으로 처리돼 '우수'로 잘못 판정됐다)."""
    return None if a is None or b is None else float(a) - float(b)


def _judge(diff, good, bad, good_if=lambda d: d >= 0):
    return "-" if diff is None else (good if good_if(diff) else bad)


def noise(values: dict, n: int, national: dict, gender: str) -> dict:
    """항목마다 '이 정도 차이는 우연일 수 있다' 는 폭 = 표준오차의 2배. 비율(%)은 전국 비율로 구한다."""
    out = {}
    for k, floor in MIN_SD.get(gender, MIN_SD["거세"]).items():
        v = [float(x) for x in values.get(k, []) if x is not None]
        if v:
            m = sum(v) / len(v)
            sd = math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)) if len(v) > 1 else 0.0
            out[k] = 2 * max(sd, floor) / math.sqrt(len(v))
    for k in ("q1plus", "c_grade"):
        if national.get(k) is not None and n:
            p = min(max(float(national[k]) / 100, 0.05), 0.95)
            out[k] = 200 * math.sqrt(p * (1 - p) / n)
    return out


def _nat_value(nat_g: dict, key: str, year: int):
    if key == "q1plus":
        return (nat_g.get("grade_quality", {}).get(year) or {}).get("1+이상")
    if key == "c_grade":
        return (nat_g.get("grade_yield", {}).get(year) or {}).get("C")
    name = {"carcass_weight": "도체중", "bms": "BMS", "ribeye": "단면적", "backfat": "등지방", "month_age": "출하월령"}[key]
    return nat_g.get(name, {}).get(year)


def _flag_low_backfat(comparison, d):
    """도체중·BMS·등심단면적 중 2개 이상이 전국 평균보다 낮고 등지방도 낮으면, 등지방 행 진단을 '보완 필요'로 바꾼다."""
    below = sum(1 for k in ("carcass_weight", "bms", "ribeye") if d[k] is not None and d[k] < 0)
    if below >= 2 and d["backfat"] is not None and d["backfat"] < 0:
        for c in comparison:
            if c["item"].startswith("등지방두께") and c["diagnosis"] not in (FEW, SIMILAR):
                c["diagnosis"] = FIX


def farm_info(conn, farm_id: int):
    r = conn.execute("SELECT id, farm_name, farm_code, region FROM farms WHERE id = ?", (farm_id,)).fetchone()
    if r is None:
        return None
    return {"id": r["id"], "name": r["farm_name"], "code": r["farm_code"] or "", "region": r["region"] or ""}


# 출하성적 분석앱(조합 전체 출하 자료)이 보내 주는 이상 농가 신호 — hanwoo.shipment_alerts, 농가·연도당 한 줄.
# 이 앱은 읽기만 한다. 표는 이 앱의 DDL 이 아니라 분석앱 쪽 SQL(쓰기 전용 계정 analysis_writer)로 만들었다.
ALERT_SELECT = """
SELECT year, n_head, bms_avg, bms_nat, bms_diff, bms_tier, bms_prev_avg, bms_change, bms_drop, risk, updated_at
FROM shipment_alerts WHERE farm_code = ? ORDER BY year DESC LIMIT 1
"""
TIER_LABEL = {3: "아주 낮음", 2: "낮음", 1: "다소 낮음", 0: "해당 없음"}
KST = ZoneInfo("Asia/Seoul")


def _when(v) -> str:
    if isinstance(v, datetime):
        return (v.astimezone(KST) if v.tzinfo else v).strftime("%Y-%m-%d %H:%M")
    return str(v or "")[:16]


def alert(conn, farm_code: str | None):
    """분석앱 신호(가장 최근 연도 한 줄). 농가 코드가 없거나, 신호가 없거나, 표를 읽지 못하면(로컬 SQLite 등) None.
    읽기 실패는 화면의 다른 부분을 막지 않도록 기록만 남긴다."""
    if not farm_code:
        return None
    try:
        r = conn.execute(ALERT_SELECT, (farm_code,)).fetchone()
    except Exception as e:                       # noqa: BLE001 - 표가 없거나 권한이 없어도 출하성적 화면은 그대로
        log.warning("분석앱 신호를 읽지 못했습니다 (%s)", type(e).__name__)
        return None
    if r is None:
        return None
    tier = int(r["bms_tier"]) if r["bms_tier"] is not None else None
    return {"year": int(r["year"]), "n_head": r["n_head"], "bms": _num(r["bms_avg"]), "national": _num(r["bms_nat"]),
            "diff": _num(r["bms_diff"]), "tier": tier, "tier_label": TIER_LABEL.get(tier, "판정 없음"),
            "prev_bms": _num(r["bms_prev_avg"]), "change": _num(r["bms_change"]),
            "drop": None if r["bms_drop"] is None else bool(r["bms_drop"]), "risk": _num(r["risk"]), "updated_at": _when(r["updated_at"])}


GENDER_WORD = {"거세": "거세", "암": "암소"}


def _naive(cnt: dict, year: int, gender: str | None) -> str:
    """예전 규칙의 성별: 고른 성별, 아니면 그 해 거세가 한 마리라도 있으면 거세."""
    return gender or ("거세" if cnt.get((year, "거세"), 0) > 0 else "암")


def pick_default(cnt: dict, gender: str | None, nat_all: dict) -> tuple[int | None, str | None, dict]:
    """'전체 누적'(연도를 고르지 않음)의 비교 해·성별 — 2027-01 토론 결정(1D).
    전국값이 있는 마지막 해를 끝으로 한 3년 안에서, 비교 성별이 MIN_JUDGE 두 이상인 가장 최근 해. 성별 '전체'는 그 해
    거세가 5두 이상이면 거세, 아니면 암이 5두 이상이면 암. 그런 해가 없으면 전국값이 있는 해까지의 가장 최근 출하 해(두수 적음).
    전국값이 있는 해까지 출하가 하나도 없으면(새 농가) 가장 최근 출하 해.
    cnt: {(연도, 성별): 두수}. 돌려줌: (연도, 성별, 안내 정보)."""
    genders = (gender,) if gender else ("거세", "암")
    ny = {g: national_stats.latest_year(nat_all, g) for g in genders}
    top = max((v for v in ny.values() if v), default=None)
    have = sorted({y for (y, g) in cnt if g in genders}, reverse=True)
    if not have:
        return None, gender or "암", {}
    info = {"national_last": top}
    if top is not None:
        for y in range(top, top - 3, -1):
            for g in genders:
                if ny[g] and y <= ny[g] and cnt.get((y, g), 0) >= MIN_JUDGE:
                    return y, g, info
        upto = [y for y in have if y <= top]
        if upto:
            return upto[0], _naive(cnt, upto[0], gender), info
    return have[0], _naive(cnt, have[0], gender), info


def default_note(cnt: dict, gender: str | None, cmp_year: int, cmp_gender: str, national_last: int | None) -> str | None:
    """비교 해·성별을 바꾼 까닭 한 줄(화면·인쇄물이 같이 쓴다). 바꾸지 않았으면 None."""
    genders = (gender,) if gender else ("거세", "암")
    upto = sorted({y for (y, g) in cnt if g in genders and (national_last is None or y <= national_last)}, reverse=True)
    if not upto:
        return None
    last = upto[0]
    g0 = _naive(cnt, last, gender)
    if (last, g0) == (cmp_year, cmp_gender):
        return None
    n0, n1 = cnt.get((last, g0), 0), cnt.get((cmp_year, cmp_gender), 0)
    where = f"{cmp_year}년 {GENDER_WORD[cmp_gender]} {n1}두" if cmp_year != last else f"{GENDER_WORD[cmp_gender]} {n1}두"
    return f"{last}년 {GENDER_WORD[g0]}가 {n0}두뿐이라 판정할 수 없어 {where}로 비교했습니다."


def in_progress(cnt: dict, national_last: int | None) -> dict | None:
    """전국값이 아직 없는 해(올해)의 출하 두수 — 판정에는 넣지 않고 한 줄로 알린다."""
    if national_last is None:
        return None
    later = sorted({y for (y, _) in cnt if y > national_last})
    if not later:
        return None
    y = later[-1]
    return {"year": y, "steer": cnt.get((y, "거세"), 0), "cow": cnt.get((y, "암"), 0), "national_last": national_last}


def build(conn, farm_id: int, year: int | None, gender: str | None, now: datetime | None = None) -> dict:
    """gender 는 None(전체) | '거세' | '암'. year 는 None(전체 누적) 또는 도축연도."""
    nat_all, source = national_stats.get()

    years = [int(r[0]) for r in conn.execute(
        "SELECT DISTINCT slaughter_year FROM shipment_records WHERE farm_id = ? AND slaughter_year IS NOT NULL ORDER BY slaughter_year DESC",
        (farm_id,)).fetchall()]
    cnt = {(int(r[0]), r[1]): int(r[2]) for r in conn.execute(
        "SELECT slaughter_year, gender, COUNT(*) FROM shipment_records WHERE farm_id = ? AND slaughter_year IS NOT NULL GROUP BY slaughter_year, gender",
        (farm_id,)).fetchall()}

    # 전국 비교는 성별이 섞이면 의미가 없으므로 한 성별로만 한다.
    # 연도를 고르면 그 해. '전체'를 고르면 그 해 거세가 있으면 거세, 없으면 암소.
    # 연도를 고르지 않은 '전체 누적'은 pick_default(전국값이 있는 해 안에서 5두 이상인 가장 최근 해, 2027-01 토론 결정).
    cmp_note, progress = None, None
    if year:
        cmp_year, cmp_gender = year, _naive(cnt, year, gender)
    else:
        cmp_year, cmp_gender, info = pick_default(cnt, gender, nat_all)
        if cmp_year is not None:
            cmp_note = default_note(cnt, gender, cmp_year, cmp_gender, info.get("national_last"))
            progress = in_progress(cnt, info.get("national_last"))

    stats_year = " AND slaughter_year = ?" if cmp_year else ""
    stats = conn.execute(STATS_SELECT + f" WHERE farm_id = ?{stats_year} AND gender = ?",
                         (farm_id, *((cmp_year,) if cmp_year else ()), cmp_gender)).fetchone()

    # 개체별 성적표는 화면에서 고른 연도 그대로(전체 누적이면 전부)
    where_year = " AND slaughter_year = ?" if year else ""
    params = (farm_id, year) if year else (farm_id,)

    gender_sql = " AND gender = ?" if gender else ""
    rec_rows = conn.execute(
        RECORDS_SELECT + f" WHERE farm_id = ?{where_year}{gender_sql} ORDER BY slaughter_date DESC",
        (*params, *((gender,) if gender else ()))).fetchall()
    records = [{"animal_no": r["animal_no"], "gender": r["gender"], "date": r["slaughter_date"],
                "carcass_weight": _num(r["carcass_weight"]), "grade_quality": r["grade_quality"], "grade_yield": r["grade_yield"],
                "bms": _num(r["bms"]), "backfat": _num(r["backfat"]), "ribeye": _num(r["ribeye"]), "month_age": _num(r["month_age"])}
               for r in rec_rows]

    out = {"years": years, "cmp_gender": cmp_gender, "gender_forced": not gender, "cmp_year": cmp_year, "national_source": source,
           "records": records, "total_count": int(stats["total_count"] or 0), "cmp_note": cmp_note, "in_progress": progress}
    if out["total_count"] == 0:
        out["has_data"] = False
        return out

    nat = nat_all[cmp_gender]
    # 비교 기준 연도: 선택한 연도에 전국 통계가 있으면 그 해, 없으면 가장 최근 연도
    cy = cmp_year if (cmp_year and cmp_year in nat.get("도체중", {})) else (national_stats.latest_year(nat_all, cmp_gender) or 2025)
    n = {k: _nat_value(nat, k, cy) for k, _ in TREND_METRICS}
    s = {"carcass_weight": stats["avg_weight"], "bms": stats["avg_bms"], "ribeye": stats["avg_ribeye"], "backfat": stats["avg_backfat"],
         "q1plus": stats["rate_1plus_above"], "c_grade": stats["rate_c_grade"], "month_age": stats["avg_month_age"]}
    d = {k: _diff(s[k], n[k]) for k in s}

    vals = conn.execute(VALUES_SELECT + f" WHERE farm_id = ?{stats_year} AND gender = ?",
                        (farm_id, *((cmp_year,) if cmp_year else ()), cmp_gender)).fetchall()
    band_width = noise({k: [r[k] for r in vals] for k in ("carcass_weight", "bms", "ribeye", "backfat", "month_age")},
                       out["total_count"], n, cmp_gender)
    few = out["total_count"] < MIN_JUDGE

    def row(label, key, good, bad, good_if=lambda x: x >= 0):
        diag = _judge(d[key], good, bad, good_if)
        if d[key] is not None:
            if few:
                diag = FEW
            elif key == "month_age" and cmp_gender == "암":
                diag = REFER                       # 암소 월령은 새끼를 몇 번 낳았는지에 달려 전국 평균과의 빠르고 늦음이 뜻이 없다
            elif abs(d[key]) < band_width.get(key, 0):
                diag = SIMILAR
        return {"key": key, "item": label, "farm": _f1(s[key]), "national": _f1(n[key]), "diff": _f1(d[key]), "diagnosis": diag}

    out["has_data"] = True
    out["national_year"] = cy
    out["few"] = few
    out["comparison"] = [
        row("도체중 (kg)", "carcass_weight", GOOD, FIX),
        row("근내지방도 (BMS)", "bms", GOOD, FIX),
        row("등심단면적 (㎠)", "ribeye", GOOD, FIX),
        row("등지방두께 (mm)", "backfat", NORMAL, FIX, lambda x: x <= 1.0),     # 두꺼워도, (아래 규칙으로) 얇아도 '보완 필요'. '좋음'은 없다
        row("1+이상 출현율 (%)", "q1plus", GOOD, FIX),
        row("C등급 출현율 (%)", "c_grade", GOOD, FIX, lambda x: x <= 0),
        row("출하월령 (개월)", "month_age", GOOD, FIX, lambda x: x <= 0),
    ]
    unsure = {c["key"] for c in out["comparison"] if c["diagnosis"] in (FEW, SIMILAR)}     # 뚜렷하게 낮은 항목만 센다
    _flag_low_backfat(out["comparison"], {k: None if k in unsure else v for k, v in d.items()})

    # 추이: 비교 해를 끝으로 한 최근 3개 출하 연도(비교 성별이 출하된 해만) — 지표마다 농가 평균과 그 해 전국 평균.
    # 비교 해보다 뒤의 출하는 넣지 않는다(예전에는 2023 을 골라도 2024~2026 이 나왔다, 2027-01 토론 결정)
    recent = [int(r[0]) for r in conn.execute(
        """SELECT DISTINCT slaughter_year FROM shipment_records WHERE farm_id = ? AND gender = ? AND slaughter_year IS NOT NULL
           AND slaughter_year <= ? ORDER BY slaughter_year DESC LIMIT 3""", (farm_id, cmp_gender, cmp_year)).fetchall()][::-1]
    placeholders = ",".join(["?"] * len(recent)) or "NULL"

    # 암소 비교면 월령 구간별 평균(12-28: 36개월 미만 / 36~59개월 / 60개월 이상). rows 는 비교와 같은 해, recent 는 추이와 같은 최근 3년.
    # 36·60개월은 윗구간. 월령이 없는 소는 구간에서 빼고 수만 알린다. 전국(KOSIS)에는 월령 구분이 없다.
    if cmp_gender == "암":
        def bands(cond, params):
            out_rows = []
            for label, extra in (("암소 전체", ""), ("36개월 미만", " AND month_age < 36"),
                                 ("36~59개월", " AND month_age >= 36 AND month_age < 60"), ("60개월 이상", " AND month_age >= 60")):
                r = conn.execute(STATS_SELECT + f" WHERE farm_id = ?{cond} AND gender = '암'{extra}", (farm_id, *params)).fetchone()
                out_rows.append({"band": label, "heads": int(r["total_count"] or 0), "carcass_weight": _num(r["avg_weight"]),
                                 "bms": _num(r["avg_bms"]), "ribeye": _num(r["avg_ribeye"]), "backfat": _num(r["avg_backfat"]),
                                 "q1plus": _num(r["rate_1plus_above"]), "month_age": _num(r["avg_month_age"])})
            unknown = out_rows[0]["heads"] - sum(x["heads"] for x in out_rows[1:])
            return [x for x in out_rows if x["heads"] > 0], unknown

        rows, unknown = bands(stats_year, (cmp_year,) if cmp_year else ())
        long_rows, _ = bands(f" AND slaughter_year IN ({placeholders})", tuple(recent))
        out["cow_age"] = {"rows": rows, "unknown": unknown, "year": cmp_year, "recent": long_rows, "recent_years": recent,
                          "national": {k: _num(n[k]) for k in ("carcass_weight", "bms", "ribeye", "backfat", "q1plus", "month_age")}}
    yearly = {int(r["year"]): r for r in conn.execute(
        YEARLY_SELECT + f" WHERE farm_id = ? AND gender = ? AND slaughter_year IN ({placeholders}) GROUP BY slaughter_year ORDER BY slaughter_year",
        (farm_id, cmp_gender, *recent)).fetchall()}
    out["trend"] = {
        "years": recent,
        "metrics": [{"key": k, "label": label} for k, label in TREND_METRICS],
        "series": {k: {"farm": [_num(yearly[y][k]) if y in yearly else None for y in recent],
                       "national": [_nat_value(nat, k, y) for y in recent]} for k, _ in TREND_METRICS},
    }
    out["trend"]["table"] = [
        {"year": y, "heads": int(yearly[y]["heads"]) if y in yearly else 0,        # 그 해 농가 출하 두수 (비교 성별 기준)
         "farm": [_f1(yearly[y][k]) if y in yearly else "-" for k, _ in TREND_METRICS],
         "national": [_f1(_nat_value(nat, k, y)) for k, _ in TREND_METRICS]} for y in recent]

    # 두당 추정 매출 차이(2026-12-28): 농가와 전국 모두 '평균 도체중 × 등급 비율로 섞은 kg당 단가'. 같은 단가표를 쓴다.
    # 예전에는 도체중 차이 × 21,000원이라 등급 차이가 빠졌다.
    # 단가표: 연도를 고르지 않았거나 올해면 직전 12개월, 끝난 해를 고르면 그 해 연평균(2027-01 토론 결정)
    table, basis = loss_analysis.price_table(year, gender=cmp_gender)
    farm_rev, nat_rev = report_data.revenue_pair([r["grade_quality"] for r in vals], s["carcass_weight"],
                                                 (nat.get("grade_quality") or {}).get(cy), n["carcass_weight"], table)
    ok = farm_rev is not None and nat_rev is not None
    per_head = int(round(farm_rev - nat_rev)) if ok else 0
    out["profit"] = {"available": ok, "per_head": per_head, "total": per_head * out["total_count"], "basis": basis, "few": few,
                     "farm": int(round(farm_rev)) if ok else None, "national": int(round(nat_rev)) if ok else None}

    # 등급 분포·개체 편차·한 장 요약 (2026-12). 실패해도 위 비교 화면은 그대로 보인다.
    try:
        # 범위: 연도를 고르면 그 해 한 해(앞장 비교표와 같은 소 — 2027-01 토론 결정), 전체 누적이면 추이와 같은 해들.
        # 전국 값은 그 해들의 농가 두수 가중 평균 — insights.py 머리말 참고
        # '보완 필요'는 두꺼울 때도 붙으므로, 얇아서 붙은 것은 전국보다 낮은지로 가린다
        low_backfat = d["backfat"] is not None and d["backfat"] < 0 and any(c["key"] == "backfat" and c["diagnosis"] == FIX for c in out["comparison"])
        out["insights"] = insights.build(conn, farm_id, cmp_gender, [year] if year else recent, nat, s, n,
                                         {k: v["farm"] for k, v in out["trend"]["series"].items()}, low_backfat=low_backfat,
                                         judged={c["key"]: c["diagnosis"] for c in out["comparison"]}, single=bool(year))
    except Exception as e:                       # noqa: BLE001
        log.warning("추가 분석 실패 (%s)", type(e).__name__)
        out["insights"] = None

    # 놓친 돈·개월령 구간 분석: 화면에서 고른 연도(전체 누적이면 추이와 같은 최근 3년)·비교 성별. 실패해도 위 비교 화면은 그대로 보인다.
    try:
        out["loss"] = loss_analysis.build(conn, farm_id, cmp_gender, year, years=None if year else recent, table=(table, basis))
    except Exception as e:                       # noqa: BLE001
        log.warning("놓친 돈 분석 실패 (%s)", type(e).__name__)
        out["loss"] = None

    # 실제 받은 단가 대 출하한 달의 전국 평균 (화면에서 고른 연도, 전체 누적이면 전부)
    try:
        out["price_compare"] = price_compare.build(conn, farm_id, cmp_gender, year)
    except Exception as e:                       # noqa: BLE001
        log.warning("수취 단가 비교 실패 (%s)", type(e).__name__)
        out["price_compare"] = None

    # 못한 항목과 함께 볼 현장조사 기록
    try:
        out["survey_link"] = survey_link.build(report_data.last_visit(conn, farm_id), out["comparison"])
    except Exception as e:                       # noqa: BLE001
        log.warning("현장조사 연결 실패 (%s)", type(e).__name__)
        out["survey_link"] = None
    return out
