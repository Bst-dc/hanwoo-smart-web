"""놓친 돈 진단·개월령별 출하 분석(loss_analysis) 시험 — 손으로 계산한 작은 표본만 쓴다. 운영 DB 는 건드리지 않는다."""
import unittest

from api.services import loss_analysis as la

PRICES = {"1++": 24000, "1+": 20000, "1": 18000, "2": 15000, "3": 12000, "등외": 10000}


def row(no, bms, q, y="B", w=500.0, age=30, bf=10.0, gender="거세"):
    return {"animal_no": no, "gender": gender, "month_age": age, "carcass_weight": w,
            "grade_quality": q, "grade_yield": y, "bms": bms, "backfat": bf}


class ExpectedQualityTest(unittest.TestCase):
    def test_bms_to_grade(self):
        self.assertEqual([la.expected_quality(b) for b in (9, 8, 7)], ["1++"] * 3)
        self.assertEqual(la.expected_quality(6), "1+")
        self.assertEqual([la.expected_quality(b) for b in (5, 4)], ["1", "1"])
        self.assertEqual([la.expected_quality(b) for b in (3, 2)], ["2", "2"])
        self.assertEqual(la.expected_quality(1), "3")

    def test_float_and_missing(self):
        self.assertEqual(la.expected_quality(6.0), "1+")
        self.assertEqual(la.expected_quality("7"), "1++")
        self.assertIsNone(la.expected_quality(None))
        self.assertIsNone(la.expected_quality(0))
        self.assertIsNone(la.expected_quality("x"))


class QualityLossTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            row("A1", 7, "1+", w=500),            # BMS 로는 1++ 인데 1+ 로 판정: 강등, 손실 (24000-20000)*500
            row("A2", 6, "1+", w=400),            # 경계(한 단계만 오르면 1++ 아님: 1+ 의 윗끝 6 → 7 이면 1++): 이득 4000*400
            row("A3", 5, "1", w=450),             # 경계: 1 의 윗끝 5 → 6 이면 1+: (20000-18000)*450
            row("A4", 4, "1", w=450),             # 경계 아님, 강등 아님
            row("A5", 9, "1++", w=520),           # 최상위: 경계·강등 아님
            row("A6", 3, "3", w=400),             # BMS 3 은 2등급인데 3등급: 강등 (15000-12000)*400
            row("A7", None, "D", y=None, w=380, bf=None),   # 등외: 따로 센다
        ]
        self.r = la.quality_loss(self.rows, PRICES)

    def test_counts(self):
        self.assertEqual(self.r["head_count"], 7)
        self.assertEqual(self.r["judged_count"], 6)       # BMS 가 있고 등외가 아닌 개체

    def test_downgraded(self):
        d = self.r["downgraded"]
        self.assertEqual(d["count"], 2)
        self.assertEqual(d["loss_total"], 4000 * 500 + 3000 * 400)
        self.assertEqual([i["animal_no"] for i in d["items"]], ["A1", "A6"])      # 손실 큰 순
        self.assertEqual(d["items"][0]["expected"], "1++")
        self.assertEqual(d["items"][0]["actual"], "1+")

    def test_borderline(self):
        b = self.r["borderline"]
        self.assertEqual(b["count"], 2)
        self.assertEqual(b["gain_total"], 4000 * 400 + 2000 * 450)
        by = {i["animal_no"]: i for i in b["items"]}
        self.assertEqual(by["A2"]["next_grade"], "1++")
        self.assertEqual(by["A3"]["next_grade"], "1+")

    def test_low_grade(self):
        self.assertEqual(self.r["low_grade"]["count"], 2)       # 3등급 1두 + 등외 1두

    def test_empty(self):
        r = la.quality_loss([], PRICES)
        self.assertEqual(r["head_count"], 0)
        self.assertEqual(r["downgraded"]["count"], 0)
        self.assertEqual(r["downgraded"]["loss_total"], 0)

    def test_price_missing_for_grade_is_skipped_not_guessed(self):
        r = la.quality_loss([row("B1", 7, "1+")], {"1+": 20000})       # 1++ 단가가 없으면 금액을 지어내지 않는다
        self.assertEqual(r["downgraded"]["count"], 0)
        self.assertEqual(r["unpriced_count"], 1)


