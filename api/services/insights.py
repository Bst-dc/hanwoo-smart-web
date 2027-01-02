"""출하성적 추가 분석 (2026-12): 등급 분포 · 개체 편차 · 방문용 한 장 요약.

자료 범위(2026-12-10 사용자 요청으로 바꿈): 비교 성별(cmp_gender) 한 가지, '최근 3년 추이'와 같은 최근 3년의 모든 소.
한 해만 보면 두수가 적어(예: 6두) 편차·비율이 흔들린다. 전국 값은 해마다 다르므로 그 3년의 전국 값을 농가의 해마다 두수로 가중해 비교한다
(2027-01: 예전 단순 평균은 두수가 한 해에 몰린 농가에서 기준이 어긋났다).
연도를 직접 고르면(2027-01 토론 결정) 그 해 한 해만 본다 — 인쇄물 앞장(그 해 비교표)과 같은 소 이야기를 하게.
등급 분포는 합계와 함께 연도별 비율(그 해 전국 비율과 나란히)도 낸다.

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
BOTTOM_MIN = 2            # 요약의 '하위 N두' 문장은 하위가 2두 이상(8두 이상)일 때만

SELECT = """
SELECT animal_no, slaughter_year, carcass_weight, bms, grade_quality, grade_yield, backfat, ribeye, month_age
FROM shipment_records WHERE farm_id = ? AND gender = ?
"""


def _rows(conn, farm_id: int, gender: str, years: list[int] | None):
    """years 가 비어 있으면 모든 해."""
    years = list(years or [])
    sql = SELECT + (f" AND slaughter_year IN ({','.join('?' * len(years))})" if years else "")
    return conn.execute(sql, (farm_id, gender, *years)).fetchall()


def nat_mean(by_year: dict | None, years: list[int], key: str | None = None, weights: dict | None = None):
    """전국 값의 연도 평균. by_year: {연도: 값} 또는 {연도: {key: 값}}. weights: {연도: 농가 두수} — 주면 두수 가중.
    값이 있는 해만 평균, 하나도 없으면 None."""
    vals = []
    for y in years:
        v = (by_year or {}).get(y)
        if key is not None:
            v = (v or {}).get(key)
        w = 1 if weights is None else weights.get(y, 0)
        if v is not None and w:
            vals.append((float(v), w))
    total = sum(w for _, w in vals)
    return round(sum(v * w for v, w in vals) / total, 1) if total else None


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
        "few": total < SPREAD_MIN,          # 5두 미만: 화면은 두수만 보이고 전국 대비 차이·판정은 숨긴다
    }


def _stat(values: list[float], years: list) -> dict:
    m = sum(values) / len(values)
    sd = math.sqrt(sum((v - m) ** 2 for v in values) / len(values))
    return {"values": values, "years": years, "avg": round(m, 1), "sd": round(sd, 1), "min": min(values), "max": max(values)}


def _bottom(rows, key: str, tie: str | None = None):
    """key 가 낮은 순 하위 20%(최소 1두)와, 그 개체를 빼면 평균이 얼마나 오르나. tie: 값이 같을 때 더 낮은 쪽을 먼저(BMS 는 도체중)."""
    def sort_key(r):
        t = r[tie] if tie else None
        return (float(r[key]), float(t) if t is not None else float("inf"))
    ordered = sorted(rows, key=sort_key)
    k = max(1, round(len(ordered) * BOTTOM_SHARE))
    vals = [float(r[key]) for r in ordered]
    rest = vals[k:]
    lift = round(sum(rest) / len(rest) - sum(vals) / len(vals), 2 if key == "bms" else 1) if rest else 0.0
    return ordered, k, lift


def _item(r) -> dict:
    num = lambda v: None if v is None else float(v)
    return {"animal_no": r["animal_no"], "year": r["slaughter_year"], "carcass_weight": num(r["carcass_weight"]), "bms": num(r["bms"]),
            "grade": f'{r["grade_quality"] or ""}{r["grade_yield"] or ""}' or "-", "backfat": num(r["backfat"]), "month_age": num(r["month_age"])}


def _by_year(rows, nat_w: dict, nat_b: dict) -> list[dict]:
    """연도별 농가 평균·편차와 그 해 전국 값(연도마다 따로 비교한다)."""
    out = []
    for y in sorted({r["slaughter_year"] for r in rows if r["slaughter_year"] is not None}):
        ry = [r for r in rows if r["slaughter_year"] == y]
        w = [float(r["carcass_weight"]) for r in ry if r["carcass_weight"] is not None]
        b = [float(r["bms"]) for r in ry if r["bms"] is not None]
        if not w:
            continue
        item = {"year": y, "n": len(w), "weight": {**_stat(w, [y] * len(w)), "national": nat_w.get(y)}, "bms": None}
        if b:
            item["bms"] = {**_stat(b, [y] * len(b)), "national": nat_b.get(y)}
        out.append(item)
    return out


def spread(rows, nat_weight: float | None, nat_bms: float | None, nat_w_by_year: dict | None = None, nat_b_by_year: dict | None = None) -> dict:
    """개체마다 도체중·BMS 점, 평균·표준편차(모집단), 도체중·BMS 각각 하위 20% 와 그 개체를 빼면 평균이 얼마나 오르는지.
    by_year: 연도별 농가 평균과 그 해 전국 값(nat_*_by_year)."""
    w = [r for r in rows if r["carcass_weight"] is not None]
    if len(w) < SPREAD_MIN:
        return {"has_data": False, "n": len(w), "min_n": SPREAD_MIN}
    weights = [float(r["carcass_weight"]) for r in w]
    b_rows = [r for r in rows if r["bms"] is not None]
    bms = [float(r["bms"]) for r in b_rows]
    ordered, k, lift = _bottom(w, "carcass_weight")
    out = {
        "has_data": True, "n": len(w),
        "weight": {**_stat(weights, [r["slaughter_year"] for r in w]), "national": nat_weight},
        "bms": None,
        "bottom_n": k, "lift": lift, "bottom": [_item(r) for r in ordered[:min(k, BOTTOM_SHOW)]],
        "bms_bottom_n": 0, "bms_lift": None, "bms_bottom": [],
    }
    if len(bms) >= SPREAD_MIN:
        out["bms"] = {**_stat(bms, [r["slaughter_year"] for r in b_rows]), "national": nat_bms}
        b_ordered, bk, blift = _bottom(b_rows, "bms", tie="carcass_weight")
        out.update(bms_bottom_n=bk, bms_lift=blift, bms_bottom=[_item(r) for r in b_ordered[:min(bk, BOTTOM_SHOW)]])
    out["by_year"] = _by_year(rows, nat_w_by_year or {}, nat_b_by_year or {})
    return out


C_SHOW = 4                # 육량 C등급 소 목록은 최대 4두 (인쇄 한 쪽에 원인·산점도·표가 같이 들어가게)

# 한우 육량지수 식 — 농림축산식품부 보도자료(2019.11.25, 2019.12.1 시행). 성별마다 다르다.
# 육량지수 = [상수 − a×등지방(mm) + b×등심단면적(㎠) + c×도체중(kg)] ÷ 도체중 × 100 (정육률 예측값)
# 성별: (상수, a, b, c, A 기준, B 기준). 수소는 자료가 거의 없어 뺀다.
YIELD_FORMULA = {
    "암": (6.90137, 0.9446, 0.31805, 0.54952, 61.83, 59.70),
    "거세": (11.06398, 1.25149, 0.28293, 0.56781, 62.52, 60.40),
}
FACTORS = (("backfat", "등지방두께", "mm"), ("ribeye", "등심단면적", "㎠"), ("weight", "도체중", "kg"))


def yield_index(gender: str, backfat: float, ribeye: float, weight: float):
    """육량지수. 식이 없는 성별이거나 도체중이 0 이하면 None. 실제 등급은 이력제 값이 정답이고 이건 참고용이다
    (아주 가벼운 소는 5% 안팎 어긋난다 — 운영 자료 대조 2026-12-11)."""
    f = YIELD_FORMULA.get(gender)
    if f is None or not weight or weight <= 0:
        return None
    k, a, b, c, _, _ = f
    return (k - a * backfat + b * ribeye + c * weight) / weight * 100


def factor_split(gender: str, ab: tuple, c: tuple) -> dict | None:
    """A·B 소 평균(ab)에서 C 소 평균(c)으로 갈 때 육량지수 차이를 등지방·등심·도체중으로 나눈다.
    ab, c: (등지방, 등심, 도체중) 평균. 요인이 섞여 움직이는 몫이 남지 않게, 바뀌는 순서 6가지의 평균(Shapley)으로 나눠
    세 몫의 합이 총 차이와 정확히 같다."""
    from itertools import permutations
    f = YIELD_FORMULA.get(gender)
    if f is None:
        return None
    i_ab, i_c = yield_index(gender, *ab), yield_index(gender, *c)
    if i_ab is None or i_c is None:
        return None
    share = [0.0, 0.0, 0.0]
    orders = list(permutations(range(3)))
    for order in orders:
        cur = list(ab)
        prev = i_ab
        for k in order:
            cur[k] = c[k]
            now = yield_index(gender, *cur)
            share[k] += (now - prev) / len(orders)
            prev = now
    parts = [{"key": key, "label": label, "unit": unit, "from": round(ab[k], 1), "to": round(c[k], 1), "points": round(share[k], 2)}
             for k, (key, label, unit) in enumerate(FACTORS)]
    return {"gender": gender, "ab_index": round(i_ab, 2), "c_index": round(i_c, 2), "diff": round(i_c - i_ab, 2),
            "threshold_a": f[4], "threshold_b": f[5], "parts": parts}


def _mean(rows, key: str):
    return round(sum(float(r[key]) for r in rows) / len(rows), 1) if rows else None


def yield_cause(rows, nat_backfat: float | None, nat_ribeye: float | None, nat_weight: float | None, gender: str | None = None) -> dict:
    """육량등급(A~C)의 원인 보기 — 소마다 (등심단면적, 등지방, 도체중, 육량등급) 점과 등급별 평균, C 와 A·B 의 차이, C등급 소 목록.
    등지방·등심단면적·도체중·육량등급이 모두 있는 소만 쓴다(등외는 육량등급이 없다). SPREAD_MIN 두 미만이면 보지 않는다."""
    pts = [r for r in rows if r["backfat"] is not None and r["ribeye"] is not None and r["carcass_weight"] is not None and r["grade_yield"] in YIELD]
    if len(pts) < SPREAD_MIN:
        return {"has_data": False, "n": len(pts), "min_n": SPREAD_MIN}
    groups = {g: [r for r in pts if r["grade_yield"] == g] for g in YIELD}
    rest = groups["A"] + groups["B"]
    c = groups["C"]
    diff, factors = None, None
    if c and rest:
        d = lambda k: round(sum(float(r[k]) for r in c) / len(c) - sum(float(r[k]) for r in rest) / len(rest), 1)
        diff = {"backfat": d("backfat"), "ribeye": d("ribeye"), "weight": d("carcass_weight")}
    # 등급이 갈리는 이유(2026-12-11 사용자 요청): A→B 로 떨어지는 이유, B→C 로 떨어지는 이유를 각각 등지방·등심·도체중으로 나눈다.
    # 두 등급 모두 한 마리 이상 있을 때만 그 단계를 낸다. 식이 없는 성별(수 등)이면 factors 는 None.
    mean = lambda rs, k: sum(float(r[k]) for r in rs) / len(rs)
    point = lambda rs: (mean(rs, "backfat"), mean(rs, "ribeye"), mean(rs, "carcass_weight"))
    steps = []
    for hi, lo in (("A", "B"), ("B", "C")):
        if groups[hi] and groups[lo]:
            st = factor_split(gender, point(groups[hi]), point(groups[lo]))
            if st:
                st.update(from_grade=hi, to_grade=lo, from_count=len(groups[hi]), to_count=len(groups[lo]))
                steps.append(st)
    if steps:
        factors = {"gender": gender, "threshold_a": steps[0]["threshold_a"], "threshold_b": steps[0]["threshold_b"], "steps": steps}
    return {
        "has_data": True, "n": len(pts),
        "points": [{"grade": r["grade_yield"], "backfat": float(r["backfat"]), "ribeye": float(r["ribeye"]), "weight": float(r["carcass_weight"])} for r in pts],
        "by_grade": [{"grade": g, "count": len(groups[g]), "backfat": _mean(groups[g], "backfat"), "ribeye": _mean(groups[g], "ribeye"),
                      "weight": _mean(groups[g], "carcass_weight")} for g in YIELD],
        "national": {"backfat": nat_backfat, "ribeye": nat_ribeye, "weight": nat_weight},
        "diff": diff, "factors": factors, "c_count": len(c),
        "c_items": [{"animal_no": r["animal_no"], "year": r["slaughter_year"], "backfat": float(r["backfat"]), "ribeye": float(r["ribeye"]),
                     "weight": float(r["carcass_weight"])} for r in sorted(c, key=lambda r: -float(r["backfat"]))[:C_SHOW]],
    }


# 한 장 요약 — 규칙으로 문장을 만든다(AI 아님). key: (항목 이름, 단위, 낮을수록 좋은가)
_METRIC = {
    "carcass_weight": ("도체중", "kg", False), "bms": ("근내지방도", "", False), "ribeye": ("등심단면적", "㎠", False),
    "backfat": ("등지방두께", "mm", True), "q1plus": ("1+ 이상 출현율", "%p", False), "c_grade": ("육량 C등급 비율", "%p", True),
    "month_age": ("출하월령", "개월", True),
}
NEUTRAL = ("평균 수준", "두수 적음", "참고")      # shipments 의 판정 중 좋고 나쁨을 말하지 않는 것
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
    less, more = {"carcass_weight": ("가볍습니다", "무겁습니다"), "backfat": ("얇습니다", "두껍습니다"),
                  "ribeye": ("좁습니다", "넓습니다")}.get(key, ("낮습니다", "높습니다"))
    word = less if diff < 0 else more
    return f"{name}{_josa(name)} 전국보다 {amount} {word}."


def summary(values: dict, national: dict, sp: dict, trend: dict | None, span: str = "", low_backfat: bool = False,
            judged: dict | None = None, single: bool = False) -> dict:
    """judged: 비교표 판정 {key: 진단 문구}. '평균 수준'·'두수 적음'·'참고'인 항목은 잘된 점·보완할 점에 넣지 않아 표와 어긋나지 않게 한다.
    values/national: {key: 농가값/전국값}. 잘하는 점·함께 볼 점을 격차가 큰(전국 대비 비율) 순으로 3개까지.
    low_backfat: 비교표가 등지방을 얇다는 까닭으로 '보완 필요'로 판정한 경우(도체중·BMS·등심 중 2개 이상이 낮고 등지방도 낮음 — shipments._flag_low_backfat).
    이때 등지방이 낮다는 것은 '잘된 점'이 아니므로 '함께 볼 점'으로 보내, 같은 쪽의 표 판정과 어긋나지 않게 한다."""
    judged = judged or {}
    few = "두수 적음" in judged.values()
    good, watch = [], []
    for key, (_, _, lower) in _METRIC.items():
        f, n = values.get(key), national.get(key)
        if f is None or n is None or not n:
            continue
        d = float(f) - float(n)
        if abs(d) < 0.05 or judged.get(key) in NEUTRAL or (key == "backfat" and judged.get(key) == "보통"):
            continue
        better = d < 0 if lower else d > 0
        if key == "backfat" and low_backfat and d < 0:
            below = [_METRIC[k][0] for k in ("carcass_weight", "bms", "ribeye")
                     if values.get(k) is not None and national.get(k) is not None and float(values[k]) < float(national[k])]
            watch.append((abs(d) / abs(float(n)), f"등지방두께가 전국보다 {abs(d):.1f} mm 얇고, {'·'.join(below)}도 전국보다 낮습니다."))
            continue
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
    # 하위 개체: 근내지방도를 먼저(사용자 요청 2026-12-10), 그다음 도체중. 하위가 1두뿐(8두 미만)이면 소 한 마리 이야기라 쓰지 않는다.
    if sp.get("has_data") and (sp.get("bms_lift") or 0) >= 0.3 and sp.get("bms_bottom_n", 0) >= BOTTOM_MIN:
        watch.append(f"{span}근내지방도 하위 {sp['bms_bottom_n']}두가 농가 평균을 {sp['bms_lift']:.1f} 끌어내립니다.")
    if sp.get("has_data") and sp["lift"] >= 5 and sp.get("bottom_n", 0) >= BOTTOM_MIN:
        watch.append(f"{span}도체중 하위 {sp['bottom_n']}두가 농가 평균을 {sp['lift']:.1f} kg 끌어내립니다.")
    if few:
        watch.insert(0, "비교한 해의 출하가 5두 미만이라 한두 마리에 평균이 크게 흔들립니다. 판정하지 않았으니 "
                     + ("추이 그래프에서 그 앞 해 성적을 함께 보세요." if single else "최근 3년 성적을 함께 보세요."))
    if not watch:
        watch.append("전국 평균보다 뚜렷하게 못한 항목이 없습니다. 지금 관리를 유지하세요." if judged
                     else "모든 항목이 전국 평균 이상입니다. 지금 관리를 유지하세요.")
    kpis = []
    for key in _KPI:
        name, unit, lower = _METRIC[key]
        f, n = values.get(key), national.get(key)
        d = None if f is None or n is None else round(float(f) - float(n), 1)
        kpis.append({"key": key, "label": "1+등급 이상" if key == "q1plus" else name, "unit": "%" if key == "q1plus" else (unit or "BMS"),
                     "farm": None if f is None else float(f), "national": None if n is None else float(n), "diff": d,
                     "good": None if d is None or judged.get(key) in NEUTRAL else (d <= 0 if lower else d >= 0)})
    return {"kpis": kpis, "good": good, "watch": watch}


def span_label(years: list[int]) -> str:
    """'2024~2026년 ' 또는 '2023년 ' (요약 문장 앞에 붙이는 기간 — '최근' 대신 연도를 그대로 적는다)."""
    years = sorted(years or [])
    if not years:
        return ""
    return f"{years[0]}년 " if len(years) == 1 else f"{years[0]}~{years[-1]}년 "


def build(conn, farm_id: int, gender: str, years: list[int], nat: dict, values: dict, national: dict, trend: dict | None, low_backfat: bool = False,
          judged: dict | None = None, single: bool = False) -> dict:
    """화면·인쇄용 묶음. years: 최근 3년(오름차순) 또는 고른 해 하나(single). values/national: 전국 1:1 비교(한 해)의 농가값·전국값 — 한 장 요약용.
    한 부분이 실패해도 나머지는 보이게 부분마다 따로 잡는다."""
    years = sorted(years or [])
    rows = _rows(conn, farm_id, gender, years)
    heads = {y: sum(1 for r in rows if r["slaughter_year"] == y) for y in years}       # 전국 값 가중치
    gq, gy = nat.get("grade_quality") or {}, nat.get("grade_yield") or {}
    out = {"gender": gender, "years": years, "n": len(rows), "single": single, "span": span_label(years).strip()}
    try:
        g = grades(rows, {q: nat_mean(gq, years, q, heads) for q in QUALITY + ["1+이상"]}, {y: nat_mean(gy, years, y, heads) for y in YIELD})
        g["by_year"] = []
        for y in years:
            ry = [r for r in rows if r["slaughter_year"] == y]
            gy_ = grades(ry, gq.get(y), gy.get(y))
            g["by_year"].append({"year": y, "n": gy_["n"], "quality": [{"grade": q["grade"], "rate": q["rate"], "national": q["national"]} for q in gy_["quality"]],
                                 "q1plus": gy_["q1plus"], "nat_q1plus": gy_["nat_q1plus"]})
        out["grades"] = g
    except Exception as e:                       # noqa: BLE001
        log.warning("등급 분포 계산 실패 (%s)", type(e).__name__)
        out["grades"] = None
    try:
        out["spread"] = spread(rows, nat_mean(nat.get("도체중"), years, weights=heads), nat_mean(nat.get("BMS"), years, weights=heads),
                               nat.get("도체중") or {}, nat.get("BMS") or {})
    except Exception as e:                       # noqa: BLE001
        log.warning("개체 편차 계산 실패 (%s)", type(e).__name__)
        out["spread"] = {"has_data": False, "n": len(rows), "min_n": SPREAD_MIN}
    try:
        out["yield_cause"] = yield_cause(rows, nat_mean(nat.get("등지방"), years, weights=heads), nat_mean(nat.get("단면적"), years, weights=heads),
                                         nat_mean(nat.get("도체중"), years, weights=heads), gender)
    except Exception as e:                       # noqa: BLE001
        log.warning("육량등급 원인 계산 실패 (%s)", type(e).__name__)
        out["yield_cause"] = None
    try:
        out["summary"] = summary(values, national, out["spread"], trend, span=span_label(years), low_backfat=low_backfat, judged=judged,
                                 single=single)
    except Exception as e:                       # noqa: BLE001
        log.warning("한 장 요약 계산 실패 (%s)", type(e).__name__)
        out["summary"] = None
    log.info("추가 분석: 농가 %s · %s · %s · %d두", farm_id, gender, years, len(rows))
    return out
