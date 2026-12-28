"""성별 경락단가·받은 단가 비교·월령 3구간 시험 — 저장된 단가 파일만 쓴다(외부에 묻지 않음)."""
import os
import sqlite3
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CONSULTING_LOCAL_ONLY"] = "1"

import db_schema  # noqa: E402
from api import national_stats  # noqa: E402
from api.services import auction, price_compare, shipments  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(auction.ekape, "api_key", lambda: None)
        p.start()
        self.addCleanup(p.stop)


class TableTest(Base):
    def test_file_has_every_year_and_grade_for_both_sexes(self):
        for y in range(2020, 2027):
            for sex in ("암", "거세"):
                table, basis = auction.year_table(y, sex)
                self.assertEqual(set(table), set(auction.GRADE_KEYS), (y, sex))
                self.assertIn(str(y), basis)

    def test_cows_use_national_and_steers_use_eumseong(self):
        rows = auction._rows("2025", "암")
        self.assertEqual(auction.year_table(2025, "암")[0]["1+"], rows["1+"][2])
        self.assertEqual(auction.year_table(2025, "거세")[0]["1+"], auction._rows("2025", "거세")["1+"][0])
        self.assertLess(auction.year_table(2025, "암")[0]["1+"], auction.year_table(2025, "거세")[0]["1+"] * 1.05)

    def test_year_outside_the_file_uses_the_nearest(self):
        self.assertIn("2020년", auction.year_table(2012, "거세")[1])

    def test_month_price(self):
        self.assertEqual(auction.month_price("2025-03", "암", "1"), auction._rows("2025-03", "암")["1"][2])
        self.assertEqual(auction.month_price("2025-03", "암", "D"), auction._rows("2025-03", "암")["등외"][2])
        self.assertIsNone(auction.month_price("2019-03", "암", "1"))
        self.assertIsNone(auction.month_price("2025-03", "수", "1"))


def conn_with(rows):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db_schema.SQLITE_DDL)
    conn.execute("INSERT INTO farms (id, farm_name) VALUES (1, '가농가')")
    conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, month_age,
        carcass_weight, grade_quality, grade_yield, bms, price_per_kg, maturity) VALUES (1,?,?,?,?,?,?,?,'B',?,?,?)""", rows)
    return conn


class CompareTest(Base):
    def test_each_animal_against_its_own_month_and_grade(self):
        a = auction.month_price("2025-03", "암", "1")
        b = auction.month_price("2024-07", "암", "2")
        conn = conn_with([("up", "암", "2025-03-10", 2025, 40, 400, "1", 5, a + 1000, None),
                          ("down", "암", "2024-07-10", 2024, 70, 300, "2", 3, b - 2000, None),
                          ("noprice", "암", "2025-03-10", 2025, 30, 300, "1", 5, 0, None)])
        p = price_compare.build(conn, 1, "암")
        self.assertEqual((p["total"]["count"], p["total"]["above"], p["total"]["below"], p["without_price"]), (2, 1, 1, 1))
        self.assertEqual(p["total"]["diff_total"], 1000 * 400 - 2000 * 300)
        self.assertEqual(p["total"]["diff"], round((1000 * 400 - 2000 * 300) / 700))      # 도체중 가중 — 합계와 부호가 같다
        self.assertEqual([r["label"] for r in p["by_year"]], ["2024년", "2025년"])
        self.assertEqual([r["label"] for r in p["by_band"]], ["36~59개월", "60개월 이상"])
        self.assertEqual((p["high"][0]["animal_no"], p["low"][0]["animal_no"]), ("up", "down"))
        self.assertEqual(price_compare.build(conn, 1, "암", 2024)["total"]["count"], 1)
        self.assertIsNone(price_compare.build(conn, 1, "거세"))


class CowSectionTest(Base):
    def test_three_age_bands_and_maturity_list(self):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        conn = conn_with([(f"c{i}", "암", "2025-03-10", 2025, age, 400, "1", 6, 0, m) for i, (age, m) in
                          enumerate([(35.9, 2), (36, 2), (59, 8), (60, 9), (120, None)])])
        d = shipments.build(conn, 1, None, "암", datetime(2026, 10, 13))
        self.assertEqual([(r["band"], r["heads"]) for r in d["cow_age"]["rows"]],
                         [("암소 전체", 5), ("36개월 미만", 1), ("36~59개월", 2), ("60개월 이상", 2)])
        aged = d["loss"]["quality"]["aged"]                      # BMS 6(1+ 번호)인데 1등급: 성숙도 8·9 와 120개월만
        self.assertEqual([(i["animal_no"], i["maturity"]) for i in aged["items"]], [("c4", None), ("c3", 9), ("c2", 8)])
        self.assertEqual([(b["label"], b["count"]) for b in aged["bands"]], [("36~59개월", 1), ("60개월 이상", 2)])
        self.assertEqual(d["loss"]["quality"]["downgraded"]["count"], 2)
        self.assertIn("암소", d["loss"]["price_basis"])
        self.assertIn("암소", d["profit"]["basis"])


if __name__ == "__main__":
    unittest.main()
