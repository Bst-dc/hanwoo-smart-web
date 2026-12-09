"""축평원 중계(Cloudflare Worker) 경로 검사 — 실제 인터넷에는 나가지 않는다.
실행: python -m unittest tests.test_ekape_relay
"""
import io
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CONSULTING_LOCAL_ONLY"] = "1"

from api.services import ekape  # noqa: E402

URL = "http://data.ekape.or.kr/openapi-data/service/user/grade/confirm/issueNo?animalNo=002000000001&ServiceKey=K"
RELAY = ("https://relay.example.workers.dev", "S3CRET")


class Calls:
    """urlopen 대신: 부른 주소·머리글을 적어 두고, 정해 둔 순서대로 응답하거나 오류를 낸다."""

    def __init__(self, *outcomes):
        self.outcomes, self.seen = list(outcomes), []

    def __call__(self, req, timeout):
        url = req if isinstance(req, str) else req.full_url
        headers = {} if isinstance(req, str) else dict(req.header_items())
        self.seen.append((url, headers, timeout))
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))


class RelayTest(unittest.TestCase):
    def run_get(self, relay, *outcomes, url=URL):
        calls = Calls(*outcomes)
        with mock.patch.object(ekape, "relay", return_value=relay), mock.patch.object(ekape, "_open", calls):
            try:
                return ekape._http_get(url), calls.seen
            except Exception as e:
                return e, calls.seen

    def test_without_relay_calls_ekape_directly(self):
        out, seen = self.run_get(None, "<ok/>")
        self.assertEqual((out, [s[0] for s in seen]), ("<ok/>", [URL]))

    def test_relay_keeps_path_and_query_and_sends_secret(self):
        out, seen = self.run_get(RELAY, "<ok/>")
        self.assertEqual(out, "<ok/>")
        url, headers, timeout = seen[0]
        self.assertEqual(url, "https://relay.example.workers.dev/openapi-data/service/user/grade/confirm/issueNo?animalNo=002000000001&ServiceKey=K")
        self.assertEqual((headers.get("X-relay-secret"), timeout, len(seen)), ("S3CRET", ekape.TIMEOUT, 1))

    def test_relay_504_means_ekape_down_and_is_not_retried_directly(self):
        out, seen = self.run_get(RELAY, http_error(504))
        self.assertIsInstance(out, TimeoutError)
        self.assertEqual(len(seen), 1)                       # 직접 다시 묻지 않는다 (같은 축평원이니 시간만 두 배)

    def test_broken_relay_falls_back_to_direct(self):
        for err in (http_error(403), urllib.error.URLError("dns"), TimeoutError()):
            out, seen = self.run_get(RELAY, err, "<direct/>")
            self.assertEqual((out, seen[1][0]), ("<direct/>", URL), err)

    def test_other_hosts_never_go_through_relay(self):
        other = "https://example.com/x"
        out, seen = self.run_get(RELAY, "<x/>", url=other)
        self.assertEqual([s[0] for s in seen], [other])

    def test_fetch_one_reports_relay_504_as_connection_failure(self):
        with mock.patch.object(ekape, "relay", return_value=RELAY), mock.patch.object(ekape, "_open", Calls(http_error(504))):
            rec, why = ekape.fetch_one("002000000001", "K")
        self.assertIsNone(rec)
        self.assertTrue(ekape.is_connection_failure(why), why)

    def test_relay_needs_both_settings(self):
        for vals, want in (({"EKAPE_RELAY_URL": "https://r.dev/", "EKAPE_RELAY_SECRET": "s"}, ("https://r.dev", "s")),
                           ({"EKAPE_RELAY_URL": "https://r.dev"}, None), ({"EKAPE_RELAY_SECRET": "s"}, None)):
            with mock.patch.object(ekape.config, "secret", lambda name, default="", v=vals: v.get(name, default)):
                self.assertEqual(ekape.relay(), want)


if __name__ == "__main__":
    unittest.main()
