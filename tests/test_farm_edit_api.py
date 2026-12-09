"""농가 기본정보(농가명·주소·사육두수) 수정 API 검사 — 임시 DB. 실행: python -m unittest tests.test_farm_edit_api"""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_datamgmt import memory_db  # noqa: E402  (환경변수·경로 설정도 같이 된다)

from api import config  # noqa: E402


class FarmEditApiTest(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from api.main import app
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "consulting.db"
        disk = sqlite3.connect(self.path)
        memory_db().backup(disk)
        disk.close()
        p = mock.patch.object(config, "DB_PATH", self.path)
        p.start()
        self.addCleanup(p.stop)
        self.client = TestClient(app)
        self.client.post("/api/auth/login", json={"password": os.environ["APP_PASSWORD"]})

    def test_requires_login(self):
        from fastapi.testclient import TestClient
        from api.main import app
        anon = TestClient(app)
        self.assertEqual(anon.get("/api/farms/1").status_code, 401)
        self.assertEqual(anon.put("/api/farms/1", json={"name": "x"}).status_code, 401)

    def test_get_then_update(self):
        r = self.client.get("/api/farms/1")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["name"], r.json()["address"], r.json()["total_heads"]), ("가농가", "", 0))
        r = self.client.put("/api/farms/1", json={"name": "새농가", "address": "경북 영천시 청통면", "total_heads": 120})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["farm"]["name"], "새농가")
        again = self.client.get("/api/farms/1").json()
        self.assertEqual((again["name"], again["address"], again["total_heads"]), ("새농가", "경북 영천시 청통면", 120))
        self.assertEqual({f["id"]: f["name"] for f in self.client.get("/api/farms").json()["farms"]}[1], "새농가")   # 농가 목록에도 반영

    def test_errors(self):
        self.assertEqual(self.client.get("/api/farms/99").status_code, 404)
        self.assertEqual(self.client.put("/api/farms/99", json={"name": "x"}).status_code, 404)
        self.assertEqual(self.client.put("/api/farms/1", json={"name": "  "}).status_code, 422)
        self.assertEqual(self.client.put("/api/farms/1", json={"name": "가", "total_heads": -5}).status_code, 422)
        self.assertEqual(self.client.put("/api/farms/1", json={"name": "나농가"}).status_code, 409)             # 같은 이름의 다른 농가
        self.assertEqual(self.client.put("/api/farms/1", json={"name": "나농가", "confirm_duplicate": True}).status_code, 200)

    def test_code_change_through_api(self):
        r = self.client.put("/api/farms/1", json={"code": "M7777777", "name": "가농가"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["farm"]["code"], "M7777777")
        self.assertEqual(self.client.get("/api/farms/1").json()["code"], "M7777777")
        self.assertEqual(self.client.put("/api/farms/1", json={"name": "가농가"}).status_code, 200)               # code 를 안 보내면 그대로
        self.assertEqual(self.client.get("/api/farms/1").json()["code"], "M7777777")
        taken = self.client.get("/api/farms/2").json()["code"]
        self.assertEqual(self.client.put("/api/farms/1", json={"code": taken, "name": "가농가"}).status_code, 409)   # 다른 농가 번호
        self.assertEqual(self.client.put("/api/farms/1", json={"code": "  ", "name": "가농가"}).status_code, 422)
        self.assertEqual(self.client.put("/api/farms/1", json={"code": "x" * 31, "name": "가농가"}).status_code, 422)

    def test_farms_duplicate_route_still_works(self):
        self.assertEqual(self.client.get("/api/farms/duplicate", params={"name": "가농가"}).json()["match"]["id"], 1)


if __name__ == "__main__":
    unittest.main()
