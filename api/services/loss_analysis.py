"""놓친 돈 진단 · 개월령별 출하 분석 — 농가 개체별 출하성적을 음성공판장 등급별 경락단가로 환산한다.

- quality_loss: BMS 로는 더 높은 등급인데 낮게 판정된 개체(강등)와, BMS 가 한 단계만 더 높았으면 등급이 오를 개체(경계)의 금액.
- fat_excess: 육량등급 C 개체 수와 등지방. 경락단가표는 육질등급 기준이라 육량등급은 금액으로 바꾸지 않는다.
- age_bands: 개월령 구간별 두당 추정 매출과 구간 사이 월당 증가분. **사료비는 빼지 않은 매출**이다(사료 단가 자료가 없다).

모든 금액은 실측이 아니라 경락단가 × 도체중 추정이다(운영 자료의 99% 가까이 total_price 가 비어 있다).
단가를 모르는 등급은 금액을 지어내지 않고 건너뛴다(unpriced_count).
순수 계산이라 DB 를 읽는 부분(build)만 따로 두었다.
"""
import logging

import pandas as pd

log = logging.getLogger("consulting.loss_analysis")

RANK = {"3": 1, "2": 2, "1": 3, "1+": 4, "1++": 5}
BY_RANK = {v: k for k, v in RANK.items()}
TOP_N = 5                     # 표에 보여 줄 개체 수
MIN_N = 5                     # 개월령 구간이 이 두수보다 적으면 '표본 적음'
# 개월령 구간 (하한, 상한 포함, 이름). 상한 None 은 그 이상 전부. 암소는 도태우(최대 220개월 넘음)가 섞여 따로 둔다.
BANDS_STEER = [(0, 27, "~27개월"), (28, 29, "28~29개월"), (30, 31, "30~31개월"), (32, 33, "32~33개월"), (34, None, "34개월~")]
BANDS_COW = [(0, 29, "~29개월"), (30, 35, "30~35개월"), (36, 47, "36~47개월"), (48, 71, "48~71개월"), (72, None, "72개월~")]


def expected_quality(bms):
    """BMS 번호가 가리키는 육질등급 (7 이상 1++, 6 1+, 4~5 1, 2~3 2, 1 3). 값이 없거나 범위 밖이면 None."""
    try:
        n = int(round(float(bms)))
    except (TypeError, ValueError):
        return None
    if n >= 7:
        return "1++" if n <= 9 else None
    return {6: "1+", 5: "1", 4: "1", 3: "2", 2: "2", 1: "3"}.get(n)


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _price(prices, grade):
    """등급 → kg당 단가. D 는 '등외'. 모르는 등급은 None."""
    return prices.get("등외" if grade == "D" else grade)


def _head(rows):
    """등급·도체중이 숫자로 쓸 수 있는 행만 (원본은 건드리지 않는다)."""
    return [r for r in rows if _num(r.get("carcass_weight")) is not None]


def quality_loss(rows, prices, top=TOP_N) -> dict:
    """강등 개체·경계 개체의 금액. rows 는 dict 목록(animal_no, bms, grade_quality, carcass_weight ...)."""
    down, border, low, unpriced, judged = [], [], 0, 0, 0
    for r in rows:
        actual = r.get("grade_quality")
        if actual in ("3", "D"):
            low += 1                                   # 3등급·등외 = 하위 등급 (BMS 가 있어도 센다)
        exp = expected_quality(r.get("bms"))
        w = _num(r.get("carcass_weight"))
        if actual not in RANK or exp is None or w is None:
            continue
        judged += 1
        a, e = RANK[actual], RANK[exp]
        if a < e:                                      # BMS 에 비해 낮게 판정
            pa, pe = _price(prices, actual), _price(prices, exp)
            if pa is None or pe is None:
                unpriced += 1
                continue
            down.append({"animal_no": r.get("animal_no"), "bms": _num(r.get("bms")), "expected": exp, "actual": actual,
                         "weight": w, "loss": int(round((pe - pa) * w))})
        elif a == e and a < RANK["1++"] and _is_band_top(r.get("bms")):
            nxt = BY_RANK[a + 1]
            pa, pn = _price(prices, actual), _price(prices, nxt)
            if pa is None or pn is None:
                unpriced += 1
                continue
            border.append({"animal_no": r.get("animal_no"), "bms": _num(r.get("bms")), "grade": actual, "next_grade": nxt,
                           "weight": w, "gain": int(round((pn - pa) * w))})
    down.sort(key=lambda x: -x["loss"])
    border.sort(key=lambda x: -x["gain"])
    n = len(rows)
    return {
        "head_count": n, "judged_count": judged, "unpriced_count": unpriced,
        "downgraded": {"count": len(down), "loss_total": sum(i["loss"] for i in down), "items": down[:top]},
        "borderline": {"count": len(border), "gain_total": sum(i["gain"] for i in border), "items": border[:top]},
        "low_grade": {"count": low, "rate": round(low * 100.0 / n, 1) if n else 0.0},
    }


def _is_band_top(bms) -> bool:
    """그 등급 BMS 범위의 맨 위 번호(1+ 는 6, 1 은 5, 2 는 3, 3 은 1) — 한 단계만 더 오르면 윗등급."""
    try:
        return int(round(float(bms))) in (6, 5, 3, 1)
    except (TypeError, ValueError):
        return False