class AgedCowTest(unittest.TestCase):
    """성숙도 때문에 내려간 암소는 놓친 돈이 아니다."""
    def test_maturity_wins_over_age(self):
        rows = [row("O1", 6, "1", age=110, gender="암") | {"maturity": 9},      # 성숙도 9 → 따로 센다
                row("O2", 6, "1", age=70, gender="암"),                          # 성숙도 모름, 60개월 이상 → 따로 센다
                row("O3", 6, "1", age=70, gender="암") | {"maturity": 5, "meat_color": 7},   # 성숙도 5 → 다른 까닭, 손실에 넣는다
                row("O4", 6, "1", age=40, gender="암"),                          # 젊은 암소 → 손실
                row("O5", 6, "1", age=70)]                                       # 거세우는 월령으로 빼지 않는다
        q = la.quality_loss(rows, PRICES)
        self.assertEqual((q["aged"]["count"], q["aged"]["by_maturity"], len(q["aged"]["items"])), (2, 1, 2))
        self.assertEqual(sorted(i["animal_no"] for i in q["downgraded"]["items"]), ["O3", "O4", "O5"])
        self.assertEqual(q["downgraded"]["loss_total"], 3 * 2000 * 500)
        self.assertIn("성숙도 5 · 육색 7", [i["detail"] for i in q["downgraded"]["items"]])

    def test_old_cow_keeping_her_grade_still_counts_as_borderline(self):
        q = la.quality_loss([row("O6", 6, "1+", age=100, gender="암")], PRICES)
        self.assertEqual((q["aged"]["count"], q["borderline"]["count"]), (0, 1))


class FatTest(unittest.TestCase):
    def test_c_grade(self):
        rows = [row("F1", 6, "1+", y="C", bf=20), row("F2", 6, "1+", y="C", bf=18), row("F3", 6, "1+", y="A", bf=6),
                row("F4", 6, "1+", y="B", bf=None)]
        r = la.fat_excess(rows)
        self.assertEqual(r["c_count"], 2)
        self.assertEqual(r["c_rate"], 50.0)
        self.assertEqual(r["c_avg_backfat"], 19.0)
        self.assertEqual(r["ab_avg_backfat"], 6.0)
        self.assertEqual(r["head_count"], 4)

    def test_no_c(self):
        r = la.fat_excess([row("F1", 6, "1+", y="A", bf=6)])
        self.assertEqual(r["c_count"], 0)
        self.assertIsNone(r["c_avg_backfat"])


class AgeBandTest(unittest.TestCase):
    def setUp(self):
        # 거세 구간: ~27 / 28~29 / 30~31 / 32~33 / 34~
        self.rows = (
            [row(f"a{i}", 6, "1+", w=450, age=29) for i in range(5)] +      # 28~29: 5두, 두당 450*20000 = 9,000,000
            [row(f"b{i}", 6, "1+", w=500, age=31) for i in range(5)] +      # 30~31: 5두, 두당 500*20000 = 10,000,000
            [row("c0", 4, "1", w=520, age=33)]                              # 32~33: 1두 (표본 적음)
        )
        self.r = la.age_bands(self.rows, PRICES, "거세", min_n=5)

    def test_bands_only_with_data(self):
        self.assertEqual([b["label"] for b in self.r["bands"]], ["28~29개월", "30~31개월", "32~33개월"])

    def test_values(self):
        b = self.r["bands"][0]
        self.assertEqual(b["count"], 5)
        self.assertEqual(b["avg_weight"], 450.0)
        self.assertEqual(b["avg_revenue"], 9000000)
        self.assertEqual(b["q1plus_rate"], 100.0)
        self.assertFalse(b["small_sample"])
        self.assertTrue(self.r["bands"][2]["small_sample"])

    def test_step_gain(self):
        # 28~29(평균 29개월) → 30~31(평균 31개월): +1,000,000 / 2개월 = 월 500,000
        s = self.r["steps"][0]
        self.assertEqual(s["from"], "28~29개월")
        self.assertEqual(s["to"], "30~31개월")
        self.assertEqual(s["revenue_diff"], 1000000)
        self.assertEqual(s["months_diff"], 2.0)
        self.assertEqual(s["per_month"], 500000)

    def test_step_skipped_when_small_sample(self):
        self.assertEqual(len(self.r["steps"]), 1)        # 30~31 → 32~33 은 표본 적은 구간이 끼어 제외

    def test_cow_bands_differ(self):
        r = la.age_bands([row("w1", 5, "1", age=60, gender="암")] * 5, PRICES, "암", min_n=5)
        self.assertEqual(r["bands"][0]["label"], "48~71개월")

    def test_deung_oe_uses_deung_oe_price(self):
        r = la.age_bands([row("n1", None, "D", y=None, age=30)] * 5, PRICES, "거세", min_n=5)
        self.assertEqual(r["bands"][0]["avg_revenue"], 500 * 10000)       # D 등급은 '등외' 단가

    def test_unknown_grade_has_no_revenue(self):
        r = la.age_bands([row("n1", 6, "?", age=30)] * 5, PRICES, "거세", min_n=5)
        self.assertIsNone(r["bands"][0]["avg_revenue"])        # 단가를 모르는 등급은 금액을 지어내지 않는다

    def test_empty(self):
        self.assertEqual(la.age_bands([], PRICES, "거세")["bands"], [])


