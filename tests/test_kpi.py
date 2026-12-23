"""농가 컨설팅 KPI 서비스·API 단위 시험."""
import sqlite3
import unittest
from unittest import mock
from datetime import datetime

from api.services import kpi
import db_schema


def _make_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db_schema.SQLITE_DDL)
    return conn


class KpiServiceTest(unittest.TestCase):
    def test_empty_db_returns_safe_structure(self):
        conn = _make_db()
        res = kpi.build(conn, now=datetime(2026, 12, 21))
        self.assertEqual(res["activity"]["total_farms"], 0)
        self.assertEqual(res["performance"]["heads"], 0)
        self.assertEqual(res["before_after"]["comparable_farms"], 0)
        self.assertIsNone(res["economics"]["estimated_total_gain"])

    def test_activity_performance_before_after_and_economics(self):
        conn = _make_db()
        conn.execute(
            "INSERT INTO farms (id, farm_name, region, total_heads, member_type) VALUES "
            "(1, '가온농장', '군위', 120, '조합원'),"
            "(2, '나래농장', '달성', 80, '비조합원')"
        )
        conn.execute(
            "INSERT INTO visits (id, farm_id, visit_number, visit_date, consultant_name) VALUES "
            "(10, 1, 1, '2025-06-01', '성태'),"
            "(11, 1, 2, '2025-11-01', '성태'),"
            "(12, 2, 1, '2025-07-01', '성태')"
        )
        conn.execute(
            "INSERT INTO field_surveys (visit_id, survey_data) VALUES (10, '{}')"
        )
        conn.execute(
            "INSERT INTO ai_reports (visit_id, report_mode, full_markdown) VALUES (10, '일반', '# 리포트')"
        )
        # 농가 1: 방문 전(2025-02) 2두(1+, 1) → 방문 후(2025-09) 2두(1++, 1+)
        conn.execute(
            "INSERT INTO shipment_records "
            "(farm_id, animal_no, gender, slaughter_date, slaughter_year, month_age, carcass_weight, "
            "grade_quality, grade_yield, bms, backfat, ribeye, price_per_kg, total_price) VALUES "
            "(1, 'A1', '거세', '2025-02-10', 2025, 31, 450, '1+', 'B', 6, 13, 94, 18000, 8100000),"
            "(1, 'A2', '거세', '2025-02-20', 2025, 32, 430, '1',  'C', 5, 16, 90, 16000, 6880000),"
            "(1, 'A3', '거세', '2025-09-10', 2025, 29, 480, '1++','A', 8, 11, 102, 22000, 10560000),"
            "(1, 'A4', '거세', '2025-09-20', 2025, 30, 470, '1+', 'B', 7, 12, 98, 20000, 9400000),"
            "(2, 'B1', '거세', '2025-08-01', 2025, 30, 460, '1+', 'B', 6, 14, 95, 19000, 8740000)"
        )

        with mock.patch.object(kpi, "MIN_PRICED_HEADS", 1):
            res = kpi.build(conn, member="전체", year="2025", gender="거세", now=datetime(2026, 12, 21))
        self.assertTrue(res["before_after"]["small_sample"])
        self.assertEqual(res["member_options"], ["전체", "조합원", "비조합원"])
        # 활동
        self.assertEqual(res["activity"]["total_farms"], 2)
        self.assertEqual(res["activity"]["visited_farms"], 2)
        self.assertEqual(res["activity"]["repeat_farms"], 1)
        self.assertEqual(res["activity"]["repeat_rate"], 50.0)
        self.assertEqual(res["activity"]["survey_farms"], 1)
        self.assertEqual(res["activity"]["report_count"], 1)

        # 성적 (5두 중 1+이상 4두 = 80.0%)
        self.assertEqual(res["performance"]["heads"], 5)
        q1plus = next(m for m in res["performance"]["metrics"] if m["key"] == "q1plus")
        self.assertEqual(q1plus["farm"], 80.0)

        # 전후 비교 (농가 1만 전/후 모두 존재: 50% → 100%, +50%p)
        ba = res["before_after"]
        self.assertEqual(ba["comparable_farms"], 1)
        self.assertEqual(ba["improved_farms"], 1)
        self.assertEqual(ba["improved_rate"], 100.0)
        self.assertEqual(ba["before"]["q1plus"], 50.0)
        self.assertEqual(ba["after"]["q1plus"], 100.0)
        self.assertEqual(ba["delta"]["q1plus"], 50.0)
        self.assertEqual(ba["delta"]["carcass_weight"], 35.0)
        self.assertEqual(ba["delta"]["month_age"], -2.0)
        self.assertEqual(ba["top_farms"][0]["farm_name"], "가온농장")

        # 수익성 (전 7,490,000원 → 후 9,980,000원, +2,490,000원/두 × 2두 = +4,980,000원)
        ec = res["economics"]
        self.assertEqual(ec["delta_total_price_per_head"], 2490000)
        self.assertEqual(ec["estimated_total_gain"], 4980000)

        # 조합원 필터 확인
        res_mem = kpi.build(conn, member="조합원", year="2025", gender="거세")
        self.assertEqual(res_mem["activity"]["total_farms"], 1)
        self.assertEqual(res_mem["performance"]["heads"], 4)

    def test_price_average_needs_enough_priced_heads(self):
        rows = [{"grade_quality": "1+", "grade_yield": "B", "carcass_weight": 450, "bms": 6, "ribeye": 95,
                 "backfat": 12, "month_age": 30, "price_per_kg": 18000, "total_price": 8000000}] * 4
        s = kpi._summarize_shipments(rows)
        self.assertEqual(s["priced_heads"], 4)
        self.assertIsNone(s["price_per_kg"])
        self.assertIsNone(s["total_price"])
        s5 = kpi._summarize_shipments(rows + [rows[0]])
        self.assertEqual(s5["price_per_kg"], 18000)

    def test_member_options_hide_empty_groups(self):
        conn = _make_db()
        conn.execute("INSERT INTO farms (id, farm_name, region, total_heads, member_type) VALUES (1, 'a', 'x', 1, '조합원')")
        self.assertEqual(kpi.build(conn)["member_options"], ["전체", "조합원"])


if __name__ == "__main__":
    unittest.main()
