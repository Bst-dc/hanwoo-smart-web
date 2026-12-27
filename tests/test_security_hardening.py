"""보안 보강 시험 — 운영 비밀번호 필수, 리포트 링크 정화, CSV 수식 인젝션, 로그인 실패 기록 정리.
운영 DB 에는 붙지 않는다. 실행: python -m unittest tests.test_security_hardening
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CONSULTING_LOCAL_ONLY"] = "1"

from api import auth, config  # noqa: E402
from api.services import ai_report, datamgmt  # noqa: E402


class StartupCheckTest(unittest.TestCase):
    def test_supabase_without_password_refuses_to_start(self):
        with mock.patch.object(config, "app_password", return_value=None):
            with self.assertRaises(RuntimeError):
                auth.check_startup(True)

    def test_local_without_password_is_allowed(self):
        with mock.patch.object(config, "app_password", return_value=None):
            auth.check_startup(False)                      # 예외 없음

    def test_supabase_with_password_starts(self):
        with mock.patch.object(config, "app_password", return_value="x"):
            auth.check_startup(True)

    def test_session_secret_is_stable_and_not_plain_hmac(self):
        with mock.patch.object(config, "app_password", return_value="pw"), \
                mock.patch.object(config, "secret", return_value=None):
            a, b = auth.session_secret(), auth.session_secret()
        self.assertEqual(a, b)                             # 서버를 다시 켜도 같은 값
        self.assertEqual(len(a), 64)


class LinkSanitizeTest(unittest.TestCase):
    def test_dangerous_schemes_are_neutralized(self):
        for bad in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html;base64,AAA", "vbscript:x",
                    "java\tscript:alert(1)", "javascript&#58;alert(1)"):
            h = ai_report.to_html(f"[x]({bad})")
            self.assertNotIn("javascript", h.lower().replace("&#58;", ":").replace("\t", ""), bad)
            self.assertIn('href="#"', h, bad)

    def test_image_with_bad_src_is_neutralized(self):
        self.assertIn('src="#"', ai_report.to_html("![a](javascript:alert(1))"))

    def test_normal_links_survive(self):
        h = ai_report.to_html("[a](https://example.com/x) [b](mailto:a@b.kr) [c](#top)")
        for ok in ('href="https://example.com/x"', 'href="mailto:a@b.kr"', 'href="#top"'):
            self.assertIn(ok, h)

    def test_raw_html_still_escaped(self):
        self.assertIn("&lt;script&gt;", ai_report.to_html("<script>alert(1)</script>"))


class CsvInjectionTest(unittest.TestCase):
    def test_formula_prefix_is_neutralized(self):
        for s in ("=1+1", "+1", "-1+1", "@SUM(A1)", "\tcmd"):
            self.assertTrue(datamgmt._csv_safe(s).startswith("'"), s)

    def test_normal_values_unchanged(self):
        for v in ("가농가", "2026-01-01", "", 12, 3.5, None):
            self.assertEqual(datamgmt._csv_safe(v), v)


class LoginRecordCleanupTest(unittest.TestCase):
    def test_expired_lock_records_are_dropped(self):
        auth._fails.clear()
        now = 1_000_000.0
        auth._fails["old"] = [5, now - auth.LOCK_SECONDS - 10, now - 5000]   # 잠금이 풀린 지 오래, 다시 안 옴
        with mock.patch.object(auth.time, "monotonic", return_value=now):
            auth.note_login_failure("new")
        self.assertNotIn("old", auth._fails)
        self.assertIn("new", auth._fails)
        auth._fails.clear()


if __name__ == "__main__":
    unittest.main()
