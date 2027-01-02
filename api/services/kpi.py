"""농가 컨설팅 KPI 보고서 계산 서비스.

4개 축(투입 활동 · 출하 성적 전국 비교 · 컨설팅 전/후 개선 효과 · 농가 수익성/경제적 효과)을
현재 DB(farms, visits, field_surveys, shipment_records, ai_reports)와 전국 평균(national_stats)으로 계산한다.
SQLite 와 PostgreSQL 모두에서 동일하게 동작하도록 집계는 단순 SELECT 후 Python 에서 수행한다.
"""
from collections import defaultdict
from datetime import datetime

from .. import national_stats

MEMBERS = ("전체", "조합원", "비조합원")
GENDERS = ("거세", "암")

# 단가·수취액은 기록된 두수가 이보다 적으면 평균을 내지 않는다(몇 두로 낸 평균이 전체처럼 보이는 것을 막는다)
MIN_PRICED_HEADS = 5
# 컨설팅 전·후 비교는 비교 가능한 농가·'후' 출하 두수가 이보다 적으면 참고용으로 알린다
MIN_COMPARE_FARMS = 5
MIN_AFTER_HEADS = 30


def _r(val, digits=1):
    return None if val is None else round(float(val), digits)


def _avg(vals, digits=1):
    nums = [float(v) for v in vals if v is not None]
    return round(sum(nums) / len(nums), digits) if nums else None


def _pct(num, den, digits=1):
    return round(num * 100.0 / den, digits) if den else None


def _diff(a, b, digits=1):
    if a is None or b is None:
        return None
    return round(a - b, digits)


def _nat_val(nat_g: dict, key: str, year: int):
    if key == "q1plus":
        return (nat_g.get("grade_quality", {}).get(year) or {}).get("1+이상")
    if key == "q1pp":
        return (nat_g.get("grade_quality", {}).get(year) or {}).get("1++")
    if key == "yield_ab":
        gy = nat_g.get("grade_yield", {}).get(year) or {}
        a, b = gy.get("A"), gy.get("B")
        if a is not None and b is not None:
            return round(a + b, 1)
        c = gy.get("C")
        return round(100.0 - c, 1) if c is not None else None
    mapping = {
        "carcass_weight": "도체중",
        "bms": "BMS",
        "ribeye": "단면적",
        "backfat": "등지방",
        "month_age": "출하월령",
    }
    return nat_g.get(mapping[key], {}).get(year)


def _nat_weighted(nat_g: dict, key: str, heads_by_year: dict[int, int]):
    pairs = [(v, n) for y, n in heads_by_year.items() if (v := _nat_val(nat_g, key, y)) is not None and n]
    total = sum(n for _, n in pairs)
    return round(sum(v * n for v, n in pairs) / total, 1) if total else None


# 컨설팅 전·후 비교 (2027-01 토론 결정 3C):
# - '후'는 첫 방문 12개월 뒤 출하부터 센다. 그 전에 나간 소는 컨설팅 전에 키운 소다(비육 기간 — 판단값).
# - '전'은 첫 방문 직전 12개월. 시작을 고정해야 옛 출하 자료가 더 들어와도 같은 농가 값이 바뀌지 않는다.
# - 농가마다 전·후 각 5두 이상인 농가만 넣고, 그런 농가가 5곳·후 30두를 채우기 전에는 '판단할 출하 아직 없음'.
# - 변화는 농가마다 '전국 대비 차이'의 전·후 변화로 낸다: 등급·BMS·도체중은 같은 해 전국값, 단가는 같은 달 전국 같은 성별
#   전 등급 평균. 시세·전국 흐름이 오른 만큼을 효과로 세지 않는다. 방문 안 한 농가와는 견주지 않는다(평균 회귀로 가짜 격차).
# - 농가별 변화를 '후' 두수로 가중해 합친다(두수 비중이 바뀌어 합계의 방향이 뒤집히는 일을 막는다).
LAG_MONTHS = 12
BEFORE_MONTHS = 12
MIN_FARM_HEADS = 5
EFFECT_KEYS = (("q1plus", "1+ 이상 출현율", "%p", "up"), ("bms", "근내지방도 (BMS)", "점", "up"),
               ("carcass_weight", "평균 도체중", "kg", "up"))


