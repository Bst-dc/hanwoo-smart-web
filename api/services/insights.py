"""출하성적 추가 분석 (2026-12): 등급 분포 · 개체 편차 · 방문용 한 장 요약.

자료 범위는 '전국 1:1 비교'와 같다 — 비교 성별(cmp_gender) 한 가지, 비교 연도(cmp_year: 고른 연도, 전체 누적이면 가장 최근 해) 한 해.
전국 등급 비율도 그 해(national_year) 값이라, 여러 해 누적과 섞지 않는다.

운영 자료 검사(2026-12-10, 2,888두)에서 본 것:
- 육질등급에 'D'(등외)가 있고 그 개체는 육량등급·BMS 가 비어 있다 → 등외 줄로 따로 세고 교차표에서는 뺀다.
- 도체중이 135~674 kg 로 넓다 → 점그래프 눈금은 자료에 맞춘다(화면 쪽).
- 농가·성별·연도 묶음의 1/4 이 5두 미만 → 편차는 5두 이상일 때만 계산한다.
"""
import logging
import math

log = logging.getLogger("consulting.insights")

QUALITY = ["1++", "1+", "1", "2", "3"]
YIELD = ["A", "B", "C"]
SPREAD_MIN = 5            # 편차·하위 개체는 이 두수 이상일 때만
BOTTOM_SHARE = 0.2        # 도체중 하위 20%
BOTTOM_SHOW = 10          # 하위 개체 표는 최대 10두

SELECT = """
SELECT animal_no, carcass_weight, bms, grade_quality, grade_yield, backfat, month_age
FROM shipment_records WHERE farm_id = ? AND gender = ?
"""


def _rows(conn, farm_id: int, gender: str, year: int | None):
    sql = SELECT + (" AND slaughter_year = ?" if year else "")
    return conn.execute(sql, (farm_id, gender, *((year,) if year else ()))).fetchall()


def _pct(n: int, total: int) -> float:
    return round(n * 100.0 / total, 1) if total else 0.0


def grades(rows, nat_q: dict | None, nat_y: dict | None) -> dict:
    """육질·육량 등급별 두수와 비율, 육질×육량 교차표. nat_q/nat_y 는 그 해 전국 비율(%)."""
    total = len(rows)
    q_cnt = {q: 0 for q in QUALITY}
    y_cnt = {y: 0 for y in YIELD}
    cross = {q: {y: 0 for y in YIELD} for q in QUALITY}
    other = 0
    for r in rows:
        q, y = r["grade_quality"], r["grade_yield"]
        if q in q_cnt:
            q_cnt[q] += 1
            if y in y_cnt:
                cross[q][y] += 1
        else:
            other += 1                       # 등외(D)·빈칸
        if y in y_cnt:
            y_cnt[y] += 1
    nat_q, nat_y = nat_q or {}, nat_y or {}
    return {
        "n": total, "other": other,
        "quality": [{"grade": q, "count": q_cnt[q], "rate": _pct(q_cnt[q], total), "national": nat_q.get(q)} for q in QUALITY],
        "yield": [{"grade": y, "count": y_cnt[y], "rate": _pct(y_cnt[y], total), "national": nat_y.get(y)} for y in YIELD],
        "cross": [[cross[q][y] for y in YIELD] for q in QUALITY],
        "q1plus": _pct(q_cnt["1++"] + q_cnt["1+"], total),
        "nat_q1plus": nat_q.get("1+이상"),
    }


def _stat(values: list[float]) -> dict:
    m = sum(values) / len(values)
    sd = math.sqrt(sum((v - m) ** 2 for v in values) / len(values))
    return {"values": values, "avg": round(m, 1), "sd": round(sd, 1), "min": min(values), "max": max(values)}


def spread(rows, nat_weight: float | None, nat_bms: float | None) -> dict:
    """개체마다 도체중·BMS 점, 평균·표준편차(모집단), 도체중 하위 20% 와 그 개체를 빼면 평균이 얼마나 오르는지."""
    w = [r for r in rows if r["carcass_weight"] is not None]
    if len(w) < SPREAD_MIN:
        return {"has_data": False, "n": len(w), "min_n": SPREAD_MIN}
    weights = [float(r["carcass_weight"]) for r in w]
    bms = [float(r["bms"]) for r in rows if r["bms"] is not None]
    ordered = sorted(w, key=lambda r: float(r["carcass_weight"]))
    k = max(1, round(len(ordered) * BOTTOM_SHARE))
    rest = [float(r["carcass_weight"]) for r in ordered[k:]]
    lift = round(sum(rest) / len(rest) - sum(weights) / len(weights), 1)
    num = lambda v: None if v is None else float(v)
    return {
        "has_data": True, "n": len(w),
        "weight": {**_stat(weights), "national": nat_weight},
        "bms": ({**_stat(bms), "national": nat_bms} if len(bms) >= SPREAD_MIN else None),
        "bottom_n": k, "lift": lift,
        "bottom": [{"animal_no": r["animal_no"], "carcass_weight": num(r["carcass_weight"]), "bms": num(r["bms"]),
                    "grade": f'{r["grade_quality"] or ""}{r["grade_yield"] or ""}' or "-", "backfat": num(r["backfat"]),
                    "month_age": num(r["month_age"])} for r in ordered[:min(k, BOTTOM_SHOW)]],
    }


