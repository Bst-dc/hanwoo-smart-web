"""화면 파일 주소의 버전 표시(?v=)가 web 폴더 내용과 맞는지 시험.
브라우저·Cloudflare 가 옛 CSS·JS 를 4시간 붙들지 않게 하는 표시다. web 을 고쳤다면 `python tools/bump_asset_version.py` 를 한 번 돌린다."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class AssetVersionTest(unittest.TestCase):
    def test_version_tokens_match_web_folder(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "bump_asset_version.py"), "--check"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, "web 폴더를 고친 뒤 표시를 갱신하지 않았습니다 — python tools/bump_asset_version.py 를 돌리세요.\n" + r.stdout)


if __name__ == "__main__":
    unittest.main()
