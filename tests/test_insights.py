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
        s = insights.summary({}, {}, {"has_data": True, "lift": 17.0, "bottom_n": 1, "bms_lift": 0.7, "bms_bottom_n": 1}, None, span="최근 3년 ")
        self.assertEqual(s["watch"], ["최근 3년 근내지방도 하위 1두가 농가 평균을 0.7 끌어내립니다.",
                                      "최근 3년 도체중 하위 1두가 농가 평균을 17.0 kg 끌어내립니다."])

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
        self.assertEqual(ins["yield_cause"]["national"]["ribeye"], 88.8)       # 전국 암소 2025 단면적(기본값)


class SummaryTest(unittest.TestCase):
    VALUES = {"carcass_weight": 385.0, "bms": 5.8, "ribeye": 90.0, "backfat": 12.0, "q1plus": 50.0, "c_grade": 16.7, "month_age": 60.0}
    NAT = {"carcass_weight": 377.3, "bms": 4.7, "ribeye": 88.8, "backfat": 12.9, "q1plus": 36.9, "c_grade": 19.2, "month_age": 53.2}

    def test_sentences_ordered_by_relative_gap(self):
        s = insights.summary(self.VALUES, self.NAT, {"has_data": True, "lift": 17.0, "bottom_n": 1}, {"bms": [5.1, 5.6, 5.8]})
        # 비율 격차: q1plus 35.5% > bms 23.4% > c_grade 13.0% > ...
        self.assertEqual(s["good"][:3], ["1+ 이상 출현율이 전국보다 13.1%p 높습니다.",
                                         "근내지방도가 전국보다 1.1 높습니다.",
                                         "육량 C등급 비율이 전국보다 2.5%p 낮습니다."])
        self.assertIn("근내지방도가 3년 연속 올랐습니다 (5.1 → 5.8).", s["good"])
        self.assertEqual(s["watch"], ["출하월령이 전국보다 6.8 개월 늦습니다.", "도체중 하위 1두가 농가 평균을 17.0 kg 끌어내립니다."])
        k = {x["key"]: x for x in s["kpis"]}
        self.assertEqual([x["key"] for x in s["kpis"]], ["bms", "carcass_weight", "q1plus", "month_age"])
        self.assertEqual((k["month_age"]["diff"], k["month_age"]["good"]), (6.8, False))
        self.assertEqual((k["carcass_weight"]["diff"], k["carcass_weight"]["good"]), (7.7, True))

    def test_low_backfat_flag_moves_sentence_to_watch(self):
        # 도체중·등심이 전국보다 낮고 등지방도 낮으면 표는 등지방을 '개선필요'로 판정한다 → 요약도 '잘된 점'에 넣지 않는다(쪽 안에서 어긋나면 설명이 막힘)
        v = {"carcass_weight": 370.0, "bms": 5.5, "ribeye": 90.0, "backfat": 11.0}
        n = {"carcass_weight": 390.0, "bms": 5.0, "ribeye": 96.0, "backfat": 13.0}
        plain = insights.summary(v, n, {"has_data": False}, None)
        self.assertIn("등지방두께가 전국보다 2.0 mm 낮습니다.", plain["good"])               # 플래그가 없으면 예전처럼 잘된 점
        flagged = insights.summary(v, n, {"has_data": False}, None, low_backfat=True)
        self.assertFalse([t for t in flagged["good"] if "등지방" in t])
        self.assertIn("등지방두께가 전국보다 2.0 mm 낮고, 도체중·등심단면적도 전국보다 낮습니다.", flagged["watch"])

    def test_build_passes_the_comparison_flag(self):
        # 시험 자료: 도체중·등심이 전국보다 낮고 등지방도 낮은 농가 → 비교표 등지방 '개선필요', 요약은 보완할 점으로
        national_stats._cache.update(at=0.0, stats=None, source=None)
        cows = [(f"x{i}", 300, "1", "B", 8.0, 70.0) for i in range(6)]
        d = shipments.build(_conn_low(cows), 1, None, "암")
        bf = [c for c in d["comparison"] if c["item"].startswith("등지방")][0]
        self.assertEqual(bf["diagnosis"], "개선필요")
        self.assertFalse([t for t in d["insights"]["summary"]["good"] if "등지방" in t])
        self.assertTrue([t for t in d["insights"]["summary"]["watch"] if "등지방" in t])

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
        # 2024 소 1두를 더하면 최근 3년(2024·2025) 7두로 본다. 전국 값은 두 해의 평균.
        conn = _conn()
        conn.execute("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, carcass_weight, bms,
            grade_quality, grade_yield) VALUES (1, 'old', '암', '2024-05-01', 2024, 250, 2, '2', 'C')""")
        ins = shipments.build(conn, 1, None, "암")["insights"]
        self.assertEqual((ins["years"], ins["n"], ins["grades"]["quality"][3]["count"]), ([2024, 2025], 7, 1))
        # 암소 전국 1+이상: 2024 35.4, 2025 36.9 → 36.15 → 36.1 (반올림은 파이썬 round) / 도체중 371.0·377.3 → 374.2
        self.assertEqual(ins["grades"]["nat_q1plus"], round((35.4 + 36.9) / 2, 1))
        self.assertEqual(ins["spread"]["weight"]["national"], round((371.0 + 377.3) / 2, 1))
        by = {b["year"]: b for b in ins["grades"]["by_year"]}
        self.assertEqual((by[2024]["n"], by[2024]["quality"][3]["rate"], by[2024]["nat_q1plus"]), (1, 100.0, 35.4))
        self.assertEqual(ins["spread"]["bottom"][0]["year"], 2024)
        self.assertIn("최근 2년 도체중 하위", " ".join(ins["summary"]["watch"]))

    def test_nat_mean_skips_missing_years(self):
        self.assertEqual(insights.nat_mean({2024: {"C": 19.6}, 2026: {}}, [2024, 2025, 2026], "C"), 19.6)
        self.assertIsNone(insights.nat_mean({}, [2024], "C"))

if __name__ == "__main__":
    unittest.main()
