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

    # 4. 컨설팅 전·후 개선 효과 (농가별 최초 방문일 기준, 전체 출하성적 대상)
    ship_by_farm = defaultdict(list)
    for r in all_shipments:
        if r["slaughter_date"]:
            ship_by_farm[r["farm_id"]].append(r)

    before_all = []
    after_all = []
    farm_comparisons = []
    for fid, vs in visits_by_farm.items():
        dates = sorted(str(v["visit_date"]) for v in vs if v.get("visit_date"))
        if not dates:
            continue
        first_date = dates[0]
        f_ships = ship_by_farm.get(fid, [])
        bef = [r for r in f_ships if str(r["slaughter_date"]) < first_date]
        aft = [r for r in f_ships if str(r["slaughter_date"]) >= first_date]
        if not bef or not aft:
            continue
        before_all.extend(bef)
        after_all.extend(aft)
        bs = _summarize_shipments(bef)
        as_ = _summarize_shipments(aft)
        dq = _diff(as_["q1plus"], bs["q1plus"])
        dw = _diff(as_["carcass_weight"], bs["carcass_weight"])
        dp = _diff(as_["price_per_kg"], bs["price_per_kg"], 0)
        dt = _diff(as_["total_price"], bs["total_price"], 0)
        improved = (dq is not None and dq > 0) or (dq == 0 and dp is not None and dp > 0)
        farm_comparisons.append({
            "farm_id": fid,
            "farm_name": farm_map[fid]["farm_name"],
            "region": farm_map[fid]["region"] or "",
            "first_visit_date": first_date,
            "visit_count": len(vs),
            "before_heads": bs["heads"],
            "after_heads": as_["heads"],
            "before_q1plus": bs["q1plus"],
            "after_q1plus": as_["q1plus"],
            "delta_q1plus": dq,
            "before_weight": bs["carcass_weight"],
            "after_weight": as_["carcass_weight"],
            "delta_weight": dw,
            "before_bms": bs["bms"],
            "after_bms": as_["bms"],
            "before_age": bs["month_age"],
            "after_age": as_["month_age"],
            "before_price": bs["price_per_kg"],
            "after_price": as_["price_per_kg"],
            "delta_price": dp,
            "before_total": bs["total_price"],
            "after_total": as_["total_price"],
            "delta_total": dt,
            "improved": improved,
        })

    bef_sum = _summarize_shipments(before_all)
    aft_sum = _summarize_shipments(after_all)
    improved_cnt = sum(1 for c in farm_comparisons if c["improved"])
    farm_comparisons.sort(
        key=lambda c: (
            c["delta_q1plus"] if c["delta_q1plus"] is not None else -999,
            c["delta_weight"] if c["delta_weight"] is not None else -999,
        ),
        reverse=True,
    )

    ba_keys = ("q1plus", "q1pp", "carcass_weight", "bms", "month_age", "price_per_kg", "total_price")
    ba_delta = {
        k: _diff(aft_sum[k], bef_sum[k], 0 if k in ("price_per_kg", "total_price") else 1)
        for k in ba_keys
    }

    before_after = {
        "comparable_farms": len(farm_comparisons),
        "improved_farms": improved_cnt,
        "improved_rate": _pct(improved_cnt, len(farm_comparisons)),
        "small_sample": len(farm_comparisons) < MIN_COMPARE_FARMS or aft_sum["heads"] < MIN_AFTER_HEADS,
        "before": bef_sum,
        "after": aft_sum,
        "delta": ba_delta,
        "top_farms": farm_comparisons[:5],
    }

    # 5. 농가 수익성 · 경제적 파급효과
    delta_total_head = ba_delta["total_price"]
    est_total_gain = (
        round(delta_total_head * aft_sum["priced_heads"])
        if delta_total_head is not None and aft_sum["priced_heads"]
        else None
    )
    economics = {
        "priced_heads": perf_sum["priced_heads"],
        "min_priced_heads": MIN_PRICED_HEADS,
        "before_priced_heads": bef_sum["priced_heads"],
        "avg_price_per_kg": perf_sum["price_per_kg"],
        "avg_total_price": perf_sum["total_price"],
        "before_avg_price_per_kg": bef_sum["price_per_kg"],
        "after_avg_price_per_kg": aft_sum["price_per_kg"],
        "delta_price_per_kg": ba_delta["price_per_kg"],
        "before_avg_total_price": bef_sum["total_price"],
        "after_avg_total_price": aft_sum["total_price"],
        "delta_total_price_per_head": delta_total_head,
        "after_priced_heads": aft_sum["priced_heads"],
        "estimated_total_gain": est_total_gain,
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
