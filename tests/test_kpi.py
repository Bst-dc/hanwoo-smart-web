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

        # 전후 비교: 방문 뒤 3개월 만에 나간 소는 '후'로 세지 않는다(첫 방문 12개월 뒤부터, 2027-01 토론 결정)
        ba = res["before_after"]
        self.assertEqual(ba["comparable_farms"], 0)
        self.assertFalse(ba["ready"])
        self.assertIsNone(ba["improved_farms"])
        self.assertEqual(ba["top_farms"], [])
        self.assertEqual((ba["status"]["visited_farms"], ba["status"]["waiting_heads"], ba["status"]["after_heads"]), (2, 3, 0))

        # 금액은 조건을 채우기 전에는 내지 않는다
        ec = res["economics"]
        self.assertFalse(ec["money_ready"])
        self.assertIsNone(ec["estimated_total_gain"])

        # 조합원 필터 확인
        res_mem = kpi.build(conn, member="조합원", year="2025", gender="거세")
        self.assertEqual(res_mem["activity"]["total_farms"], 1)
        self.assertEqual(res_mem["performance"]["heads"], 4)

    def test_effect_is_market_adjusted_and_needs_five_farms(self):
        from api.services import auction
        conn = _make_db()
        rows = []
        for f in range(1, 6):
            conn.execute("INSERT INTO farms (id, farm_name, region, total_heads, member_type) VALUES (?, ?, '군위', 50, '조합원')", (f, f"농가{f}"))
            conn.execute("INSERT INTO visits (farm_id, visit_number, visit_date) VALUES (?, 1, '2024-06-01')", (f,))
            for i in range(5):        # 전: 첫 방문 직전 12개월(2023-09), 1+ 2두(40%)
                rows.append((f, f"b{f}{i}", "2023-09-15", 2023, 450, "1+" if i < 2 else "2", 18000 + f * 100))
            for i in range(6):        # 후: 12개월 뒤(2025-09), 1+ 3두(50%)
                rows.append((f, f"a{f}{i}", "2025-09-15", 2025, 480, "1+" if i < 3 else "2", 21000 + f * 100))
            rows.append((f, f"old{f}", "2022-01-15", 2022, 300, "3", 9000))        # 12개월보다 앞 — '전'에 넣지 않는다
            rows.append((f, f"mid{f}", "2024-12-15", 2024, 500, "1++", 30000))     # 첫 방문 뒤 12개월 안 — 세지 않는다
        conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, month_age,
            carcass_weight, grade_quality, grade_yield, bms, backfat, ribeye, price_per_kg, total_price)
            VALUES (?, ?, '거세', ?, ?, 30, ?, ?, 'B', 6, 12, 95, ?, 0)""", rows)
        # 4곳만이면 아직 판단하지 않는다
        with mock.patch.object(kpi, "MIN_COMPARE_FARMS", 6):
            ba = kpi.build(conn, gender="거세", now=datetime(2026, 12, 21))["before_after"]
        self.assertFalse(ba["ready"])
        self.assertEqual(ba["metrics"], [])
        res = kpi.build(conn, gender="거세", now=datetime(2026, 12, 21))
        ba, ec = res["before_after"], res["economics"]
        self.assertTrue(ba["ready"])
        self.assertEqual((ba["comparable_farms"], ba["status"]["eligible_after_heads"], ba["status"]["waiting_heads"]), (5, 30, 5))
        self.assertEqual((ba["before"]["heads"], ba["after"]["heads"]), (25, 30))
        q = next(m for m in ba["metrics"] if m["key"] == "q1plus")
        nat = kpi.national_stats.get()[0]["거세"]["grade_quality"]
        nat_change = round(nat[2025]["1+이상"] - nat[2023]["1+이상"], 1)
        self.assertEqual(q["raw"], 10.0)                                 # 40% → 50%
        self.assertAlmostEqual(q["adjusted"], round(10.0 - nat_change, 1), places=1)
        self.assertEqual(ba["improved_farms"], 5 if 10.0 - nat_change > 0 else 0)
        # 단가: 시세 변동(같은 달 전국 거세 전 등급 평균의 변화)과 농가 몫으로 나눈다
        m_b, m_a = auction.month_price("2023-09", "거세", "평균"), auction.month_price("2025-09", "거세", "평균")
        self.assertTrue(ec["money_ready"])
        self.assertEqual(ec["per_kg_raw"], 3000)
        self.assertEqual(ec["per_kg_market"], round(m_a - m_b))
        self.assertEqual(ec["per_kg_farm"], round(3000 - (m_a - m_b)))
        self.assertEqual(ec["estimated_total_gain"], round((3000 - (m_a - m_b)) * 6 * 480 * 5))
        self.assertEqual(ec["gain_raw"], 3000 * 6 * 480 * 5)

    def test_before_window_is_fixed_to_twelve_months(self):
        self.assertEqual(kpi._shift("2024-06-01", -12), "2023-06-01")
        self.assertEqual(kpi._shift("2024-01-31", 12), "2025-01-31")
        self.assertEqual(kpi._shift("2024-01-15", -1), "2023-12-15")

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