if __name__ == "__main__":
    unittest.main()


class FieldReviewTest(unittest.TestCase):
    """2027-01 방문 점검에서 찾은 계산 오류."""
    PRICES = {"1++": 25000, "1+": 22000, "1": 20000, "2": 15000, "3": 11000, "등외": 4000}

    def test_decimal_month_age_is_not_dropped(self):
        rows = [{"month_age": a, "carcass_weight": 450, "grade_quality": "1"} for a in (27.5, 27.5, 27.5, 28, 28, 29.5)]
        bands = {b["label"]: b["count"] for b in la.age_bands(rows, self.PRICES, "거세")["bands"]}
        self.assertEqual(bands, {"~27개월": 3, "28~29개월": 3})

    def test_blank_grade_is_not_priced_as_grade_out(self):
        from api.services import report_data as rd
        farm, _ = rd.revenue_pair(["1++", "1++", "1++", "1++", None], 450, {"1++": 100.0}, 450, self.PRICES)
        self.assertEqual(farm, 450 * 25000)                       # 빈 등급 1두는 빼고 1++ 4두로
        farm, _ = rd.revenue_pair(["1++", "D"], 450, None, None, self.PRICES)
        self.assertEqual(farm, 450 * (25000 + 4000) / 2)          # 등외(D)는 등외 단가

    def test_no_grade_out_price_does_not_crash(self):
        from api.services import report_data as rd
        table = {k: v for k, v in self.PRICES.items() if k != "등외"}  # 공판장에 그해 등외 거래가 없던 경우
        farm, nat = rd.revenue_pair(["1+", "D"], 450, {"1+": 50.0, "1": 40.0}, 450, table)
        self.assertEqual(farm, 450 * 22000)
        self.assertAlmostEqual(nat, 450 * (22000 * 50 + 20000 * 40) / 90)


class RollingTableTest(unittest.TestCase):
    """단가표 = 직전에 끝난 12개월 두수 가중평균 (2027-01 토론 결정 2D). 파일 값만 쓴다(축평원 키 없음)."""

    def test_twelve_months_weighted_by_heads(self):
        from datetime import date
        from api.services import auction
        __import__("os").environ.pop("EKAPE_API_KEY", None)
        table, basis = auction.rolling_table("암", date(2026, 7, 15))          # 2025-07 ~ 2026-06
        months = auction._months_back("2026-06", 12)
        self.assertEqual((months[0], months[-1]), ("2025-07", "2026-06"))
        s = n = 0
        for p in months:
            v = auction._file()["periods"][p]["암"]["1+"]
            s, n = s + v[2] * v[3], n + v[3]
        self.assertEqual(table["1+"], round(s / n))
        self.assertIn("최근 12개월(2025-07~2026-06)", basis)

    def test_thin_grade_widens_to_24_months(self):
        from datetime import date
        from api.services import auction
        table, basis = auction.rolling_table("거세", date(2026, 7, 15))
        data = auction._file()["periods"]
        heads12 = sum(data[p]["거세"]["등외"][1] for p in auction._months_back("2026-06", 12) if "등외" in data[p]["거세"])
        if heads12 < auction.ROLL_MIN_HEADS:
            self.assertIn("등외", basis)
        self.assertIn("등외", table)

    def test_chosen_past_year_uses_that_years_average(self):
        from datetime import date
        from api.services import auction
        self.assertEqual(auction.table_for(2024, "거세", date(2026, 7, 15)), auction.year_table(2024, "거세"))
        self.assertEqual(auction.table_for(2026, "거세", date(2026, 7, 15)), auction.rolling_table("거세", date(2026, 7, 15)))
        self.assertEqual(auction.table_for(None, "거세", date(2026, 7, 15)), auction.rolling_table("거세", date(2026, 7, 15)))
