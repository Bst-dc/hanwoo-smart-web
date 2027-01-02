"""2단계 · 현장방문조사 검사 — 손으로 기대값을 적을 수 있는 작은 데이터, 임시 DB. 운영 DB 에는 붙지 않는다.
실행: python -m unittest tests.test_surveys
"""
import copy
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CONSULTING_LOCAL_ONLY"] = "1"
os.environ.setdefault("APP_PASSWORD", "test-pass")
os.environ.pop("GITHUB_TOKEN", None)

import db_schema  # noqa: E402
from api.services import surveys as sv  # noqa: E402

TODAY = date(2026, 10, 13)

# 엑셀에서 옮긴 실제 조사표와 같은 모양: 빈 선택 항목('')과 양식에 없는 _extra 가 있다
STORED = {
    "investigator": "조사자", "visitDate": "2026-06-22", "memberName": "", "memberId": "", "region": "영천",
    "farmType": "겸업", "bizGoal": "", "dailyAvgTemp": 14.0, "highTemp": 36.7, "lowTemp": -11.8, "annualPrecip": 1047.7,
    "avgWindSpeed": 1.7, "avgHumidity": 67.3, "breedingType": "일관사육", "fatteningPenSize": "5X10",
    "fatteningPenDensity": "적정", "breedingPenSize": "", "breedingPenDensity": "적정", "calfPenSize": "기타",
    "calfPenDensity": "높음", "bulkBin": "여", "autoFeeder": "부", "tmr": "부", "selfMix": "부", "castrationAge": 8,
    "castrationMethod": "무혈", "floorCondition": "미흡", "dewormingCount": 0, "waterQuality": "", "manureScore": "",
    "troughCleaning": "", "feedOrder": "조사료 → 배합사료", "feedFrequency": 2, "forageQuality": "",
    "feed_matrix": {st: {row: ("적정" if "수준" in row else "") for row in sv.FEED_ROWS} for st in sv.FEED_STAGES},
    "countCow": 0, "countSteer": 0, "countGrowing": 0, "countCalf": 0, "countOptimal": 0, "aiMethod": "자가 수정",
    "calvingInterval": 13.0, "mortalityRate": 0.0, "weaningAge": 4.0, "artificialRearing": "아니오",
    "consultingNotes": "소견", "_extra": {"solarPower": "부", "zone": "A"},
}


def memory_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db_schema.SQLITE_DDL)
    conn.executemany("INSERT INTO farms (id, farm_name) VALUES (?, ?)", [(1, "가농가"), (2, "나농가")])
    conn.execute("INSERT INTO visits (id, farm_id, visit_number, visit_date, consultant_name) VALUES (10, 1, 1, '2026-06-22', '조사자')")
    conn.execute("INSERT INTO field_surveys (visit_id, facility_info, survey_data) VALUES (10, '{\"steer_pen\":\"5X10\"}', ?)",
                 (json.dumps(STORED, ensure_ascii=False),))
    conn.commit()
    return conn


def stored(conn, visit_id):
    return json.loads(conn.execute("SELECT survey_data FROM field_surveys WHERE visit_id = ?", (visit_id,)).fetchone()[0])


class FormValuesTest(unittest.TestCase):
    def test_blank_form_is_unsurveyed_not_zero_or_ok(self):
        v = sv.blank(TODAY, {"name": "가농가", "code": "M1", "region": "영천"})["values"]
        self.assertEqual((v["memberName"], v["memberId"], v["region"], v["dailyAvgTemp"]), ("가농가", "M1", "영천", 14.0))   # 농가 정보는 자동
        self.assertEqual((v["visitDate"], v["investigator"]), ("2026-10-13", sv.DEFAULT_INVESTIGATOR))
        auto = {"investigator", "visitDate", "memberName", "memberId", "region", "feed_matrix", *sv.WEATHER_FIELDS}
        self.assertEqual({k: x for k, x in v.items() if k not in auto and x not in (None, "")}, {})        # 나머지는 모두 미조사

    def test_unknown_farm_region_is_left_empty_not_daegu(self):
        for farm in (None, {"name": "나", "code": "", "region": ""}, {"name": "나", "code": "", "region": "서울"}):
            v = sv.blank(TODAY, farm)["values"]
            self.assertEqual((v["region"], v["dailyAvgTemp"]), (None, None))

    def test_saved_blank_option_opens_unselected(self):
        v = sv.form_values(STORED, TODAY)
        self.assertIsNone(v["bizGoal"])            # 저장된 '' → 선택 안 함
        self.assertIsNone(v["breedingPenSize"])
        self.assertEqual(v["calfPenSize"], "기타")
        self.assertEqual(v["visitDate"], "2026-06-22")

    def test_missing_key_is_unsurveyed_and_zero_weather_gets_region_value(self):
        s = {k: v for k, v in STORED.items() if k != "floorCondition"}
        s["highTemp"] = 0.0
        v = sv.form_values(s, TODAY)
        self.assertIsNone(v["floorCondition"])             # 키가 없으면 미조사(예전에는 '양호')
        self.assertEqual((v["highTemp"], v["lowTemp"]), (36.7, -11.8))   # 0 → 영천 값, 저장값은 그대로


