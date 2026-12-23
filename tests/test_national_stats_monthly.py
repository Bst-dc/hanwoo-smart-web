"""전국 평균 — KOSIS 월별 자료를 연도별 평균으로 모으는 규칙 검사 (2026-12-11).

손으로 계산할 수 있는 숫자로 기대값을 적는다. 외부(KOSIS)에는 붙지 않는다. 실행: python -m unittest tests.test_national_stats_monthly
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CONSULTING_LOCAL_ONLY", "1")

from api import national_stats as ns  # noqa: E402


def detail(gender, year, month, heads, **metrics):
    """도체성적 상세 월별 행: 두수 한 줄 + 지표마다 한 줄. metrics 키는 KOSIS 항목 이름(도체중·근내지방·등지방·등심면적)."""
    prd = f"{year}{month:02d}"
    rows = [{"C1_NM": "한우", "C2_NM": gender, "C3_NM": "두수", "PRD_DE": prd, "DT": str(heads)}]
    rows += [{"C1_NM": "한우", "C2_NM": gender, "C3_NM": k, "PRD_DE": prd, "DT": str(v)} for k, v in metrics.items()]
    return rows


def grades(gender, year, month, **counts):
    """등급 판정 두수 월별 행: counts 는 {"전체": 100, "1++A": 30, …}"""
    prd = f"{year}{month:02d}"
    return [{"C1_NM": "한우", "C2_NM": gender, "C3_NM": g, "PRD_DE": prd, "DT": str(v)} for g, v in counts.items()]


class MonthlyDetailTest(unittest.TestCase):
    def test_weighted_by_monthly_heads(self):
        # 2025년 12개월: 1~6월 100두 · 도체중 400, 7~12월 300두 · 도체중 500
        rows = []
        for m in range(1, 13):
            rows += detail("거세", 2025, m, 100 if m <= 6 else 300, 도체중=400 if m <= 6 else 500)
        out = ns.parse_detail(rows)
        # (6×100×400 + 6×300×500) / (6×100 + 6×300) = 1,140,000 / 2,400 = 475.0  (그냥 평균 450 이 아님)
        self.assertEqual(out["거세"]["도체중"], {2025: 475.0})

    def test_past_year_needs_twelve_months_but_latest_year_may_be_partial(self):
        rows = []
        for m in range(1, 12):                      # 2025년은 11개월뿐 → 쓰지 않는다
            rows += detail("암", 2025, m, 100, 도체중=380)
        for m in range(1, 4):                       # 2026년은 1~3월뿐이지만 가장 최근 해라 누계로 쓴다
            rows += detail("암", 2026, m, 100, 도체중=390 + m)
        out = ns.parse_detail(rows)
        self.assertEqual(out["암"]["도체중"], {2026: 392.0})        # (391+392+393)/3

    def test_a_missing_value_skips_only_that_metric_that_month(self):
        rows = []
        for m in range(1, 13):
            rows += detail("거세", 2025, m, 100, 도체중=480, 등지방=12.0)
        # 3월 등지방이 '-' (숫자 아님): 등지방 평균에서만 빠지고 도체중은 12개월 그대로
        rows = [r for r in rows if not (r["PRD_DE"] == "202503" and r["C3_NM"] == "등지방")] + [
            {"C1_NM": "한우", "C2_NM": "거세", "C3_NM": "등지방", "PRD_DE": "202503", "DT": "-"}]
        out = ns.parse_detail(rows)["거세"]
        self.assertEqual((out["도체중"][2025], out["등지방"][2025]), (480.0, 12.0))

    def test_months_without_heads_are_ignored_and_other_species_skipped(self):
        rows = [{"C1_NM": "한우", "C2_NM": "암", "C3_NM": "도체중", "PRD_DE": "202601", "DT": "999"}]          # 두수 행이 없다
        rows += [{"C1_NM": "육우", "C2_NM": "암", "C3_NM": "도체중", "PRD_DE": "202601", "DT": "1"},
                 {"C1_NM": "육우", "C2_NM": "암", "C3_NM": "두수", "PRD_DE": "202601", "DT": "50"}]
        self.assertEqual(ns.parse_detail(rows)["암"], {})

    def test_metric_names_map_to_app_names(self):
        rows = detail("거세", 2026, 1, 100, 도체중=490, 근내지방=6.6, 등지방=12.5, 등심면적=107)
        self.assertEqual(ns.parse_detail(rows)["거세"], {"도체중": {2026: 490.0}, "BMS": {2026: 6.6}, "등지방": {2026: 12.5}, "단면적": {2026: 107.0}})


class MonthlyGradesTest(unittest.TestCase):
    def month_rows(self, year, month, total=100):
        # 거세: 1++A 30, 1+B 20, 1B 30, 2C 15, 등외 5 (전체 100)
        return grades("거세", year, month, **{"전체": total, "1++A": 30, "1+B": 20, "1B": 30, "2C": 15, "등외": 5})

    def test_rates_from_summed_counts(self):
        rows = []
        for m in range(1, 13):
            rows += self.month_rows(2025, m)
        out = ns.parse_grades(rows)["거세"]
        self.assertEqual(out["grade_quality"][2025], {"1++": 30.0, "1+": 20.0, "1": 30.0, "2": 15.0, "3": 0.0, "1+이상": 50.0})
        self.assertEqual(out["grade_yield"][2025], {"A": 30.0, "B": 50.0, "C": 15.0})

    def test_unequal_months_are_weighted_by_counts(self):
        # 1월 1,000두 중 1++ 500두, 2월 3,000두 중 1++ 600두 → (500+600) / 4,000 = 27.5% (월 비율의 평균 35% 가 아님)
        rows = grades("거세", 2026, 1, **{"전체": 1000, "1++A": 500}) + grades("거세", 2026, 2, **{"전체": 3000, "1++A": 600})
        self.assertEqual(ns.parse_grades(rows)["거세"]["grade_quality"][2026]["1++"], 27.5)

    def test_incomplete_past_year_is_dropped_but_latest_year_kept(self):
        rows = []
        for m in range(1, 11):                      # 2025년 10개월 → 버림
            rows += self.month_rows(2025, m)
        for m in range(1, 3):                       # 2026년 2개월 → 최근 해라 누계로 씀
            rows += self.month_rows(2026, m)
        out = ns.parse_grades(rows)["거세"]
        self.assertEqual(sorted(out["grade_quality"]), [2026])

    def test_annual_rows_still_work(self):
        rows = [{"C1_NM": "한우", "C2_NM": "거세", "PRD_DE": "2026", "C3_NM": g, "DT": str(v)} for g, v in [("전체", 100), ("1++A", 30), ("1+B", 20)]]
        self.assertEqual(ns.parse_grades(rows)["거세"]["grade_quality"][2026]["1+이상"], 50.0)


class FetchAndMergeTest(unittest.TestCase):
    def test_fetch_live_asks_for_monthly_data_and_combines_both_tables(self):
        calls = []

        def fake(url):
            calls.append(url)
            if "DT_APGS_011" in url:
                return detail("거세", 2026, 1, 100, 도체중=490)
            return grades("거세", 2026, 1, **{"전체": 100, "1++A": 40, "1+B": 20})

        with mock.patch.object(ns, "_get_json", side_effect=fake):
            live, problems = ns.fetch_live("KEY123")
        self.assertEqual(problems, [])
        self.assertTrue(all("prdSe=M" in u and f"newEstPrdCnt={ns.MONTHS}" in u for u in calls))
        self.assertEqual(live["거세"]["도체중"], {2026: 490.0})
        self.assertEqual(live["거세"]["grade_quality"][2026]["1+이상"], 60.0)

    def test_failure_is_reported_without_the_key_in_the_message(self):
        with mock.patch.object(ns, "_get_json", side_effect=OSError("https://kosis.kr/...apiKey=KEY123&itmId=1 timed out")):
            live, problems = ns.fetch_live("KEY123")
        self.assertEqual(live, {})
        self.assertEqual(len(problems), 2)
        self.assertFalse(any("KEY123" in p for p in problems))

    def test_empty_response_counts_as_a_problem(self):
        with mock.patch.object(ns, "_get_json", return_value=[]):
            live, problems = ns.fetch_live("K")
        self.assertEqual((live, len(problems)), ({}, 2))

    def test_live_value_overrides_baseline_without_manual_correction(self):
        merged = ns.merge(ns.BASELINE, {"거세": {"BMS": {2025: 6.6, 2026: 7.1}}})
        self.assertEqual(merged["거세"]["BMS"][2026], 6.5)        # MANUAL 확인값이 KOSIS 변화 계산을 덮는다

    def test_baseline_matches_the_verified_kosis_values(self):
        # 2023~2025 도체성적 4개는 통계연보(판정 전체), 2026 은 KOSIS 상세분석 월별 두수 가중 평균
        self.assertEqual(ns.BASELINE["거세"]["도체중"], {2023: 467.0, 2024: 470.6, 2025: 478.1, 2026: 486.6})
        self.assertEqual(ns.BASELINE["암"]["단면적"], {2023: 86.3, 2024: 87.2, 2025: 88.8, 2026: 90.0})
        self.assertEqual(ns.BASELINE["암"]["grade_yield"][2026], {"A": 31.0, "B": 50.2, "C": 18.6})      # 예전에는 비어 있었다

    def test_yearbook_wins_over_kosis_for_2023_to_2025_carcass(self):
        # 사용자 결정(2026-12-14): 2023~2025 도체중·BMS·등지방·등심은 연보, 그 밖(2026·등급)은 KOSIS
        live = {"거세": {"도체중": {2024: 475.8, 2026: 491.0}, "단면적": {2025: 105.2}, "BMS": {2023: 6.6},
                        "등지방": {2025: 12.2}, "grade_quality": {2025: {"1+이상": 71.3}}},
                "암": {"단면적": {2025: 94.7, 2026: 96.0}}}
        merged = ns.merge(ns.BASELINE, live)
        self.assertEqual(merged["거세"]["도체중"][2024], 470.6)
        self.assertEqual(merged["거세"]["단면적"][2025], 100.3)
        self.assertEqual(merged["거세"]["BMS"][2023], 6.2)
        self.assertEqual(merged["거세"]["등지방"][2025], 12.4)
        self.assertEqual(merged["암"]["단면적"][2025], 88.8)
        self.assertEqual(merged["거세"]["도체중"][2026], ns.BASELINE["거세"]["도체중"][2026])   # KOSIS 2025 도체중이 없으면 추정 못 함 → 기본값
        self.assertEqual(merged["암"]["단면적"][2026], 90.1)             # 88.8 + (96.0 − 94.7)
        self.assertEqual(merged["거세"]["grade_quality"][2025], {"1+이상": 71.3})   # 등급은 KOSIS 그대로
        self.assertEqual(ns.YEARBOOK["암"]["도체중"], {2023: 366.1, 2024: 371.0, 2025: 377.3})

    def test_year_after_yearbook_is_estimated_from_kosis_change(self):
        # 연보가 없는 해 = 마지막 연보 값 + KOSIS 상세분석의 (그 해 − 마지막 연보 해) 변화분
        live = {"암": {"단면적": {2025: 94.7, 2026: 95.9}, "도체중": {2025: 385.4, 2026: 391.8}},
                "거세": {"단면적": {2025: 105.2, 2026: 107.1}, "grade_quality": {2026: {"1+이상": 74.7}}}}
        merged = ns.merge(ns.BASELINE, live)
        self.assertEqual(merged["암"]["단면적"][2026], 90.0)           # 88.8 + 1.2
        self.assertEqual(merged["암"]["도체중"][2026], 383.7)          # 377.3 + 6.4
        self.assertEqual(merged["거세"]["단면적"][2026], 103.6)        # MANUAL(축평원 소도체분석센터)이 연보+변화분 추정(102.2)을 덮는다
        self.assertEqual(merged["거세"]["grade_quality"][2026], {"1+이상": 74.7})   # 등급은 손대지 않는다

    def test_estimate_needs_kosis_value_for_the_yearbook_year(self):
        # KOSIS 에 2025 값이 없으면 변화분을 못 내므로 기본값(추정치)을 그대로 쓴다
        merged = ns.merge(ns.BASELINE, {"암": {"단면적": {2026: 99.0}}})
        self.assertEqual(merged["암"]["단면적"][2026], ns.BASELINE["암"]["단면적"][2026])

    def test_estimated_years_are_after_the_last_yearbook(self):
        stats = ns.merge(ns.BASELINE, None)
        self.assertEqual(ns.estimated_years(stats), [2026])

    def test_baseline_2026_carcass_is_the_estimate(self):
        self.assertEqual({k: ns.BASELINE["암"][k][2026] for k in ("도체중", "BMS", "등지방", "단면적")},
                         {"도체중": 383.7, "BMS": 4.7, "등지방": 13.1, "단면적": 90.0})
        self.assertEqual({k: ns.BASELINE["거세"][k][2026] for k in ("도체중", "BMS", "등지방", "단면적")},
                         {"도체중": 486.6, "BMS": 6.5, "등지방": 12.5, "단면적": 103.6})

if __name__ == "__main__":
    unittest.main()


class FixedModeTest(unittest.TestCase):
    """LIVE_KOSIS 가 꺼져 있으면 KOSIS 를 부르지 않고 저장된 값을 바로 준다(첫 화면 지연 방지)."""

    def test_get_does_not_call_kosis(self):
        from unittest import mock
        ns._cache.update(at=0.0, stats=None, source=None)
        with mock.patch.object(ns, "fetch_live", side_effect=AssertionError("KOSIS 호출 금지")):
            stats, source = ns.get()
        self.assertEqual(source["kosis"], "fixed")
        self.assertEqual(stats["거세"]["BMS"][2026], 6.5)
        self.assertEqual(stats["거세"]["도체중"][2025], 478.1)
        ns._cache.update(at=0.0, stats=None, source=None)