def _shift(d: str, months: int) -> str:
    """'YYYY-MM-DD' 를 months 개월 옮긴 날짜 글자 (말일은 그대로 두어도 글자 비교에는 문제없다)."""
    t = int(d[:4]) * 12 + int(d[5:7]) - 1 + months
    return f"{t // 12}-{t % 12 + 1:02d}-{d[8:10] or '01'}"


def _years(rows: list[dict]) -> dict[int, int]:
    out = defaultdict(int)
    for r in rows:
        if r["slaughter_year"]:
            out[int(r["slaughter_year"])] += 1
    return out


def _market_diffs(rows: list[dict], gender: str) -> tuple[list[float], list[float], list[float]]:
    """단가가 있는 소마다 (받은 단가, 같은 달 전국 같은 성별 전 등급 평균, 차이). 전국 값이 없는 달의 소는 뺀다."""
    from . import auction
    got, market, diff = [], [], []
    for r in rows:
        p = r["price_per_kg"]
        if p is None or float(p) <= 0 or not r["slaughter_date"]:
            continue
        m = auction.month_price(str(r["slaughter_date"])[:7], gender, "평균")
        if m is None:
            continue
        got.append(float(p)), market.append(float(m)), diff.append(float(p) - float(m))
    return got, market, diff


def _mean(v):
    return sum(v) / len(v) if v else None


def _var(v):
    m = _mean(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - 1) if len(v) > 1 else 0.0