class SaveTest(unittest.TestCase):
    def test_round_trip_without_changes_keeps_everything(self):
        conn = memory_db()
        values = sv.read(conn, 1, 10, TODAY)["values"]
        sv.update(conn, 1, 10, values)
        self.assertEqual(stored(conn, 10), STORED)                           # '' · _extra · 숫자 타입까지 같다
        self.assertEqual(conn.execute("SELECT facility_info FROM field_surveys WHERE visit_id=10").fetchone()[0], '{"steer_pen":"5X10"}')

    def test_update_changes_fields_and_visit_row(self):
        conn = memory_db()
        values = sv.read(conn, 1, 10, TODAY)["values"]
        values.update(bizGoal="복합", visitDate="2026-07-01", investigator="새 조사자", castrationAge="9", calvingInterval="12.5")
        values["feed_matrix"]["송아지"]["배합사료 품목"] = "  어린소용  "
        r = sv.update(conn, 1, 10, values)
        s = stored(conn, 10)
        self.assertEqual(r, {"visit_id": 10, "visit_number": 1})
        self.assertEqual((s["bizGoal"], s["castrationAge"], s["calvingInterval"], s["breedingPenSize"]), ("복합", 9, 12.5, ""))
        self.assertEqual(s["feed_matrix"]["송아지"]["배합사료 품목"], "어린소용")
        self.assertEqual(s["_extra"], STORED["_extra"])
        v = conn.execute("SELECT visit_date, consultant_name FROM visits WHERE id=10").fetchone()
        self.assertEqual(tuple(v), ("2026-07-01", "새 조사자"))

    def test_create_numbers_visits_per_farm(self):
        conn = memory_db()
        a = sv.create(conn, 1, sv.blank(TODAY, {"name": "가농가", "code": "", "region": "대구"})["values"])
        b = sv.create(conn, 2, sv.blank(TODAY)["values"])
        self.assertEqual((a["visit_number"], b["visit_number"]), (2, 1))
        s = stored(conn, a["visit_id"])
        self.assertEqual((s["region"], s["dailyAvgTemp"], s["visitDate"]), ("대구", 15.2, "2026-10-13"))
        self.assertEqual(set(s), set(sv.FIELDS) | {sv.FORM_KEY})
        self.assertEqual((s["mortalityRate"], s["dewormingCount"], s["floorCondition"]), (None, None, ""))   # 안 적은 칸은 0·'양호'가 아니다

    def test_same_survey_sent_twice_is_saved_once(self):
        # 축사에서 저장 응답만 끊겨 다시 누르면 같은 조사표가 또 온다 → 새 차수를 만들지 않고 먼저 저장된 것을 돌려준다
        conn = memory_db()
        v = sv.blank(TODAY)["values"]
        v.update(investigator="조사자", floorCondition="미흡")
        a = sv.create(conn, 2, copy.deepcopy(v))
        b = sv.create(conn, 2, copy.deepcopy(v))
        self.assertEqual((b["visit_id"], b["visit_number"], b.get("duplicate")), (a["visit_id"], a["visit_number"], True))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM visits WHERE farm_id=2").fetchone()[0], 1)
        # 내용이 다르면 같은 날이라도 새 방문이다
        v.update(floorCondition="양호")
        c = sv.create(conn, 2, v)
        self.assertEqual((c["visit_number"], c.get("duplicate")), (2, None))

    def test_real_zero_is_kept_and_can_be_cleared(self):
        conn = memory_db()
        v = sv.blank(TODAY)["values"]
        v.update(mortalityRate="0", floorCondition="미흡")
        vid = sv.create(conn, 2, v)["visit_id"]
        self.assertEqual(stored(conn, vid)["mortalityRate"], 0.0)
        v = sv.read(conn, 2, vid, TODAY)
        self.assertEqual(v["extra_keys"], [])
        v["values"].update(mortalityRate=None, floorCondition=None)
        sv.update(conn, 2, vid, v["values"])
        self.assertEqual((stored(conn, vid)["mortalityRate"], stored(conn, vid)["floorCondition"]), (None, ""))

    def test_fields_that_do_not_fit_the_farm_type(self):
        conn = memory_db()
        v = sv.blank(TODAY)["values"]
        v.update(breedingType="비육전문(거)", calvingInterval="13", aiMethod="자가 수정", calfSource="우시장")
        s = stored(conn, sv.create(conn, 2, v)["visit_id"])
        self.assertEqual((s["calvingInterval"], s["aiMethod"], s["calfSource"]), (None, "", "우시장"))
        old = sv.read(conn, 1, 10, TODAY)["values"]                  # 예전 조사표를 고칠 때는 안 보인 칸을 지우지 않는다
        old["breedingType"] = "비육전문(거)"
        old["calvingInterval"] = None
        sv.update(conn, 1, 10, old)
        self.assertEqual(stored(conn, 10)["calvingInterval"], 13.0)

    def test_other_farms_visit_is_not_found(self):
        conn = memory_db()
        self.assertIsNone(sv.read(conn, 2, 10, TODAY))
        self.assertIsNone(sv.update(conn, 2, 10, sv.blank(TODAY)["values"]))

    def test_bad_values_are_rejected(self):
        base = sv.blank(TODAY)["values"]
        for change, msg in [({"region": "서울"}, "선택지"), ({"castrationAge": "8.5"}, "정수"), ({"mortalityRate": "많음"}, "숫자"), ({"mortalityRate": 130}, "100 이하"), ({"countCow": -1}, "0 이상"),
                            ({"visitDate": "6월 22일"}, "조사일자"), ({"consultingNotes": "가" * 5001}, "너무 깁니다")]:
            with self.assertRaisesRegex(sv.SurveyError, msg):
                sv.clean({**base, **change})
        bad_feed = copy.deepcopy(base["feed_matrix"])
        bad_feed["송아지"]["조사료 급여수준"] = "많이"
        with self.assertRaisesRegex(sv.SurveyError, "낮음/적정/높음"):
            sv.clean({**base, "feed_matrix": bad_feed})
        with self.assertRaisesRegex(sv.SurveyError, "빠졌습니다"):
            sv.clean({k: v for k, v in base.items() if k != "tmr"})