def fat_excess(rows) -> dict:
    """육량등급 C 개체 수·비율과 등지방(C 와 A·B 비교). 금액은 계산하지 않는다."""
    graded = [r for r in rows if r.get("grade_yield") in ("A", "B", "C")]
    c = [r for r in graded if r["grade_yield"] == "C"]
    ab = [r for r in graded if r["grade_yield"] != "C"]

    def avg_bf(lst):
        v = [x for x in (_num(r.get("backfat")) for r in lst) if x is not None]
        return round(sum(v) / len(v), 1) if v else None

    return {"head_count": len(rows), "c_count": len(c), "c_rate": round(len(c) * 100.0 / len(graded), 1) if graded else 0.0,
            "c_avg_backfat": avg_bf(c), "ab_avg_backfat": avg_bf(ab)}


def _band_of(age, bands):
    for lo, hi, label in bands:
        if age >= lo and (hi is None or age <= hi):
            return label
    return None


def age_bands(rows, prices, gender, min_n=MIN_N) -> dict:
    """개월령 구간별 두당 추정 매출(도체중 × 등급 단가)과, 표본이 충분한 이웃 구간 사이의 월당 증가분."""
    bands = BANDS_COW if gender == "암" else BANDS_STEER
    recs = []
    for r in _head(rows):
        age = _num(r.get("month_age"))
        if age is None:
            continue
        p = _price(prices, r.get("grade_quality"))
        w = _num(r.get("carcass_weight"))
        recs.append({"band": _band_of(age, bands), "age": age, "w": w, "rev": (w * p) if p is not None else None,
                     "q1p": r.get("grade_quality") in ("1++", "1+"), "bf": _num(r.get("backfat")),
                     "c": r.get("grade_yield") == "C"})
    df = pd.DataFrame(recs, columns=["band", "age", "w", "rev", "q1p", "bf", "c"])
    out = []
    for _, _, label in bands:
        g = df[df["band"] == label]
        if g.empty:
            continue
        rev = g["rev"].dropna()
        bf = g["bf"].dropna()
        out.append({
            "label": label, "count": int(len(g)), "small_sample": len(g) < min_n,
            "avg_age": round(float(g["age"].mean()), 1), "avg_weight": round(float(g["w"].mean()), 1),
            "avg_revenue": int(round(float(rev.mean()))) if len(rev) else None,
            "q1plus_rate": round(float(g["q1p"].mean()) * 100, 1), "c_rate": round(float(g["c"].mean()) * 100, 1),
            "avg_backfat": round(float(bf.mean()), 1) if len(bf) else None})
    steps = []
    for a, b in zip(out, out[1:]):
        if a["small_sample"] or b["small_sample"] or a["avg_revenue"] is None or b["avg_revenue"] is None:
            continue
        months = round(b["avg_age"] - a["avg_age"], 1)
        if months <= 0:
            continue
        diff = b["avg_revenue"] - a["avg_revenue"]
        steps.append({"from": a["label"], "to": b["label"], "revenue_diff": diff, "months_diff": months,
                      "per_month": int(round(diff / months))})
    return {"gender": gender, "min_n": min_n, "bands": out, "steps": steps,
            "note": "사료비를 빼지 않은 추정 매출 기준입니다. 월당 증가분이 한 달 사료비·관리비보다 작으면 더 키울수록 손해입니다."}


def price_table(year, prices=None):
    """경락단가표와 근거 문구. prices 를 주면 축평원을 묻지 않는다(시험용)."""
    from . import report_data                       # report_data 도 이 모듈을 쓰므로 여기서 불러 순환을 피한다
    live = prices if prices is not None else report_data.eumseong_prices(year)
    if live:
        return {**report_data.EUMSEONG_PRICES_2025, **live}, f"음성공판장 {year}년 육질등급별 경락단가 (축평원 OpenAPI)"
    return dict(report_data.EUMSEONG_PRICES_2025), "음성공판장 2025년 육질등급별 낙찰가 (고정값, 실시간 조회 실패로 대체)"


FIELDS = ("animal_no", "gender", "month_age", "carcass_weight", "grade_quality", "grade_yield", "bms", "backfat", "slaughter_year")


def build(conn, farm_id, gender, year=None, prices=None) -> dict:
    """한 농가·한 성별(+연도)의 놓친 돈·개월령 구간 분석. 출하 자료가 없으면 {'has_data': False}.
    실패해도 호출한 화면의 다른 부분을 막지 않도록 호출 쪽에서 감싼다."""
    sql = f"SELECT {', '.join(FIELDS)} FROM shipment_records WHERE farm_id = ? AND gender = ?" + (" AND slaughter_year = ?" if year else "")
    cur = conn.execute(sql, (farm_id, gender, year) if year else (farm_id, gender))
    rows = [{k: r[k] for k in FIELDS} for r in cur.fetchall()]       # 행은 이름으로 읽는다 (DB 어댑터 행 클래스 공통)
    if not rows:
        return {"has_data": False}
    price_year = year or max((int(r["slaughter_year"]) for r in rows if r["slaughter_year"] is not None), default=None)
    table, basis = price_table(price_year, prices)
    return {"has_data": True, "gender": gender, "year": year, "price_basis": basis,
            "quality": quality_loss(rows, table), "fat": fat_excess(rows), "age": age_bands(rows, table, gender)}


def for_prompt(loss: dict) -> dict:
    """AI 리포트용 요약 — 개체 목록(이력번호)은 빼고 건수·금액만 준다."""
    if not loss or not loss.get("has_data"):
        return {}
    q = loss["quality"]
    return {"가격_기준": loss["price_basis"], "출하두수": q["head_count"],
            "BMS보다_낮게_판정된_개체": {"두수": q["downgraded"]["count"], "추정_손실_합계원": q["downgraded"]["loss_total"]},
            "BMS_한단계만_오르면_등급상승_개체": {"두수": q["borderline"]["count"], "추정_이득_합계원": q["borderline"]["gain_total"]},
            "3등급_이하": q["low_grade"], "육량등급_C_과비": loss["fat"],
            "개월령_구간별_추정매출_사료비_제외": loss["age"]}