# 한 장 요약 — 규칙으로 문장을 만든다(AI 아님). key: (항목 이름, 단위, 낮을수록 좋은가)
_METRIC = {
    "carcass_weight": ("도체중", "kg", False), "bms": ("근내지방도", "", False), "ribeye": ("등심단면적", "㎠", False),
    "backfat": ("등지방두께", "mm", True), "q1plus": ("1+ 이상 출현율", "%p", False), "c_grade": ("육량 C등급 비율", "%p", True),
    "month_age": ("출하월령", "개월", True),
}
_KPI = ["bms", "carcass_weight", "q1plus", "month_age"]


def _josa(word: str) -> str:
    """받침이 있으면 '이', 없으면 '가'."""
    ch = word[-1]
    return "이" if "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "가"


def _sentence(key: str, diff: float) -> str:
    name, unit, lower = _METRIC[key]
    amount = f"{abs(diff):.1f}{(' ' + unit) if unit and unit != '%p' else unit}"
    if key == "month_age":
        return f"출하월령이 전국보다 {amount} {'빠릅니다' if diff < 0 else '늦습니다'}."
    word = ("낮습니다" if diff < 0 else "높습니다") if key not in ("carcass_weight",) else ("가볍습니다" if diff < 0 else "무겁습니다")
    return f"{name}{_josa(name)} 전국보다 {amount} {word}."


def summary(values: dict, national: dict, sp: dict, trend: dict | None) -> dict:
    """values/national: {key: 농가값/전국값}. 잘하는 점·함께 볼 점을 격차가 큰(전국 대비 비율) 순으로 3개까지."""
    good, watch = [], []
    for key, (_, _, lower) in _METRIC.items():
        f, n = values.get(key), national.get(key)
        if f is None or n is None or not n:
            continue
        d = float(f) - float(n)
        if abs(d) < 0.05:
            continue
        better = d < 0 if lower else d > 0
        (good if better else watch).append((abs(d) / abs(float(n)), _sentence(key, d)))
    good = [s for _, s in sorted(good, reverse=True)[:3]]
    watch = [s for _, s in sorted(watch, reverse=True)[:3]]
    # 추이: 최근 3년 BMS 가 해마다 올랐거나 내렸으면 한 줄
    bms = (trend or {}).get("bms") or []
    if len(bms) >= 3 and None not in bms[-3:]:
        a, b, c = bms[-3:]
        if a < b < c:
            good.append(f"근내지방도가 3년 연속 올랐습니다 ({a:.1f} → {c:.1f}).")
        elif a > b > c:
            watch.append(f"근내지방도가 3년 연속 내렸습니다 ({a:.1f} → {c:.1f}).")
    if sp.get("has_data") and sp["lift"] >= 5:
        watch.append(f"도체중 하위 {sp['bottom_n']}두가 농가 평균을 {sp['lift']:.1f} kg 끌어내립니다.")
    if not watch:
        watch.append("모든 항목이 전국 평균 이상입니다. 지금 관리를 유지하세요.")
    kpis = []
    for key in _KPI:
        name, unit, lower = _METRIC[key]
        f, n = values.get(key), national.get(key)
        d = None if f is None or n is None else round(float(f) - float(n), 1)
        kpis.append({"key": key, "label": "1+등급 이상" if key == "q1plus" else name, "unit": "%" if key == "q1plus" else (unit or "BMS"),
                     "farm": None if f is None else float(f), "national": None if n is None else float(n), "diff": d,
                     "good": None if d is None else (d <= 0 if lower else d >= 0)})
    return {"kpis": kpis, "good": good, "watch": watch}


def build(conn, farm_id: int, gender: str, year: int | None, nat: dict, nat_year: int, values: dict, national: dict, trend: dict | None) -> dict:
    """화면·인쇄용 묶음. 한 부분이 실패해도 나머지는 보이게 부분마다 따로 잡는다."""
    rows = _rows(conn, farm_id, gender, year)
    out = {"gender": gender, "year": year, "national_year": nat_year, "n": len(rows)}
    try:
        out["grades"] = grades(rows, (nat.get("grade_quality") or {}).get(nat_year), (nat.get("grade_yield") or {}).get(nat_year))
    except Exception as e:                       # noqa: BLE001
        log.warning("등급 분포 계산 실패 (%s)", type(e).__name__)
        out["grades"] = None
    try:
        out["spread"] = spread(rows, national.get("carcass_weight"), national.get("bms"))
    except Exception as e:                       # noqa: BLE001
        log.warning("개체 편차 계산 실패 (%s)", type(e).__name__)
        out["spread"] = {"has_data": False, "n": len(rows), "min_n": SPREAD_MIN}
    try:
        out["summary"] = summary(values, national, out["spread"], trend)
    except Exception as e:                       # noqa: BLE001
        log.warning("한 장 요약 계산 실패 (%s)", type(e).__name__)
        out["summary"] = None
    log.info("추가 분석: 농가 %s · %s · %s · %d두", farm_id, gender, year or "전체", len(rows))
    return out