class SurveyApiTest(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from api import config
        from api.main import app
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "consulting.db"
        conn = memory_db()
        disk = sqlite3.connect(path)
        conn.backup(disk)
        disk.close()
        p = mock.patch.object(config, "DB_PATH", path)
        p.start()
        self.addCleanup(p.stop)
        self.path = path
        self.client = TestClient(app)
        self.client.post("/api/auth/login", json={"password": os.environ["APP_PASSWORD"]})

    def test_form_list_read_create_update(self):
        f = self.client.get("/api/surveys/form").json()
        self.assertEqual([s["title"][:2] for s in f["sections"]], ["1.", "2.", "3.", "4.", "5.", "6.", "7."])
        lst = self.client.get("/api/farms/1/visits").json()
        self.assertEqual([(v["visit_number"], v["has_survey"]) for v in lst["visits"]], [(1, True)])
        self.assertEqual(lst["blank"]["values"]["memberName"], "가농가")
        d = self.client.get("/api/farms/1/visits/10").json()
        self.assertEqual(d["extra_keys"], ["_extra"])
        r = self.client.put("/api/farms/1/visits/10", json={"values": d["values"]})
        self.assertEqual((r.status_code, r.json()["backup"]["ok"]), (200, None))
        r = self.client.post("/api/farms/1/visits", json={"values": lst["blank"]["values"]})
        self.assertEqual((r.status_code, r.json()["visit_number"]), (200, 2))

    def test_errors(self):
        self.assertEqual(self.client.get("/api/farms/2/visits/10").status_code, 404)
        self.assertEqual(self.client.get("/api/farms/99/visits").status_code, 404)
        vals = self.client.get("/api/farms/1/visits").json()["blank"]["values"]
        r = self.client.post("/api/farms/1/visits", json={"values": {**vals, "region": "서울"}})
        self.assertEqual(r.status_code, 422)
        c = sqlite3.connect(self.path)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM visits").fetchone()[0], 1)    # 실패하면 아무것도 안 들어감
        c.close()


if __name__ == "__main__":
    unittest.main()


class LegacyFormTest(unittest.TestCase):
    """옛 양식 조사표의 0·기본값 (2027-01 토론 결정 5E)."""

    def test_old_zeros_open_blank_and_defaults_are_unchecked(self):
        conn = memory_db()
        d = sv.read(conn, 1, 10, TODAY)
        self.assertIsNone(d["values"]["dewormingCount"])                  # 옛 0 → 빈칸
        self.assertIsNone(d["values"]["mortalityRate"])
        self.assertEqual(d["values"]["castrationAge"], 8)                  # 0 이 아닌 값은 그대로
        self.assertIn("countSteer", d["legacy"]["zero"])
        # 예전 앱 기본값과 같은 값은 '옛 기록(미확인)'. 기본값과 다른 값(겸업·미흡·여)은 실제로 고른 값으로 본다
        for k in ("castrationMethod", "feedFrequency", "artificialRearing", "tmr"):
            self.assertIn(k, d["legacy"]["unchecked"])
        for k in ("farmType", "floorCondition", "bulkBin"):
            self.assertNotIn(k, d["legacy"]["unchecked"])

    def test_save_with_touched_list_becomes_new_form(self):
        conn = memory_db()
        values = sv.read(conn, 1, 10, TODAY)["values"]
        values.update(dewormingCount=0, castrationMethod="무혈", consultingNotes="다시 확인")
        values[sv.TOUCHED_KEY] = ["dewormingCount", "castrationMethod", "consultingNotes"]
        sv.update(conn, 1, 10, values)
        s = stored(conn, 10)
        self.assertEqual(s[sv.FORM_KEY], sv.FORM_VERSION)
        self.assertEqual(s["dewormingCount"], 0)                           # 다시 적은 0 은 정말 0
        self.assertIsNone(s["mortalityRate"])                              # 손대지 않은 옛 0 은 미조사
        self.assertIn("mortalityRate", s[sv.LEGACY_ZERO_KEY])              # 원래 0 이었다는 기록은 남는다
        self.assertNotIn("castrationMethod", s[sv.LEGACY_UNCHECKED_KEY])   # '맞음'으로 확인한 칸
        self.assertIn("feedFrequency", s[sv.LEGACY_UNCHECKED_KEY])         # 손대지 않은 옛 기본값
        self.assertNotIn(sv.TOUCHED_KEY, s)
        info = sv.interpret(s)
        self.assertEqual(info["unknown"], set())
        self.assertIn("feedFrequency", info["unchecked"])
        # 다시 열어도 남은 미확인 칸은 그대로 보이고, 확인하면 목록에서 빠진다
        d = sv.read(conn, 1, 10, TODAY)
        self.assertIn("feedFrequency", d["legacy"]["unchecked"])
        self.assertIn("mortalityRate", d["legacy"]["zero"])
        values = d["values"]
        values[sv.TOUCHED_KEY] = ["feedFrequency"]
        sv.update(conn, 1, 10, values)
        self.assertNotIn("feedFrequency", stored(conn, 10).get(sv.LEGACY_UNCHECKED_KEY, []))

    def test_untouched_zero_that_arrives_stays_unsurveyed(self):
        # 목록에 없는 옛 0 칸에 0 이 오면(예: 옛 임시본) '정말 0'으로 굳히지 않는다
        conn = memory_db()
        values = sv.read(conn, 1, 10, TODAY)["values"]
        values.update(mortalityRate=0.0)
        values[sv.TOUCHED_KEY] = ["consultingNotes"]
        sv.update(conn, 1, 10, values)
        self.assertIsNone(stored(conn, 10)["mortalityRate"])

    def test_save_without_touched_list_keeps_the_old_form(self):
        # 배포 전에 열어 둔 화면·예전 임시본(v:1)은 목록을 보내지 않는다 → 예전 양식 그대로, 옛 0 도 그대로
        conn = memory_db()
        values = copy.deepcopy(sv.form_values(STORED, TODAY))
        values["consultingNotes"] = "옛 화면에서 고침"
        sv.update(conn, 1, 10, values)
        s = stored(conn, 10)
        self.assertNotIn(sv.FORM_KEY, s)
        self.assertEqual((s["mortalityRate"], s["countSteer"]), (0.0, 0))

    def test_ai_and_csv_read_the_same_meaning(self):
        from api.services import report_data
        raw = dict(STORED)
        p = report_data.survey_for_prompt({"survey_data": raw})
        self.assertIn("최근 1년 폐사율(%)", p["조사하지_않은_항목"])
        self.assertEqual(p["옛_기록_확인_안_됨"]["거세방법"], "무혈")
        self.assertEqual(p["조사한_항목"]["축사바닥 상태"], "미흡")
