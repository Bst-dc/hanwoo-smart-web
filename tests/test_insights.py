"""출하성적 추가 분석(등급 분포·개체 편차·한 장 요약) 검사 — 손으로 계산한 기대값과 비교한다.

실행: CONSULTING_LOCAL_ONLY=1 python -m unittest tests.test_insights
"""
import os
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CONSULTING_LOCAL_ONLY", "1")
os.environ.pop("KOSIS_API_KEY", None)

import db_schema  # noqa: E402
from api import national_stats  # noqa: E402
from api.services import insights, shipments  # noqa: E402

# (번호, 도체중, BMS, 육질, 육량) — 2025 암소 6두. 'D'(등외)는 육량·BMS 가 비어 있다(운영 자료와 같음).
COWS = [("a1", 300, 3, "3", "C"), ("a2", 350, 5, "1", "B"), ("a3", 400, 6, "1+", "B"),
        ("a4", 410, 7, "1++", "A"), ("a5", 420, None, "D", None), ("a6", 430, 8, "1++", "A")]


def _conn(cows=COWS):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db_schema.SQLITE_DDL)
    conn.execute("INSERT INTO farms (id, farm_name) VALUES (1, '가농가')")
    conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year,
        carcass_weight, bms, grade_quality, grade_yield, backfat, month_age) VALUES (1, ?, '암', '2025-05-01', 2025, ?, ?, ?, ?, 12, 60)""", cows)
    return conn


class GradesTest(unittest.TestCase):
    def test_counts_rates_and_cross_table(self):
        rows = insights._rows(_conn(), 1, "암", [2025])
        g = insights.grades(rows, {"1++": 15.4, "1+": 21.5, "1": 27.4, "2": 23.7, "3": 12.0, "1+이상": 36.9}, {"A": 29.1, "B": 51.3, "C": 19.2})
        self.assertEqual((g["n"], g["other"]), (6, 1))                    # 등외(D) 1두는 따로
        self.assertEqual([(q["grade"], q["count"], q["rate"]) for q in g["quality"]],
                         [("1++", 2, 33.3), ("1+", 1, 16.7), ("1", 1, 16.7), ("2", 0, 0.0), ("3", 1, 16.7)])
        self.assertEqual([(y["grade"], y["count"]) for y in g["yield"]], [("A", 2), ("B", 2), ("C", 1)])
        self.assertEqual(g["cross"], [[2, 0, 0], [0, 1, 0], [0, 1, 0], [0, 0, 0], [0, 0, 1]])   # 1++·1+·1·2·3 × A·B·C
        self.assertEqual((g["q1plus"], g["nat_q1plus"]), (50.0, 36.9))
        self.assertEqual(g["quality"][0]["national"], 15.4)

    def test_missing_national_year_gives_none(self):
        g = insights.grades(insights._rows(_conn(), 1, "암", None), None, None)
        self.assertIsNone(g["quality"][0]["national"])


class SpreadTest(unittest.TestCase):
    def test_bottom_20_percent_and_lift(self):
        sp = insights.spread(insights._rows(_conn(), 1, "암", [2025]), 377.3, 4.7)
        self.assertTrue(sp["has_data"])
        self.assertEqual([b["year"] for b in sp["by_year"]], [2025])
        self.assertEqual(sp["by_year"][0]["weight"]["avg"], 385.0)
        w = sp["weight"]
        # 평균 2310/6 = 385.0, 표준편차 sqrt(12550/6) = 45.7
        self.assertEqual((w["avg"], w["sd"], w["min"], w["max"], w["national"]), (385.0, 45.7, 300.0, 430.0, 377.3))
        self.assertEqual(sp["bms"]["avg"], 5.8)                          # BMS 빈 1두를 빼고 5두
        # 하위 20% = round(1.2) = 1두(300 kg). 빼면 2010/5 = 402.0 → +17.0
        self.assertEqual((sp["bottom_n"], sp["lift"]), (1, 17.0))
        self.assertEqual([b["animal_no"] for b in sp["bottom"]], ["a1"])
        self.assertEqual(sp["bottom"][0]["grade"], "3C")
        # 근내지방도 하위: BMS 있는 5두(3,5,6,7,8) 중 round(1.0)=1두(a1). 평균 5.8 → 빼면 26/4=6.5 → +0.7
        self.assertEqual((sp["bms_bottom_n"], sp["bms_lift"], [b["animal_no"] for b in sp["bms_bottom"]]), (1, 0.7, ["a1"]))

    def test_bms_ties_break_by_lighter_weight(self):
        cows = [("t1", 420, 4, "1", "B"), ("t2", 300, 4, "1", "B"), ("t3", 400, 6, "1+", "B"), ("t4", 410, 7, "1++", "A"),
                ("t5", 390, 8, "1++", "A"), ("t6", 380, 9, "1++", "A"), ("t7", 370, 9, "1++", "A"), ("t8", 360, 9, "1++", "A"),
                ("t9", 350, 9, "1++", "A"), ("t10", 340, 9, "1++", "A")]
        sp = insights.spread(insights._rows(_conn(cows), 1, "암", [2025]), None, None)
        self.assertEqual([b["animal_no"] for b in sp["bms_bottom"]], ["t2", "t1"])   # BMS 4 두 마리 중 가벼운 t2 먼저

    def test_bms_bottom_comes_before_weight_in_summary(self):
        s = insights.summary({}, {}, {"has_data": True, "lift": 17.0, "bottom_n": 2, "bms_lift": 0.7, "bms_bottom_n": 2}, None, span="2024~2026년 ")
        self.assertEqual(s["watch"], ["2024~2026년 근내지방도 하위 2두가 농가 평균을 0.7 끌어내립니다.",
                                      "2024~2026년 도체중 하위 2두가 농가 평균을 17.0 kg 끌어내립니다."])

    def test_bottom_of_one_head_is_not_a_sentence(self):
        # 8두 미만이면 하위 20% 가 1두뿐 — 소 한 마리 이야기라 요약에 쓰지 않는다(2027-01 토론 결정)
        s = insights.summary({}, {}, {"has_data": True, "lift": 17.0, "bottom_n": 1, "bms_lift": 0.7, "bms_bottom_n": 1}, None, span="2023년 ")
        self.assertFalse(any("하위" in w for w in s["watch"]))

    def test_few_heads_in_a_chosen_year_points_to_the_trend(self):
        s = insights.summary({}, {}, {"has_data": False}, None, judged={"bms": "두수 적음"}, single=True)
        self.assertIn("그 앞 해 성적", s["watch"][0])
        s = insights.summary({}, {}, {"has_data": False}, None, judged={"bms": "두수 적음"})
        self.assertIn("최근 3년 성적", s["watch"][0])

    def test_too_few_heads(self):
        sp = insights.spread(insights._rows(_conn(COWS[:4]), 1, "암", [2025]), 377.3, 4.7)
        self.assertEqual((sp["has_data"], sp["n"], sp["min_n"]), (False, 4, 5))


def _conn_yield(cows):
    """(번호, 도체중, 육질, 육량, 등지방, 등심단면적) — 2025 암소"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db_schema.SQLITE_DDL)
    conn.execute("INSERT INTO farms (id, farm_name) VALUES (1, '가농가')")
    conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, carcass_weight,
        grade_quality, grade_yield, backfat, ribeye) VALUES (1, ?, '암', '2025-05-01', 2025, ?, ?, ?, ?, ?)""", cows)
    return conn


_conn_low = _conn_yield          # 등지방 요약 시험이 쓰는 이름


class YieldCauseTest(unittest.TestCase):
    COWS = [("a1", 350, "1+", "A", 8.0, 100.0), ("a2", 360, "1+", "A", 9.0, 98.0),
            ("b1", 380, "1", "B", 12.0, 92.0), ("b2", 400, "1", "B", 13.0, 90.0),
            ("c1", 420, "1", "C", 18.0, 84.0), ("c2", 410, "1", "C", 16.0, 86.0),
            ("d1", 300, "D", None, 9.0, None)]            # 등외: 육량등급·등심단면적이 없어 뺀다

    def test_grade_means_and_c_versus_rest(self):
        yc = insights.yield_cause(insights._rows(_conn_yield(self.COWS), 1, "암", [2025]), 13.1, 96.3, 380.5)
        self.assertEqual((yc["has_data"], yc["n"], yc["c_count"]), (True, 6, 2))
        by = {g["grade"]: g for g in yc["by_grade"]}
        self.assertEqual((by["A"]["count"], by["A"]["backfat"], by["A"]["ribeye"], by["A"]["weight"]), (2, 8.5, 99.0, 355.0))
        self.assertEqual((by["B"]["backfat"], by["B"]["ribeye"], by["B"]["weight"]), (12.5, 91.0, 390.0))
        self.assertEqual((by["C"]["backfat"], by["C"]["ribeye"], by["C"]["weight"]), (17.0, 85.0, 415.0))
        # A·B 네 마리 평균: 등지방 10.5, 등심 95.0, 도체중 372.5 → C 와의 차이
        self.assertEqual(yc["diff"], {"backfat": 6.5, "ribeye": -10.0, "weight": 42.5})
        self.assertEqual(yc["national"], {"backfat": 13.1, "ribeye": 96.3, "weight": 380.5})
        self.assertEqual([c["animal_no"] for c in yc["c_items"]], ["c1", "c2"])        # 등지방 두꺼운 순
        self.assertEqual(len(yc["points"]), 6)

    def test_no_c_grade_has_no_diff(self):
        yc = insights.yield_cause(insights._rows(_conn_yield(self.COWS[:4] + [("b3", 390, "1", "B", 11.0, 93.0)]), 1, "암", [2025]), None, None, None)
        self.assertEqual((yc["has_data"], yc["c_count"], yc["diff"], yc["c_items"]), (True, 0, None, []))

    def test_too_few_points(self):
        yc = insights.yield_cause(insights._rows(_conn_yield(self.COWS[:4]), 1, "암", [2025]), 13.1, 96.3, 380.5)
        self.assertEqual((yc["has_data"], yc["n"], yc["min_n"]), (False, 4, 5))

    def test_attached_to_build(self):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        ins = shipments.build(_conn_yield(self.COWS), 1, None, "암")["insights"]
        self.assertTrue(ins["yield_cause"]["has_data"])
        self.assertEqual(ins["yield_cause"]["national"]["ribeye"], 88.8)       # 전국 암소 2025 단면적(통계연보)


class FactorSplitTest(unittest.TestCase):
    """육량지수 식(농식품부 2019.12.1)과 요인 분해. 손으로 계산할 수 있는 경우로 확인한다."""

    def test_index_matches_hand_calculation(self):
        # 암 등지방 10, 등심 90, 도체중 400 → [6.90137 - 9.446 + 28.6245 + 219.808] / 400 * 100 = 61.47...
        self.assertAlmostEqual(insights.yield_index("암", 10.0, 90.0, 400.0), (6.90137 - 9.446 + 28.6245 + 219.808) / 4.0, places=6)
        self.assertIsNone(insights.yield_index("수", 10.0, 90.0, 400.0))            # 식이 없는 성별
        self.assertIsNone(insights.yield_index("암", 10.0, 90.0, 0))

    def test_only_backfat_differs_gives_all_to_backfat(self):
        # 등지방만 1 mm 다르면 지수는 −100×a/도체중 = −100×0.9446/400 만큼, 나머지 요인은 0
        f = insights.factor_split("암", (10.0, 90.0, 400.0), (11.0, 90.0, 400.0))
        by = {p["key"]: p["points"] for p in f["parts"]}
        self.assertEqual(by["backfat"], round(-100 * 0.9446 / 400, 2))               # −0.24
        self.assertEqual((by["ribeye"], by["weight"]), (0.0, 0.0))
        self.assertEqual(f["diff"], by["backfat"])

    def test_only_ribeye_and_only_weight(self):
        f = insights.factor_split("거세", (10.0, 90.0, 450.0), (10.0, 100.0, 450.0))
        self.assertEqual({p["key"]: p["points"] for p in f["parts"]}["ribeye"], round(100 * 0.28293 * 10 / 450, 2))    # +0.63
        g = insights.factor_split("거세", (10.0, 90.0, 450.0), (10.0, 90.0, 500.0))
        self.assertEqual({p["key"]: p["points"] for p in g["parts"]}["weight"], g["diff"])

    def test_parts_add_up_to_the_difference(self):
        # 셋이 같이 움직여도 세 몫의 합이 총 차이와 같다(겹친 몫이 남지 않는다)
        ab, c = (10.777, 89.710, 365.041), (21.465, 89.549, 407.986)
        f = insights.factor_split("암", ab, c)
        total = insights.yield_index("암", *c) - insights.yield_index("암", *ab)
        self.assertAlmostEqual(sum(p["points"] for p in f["parts"]), total, delta=0.02)      # 각 몫을 소수 둘째 자리로 반올림한 오차
        self.assertEqual((f["threshold_a"], f["threshold_b"]), (61.83, 59.70))
        by = {p["key"]: p["points"] for p in f["parts"]}
        self.assertLess(by["backfat"], -2.0)                  # 등지방이 가장 큰 몫
        self.assertLess(abs(by["ribeye"]), 0.05)              # 등심은 거의 그대로

    def test_yield_cause_has_a_to_b_and_b_to_c_steps(self):
        cows = YieldCauseTest.COWS
        yc = insights.yield_cause(insights._rows(_conn_yield(cows), 1, "암", [2025]), 13.1, 96.3, 380.5, "암")
        f = yc["factors"]
        self.assertEqual((f["gender"], f["threshold_a"], f["threshold_b"]), ("암", 61.83, 59.70))
        self.assertEqual([(s["from_grade"], s["to_grade"], s["from_count"], s["to_count"]) for s in f["steps"]], [("A", "B", 2, 2), ("B", "C", 2, 2)])
        # 등급별 평균: A (8.5, 99.0, 355.0) · B (12.5, 91.0, 390.0) · C (17.0, 85.0, 415.0) 의 지수를 식으로 직접 계산
        k, a, b, c = 6.90137, 0.9446, 0.31805, 0.54952
        want = lambda bf, rib, w: (k - a * bf + b * rib + c * w) / w * 100
        ab, bc = f["steps"]
        self.assertAlmostEqual(ab["ab_index"], want(8.5, 99.0, 355.0), places=2)
        self.assertAlmostEqual(ab["c_index"], want(12.5, 91.0, 390.0), places=2)
        self.assertAlmostEqual(bc["ab_index"], want(12.5, 91.0, 390.0), places=2)
        self.assertAlmostEqual(bc["c_index"], want(17.0, 85.0, 415.0), places=2)
        self.assertAlmostEqual(sum(p["points"] for p in bc["parts"]), bc["diff"], delta=0.02)

    def test_steps_only_where_both_grades_exist_and_formula_exists(self):
        cows = YieldCauseTest.COWS
        rows = insights._rows(_conn_yield(cows), 1, "암", [2025])
        self.assertIsNone(insights.yield_cause(rows, None, None, None, "수")["factors"])         # 식이 없는 성별
        self.assertIsNone(insights.yield_cause(rows, None, None, None)["factors"])               # 성별을 안 줌
        no_c = insights._rows(_conn_yield(cows[:4] + [("b3", 390, "1", "B", 11.0, 93.0)]), 1, "암", [2025])
        self.assertEqual([(s["from_grade"], s["to_grade"]) for s in insights.yield_cause(no_c, None, None, None, "암")["factors"]["steps"]], [("A", "B")])
        no_a = insights._rows(_conn_yield(cows[2:6] + [("c3", 400, "1", "C", 15.0, 88.0)]), 1, "암", [2025])
        self.assertEqual([(s["from_grade"], s["to_grade"]) for s in insights.yield_cause(no_a, None, None, None, "암")["factors"]["steps"]], [("B", "C")])


class SummaryTest(unittest.TestCase):
    VALUES = {"carcass_weight": 385.0, "bms": 5.8, "ribeye": 90.0, "backfat": 12.0, "q1plus": 50.0, "c_grade": 16.7, "month_age": 60.0}
    NAT = {"carcass_weight": 377.3, "bms": 4.7, "ribeye": 88.8, "backfat": 12.9, "q1plus": 36.9, "c_grade": 19.2, "month_age": 53.2}

    def test_sentences_ordered_by_relative_gap(self):
        s = insights.summary(self.VALUES, self.NAT, {"has_data": True, "lift": 17.0, "bottom_n": 2}, {"bms": [5.1, 5.6, 5.8]})
        # 비율 격차: q1plus 35.5% > bms 23.4% > c_grade 13.0% > ...
        self.assertEqual(s["good"][:3], ["1+ 이상 출현율이 전국보다 13.1%p 높습니다.",
                                         "근내지방도가 전국보다 1.1 높습니다.",
                                         "육량 C등급 비율이 전국보다 2.5%p 낮습니다."])
        self.assertIn("근내지방도가 3년 연속 올랐습니다 (5.1 → 5.8).", s["good"])
        self.assertEqual(s["watch"], ["출하월령이 전국보다 6.8 개월 늦습니다.", "도체중 하위 2두가 농가 평균을 17.0 kg 끌어내립니다."])
        k = {x["key"]: x for x in s["kpis"]}
        self.assertEqual([x["key"] for x in s["kpis"]], ["bms", "carcass_weight", "q1plus", "month_age"])
        self.assertEqual((k["month_age"]["diff"], k["month_age"]["good"]), (6.8, False))
        self.assertEqual((k["carcass_weight"]["diff"], k["carcass_weight"]["good"]), (7.7, True))

    def test_low_backfat_flag_moves_sentence_to_watch(self):
        # 도체중·등심이 전국보다 낮고 등지방도 낮으면 표는 등지방을 '보완 필요'로 판정한다 → 요약도 '잘된 점'에 넣지 않는다(쪽 안에서 어긋나면 설명이 막힘)
        v = {"carcass_weight": 370.0, "bms": 5.5, "ribeye": 90.0, "backfat": 11.0}
        n = {"carcass_weight": 390.0, "bms": 5.0, "ribeye": 96.0, "backfat": 13.0}
        plain = insights.summary(v, n, {"has_data": False}, None)
        self.assertIn("등지방두께가 전국보다 2.0 mm 얇습니다.", plain["good"])               # 플래그가 없으면 예전처럼 잘된 점
        flagged = insights.summary(v, n, {"has_data": False}, None, low_backfat=True)
        self.assertFalse([t for t in flagged["good"] if "등지방" in t])
        self.assertIn("등지방두께가 전국보다 2.0 mm 얇고, 도체중·등심단면적도 전국보다 낮습니다.", flagged["watch"])

    def test_build_passes_the_comparison_flag(self):
        # 시험 자료: 도체중·등심이 전국보다 낮고 등지방도 낮은 농가 → 비교표 등지방 '보완 필요', 요약은 보완할 점으로
        national_stats._cache.update(at=0.0, stats=None, source=None)
        cows = [(f"x{i}", 300, "1", "B", 8.0, 70.0) for i in range(6)]
        d = shipments.build(_conn_low(cows), 1, None, "암")
        bf = [c for c in d["comparison"] if c["item"].startswith("등지방")][0]
        self.assertEqual(bf["diagnosis"], "보완 필요")
        self.assertFalse([t for t in d["insights"]["summary"]["good"] if "등지방" in t])
        self.assertTrue([t for t in d["insights"]["summary"]["watch"] if "등지방" in t])

    def test_thickness_and_area_words(self):
        self.assertEqual(insights._sentence("backfat", 2.1), "등지방두께가 전국보다 2.1 mm 두껍습니다.")
        self.assertEqual(insights._sentence("ribeye", -3.0), "등심단면적이 전국보다 3.0 ㎠ 좁습니다.")
        self.assertEqual(insights._sentence("ribeye", 3.0), "등심단면적이 전국보다 3.0 ㎠ 넓습니다.")

    def test_backfat_judged_normal_is_neither_good_nor_watch(self):
        """표가 '보통'이라고 한 등지방은 얇든 두껍든 요약에서 잘된 점·보완할 점으로 말하지 않는다."""
        for farm in (12.0, 13.8):
            s = insights.summary({"backfat": farm}, {"backfat": 13.0}, {"has_data": False}, None, judged={"backfat": "보통"})
            self.assertFalse([t for t in s["good"] + s["watch"] if "등지방" in t])

    def test_all_good_gives_keep_message(self):
        s = insights.summary({"bms": 6.0}, {"bms": 5.0}, {"has_data": False}, None)
        self.assertEqual(s["watch"], ["모든 항목이 전국 평균 이상입니다. 지금 관리를 유지하세요."])

    def test_weight_sentence_word(self):
        self.assertEqual(insights._sentence("carcass_weight", -3.0), "도체중이 전국보다 3.0 kg 가볍습니다.")
        self.assertEqual(insights._sentence("month_age", -4.0), "출하월령이 전국보다 4.0 개월 빠릅니다.")


class AttachedToShipmentsTest(unittest.TestCase):
    def test_build_includes_insights(self):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        d = shipments.build(_conn(), 1, None, "암")
        ins = d["insights"]
        self.assertEqual((ins["gender"], ins["n"], ins["years"]), ("암", 6, [2025]))
        self.assertEqual(ins["grades"]["nat_q1plus"], 36.9)
        self.assertEqual(ins["grades"]["by_year"][0]["year"], 2025)
        self.assertTrue(ins["spread"]["has_data"])
        self.assertEqual(len(ins["summary"]["kpis"]), 4)

    def test_uses_recent_three_years_and_national_mean(self):
        # 2024 소 1두를 더하면 최근 3년(2024·2025) 7두로 본다. 전국 값은 두 해를 농가 두수(1·6두)로 가중한 평균(2027-01).
        conn = _conn()
        conn.execute("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, carcass_weight, bms,
            grade_quality, grade_yield) VALUES (1, 'old', '암', '2024-05-01', 2024, 250, 2, '2', 'C')""")
        ins = shipments.build(conn, 1, None, "암")["insights"]
        self.assertEqual((ins["years"], ins["n"], ins["grades"]["quality"][3]["count"]), ([2024, 2025], 7, 1))
        # 암소 전국 1+이상: 2024 35.4(1두), 2025 36.9(6두) / 도체중 371.0·377.3(연보)
        self.assertEqual(ins["grades"]["nat_q1plus"], round((35.4 + 36.9 * 6) / 7, 1))
        self.assertEqual(ins["spread"]["weight"]["national"], round((371.0 + 377.3 * 6) / 7, 1))   # 전국 암소 도체중 2024·2025 (통계연보)
        by = {b["year"]: b for b in ins["grades"]["by_year"]}
        self.assertEqual((by[2024]["n"], by[2024]["quality"][3]["rate"], by[2024]["nat_q1plus"]), (1, 100.0, 35.4))
        self.assertEqual(ins["spread"]["bottom"][0]["year"], 2024)
        # 연도별로 나눈다: 각 해의 전국 값을 그 해와 비교 (2024 연보 371.0, 2025 연보 377.3)
        by = {b["year"]: b for b in ins["spread"]["by_year"]}
        self.assertEqual(sorted(by), [2024, 2025])
        self.assertEqual((by[2024]["n"], by[2024]["weight"]["avg"], by[2024]["weight"]["national"]), (1, 250.0, 371.0))
        self.assertEqual(by[2025]["weight"]["national"], 377.3)
        self.assertEqual(by[2024]["bms"]["national"], 4.6)
        self.assertEqual(ins["span"], "2024~2025년")                     # '최근' 대신 연도를 그대로 적는다
        self.assertNotIn("하위 1두", " ".join(ins["summary"]["watch"]))   # 7두면 하위 20% 가 1두 — 문장으로 쓰지 않는다

    def test_nat_mean_skips_missing_years(self):
        self.assertEqual(insights.nat_mean({2024: {"C": 19.6}, 2026: {}}, [2024, 2025, 2026], "C"), 19.6)
        self.assertIsNone(insights.nat_mean({}, [2024], "C"))

    def test_nat_mean_weighted_by_farm_heads(self):
        self.assertEqual(insights.nat_mean({2024: 10.0, 2025: 20.0}, [2024, 2025], weights={2024: 1, 2025: 3}), 17.5)
        self.assertEqual(insights.nat_mean({2024: 10.0, 2025: 20.0}, [2024, 2025], weights={2024: 0, 2025: 3}), 20.0)

if __name__ == "__main__":
    unittest.main()
