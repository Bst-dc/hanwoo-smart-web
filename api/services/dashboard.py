"""종합 현황 대시보드 계산 — 기존 앱(streamlit_app.py '메뉴 1: 종합 현황 대시보드')과 같은 SQL·같은 규칙.

SQL 공식은 기존 앱에서 그대로 옮겼다 (ROUND(AVG(..), 1), 1+ 이상 출현율 등). 바꾸면 두 앱의 숫자가 달라지므로
tests/test_dashboard.py 와 기존 앱 SQL 대조(개발 때 실제 DB 로 확인)가 같이 깨진다.
"""
from datetime import datetime

from .. import national_stats

START_YEAR = 2023

# (키, 화면 이름, 전국 통계 안의 이름, 전국 통계 꺼내는 방식)
TREND_METRICS = [
    ("carcass_weight", "도체중 (kg)"),
    ("bms", "BMS"),
    ("ribeye", "단면적 (㎠)"),
    ("backfat", "등지방 (mm)"),
    ("q1plus", "1+ 이상 출현율 (%)"),
    ("c_grade", "C등급 출현율 (%)"),
    ("month_age", "출하월령 (개월)"),
]

YEARLY_SQL = f"""
SELECT
    slaughter_year AS year,
    COUNT(DISTINCT farm_id) AS farms,
    COUNT(id) AS heads,
    ROUND(AVG(carcass_weight), 1) AS carcass_weight,
    ROUND(AVG(bms), 1) AS bms,
    ROUND(AVG(ribeye), 1) AS ribeye,
    ROUND(AVG(backfat), 1) AS backfat,
    ROUND(SUM(CASE WHEN grade_quality IN ('1++', '1+') THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS q1plus,
    ROUND(SUM(CASE WHEN grade_yield = 'C' THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS c_grade,
    ROUND(AVG(month_age), 1) AS month_age
FROM shipment_records
WHERE gender = ? AND slaughter_year BETWEEN {START_YEAR} AND ?
GROUP BY slaughter_year
ORDER BY slaughter_year ASC
"""

COMPARE_SQL = """
SELECT
    gender AS gender,
    COUNT(id) AS heads,
    ROUND(AVG(carcass_weight), 1) AS carcass_weight,
    ROUND(AVG(bms), 1) AS bms,
    ROUND(AVG(ribeye), 1) AS ribeye,
    ROUND(AVG(backfat), 1) AS backfat,
    ROUND(SUM(CASE WHEN grade_quality IN ('1++', '1+') THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS q1plus,
    ROUND(AVG(month_age), 1) AS month_age
FROM shipment_records
GROUP BY gender
ORDER BY gender
"""

# 암소를 도축 월령 36개월 미만 / 36~59개월 / 60개월 이상으로 나눈 평균 (12-28 사용자 요청, 36·60개월은 윗구간). 월령이 없는 소는 빼고 따로 센다.
# 전국(KOSIS)에는 월령 구분이 없어 전국 값은 붙이지 않는다(암소 전체 줄만 전국 값이 있다).
COW_AGE_SQL = """
SELECT
    CASE WHEN month_age < 36 THEN '36개월 미만' WHEN month_age < 60 THEN '36~59개월' ELSE '60개월 이상' END AS band,
    COUNT(id) AS heads,
    ROUND(AVG(carcass_weight), 1) AS carcass_weight,
    ROUND(AVG(bms), 1) AS bms,
    ROUND(AVG(ribeye), 1) AS ribeye,
    ROUND(AVG(backfat), 1) AS backfat,
    ROUND(SUM(CASE WHEN grade_quality IN ('1++', '1+') THEN 1 ELSE 0 END)*100.0/COUNT(id), 1) AS q1plus,
    ROUND(AVG(month_age), 1) AS month_age
FROM shipment_records
WHERE gender = '암' AND month_age IS NOT NULL{member}
GROUP BY CASE WHEN month_age < 36 THEN '36개월 미만' WHEN month_age < 60 THEN '36~59개월' ELSE '60개월 이상' END
ORDER BY MIN(month_age)
"""
COW_AGE_UNKNOWN_SQL = "SELECT COUNT(id) FROM shipment_records WHERE gender = '암' AND month_age IS NULL{member}"

