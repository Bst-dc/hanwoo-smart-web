"""실제로 받은 단가를, 그 소를 출하한 달의 전국 평균(같은 성별·같은 등급)과 비교한다 (2026-12-28).

받은 단가(price_per_kg, 경매 낙찰가)가 있는 소만 된다. 등급이 같은 소끼리 견주므로 '육질'이 아니라 '얼마에 팔렸나'를 본다.
전 등급 평균과의 차이(vs_all)는 등급까지 합친 높고 낮음이다. 월령별 전국 단가는 없어서, 월령은 묶어 보여 주기만 한다.
"""
from . import auction

FIELDS = ("animal_no", "slaughter_date", "slaughter_year", "month_age", "carcass_weight", "grade_quality", "grade_yield",
          "price_per_kg")
SHOW = 5
COW_BANDS = [("36개월 미만", 0, 36), ("36~59개월", 36, 60), ("60개월 이상", 60, None)]
STEER_BANDS = [("30개월 미만", 0, 30), ("30~33개월", 30, 34), ("34개월 이상", 34, None)]


def _band(age, bands):
    if age is None:
        return None
    for label, lo, hi in bands:
        if float(age) >= lo and (hi is None or float(age) < hi):
            return label
    return None


def _sum(label, items) -> dict:
    """단가와 차이는 도체중으로 가중한 평균 — 차이의 부호가 차액 합계와 늘 같다."""
    def mean(key):
        used = [i for i in items if i[key] is not None]
        kg = sum(i["weight"] for i in used)
        return round(sum(i[key] * i["weight"] for i in used) / kg) if kg else None
    return {"label": label, "count": len(items), "price": mean("price"), "average": mean("average"), "diff": mean("diff"),
            "diff_total": sum(i["amount"] for i in items), "above": sum(i["diff"] > 0 for i in items),
            "below": sum(i["diff"] < 0 for i in items), "vs_all": mean("vs_all")}


def build(conn, farm_id: int, gender: str, year: int | None = None) -> dict | None:
    """year 가 없으면 2020년부터 전부. 받은 단가가 있는 소가 없으면 None."""
    sql = f"SELECT {', '.join(FIELDS)} FROM shipment_records WHERE farm_id = ? AND gender = ?" + (" AND slaughter_year = ?" if year else "")
    rows = conn.execute(sql, (farm_id, gender, year) if year else (farm_id, gender)).fetchall()
    bands = COW_BANDS if gender == "암" else STEER_BANDS
    items = []
    for r in rows:
        price, weight = r["price_per_kg"], r["carcass_weight"]
        if not price or float(price) <= 0 or weight is None:
            continue
        period = str(r["slaughter_date"] or "")[:7]
        avg = auction.month_price(period, gender, r["grade_quality"])
        if avg is None:
            continue
        every = auction.month_price(period, gender, "평균")
        diff = float(price) - avg
        items.append({"animal_no": r["animal_no"], "year": r["slaughter_year"], "month": period,
                      "month_age": None if r["month_age"] is None else float(r["month_age"]),
                      "band": _band(r["month_age"], bands), "grade": f'{r["grade_quality"] or ""}{r["grade_yield"] or ""}',
                      "weight": float(weight), "price": float(price), "average": avg, "diff": round(diff),
                      "amount": int(round(diff * float(weight))), "vs_all": None if every is None else round(float(price) - every)})
    if not items:
        return None
    by_diff = sorted(items, key=lambda i: i["diff"])
    return {
        "gender": gender, "total": _sum("전체", items), "without_price": len(rows) - len(items),
        "by_year": [_sum(f"{y}년", [i for i in items if i["year"] == y]) for y in sorted({i["year"] for i in items if i["year"]})],
        "by_band": [_sum(b, v) for b, _, _ in bands if (v := [i for i in items if i["band"] == b])],
        "high": [i for i in reversed(by_diff) if i["diff"] > 0][:SHOW], "low": [i for i in by_diff if i["diff"] < 0][:SHOW],
    }
