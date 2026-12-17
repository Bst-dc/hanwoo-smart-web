"""로그인 잠금 주소 시험 (12-17) — Cloudflare 가 넣는 CF-Connecting-IP 를 먼저 쓰고,
접속자가 마음대로 바꿀 수 있는 X-Forwarded-For 로는 잠금을 피할 수 없어야 한다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from starlette.requests import Request  # noqa: E402

from api import auth  # noqa: E402


def req(headers, host="172.18.0.5"):
    scope = {"type": "http", "client": (host, 40000),
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]}
    return Request(scope)


class ClientKeyTest(unittest.TestCase):
    def test_cloudflare_header_wins_over_forwarded_for(self):
        r = req({"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": "1.2.3.4"}, host="1.2.3.4")
        self.assertEqual(auth.client_key(r), "203.0.113.7")

    def test_changing_forwarded_for_keeps_the_same_key(self):
        keys = {auth.client_key(req({"CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": f"10.0.0.{i}"},
                                    host=f"10.0.0.{i}")) for i in range(6)}
        self.assertEqual(keys, {"203.0.113.7"})

    def test_blank_header_falls_back_to_socket_address(self):
        self.assertEqual(auth.client_key(req({"CF-Connecting-IP": "  "})), "172.18.0.5")
        self.assertEqual(auth.client_key(req({})), "172.18.0.5")


if __name__ == "__main__":
    unittest.main()