# 성별·연도별 출하두수 — 비교 차트의 전국 값을 방문농가의 연도 비중에 맞추려고 쓴다
HEADS_BY_YEAR_SQL = "SELECT gender, slaughter_year AS year, COUNT(id) AS heads FROM shipment_records WHERE 1=1{member} GROUP BY gender, slaughter_year"

COMPARE_KEYS = ("carcass_weight", "bms", "ribeye", "backfat", "q1plus", "month_age")

ONE_PLUS_SQL = ("SELECT ROUND(SUM(CASE WHEN grade_quality IN ('1++', '1+') THEN 1 ELSE 0 END)*100.0/COUNT(*), 1) "
                "FROM shipment_records WHERE gender=?")

MISSING_SURVEY_SQL = """
    SELECT f.farm_name FROM farms f
    WHERE EXISTS (SELECT 1 FROM shipment_records s WHERE s.farm_id = f.id)
    AND NOT EXISTS (
        SELECT 1 FROM visits v
        JOIN field_surveys fs ON fs.visit_id = v.id
        WHERE v.farm_id = f.id AND fs.survey_data IS NOT NULL
    )
"""

MISSING_SHIPMENT_SQL = """
    SELECT f.farm_name FROM farms f
    WHERE EXISTS (
        SELECT 1 FROM visits v
        JOIN field_surveys fs ON fs.visit_id = v.id
        WHERE v.farm_id = f.id AND fs.survey_data IS NOT NULL
    )
    AND NOT EXISTS (SELECT 1 FROM shipment_records s WHERE s.farm_id = f.id)
"""


MEMBERS = ("전체", "조합원", "비조합원")


def _farm_in(member: str, col: str = "farm_id") -> str:
    """조합원/비조합원만 보는 조건. '전체'면 빈 문자열 (기존 SQL 그대로). member 는 MEMBERS 로 검사한 값만 붙인다."""
    if member not in MEMBERS:
        raise ValueError(f"알 수 없는 농가 구분: {member}")
    return "" if member == "전체" else f" AND {col} IN (SELECT id FROM farms WHERE member_type = '{member}')"


def _num(v):
    """DB 숫자(Decimal·정수·실수)를 JSON 으로 보낼 수 있게 float 로. 없으면 None."""
    return None if v is None else float(v)


def _nat_series(nat_g: dict, key: str, years: list[int]):
    """연도 목록에 맞춘 전국 평균 값 목록 (없는 연도는 None). 기존 앱의 nat_map 과 같은 매핑."""
    if key == "q1plus":
        return [(nat_g.get("grade_quality", {}).get(y) or {}).get("1+이상") for y in years]
    if key == "c_grade":
        return [(nat_g.get("grade_yield", {}).get(y) or {}).get("C") for y in years]
    name = {"carcass_weight": "도체중", "bms": "BMS", "ribeye": "단면적", "backfat": "등지방", "month_age": "출하월령"}[key]
    return [nat_g.get(name, {}).get(y) for y in years]


def _nat_weighted(nat_g: dict, key: str, heads_by_year: dict[int, int]):
    """방문농가가 출하한 연도마다 두수만큼 무게를 두어 전국 평균을 낸다 (누적 평균과 같은 연도 섞임으로 비교하려고).
    전국 통계가 없는 연도는 빼고, 하나도 없으면 None."""
    pairs = [(v, n) for y, n in heads_by_year.items() if (v := _nat_series(nat_g, key, [y])[0]) is not None and n]
    total = sum(n for _, n in pairs)
    return round(sum(v * n for v, n in pairs) / total, 1) if total else None