def effect(visits_by_farm: dict, all_shipments: list[dict], farm_map: dict, nat_g: dict, gender: str) -> tuple[dict, dict]:
    """(전·후 개선 효과, 소득 효과). 위 머리말의 규칙."""
    ship_by_farm = defaultdict(list)
    for r in all_shipments:
        if r["slaughter_date"]:
            ship_by_farm[r["farm_id"]].append(r)
    status = {"visited_farms": 0, "farms_with_after": 0, "after_heads": 0, "waiting_heads": 0, "eligible_farms": 0,
              "eligible_after_heads": 0, "priced_farms": 0, "priced_after_heads": 0}
    farms, priced, bef_all, aft_all = [], [], [], []
    for fid, vs in visits_by_farm.items():
        dates = sorted(str(v["visit_date"]) for v in vs if v.get("visit_date"))
        if not dates:
            continue
        status["visited_farms"] += 1
        first = dates[0]
        rows = ship_by_farm.get(fid, [])
        bef = [r for r in rows if _shift(first, -BEFORE_MONTHS) <= str(r["slaughter_date"]) < first]
        aft = [r for r in rows if str(r["slaughter_date"]) >= _shift(first, LAG_MONTHS)]
        status["waiting_heads"] += sum(1 for r in rows if first <= str(r["slaughter_date"]) < _shift(first, LAG_MONTHS))
        if aft:
            status["farms_with_after"] += 1
            status["after_heads"] += len(aft)
        if len(bef) < MIN_FARM_HEADS or len(aft) < MIN_FARM_HEADS:
            continue
        status["eligible_farms"] += 1
        status["eligible_after_heads"] += len(aft)
        bef_all.extend(bef)
        aft_all.extend(aft)
        bs, as_ = _summarize_shipments(bef), _summarize_shipments(aft)
        item = {"farm_id": fid, "farm_name": farm_map[fid]["farm_name"], "region": farm_map[fid]["region"] or "",
                "first_visit_date": first, "visit_count": len(vs), "before_heads": len(bef), "after_heads": len(aft)}
        for key, *_ in EFFECT_KEYS:
            nb, na = _nat_weighted(nat_g, key, _years(bef)), _nat_weighted(nat_g, key, _years(aft))
            raw = _diff(as_[key], bs[key])
            nat = _diff(na, nb)
            item.update({f"before_{key}": bs[key], f"after_{key}": as_[key], f"raw_{key}": raw, f"nat_{key}": nat,
                         f"adj_{key}": _diff(raw, nat) if raw is not None and nat is not None else None})
        g_b, m_b, d_b = _market_diffs(bef, gender)
        g_a, m_a, d_a = _market_diffs(aft, gender)
        if len(d_b) >= MIN_FARM_HEADS and len(d_a) >= MIN_FARM_HEADS:
            w = _mean([float(r["carcass_weight"]) for r in aft if r["carcass_weight"] is not None]) or 0.0
            farm_part = _mean(d_a) - _mean(d_b)
            raw = _mean(g_a) - _mean(g_b)
            item.update(price_raw=round(raw), price_market=round(raw - farm_part), price_farm=round(farm_part))
            priced.append({"heads": len(d_a), "weight": w, "raw": raw, "farm": farm_part, "market": raw - farm_part,
                           "var": _var(d_a) / len(d_a) + _var(d_b) / len(d_b)})
            status["priced_farms"] += 1
            status["priced_after_heads"] += len(d_a)
        farms.append(item)

    ready = status["eligible_farms"] >= MIN_COMPARE_FARMS and status["eligible_after_heads"] >= MIN_AFTER_HEADS
    money_ready = status["priced_farms"] >= MIN_COMPARE_FARMS and status["priced_after_heads"] >= MIN_AFTER_HEADS
    metrics = []
    if ready:
        for key, label, unit, better in EFFECT_KEYS:
            pairs = [(f[f"adj_{key}"], f["after_heads"]) for f in farms if f[f"adj_{key}"] is not None]
            tot = sum(n for _, n in pairs)
            raw = [(f[f"raw_{key}"], f["after_heads"]) for f in farms if f[f"raw_{key}"] is not None]
            rtot = sum(n for _, n in raw)
            adj = round(sum(v * n for v, n in pairs) / tot, 1) if tot else None
            rv = round(sum(v * n for v, n in raw) / rtot, 1) if rtot else None
            metrics.append({"key": key, "label": label, "unit": unit, "better": better, "raw": rv,
                            "national": _diff(rv, adj) if rv is not None and adj is not None else None, "adjusted": adj})
    improved = sum(1 for f in farms if (f["adj_q1plus"] or 0) > 0) if ready else None
    farms.sort(key=lambda f: f["adj_q1plus"] if f["adj_q1plus"] is not None else -999, reverse=True)
    before_after = {
        "rule": {"lag_months": LAG_MONTHS, "before_months": BEFORE_MONTHS, "min_farm_heads": MIN_FARM_HEADS,
                 "min_farms": MIN_COMPARE_FARMS, "min_after_heads": MIN_AFTER_HEADS},
        "status": status, "ready": ready,
        "comparable_farms": status["eligible_farms"],
        "improved_farms": improved,
        "improved_rate": _pct(improved, len(farms)) if ready else None,
        "small_sample": not ready,
        "metrics": metrics,
        "before": _summarize_shipments(bef_all), "after": _summarize_shipments(aft_all),
        "top_farms": farms[:5] if ready else [],
    }
    money = {"money_ready": money_ready, "priced_farms": status["priced_farms"], "priced_after_heads": status["priced_after_heads"],
             "per_kg_raw": None, "per_kg_market": None, "per_kg_farm": None, "per_kg_noise": None, "uncertain": None,
             "estimated_total_gain": None, "gain_market": None, "gain_raw": None}
    if money_ready:
        heads = sum(p["heads"] for p in priced)
        avg = lambda k: sum(p[k] * p["heads"] for p in priced) / heads          # noqa: E731
        noise = 2 * (sum(p["var"] * p["heads"] ** 2 for p in priced) ** 0.5) / heads
        money.update(per_kg_raw=round(avg("raw")), per_kg_market=round(avg("market")), per_kg_farm=round(avg("farm")),
                     per_kg_noise=round(noise), uncertain=abs(avg("farm")) < noise,
                     estimated_total_gain=round(sum(p["farm"] * p["heads"] * p["weight"] for p in priced)),
                     gain_market=round(sum(p["market"] * p["heads"] * p["weight"] for p in priced)),
                     gain_raw=round(sum(p["raw"] * p["heads"] * p["weight"] for p in priced)))
    return before_after, money


