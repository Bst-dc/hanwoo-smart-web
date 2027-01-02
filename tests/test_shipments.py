"""1단계 · 출하성적 비교분석(조회) 검사 — 손으로 계산할 수 있는 소량 데이터로 기대값을 직접 적어 비교한다.

외부(KOSIS)에는 붙지 않는다(기본값 전국 통계). 실행: python -m unittest tests.test_shipments
"""
import os
import sqlite3
import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CONSULTING_LOCAL_ONLY", "1")
os.environ.pop("KOSIS_API_KEY", None)

import db_schema  # noqa: E402
from api import national_stats  # noqa: E402
from api.services import shipments  # noqa: E402

NOW = datetime(2026, 10, 13)


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db_schema.SQLITE_DDL)
    conn.executemany("INSERT INTO farms (id, farm_name, farm_code, region) VALUES (?, ?, ?, ?)",
                     [(1, "가농가", "A001", "구미"), (2, "나농가", None, None)])
    # (농가, 번호, 성별, 도축일, 연도, 도체중, 육질, 육량, BMS, 단면적, 등지방, 월령)
    rows = [
        (1, "s1", "거세", "2024-03-01", 2024, 400, "1++", "A", 8, 100, 10, 30),
        (1, "s2", "거세", "2024-05-01", 2024, 420, "1", "C", 4, 90, 14, 32),
        (1, "s3", "거세", "2025-02-01", 2025, 500, "1+", "B", 7, 110, 12, 31),
        (1, "s4", "거세", "2025-06-01", 2025, 480, "2", "C", 3, 96, 16, 33),
        (1, "c1", "암", "2025-04-01", 2025, 350, "1+", "B", 5, 85, 11, 60),
        (2, "c2", "암", "2026-01-10", 2026, 380, "1", "B", 4, 90, 13, 55),
        (2, "c3", "암", "2026-02-10", 2026, 400, "1++", "A", 6, 94, 12, 57),
        (2, "b1", "수", "2026-03-10", 2026, 600, "2", "A", 2, 99, 6, 28),
    ]
    conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year,
        carcass_weight, grade_quality, grade_yield, bms, ribeye, backfat, month_age) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
    return conn


class ShipmentsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        cls.conn = _conn()

    def build(self, farm, year=None, gender=None):
        return shipments.build(self.conn, farm, year, gender, NOW)

    def test_loss_analysis_is_attached(self):
        # s3 는 BMS 7(=1++ 번호)인데 1+ 판정 → 강등 1두. 금액은 단가표에 따라 달라지므로 두수만 본다.
        loss = self.build(1)["loss"]
        self.assertTrue(loss["has_data"])
        self.assertEqual(loss["gender"], "거세")
        self.assertEqual(loss["quality"]["downgraded"]["count"], 1)
        self.assertEqual(loss["quality"]["downgraded"]["items"][0]["animal_no"], "s3")
        self.assertEqual(loss["age"]["gender"], "거세")

    def test_loss_analysis_follows_selected_year(self):
        self.assertEqual(self.build(1, 2024)["loss"]["quality"]["head_count"], 2)

    def test_all_years_compares_steers_of_the_most_recent_year(self):
        # 연도를 고르지 않으면 누적 평균이 아니라 성적이 있는 가장 최근 연도(2025) 거세우만 비교한다.
        d = self.build(1)
        self.assertEqual(d["years"], [2025, 2024])
        self.assertEqual((d["cmp_gender"], d["gender_forced"], d["total_count"], d["cmp_year"]), ("거세", True, 2, 2025))
        self.assertEqual(d["national_year"], 2025)
        self.assertEqual(len(d["records"]), 5)       # 개체별 성적표는 여전히 전체 누적(2024·2025, 암소 포함)
        c = {r["item"]: r for r in d["comparison"]}
        # 2025 거세 s3(500,BMS7,110,12,1+,B,31)·s4(480,BMS3,96,16,2,C,33)의 손계산 평균
        self.assertEqual(c["도체중 (kg)"], {"key": "carcass_weight", "item": "도체중 (kg)", "farm": "490.0", "national": "478.1", "diff": "11.9", "diagnosis": "두수 적음"})       # 전국 2025 거세 도체중 = 통계연보
        self.assertEqual((c["근내지방도 (BMS)"]["farm"], c["근내지방도 (BMS)"]["national"], c["근내지방도 (BMS)"]["diff"]), ("5.0", "6.3", "-1.3"))
        self.assertEqual((c["등심단면적 (㎠)"]["farm"], c["등심단면적 (㎠)"]["national"], c["등심단면적 (㎠)"]["diagnosis"]), ("103.0", "100.3", "두수 적음"))   # 농가가 더 큼(연보 100.3)
        self.assertEqual((c["등지방두께 (mm)"]["diff"], c["등지방두께 (mm)"]["diagnosis"]), ("1.6", "두수 적음"))   # 14.0 − 12.4, +1.0 초과
        self.assertEqual((c["1+이상 출현율 (%)"]["farm"], c["1+이상 출현율 (%)"]["diagnosis"]), ("50.0", "두수 적음"))
        self.assertEqual((c["C등급 출현율 (%)"]["diff"], c["C등급 출현율 (%)"]["diagnosis"]), ("33.3", "두수 적음"))
        self.assertEqual((c["출하월령 (개월)"]["diff"], c["출하월령 (개월)"]["diagnosis"]), ("0.3", "두수 적음"))

    def test_low_backfat_with_two_low_metrics_needs_improvement(self):
        def rows(**d):
            base = {"carcass_weight": 1.0, "bms": 1.0, "ribeye": 1.0, "backfat": 1.0}
            base.update(d)
            return base, [{"item": "등지방두께 (mm)", "diagnosis": "보통"}]
        for diffs, expect in [
            (dict(carcass_weight=-1, bms=-1, backfat=-0.5), "보완 필요"),             # 2개 낮음 + 등지방 낮음
            (dict(carcass_weight=-1, bms=-1, ribeye=-1, backfat=-0.1), "보완 필요"),  # 3개 낮음
            (dict(carcass_weight=-1, backfat=-0.5), "보통"),                          # 1개만 낮음
            (dict(carcass_weight=-1, bms=-1, backfat=0.5), "보통"),                   # 등지방이 낮지 않음
            (dict(carcass_weight=-1, bms=-1, backfat=0.0), "보통"),                   # 같으면 낮은 게 아님
            (dict(carcass_weight=-1, bms=None, ribeye=-1, backfat=None), "보통"),     # 등지방 값 없음
        ]:
            d, comp = rows(**diffs)
            shipments._flag_low_backfat(comp, d)
            self.assertEqual(comp[0]["diagnosis"], expect, diffs)

    def test_profit_uses_weight_and_grade_prices_for_both_sides(self):
        from api.services import auction
        t = auction.table_for(None, "거세")[0]                    # 연도를 고르지 않으면 직전 12개월 단가표(2027-01)
        p = self.build(1)["profit"]                              # 2025 거세 2두: 1+ 와 2 등급, 평균 490kg
        self.assertEqual(p["farm"], round(490.0 * (t["1+"] + t["2"]) / 2))
        self.assertEqual((p["per_head"], p["total"]), (round(p["farm"] - p["national"]), p["per_head"] * 2))
        self.assertTrue(p["available"] and p["few"])
        self.assertLess(p["per_head"], 0)                       # 체중은 전국보다 무겁지만 등급이 낮아 매출은 적다(예전 계산은 이익으로 나왔다)

    def test_records_include_every_gender_newest_first(self):
        d = self.build(1)
        self.assertEqual([r["animal_no"] for r in d["records"]], ["s4", "c1", "s3", "s2", "s1"])
        self.assertEqual(d["records"][0]["carcass_weight"], 480.0)

    def test_recent_trend_series_and_table(self):
        t = self.build(1)["trend"]
        self.assertEqual(t["years"], [2024, 2025])
        self.assertEqual(t["series"]["carcass_weight"], {"farm": [410.0, 490.0], "national": [470.6, 478.1]})
        self.assertEqual(t["table"][0]["year"], 2024)
        self.assertEqual(t["table"][0]["farm"][0], "410.0")
        self.assertEqual(t["table"][1]["national"][4], "71.3")              # 2025 전국 1+이상
        self.assertEqual([r["heads"] for r in t["table"]], [2, 2])            # 연도별 거세 두수 (2025 암소 c1 은 세지 않는다)

    def test_single_year_uses_that_years_national(self):
        d = self.build(1, year=2025)
        self.assertEqual((d["total_count"], d["national_year"]), (2, 2025))
        w = d["comparison"][0]
        self.assertEqual((w["farm"], w["national"], w["diff"], w["diagnosis"]), ("490.0", "478.1", "11.9", "두수 적음"))
        self.assertEqual(len(d["records"]), 3)                               # 그해 거세 2 + 암 1

    def test_cows_selected_explicitly(self):
        d = self.build(1, year=2025, gender="암")
        self.assertEqual((d["cmp_gender"], d["gender_forced"], d["total_count"]), ("암", False, 1))
        self.assertEqual(d["comparison"][0]["national"], "377.3")
        self.assertEqual([r["animal_no"] for r in d["records"]], ["c1"])

    def test_farm_without_steers_falls_back_to_cows(self):
        d = self.build(2)
        self.assertEqual((d["cmp_gender"], d["total_count"]), ("암", 2))   # 수소 1두는 비교에서 빠진다
        self.assertEqual(d["comparison"][0]["farm"], "390.0")
        self.assertEqual(len(d["records"]), 3)                               # 개체 표에는 수소도 나온다
        c = {r["item"]: r for r in d["comparison"]}
        self.assertEqual((c["C등급 출현율 (%)"]["national"], c["C등급 출현율 (%)"]["diff"], c["C등급 출현율 (%)"]["diagnosis"]), ("18.6", "-18.6", "두수 적음"))  # 암소 2026 육량 전국 C 18.6% (KOSIS 월별, 예전에는 비어 있었다) — 농가는 C 0%

    def test_no_data_for_selected_gender(self):
        d = self.build(2, gender="거세")
        self.assertEqual((d["has_data"], d["total_count"], d["records"]), (False, 0, []))
        self.assertNotIn("comparison", d)

    def test_farm_info(self):
        self.assertEqual(shipments.farm_info(self.conn, 1), {"id": 1, "name": "가농가", "code": "A001", "region": "구미"})
        self.assertEqual(shipments.farm_info(self.conn, 2)["code"], "")
        self.assertIsNone(shipments.farm_info(self.conn, 99))


