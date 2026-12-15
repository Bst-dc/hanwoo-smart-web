"""12-15 s1 화면 모양(KPN 개편 샘플 모양) 시험: 앱 이동 줄 7개, s1 CSS 가 화면 전용 마지막 블록인지, 핵심 값."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "web" / "app.css").read_text(encoding="utf-8")
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")


def s1_block() -> str:
    i = CSS.rfind("@media screen {")
    return CSS[i:] if i >= 0 else ""


class S1LookTest(unittest.TestCase):
    def test_nav_has_kpn_and_chatbot(self):
        m = re.search(r'<nav class="sys-nav"[^>]*>(.*?)</nav>', HTML, re.S)
        self.assertIsNotNone(m)
        links = re.findall(r"<a([^>]*)>(.*?)</a>", m.group(1), re.S)
        texts = [re.sub(r"\s+", "", t) for _, t in links]
        self.assertEqual(texts, ["시험농장", "스마트컨설팅", "출하분석", "시세전망", "사육·질병현황", "개량KPN", "한우챗봇"])
        self.assertEqual(sum("aria-current" in a for a, _ in links), 1)
        self.assertIn("aria-current", links[1][0])
        for a, t in links[5:]:
            self.assertIn('target="_blank"', a)
            self.assertIn('rel="noopener noreferrer"', a)

    def test_s1_block_screen_only(self):
        i = CSS.find("12-15 s1")
        self.assertGreater(i, 0, "s1 표지 없음")
        last = CSS.rfind("@media screen {")
        self.assertGreater(last, 0)
        self.assertGreater(i, last, "s1 표지가 마지막 @media screen 블록 안이 아님")
        self.assertNotIn("@media print", CSS[last:], "s1 블록 뒤에 @media print")

    def test_s1_values(self):
        b = s1_block()
        for v in ["#F6F8FB", "#E1E6EE", "14px", "#EEF2F7", "counter-reset", "counter-increment", "#256FCC", "var(--app-tint)"]:
            self.assertIn(v, b, v)
        self.assertNotIn("monospace", b)

    def test_s1_primary_button_keeps_hover(self):
        # 주 단추 올림색(#1F5FAE)을 s1 블록의 배경색 지정이 덮지 않아야 한다
        for line in s1_block().splitlines():
            if ".bg-brand" in line and ":hover" not in line:
                self.assertNotIn("background-color", line, line)

    def test_s1_border_button_rule_is_narrow(self):
        # 선택 단추(bg-brand)·강조색 단추·카드형 단추가 회청 면으로 지워지지 않아야 한다
        rules = [l for l in s1_block().splitlines() if "button.border" in l and "{" in l]
        gray = [l for l in rules if "#EEF2F7" in l or "#E2E8F1" in l]
        self.assertTrue(gray)
        for l in gray:
            sel = l.split("{")[0]
            self.assertIn("border-line", sel, l)
            self.assertIn("bg-white", sel, l)
            self.assertIn(":not(.text-left)", sel, l)
        # 어느 s1 단추 규칙도 글자색을 지정하지 않는다
        for l in rules:
            self.assertNotRegex(l.split("{", 1)[1], r"(?<![-\w])color\s*:", l)

    def test_s1_border_button_rule_matches_call_sites(self):
        sel = re.compile(r"^(?=.*\bborder\b)(?=.*\bborder-line\b)(?=.*\bbg-white\b)(?!.*\btext-left\b)")
        def hit(cls): return bool(sel.search(cls))
        self.assertFalse(hit("seg rounded-xl border text-sm bg-brand text-white border-brand font-semibold"))  # 선택
        self.assertTrue(hit("seg rounded-xl border text-sm bg-white border-line text-muted"))  # 비선택
        self.assertFalse(hit("btn w-full mt-3 border border-neg text-neg bg-white"))
        self.assertFalse(hit("btn border border-brand text-brand bg-white"))
        self.assertFalse(hit("pick w-full text-left rounded-xl border border-line bg-white p-3"))


if __name__ == "__main__":
    unittest.main()