def build(conn, now: datetime | None = None, member: str = "전체") -> dict:
    now = now or datetime.now()
    nat, source = national_stats.get()
    one = lambda sql, *p: conn.execute(sql, p).fetchone()[0]

    kpi = {
        "farms": one(f"SELECT COUNT(*) FROM farms WHERE 1=1{_farm_in(member, 'id')}"),
        "visits": one(f"SELECT COUNT(*) FROM visits WHERE 1=1{_farm_in(member)}"),
        "shipments": one(f"SELECT COUNT(*) FROM shipment_records WHERE 1=1{_farm_in(member)}"),
        "missing_survey": [r[0] for r in conn.execute(MISSING_SURVEY_SQL + _farm_in(member, "f.id")).fetchall()],
        "missing_shipment": [r[0] for r in conn.execute(MISSING_SHIPMENT_SQL + _farm_in(member, "f.id")).fetchall()],
    }

    heads_by_year: dict[str, dict[int, int]] = {}
    for r in conn.execute(HEADS_BY_YEAR_SQL.format(member=_farm_in(member))).fetchall():
        if r["year"] is not None:
            heads_by_year.setdefault(r["gender"], {})[int(r["year"])] = int(r["heads"])

    def one_plus(gender: str) -> dict:
        value = _num(one(ONE_PLUS_SQL + _farm_in(member), gender))                  # 출하가 없으면 None(화면은 '-', 0% 로 보이면 전국과의 격차가 틀려진다)
        # 농가 값이 전체 기간 누적이므로 전국도 방문농가가 출하한 연도 비중에 맞춘다(아래 비교표와 같은 기준, 2027-01).
        # 예전에는 작년 한 해 전국값과 비교해 같은 화면의 비교표와 격차가 달랐다.
        heads = {y: n for y, n in heads_by_year.get(gender, {}).items()
                 if _nat_series(nat.get(gender, {}), "q1plus", [y])[0] is not None}
        nat_val = _nat_weighted(nat.get(gender, {}), "q1plus", heads)
        ys = sorted(heads)
        basis = None if nat_val is None else (f"{ys[0]}년" if len(ys) == 1 else f"{ys[0]}~{ys[-1]}년 출하 비중")
        return {"value": value, "national": nat_val, "basis": basis,
                "delta": None if nat_val is None or value is None else round(value - nat_val, 1)}

    kpi["steer_1plus"] = one_plus("거세")
    kpi["cow_1plus"] = one_plus("암")

    years = list(range(START_YEAR, now.year + 1))
    genders = {}
    for g in ("거세", "암"):
        rows = conn.execute(YEARLY_SQL.replace("GROUP BY", _farm_in(member) + " GROUP BY", 1), (g, now.year)).fetchall()
        by_year = {int(r["year"]): {k: _num(r[k]) for k in r.keys() if k != "year"} for r in rows}
        for v in by_year.values():                                      # 정수 두수는 정수로
            v["farms"] = int(v["farms"] or 0)
            v["heads"] = int(v["heads"] or 0)
        nat_g = nat.get(g, {})
        genders[g] = {
            "rows": [{"year": y, **by_year[y]} for y in years if y in by_year],
            "series": {key: {"farm": [by_year.get(y, {}).get(key) for y in years], "national": _nat_series(nat_g, key, years)}
                       for key, _ in TREND_METRICS},
        }

    compare = []
    for r in conn.execute(COMPARE_SQL.replace("GROUP BY", f"WHERE 1=1{_farm_in(member)} GROUP BY", 1)).fetchall():
        g = r["gender"]
        compare.append({"gender": g, "heads": int(r["heads"]),
                        **{k: _num(r[k]) for k in COMPARE_KEYS},
                        # 같은 지표의 전국 평균 (방문농가 출하 연도 비중에 맞춤). 수소처럼 전국 통계가 없으면 None
                        "national": {k: _nat_weighted(nat.get(g, {}), k, heads_by_year.get(g, {})) for k in COMPARE_KEYS}})

    cow_age = [{"band": r["band"], "heads": int(r["heads"]), **{k: _num(r[k]) for k in COMPARE_KEYS}}
               for r in conn.execute(COW_AGE_SQL.format(member=_farm_in(member))).fetchall()]
    cow_age_unknown = int(conn.execute(COW_AGE_UNKNOWN_SQL.format(member=_farm_in(member))).fetchone()[0] or 0)

    return {
        "kpi": kpi,
        "trend": {"years": years, "metrics": [{"key": k, "label": label} for k, label in TREND_METRICS], "genders": genders},
        "compare": compare,
        "cow_age": cow_age,
        "cow_age_unknown": cow_age_unknown,
        "national_source": source,
        "member": member,
    }