class JudgeTest(unittest.TestCase):
    """두수와 개체 편차를 보고 '평균 수준'·'두수 적음'을 가린다."""

    def farm(self, weights, gender="거세", bms=6, backfat=12.4, survey=None, year=2025):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(db_schema.SQLITE_DDL)
        conn.execute("INSERT INTO farms (id, farm_name) VALUES (1, '가농가')")
        conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, carcass_weight,
            grade_quality, grade_yield, bms, ribeye, backfat, month_age) VALUES (1,?,?,?,?,?,'1+','B',?,100,?,31)""",
                         [(f"j{i}", gender, f"{year}-03-01", year, w, bms, backfat) for i, w in enumerate(weights)])
        if survey is not None:
            import json
            conn.execute("INSERT INTO visits (id, farm_id, visit_number, visit_date) VALUES (5, 1, 1, '2026-05-01')")
            conn.execute("INSERT INTO field_surveys (visit_id, survey_data) VALUES (5, ?)", (json.dumps(survey, ensure_ascii=False),))
        return conn

    def diag(self, conn, gender="거세"):
        d = shipments.build(conn, 1, None, gender, NOW)
        return {c["key"]: c["diagnosis"] for c in d["comparison"]}, d

    def test_small_gap_is_similar_and_big_gap_is_judged(self):
        g, d = self.diag(self.farm([460, 500] * 5))                  # 평균 480, 전국 478.1 → 1.9kg 차이
        self.assertEqual(g["carcass_weight"], "평균 수준")
        self.assertNotIn("도체중", " ".join(d["insights"]["summary"]["good"]))    # 요약도 표와 같은 말을 한다
        self.assertIsNone(next(k for k in d["insights"]["summary"]["kpis"] if k["key"] == "carcass_weight")["good"])
        g, d = self.diag(self.farm([400, 420] * 5))                  # 평균 410 → 68kg 가볍다
        self.assertEqual(g["carcass_weight"], "보완 필요")

    def test_identical_animals_do_not_make_tiny_gaps_look_real(self):
        self.assertEqual(self.diag(self.farm([470] * 5))[0]["carcass_weight"], "평균 수준")       # 편차 0 이어도 하한을 쓴다

    def test_under_five_heads_is_not_judged(self):
        g, d = self.diag(self.farm([300] * 4))
        self.assertEqual(set(g.values()), {"두수 적음"})
        self.assertIn("5두 미만", d["insights"]["summary"]["watch"][0])
        self.assertIsNone(d["survey_link"])

    def test_slightly_thick_backfat_reads_the_same_in_table_and_summary(self):
        g, d = self.diag(self.farm([478] * 100, backfat=13.3))       # +0.9mm, 두수가 많아 우연 폭 밖
        self.assertEqual(g["backfat"], "보통")
        self.assertNotIn("등지방", " ".join(d["insights"]["summary"]["watch"]))

    def test_cow_age_is_reference_only(self):
        self.assertEqual(self.diag(self.farm([377] * 6, gender="암"), "암")[0]["month_age"], "참고")

    def test_trend_uses_only_years_with_the_compared_gender(self):
        conn = self.farm([480] * 5, year=2022)
        conn.executemany("INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, carcass_weight) VALUES (1,?,'암',?,?,380)",
                         [(f"c{y}", f"{y}-01-01", y) for y in (2024, 2025, 2026)])
        d = shipments.build(conn, 1, None, "거세", NOW)
        self.assertEqual((d["trend"]["years"], d["insights"]["n"], d["loss"]["years"]), ([2022], 5, [2022]))

    def test_survey_records_are_linked_to_weak_items(self):
        s = {"_form": 2, "ventilation": "나쁨(팬 없음·공기 정체)", "finisherFeedKg": "8kg 미만", "waterQuality": ""}
        link = self.diag(self.farm([400, 420] * 5, survey=s))[1]["survey_link"]
        w = next(i for i in link["items"] if i["item"].startswith("도체중"))
        self.assertIn({"label": "환기·송풍팬", "value": "나쁨(팬 없음·공기 정체)"}, w["known"])
        self.assertIn("음수(물) 관리 실태", w["missing"])
        self.assertEqual(self.diag(self.farm([400, 420] * 5))[1]["survey_link"], {"visit": None, "items": []})


class AlertTest(unittest.TestCase):
    """분석앱 신호(shipment_alerts) 읽기 — 최신 연도 한 줄, 없거나 표가 없으면 None."""

    def setUp(self):
        self.conn = _conn()
        self.conn.execute("""CREATE TABLE shipment_alerts (farm_code TEXT, year INT, n_head INT, bms_avg REAL, bms_nat REAL, bms_diff REAL,
            bms_z_nat REAL, bms_tier INT, bms_prev_avg REAL, bms_change REAL, bms_drop INT, risk REAL, updated_at TEXT, PRIMARY KEY (farm_code, year))""")
        self.conn.executemany("INSERT INTO shipment_alerts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            ("A001", 2025, 8, 6.0, 6.3, -0.3, -0.5, 0, None, None, None, 0.2, "2026-01-01 09:00:00+00"),
            ("A001", 2026, 21, 4.14, 6.5, -2.36, -6.1, 3, 4.75, -0.61, 0, 0.98, "2026-10-17 14:24:15.97+00"),
            ("B002", 2026, 6, 5.5, 6.5, -1.0, -1.38, 2, None, None, None, 0.15, "2026-10-17 14:24:15.97+00"),
        ])

    def test_latest_year_row(self):
        a = shipments.alert(self.conn, "A001")
        self.assertEqual((a["year"], a["n_head"], a["bms"], a["national"], a["diff"]), (2026, 21, 4.14, 6.5, -2.36))
        self.assertEqual((a["tier"], a["tier_label"], a["prev_bms"], a["change"], a["drop"], a["risk"]), (3, "아주 낮음", 4.75, -0.61, False, 0.98))
        self.assertEqual(a["updated_at"], "2026-10-17 14:24")

    def test_undecided_drop_stays_none(self):
        a = shipments.alert(self.conn, "B002")
        self.assertEqual((a["tier_label"], a["drop"], a["prev_bms"]), ("낮음", None, None))

    def test_missing(self):
        self.assertIsNone(shipments.alert(self.conn, "Z999"))
        self.assertIsNone(shipments.alert(self.conn, ""))
        self.assertIsNone(shipments.alert(self.conn, None))

    def test_no_table_does_not_break(self):
        with self.assertLogs("consulting.shipments", "WARNING"):
            self.assertIsNone(shipments.alert(_conn(), "A001"))       # 로컬 SQLite 처럼 표가 없을 때

    def test_postgres_timestamp_shown_in_kst(self):
        from datetime import timezone
        self.assertEqual(shipments._when(datetime(2026, 10, 17, 14, 24, 15, tzinfo=timezone.utc)), "2026-10-17 23:24")



class CowAgeSplitTest(unittest.TestCase):
    """암소 비교일 때 인쇄 비교표용 '암소 전체 / 36개월 미만 / 36개월 이상' 평균 (12-21). 비교 연도와 같은 해만."""
    def setUp(self):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(db_schema.SQLITE_DDL)
        conn.execute("INSERT INTO farms (id, farm_name) VALUES (1, '가농가')")
        conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year,
            carcass_weight, grade_quality, grade_yield, bms, ribeye, backfat, month_age) VALUES (1,?,?,?,?,?,?,?,?,?,?,?)""", [
            ("k1", "암", "2025-03-01", 2025, 350, "1+", "B", 5, 85, 11, 30),
            ("k2", "암", "2025-04-01", 2025, 370, "1++", "A", 7, 89, 13, 35.9),
            ("k3", "암", "2025-05-01", 2025, 400, "2", "C", 3, 92, 15, 36),
            ("k4", "암", "2025-06-01", 2025, 380, "1", "B", 4, 88, 12, None),
            ("k5", "암", "2024-06-01", 2024, 999, "1", "B", 4, 88, 12, 30),    # 다른 해 → 빠진다
        ])
        self.conn = conn

    def test_bands_for_cows(self):
        ca = shipments.build(self.conn, 1, None, "암", now=NOW)["cow_age"]
        rows = {r["band"]: r for r in ca["rows"]}
        self.assertEqual(list(rows), ["암소 전체", "36개월 미만", "36~59개월"])
        self.assertEqual((rows["암소 전체"]["heads"], rows["암소 전체"]["carcass_weight"]), (4, 375.0))
        self.assertEqual((rows["36개월 미만"]["heads"], rows["36개월 미만"]["carcass_weight"], rows["36개월 미만"]["q1plus"]), (2, 360.0, 100.0))
        self.assertEqual((rows["36~59개월"]["heads"], rows["36~59개월"]["carcass_weight"]), (1, 400.0))
        self.assertEqual(ca["unknown"], 1)
        self.assertEqual(ca["national"]["carcass_weight"], 377.3)          # 전국은 암소 전체(2025 연보)만

    def test_steers_have_no_split(self):
        self.conn.execute("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year, carcass_weight, month_age)
            VALUES (1, 's1', '거세', '2025-07-01', 2025, 480, 30)""")
        self.assertNotIn("cow_age", shipments.build(self.conn, 1, None, "거세", now=NOW))


if __name__ == "__main__":
    unittest.main()


def _many(rows):
    """(번호, 성별, 도축일, 도체중, 육질) 여러 마리 — 농가 1. 나머지 칸은 고정값."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db_schema.SQLITE_DDL)
    conn.execute("INSERT INTO farms (id, farm_name) VALUES (1, '가농가')")
    conn.executemany("""INSERT INTO shipment_records (farm_id, animal_no, gender, slaughter_date, slaughter_year,
        carcass_weight, grade_quality, grade_yield, bms, ribeye, backfat, month_age) VALUES (1,?,?,?,?,?,?, 'B', 6, 100, 12, 30)""",
                     [(no, g, d, int(d[:4]), w, q) for no, g, d, w, q in rows])
    return conn


def _herd(prefix, gender, year, n, start=1):
    return [(f"{prefix}{year}-{i}", gender, f"{year}-0{1 + i % 9}-15", 450 + i, "1+") for i in range(start, start + n)]


class DefaultYearTest(unittest.TestCase):
    """'전체 누적'의 비교 해·성별 (2027-01 토론 결정 1D): 전국값이 있는 마지막 해 안에서 5두 이상인 가장 최근 해."""

    @classmethod
    def setUpClass(cls):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        cls.last = national_stats.latest_year(national_stats.get()[0], "거세")      # 기본값 전국 통계의 마지막 해(2026)

    def build(self, conn, year=None, gender=None):
        return shipments.build(conn, 1, year, gender, NOW)

    def test_new_year_calves_do_not_take_over_the_default(self):
        # 마지막 해 거세 25두 + 그다음 해 암소 1두(새해 첫 출하) → 기본 비교는 마지막 해 거세 25두, 새해는 '진행 중' 한 줄
        new = self.last + 1
        conn = _many(_herd("s", "거세", self.last, 25) + [("c-new", "암", f"{new}-01-02", 380, "2")])
        d = self.build(conn)
        self.assertEqual((d["cmp_year"], d["cmp_gender"], d["total_count"]), (self.last, "거세", 25))
        self.assertEqual(d["in_progress"], {"year": new, "steer": 0, "cow": 1, "national_last": self.last})
        self.assertIsNone(d["cmp_note"])
        self.assertFalse(d["few"])
        self.assertEqual(d["trend"]["years"][-1], self.last)                  # 추이도 비교 해에서 끝난다
        # 직접 새해를 고르면 지금 볼 수 있다
        self.assertEqual(self.build(conn, new)["cmp_year"], new)

    def test_few_steers_fall_back_to_cows_of_the_same_year(self):
        conn = _many(_herd("s", "거세", self.last, 4) + _herd("c", "암", self.last, 7))
        d = self.build(conn)
        self.assertEqual((d["cmp_year"], d["cmp_gender"], d["total_count"]), (self.last, "암", 7))
        self.assertIn("거세가 4두뿐", d["cmp_note"])
        self.assertIn("암소 7두로 비교", d["cmp_note"])

    def test_few_in_the_last_year_goes_back_one_year(self):
        prev = self.last - 1
        conn = _many(_herd("s", "거세", prev, 7) + _herd("s", "거세", self.last, 2, start=50))
        d = self.build(conn)
        self.assertEqual((d["cmp_year"], d["cmp_gender"], d["total_count"]), (prev, "거세", 7))
        self.assertIn(f"{self.last}년 거세가 2두뿐", d["cmp_note"])
        self.assertIn(f"{prev}년 거세 7두로 비교", d["cmp_note"])
        self.assertEqual(d["trend"]["years"][-1], prev)                      # 비교 해보다 뒤의 출하는 추이에 넣지 않는다

    def test_no_year_with_five_stays_on_the_last_year(self):
        conn = _many(_herd("s", "거세", self.last, 3) + _herd("s", "거세", self.last - 1, 2, start=50))
        d = self.build(conn)
        self.assertEqual((d["cmp_year"], d["cmp_gender"], d["few"]), (self.last, "거세", True))
        self.assertIsNone(d["cmp_note"])

    def test_chosen_gender_counts_only_that_gender(self):
        conn = _many(_herd("s", "거세", self.last, 9) + _herd("c", "암", self.last, 2) + _herd("c", "암", self.last - 1, 6, start=50))
        d = self.build(conn, gender="암")
        self.assertEqual((d["cmp_year"], d["cmp_gender"], d["total_count"]), (self.last - 1, "암", 6))

    def test_farm_with_only_new_year_shipments_keeps_the_newest_year(self):
        new = self.last + 1
        conn = _many(_herd("s", "거세", new, 3))
        d = self.build(conn)
        self.assertEqual((d["cmp_year"], d["total_count"]), (new, 3))


class ChosenYearTest(unittest.TestCase):
    """과거 연도를 고르면 아래 분석도 그 해 한 해, 추이는 그 해로 끝나는 최대 3년 (2027-01 토론 결정 4B)."""

    def test_analysis_follows_the_chosen_year(self):
        national_stats._cache.update(at=0.0, stats=None, source=None)
        conn = _many(_herd("s", "거세", 2023, 6) + _herd("s", "거세", 2024, 9, start=20) + _herd("s", "거세", 2025, 12, start=40))
        d = shipments.build(conn, 1, 2024, None, NOW)
        self.assertEqual(d["trend"]["years"], [2023, 2024])                  # 2025 는 넣지 않는다
        ins = d["insights"]
        self.assertEqual((ins["years"], ins["n"], ins["single"], ins["span"]), ([2024], 9, True, "2024년"))
        self.assertEqual(ins["grades"]["n"], 9)
        self.assertEqual(d["loss"]["years"], [2024])
        # 전체 누적은 그대로 최근 3년
        ins = shipments.build(conn, 1, None, None, NOW)["insights"]
        self.assertEqual((ins["years"], ins["single"], ins["span"]), ([2023, 2024, 2025], False, "2023~2025년"))

    def test_grade_table_of_a_tiny_year_is_marked_few(self):
        conn = _many(_herd("s", "거세", 2023, 3) + _herd("s", "거세", 2024, 9, start=20))
        ins = shipments.build(conn, 1, 2023, None, NOW)["insights"]
        self.assertTrue(ins["grades"]["few"])