def _summarize_shipments(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {
            "heads": 0,
            "q1pp": None,
            "q1plus": None,
            "carcass_weight": None,
            "bms": None,
            "ribeye": None,
            "backfat": None,
            "month_age": None,
            "yield_ab": None,
            "price_per_kg": None,
            "total_price": None,
            "priced_heads": 0,
        }
    q1pp = sum(1 for r in rows if r["grade_quality"] == "1++")
    q1plus = sum(1 for r in rows if r["grade_quality"] in ("1++", "1+"))
    y_rows = [r for r in rows if r["grade_yield"] in ("A", "B", "C")]
    y_ab = sum(1 for r in y_rows if r["grade_yield"] in ("A", "B"))
    prices = [float(r["price_per_kg"]) for r in rows if r["price_per_kg"] is not None and float(r["price_per_kg"]) > 0]
    totals = [float(r["total_price"]) for r in rows if r["total_price"] is not None and float(r["total_price"]) > 0]
    return {
        "heads": n,
        "q1pp": _pct(q1pp, n),
        "q1plus": _pct(q1plus, n),
        "carcass_weight": _avg([r["carcass_weight"] for r in rows]),
        "bms": _avg([r["bms"] for r in rows]),
        "ribeye": _avg([r["ribeye"] for r in rows]),
        "backfat": _avg([r["backfat"] for r in rows]),
        "month_age": _avg([r["month_age"] for r in rows]),
        "yield_ab": _pct(y_ab, len(y_rows)),
        "price_per_kg": round(sum(prices) / len(prices)) if len(prices) >= MIN_PRICED_HEADS else None,
        "total_price": round(sum(totals) / len(totals)) if len(totals) >= MIN_PRICED_HEADS else None,
        "priced_heads": len(totals),
    }


def build(conn, member: str = "전체", year: str = "전체", gender: str = "거세", now: datetime | None = None) -> dict:
    if member not in MEMBERS:
        raise ValueError(f"알 수 없는 농가 구분: {member}")
    if gender not in GENDERS:
        raise ValueError(f"알 수 없는 성별: {gender}")
    now = now or datetime.now()
    year_int = None if year in ("전체", "", None) else int(year)

    # 0. 화면에 보여 줄 농가 구분(농가가 하나도 없는 구분은 뺀다)
    present = {r["member_type"] for r in conn.execute("SELECT DISTINCT member_type FROM farms").fetchall()}
    member_options = ["전체"] + [m for m in MEMBERS[1:] if m in present]

    # 1. 농가 목록
    farm_sql = "SELECT id, farm_name, region, total_heads, member_type FROM farms"
    params = []
    if member != "전체":
        farm_sql += " WHERE member_type = ?"
        params.append(member)
    farms = [dict(r) for r in conn.execute(farm_sql, params).fetchall()]
    farm_map = {f["id"]: f for f in farms}
    farm_ids = set(farm_map.keys())

    # 2. 방문·현장조사·AI 리포트
    visits = [dict(r) for r in conn.execute(
        "SELECT id, farm_id, visit_number, visit_date, consultant_name FROM visits"
    ).fetchall() if r["farm_id"] in farm_ids]

    surveys = [dict(r) for r in conn.execute(
        "SELECT visit_id, survey_data FROM field_surveys WHERE survey_data IS NOT NULL"
    ).fetchall()]
    survey_visit_ids = {s["visit_id"] for s in surveys}

    reports = [dict(r) for r in conn.execute(
        "SELECT id, visit_id, report_mode, created_at FROM ai_reports"
    ).fetchall()]

    visit_by_id = {v["id"]: v for v in visits}
    visits_by_farm = defaultdict(list)
    for v in visits:
        visits_by_farm[v["farm_id"]].append(v)

    period_visits = [v for v in visits if year_int is None or str(v["visit_date"] or "").startswith(f"{year_int}-")]
    visited_farms_all = len(visits_by_farm)
    repeat_farms = sum(1 for vs in visits_by_farm.values() if len(vs) >= 2)
    survey_farms = len({visit_by_id[vid]["farm_id"] for vid in survey_visit_ids if vid in visit_by_id})
    valid_reports = [r for r in reports if r["visit_id"] in visit_by_id]
    period_reports = [
        r for r in valid_reports
        if year_int is None or str(visit_by_id[r["visit_id"]]["visit_date"] or "").startswith(f"{year_int}-")
    ]
    report_farms = len({visit_by_id[r["visit_id"]]["farm_id"] for r in period_reports})

    activity = {
        "total_farms": len(farms),
        "total_heads_raised": sum(int(f["total_heads"] or 0) for f in farms),
        "visited_farms": visited_farms_all,
        "repeat_farms": repeat_farms,
        "repeat_rate": _pct(repeat_farms, visited_farms_all),
        "total_visits": len(period_visits),
        "all_visits": len(visits),
        "avg_visits_per_farm": round(len(visits) / visited_farms_all, 1) if visited_farms_all else 0.0,
        "survey_farms": survey_farms,
        "survey_rate": _pct(survey_farms, len(farms)),
        "report_count": len(period_reports),
        "report_farms": report_farms,
    }

    # 3. 출하성적
    all_shipments = [dict(r) for r in conn.execute(
        "SELECT farm_id, gender, slaughter_date, slaughter_year, month_age, carcass_weight, "
        "grade_quality, grade_yield, bms, backfat, ribeye, price_per_kg, total_price "
        "FROM shipment_records WHERE gender = ?",
        (gender,),
    ).fetchall() if r["farm_id"] in farm_ids]

    available_years = sorted({int(r["slaughter_year"]) for r in all_shipments if r["slaughter_year"]}, reverse=True)
    shipments = [r for r in all_shipments if year_int is None or r["slaughter_year"] == year_int]

    nat, nat_source = national_stats.get()
    nat_g = nat.get(gender, {})

    heads_by_year = defaultdict(int)
    for r in shipments:
        if r["slaughter_year"]:
            heads_by_year[int(r["slaughter_year"])] += 1

    perf_sum = _summarize_shipments(shipments)
    metric_defs = [
        ("q1plus", "1+ 이상 출현율", "%", "up"),
        ("q1pp", "1++ 출현율", "%", "up"),
        ("carcass_weight", "평균 도체중", "kg", "up"),
        ("bms", "근내지방도 (BMS)", "점", "up"),
        ("ribeye", "등심단면적", "㎠", "up"),
        ("backfat", "등지방두께", "mm", "down"),
        ("month_age", "평균 출하월령", "개월", "down"),
        ("yield_ab", "육량 A·B 비율", "%", "up"),
    ]
    perf_metrics = []
    for key, label, unit, better in metric_defs:
        f_val = perf_sum[key]
        n_val = _nat_weighted(nat_g, key, heads_by_year) if heads_by_year else None
        perf_metrics.append({
            "key": key,
            "label": label,
            "unit": unit,
            "better": better,
            "farm": f_val,
            "national": n_val,
            "diff": _diff(f_val, n_val),
        })

    # 연도별 추이 (전체 기간)
    by_year = defaultdict(list)
    for r in all_shipments:
        if r["slaughter_year"]:
            by_year[int(r["slaughter_year"])].append(r)
    yearly = []
    for y in sorted(by_year.keys()):
        ys = _summarize_shipments(by_year[y])
        yearly.append({
            "year": y,
            "farms": len({r["farm_id"] for r in by_year[y]}),
            "heads": ys["heads"],
            "q1plus": ys["q1plus"],
            "q1pp": ys["q1pp"],
            "carcass_weight": ys["carcass_weight"],
            "bms": ys["bms"],
            "month_age": ys["month_age"],
            "price_per_kg": ys["price_per_kg"],
            "total_price": ys["total_price"],
            "nat_q1plus": _nat_val(nat_g, "q1plus", y),
            "nat_weight": _nat_val(nat_g, "carcass_weight", y),
        })

    performance = {
        "heads": perf_sum["heads"],
        "farms": len({r["farm_id"] for r in shipments}),
        "summary": perf_sum,
        "metrics": perf_metrics,
        "yearly": yearly,
    }

    # 4·5. 컨설팅 전·후 개선 효과와 소득 효과 (2027-01 토론 결정 — effect() 머리말 참고)
    before_after, effect_money = effect(visits_by_farm, all_shipments, farm_map, nat_g, gender)
    economics = {
        "priced_heads": perf_sum["priced_heads"],
        "min_priced_heads": MIN_PRICED_HEADS,
        "avg_price_per_kg": perf_sum["price_per_kg"],
        "avg_total_price": perf_sum["total_price"],
        **effect_money,
    }

    return {
        "generated_at": now.strftime("%Y-%m-%d"),
        "filters": {"member": member, "year": "전체" if year_int is None else str(year_int), "gender": gender},
        "available_years": available_years,
        "member_options": member_options,
        "national_source": nat_source,
        "activity": activity,
        "performance": performance,
        "before_after": before_after,
        "economics": economics,
    }
